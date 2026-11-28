"""Optional registration hook for an embedding server with a tool() decorator."""
from .orchestrator import Orchestrator
from .store import Store


def register_tools(server, workspace):
    """Register tools on the caller's server for one initialized workspace."""
    store = Store(workspace)
    orchestrator = Orchestrator(store)

    @server.tool()
    async def run_agent_task(to: str, prompt: str, timeout: float = 600,
                             context_from: list[str] | None = None) -> dict:
        """Run a bound agent and return its terminal task summary."""
        task = await orchestrator.run(to, prompt, timeout, context_from=context_from or [])
        return task.summary()

    @server.tool()
    def dispatch(to: str, prompt: str, timeout: float = 600) -> dict:
        """Dispatch a task and return its ID immediately."""
        return orchestrator.dispatch(to, prompt, timeout).summary()

    @server.tool()
    def status(task_id: str) -> dict:
        """Read the current task summary."""
        return store.list([task_id])[0].summary()
