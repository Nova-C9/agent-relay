"""Environment and workspace diagnostics for `agent-relay doctor`."""
import asyncio
import importlib.metadata
import os
import platform
import shutil
import subprocess
import sys

from .adapters import adapter_for, discover_adapters
from .store import Store


def _subproc_kwargs() -> dict:
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def _probe_cli(name: str) -> dict:
    path = shutil.which(name)
    if not path:
        return {"available": False, "path": None, "version": None}
    version = None
    try:
        proc = subprocess.run(
            [path, "--version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            **_subproc_kwargs(),
        )
        first = (proc.stdout or "").strip().splitlines()
        if first:
            version = first[0].strip()
    except Exception:
        pass
    info = {"available": True, "path": path, "version": version}
    if name == "codex":
        supports_queue = False
        try:
            proc = subprocess.run(
                [path, "queue", "--help"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
                **_subproc_kwargs(),
            )
            supports_queue = proc.returncode == 0
        except Exception:
            pass
        info["supports_queue"] = supports_queue
    return info


async def _check_agents(store: Store) -> dict:
    agents_report = {}
    with store.locked():
        bindings = store._bindings().get("agents", {})
    for name, raw in bindings.items():
        session = store.session(name)
        try:
            adapter = adapter_for(session.adapter, store.root)
            healthy = await adapter.health_check(session)
            agents_report[name] = {
                "adapter": session.adapter,
                "healthy": bool(healthy),
                "has_thread_id": bool(session.thread_id),
            }
        except Exception as exc:
            agents_report[name] = {
                "adapter": raw.get("adapter"),
                "healthy": False,
                "error": str(exc),
            }
    return agents_report


def run_doctor(workspace) -> dict:
    registry, plugin_warnings = discover_adapters()
    try:
        wf_ver = importlib.metadata.version("watchfiles")
        watcher_info = {"backend": "watchfiles", "available": True, "version": wf_ver}
    except Exception as exc:
        watcher_info = {"backend": "watchfiles", "available": False, "error": str(exc)}

    clis = {name: _probe_cli(name) for name in ("codex", "claude", "gemini", "opencode", "git")}

    store = Store(workspace)
    initialized = store.sessions.is_file()
    agents = asyncio.run(_check_agents(store)) if initialized else {}

    return {
        "ok": watcher_info["available"],
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "python": sys.version.split()[0],
        },
        "watcher_backend": watcher_info,
        "adapters": list(registry.keys()),
        "plugin_warnings": plugin_warnings,
        "clis": clis,
        "workspace": {
            "path": str(store.workspace),
            "initialized": initialized,
            "agents": agents,
        },
    }
