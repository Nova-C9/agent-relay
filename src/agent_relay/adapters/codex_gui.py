import json
import os
from contextlib import aclosing
from pathlib import Path

from .base import BaseAdapter, command, message
from .process import run_process
from ..watcher import FileTailWatcher


def locate(session):
    if not session.thread_id:
        raise ValueError("codex_gui requires a thread ID")
    if session.rollout_path and Path(session.rollout_path).is_file():
        return Path(session.rollout_path)
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    directory = Path(session.options.get("sessions_dir", home / "sessions"))
    for path in directory.rglob("rollout-*.jsonl"):
        try:
            with path.open("rb") as stream:
                meta = json.loads(stream.readline().decode("utf-8", "replace"))
            if meta.get("type") == "session_meta" and meta.get("payload", {}).get("id") == session.thread_id:
                session.rollout_path = str(path.resolve())
                return path
        except (OSError, ValueError, AttributeError):
            continue
    raise FileNotFoundError(f"no rollout for thread {session.thread_id} in {directory}")


def content(payload):
    return "\n".join(p.get("text", "") for p in payload.get("content", []) if isinstance(p, dict))


class CodexGuiAdapter(BaseAdapter):
    binary = "codex"

    async def health_check(self, session):
        try:
            locate(session)
        except (OSError, ValueError):
            return False
        return await super().health_check(session)

    async def _run_task(self, task, session, on_event):
        path = locate(session)
        tail = FileTailWatcher(path, path.stat().st_size)
        marker = f"[agent-relay {task.correlation_id}]"
        request = task.prompt
        if len(request.encode("utf-8")) > 3000 or any(c in request for c in '\n\r"%!*^&|<>()'):
            if self.root is None:
                raise ValueError("GUI prompt-file transport requires a workspace store")
            prompt_file = self.root / "prompts" / (task.task_id + ".md")
            request = f"Read and carry out the instructions in this UTF-8 file: {prompt_file}"
        argv = command(session, self.binary) + [
            "queue", *session.options.get("extra_args", []), "--thread", session.thread_id,
            "--message", f"{marker} {request}",
        ]
        await run_process(argv, session.workdir)
        count, active, turn_id, last_final = 0, False, None, None
        async with aclosing(tail.events()) as events:
            async for event in events:
                count += 1
                if on_event:
                    on_event(event)
                outer, p = event.get("type"), event.get("payload", {})
                kind = p.get("type")
                if outer == "event_msg" and kind in {"task_started", "turn_started"}:
                    active, last_final, turn_id = False, None, p.get("turn_id")
                user_text = None
                if outer == "event_msg" and kind == "user_message":
                    user_text = p.get("message", "")
                elif outer == "response_item" and kind == "message" and p.get("role") == "user":
                    user_text = content(p)
                if user_text is not None:
                    if marker in user_text:
                        active, last_final = True, None
                        turn_id = p.get("turn_id", turn_id)
                    elif outer == "event_msg":
                        active = False
                    continue
                if not active or (turn_id and p.get("turn_id") and turn_id != p["turn_id"]):
                    continue
                if outer == "response_item" and p.get("role") == "assistant" and p.get("phase") == "final_answer":
                    last_final = content(p)
                elif outer == "event_msg":
                    if kind in {"agent_message", "AgentMessage"} and p.get("phase") == "final_answer":
                        last_final = p.get("message") or p.get("text")
                    if kind in {"task_complete", "turn.completed", "turn_complete"}:
                        return message(p.get("last_agent_message") or last_final, count)
                    if kind in {"turn_aborted", "turn_failed"}:
                        raise RuntimeError(f"GUI turn ended: {kind}")
