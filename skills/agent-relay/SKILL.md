---
name: agent-relay
description: >-
  Cross-platform, event-driven multi-AI CLI orchestration skill. Use when the
  user asks to delegate tasks from Antigravity/Gemini to Codex (CLI or live
  Desktop GUI session), Claude Code, or other local AI CLIs, run parallel
  multi-AI fan-out/fan-in workflows, or hand off structured artifacts between
  agents without polling or sleep loops.
---

# agent-relay — Cross-Platform Multi-AI Orchestration

Use `agent-relay` to command local AI agents (`codex_exec`, `codex_gui`, `claude_code`, `generic_cli`) from any workspace on Windows, macOS, or Linux with **zero polling** and **native async wake-up**.

## Prerequisites & Verification

Verify `agent-relay` is installed before dispatching:

```bash
agent-relay --help
```

If not installed, install from the repository root:

```bash
python -m pip install -e ".[dev]"
```

## Core Workflow

### 1. Initialize Workspace & Bind Agents

Initialize `.agent-relay/` in the target project directory (idempotent — preserves existing bindings and tasks):

```bash
agent-relay --workspace <PROJECT_DIR> init
```

Choose the appropriate adapter:

- **Codex CLI (`codex_exec`, recommended default)** — runs `codex exec --json -` and automatically persists `thread_id` for `exec resume`:
  ```bash
  agent-relay --workspace <PROJECT_DIR> bind codex-main --adapter codex_exec --options-file options.json
  ```
- **Codex Desktop GUI (`codex_gui`, zero-friction auto-discover & auto-create)** — **do NOT ask the user for a Thread ID upfront**. First run `agent-relay --workspace <PROJECT_DIR> discover`:
  - If an existing Codex session matches the project (`1` match, or clear latest match), bind automatically with `--auto-discover` (only ask the user to choose if multiple unrelated active threads exist and intent is ambiguous):
    ```bash
    agent-relay --workspace <PROJECT_DIR> bind codex-gui --adapter codex_gui --auto-discover
    ```
  - If no session exists yet (or the user wants a brand-new session visible in Codex Desktop), bind with `--auto-create` (add `--launch-app` to also open Codex Desktop):
    ```bash
    agent-relay --workspace <PROJECT_DIR> bind codex-gui --adapter codex_gui --auto-create --launch-app
    ```
  - You can also combine both (`--auto-discover --auto-create`) to automatically attach to an existing project session or create a new one if none exists.
- **Claude Code (`claude_code`)** — runs `claude -p --output-format stream-json --verbose` and persists session ID for `--resume`:
  ```bash
  agent-relay --workspace <PROJECT_DIR> bind claude-review --adapter claude_code
  ```
- **Gemini CLI (`gemini_cli`)** — runs `gemini -p --output-format stream-json` and persists session ID for `--resume`:
  ```bash
  agent-relay --workspace <PROJECT_DIR> bind gemini-arch --adapter gemini_cli
  ```
- **OpenAI-Compatible HTTP / Ollama / DeepSeek / Qwen (`openai_http`)** — zero-dependency HTTP adapter with local multi-turn history under `.agent-relay/chats/`:
  ```bash
  agent-relay --workspace <PROJECT_DIR> bind local-llm --adapter openai_http --options-file ollama.json
  ```
- **Any other CLI (`generic_cli`)** — configured via `cmd_template`, `output_mode` (`text` | `json` | `jsonl`), and `result_jmespath`. See [protocol.md](./references/protocol.md).

> **Windows PowerShell 5.1 tip**: Prefer `--options-file options.json` over inline JSON strings to avoid quote-stripping issues.

### 2. Single-Task Async Handoff (Zero-Polling Wake-Up)

Run `agent-relay run` as an **asynchronous background command** and stop calling tools. When the target AI finishes, `agent-relay` prints a single UTF-8 JSON object to `stdout` and exits, automatically waking up the host agent:

```bash
agent-relay --workspace <PROJECT_DIR> run --to codex-main --prompt "Run baseline tests and report summary" --timeout 300
```

For long prompts or specs, pass a file instead of inline text (prevents Windows 8191-char CLI limits and saves tokens):

```bash
agent-relay --workspace <PROJECT_DIR> run --to codex-main --prompt-file .agent-relay/artifacts/spec.md --timeout 600
```

### 3. Parallel Fan-Out & Fan-In (Multi-AI Collaboration)

Dispatch multiple tasks synchronously (each returns immediately with a `task_id`), then block on a single background `wait` command:

```bash
agent-relay --workspace <PROJECT_DIR> dispatch --to codex-main --prompt-file .agent-relay/artifacts/backend_spec.md
agent-relay --workspace <PROJECT_DIR> dispatch --to claude-review --prompt-file .agent-relay/artifacts/review_spec.md
agent-relay --workspace <PROJECT_DIR> wait --task-id <TASK_ID_1>,<TASK_ID_2> --mode all --timeout 600
```

- Use `--mode all` to wait until every listed task reaches a terminal state.
- Use `--mode any` to wake up as soon as the first task finishes.
- Pass `--context-from <UPSTREAM_TASK_ID>` to inject an upstream task's summary and resolved artifact paths into a downstream task.

### 4. Artifact-First Handoff Rule

Never paste huge diffs, logs, or full files between agents. Instruct the worker AI to write deliverables under `.agent-relay/artifacts/` (or workspace files) and return a compact JSON envelope:

```json
{"final_answer": "Optimized flux kernel: 48.2s -> 4.6s, pytest 18/18 passed.", "artifacts": [".agent-relay/artifacts/bench_report.json"]}
```

### 5. Cloud Agent Mailbox Bridge (Optional — e.g., OpenAI Dot / Remote Agents)

When collaborating with a cloud-hosted persistent agent (such as OpenAI Dot with local device access) that has no local CLI queue, use a **one-way append-only Markdown mailbox** in a shared directory (e.g., `<BRIDGE_DIR>/PROTOCOL.md`, `to_dot.md`, `from_dot.md`, `artifacts/`):

- Local host agent (Antigravity / Codex) **only appends** timestamped summaries + artifact paths to `to_dot.md` (never overwrites `from_dot.md`).
- Cloud agent **only appends** tasks/reports/replies (`reply_to: <msg_id>`) to `from_dot.md`.
- Large files, logs, and images go into `<BRIDGE_DIR>/artifacts/` and are referenced by path.

### 6. Direction & Anti-Loop Governance (Manual Reverse Delegation)

To prevent uncontrolled agent-to-agent ping-pong loops and keep the user in control:

- **Default forward flow (Automated)**: The host agent (e.g., Antigravity / Gemini) plans, dispatches implementation/testing tasks to worker agents (e.g., Codex / Claude Code), and reviews returned artifacts.
- **Reverse flow (Manual / User-Initiated ONLY)**: Worker agents (or cloud agents via mailbox) should **not** automatically trigger or command the host/reviewer agent on their own. When reverse consultation or handback is needed, the worker writes a concise request or artifact and waits for the **user to manually trigger** the review or follow-up.

### 7. Status, Diagnostics, Recovery & Cancellation

- Environment self-check: `agent-relay --workspace <PROJECT_DIR> doctor`
- Check task state: `agent-relay --workspace <PROJECT_DIR> status [--task-id <ID>]`
- Recover orphaned tasks after unexpected worker crash: `agent-relay --workspace <PROJECT_DIR> recover [--dry-run]`
- Cancel a running task (cleans up the entire OS process tree): `agent-relay --workspace <PROJECT_DIR> cancel --task-id <ID>`
- Inspect worker stderr logs: `.agent-relay/logs/<task_id>.log`

## References & Examples

- Detailed CLI contracts, adapter options, and Windows/sandbox notes: [references/protocol.md](./references/protocol.md)
- End-to-end multi-AI optimization workflow example: [examples/multi-ai-workflow.md](./examples/multi-ai-workflow.md)
