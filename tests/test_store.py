import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pytest

from agent_relay.models import SessionConfig, Task
from agent_relay.store import Store, write_atomic


def bind_many(args):
    workspace, index = args
    store = Store(workspace)
    for i in range(8):
        name = f"agent-{index}-{i}"
        store.bind(name, SessionConfig("codex_exec", workspace))
        assert store.session(name).workdir == workspace


def test_concurrent_store(store):
    with ProcessPoolExecutor(max_workers=4) as pool:
        list(pool.map(bind_many, [(str(store.workspace), i) for i in range(4)]))
    before = json.loads(store.sessions.read_text(encoding="utf-8"))
    assert len(before["agents"]) == 32
    audit = [json.loads(s) for s in (store.root / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(audit) == 32
    store.init()
    store.bind("agent-0-0", SessionConfig("codex_exec", str(store.workspace), "changed"))
    assert store.session("agent-0-0").thread_id == "changed"
    assert len(json.loads(store.sessions.read_text())["agents"]) == 32


def test_atomic_failure_preserves_original(store, monkeypatch):
    original = store.sessions.read_bytes()

    def fail(src, dst):
        assert Path(src).parent == dst.parent
        raise OSError("injected")
    monkeypatch.setattr("os.replace", fail)
    with pytest.raises(OSError):
        write_atomic(store.sessions, "replacement")
    assert store.sessions.read_bytes() == original
    assert not list(store.root.glob(".tmp-*"))


def test_conversation_reserved_until_terminal(store):
    session = SessionConfig("codex_exec", str(store.workspace), "shared-thread")
    store.bind("a", session)
    store.bind("b", session)
    store.create(Task("a", "one", 1))
    with pytest.raises(ValueError, match="busy"):
        store.create(Task("b", "two", 1))
    with pytest.raises(ValueError, match="busy"):
        store.bind("a", session)
    with pytest.raises(ValueError, match="invalid task ID"):
        store.list(["../../sessions"])
