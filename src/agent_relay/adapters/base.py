import asyncio
import json
import shutil
from abc import ABC, abstractmethod
from pathlib import Path

from .process import run_process
from ..models import TaskResult


def command(session, default):
    binary = session.options.get("binary", default)
    return list(binary) if isinstance(binary, list) else [binary]


def message(value, count):
    # Providers can return an artifact envelope as JSON inside a text message.
    if isinstance(value, str) and value.lstrip().startswith("{"):
        try:
            envelope = json.loads(value)
        except ValueError:
            envelope = None
        if isinstance(envelope, dict) and isinstance(envelope.get("final_answer"), str):
            value = envelope
    if isinstance(value, dict):
        artifacts = value.get("artifacts", [])
        if not isinstance(artifacts, list) or not all(isinstance(x, str) for x in artifacts):
            raise ValueError("artifacts must be a list of paths")
        value = value.get("final_answer")
    else:
        artifacts = []
    if not isinstance(value, str) or not value.strip():
        raise ValueError("agent returned no final answer")
    return TaskResult(value.strip(), artifacts, count)


class BaseAdapter(ABC):
    binary = ""

    def __init__(self, root=None):
        self.root = Path(root) if root else None

    async def run_task(self, task, session, on_event=None):
        async with asyncio.timeout(task.timeout_sec):
            return await self._run_task(task, session, on_event)

    @abstractmethod
    async def _run_task(self, task, session, on_event): ...

    async def health_check(self, session):
        return bool(shutil.which(command(session, self.binary)[0]) and Path(session.workdir).is_dir())

    async def stream(self, argv, task, session, consume, on_event):
        count = 0

        def parse(line):
            nonlocal count
            try:
                event = json.loads(line)
            except ValueError:
                return
            if isinstance(event, dict):
                count += 1
                if on_event:
                    on_event(event)
                consume(event)

        await run_process(argv, session.workdir, task.prompt.encode("utf-8"), parse)
        return count
