# agent-relay Protocol & Adapter Reference

## Output Contract

Every CLI command writes **strictly one UTF-8 JSON object** to `stdout` (including `--help` and argument errors). All adapter stderr output is captured in `.agent-relay/logs/<task_id>.log`.

### Standard Task Result Envelope

```json
{
  "ok": true,
  "task_id": "t_00000000000000000000000000000001",
  "correlation_id": "corr_00000000000000000000000000000001",
  "agent": "codex-main",
  "status": "completed",
  "duration_ms": 11544,
  "attempt": 1,
  "final_answer": "ACK_OK",
  "artifacts": [],
  "raw_event_count": 6,
  "error": null
}
```

- Exit code `0` corresponds to `ok: true`.
- Non-zero exit code is returned on `failed`, `cancelled`, `timeout`, or `wait_timeout`.

## Adapter Options

### `codex_exec`
```json
{
  "binary": "codex",
  "sandbox": "read-only",
  "extra_args": ["--skip-git-repo-check"]
}
```
- `sandbox`: `"read-only"` | `"workspace-write"` | `"danger-full-access"`.
- First run invokes `codex exec --json -` and stores the returned `thread_id` into `.agent-relay/sessions.json`.
- Subsequent runs invoke `codex exec resume <thread_id> --json -`.

### `codex_gui`
```json
{
  "binary": "codex",
  "sessions_dir": "~/.codex/sessions"
}
```
- Requires `--thread-id <UUID>` of an existing Codex Desktop session.
- Auto-discovers the matching `rollout-*.jsonl` by checking `session_meta.payload.id` on line 1 (or override with `--rollout-path`).
- Records byte offset **before** calling `codex queue --thread <ID> --message <TEXT>`, then watches the parent directory via `watchfiles` (`ReadDirectoryChangesW` on Windows, `FSEvents` on macOS, `inotify` on Linux) until the correlated turn emits `task_complete` / `turn.completed` / `turn_complete`.

### `claude_code`
```json
{
  "binary": "claude",
  "extra_args": []
}
```
- Runs `claude -p --output-format stream-json --verbose` via `stdin`; persists `session_id` and passes `--resume` on follow-up turns.

### `generic_cli`
```json
{
  "cmd_template": ["my-agent", "--input", "{prompt_file}", "--format", "jsonl"],
  "output_mode": "jsonl",
  "result_jmespath": "answer"
}
```
- Supported placeholders: `{prompt_file}`, `{prompt}`, `{task_id}`, `{correlation_id}`, `{thread_id}`, `{workdir}`.

## State Layout (`.agent-relay/`)

```text
.agent-relay/
├── sessions.json          # Agent role -> adapter & thread_id bindings
├── events.jsonl           # Append-only audit log
├── tasks/<task_id>.json   # Atomic task snapshots
├── prompts/<task_id>.md   # Full UTF-8 prompts
├── logs/<task_id>.log     # Worker stderr logs
└── artifacts/             # Shared specs, diffs, benchmark reports
```

## Sandbox & Cross-Platform Notes

1. **Host Sandbox**: If the host agent runs shell commands inside a network/filesystem sandbox, invoking external CLIs (`codex`, `claude`) or reading `~/.codex/sessions/` requires running the command outside the sandbox or whitelisting those paths.
2. **Process Tree Cleanup**: On timeout or `cancel`, Windows terminates the full process tree via `CREATE_NEW_PROCESS_GROUP` + Job Object + `taskkill /F /T /PID`; POSIX uses `start_new_session=True` + `os.killpg`.
3. **Concurrency Guard**: Dispatching two overlapping tasks to the same bound role or `thread_id` is rejected with the active `task_id` to prevent cross-turn corruption.
