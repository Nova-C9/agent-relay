import json
import re
import shlex
import shutil
from pathlib import Path

import jmespath

from .base import BaseAdapter, message
from .process import run_process

PLACEHOLDER = re.compile(r"\{(prompt|prompt_file|thread_id|task_id|workdir|correlation_id)\}")


def template(options):
    value = options.get("cmd_template")
    if isinstance(value, str):
        value = shlex.split(value)
    if not isinstance(value, list) or not value or not all(isinstance(v, str) for v in value):
        raise ValueError("cmd_template must contain a program and optional arguments")
    return value


class GenericCliAdapter(BaseAdapter):
    async def health_check(self, session):
        return bool(shutil.which(template(session.options)[0]) and Path(session.workdir).is_dir())

    async def _run_task(self, task, session, on_event):
        args = template(session.options)
        mode = session.options.get("output_mode", "text")
        if mode not in {"text", "json", "jsonl"}:
            raise ValueError(f"unknown output_mode: {mode}")
        expr = session.options.get("result_jmespath")
        query = jmespath.compile(expr) if expr else None
        values = {"prompt": task.prompt, "thread_id": session.thread_id or "", "task_id": task.task_id,
                  "workdir": session.workdir, "correlation_id": task.correlation_id}
        if any("{prompt_file}" in arg for arg in args):
            if self.root is None:
                raise ValueError("prompt_file requires a workspace store")
            values["prompt_file"] = str(self.root / "prompts" / (task.task_id + ".md"))
        argv = [PLACEHOLDER.sub(lambda m: values[m[1]], arg) for arg in args]
        use_stdin = not any("{prompt}" in arg or "{prompt_file}" in arg for arg in args)
        data = task.prompt.encode("utf-8") if use_stdin else b""
        final, count = None, 0

        def consume(value):
            nonlocal count, final
            count += 1
            if on_event and isinstance(value, dict):
                on_event(value)
            selected = query.search(value) if query else value
            if isinstance(selected, str) or (isinstance(selected, dict) and "final_answer" in selected):
                final = selected

        def line(value):
            try:
                obj = json.loads(value)
            except ValueError:
                return
            consume(obj)

        output = await run_process(argv, session.workdir, data, line if mode == "jsonl" else None)
        if mode == "text":
            return message(output, 1)
        if mode == "json":
            consume(json.loads(output))
        return message(final, count)
