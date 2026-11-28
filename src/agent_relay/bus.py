import asyncio
from contextlib import closing

from .models import TERMINAL
from .watcher import DirectoryEvents


async def wait_for(store, ids, predicate, timeout=None):
    names = {i + ".json" for i in ids}
    async with asyncio.timeout(timeout):
        with closing(DirectoryEvents(store.tasks)) as events:
            while True:
                snapshot = store.list(ids)
                if predicate(snapshot):
                    return snapshot
                await events.next(names)


async def wait_tasks(store, ids, mode="all", timeout=None):
    if not ids or mode not in {"all", "any"}:
        raise ValueError("wait requires IDs and mode all or any")
    meet = all if mode == "all" else any
    tasks = await wait_for(store, ids, lambda ts: meet(t.status in TERMINAL for t in ts), timeout)
    return [t for t in tasks if t.status in TERMINAL]
