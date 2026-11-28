"""Executable fixtures. Invoked via real OS pipes by the adapters."""
import json
import os
import subprocess
import sys
import threading
from pathlib import Path


def emit(obj):
    print(json.dumps(obj, ensure_ascii=False), flush=True)


def main():
    mode, *args = sys.argv[1:]
    if mode == "exec":
        assert args[-1] == "-" and "--json" in args
        prompt = sys.stdin.read()
        if "resume" in args:
            assert args[args.index("resume") + 1] == "thread-mock"
        emit({"type": "thread.started", "thread_id": "thread-mock"})
        if prompt == "fail-turn":
            emit({"type": "turn.failed", "error": {"message": "mock turn failure"}})
            return
        if prompt == "phased":
            for phase, value in [("final_answer", "correct"), ("commentary", "skip"), (None, "skip")]:
                emit({"type": "item.completed", "item": {"type": "agent_message", "phase": phase, "text": value}})
            return
        emit({"type": "item.completed", "item": {"type": "agent_message", "phase": "commentary", "text": "skip"}})
        emit({"type": "item.completed", "item": {"type": "tool_call", "text": "skip"}})
        print("non-JSON startup banner")
        emit({"type": "item.completed", "item": {"type": "agent_message", "text": prompt}})
        emit({"type": "turn.completed"})
    elif mode == "queue":
        thread = args[args.index("--thread") + 1]
        request = args[args.index("--message") + 1]
        assert thread == "gui-thread"
        if "prompt-file-case" in Path("case").read_text():
            source = Path(request.split("UTF-8 file: ")[1])
            assert len(source.read_text(encoding="utf-8")) > 8191
        case = Path("case").read_text()
        events = [
            ("event_msg", {"type": "task_complete", "last_agent_message": "stale during queue"}),
            ("event_msg", {"type": "task_started", "turn_id": "new"}),
            ("response_item", {"type": "message", "role": "user", "content": [{"text": request}]}),
            ("event_msg", {"type": "task_complete", "turn_id": "old", "last_agent_message": "wrong turn"}),
            ("event_msg", {"type": "agent_message", "phase": "commentary", "message": "comment"}),
            ("response_item", {"type": "message", "role": "assistant", "phase": "final_answer",
                               "content": [{"text": "fallback ✓"}]}),
            ("event_msg", {"type": "agent_message", "phase": "commentary", "message": "ignore"}),
            ("event_msg", {"type": case.split()[0], "last_agent_message": "direct ✓" if "direct" in case else None}),
        ]
        with Path("logs/rollout-good.jsonl").open("a", encoding="utf-8") as log:
            for kind, payload in events:
                log.write(json.dumps({"type": kind, "payload": payload}) + "\n")
    elif mode == "-p":
        assert "--verbose" in args and args[args.index("--output-format") + 1] == "stream-json"
        if "--resume" in args:
            assert args[args.index("--resume") + 1] == "claude-session"
        emit({"type": "system", "session_id": "claude-session"})
        emit({"type": "assistant", "result": "ignore"})
        prompt = sys.stdin.read()
        emit({"type": "result", "is_error": prompt == "FAIL", "result": prompt})
    elif mode == "echo":
        print(Path(args[0]).read_text(encoding="utf-8") if args else sys.stdin.read())
    elif mode == "structured":
        if "jsonl" in args:
            emit({"type": "progress"})
        emit({"data": {"final_answer": "summary ✓", "artifacts": ["report.md"]}})
        if "jsonl" in args:
            emit({"type": "usage"})
    elif mode == "flaky":
        if not Path("retried").exists():
            Path("retried").touch()
            sys.exit("transient failure")
        print("recovered")
    elif mode == "tree":
        subprocess.Popen([sys.executable, __file__, "child"])
        threading.Event().wait(90)
    elif mode == "child":
        Path("child.jsonl").write_text(json.dumps({"pid": os.getpid()}) + "\n", encoding="utf-8")
        threading.Event().wait(90)
    else:
        raise ValueError(mode)


if __name__ == "__main__":
    main()
