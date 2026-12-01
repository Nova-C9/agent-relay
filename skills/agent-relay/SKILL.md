---
name: agent-relay
description: >-
  Cross-platform, event-driven multi-AI CLI orchestration skill (`agent-relay`).
  Use when delegating tasks from Antigravity/Gemini to Codex (CLI or live
  Desktop GUI), Claude Code, Gemini CLI, or OpenAI-compatible HTTP models,
  running parallel fan-out/fan-in workflows, or handing off structured
  artifacts without polling.
---

# agent-relay — Precision Multi-AI Orchestration

Orchestrate local AI agents (`codex_exec`, `codex_gui`, `claude_code`, `gemini_cli`, `openai_http`, `generic_cli`) with **zero polling**, **minimal turns**, and **high accuracy**.

## 1. Smart Fast-Path (Minimize Turns & Quota)

Do **not** waste turns running `--help`, `doctor`, `init`, `discover`, or `bind` if the role is already configured:

1. **Already bound?** If `.agent-relay/sessions.json` already contains the target role, go straight to Step 2 (`agent-relay run` or `dispatch`) in **1 tool call**.
2. **First-time setup in a workspace** (combine into 1 shell call):
   - **Existing Codex Desktop session (`codex_gui`)** — never ask the user for a Thread ID upfront. Run `discover` first; if 1 clear match exists, bind with `--auto-discover` (only ask the user if multiple unrelated active threads cause genuine ambiguity):
     ```bash
     agent-relay --workspace <DIR> init && agent-relay --workspace <DIR> bind codex --adapter codex_gui --auto-discover
     ```
   - **New session visible in Codex Desktop**: add `--auto-create --launch-app` (or combine `--auto-discover --auto-create`).
   - **Headless / silent background (`codex_exec`, `claude_code`, `gemini_cli`, `openai_http`)**:
     ```bash
     agent-relay --workspace <DIR> init && agent-relay --workspace <DIR> bind <ROLE> --adapter <ADAPTER> [--options-file opts.json]
     ```

## 2. Precision Dispatch & Smart Timeouts

Run `agent-relay run` as an **async background command** and stop calling tools until woken up automatically:

```bash
agent-relay --workspace <DIR> run --to <ROLE> --prompt-file <SPEC_FILE> --timeout <SEC>
```

- **Size `--timeout` by workload** to prevent false timeouts and duplicate work:
  - Quick check / small edit: `300`
  - Feature / unit test suite: `1800`
  - Heavy build / simulation / full benchmark: `7200`
- **High-signal, compact prompts (quality without bloat)**:
  - Never paste large files, diffs, or logs inline; reference exact file paths and line ranges.
  - Every task brief must still include 4 essentials: **Goal**, **Target Files/Scope**, **Hard Constraints**, and **Exact Verification Command + Expected Artifact Path**.
  - Ask the worker to write detailed evidence/reports to `.agent-relay/artifacts/` and return a compact JSON envelope:
    ```json
    {"final_answer": "Root cause + key metrics + pass/fail", "artifacts": [".agent-relay/artifacts/report.md"]}
    ```
- **Parallel fan-out / fan-in**: call `dispatch` for each independent role, then block on a single background `agent-relay wait --task-id <ID1>,<ID2> --mode all|any --timeout <SEC>`. Use `--context-from <UPSTREAM_ID>` for staged handoffs.

## 3. Anti-Duplicate Timeout & Governance Rules

- **Never blindly resend after a `codex_gui` timeout**: Codex Desktop may still be running or may have already written its deliverable. Check the expected artifact/status (or run `agent-relay recover` if the worker died) before deciding whether to re-dispatch.
- **Role isolation**: Use distinct role names per unrelated task in the same workspace (`codex-backend` vs `codex-bench`) to prevent cross-talk.
- **Manual reverse delegation (anti-loop)**: Host agent (e.g., Antigravity/Gemini) plans, dispatches, and reviews; worker agents must **never** auto-trigger the host agent in reverse — reverse requests wait for explicit user approval.

## 4. Reference & Troubleshooting

- Diagnostics: `agent-relay doctor` | Recovery: `agent-relay recover [--dry-run]` | Cancel: `agent-relay cancel --task-id <ID>` | Logs: `.agent-relay/logs/<task_id>.log`
- Full JSON schemas, adapter options (`openai_http`, `generic_cli`, plugins), and Windows notes: [references/protocol.md](./references/protocol.md)
- End-to-end example: [examples/multi-ai-workflow.md](./examples/multi-ai-workflow.md)
