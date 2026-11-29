**[English](README.md) | [简体中文](README.zh-CN.md)**

# agent-relay

> 跨平台、事件驱动、零轮询的本地多 AI 命令行协同编排工具与 Agent Skill（支持 Windows / macOS / Linux，Python 3.11+）。

[![CI](https://img.shields.io/badge/CI-Windows%20%7C%20macOS%20%7C%20Linux-blue)](.github/workflows/tests.yml)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

---

## 为什么做 `agent-relay`？

日常研发中，我们常希望让 **Antigravity / Gemini** 做架构设计与审查，把编码与压测交给 **Codex**，再让 **Claude Code** 或其他本地 AI CLI 做并行复核。传统胶水脚本往往存在以下痛点：

- 依赖 `sleep` 轮询，浪费 Token 且响应慢；
- 绑定特定系统调用（如 macOS 专属 `kqueue`），无法在 Windows / Linux 运行；
- 缺乏统一状态机、超时清理子进程树与并发保护，多任务并行容易串台。

**`agent-relay`** 通过**原生 OS 文件事件监听（`watchfiles`）+ 结构化 CLI 流 + 阻塞退出唤醒机制**解决上述问题：

- **真正跨平台**：Windows（`ReadDirectoryChangesW` + Job Object 进程树清理）、macOS（`FSEvents`）、Linux（`inotify`）开箱即用。
- **零轮询异步唤醒**：主控 Agent 后台执行 `agent-relay run` 或 `wait` 后即可挂起；目标 AI 完成后进程立即向 `stdout` 输出单行严格 JSON 并退出，自动唤醒主控 Agent。
- **双模式支持 Codex**：既支持稳定无依赖的 `codex exec --json / resume`，也支持保留桌面 GUI 实时会话的 `codex queue + rollout JSONL 监听`。
- **低 Token 产物交接（Artifact-First）**：大段代码、日志、测试报告写入 `.agent-relay/artifacts/`，Agent 之间只传递摘要与文件路径。
- **自带标准 Agent Skill**：内置 [`skills/agent-relay/SKILL.md`](skills/agent-relay/SKILL.md)，可一键安装到 Antigravity / Codex / Claude Code。

---

## 架构概览

```mermaid
flowchart LR
    Host["主控 Agent\n(Antigravity / Gemini 等)"] --> CLI["agent-relay CLI\n(单行 JSON 输出 / 退出唤醒)"]
    CLI --> Core["Orchestrator Core\n(任务状态机 / 文件锁 / 审计日志 / 进程树清理)"]
    Core --> A1["codex_exec\ncodex exec --json / resume"]
    Core --> A2["codex_gui\ncodex queue + watchfiles"]
    Core --> A3["claude_code\nclaude -p stream-json"]
    Core --> A4["generic_cli\n任意自定义 CLI / 脚本"]
```

---

## 快速开始

### 1. 安装 CLI（Python 3.11+）

```bash
git clone https://github.com/Nova-C9/agent-relay.git
cd agent-relay
python -m pip install -e ".[dev]"
python -m pytest -v
```

> 使用前需在本机独立完成对应厂商 CLI（如 `codex`、`claude`）的安装与登录。

### 2. 作为 Agent Skill 安装（推荐）

本仓库内置标准 Skill 目录 [`skills/agent-relay/`](skills/agent-relay/SKILL.md)：

```text
skills/agent-relay/
├── SKILL.md                        # 主 Skill 指令（触发条件与标准流程）
├── references/protocol.md          # JSON 输出契约、适配器配置与排障手册
└── examples/multi-ai-workflow.md   # 多 AI 迭代优化实战示例
```

- **Antigravity 全局生效（Windows PowerShell）**：
  ```powershell
  Copy-Item -Recurse -Force .\skills\agent-relay "$HOME\.gemini\config\skills\agent-relay"
  ```
- **macOS / Linux 全局生效**：
  ```bash
  mkdir -p ~/.gemini/config/skills
  cp -r ./skills/agent-relay ~/.gemini/config/skills/agent-relay
  ```
- **仅当前项目生效**：将 `skills/agent-relay` 复制到目标项目的 `.agents/skills/agent-relay`。

### 在 Antigravity 对话中一句话用起来（推荐模板）

装好 Skill 后，直接在 Antigravity 对话里发以下模板之一即可。**同一工作区跑多个无关任务时，给每个任务起不同的角色名**（如 `codex-backend`、`codex-bench`）即可完全隔离、互不串台：

- **方式 A：自动新开独立 Codex 会话（最省事，无需 Thread ID）**
  ```markdown
  请先阅读 `.agents/skills/agent-relay/SKILL.md`，用 `agent-relay` 新建绑定 `codex_exec` 角色（例如 `codex-worker`），然后通过 `agent-relay run --to codex-worker` 后台异步派发以下任务并等待自动唤醒回传：
  - <你的具体任务>
  ```
- **方式 B：联动 Codex 桌面窗口（零感自动发现 / 自动新建，无需手动问 Thread ID）**
  直接对 Antigravity 说：
  ```markdown
  请先阅读 `.agents/skills/agent-relay/SKILL.md`，用 `agent-relay` 将角色 `codex-gui` 绑定到 `codex_gui`（开启 `--auto-discover --auto-create --launch-app`），然后通过 `agent-relay run --to codex-gui` 后台异步派发以下任务并等待自动唤醒回传：
  - <你的具体任务>
  ```
  *(自动匹配当前项目已有 Codex 会话；若无会话则自动新建并可拉起桌面端；仅在存在多个歧义会话时才询问确认。)*

### 3. 第一次双向协同测试

#### 模式 A：`codex_exec`（跨平台推荐默认）

```bash
agent-relay init
agent-relay bind coder --adapter codex_exec --options-file options.json
agent-relay run --to coder --prompt "只输出 2 加 2 的数字结果，不要修改文件" --timeout 90
```

`options.json` 示例（推荐用 `--options-file`，避免 Windows PowerShell 5.1 引号转义问题）：
```json
{
  "sandbox": "read-only",
  "extra_args": ["--skip-git-repo-check"]
}
```

#### 模式 B：`codex_gui`（保留 Codex 桌面端可视会话）

1. 在你打开的 Codex 桌面窗口询问当前会话的 `Thread ID`。
2. 绑定并派发：
   ```bash
   agent-relay init
   agent-relay bind codex-gui --adapter codex_gui --thread-id <THREAD_ID>
   agent-relay run --to codex-gui --prompt "只回复 ACK_OK，不要修改文件" --timeout 120
   ```
   指令会直接出现在你的 Codex 桌面会话中，回复完成后 `agent-relay` 通过 OS 原生文件事件立刻返回 JSON 并退出。

---

## 核心命令一览

所有命令默认在当前目录操作，可通过前置 `--workspace PATH` 或环境变量 `AGENT_RELAY_WORKSPACE` 指定目标项目；`stdout` 严格输出单个 UTF-8 JSON 对象，适配器 `stderr` 统一记录在 `.agent-relay/logs/<task_id>.log`。

| 命令 | 说明 |
| --- | --- |
| `agent-relay init` | 初始化 `.agent-relay/`（幂等，保留已有绑定与任务） |
| `agent-relay bind NAME --adapter TYPE` | 绑定角色（支持 `--workdir`、`--thread-id`、`--rollout-path`、`--options-file`） |
| `agent-relay run --to NAME --prompt TEXT` | 一站式派发并阻塞等待完成（支持 `--prompt-file`、`--file`、`--context-from`、`--timeout`、`--retries`） |
| `agent-relay dispatch --to NAME ...` | 后台派发任务并立即返回 `task_id`，适合多 AI 并行 Fan-out |
| `agent-relay wait --task-id ID1,ID2 --mode all\|any` | 事件驱动阻塞等待一个或多个任务结束，适合 Fan-in 汇总 |
| `agent-relay status [--task-id ID]` | 查询单个或全部任务状态快照 |
| `agent-relay cancel --task-id ID` | 取消运行中任务并清理整棵子进程树 |
| `agent-relay doctor` | 一键环境自检（OS、Python、`watchfiles`、本机 CLI 与绑定角色健康度） |
| `agent-relay recover [--dry-run]` | 扫描已退出的孤儿 worker 任务，标记为 `abandoned` 并释放会话锁 |

---

## 并行编排与产物交接示例

```powershell
# 1. 并行派发给 Codex 与 Claude Code（Fan-out）
$a = agent-relay dispatch --to coder --prompt-file .agent-relay/artifacts/spec.md | ConvertFrom-Json
$b = agent-relay dispatch --to reviewer --prompt-file .agent-relay/artifacts/spec.md | ConvertFrom-Json

# 2. 单条命令事件驱动等待全部完成（Fan-in）
agent-relay wait --task-id "$($a.task_id),$($b.task_id)" --mode all --timeout 600

# 3. 将上游摘要与产物路径自动传递给下游审阅
agent-relay run --to reviewer --prompt "核对实现与需求" --context-from $a.task_id
```

需要交付文件时，只需提示目标 AI 将产物写入工作区并在最终回复返回如下 JSON（同时也兼容纯文本回复）：

```json
{"final_answer": "已完成重构，全部测试通过。", "artifacts": [".agent-relay/artifacts/report.md"]}
```

---

## 支持的适配器

| 适配器 | 底层机制 | 特点 |
| --- | --- | --- |
| `codex_exec` | `codex exec --json -` / `exec resume` | 自动保存并续接 `thread_id`，最稳健 |
| `codex_gui` | `codex queue` + `watchfiles` 监听 `rollout-*.jsonl` | 保留桌面端实时对话记录，入队前记偏移防竞态 |
| `claude_code` | `claude -p --output-format stream-json --verbose` | 自动保存并续接 `session_id` |
| `gemini_cli` | `gemini -p --output-format stream-json` | 自动保存并续接 `session_id`（`--resume`） |
| `openai_http` | 标准库直连 `/v1/chat/completions`（零新增依赖） | 直连 Ollama / vLLM / DeepSeek / Qwen / OpenAI，本地维护多轮上下文 |
| `generic_cli` | 自定义 `cmd_template` + `text/json/jsonl` + `JMESPath` | 零代码接入 Aider、OpenCode 或自定义脚本 |
| 第三方插件 | Python `entry_points("agent_relay.adapters")` | `pip install` 社区扩展包即插即用 |

更多适配器参数与协议细节见 [`skills/agent-relay/references/protocol.md`](skills/agent-relay/references/protocol.md)。

---

## 状态目录与工程特性

- **目录结构**：`.agent-relay/` 下包含 `sessions.json`、`events.jsonl`、`tasks/`、`prompts/`、`logs/`、`artifacts/`。
- **原子持久化与并发保护**：跨进程文件锁（`portalocker`）+ 同目录临时文件 `os.replace` 原子替换；禁止同一已绑定会话并发串台。
- **进程树彻底清理**：Windows 使用 `CREATE_NEW_PROCESS_GROUP` + Job Object + `taskkill /F /T /PID`；POSIX 使用 `start_new_session=True` + `os.killpg`。
- **可选 MCP 扩展**：提供 `agent_relay.mcp_server.register_tools(server, workspace)`，可向支持 `tool()` 装饰器的 MCP Server 注册 `run_agent_task`、`dispatch`、`status`。
- **完整测试报告与路线图**：参见 [TEST-REPORT.md](TEST-REPORT.md)、[CHANGELOG.md](CHANGELOG.md) 与 [ROADMAP.md](ROADMAP.md)。

---

## 版权与商标声明

- 本项目采用 [MIT License](LICENSE) 开源，全部源码、测试与 Skill 文档均为独立原创实现。
- 运行时第三方依赖均采用宽松开源协议：`watchfiles` (MIT)、`jmespath` (MIT)、`portalocker` (BSD-3-Clause)、`pywin32` (PSF-2.0)。
- 本文档提及的 Antigravity、Gemini、Codex、Claude Code 等产品名称均为各自权利人的商标。本项目为独立社区开源工具，与 Google、OpenAI、Anthropic 无任何隶属或官方背书关系。