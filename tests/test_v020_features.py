import asyncio
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from agent_relay.adapters import adapter_for, discover_adapters
from agent_relay.adapters.base import BaseAdapter
from agent_relay.cli import execute, parser
from agent_relay.models import SessionConfig, Task, TaskResult
from agent_relay.store import Store


def test_gemini_cli_new_and_resume(tmp_path):
    fake = tmp_path / "fake_gemini.py"
    fake.write_text(
        "import json, sys\n"
        "prompt = sys.stdin.read()\n"
        "resumed = '--resume' in sys.argv\n"
        "sid = sys.argv[sys.argv.index('--resume') + 1] if resumed else 'gem_sess_001'\n"
        "print(json.dumps({'type': 'init', 'session_id': sid}), flush=True)\n"
        "print(json.dumps({'type': 'message', 'role': 'assistant', 'content': 'part1 '}), flush=True)\n"
        "print(json.dumps({'type': 'result', 'status': 'success', 'response': f'resumed={resumed}:{prompt.strip()}'}), flush=True)\n",
        encoding="utf-8",
    )
    store = Store(tmp_path)
    store.init()
    session = SessionConfig("gemini_cli", str(tmp_path), options={"binary": [sys.executable, str(fake)]})
    adapter = adapter_for("gemini_cli", store.root)

    res1 = asyncio.run(adapter.run_task(Task("gem", "hello gemini", 20), session))
    assert res1.final_answer == "resumed=False:hello gemini"
    assert session.thread_id == "gem_sess_001"

    res2 = asyncio.run(adapter.run_task(Task("gem", "second turn", 20), session))
    assert res2.final_answer == "resumed=True:second turn"


def test_openai_http_multiturn_and_artifacts(tmp_path, monkeypatch):
    received = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            received.append({"auth": self.headers.get("Authorization"), "body": body})
            n_msgs = len(body["messages"])
            if n_msgs == 2:
                content = json.dumps({"final_answer": f"turn1:{body['model']}", "artifacts": ["out.txt"]})
            else:
                content = f"turn2:history={n_msgs}"
            resp = json.dumps({"choices": [{"message": {"role": "assistant", "content": content}}]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        monkeypatch.setenv("TEST_RELAY_API_KEY", "secret-token-xyz")
        store = Store(tmp_path)
        store.init()
        session = SessionConfig(
            "openai_http",
            str(tmp_path),
            options={
                "base_url": f"http://127.0.0.1:{port}/v1",
                "model": "qwen2.5-coder:14b",
                "api_key_env": "TEST_RELAY_API_KEY",
                "system_prompt": "You are concise.",
            },
        )
        adapter = adapter_for("openai_http", store.root)
        assert asyncio.run(adapter.health_check(session)) is True

        r1 = asyncio.run(adapter.run_task(Task("local-llm", "first", 20), session))
        assert r1.final_answer == "turn1:qwen2.5-coder:14b"
        assert r1.artifacts == ["out.txt"]
        assert session.thread_id and session.thread_id.startswith("http_")
        assert received[0]["auth"] == "Bearer secret-token-xyz"

        r2 = asyncio.run(adapter.run_task(Task("local-llm", "second", 20), session))
        assert r2.final_answer == "turn2:history=4"
    finally:
        server.shutdown()
        server.server_close()


def test_entry_point_plugin_discovery(monkeypatch, tmp_path):
    class DummyPluginAdapter(BaseAdapter):
        async def _run_task(self, task, session, on_event):
            return TaskResult("plugin_ok", [], 1)

    class FakeEP:
        name = "dummy_plugin"

        def load(self):
            return DummyPluginAdapter

    monkeypatch.setattr("agent_relay.adapters.metadata.entry_points", lambda group=None: [FakeEP()])
    registry, warnings = discover_adapters()
    assert "dummy_plugin" in registry
    assert warnings == []
    adapter = adapter_for("dummy_plugin", tmp_path)
    res = asyncio.run(adapter.run_task(Task("p", "hi", 10), SessionConfig("dummy_plugin", str(tmp_path))))
    assert res.final_answer == "plugin_ok"


def test_doctor_cli_json(tmp_path):
    res = execute(parser().parse_args(["--workspace", str(tmp_path), "doctor"]))
    assert res["ok"] is True
    assert res["watcher_backend"]["available"] is True
    for name in ("codex_exec", "codex_gui", "claude_code", "gemini_cli", "openai_http", "generic_cli"):
        assert name in res["adapters"]
    assert res["workspace"]["initialized"] is False


def test_recover_orphan_tasks(tmp_path):
    store = Store(tmp_path)
    store.init()
    store.bind("worker", SessionConfig("openai_http", str(tmp_path), options={"model": "demo"}))

    orphan = Task("worker", "stuck task", 60)
    store.create(orphan)
    store.start_attempt(orphan.task_id)
    # Simulate a dead worker PID that no longer exists
    store.set_worker_pid(orphan.task_id, 999999)

    dry = execute(parser().parse_args(["--workspace", str(tmp_path), "recover", "--dry-run"]))
    assert dry["ok"] is True
    assert dry["dry_run"] is True
    assert len(dry["recovered"]) == 1
    assert store.list([orphan.task_id])[0].status == "running"

    real = execute(parser().parse_args(["--workspace", str(tmp_path), "recover"]))
    assert real["ok"] is True
    assert len(real["recovered"]) == 1
    assert real["recovered"][0]["status"] == "abandoned"
    assert store.list([orphan.task_id])[0].status == "abandoned"

    # Session lock is now released so a new task can be created for the same agent
    fresh = Task("worker", "next task", 60)
    store.create(fresh)
    assert store.list([fresh.task_id])[0].status == "pending"


def test_windows_no_console_popup_flags():
    import inspect
    from agent_relay import doctor, orchestrator

    orch_src = inspect.getsource(orchestrator.Orchestrator.dispatch)
    doc_src = inspect.getsource(doctor._subproc_kwargs)
    assert "CREATE_NO_WINDOW" in orch_src
    assert "DETACHED_PROCESS" not in orch_src
    assert "CREATE_NO_WINDOW" in doc_src
