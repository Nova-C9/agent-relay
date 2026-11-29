import asyncio
import json
import sys
from pathlib import Path

from agent_relay.adapters import adapter_for
from agent_relay.adapters.codex_gui import discover_codex_sessions
from agent_relay.cli import execute, parser
from agent_relay.models import SessionConfig, Task
from agent_relay.store import Store


def _write_rollout(path: Path, thread_id: str, cwd: Path, preview: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        json.dumps({"type": "session_meta", "payload": {"id": thread_id, "cwd": str(cwd), "source": "vscode"}}),
        json.dumps({"type": "event_msg", "payload": {"type": "user_message", "message": preview}}),
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_discover_and_bind_auto_discover(tmp_path):
    sessions_dir = tmp_path / "codex_sessions"
    proj_a = tmp_path / "proj_a"
    proj_b = tmp_path / "proj_b"
    proj_a.mkdir()
    proj_b.mkdir()

    _write_rollout(sessions_dir / "rollout-other.jsonl", "tid_other", proj_b, "other project task")
    _write_rollout(sessions_dir / "rollout-a.jsonl", "tid_proj_a", proj_a, "optimize mesh solver")

    found = discover_codex_sessions(workdir=proj_a, sessions_dir=sessions_dir)
    assert len(found) == 1
    assert found[0]["thread_id"] == "tid_proj_a"
    assert "optimize mesh solver" in found[0]["preview"]

    disc = execute(parser().parse_args([
        "--workspace", str(proj_a), "discover", "--sessions-dir", str(sessions_dir),
    ]))
    assert disc["ok"] is True
    assert disc["sessions"][0]["thread_id"] == "tid_proj_a"

    execute(parser().parse_args(["--workspace", str(proj_a), "init"]))
    bound = execute(parser().parse_args([
        "--workspace", str(proj_a), "bind", "codex-a",
        "--adapter", "codex_gui", "--auto-discover",
        "--options", json.dumps({"sessions_dir": str(sessions_dir)}),
    ]))
    assert bound["ok"] is True
    assert bound["discovered"] is True
    assert bound["session"]["thread_id"] == "tid_proj_a"


def test_codex_gui_auto_create_bootstraps_session(tmp_path):
    fake = tmp_path / "fake_codex.py"
    sessions_dir = tmp_path / "sessions"
    sessions_dir.mkdir()
    fake.write_text(
        "import json, pathlib, sys\n"
        "if 'exec' in sys.argv:\n"
        "    prompt = sys.stdin.read().strip()\n"
        "    tid = 'tid_auto_created_01'\n"
        "    p = pathlib.Path(sys.argv[sys.argv.index('--sdir') + 1]) / 'rollout-auto.jsonl'\n"
        "    p.write_text(json.dumps({'type': 'session_meta', 'payload': {'id': tid, 'cwd': str(pathlib.Path.cwd())}}) + '\\n', encoding='utf-8')\n"
        "    print(json.dumps({'type': 'thread.started', 'thread_id': tid}), flush=True)\n"
        "    print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': f'auto:{prompt}'}}), flush=True)\n"
        "    print(json.dumps({'type': 'turn.completed'}), flush=True)\n",
        encoding="utf-8",
    )
    store = Store(tmp_path)
    store.init()
    session = SessionConfig(
        "codex_gui",
        str(tmp_path),
        options={
            "auto_create": True,
            "sessions_dir": str(sessions_dir),
            "binary": [sys.executable, str(fake)],
            "extra_args": ["--sdir", str(sessions_dir)],
        },
    )
    adapter = adapter_for("codex_gui", store.root)
    assert asyncio.run(adapter.health_check(session)) is True

    res = asyncio.run(adapter.run_task(Task("cx", "hello auto", 20), session))
    assert res.final_answer == "auto:hello auto"
    assert session.thread_id == "tid_auto_created_01"
    assert session.rollout_path and Path(session.rollout_path).name == "rollout-auto.jsonl"
