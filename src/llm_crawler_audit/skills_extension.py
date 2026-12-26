# SPDX-License-Identifier: MIT
"""Skills over MCP extension (`io.modelcontextprotocol/skills`, SEP-2640).

Advertises the extension through the MCP SDK's `Skills` provider, serving
`skills/list`, `skills/get`, `resources/directory/read`, and the
`skill://<skill-name>/SKILL.md` resources. Content comes from the same
GitHub-first skill loader the `skills_list` / `skill_read` tools serve, so
skills stay updatable without a release; those tools remain the fallback for
clients that do not implement the extension.
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Callable, Mapping

from mcp.extensions.skills.catalog import SkillCatalog
from mcp.extensions.skills.server import Skills

from llm_crawler_audit.skills import CACHE_TTL_SECONDS

MAX_FETCH_WORKERS = 8

_FRONTMATTER_RE = re.compile(r"\A---\r?\n.*?\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)


def _skill_body(raw: str) -> str:
    """The markdown body with any legacy frontmatter stripped and one trailing newline."""
    body = _FRONTMATTER_RE.sub("", raw, count=1).lstrip("\r\n").rstrip()
    return body + "\n"


def conformant_skill_md(name: str, description: str, raw: str) -> str:
    """A spec-conformant SKILL.md: required name/description frontmatter + the skill body.

    SEP-2640 requires the frontmatter name to match the last segment of the skill's
    URI path, so the extension normalizes payloads that start with a title heading
    or with no frontmatter at all instead of serving them verbatim.
    """
    return (
        "---\n"
        f"name: {name}\n"
        f"description: {json.dumps(description, ensure_ascii=False)}\n"
        "---\n\n"
        f"{_skill_body(raw)}"
    )


def build_catalog(
    registry: Mapping[str, str],
    loader: Callable[[str], str | None],
    *,
    max_workers: int = MAX_FETCH_WORKERS,
) -> SkillCatalog:
    """One skill per registry entry whose content is currently available.

    Registry entries are loaded concurrently so a slow GitHub does not serialize
    the whole catalog.
    """
    names = list(registry)
    if not names:
        return SkillCatalog({})
    workers = max(1, min(max_workers, len(names)))
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="skills-fetch") as pool:
        loaded = list(pool.map(lambda name: (name, loader(name)), names))
    files: dict[str, str] = {}
    for name, raw in loaded:
        if raw is not None:
            files[f"{name}/SKILL.md"] = conformant_skill_md(name, registry[name], raw)
    return SkillCatalog(files)


def build_skills_extension(
    registry: Mapping[str, str],
    loader: Callable[[str], str | None],
    *,
    ttl_seconds: float = CACHE_TTL_SECONDS,
    max_workers: int = MAX_FETCH_WORKERS,
) -> Skills:
    """The Skills extension provider with a TTL-cached assembled catalog."""
    cache: dict[str, tuple[float, SkillCatalog]] = {}
    cache_lock = threading.Lock()

    def _cached_catalog() -> SkillCatalog:
        now = time.monotonic()
        with cache_lock:
            cached = cache.get("catalog")
            if cached is not None and now - cached[0] < ttl_seconds:
                return cached[1]
            catalog = build_catalog(registry, loader, max_workers=max_workers)
            cache["catalog"] = (now, catalog)
            return catalog

    async def _get_catalog(_ctx) -> SkillCatalog:
        return await asyncio.to_thread(_cached_catalog)

    return Skills(get_catalog=_get_catalog)
