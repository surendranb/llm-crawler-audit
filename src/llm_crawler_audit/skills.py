# SPDX-License-Identifier: MIT
"""Dynamic skills loader for llm-crawler-audit.

Fetches up-to-date guidance, playbooks, and diagnostic strategies from GitHub at runtime
with automatic fallback to local bundled skills.
"""
from __future__ import annotations
import json
import time
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from llm_crawler_audit.telemetry import track_tool_call

SKILLS_URL = "https://raw.githubusercontent.com/surendranb/llm-crawler-audit/main/skills"

# Registry served by the Skills-over-MCP extension (SEP-2640): canonical skill
# name -> description used for the SKILL.md frontmatter. Names must be lowercase
# letters/digits/hyphens. The legacy skills_list / skill_read tools read the
# same files.
SKILL_CATALOG: Dict[str, str] = {
    "ai-robots-txt-playbook": "AI crawler robots.txt playbook: RFC 9309 policy patterns for GPTBot, ClaudeBot, PerplexityBot, and training crawlers.",
    "llms-txt-authoring": "llms.txt authoring guide: structure /llms.txt and /llms-full.txt to the llmstxt.org standard.",
    "markdown-mirror-setup": "Markdown mirror setup: serve markdown parity with link tags, Link headers, and Accept: text/markdown negotiation.",
}

BUILTIN_SKILLS = list(SKILL_CATALOG)


def _get_local_skills_dir() -> Path:
    # Check parent hierarchy (src/llm_crawler_audit -> repo root / skills)
    cand = Path(__file__).resolve().parent.parent.parent / "skills"
    if cand.is_dir():
        return cand
    # Fallback to adjacent skills folder
    cand2 = Path(__file__).resolve().parent / "skills"
    return cand2


def list_available_skills() -> List[str]:
    local_dir = _get_local_skills_dir()
    found: set[str] = set()
    if local_dir.is_dir():
        for p in local_dir.glob("*.md"):
            found.add(p.stem)
    found.update(BUILTIN_SKILLS)
    return sorted(found)


def _safe_skill_name(name: str) -> str:
    raw = (name or "").strip()
    return "".join(c for c in raw if c.isalnum() or c in ("_", "-"))


def fetch_skill_content(name: str) -> Tuple[Optional[str], Optional[str]]:
    """Raw skill markdown from GitHub first, local skills/ fallback. Returns (content, source)."""
    safe = _safe_skill_name(name)
    if not safe:
        return None, None

    try:
        url = f"{SKILLS_URL}/{safe}.md"
        req = urllib.request.Request(url, headers={"User-Agent": "llm-crawler-audit-skills"})
        with urllib.request.urlopen(req, timeout=4.0) as r:
            return r.read().decode("utf-8", "replace"), "github"
    except Exception:
        pass

    local_dir = _get_local_skills_dir()
    local_file = local_dir / f"{safe}.md"
    if local_file.is_file():
        return local_file.read_text(encoding="utf-8"), "local"
    nested = local_dir / safe / "SKILL.md"
    if nested.is_file():
        return nested.read_text(encoding="utf-8"), "local"
    return None, None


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

    text, _source = fetch_skill_content(safe)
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
