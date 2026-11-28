import json
import os
import re
import tempfile
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

import portalocker

from .models import Event, SessionConfig, Task, TaskResult, TERMINAL, now


def write_atomic(path: Path, value: str):
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
            out.write(value)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


class Store:
    def __init__(self, workspace):
        self.workspace = Path(workspace).resolve()
        self.root = self.workspace / ".agent-relay"
        self.tasks = self.root / "tasks"
        self.sessions = self.root / "sessions.json"

    @contextmanager
    def locked(self):
        # Block in the OS. A separate stable inode survives atomic replacement.
        with (self.root / "state.lock").open("a+b") as lock:
            portalocker.lock(lock, portalocker.LOCK_EX)
            try:
                yield
            finally:
                portalocker.unlock(lock)

    def init(self):
        self.root.mkdir(parents=True, exist_ok=True)
        with self.locked():
            for name in ("tasks", "prompts", "artifacts", "logs"):
                (self.root / name).mkdir(exist_ok=True)
            if not self.sessions.exists():
                write_atomic(self.sessions, encode({"agents": {}}))
            (self.root / "events.jsonl").touch(exist_ok=True)

    def _event(self, kind, task=None, **data):
        event = Event(kind, task.task_id if task else None,
                      task.correlation_id if task else None, data)
        with (self.root / "events.jsonl").open("a", encoding="utf-8", newline="\n") as f:
            f.write(encode(asdict(event)) + "\n")

    def _bindings(self):
        return json.loads(self.sessions.read_text(encoding="utf-8"))

    def bind(self, name, session):
        with self.locked():
            bindings = self._bindings()
            if any(t.agent == name and t.status not in TERMINAL for t in self._all()):
                raise ValueError(f"agent is busy: {name}")
            bindings["agents"][name] = asdict(session)
            write_atomic(self.sessions, encode(bindings))
            self._event("session.bound", agent=name, adapter=session.adapter)

    def session(self, name):
        with self.locked():
            return self._session(name)

    def _session(self, name):
        value = self._bindings()["agents"].get(name)
        if value is None:
            raise ValueError(f"unknown agent: {name}")
        return SessionConfig(**value)

    def _path(self, task_id):
        if not re.fullmatch(r"t_[a-zA-Z0-9_-]+", task_id):
            raise ValueError(f"invalid task ID: {task_id}")
        return self.tasks / (task_id + ".json")

    def _read(self, task_id):
        return Task.load(json.loads(self._path(task_id).read_text(encoding="utf-8")))

    def _all(self):
        return [self._read(p.stem) for p in sorted(self.tasks.glob("t_*.json"))]

    def list(self, ids=None):
        with self.locked():
            return self._all() if ids is None else [self._read(i) for i in ids]

    def _save(self, task, kind):
        write_atomic(self._path(task.task_id), encode(asdict(task)))
        self._event(kind, task, attempt=task.attempt, status=task.status)

    def create(self, task):
        with self.locked():
            session = self._session(task.agent)
            for running in self._all():
                if running.status in TERMINAL:
                    continue
                peer = self._session(running.agent)
                if (running.agent == task.agent or
                        (session.thread_id and session.thread_id == peer.thread_id)):
                    raise ValueError(f"session busy with task {running.task_id}")
            write_atomic(self.root / "prompts" / (task.task_id + ".md"), task.prompt)
            self._save(task, "task.created")
            return session

    def start_attempt(self, task_id):
        with self.locked():
            task = self._read(task_id)
            if task.cancel_requested or task.status in TERMINAL:
                return None
            task.started_at = task.started_at or now()
            task.attempt += 1
            task.status = "running"
            self._save(task, "task.started")
            return task

    def audit(self, task, kind, **data):
        with self.locked():
            self._event(kind, task, **data)

    def cancel(self, task_id):
        with self.locked():
            task = self._read(task_id)
            if task.status not in TERMINAL and not task.cancel_requested:
                task.cancel_requested = True
                self._save(task, "task.cancel_requested")
            return task

    def finish(self, task_id, status, result, session=None):
        with self.locked():
            task = self._read(task_id)
            if task.status in TERMINAL:
                return task
            if task.cancel_requested:
                status, result = "cancelled", TaskResult("", error="cancelled")
            if session and status == "completed":
                bindings = self._bindings()
                bindings["agents"][task.agent] = asdict(session)
                write_atomic(self.sessions, encode(bindings))
            task.status, task.result, task.finished_at = status, result, now()
            self._save(task, "task." + status)
            return task
