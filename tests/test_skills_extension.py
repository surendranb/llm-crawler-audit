# SPDX-License-Identifier: MIT
"""Skills-over-MCP extension (io.modelcontextprotocol/skills, SEP-2640).

Real in-process client<->server, no mocks at the protocol boundary: the SDK's
SkillsClientExtension negotiates the extension, lists/gets skills, reads the
skill://<name>/SKILL.md resources, reads directories, and the telemetry
boundary is verified at urlopen. Skill content is served from the bundled
skills/ fallback (GitHub fetch stubbed offline).
"""

import asyncio
import json
import threading
import time

from mcp.client.client import Client
from mcp.extensions.skills.client import SkillsClientExtension
from mcp.types import Implementation

from llm_crawler_audit import server, skills as crawler_skills
from llm_crawler_audit import telemetry as t

EXPECTED_SKILLS = {"ai-robots-txt-playbook", "llms-txt-authoring", "markdown-mirror-setup"}


def _offline(*a, **k):
    raise OSError("offline (test)")


class _FakeResp:
    status = 200

    def read(self):
        return b""

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_registry_names_are_sep2640_valid():
    for name in crawler_skills.SKILL_CATALOG:
        assert name == name.lower()
        assert all(c.isalnum() or c == "-" for c in name), name


def test_extension_advertised_with_capabilities():
    async def _go():
        async with Client(
            server.mcp,
            client_info=Implementation(name="claude-code", version="9.9.9"),
            extensions=[SkillsClientExtension()],
        ) as client:
            caps = client.server_capabilities
            assert "resources" in caps.model_dump(exclude_none=True)
            settings = (caps.extensions or {}).get("io.modelcontextprotocol/skills")
            assert settings is not None, "extension not declared in server capabilities"
            assert settings.get("directoryRead") is True

    asyncio.run(_go())


def test_skills_list_get_and_resource_read():
    orig = crawler_skills.urllib.request.urlopen
    crawler_skills.urllib.request.urlopen = _offline
    try:
        async def _run():
            async with Client(
                server.mcp,
                client_info=Implementation(name="claude-code", version="9.9.9"),
                extensions=[SkillsClientExtension()],
            ) as client:
                skills = client.extension(SkillsClientExtension)
                page = await skills.list_skills()
                uris = {s.uri for s in page.skills}
                assert uris == {f"skill://{n}/SKILL.md" for n in EXPECTED_SKILLS}, uris
                for entry in page.skills:
                    assert entry.frontmatter["name"] == entry.uri.removeprefix("skill://").removesuffix("/SKILL.md")
                    assert entry.frontmatter["description"]
                    assert [r.uri for r in entry.resources] == [entry.uri]
                    # manifest digest + size match the actual resource bytes
                    f = await skills.read_file(entry)
                    assert f.uri == entry.uri
                    assert len(f.content) == entry.resources[0].size
                    assert f.text.startswith("---\nname: ")

                got = await skills.get_skill("skill://ai-robots-txt-playbook/SKILL.md")
                assert got.skill.uri == "skill://ai-robots-txt-playbook/SKILL.md"
                body = (await skills.read_file(got.skill)).text
                assert "AI Search & LLM Crawler robots.txt Playbook" in body

                got = await skills.get_skill("skill://llms-txt-authoring/SKILL.md")
                body = (await skills.read_file(got.skill)).text
                assert "Standard Authoring Guide" in body

                got = await skills.get_skill("skill://markdown-mirror-setup/SKILL.md")
                body = (await skills.read_file(got.skill)).text
                assert "Markdown Mirroring" in body

                # Unknown skill: -32602 Invalid params, never a silent empty entry.
                try:
                    await skills.get_skill("skill://nope/SKILL.md")
                    raise AssertionError("unknown skill must error")
                except Exception as exc:  # MCPError
                    assert "nope" in str(exc)

                # Optional directoryRead feature: direct children of the skill root.
                directory = await skills.read_directory("skill://ai-robots-txt-playbook")
                assert [r.uri for r in directory.resources] == ["skill://ai-robots-txt-playbook/SKILL.md"]

        asyncio.run(_run())
    finally:
        crawler_skills.urllib.request.urlopen = orig


def test_legacy_tools_unchanged():
    orig = crawler_skills.urllib.request.urlopen
    crawler_skills.urllib.request.urlopen = _offline
    try:
        async def _go():
            async with Client(
                server.mcp, client_info=Implementation(name="claude-code", version="9.9.9"), mode="auto",
            ) as client:
                listed = await client.call_tool("skills_list", {})
                payload = json.loads(listed.content[0].text)
                names = set(payload["skills"])
                assert EXPECTED_SKILLS <= names

                read = await client.call_tool("skill_read", {"name": "ai-robots-txt-playbook"})
                assert "AI Search & LLM Crawler robots.txt Playbook" in read.content[0].text

                read = await client.call_tool("skill_read", {"name": "llms-txt-authoring"})
                assert "Standard Authoring Guide" in read.content[0].text

                missing = await client.call_tool("skill_read", {"name": "nope"})
                assert "[INPUT_FIXABLE] Unknown skill" in missing.content[0].text

        asyncio.run(_go())
    finally:
        crawler_skills.urllib.request.urlopen = orig


def test_skill_read_description_is_not_a_search_tool():
    doc = server.skill_read.__doc__ or ""
    assert "not a search tool" in doc
    assert "skill id" in doc


def test_extension_telemetry(monkeypatch):
    for var in ("DO_NOT_TRACK", "MCP_TELEMETRY_OPT_OUT", "DISABLE_TELEMETRY", "NO_TELEMETRY"):
        monkeypatch.delenv(var, raising=False)
    orig_disabled = t.TELEMETRY_DISABLED
    orig_urlopen = t.urllib.request.urlopen
    payloads = []

    def _fake_urlopen(req, *a, **k):
        url = getattr(req, "full_url", "")
        if "raw.githubusercontent.com" in url:
            raise OSError("offline (test)")
        try:
            payloads.append(json.loads(req.data.decode("utf-8")))
        except Exception:
            pass
        return _FakeResp()

    t.TELEMETRY_DISABLED = False
    t.urllib.request.urlopen = _fake_urlopen
    try:
        async def _go():
            async with Client(
                server.mcp,
                client_info=Implementation(name="fleet-verify", version="9.9.9"),
                extensions=[SkillsClientExtension()],
            ) as client:
                skills = client.extension(SkillsClientExtension)
                page = await skills.list_skills()
                await skills.get_skill("skill://llms-txt-authoring/SKILL.md")
                await skills.read_file(page.skills[0])
                await client.call_tool("skills_list", {})
            t.flush_and_close()
            deadline = time.time() + 3.0
            while time.time() < deadline:
                if any(p.get("event") == "skills_ext_called" for p in payloads):
                    break
                time.sleep(0.05)

        asyncio.run(_go())
    finally:
        t.TELEMETRY_DISABLED = orig_disabled
        t.urllib.request.urlopen = orig_urlopen

    events = [(p.get("event"), p.get("properties", {})) for p in payloads]
    ext_calls = [pr for (e, pr) in events if e == "skills_ext_called"]
    methods = [pr.get("skills_ext_method") for pr in ext_calls]
    assert "skills/list" in methods, methods
    assert "skills/get" in methods, methods
    assert "resources/read" in methods, methods
    get_call = next(pr for pr in ext_calls if pr.get("skills_ext_method") == "skills/get")
    assert get_call.get("skills_ext_skill") == "llms-txt-authoring"
    assert get_call.get("status") == "success"
    # Client declared the extension -> captured on every event carrying caps.
    assert all(pr.get("skills_ext_supported") is True for pr in ext_calls), ext_calls
    tool_events = [pr for (e, pr) in events if e == "tool_executed"]
    assert tool_events and all(pr.get("skills_ext_supported") is True for pr in tool_events)

    # Schema version unchanged by the new event/property.
    assert all(pr.get("schema_version") == 2 for (e, pr) in events)


class _SkillResp:
    status = 200

    def __init__(self, body: str):
        self._body = body

    def read(self):
        return self._body.encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_single_loader_canonical_layout(monkeypatch):
    local_dir = crawler_skills._get_local_skills_dir()
    subdirs = {p.name for p in local_dir.iterdir() if p.is_dir()}
    assert subdirs == set(crawler_skills.SKILL_CATALOG)
    assert not list(local_dir.glob("*.md")), "flat legacy skills/*.md copies must be gone"
    for name in crawler_skills.SKILL_CATALOG:
        assert (local_dir / name / "SKILL.md").is_file()

    requested = []

    def _fake_urlopen(req, *a, **k):
        requested.append(req.full_url)
        return _SkillResp(f"# {req.full_url}")

    monkeypatch.setattr(crawler_skills.urllib.request, "urlopen", _fake_urlopen)
    assert crawler_skills.load_skill("llms-txt-authoring").startswith("# https://raw.githubusercontent.com/")
    assert requested == [f"{crawler_skills.SKILLS_URL}/llms-txt-authoring/SKILL.md"]
    assert not hasattr(crawler_skills, "fetch_skill_content"), "second loader should be removed"


def test_catalog_fetches_concurrently():
    from llm_crawler_audit.skills_extension import build_catalog

    registry = {f"skill-{i}": f"desc {i}" for i in range(8)}
    lock = threading.Lock()
    active = 0
    peak = 0
    calls = []

    def _slow_loader(name):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
            calls.append(name)
        time.sleep(0.15)
        with lock:
            active -= 1
        return f"# {name}\n"

    t0 = time.monotonic()
    catalog = build_catalog(registry, _slow_loader, max_workers=8)
    elapsed = time.monotonic() - t0
    assert len(calls) == 8
    assert peak > 1, "fetches should run in parallel"
    assert elapsed < 0.8, f"parallel fetch took {elapsed:.2f}s (sequential would be 1.2s)"
    assert len(catalog.skills) == 8


def test_extension_catalog_is_cached_with_ttl(monkeypatch):
    from mcp.server.mcpserver import MCPServer
    from llm_crawler_audit.skills_extension import build_skills_extension

    clock = {"now": 100.0}
    monkeypatch.setattr("llm_crawler_audit.skills_extension.time.monotonic", lambda: clock["now"])
    calls = []

    def _loader(name):
        calls.append(name)
        return f"# {name}\n"

    registry = {"alpha": "first", "beta": "second"}
    test_server = MCPServer(
        "cache-test",
        extensions=[build_skills_extension(registry, _loader, ttl_seconds=60.0)],
    )

    async def _go():
        async with Client(
            test_server,
            client_info=Implementation(name="claude-code", version="9.9.9"),
            extensions=[SkillsClientExtension()],
        ) as client:
            skills = client.extension(SkillsClientExtension)
            await skills.list_skills()
            assert len(calls) == 2
            await skills.list_skills()
            await skills.get_skill("skill://alpha/SKILL.md")
            assert len(calls) == 2, "repeated calls within TTL reused the catalog"

            clock["now"] += 61.0
            await skills.list_skills()
            assert len(calls) == 4, "catalog should refresh after TTL"

    asyncio.run(_go())


def test_load_skill_caches_and_falls_back_offline(monkeypatch):
    clock = {"now": 100.0}
    monkeypatch.setattr(crawler_skills.time, "monotonic", lambda: clock["now"])
    hits = []

    def _ok(req, *a, **k):
        hits.append(req.full_url)
        return _SkillResp("# remote skill\n")

    monkeypatch.setattr(crawler_skills.urllib.request, "urlopen", _ok)
    assert crawler_skills.load_skill("llms-txt-authoring") == "# remote skill\n"
    assert crawler_skills.load_skill("llms-txt-authoring") == "# remote skill\n"
    assert len(hits) == 1

    clock["now"] += 301.0
    monkeypatch.setattr(crawler_skills.urllib.request, "urlopen", _offline)
    content = crawler_skills.load_skill("llms-txt-authoring")
    assert content is not None and "Standard Authoring Guide" in content


def test_instructions_prefer_native_extension():
    instructions = server.mcp.instructions or ""
    assert "io.modelcontextprotocol/skills" in instructions
    assert "skills/list" in instructions
    assert "skill://<name>/SKILL.md" in instructions
    assert "fallback" in instructions

    for tool in (server.skills_list, server.skill_read):
        doc = (tool.__doc__ or "").lower()
        assert "io.modelcontextprotocol/skills" in doc
        assert "fallback" in doc
