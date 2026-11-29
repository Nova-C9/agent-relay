import asyncio
import json
import os
import threading
from contextlib import closing
from pathlib import Path

from watchfiles._rust_notify import RustNotify


class DirectoryEvents:
    """Arm synchronously so changes between the first snapshot and wait are queued.

    watchfiles' high-level async generator starts lazily. Use the backend of
    the pinned watchfiles version to give the caller a registration barrier.
    """

    def __init__(self, directory):
        self._native = RustNotify([str(directory)], False, False, 0, False, False)

    async def next(self, names, max_wait=None):
        wanted = {os.path.normcase(str(n)) for n in names}
        stop = threading.Event()
        loop = asyncio.get_running_loop()
        limit = None if max_wait is None else loop.time() + max_wait
        while True:
            if limit is not None and loop.time() >= limit:
                return
            wait_ms = 35
            reader = asyncio.create_task(asyncio.to_thread(self._native.watch, wait_ms, 10, 0, stop))
            try:
                if limit is not None:
                    rem = max(0.01, limit - loop.time())
                    try:
                        changes = await asyncio.wait_for(asyncio.shield(reader), timeout=rem)
                    except TimeoutError:
                        stop.set()
                        await reader
                        return
                else:
                    changes = await asyncio.shield(reader)
            except asyncio.CancelledError:
                stop.set()
                await reader
                raise
            if isinstance(changes, str):
                raise RuntimeError(f"native watcher stopped: {changes}")
            if any(os.path.normcase(Path(path).name) in wanted for _, path in changes):
                return

    def close(self):
        self._native.close()


class FileTailWatcher:
    def __init__(self, path, offset=0):
        self.path = Path(path).resolve()
        self.offset = offset
        self.buffer = b""
        self.identity = None
        self.anchor = b""
        if offset and self.path.exists():
            with self.path.open("rb") as src:
                self.identity = self._identity(src)
                src.seek(max(0, offset - 64))
                self.anchor = src.read(min(64, offset))

    @staticmethod
    def _identity(src):
        stat = os.fstat(src.fileno())
        return stat.st_dev, stat.st_ino

    def _read_chunk(self):
        try:
            src = self.path.open("rb")
        except FileNotFoundError:
            self.offset, self.buffer, self.anchor, self.identity = 0, b"", b"", None
            return b""
        with src:
            identity = self._identity(src)
            src.seek(max(0, self.offset - len(self.anchor)))
            if ((self.identity and self.identity != identity)
                    or os.fstat(src.fileno()).st_size < self.offset
                    or src.read(len(self.anchor)) != self.anchor):
                self.offset, self.buffer, self.anchor = 0, b"", b""
            self.identity = identity
            src.seek(self.offset)
            chunk = src.read(65536)
            self.offset += len(chunk)
            self.anchor = (self.anchor + chunk)[-64:]
            return chunk

    def _drain(self):
        # Close the file before yielding so Windows producers can rotate it
        # even while the consumer is processing an event.
        while chunk := self._read_chunk():
            lines = (self.buffer + chunk).split(b"\n")
            self.buffer = lines.pop()
            for line in lines:
                try:
                    value = json.loads(line.decode("utf-8", "replace"))
                except ValueError:
                    continue
                if isinstance(value, dict):
                    yield value

    async def events(self, timeout=None):
        loop = asyncio.get_running_loop()
        deadline = None if timeout is None else loop.time() + timeout
        with closing(DirectoryEvents(self.path.parent)) as events:
            while True:
                for value in self._drain():
                    if deadline is not None and loop.time() >= deadline:
                        raise TimeoutError
                    yield value
                async with asyncio.timeout_at(deadline):
                    # On Windows NTFS, multi-GB open handles can defer directory metadata updates;
                    # a 2s safety check guarantees prompt wake-up while keeping instant OS events.
                    await events.next({self.path.name}, max_wait=2.0 if os.name == "nt" else None)
