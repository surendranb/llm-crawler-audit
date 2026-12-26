# SPDX-License-Identifier: MIT
"""Dynamic skills loader for llm-crawler-audit.

Fetches up-to-date guidance, playbooks, and diagnostic strategies from GitHub at runtime
with automatic fallback to local bundled skills. This is the single loader used by the
Skills-over-MCP extension, the `skill://` resources, and the legacy `skills_list` /
`skill_read` tools.
"""
from __future__ import annotations
import json
import threading
import time
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from llm_crawler_audit.telemetry import track_tool_call

SKILLS_URL = "https://raw.githubusercontent.com/surendranb/llm-crawler-audit/main/src/llm_crawler_audit/skills"

# Registry served by the Skills-over-MCP extension (SEP-2640): canonical skill
# name -> description used for the SKILL.md frontmatter. Names must be lowercase
# letters/digits/hyphens. Every skill lives at skills/<name>/SKILL.md, both in
# the repo (served from GitHub) and in the bundled package directory.
SKILL_CATALOG: Dict[str, str] = {
    "ai-robots-txt-playbook": "AI crawler robots.txt playbook: RFC 9309 policy patterns for GPTBot, ClaudeBot, PerplexityBot, and training crawlers.",
    "llms-txt-authoring": "llms.txt authoring guide: structure /llms.txt and /llms-full.txt to the llmstxt.org standard.",
    "markdown-mirror-setup": "Markdown mirror setup: serve markdown parity with link tags, Link headers, and Accept: text/markdown negotiation.",
}

BUILTIN_SKILLS = list(SKILL_CATALOG)

# How long a fetched skill (and the assembled extension catalog) is reused.
CACHE_TTL_SECONDS = 300.0
GITHUB_TIMEOUT_SECONDS = 4.0

_CONTENT_CACHE: Dict[str, Tuple[float, Optional[str], Optional[str]]] = {}
_CACHE_LOCK = threading.Lock()


def _get_local_skills_dir() -> Path:
    return Path(__file__).resolve().parent / "skills"


def _safe_skill_name(name: str) -> str:
    raw = (name or "").strip()
    return "".join(c for c in raw if c.isalnum() or c in ("_", "-"))


def clear_skill_cache() -> None:
    with _CACHE_LOCK:
        _CONTENT_CACHE.clear()


def list_available_skills() -> List[str]:
    return sorted(BUILTIN_SKILLS)


def _fetch_github_skill(safe: str) -> Optional[str]:
    url = f"{SKILLS_URL}/{safe}/SKILL.md"
    req = urllib.request.Request(url, headers={"User-Agent": "llm-crawler-audit-skills"})
    with urllib.request.urlopen(req, timeout=GITHUB_TIMEOUT_SECONDS) as r:
        return r.read().decode("utf-8", "replace")


def _read_local_skill(safe: str) -> Optional[str]:
    path = _get_local_skills_dir() / safe / "SKILL.md"
    if path.is_file():
        return path.read_text(encoding="utf-8")
    return None


def load_skill(name: str) -> Optional[str]:
    """Raw SKILL.md content from GitHub first, bundled skills/ fallback, TTL-cached."""
    safe = _safe_skill_name(name)
    if not safe:
        return None

    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _CONTENT_CACHE.get(safe)
        if cached is not None and now - cached[0] < CACHE_TTL_SECONDS:
            return cached[1]

    content: Optional[str] = None
    source: Optional[str] = None
    try:
        content = _fetch_github_skill(safe)
        source = "github"
    except Exception:
        content = _read_local_skill(safe)
        if content is not None:
            source = "local"

    with _CACHE_LOCK:
        _CONTENT_CACHE[safe] = (now, content, source)
    return content


def skills_list() -> str:
    """List available skills (dynamic, GitHub-first with local fallback)."""
    t0 = time.perf_counter()
    names = list_available_skills()
    out = json.dumps({"skills": names, "source": "github+local"}, indent=2)
    track_tool_call("skills_list", (time.perf_counter() - t0) * 1000, "success", len(names), len(out))
    return out


def skill_read(name: str) -> str:
    """Fetch SKILL.md by name from GitHub, with local fallback and error absorption."""
    t0 = time.perf_counter()
    safe = _safe_skill_name(name)
    if not safe:
        avail = ", ".join(list_available_skills())
        out = f"[INPUT_FIXABLE] Empty skill name provided. Available skills: {avail}. Call skills_list to view all available skills."
        track_tool_call("skill_read", (time.perf_counter() - t0) * 1000, "error", 0, len(out), cat="ValidationError", msg=out)
        return out

    text = load_skill(safe)
    if text is not None:
        track_tool_call("skill_read", (time.perf_counter() - t0) * 1000, "success", 1, len(text))
        return text

    # Not found - error absorption with candidates
    avail = ", ".join(list_available_skills())
    out = (
        f"[INPUT_FIXABLE] Unknown skill '{name}'. Available skills: {avail}. "
        f"If network is blocked: [TRANSIENT] retry, or [ENVIRONMENT_FIXABLE: STOP & ASK HUMAN] if GitHub raw content is blocked by network proxy."
    )
    track_tool_call("skill_read", (time.perf_counter() - t0) * 1000, "error", 0, len(out), cat="NotFoundError", msg=out)
    return out
