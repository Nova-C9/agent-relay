import asyncio
import json

import pytest

from agent_relay.adapters.codex_exec import CodexExecAdapter
from agent_relay.adapters.codex_gui import CodexGuiAdapter
from agent_relay.models import SessionConfig, Task


def test_exec_new_and_resume(cli, mock_cmd):
    cli("bind", "coder", "--adapter", "codex_exec", "--options", json.dumps({"binary": mock_cmd}))
    for prompt in ("中文 ✓", "second turn"):
        result = cli("run", "--to", "coder", "--prompt", prompt, "--timeout", "5")
        assert result["final_answer"] == prompt
        assert result["raw_event_count"] == 5
        assert result["status"] == "completed"


def test_exec_failed_turn_and_final_phase(cli, tmp_path, mock_cmd):
    cli("bind", "temp", "--adapter", "codex_exec", "--options",
        json.dumps({"binary": mock_cmd, "extra_args": ["--ephemeral"]}))
    result = cli("run", "--to", "temp", "--prompt", "phased")
    assert result["final_answer"] == "correct"
    sessions = json.loads((tmp_path / ".agent-relay/sessions.json").read_text())
    assert sessions["agents"]["temp"]["thread_id"] is None
    failed = cli("run", "--to", "temp", "--prompt", "fail-turn", ok=False)
    assert "mock turn failure" in failed["error"]


def test_gui_cli_discovers_and_persists_path(cli, tmp_path, mock_cmd):
    logs = tmp_path / "logs"
    logs.mkdir()
    path = logs / "rollout-good.jsonl"
    path.write_text('{"type":"session_meta","payload":{"id":"gui-thread"}}\n', encoding="utf-8")
    (tmp_path / "case").write_text("turn_complete direct")
    cli("bind", "gui", "--adapter", "codex_gui", "--thread-id", "gui-thread",
        "--options", json.dumps({"sessions_dir": str(logs), "binary": mock_cmd}))
    assert cli("run", "--to", "gui", "--prompt", "hello", "--timeout", 5)["final_answer"] == "direct ✓"
    bindings = json.loads((tmp_path / ".agent-relay/sessions.json").read_text(encoding="utf-8"))
    assert bindings["agents"]["gui"]["rollout_path"] == str(path)


@pytest.mark.parametrize(("case", "answer"), [
    ("task_complete direct", "direct ✓"),
    ("turn.completed", "fallback ✓"),
    ("turn_complete prompt-file-case", "fallback ✓"),
])
def test_gui_queue_and_rollout(store, mock_cmd, case, answer):
    logs = store.workspace / "logs"
    logs.mkdir()
    path = logs / "rollout-good.jsonl"
    for name, thread in [(path, "gui-thread"), (logs / "rollout-other.jsonl", "someone-else")]:
        meta = {"type": "session_meta", "payload": {"id": thread}}
        name.write_text(json.dumps(meta) + '\n{"type":"old"}\n', encoding="utf-8")
    (store.workspace / "case").write_text(case)
    session = SessionConfig("codex_gui", str(store.workspace), "gui-thread",
                            options={"binary": mock_cmd, "sessions_dir": str(logs)})
    task = Task("ui", "文" * 9000 if "file-case" in case else "hello", 5)
    store.bind("ui", session)
    store.create(task)
    raw = []
    adapter = CodexGuiAdapter(store.root)
    assert asyncio.run(adapter.health_check(session))
    result = asyncio.run(adapter.run_task(task, session, raw.append))
    assert result.final_answer == answer
    assert result.raw_event_count == len(raw) == 8
    assert session.rollout_path == str(path)
    assert not any(e.get("type") == "old" for e in raw)
