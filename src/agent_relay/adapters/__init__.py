"""Transport adapters and dynamic entry-point plugin discovery."""
from importlib import metadata

from .base import BaseAdapter
from .claude_code import ClaudeCodeAdapter
from .codex_exec import CodexExecAdapter
from .codex_gui import CodexGuiAdapter
from .gemini_cli import GeminiCliAdapter
from .generic_cli import GenericCliAdapter
from .openai_http import OpenAIHttpAdapter

BUILTIN_ADAPTERS: dict[str, type[BaseAdapter]] = {
    "codex_exec": CodexExecAdapter,
    "codex_gui": CodexGuiAdapter,
    "claude_code": ClaudeCodeAdapter,
    "gemini_cli": GeminiCliAdapter,
    "openai_http": OpenAIHttpAdapter,
    "generic_cli": GenericCliAdapter,
}

ENTRY_POINT_GROUP = "agent_relay.adapters"


def discover_adapters() -> tuple[dict[str, type[BaseAdapter]], list[str]]:
    """Return (adapter_registry, plugin_warnings) merging built-ins and entry_points."""
    registry = dict(BUILTIN_ADAPTERS)
    warnings: list[str] = []
    try:
        eps = metadata.entry_points(group=ENTRY_POINT_GROUP)
    except Exception as exc:
        return registry, [f"entry_points lookup failed: {exc}"]
    for ep in eps:
        try:
            cls = ep.load()
            if not (isinstance(cls, type) and issubclass(cls, BaseAdapter)):
                warnings.append(f"plugin '{ep.name}' is not a BaseAdapter subclass")
                continue
            registry[ep.name] = cls
        except Exception as exc:
            warnings.append(f"failed to load plugin '{ep.name}': {exc}")
    return registry, warnings


def available_adapter_names() -> tuple[str, ...]:
    registry, _ = discover_adapters()
    return tuple(registry.keys())


def adapter_for(name: str, root=None) -> BaseAdapter:
    registry, _ = discover_adapters()
    cls = registry.get(name)
    if cls is None:
        raise ValueError(f"unknown adapter: {name}")
    return cls(root)
