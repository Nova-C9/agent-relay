# agent-relay 交付与验收报告

2026-11-28，Windows AMD64，系统版本 10.0.26200，Python 3.12.14。Phase 1 和 Phase 2 已实现。最终 pytest 收集并通过 29 项测试，耗时 35.59 秒。真实 Codex 问答返回了预期答案，进程退出码为 0。

## 安装与上手

项目位于本工作区的 `outputs/agent-relay/`。已在 `work/venv/` 虚拟环境中实际执行 `python -m pip install -e ".[dev]"`，安装版本为 `agent-relay 0.1.0`。`python -m pip check` 返回 `No broken requirements found.`。在安装目录、已激活 Python 3.11+ 环境的 PowerShell 7 或 POSIX shell 中，可执行以下命令。

```console
python -m pip install -e ".[dev]"
agent-relay init
agent-relay bind coder --adapter codex_exec --options '{"sandbox":"read-only","extra_args":["--skip-git-repo-check"]}'
agent-relay run --to coder --prompt "只输出 2 加 2 的数字结果" --timeout 90
```

并行派发、等待、取消、上下文交接和四类适配器的配置示例见 [README](README.md)。

## 交付文件

共 30 个文件。以下路径均相对于项目根目录。

```text
.github/workflows/tests.yml
.gitignore
README.md
TEST-REPORT.md
pyproject.toml
src/agent_relay/__init__.py
src/agent_relay/adapters/__init__.py
src/agent_relay/adapters/base.py
src/agent_relay/adapters/claude_code.py
src/agent_relay/adapters/codex_exec.py
src/agent_relay/adapters/codex_gui.py
src/agent_relay/adapters/generic_cli.py
src/agent_relay/adapters/process.py
src/agent_relay/bus.py
src/agent_relay/cli.py
src/agent_relay/config.py
src/agent_relay/mcp_server.py
src/agent_relay/models.py
src/agent_relay/orchestrator.py
src/agent_relay/store.py
src/agent_relay/watcher.py
src/agent_relay/worker.py
tests/conftest.py
tests/fake_agent.py
tests/test_codex_adapters.py
tests/test_mcp_hook.py
tests/test_orchestrator.py
tests/test_other_adapters.py
tests/test_store.py
tests/test_watcher.py
```

## Windows 测试

套件启动真实的本地 mock CLI、独立 worker 和子孙进程。文件通知使用本机的 watchfiles 后端。测试通过真实 CLI 获取 JSON，核对退出码、状态、答案、产物路径和审计事件。取消和超时两项测试先确认孙进程存在，再检查收到终态时该 PID 已退出。

| 验收项 | 测试内容 |
| --- | --- |
| 持久化 | 替换失败保留旧数据，4 个独立进程并发更新并读取 32 个绑定，重复初始化、会话排他和审计 JSONL。 |
| 原生文件事件 | 旧偏移、跨写入的 UTF-8 多字节字符、半行、同批多行、无关变更、文件替换、截断重写和静默超时。 |
| Codex Exec / GUI | 新建及续接、临时会话、事件过滤、终态错误、rollout 探测和缓存、入队期间已写完的回复、错误回合 ID、三种结束事件与最终消息回退。 |
| Claude / Generic | 会话 ID 回写和续接，忽略非终态结果，text / JSON / JSONL、JMESPath、错误结果、缺失命令、长 UTF-8 Prompt 的 stdin 和文件传输。 |
| 编排 | 两个适配器并行，独立的 all 和 any 等待者，等待超时后任务继续。跨工作目录传递摘要及产物路径，失败后重试，取消和执行超时清理进程树。 |
| 可选接口 | 用本地工具注册宿主调用 `run_agent_task`、`dispatch`、`status`，验证结果和上下文传递。 |

在项目根目录执行的最终测试命令如下。

```powershell
..\..\work\venv\Scripts\python.exe -m pytest -v -p no:cacheprovider --basetemp ..\..\work\delivery-test-tmp
```

以下为最终 pytest 的完整输出。退出码为 0。

```text
============================= test session starts =============================
platform win32 -- Python 3.12.14, pytest-9.2.0, pluggy-1.7.0 -- <VENV>\Scripts\python.exe
rootdir: <REPO_ROOT>\agent-relay
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.16.0
collecting ... collected 29 items

tests/test_codex_adapters.py::test_exec_new_and_resume PASSED            [  3%]
tests/test_codex_adapters.py::test_exec_failed_turn_and_final_phase PASSED [  6%]
tests/test_codex_adapters.py::test_gui_cli_discovers_and_persists_path PASSED [ 10%]
tests/test_codex_adapters.py::test_gui_queue_and_rollout[task_complete direct-direct \u2713] PASSED [ 13%]
tests/test_codex_adapters.py::test_gui_queue_and_rollout[turn.completed-fallback \u2713] PASSED [ 17%]
tests/test_codex_adapters.py::test_gui_queue_and_rollout[turn_complete prompt-file-case-fallback \u2713] PASSED [ 20%]
tests/test_mcp_hook.py::test_optional_registration_and_roundtrip PASSED  [ 24%]
tests/test_orchestrator.py::test_terminal_only_after_tree_cleanup[cancel] PASSED [ 27%]
tests/test_orchestrator.py::test_terminal_only_after_tree_cleanup[timeout] PASSED [ 31%]
tests/test_orchestrator.py::test_fanout_wait_modes_context_and_status PASSED [ 34%]
tests/test_orchestrator.py::test_retry_and_audit PASSED                  [ 37%]
tests/test_orchestrator.py::test_cli_errors_and_help_are_json PASSED     [ 41%]
tests/test_orchestrator.py::test_cleanup_survives_second_cancellation PASSED [ 44%]
tests/test_other_adapters.py::test_claude_resume_and_result_filter PASSED [ 48%]
tests/test_other_adapters.py::test_generic_json_and_jsonl PASSED         [ 51%]
tests/test_other_adapters.py::test_long_utf8_via_file_and_stdin PASSED   [ 55%]
tests/test_other_adapters.py::test_provider_text_artifact_envelope PASSED [ 58%]
tests/test_other_adapters.py::test_generic_failures_are_terminal[options0] PASSED [ 62%]
tests/test_other_adapters.py::test_generic_failures_are_terminal[options1] PASSED [ 65%]
tests/test_other_adapters.py::test_generic_failures_are_terminal[options2] PASSED [ 68%]
tests/test_other_adapters.py::test_generic_failures_are_terminal[options3] PASSED [ 72%]
tests/test_store.py::test_concurrent_store PASSED                        [ 75%]
tests/test_store.py::test_atomic_failure_preserves_original PASSED       [ 79%]
tests/test_store.py::test_conversation_reserved_until_terminal PASSED    [ 82%]
tests/test_watcher.py::test_offsets_partial_utf8_and_multiple_lines PASSED [ 86%]
tests/test_watcher.py::test_truncate_or_replace_discards_half_line[False] PASSED [ 89%]
tests/test_watcher.py::test_truncate_or_replace_discards_half_line[True] PASSED [ 93%]
tests/test_watcher.py::test_quiet_timeout_ignores_neighbor PASSED        [ 96%]
tests/test_watcher.py::test_truncate_and_regrow_between_notifications PASSED [100%]

============================= 29 passed in 35.59s =============================
```

## 本机真实 Codex 冒烟

本机 CLI 版本为 `codex-cli 0.171.0-alpha.13.2`。通过已安装的 `agent-relay.exe` 调用 `codex_exec`，保存审计信息的工作区为 `work/smoke/`。绑定选项指定 `read-only`、`--skip-git-repo-check` 和 `--ephemeral`。Prompt 要求仅返回算术结果并跳过工具调用。执行时向 Codex 的 stdin 传送 Prompt。

```console
agent-relay --workspace work/smoke run --to smoke --timeout 90 --prompt "Without using any tools, answer with just the decimal numeral for two plus two."
```

标准输出为以下单个 JSON 对象。另行从任务文件重建并校验了相同结果，并确认临时会话的 ID 未写入绑定。

```json
{"ok":true,"task_id":"t_5423ac580be54fc6b87c86ee2555d61e","correlation_id":"corr_61aa16ae5aed48d491414165234ec36f","agent":"smoke","status":"completed","duration_ms":10493,"attempt":1,"final_answer":"4","artifacts":[],"raw_event_count":6,"error":null}
```

## 环境与交付边界

- 主机默认 `python.exe` 指向 Python 3.9。实际安装和测试使用工作区独立的 Python 3.12.14 虚拟环境。
- Windows 执行沙箱阻塞了 `asyncio` 创建回环 socket pair。已获准在沙箱外运行涉及异步和子进程的测试及实际 Codex 调用。Codex 问答本身使用只读沙箱。
- 本地真实供应商验收覆盖 Codex Exec。其余适配器通过可重复的 mock 端到端测试。机器没有可运行的 WSL 发行版或 macOS 环境。三平台 CI 矩阵已提供，Linux 与 macOS 的实际运行结果待相应 runner 验证。
- GUI 使用本机 CLI 的 `queue --thread ID --message TEXT` 语法，并依赖 rollout 回显任务标记。取消清理本框架启动的进程。已在独立桌面会话内开始的模型回合，需由桌面端终止。
- Phase 3 交付可选工具注册接口。启动独立 stdio MCP 服务和工作流模板可在后续阶段接入。断电或外部强制终止 worker 后的自动状态恢复也尚未实现。
