# Changelog

All notable changes to `agent-relay` will be documented in this file.

## [0.2.3] - 2026-11-29

### Fixed
- **Windows multi-GB rollout reliability**: added a 2-second NTFS safety re-check in `FileTailWatcher.events()` (alongside instant native `ReadDirectoryChangesW` events) so multi-gigabyte open rollout files never miss buffered writes.
- **Dead-worker protection in `wait` / `run`**: `wait_tasks()` now auto-recovers orphaned tasks whose worker PID exited unexpectedly instead of hanging indefinitely.

## [0.2.2] - 2026-11-29

### Added
- **Zero-friction Codex session discovery (`agent-relay discover`)**: automatically scans local `rollout-*.jsonl` metadata by workspace `cwd` and returns matching Codex threads with message previews—no need to manually ask for Thread IDs.
- **Automatic `codex_gui` binding (`--auto-discover`, `--auto-create`, `--launch-app`)**:
  - `--auto-discover` attaches directly to the project's existing Codex session (returning candidate previews when multiple threads exist).
  - `--auto-create` bootstraps a brand-new real Codex session on the first turn via `codex exec`, persists its `thread_id` and `rollout_path`, and switches seamlessly to `codex queue` on follow-up turns (optionally launching Codex Desktop via `--launch-app`).

## [0.2.1] - 2026-11-29

### Fixed
- **Eliminated Windows console window popups**: switched detached worker and `doctor` CLI probes to `CREATE_NO_WINDOW` + `SW_HIDE` so background tasks never flash a black `python.exe` console window on Windows.

### Docs
- Translated `README.md` to English and preserved the Chinese documentation in `README.zh-CN.md`.

## [0.2.0] - 2026-11-28

### Added
- **`gemini_cli` adapter**: native support for `gemini -p --output-format stream-json` with automatic `session_id` persistence and `--resume`.
- **`openai_http` adapter** (zero extra dependencies): direct HTTP support for Ollama, vLLM, DeepSeek, Qwen, and any OpenAI-compatible `/v1/chat/completions` API with local multi-turn history under `.agent-relay/chats/`.
- **Third-party plugin discovery**: dynamic adapter loading via Python `entry_points` group `agent_relay.adapters`.
- **`agent-relay doctor`**: one-command JSON diagnostics for OS, Python, `watchfiles`, installed CLIs (`codex`, `claude`, `gemini`, `opencode`, `git`), and bound agent health checks.
- **`agent-relay recover [--dry-run]`**: detects dead worker PIDs, marks orphaned tasks as `abandoned`, and releases session concurrency locks.

### Fixed
- Fixed `AGENT_RELAY_WORKSPACE` environment variable lookup in `cli.py`.

## [0.1.0] - 2026-11-28

### Added
- Cross-platform, event-driven multi-AI CLI orchestrator (`init`, `bind`, `run`, `dispatch`, `wait`, `status`, `cancel`).
- Four pluggable adapters: `codex_exec`, `codex_gui` (zero-polling `watchfiles` rollout JSONL watcher), `claude_code`, and `generic_cli`.
- Parallel fan-out/fan-in orchestration (`--mode all|any`), `--context-from` artifact handoff, and full OS process-tree cleanup on Windows/macOS/Linux.
- Optional MCP tool registration hook (`agent_relay.mcp_server.register_tools`).
- Agent Skill package under `skills/agent-relay/` (`SKILL.md`, `references/protocol.md`, `examples/multi-ai-workflow.md`) for Antigravity, Codex, and Claude Code.
- Cross-platform GitHub Actions CI workflow (`.github/workflows/tests.yml`).
