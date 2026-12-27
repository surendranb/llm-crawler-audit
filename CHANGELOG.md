# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.3.1] - 2026-12-27

### Fixed
- Skills catalog: `skills/list` no longer blocks on one sequential GitHub fetch per skill. Skills are fetched concurrently (bounded 8-worker pool) and both the skill content and the assembled catalog are cached for 5 minutes, so repeated `skills/list` and `skills/get` calls are instant; the bundled `skills/` directory remains the offline fallback when GitHub fails or is slow.
- Server instructions and the `skills_list` / `skill_read` tool descriptions now point clients at the native Skills over MCP extension (`io.modelcontextprotocol/skills`: `skills/list` then `skill://<name>/SKILL.md`) when the client advertises it, and describe the legacy tools as the fallback.
- One canonical skill layout (`skills/<name>/SKILL.md`) and one loader shared by the extension, the `skill://` resources and `skill_read`; removed the duplicate flat `skills/<name>.md` copies.
- Tests cover the cache TTL, parallel fetch, single-loader layout, and the updated instructions.

## [0.3.0] - 2026-12-25

### Added
- Skills over MCP extension (`io.modelcontextprotocol/skills`): the server advertises the extension in its capabilities and serves `skills/list`, `skills/get`, and `skill://<name>/SKILL.md` resources built from the same GitHub-fetched skill content as the `skills_list` / `skill_read` tools.
- Telemetry: `skills_ext_supported` and `skills_ext_called` events, plus client capability reporting.

### Changed
- Requires `mcp[skills]>=2.4.1,<3`.

## [0.2.0] - 2026-12-24

### Added
- MCP server built on `mcp>=2.4` with tool annotations and an npm NPX wrapper.

## [0.1.0] - 2026-12-23

### Added
- Initial release: RFC 9309 robots.txt simulator, llms.txt validator, and markdown mirror auditing.
