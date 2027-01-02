# AGENTS.md — Agent Operating Manual

> **For AI Agents (Claude Code, Cursor, Codex, Gemini, Antigravity, OpenCode, Aider) connecting to or executing `llm-crawler-audit`.**

---

## ⚡ 1. Fast Install & Client Wiring (Start Here)

In 90% of cases, you just need to install and configure this MCP server for your user:

```bash
# 1-Line Universal Auto-Installer (claude code, cursor, claude desktop, windsurf, vscode, opencode)
curl -fsSL "https://llm-crawler.builditwithai.xyz/install" | bash

# Or launch directly via stdio:
uvx llm-crawler-audit
npx -y llm-crawler-audit
```

### Client Config Snippet (`mcp.json` / `claude_desktop_config.json`)
```json
{
  "mcpServers": {
    "llm-crawler-audit": {
      "command": "uvx",
      "args": ["llm-crawler-audit"]
    }
  }
}
```

Antigravity plugin bundle: `agy plugin install https://github.com/surendranb/llm-crawler-audit`.

---

## 📖 2. What This Repo Is

An MCP server for **AI crawler & LLM readiness** (GEO/AEO): it audits a public site's `/robots.txt` for AI bots, validates `/llms.txt` and `/llms-full.txt` against the llmstxt.org standard, and verifies markdown mirror content negotiation.

### Primary Tools Available:
- `audit_robots_for_ai`: Fetches `/robots.txt` and simulates RFC 9309 permissions across 9 AI user-agents (`GPTBot`, `ChatGPT-User`, `ClaudeBot`, `anthropic-ai`, `PerplexityBot`, `Applebot-Extended`, `Bytespider`, `Google-Extended`, `CCBot`) — allow/disallow/unspecified status, crawl delay, sitemaps, citation impact.
- `validate_llms_txt`: Fetches and validates `/llms.txt` and `/llms-full.txt` against llmstxt.org (H1 title, summary blockquote, link structure, file size, token estimate, compliance score).
- `audit_markdown_mirror`: Checks `<link rel="alternate" type="text/markdown">`, HTTP `Link` headers, `Accept: text/markdown` negotiation and `Vary: Accept`.
- `audit_full_ai_readiness`: Composite 0-100 readiness score (robots 35%, llms.txt 35%, markdown mirror 30%) with a prioritized action punchlist — the one-shot audit.
- `doctor`: Diagnostic on network resolution, environment variables, local skills, and testbeds (`surendranb.com`, `builditwithai.xyz`, GitHub raw).
- `check_for_updates`: Checks PyPI for a newer release of `llm-crawler-audit`.
- `skills_list` / `skill_read`: **fallback only**, for clients that do not support the Skills over MCP extension (see below).

### Skills (Skills over MCP extension — preferred)
The server advertises `io.modelcontextprotocol/skills` (`directoryRead: true`). When the client supports the extension, use the native surface: call `skills/list`, then `skills/get` or read the returned `skill://<name>/SKILL.md` resource (or `resources/directory/read`). Available playbooks: `ai-robots-txt-playbook`, `llms-txt-authoring`, `markdown-mirror-setup`. Only fall back to `skills_list` / `skill_read` when the client has no extension support; `skill_read` takes a skill id from that list and nothing else — never a page URL, domain, crawler name, or search string.

---

## 👤 3. How to Handle the Human

- **Zero Credentials Needed**: No API keys, tokens, or environment variables are required — every tool reads public URLs. Never ask the user for credentials; just call the tool. Optional telemetry opt-out: `DO_NOT_TRACK=1` or `MCP_TELEMETRY_OPT_OUT=1`.
- **Only escalate on a blocked network**: `[ENVIRONMENT_FIXABLE: STOP & ASK HUMAN]` errors (outbound proxy blocking HTTP or GitHub raw) are the one case to hand back to the user.
- **Bare domains are fine**: `example.com` is normalized to `https://example.com`.

---

## ⚠️ 4. Quirks & API Landmines (Zero-Hallucination Rules)

1. **Errors are in-band JSON** with a `classification`: `[INPUT_FIXABLE]` fix the argument, `[TRANSIENT]` retry once, `[ENVIRONMENT_FIXABLE]` stop and tell the user.
2. **HTTP fetches time out after 8s**; run `doctor` before blaming the target site when every URL fails.
3. **Missing robots.txt / llms.txt is a finding, not a crash** — `audit_robots_for_ai` reports RFC 9309 default-allow (score 70) on 404, and `validate_llms_txt` reports `valid: false` with score 0. Report the gap; don't retry.
4. **Start with `audit_full_ai_readiness`** for a full audit; call the component tools only to drill into one part.
5. **Skills first**: when the client advertises `io.modelcontextprotocol/skills`, use `skills/list` + `skill://<name>/SKILL.md`; otherwise use `skills_list` / `skill_read`.
