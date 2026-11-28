import asyncio
import os
import subprocess
import sys
from contextlib import suppress
from pathlib import Path

from .adapters.codex_exec import CodexExecAdapter
from .adapters.codex_gui import CodexGuiAdapter
from .adapters.process import group_options
from .bus import wait_for, wait_tasks
from .config import timeout_value
from .models import Task, TaskResult, TERMINAL


def adapter_for(name, root):
    if name == "claude_code":
        from .adapters.claude_code import ClaudeCodeAdapter
        return ClaudeCodeAdapter(root)
    if name == "generic_cli":
        from .adapters.generic_cli import GenericCliAdapter
        return GenericCliAdapter(root)
    return {"codex_exec": CodexExecAdapter, "codex_gui": CodexGuiAdapter}[name](root)


class Orchestrator:
    def __init__(self, store):
        self.store = store

    def dispatch(self, agent, prompt, timeout=600, retries=0, files=(), context_from=()):
        if not prompt.strip() or retries < 0:
            raise ValueError("provide a non-empty prompt and a non-negative retry count")
        paths = []
        for value in files:
            path = (self.store.workspace / value).resolve()
            if not path.is_file():
                raise FileNotFoundError(str(path))
            paths.append(str(path))
        if paths:
            prompt += "\n\nContext files:\n" + "\n".join(paths)
        for previous in self.store.list(context_from):
            if previous.status != "completed":
                raise ValueError(f"context task {previous.task_id} is {previous.status}")
            result = previous.result
            # Preserve the producer's workdir even across subsequent rebinds.
            prompt += f"\n\nContext from {previous.task_id}:\n" + result.final_answer[:4000]
            if result.artifacts:
                prompt += "\nArtifacts:\n" + "\n".join(result.artifacts)
        task = Task(agent, prompt, timeout_value(timeout), retries, paths, list(context_from))
        session = self.store.create(task)
        opts = group_options()
        if os.name == "nt":
            opts["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
        try:
            with (self.store.root / "logs" / (task.task_id + ".log")).open("ab") as log:
                subprocess.Popen(
                    [sys.executable, "-m", "agent_relay.worker", str(self.store.workspace), task.task_id],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log,
                    cwd=session.workdir, close_fds=True, **opts,
                    env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
                )
        except Exception as exc:
            self.store.finish(task.task_id, "failed", TaskResult("", error=str(exc)))
            raise
        return task

    async def _attempts(self, task_id):
        while task := self.store.start_attempt(task_id):
            session = self.store.session(task.agent)
            adapter = adapter_for(session.adapter, self.store.root)
            try:
                result = await adapter.run_task(task, session)
                if result.error:
                    raise RuntimeError(result.error)
                result.artifacts = [str((Path(session.workdir) / p).resolve()) for p in result.artifacts]
                return result, session
            except TimeoutError:
                raise
            except Exception as exc:
                self.store.audit(task, "attempt.failed", attempt=task.attempt, error=str(exc))
                if task.attempt > task.retries:
                    raise
        raise asyncio.CancelledError

    async def work(self, task_id):
        task, = self.store.list([task_id])
        cancel = asyncio.create_task(wait_for(
            self.store, [task_id], lambda ts: ts[0].cancel_requested or ts[0].status in TERMINAL))
        execute = asyncio.create_task(self._attempts(task_id))
        session = None
        try:
            async with asyncio.timeout(task.timeout_sec):
                done, _ = await asyncio.wait({execute, cancel}, return_when=asyncio.FIRST_COMPLETED)
                if cancel in done:
                    cancel.result()
                    status, result = "cancelled", TaskResult("", error="cancelled")
                else:
                    result, session = execute.result()
                    status = "completed"
        except TimeoutError:
            status, result = "timeout", TaskResult("", error="task deadline exceeded")
        except asyncio.CancelledError:
            status, result = "cancelled", TaskResult("", error="cancelled")
        except Exception as exc:
            status, result = "failed", TaskResult("", error=str(exc))
        finally:
            for future in (execute, cancel):
                if not future.done():
                    future.cancel()
            await asyncio.gather(execute, cancel, return_exceptions=True)
        return self.store.finish(task_id, status, result, session)

    async def run(self, *args, **kwargs):
        task = self.dispatch(*args, **kwargs)
        try:
            result, = await wait_tasks(self.store, [task.task_id])
            return result
        except asyncio.CancelledError:
            with suppress(Exception):
                await self.cancel(task.task_id)
            raise

    async def cancel(self, task_id):
        task = self.store.cancel(task_id)
        if task.status not in TERMINAL:
            task, = await wait_tasks(self.store, [task_id])
        return task
