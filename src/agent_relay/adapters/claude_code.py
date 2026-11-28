from .base import BaseAdapter, command, message


class ClaudeCodeAdapter(BaseAdapter):
    binary = "claude"

    async def _run_task(self, task, session, on_event):
        argv = command(session, self.binary) + ["-p", "--output-format", "stream-json", "--verbose"]
        if session.thread_id:
            argv += ["--resume", session.thread_id]
        argv += session.options.get("extra_args", [])
        final = None

        def consume(event):
            nonlocal final
            if event.get("session_id"):
                session.thread_id = event["session_id"]
            if event.get("type") == "result":
                if event.get("is_error") or event.get("subtype", "success") != "success":
                    raise RuntimeError(str(event.get("result") or event.get("errors") or "Claude turn failed"))
                final = event.get("structured_output") or event.get("result")

        count = await self.stream(argv, task, session, consume, on_event)
        return message(final, count)
