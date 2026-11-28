import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agent_relay.store import Store

MOCK = Path(__file__).with_name("fake_agent.py").resolve()


@pytest.fixture
def store(tmp_path):
    state = Store(tmp_path)
    state.init()
    return state


@pytest.fixture
def cli(tmp_path):
    def invoke(*args, ok=True):
        run = subprocess.run(
            [sys.executable, "-m", "agent_relay.cli", "--workspace", str(tmp_path), *map(str, args)],
            capture_output=True, encoding="utf-8", timeout=35,
            env={**os.environ, "PYTHONUTF8": "1"},
        )
        assert run.stdout.count("\n") == 1, (run.stdout, run.stderr)
        value = json.loads(run.stdout)
        assert value["ok"] is ok and (run.returncode == 0) is ok, (value, run.stderr)
        return value
    invoke("init")
    return invoke


@pytest.fixture
def mock_cmd():
    return [sys.executable, str(MOCK)]
