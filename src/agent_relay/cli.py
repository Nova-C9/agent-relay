import argparse
import asyncio
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

from .adapters import available_adapter_names
from .adapters.codex_gui import discover_codex_sessions
from .bus import wait_tasks
from .config import options_value, resolve_path, timeout_value
from .doctor import run_doctor
from .models import SessionConfig
from .orchestrator import Orchestrator
from .store import Store


class JsonParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)

    def print_help(self, file=None):
        print(json.dumps({"ok": True, "help": self.format_help()}, ensure_ascii=False), file=file)


def parser():
    p = JsonParser(prog="agent-relay")
    p.add_argument("--workspace", default=os.environ.get("AGENT_RELAY_WORKSPACE", "."))
    subs = p.add_subparsers(dest="op", required=True)
    subs.add_parser("init")
    subs.add_parser("doctor")
    disc = subs.add_parser("discover")
    disc.add_argument("--workdir")
    disc.add_argument("--sessions-dir")
    disc.add_argument("--limit", type=int, default=10)
    rec = subs.add_parser("recover")
    rec.add_argument("--dry-run", action="store_true")
    bind = subs.add_parser("bind")
    bind.add_argument("name")
    bind.add_argument("--adapter", required=True, choices=available_adapter_names())
    bind.add_argument("--thread-id")
    bind.add_argument("--rollout-path")
    bind.add_argument("--workdir")
    bind.add_argument("--auto-discover", action="store_true")
    bind.add_argument("--auto-create", action="store_true")
    bind.add_argument("--launch-app", action="store_true")
    bind.add_argument("--options", type=options_value, default={})
    bind.add_argument("--options-file", type=Path)
    for cmd in ("run", "dispatch"):
        sub = subs.add_parser(cmd)
        sub.add_argument("--to", required=True)
        prompts = sub.add_mutually_exclusive_group(required=True)
        prompts.add_argument("--prompt")
        prompts.add_argument("--prompt-file", type=Path)
        sub.add_argument("--file", action="append", default=[])
        sub.add_argument("--context-from", action="append", default=[])
        sub.add_argument("--retries", type=int, default=0)
        sub.add_argument("--timeout", type=timeout_value, default=600)
    wait = subs.add_parser("wait")
    wait.add_argument("--task-id", action="append", required=True)
    wait.add_argument("--mode", choices=("any", "all"), default="all")
    wait.add_argument("--timeout", type=timeout_value)
    subs.add_parser("status").add_argument("--task-id")
    subs.add_parser("cancel").add_argument("--task-id", required=True)
    return p


def ids(values):
    return list(dict.fromkeys(v.strip() for group in values for v in group.split(",") if v.strip()))


def execute(args):
    store = Store(args.workspace)
    orch = Orchestrator(store)
    if args.op == "init":
        store.init()
        return {"ok": True, "state_dir": str(store.root)}
    if args.op == "doctor":
        return run_doctor(args.workspace)
    if args.op == "discover":
        target = resolve_path(args.workdir or ".", store.workspace)
        sessions = discover_codex_sessions(workdir=target, sessions_dir=args.sessions_dir, limit=args.limit)
        return {"ok": True, "workdir": str(target), "sessions": sessions}
    if not store.sessions.is_file():
        raise ValueError("workspace is not initialized; run agent-relay init")
    if args.op == "recover":
        tasks = store.recover(dry_run=args.dry_run)
        return {"ok": True, "dry_run": args.dry_run, "recovered": [t.summary() for t in tasks]}
    if args.op == "bind":
        options = args.options.copy()
        if args.options_file:
            options.update(options_value(args.options_file.read_text(encoding="utf-8-sig")))
        workdir = resolve_path(args.workdir or ".", store.workspace)
        if not workdir.is_dir():
            raise ValueError(f"workdir does not exist: {workdir}")
        rollout = str(resolve_path(args.rollout_path, workdir)) if args.rollout_path else None
        thread_id = args.thread_id
        discovered_candidates = None
        if args.adapter == "codex_gui":
            if args.launch_app:
                options["launch_app"] = True
            if args.auto_create:
                options["auto_create"] = True
            if not thread_id and (args.auto_discover or options.get("auto_discover")):
                matches = discover_codex_sessions(workdir=workdir, sessions_dir=options.get("sessions_dir"), limit=5)
                if matches:
                    thread_id = matches[0]["thread_id"]
                    rollout = rollout or matches[0]["rollout_path"]
                    discovered_candidates = matches
                elif not options.get("auto_create"):
                    raise ValueError("no existing Codex session found for this workdir; pass --auto-create to start a new one")
            if not thread_id and not options.get("auto_create"):
                raise ValueError("codex_gui requires --thread-id (or pass --auto-discover / --auto-create)")
        session = SessionConfig(args.adapter, str(workdir), thread_id, rollout, options)
        store.bind(args.name, session)
        resp = {"ok": True, "agent": args.name, "session": asdict(session)}
        if discovered_candidates is not None:
            resp["discovered"] = True
            resp["candidates"] = discovered_candidates
        return resp
    if args.op in {"run", "dispatch"}:
        prompt = args.prompt if args.prompt_file is None else args.prompt_file.read_text(encoding="utf-8-sig")
        params = (args.to, prompt, args.timeout, args.retries, args.file, ids(args.context_from))
        task = asyncio.run(orch.run(*params)) if args.op == "run" else orch.dispatch(*params)
        return task.summary()
    if args.op == "status":
        if args.task_id:
            return store.list([args.task_id])[0].summary()
        return {"ok": True, "tasks": [t.summary() for t in store.list()]}
    if args.op == "cancel":
        task = asyncio.run(orch.cancel(args.task_id))
        return {**task.summary(), "ok": task.status == "cancelled" or task.summary()["ok"]}
    try:
        tasks = asyncio.run(wait_tasks(store, ids(args.task_id), args.mode, args.timeout))
    except TimeoutError:
        return {"ok": False, "error": "wait_timeout", "tasks": [t.summary() for t in store.list(ids(args.task_id))]}
    return {"ok": all(t.status == "completed" for t in tasks), "tasks": [t.summary() for t in tasks]}


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        result = execute(parser().parse_args())
    except KeyboardInterrupt:
        result = {"ok": False, "error": "interrupted"}
    except Exception as exc:
        result = {"ok": False, "error": str(exc)}
    print(json.dumps(result, ensure_ascii=False, allow_nan=False), flush=True)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
