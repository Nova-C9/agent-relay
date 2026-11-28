from .base import BaseAdapter, command, message


class CodexExecAdapter(BaseAdapter):
    binary = "codex"

    async def _run_task(self, task, session, on_event):
        argv = command(session, self.binary) + ["exec"]
        if sandbox := session.options.get("sandbox"):
            argv += ["--sandbox", sandbox]
        if session.thread_id:
            argv += ["resume", session.thread_id]
        argv += ["--json", *session.options.get("extra_args", []), "-"]
        final = fallback = error = None

        def consume(event):
            nonlocal final, fallback, error
            kind = event.get("type")
            if kind == "thread.started" and event.get("thread_id") and "--ephemeral" not in argv:
                session.thread_id = event["thread_id"]
            elif kind == "item.completed":
                item = event.get("item", {})
                if item.get("type") == "agent_message":
                    if item.get("phase") == "final_answer":
                        final = item.get("text")
                    elif item.get("phase") is None:
                        fallback = item.get("text")
            elif kind == "turn.completed":
                final = event.get("final_answer") or event.get("last_agent_message") or final
            elif kind == "turn.failed":
                error = event.get("error") or "Codex turn failed"

        count = await self.stream(argv, task, session, consume, on_event)
        if error:
            raise RuntimeError(str(error))
        return message(final or fallback, count)
