import asyncio
import json
from contextlib import aclosing

import pytest

from agent_relay.watcher import FileTailWatcher


def test_offsets_partial_utf8_and_multiple_lines(tmp_path):
    path = tmp_path / "rollout.jsonl"
    path.write_bytes(b'{"old":true}\n')
    watcher = FileTailWatcher(path, path.stat().st_size)
    line = json.dumps({"word": "中文"}, ensure_ascii=False).encode()

    async def scenario():
        async with aclosing(watcher.events(4)) as events:
            pending = asyncio.create_task(anext(events))
            await asyncio.wait({pending}, timeout=.05)
            cut = line.index("中".encode()) + 1
            with path.open("ab") as f:
                f.write(line[:cut])
            done, _ = await asyncio.wait({pending}, timeout=.12)
            assert not done
            with path.open("ab") as f:
                f.write(line[cut:] + b'\ninvalid\n{"n":2}\n{"n":3}\n')
            assert await pending == {"word": "中文"}
            assert await anext(events) == {"n": 2}
            assert await anext(events) == {"n": 3}
    asyncio.run(scenario())


@pytest.mark.parametrize("rotate", [False, True])
def test_truncate_or_replace_discards_half_line(tmp_path, rotate):
    path = tmp_path / "log"
    path.write_bytes(b'{"n":1}\n{"obsolete":')
    watcher = FileTailWatcher(path)

    async def scenario():
        async with aclosing(watcher.events(4)) as events:
            assert await anext(events) == {"n": 1}
            next_line = asyncio.create_task(anext(events))
            await asyncio.wait({next_line}, timeout=.06)
            if rotate:
                path.rename(tmp_path / "old")
            path.write_bytes(b'{"new":2}\n')
            assert await next_line == {"new": 2}
    asyncio.run(scenario())


def test_quiet_timeout_ignores_neighbor(tmp_path):
    watcher = FileTailWatcher(tmp_path / "absent")

    async def scenario():
        async with aclosing(watcher.events(.2)) as events:
            next_line = asyncio.create_task(anext(events))
            asyncio.get_running_loop().call_later(.02, (tmp_path / "other").touch)
            with pytest.raises(TimeoutError):
                await next_line
    asyncio.run(scenario())


def test_truncate_and_regrow_between_notifications(tmp_path):
    path = tmp_path / "regrow"
    path.write_bytes(b'{"old":1}\n')
    watcher = FileTailWatcher(path, path.stat().st_size)
    path.write_bytes(b'{"replacement":"already longer than the old file"}\n')

    async def scenario():
        async with aclosing(watcher.events(2)) as events:
            assert await anext(events) == {"replacement": "already longer than the old file"}
    asyncio.run(scenario())
