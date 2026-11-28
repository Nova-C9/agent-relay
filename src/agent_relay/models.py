from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from uuid import uuid4


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


TERMINAL = {"completed", "failed", "timeout", "cancelled", "abandoned"}


@dataclass
class SessionConfig:
    adapter: str
    workdir: str
    thread_id: str | None = None
    rollout_path: str | None = None
    options: dict = field(default_factory=dict)


@dataclass
class AgentMessage:
    final_answer: str
    artifacts: list[str] = field(default_factory=list)


@dataclass
class TaskResult(AgentMessage):
    raw_event_count: int = 0
    error: str | None = None


@dataclass
class Task:
    agent: str
    prompt: str
    timeout_sec: float
    retries: int = 0
    context_files: list[str] = field(default_factory=list)
    context_from: list[str] = field(default_factory=list)
    task_id: str = field(default_factory=lambda: "t_" + uuid4().hex)
    correlation_id: str = field(default_factory=lambda: "corr_" + uuid4().hex)
    created_at: str = field(default_factory=now)
    started_at: str | None = None
    finished_at: str | None = None
    attempt: int = 0
    status: str = "pending"
    cancel_requested: bool = False
    worker_pid: int | None = None
    result: TaskResult | None = None

    @classmethod
    def load(cls, data: dict):
        data = data.copy()
        if data.get("result"):
            data["result"] = TaskResult(**data["result"])
        return cls(**data)

    def summary(self) -> dict:
        duration = 0
        if self.started_at:
            end = datetime.fromisoformat(self.finished_at or now())
            duration = round((end - datetime.fromisoformat(self.started_at)).total_seconds() * 1000)
        return {
            "ok": self.status not in {"failed", "timeout", "cancelled", "abandoned"},
            "task_id": self.task_id, "correlation_id": self.correlation_id,
            "agent": self.agent, "status": self.status, "duration_ms": duration,
            "attempt": self.attempt, **asdict(self.result or TaskResult("")),
        }


@dataclass
class Event:
    type: str
    task_id: str | None = None
    correlation_id: str | None = None
    data: dict = field(default_factory=dict)
    timestamp: str = field(default_factory=now)
