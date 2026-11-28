import asyncio
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from uuid import uuid4

from .base import BaseAdapter, message

DEFAULT_BASE_URL = "http://127.0.0.1:11434/v1"


class OpenAIHttpAdapter(BaseAdapter):
    binary = ""

    def _chat_path(self, agent_name: str) -> Path | None:
        if not self.root:
            return None
        chats = self.root / "chats"
        chats.mkdir(parents=True, exist_ok=True)
        return chats / f"{agent_name}.jsonl"

    def _load_history(self, path: Path | None, max_turns: int) -> list[dict]:
        if not path or not path.is_file():
            return []
        records = []
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict) and item.get("role") in ("user", "assistant") and isinstance(item.get("content"), str):
                records.append({"role": item["role"], "content": item["content"]})
        limit = max(0, int(max_turns)) * 2
        return records[-limit:] if limit else []

    def _append_history(self, path: Path | None, user_text: str, assistant_text: str) -> None:
        if not path:
            return
        with path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"role": "user", "content": user_text}, ensure_ascii=False) + "\n")
            f.write(json.dumps({"role": "assistant", "content": assistant_text}, ensure_ascii=False) + "\n")

    def _request_sync(self, url: str, headers: dict, payload: dict, timeout_sec: float) -> dict:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:400]
            raise RuntimeError(f"HTTP {exc.code}: {body}") from None
        except urllib.error.URLError as exc:
            raise RuntimeError(f"HTTP connection failed: {exc.reason}") from None
        return json.loads(raw)

    async def _run_task(self, task, session, on_event):
        opts = session.options
        model = opts.get("model")
        if not isinstance(model, str) or not model.strip():
            raise ValueError("openai_http requires options.model")

        base_url = str(opts.get("base_url") or DEFAULT_BASE_URL).rstrip("/")
        url = base_url if base_url.endswith("/chat/completions") else base_url + "/chat/completions"

        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        extra_headers = opts.get("extra_headers")
        if isinstance(extra_headers, dict):
            for k, v in extra_headers.items():
                headers[str(k)] = str(v)

        api_key_env = str(opts.get("api_key_env") or "OPENAI_API_KEY")
        api_key = os.environ.get(api_key_env)
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        chat_path = self._chat_path(task.agent)
        max_turns = int(opts.get("max_history_turns", 20))
        messages: list[dict] = []
        if opts.get("system_prompt"):
            messages.append({"role": "system", "content": str(opts["system_prompt"])})
        messages.extend(self._load_history(chat_path, max_turns))
        messages.append({"role": "user", "content": task.prompt})

        payload: dict = {"model": model, "messages": messages, "stream": False}
        if "temperature" in opts and opts["temperature"] is not None:
            payload["temperature"] = float(opts["temperature"])

        response = await asyncio.to_thread(self._request_sync, url, headers, payload, task.timeout_sec)
        if on_event:
            on_event({"type": "openai_http.response", "model": response.get("model", model)})

        choices = response.get("choices")
        if not isinstance(choices, list) or not choices:
            raise RuntimeError("openai_http returned no choices")
        content = (choices[0].get("message") or {}).get("content")
        result = message(content, 1)

        if not session.thread_id:
            session.thread_id = "http_" + uuid4().hex[:12]
        self._append_history(chat_path, task.prompt, content if isinstance(content, str) else result.final_answer)
        return result

    async def health_check(self, session):
        opts = session.options
        model = opts.get("model")
        base_url = str(opts.get("base_url") or DEFAULT_BASE_URL)
        parsed = urllib.parse.urlparse(base_url)
        return bool(
            isinstance(model, str)
            and model.strip()
            and parsed.scheme in ("http", "https")
            and parsed.netloc
            and Path(session.workdir).is_dir()
        )
