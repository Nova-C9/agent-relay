import json
import math
from pathlib import Path

ADAPTERS = ("codex_exec", "codex_gui", "claude_code", "gemini_cli", "openai_http", "generic_cli")


def timeout_value(value):
    value = float(value)
    if not math.isfinite(value) or value <= 0:
        raise ValueError("timeout must be a finite positive number")
    return value


def options_value(value):
    options = json.loads(value)
    if not isinstance(options, dict):
        raise ValueError("options must be a JSON object")
    return options


def resolve_path(value, base):
    path = Path(value).expanduser()
    return (Path(base) / path).resolve()
