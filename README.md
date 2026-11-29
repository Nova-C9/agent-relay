# agent-relay

> Cross-platform, event-driven, zero-polling local multi-AI CLI orchestrator and Agent Skill (Windows / macOS / Linux, Python 3.11+).

**[English](README.md) | [简体中文](README.zh-CN.md)**

[![CI](https://img.shields.io/badge/CI-Windows%20%7C%20macOS%20%7C%20Linux-blue)](.github/workflows/tests.yml)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

---

## Why `agent-relay`?

Modern AI workflows often combine multiple specialized agents—for example, letting **Antigravity / Gemini** handle architecture and code review, delegating implementation and benchmarking to **Codex**, and running parallel audits with **Claude Code** or a local **Ollama** model. Ad-hoc glue scripts usually break down because they:

- rely on `sleep` polling loops that waste tokens and add latency;
- depend on OS-specific APIs (such as macOS-only `kqueue`) that fail on Windows or Linux;
- lack atomic state management, process-tree cleanup, and concurrency guards when running tasks in parallel.

**`agent-relay`** solves this with **native OS file-change notifications (`watchfiles`) + structured CLI streams + blocking exit wake-up**:

- **Truly Cross-Platform**: Works natively on Windows (`ReadDirectoryChangesW` + Job Object tree cleanup + `CREATE_NO_WINDOW` silent execution), macOS (`FSEvents`), and Linux (`inotify`).
- **Zero-Polling Async Wake-Up**: Run `agent-relay run` or `wait` as a background command and suspend. When the target AI finishes, `agent-relay` prints a single strict UTF-8 JSON object to `stdout` and exits, automatically waking up the host agent.
- **Dual Codex Modes**: Supports both headless `codex exec --json / resume` and live desktop GUI sync (`codex queue` + `rollout-*.jsonl` watching) so you can watch Codex work in real time.
- **Broad Model Ecosystem**: Built-in adapters for `codex_exec`, `codex_gui`, `claude_code`, `gemini_cli`, `openai_http` (Ollama / vLLM / DeepSeek / Qwen / OpenAI with zero extra dependencies), `generic_cli`, plus dynamic third-party plugin discovery via Python `entry_points`.
- **Artifact-First Handoff**: Large diffs, specs, and logs stay on disk under `.agent-relay/artifacts/`; agents exchange compact summaries and file paths to save tokens.
- **Built-in Agent Skill**: Ships with [`skills/agent-relay/SKILL.md`](skills/agent-relay/SKILL.md) ready for Antigravity, Codex, and Claude Code.

---

## Architecture

```mermaid
flowchart LR
    Host["Host Agent\n(Antigravity / Gemini / etc.)"] --> CLI["agent-relay CLI\n(Single-line JSON / Exit Wake-Up)"]
    CLI --> Core["Orchestrator Core\n(State Machine / File Lock / Audit Log / Tree Cleanup)"]
    Core --> A1["codex_exec\ncodex exec --json / resume"]
    Core --> A2["codex_gui\ncodex queue + watchfiles"]
    Core --> A3["claude_code / gemini_cli\nstream-json + --resume"]
    Core --> A4["openai_http / generic_cli\nOllama / DeepSeek / Custom CLI"]
```

---

## Quick Start

### 1. Install CLI (Python 3.11+)

```bash
git clone https://github.com/Nova-C9/agent-relay.git
cd agent-relay
python -m pip install -e ".[dev]"
python -m pytest -v
agent-relay doctor
```

> Install and sign in to any vendor CLI you plan to use (`codex`, `claude`, `gemini`, etc.) independently on your machine.

### 2. Install as an Agent Skill (Recommended)

This repository includes a standard skill package under [`skills/agent-relay/`](skills/agent-relay/SKILL.md):

```text
skills/agent-relay/
├── SKILL.md                        # Main skill instructions & trigger rules
├── references/protocol.md          # JSON output contract, adapter options & troubleshooting
└── examples/multi-ai-workflow.md   # End-to-end iterative optimization example
```

- **Antigravity Global (Windows PowerShell)**:
  ```powershell
  Copy-Item -Recurse -Force .\skills\agent-relay "$HOME\.gemini\config\skills\agent-relay"
  ```
- **macOS / Linux Global**:
  ```bash
  mkdir -p ~/.gemini/config/skills
  cp -r ./skills/agent-relay ~/.gemini/config/skills/agent-relay
  ```
- **Per-Project Workspace**: Copy `skills/agent-relay` to `<PROJECT>/.agents/skills/agent-relay`.

### 3. One-Line Prompts in Antigravity (Multi-Task Role Isolation)

When running multiple unrelated tasks in the same workspace, give each task its own role name (e.g. `codex-backend` vs `codex-bench`) to keep sessions strictly isolated:

- **Mode A — Fresh Headless Codex Session (`codex_exec`, simplest)**:
  ```markdown
  Read `.agents/skills/agent-relay/SKILL.md`. Bind role `codex-worker` with `codex_exec`, then run the following task asynchronously via `agent-relay run --to codex-worker` and wait for automatic wake-up:
  - <your task>
  ```
- **Mode B — Live Codex Desktop Window (`codex_gui`, zero-friction auto-discover & auto-create)**:
  No need to manually ask for a Thread ID! Send directly to Antigravity:
  ```markdown
  Read `.agents/skills/agent-relay/SKILL.md`. Bind role `codex-gui` with `codex_gui` (`--auto-discover --auto-create --launch-app`), then dispatch the following task asynchronously via `agent-relay run --to codex-gui`:
  - <your task>
  ```
  *(Automatically attaches to an existing Codex session for the workspace, or bootstraps a brand-new one if none exists; only asks you to pick if multiple ambiguous active threads exist.)*

### 4. First CLI Smoke Test

```bash
agent-relay init
agent-relay bind coder --adapter codex_exec --options-file options.json
agent-relay run --to coder --prompt "Reply with only the number 4 and do not edit files" --timeout 90
```

Example `options.json` (prefer `--options-file` on Windows PowerShell 5.1 to avoid quote stripping):
```json
{
  "sandbox": "read-only",
  "extra_args": ["--skip-git-repo-check"]
}
```

---

## CLI Reference

Every command operates on the current directory by default (override via `--workspace PATH` before the subcommand or `AGENT_RELAY_WORKSPACE`). `stdout` always emits **strictly one UTF-8 JSON object**; adapter `stderr` is saved to `.agent-relay/logs/<task_id>.log`.

| Command | Description |
| --- | --- |
| `agent-relay init` | Initialize `.agent-relay/` (idempotent; preserves existing bindings and tasks) |
| `agent-relay bind NAME --adapter TYPE` | Register or update an agent role (`--workdir`, `--thread-id`, `--rollout-path`, `--options-file`) |
| `agent-relay run --to NAME --prompt TEXT` | Dispatch and block until completion (`--prompt-file`, `--file`, `--context-from`, `--timeout`, `--retries`) |
| `agent-relay dispatch --to NAME ...` | Persist task, launch detached silent worker, and return `task_id` immediately (Fan-out) |
| `agent-relay wait --task-id ID1,ID2 --mode all\|any` | Event-driven wait for one or more tasks to reach a terminal state (Fan-in) |
| `agent-relay status [--task-id ID]` | Inspect one task or list all tasks |
| `agent-relay cancel --task-id ID` | Cancel a running task and terminate its entire OS process tree |
| `agent-relay doctor` | One-command JSON diagnostics (OS, Python, `watchfiles`, CLIs, bound agent health) |
| `agent-relay discover [--workdir PATH]` | Auto-discover existing local Codex sessions for a workspace (with previews) |
| `agent-relay recover [--dry-run]` | Detect dead worker PIDs, mark orphaned tasks `abandoned`, and release session locks |

---

## Parallel Fan-Out / Fan-In & Artifact Handoff

```powershell
# 1. Dispatch two agents in parallel
$a = agent-relay dispatch --to coder --prompt-file .agent-relay/artifacts/spec.md | ConvertFrom-Json
$b = agent-relay dispatch --to reviewer --prompt-file .agent-relay/artifacts/spec.md | ConvertFrom-Json

# 2. Event-driven wait for both to finish
agent-relay wait --task-id "$($a.task_id),$($b.task_id)" --mode all --timeout 600

# 3. Pass upstream summary & resolved artifact paths to downstream review
agent-relay run --to reviewer --prompt "Verify implementation against spec" --context-from $a.task_id
```

Workers can return plain text or a structured artifact envelope:
```json
{"final_answer": "Refactoring complete; all 34 tests pass.", "artifacts": [".agent-relay/artifacts/report.md"]}
```

---

## Supported Adapters

| Adapter | Transport | Highlights |
| --- | --- | --- |
| `codex_exec` | `codex exec --json -` / `exec resume` | Persists `thread_id` automatically; rock-solid default |
| `codex_gui` | `codex queue` + `watchfiles` on `rollout-*.jsonl` | Keeps live Desktop GUI session; records byte offset before queueing |
| `claude_code` | `claude -p --output-format stream-json --verbose` | Persists `session_id` and resumes via `--resume` |
| `gemini_cli` | `gemini -p --output-format stream-json` | Persists `session_id` and resumes via `--resume` |
| `openai_http` | Stdlib HTTP to `/v1/chat/completions` (zero extra deps) | Connects Ollama, vLLM, DeepSeek, Qwen, or OpenAI with local multi-turn history |
| `generic_cli` | Custom `cmd_template` + `text/json/jsonl` + `JMESPath` | Zero-code adapter for Aider, OpenCode, or custom scripts |
| Plugins | Python `entry_points("agent_relay.adapters")` | Install community adapters via `pip install` |

See [`skills/agent-relay/references/protocol.md`](skills/agent-relay/references/protocol.md) for full adapter schemas, and [ROADMAP.md](ROADMAP.md) / [CHANGELOG.md](CHANGELOG.md) for release history and upcoming features.

---

## License & Trademark Notice

- Released under the [MIT License](LICENSE). All source code, tests, and skill documentation are original work.
- Runtime dependencies use permissive open-source licenses: `watchfiles` (MIT), `jmespath` (MIT), `portalocker` (BSD-3-Clause), `pywin32` (PSF-2.0).
- Antigravity, Gemini, Codex, Claude Code, and other product names mentioned in this repository are trademarks of their respective owners. This project is an independent open-source community tool and is not affiliated with or endorsed by Google, OpenAI, or Anthropic.
