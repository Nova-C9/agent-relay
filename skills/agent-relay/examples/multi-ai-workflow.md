# Example: Iterative Model Accuracy & Speed Optimization (Antigravity ↔ Codex)

This walkthrough demonstrates a real-world multi-AI engineering loop where **Antigravity** acts as the architect/reviewer and **Codex** executes benchmarks, code edits, and regression tests in the target workspace.

## Step 1 — Bind the Target Workspace

```bash
agent-relay --workspace ./my-model init
agent-relay --workspace ./my-model bind codex --adapter codex_gui --thread-id <CODEX_THREAD_ID>
```

## Step 2 — Baseline Verification (Read-Only)

Antigravity dispatches a read-only baseline benchmark as a background task and suspends until woken up:

```bash
agent-relay --workspace ./my-model run \
  --to codex \
  --prompt "Run the baseline benchmark, save accuracy & timing metrics to .agent-relay/artifacts/baseline.json, and do not modify source files." \
  --timeout 300
```

When Codex finishes, `agent-relay` exits with JSON:

```json
{
  "ok": true,
  "task_id": "t_001",
  "status": "completed",
  "final_answer": "Baseline complete: end-to-end 12.40s, solver loop 9.85s, RMSE 1.52e-3.",
  "artifacts": [".agent-relay/artifacts/baseline.json"]
}
```

## Step 3 — Architecture Review & Optimization Plan

Antigravity reads `.agent-relay/artifacts/baseline.json` and the solver source code, writes a targeted optimization specification to `.agent-relay/artifacts/opt_plan.md`, and hands it back to Codex:

```bash
agent-relay --workspace ./my-model run \
  --to codex \
  --prompt-file .agent-relay/artifacts/opt_plan.md \
  --context-from t_001 \
  --timeout 600
```

## Step 4 — Parallel Independent Review (Optional)

Once Codex returns `t_002` with the code diff and new benchmark numbers, Antigravity can dispatch an independent reviewer (e.g., `claude_code`) in parallel with a regression test runner:

```bash
agent-relay --workspace ./my-model dispatch --to claude-review --prompt "Audit numerical stability and conservation laws." --context-from t_002
agent-relay --workspace ./my-model dispatch --to codex --prompt "Run extended boundary-condition regression suite." --context-from t_002
agent-relay --workspace ./my-model wait --task-id <t_rev>,<t_reg> --mode all --timeout 600
```
