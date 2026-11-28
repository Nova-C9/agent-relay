# Changelog

All notable changes to `agent-relay` will be documented in this file.

## [0.1.0] - 2026-11-28

### Added
- Cross-platform, event-driven multi-AI CLI orchestrator (`init`, `bind`, `run`, `dispatch`, `wait`, `status`, `cancel`).
- Four pluggable adapters: `codex_exec`, `codex_gui` (zero-polling `watchfiles` rollout JSONL watcher), `claude_code`, and `generic_cli`.
- Parallel fan-out/fan-in orchestration (`--mode all|any`), `--context-from` artifact handoff, and full OS process-tree cleanup on Windows/macOS/Linux.
- Optional MCP tool registration hook (`agent_relay.mcp_server.register_tools`).
- Agent Skill package under `skills/agent-relay/` (`SKILL.md`, `references/protocol.md`, `examples/multi-ai-workflow.md`) for Antigravity, Codex, and Claude Code.
- Cross-platform GitHub Actions CI workflow (`.github/workflows/tests.yml`).
