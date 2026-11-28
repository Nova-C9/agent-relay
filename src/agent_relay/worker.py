"""Detached worker entry point. The store is the IPC channel."""
import asyncio
import sys

from .models import TaskResult
from .orchestrator import Orchestrator
from .store import Store


if __name__ == "__main__":
    store = Store(sys.argv[1])
    try:
        asyncio.run(Orchestrator(store).work(sys.argv[2]))
    except Exception as exc:
        store.finish(sys.argv[2], "failed", TaskResult("", error=str(exc)))
        raise
