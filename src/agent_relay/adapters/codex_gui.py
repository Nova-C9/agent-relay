import json
import os
import subprocess
from contextlib import aclosing
from datetime import datetime, timezone
from pathlib import Path

from .base import BaseAdapter, command, message
from .codex_exec import CodexExecAdapter
from .process import group_options, run_process
from ..watcher import FileTailWatcher


def sessions_root(options=None) -> Path:
    opts = options or {}
    if opts.get("sessions_dir"):
        return Path(opts["sessions_dir"]).expanduser()
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    return home / "sessions"


def _norm(path_str: str) -> str:
    return os.path.normcase(str(Path(path_str).expanduser().resolve()))


def _extract_preview(path: Path) -> str:
    try:
        with path.open("rb") as stream:
            stream.readline()  # skip session_meta
            for _ in range(40):
                raw = stream.readline()
                if not raw:
                    break
                try:
                    ev = json.loads(raw.decode("utf-8", "replace"))
                except ValueError:
                    continue
                outer, p = ev.get("type"), ev.get("payload", {})
                if outer == "event_msg" and p.get("type") == "user_message":
                    txt = str(p.get("message", "")).strip()
                    if txt:
                        return txt[:80]
                if outer == "response_item" and p.get("type") == "message" and p.get("role") == "user":
                    txt = content(p).strip()
                    if txt:
                        return txt[:80]
    except OSError:
        pass
    return ""


def discover_codex_sessions(workdir=None, sessions_dir=None, limit: int = 10) -> list[dict]:
    directory = Path(sessions_dir).expanduser() if sessions_dir else sessions_root()
    if not directory.is_dir():
        return []
    target = _norm(str(workdir)) if workdir else None
    candidates = []
    files = sorted(directory.rglob("rollout-*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in files:
        try:
            with path.open("rb") as stream:
                meta = json.loads(stream.readline().decode("utf-8", "replace"))
            if meta.get("type") != "session_meta":
                continue
            payload = meta.get("payload") or {}
            tid = payload.get("id")
            if not isinstance(tid, str) or not tid:
                continue
            cwd = payload.get("cwd")
            roots = payload.get("runtime_workspace_roots") or []
            if target:
                matched = False
                if isinstance(cwd, str) and cwd and _norm(cwd) == target:
                    matched = True
                elif any(isinstance(r, str) and r and _norm(r) == target for r in roots):
                    matched = True
                if not matched:
                    continue
            mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat()
            candidates.append({
                "thread_id": tid,
                "rollout_path": str(path.resolve()),
                "cwd": cwd,
                "source": payload.get("source"),
                "modified_at": mtime,
                "preview": _extract_preview(path),
            })
            if len(candidates) >= limit:
                break
        except (OSError, ValueError, AttributeError):
            continue
    return candidates


def locate(session):
    if not session.thread_id:
        raise ValueError("codex_gui requires a thread ID")
    if session.rollout_path and Path(session.rollout_path).is_file():
        return Path(session.rollout_path)
    directory = sessions_root(session.options)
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
        if not session.thread_id and session.options.get("auto_create"):
            return await super().health_check(session)
        try:
            locate(session)
        except (OSError, ValueError):
            return False
        return await super().health_check(session)

    async def _run_task(self, task, session, on_event):
        if not session.thread_id:
            if not session.options.get("auto_create"):
                raise ValueError("codex_gui requires a thread ID")
            result = await CodexExecAdapter(self.root)._run_task(task, session, on_event)
            try:
                locate(session)
            except (OSError, ValueError):
                pass
            if session.options.get("launch_app"):
                try:
                    subprocess.Popen(
                        command(session, self.binary) + ["app", session.workdir],
                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        **group_options(),
                    )
                except OSError:
                    pass
            return result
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
