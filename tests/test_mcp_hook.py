import asyncio
import json

from agent_relay.bus import wait_tasks
from agent_relay.mcp_server import register_tools
from agent_relay.store import Store


def test_optional_registration_and_roundtrip(cli, mock_cmd, tmp_path):
    tools = {}

    class Registry:
        def tool(self):
            def register(fn):
                tools[fn.__name__] = fn
                return fn
            return register

    cli("bind", "echo", "--adapter", "generic_cli", "--options",
        json.dumps({"cmd_template": [*mock_cmd, "echo"]}))
    register_tools(Registry(), tmp_path)
    assert set(tools) == {"dispatch", "status", "run_agent_task"}
    first = tools["dispatch"]("echo", "first", 8)
    asyncio.run(wait_tasks(Store(tmp_path), [first["task_id"]], timeout=10))
    assert tools["status"](first["task_id"])["final_answer"] == "first"
    second = asyncio.run(tools["run_agent_task"]("echo", "second", 8, [first["task_id"]]))
    assert "second" in second["final_answer"] and first["task_id"] in second["final_answer"]
