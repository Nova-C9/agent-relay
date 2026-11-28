# agent-relay 演进路线图与扩展架构设计（v0.2 – v0.4）

本文档规划 `agent-relay` 从单机 Windows 验证版（`v0.1.0`）演进为**全平台、全模型、可插拔生态**的本地/远程多 AI 协同框架的设计蓝图。

---

## 1. 全平台与运行环境适配（OS & Runtime Matrix）

| 平台 / 环境 | 当前状态（v0.1.0） | 优化目标（v0.2+） | 关键技术方案 |
| --- | --- | --- | --- |
| **Windows 原生** | ✅ 实机验收通过 | 增强零依赖兼容与路径处理 | 保留 `watchfiles` (`ReadDirectoryChangesW`) + Job Object；新增 `agent-relay doctor` 自动检测 PowerShell 版本、`codex`/`claude` 路径与长路径策略 |
| **Windows + WSL2** | 未专项适配 | 跨宿主/WSL 透明协同 | 支持 `workdir` 路径自动转换（`D:\...` ↔ `/mnt/d/...`），支持通过 `wsl.exe -d <distro>` 调用 WSL 内的 Linux AI CLI |
| **macOS (Apple Silicon / Intel)** | CI 覆盖 | 实机验收 + 原生打包 | 验证 `FSEvents` 延迟与 `codex_gui` 桌面端兼容；提供 Homebrew Formula 与 `pipx` 一键安装 |
| **Linux 桌面 / 无头服务器** | CI 覆盖 | 容器/SSH 远端协同 | 优化 `inotify` watch 数量限制提示；支持无头服务器纯 CLI 编排与 `systemd` 后台 worker |
| **受限环境（无 Rust 轮子）** | 强依赖 `watchfiles` | 可选纯标准库降级后端 | 抽象 `WatcherBackend`：`watchfiles`（首选）→ macOS `select.kqueue` / Linux `ctypes inotify` / 轻量退避回退（仅在不支持原生事件的网络盘/NFS 上启用） |

---

## 2. 多模型与多 Agent 适配器生态（Model & Agent Adapters）

### 2.1 规划新增的内置一等适配器

| 适配器名 | 目标工具 / 模型 | 接入方式 | 会话保持 | 典型角色定位 |
| --- | --- | --- | --- | --- |
| `gemini_cli` | **Gemini CLI** | `gemini -p --output-format stream-json` | `--resume <session_id>` | 长上下文代码审查、架构设计、多文件检索 |
| `opencode` | **OpenCode** | `opencode run --format json` | `--session <id>` | 开源多模型编码代理（可切 DeepSeek / Qwen / Claude / GPT） |
| `aider` | **Aider** | `aider --message-file ... --yes --no-auto-commits` | Git 历史 + chat history | 精准补丁生成、重构与测试补全 |
| `openai_http` | **OpenAI 兼容 API / Ollama / vLLM / DeepSeek / Qwen** | 原生 HTTP SSE 流式调用（无需安装外部 CLI） | 本地 `.agent-relay/chats/<role>.jsonl` 维护多轮消息 | 离线本地大模型、低成本审查/总结/翻译节点 |
| `ssh_remote` | **远端 Linux GPU 服务器上的任意 Agent** | `ssh <host> agent-relay run ...` | 复用远端工作区状态 | 本地轻薄本编排 + 远端算力机跑 CUDA/科学计算 |

### 2.2 第三方插件发现机制（`entry_points`）

为避免核心仓库无限膨胀，v0.2 引入标准的 Python `entry_points` 插件协议：

```toml
# 任意社区扩展包的 pyproject.toml
[project.entry-points."agent_relay.adapters"]
my_agent = "agent_relay_myagent:MyAgentAdapter"
```

用户只需 `pip install agent-relay-myagent`，`agent-relay bind role --adapter my_agent` 即可自动识别，无需修改核心源码。

---

## 3. 核心能力升级（Orchestration & Reliability）

### 3.1 `agent-relay doctor`（一键环境自检）
输出结构化 JSON，自动检查：
- Python 版本、OS 类型、原生文件监听后端是否可用；
- 本机已安装的外部 CLI（`codex`、`claude`、`gemini`、`opencode`、`git`）及其版本号与子命令支持情况（如是否支持 `codex queue`）；
- 当前工作区 `.agent-relay/sessions.json` 中每个已绑定角色的连通性健康检查。

### 3.2 声明式多 AI 流水线（`agent-relay pipeline`）
支持用极简 YAML 定义常用多 AI 协作 DAG（有向无环图），一次启动自动串联：

```yaml
name: accuracy-and-speed-opt
steps:
  - id: baseline
    agent: codex
    prompt_file: prompts/baseline.md
  - id: review
    agent: gemini
    depends_on: [baseline]
    prompt: "根据基线报告定位精度与性能瓶颈，输出优化方案"
  - id: implement
    agent: codex
    depends_on: [review]
    prompt: "按方案修改代码并跑回归测试"
  - id: audit
    agent: claude
    depends_on: [implement]
    prompt: "独立审阅 diff 与守恒性约束"
```

### 3.3 独立 MCP Server 模式（`agent-relay mcp`）
在 v0.1 已有 `register_tools` 钩子的基础上，补齐开箱即用的 CLI 入口：
- `agent-relay mcp --transport stdio`（对接 Antigravity / Claude Desktop / Cursor / Codex）
- `agent-relay mcp --transport streamable-http --port 8765`（支持多客户端共享同一本地协同总线）
- 异步工具模式：`dispatch_task` + `wait_task` + `get_status`，彻底规避长任务触发 MCP 单次调用超时。

### 3.4 崩溃恢复与任务观测（`agent-relay recover`）
- Worker 启动时写入 `pid` 与心跳时间戳；
- `agent-relay recover` 自动扫描孤儿 `running` 任务（对应 PID 已退出但未写终态），标记为 `abandoned` 并释放会话排他锁，支持 `--retry` 一键重跑。

---

## 4. 分版本发布规划

| 版本 | 核心交付 | 验收目标 |
| --- | --- | --- |
| **v0.1.0**（已发布） | 跨平台核心 CLI、4 个基础适配器、`skills/agent-relay`、Windows 实机验证 | 29/29 单测 + Windows `codex_exec` & `codex_gui` 实机通过 |
| **v0.2.0** | `gemini_cli` + `openai_http`（含 Ollama/DeepSeek/Qwen）适配器、`agent-relay doctor`、`entry_points` 插件机制 | 新增 20+ 单测 + 三平台 CI 全绿 + 本地 Ollama/Gemini 实机验证 |
| **v0.3.0** | `agent-relay pipeline`（YAML DAG 编排）、`agent-relay mcp` 独立服务、`agent-relay recover` 崩溃恢复 | 端到端 3-Agent 串联/并行流水线实测通过 |
| **v0.4.0** | `wsl2` 路径桥接、`ssh_remote` 远端算力编排、PyPI 正式发包与 Homebrew/Scoop 安装支持 | `pip install agent-relay` 一键安装 |
