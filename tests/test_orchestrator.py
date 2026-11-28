import asyncio
import json
import os
import subprocess
import sys
from contextlib import aclosing
from pathlib import Path

import pytest

from agent_relay.watcher import FileTailWatcher


def bind_generic(cli, mock_cmd, name, *cmd):
    cli("bind", name, "--adapter", "generic_cli", "--options", json.dumps({"cmd_template": [*mock_cmd, *cmd]}))


def read_ready(path):
    async def read():
        async with aclosing(FileTailWatcher(path).events(10)) as events:
            return await anext(events)
    return asyncio.run(read())


def pid_alive(pid):
    if os.name == "nt":
        import pywintypes
        import win32api
        import win32con
        import win32event

        try:
            handle = win32api.OpenProcess(win32con.SYNCHRONIZE, False, pid)
        except pywintypes.error as exc:
            if exc.winerror == 87:
                return False
            raise
        try:
            return win32event.WaitForSingleObject(handle, 0) == win32event.WAIT_TIMEOUT
        finally:
            handle.Close()
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    if sys.platform.startswith("linux"):
        # A reparented zombie has exited and cannot run any more code.
        try:
            return Path(f"/proc/{pid}/stat").read_text().split(") ")[1][0] != "Z"
        except FileNotFoundError:
            return False
    return True


@pytest.mark.parametrize("action", ["cancel", "timeout"])
def test_terminal_only_after_tree_cleanup(cli, mock_cmd, tmp_path, action):
    bind_generic(cli, mock_cmd, "long", "tree")
    task = cli("dispatch", "--to", "long", "--prompt", "hold", "--timeout",
               "3" if action == "timeout" else "30", "--retries", "2")
    pid = read_ready(tmp_path / "child.jsonl")["pid"]
    assert pid_alive(pid)
    if action == "cancel":
        cli("cancel", "--task-id", task["task_id"])
    result = cli("wait", "--task-id", task["task_id"], "--timeout", "10", ok=False)["tasks"][0]
    assert result["status"] == ("cancelled" if action == "cancel" else "timeout")
    assert result["attempt"] == 1
    assert not pid_alive(pid)


def test_fanout_wait_modes_context_and_status(cli, mock_cmd, tmp_path):
    # Gate the slow agent on a native file event. It cannot finish until
    # the test releases it, regardless of worker startup or machine speed.
    gate_script = tmp_path / "gate.py"
    gate_script.write_text(
        "import asyncio, sys\nfrom contextlib import aclosing\n"
        "from agent_relay.watcher import FileTailWatcher\n"
        "async def wait():\n"
        "    async with aclosing(FileTailWatcher('gate.jsonl').events(20)) as ev:\n"
        "        await anext(ev)\n"
        "asyncio.run(wait())\nprint(sys.stdin.read())\n", encoding="utf-8")
    cli("bind", "slow", "--adapter", "generic_cli", "--options",
        json.dumps({"cmd_template": [sys.executable, str(gate_script)]}))
    cli("bind", "fast", "--adapter", "claude_code", "--options", json.dumps({"binary": mock_cmd}))
    slow = cli("dispatch", "--to", "slow", "--prompt", "slow result")["task_id"]
    fast = cli("dispatch", "--to", "fast", "--prompt", "fast result")["task_id"]
    all_waiter = subprocess.Popen(
        [sys.executable, "-m", "agent_relay.cli", "--workspace", str(tmp_path), "wait",
         "--task-id", slow, "--task-id", fast, "--mode", "all", "--timeout", "20"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8",
    )
    result = cli("wait", "--task-id", f"{slow},{fast}", "--mode", "any", "--timeout", "8")
    assert [row["task_id"] for row in result["tasks"]] == [fast]
    assert cli("status", "--task-id", slow)["status"] == "running"
    timed = cli("wait", "--task-id", slow, "--timeout", ".1", ok=False)
    assert timed["error"] == "wait_timeout" and timed["tasks"][0]["status"] == "running"
    assert all_waiter.poll() is None
    (tmp_path / "gate.jsonl").write_text('{"release":true}\n', encoding="utf-8")
    stdout, stderr = all_waiter.communicate(timeout=10)
    assert all_waiter.returncode == 0 and stdout.count("\n") == 1, stderr
    result = json.loads(stdout)
    assert [row["final_answer"] for row in result["tasks"]] == ["slow result", "fast result"]
    assert len(cli("status")["tasks"]) == 2

    other = tmp_path / "producer"
    other.mkdir()
    (other / "report.md").write_text("SECRET-FILE-CONTENT", encoding="utf-8")
    options = {"cmd_template": [*mock_cmd, "structured"], "output_mode": "json", "result_jmespath": "data"}
    cli("bind", "producer", "--adapter", "generic_cli", "--workdir", other, "--options", json.dumps(options))
    source = cli("run", "--to", "producer", "--prompt", "produce")["task_id"]
    result = cli("run", "--to", "fast", "--prompt", "review",
                 "--context-from", f"{source},{slow}", "--file", other / "report.md")
    for part in (source, "summary ✓", str(other / "report.md"), slow, "slow result", "review"):
        assert part in result["final_answer"]
    assert "SECRET-FILE-CONTENT" not in result["final_answer"]


def test_retry_and_audit(cli, mock_cmd, tmp_path):
    bind_generic(cli, mock_cmd, "unstable", "flaky")
    result = cli("run", "--to", "unstable", "--prompt", "go", "--retries", 1)
    assert result["attempt"] == 2 and result["final_answer"] == "recovered"
    events = [json.loads(line) for line in (tmp_path / ".agent-relay/events.jsonl").read_text().splitlines()]
    relevant = [e for e in events if e["task_id"] == result["task_id"]]
    assert all(e["correlation_id"] == result["correlation_id"] for e in relevant)
    assert [e["type"] for e in relevant] == ["task.created", "task.started", "attempt.failed",
                                             "task.started", "task.completed"]


def test_cli_errors_and_help_are_json(cli):
    assert "help" in cli("--help")
    assert "error" in cli("nosuch", ok=False)
    assert "error" in cli("status", "--task-id", "invalid", ok=False)
    assert "error" in cli("run", "--to", "unknown", "--prompt", "hi", ok=False)
    assert "error" in cli("wait", "--task-id", "t_absent", "--timeout", "nan", ok=False)


def test_cleanup_survives_second_cancellation():
    from agent_relay.adapters.process import finish_cleanup

    async def scenario():
        gate = asyncio.Event()
        cleanup = asyncio.create_task(gate.wait())
        waiter = asyncio.create_task(finish_cleanup(cleanup))
        loop = asyncio.get_running_loop()
        loop.call_soon(waiter.cancel)
        loop.call_later(.01, waiter.cancel)
        loop.call_later(.02, gate.set)
        assert await waiter and cleanup.result()
    asyncio.run(scenario())
