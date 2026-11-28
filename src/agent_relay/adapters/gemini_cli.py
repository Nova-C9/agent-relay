from .base import BaseAdapter, command, message


class GeminiCliAdapter(BaseAdapter):
    binary = "gemini"

    async def _run_task(self, task, session, on_event):
        argv = command(session, self.binary) + ["-p", "--output-format", "stream-json"]
        if session.thread_id:
            argv += ["--resume", session.thread_id]
        argv += session.options.get("extra_args", [])
        final = None
        chunks = []

        def consume(event):
            nonlocal final
            sid = event.get("session_id") or event.get("sessionId")
            if isinstance(sid, str) and sid:
                session.thread_id = sid
            etype = event.get("type")
            if etype == "error" or event.get("is_error"):
                raise RuntimeError(str(event.get("error") or event.get("message") or "Gemini turn failed"))
            if etype == "message" and event.get("role") in ("assistant", "model"):
                content = event.get("content")
                if isinstance(content, str) and content:
                    chunks.append(content)
            elif etype == "result":
                if event.get("status") not in (None, "success", "ok"):
                    raise RuntimeError(str(event.get("error") or event.get("result") or "Gemini turn failed"))
                candidate = event.get("structured_output") or event.get("response") or event.get("result")
                if candidate is not None:
                    final = candidate

        count = await self.stream(argv, task, session, consume, on_event)
        if final is None and chunks:
            final = "".join(chunks)
        return message(final, count)
