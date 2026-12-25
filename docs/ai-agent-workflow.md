# AI Coding Agent 人机协同工作流规范

`traceEnv` 所有 7 个子命令均原生支持 `--json` 结构化输出，专为 **Claude Code / Codex / Antigravity 等 AI Coding Agent** 的人机协同逆向分析设计。

---

## 核心协同原则

> **用 `trace_env.py --json` 获取高密度确定性真值，在 3 个关键决策点与人确认路线：能复用就不算、能纯算就不补环境、能分层差集就不盲补。**

## 6 阶段与 3 个人机互动检查点

```mermaid
flowchart LR
    S1["阶段 1: capture\n[互动点 1: 确认触发窗口]"] --> S2["阶段 2: analyze --json\n盘点接口/加密/Cookie"]
    S2 --> S3["阶段 3: locate --json\n[互动点 2: 定 L0/L1/L2 路线]"]
    S3 --> S4["阶段 4: diff --json\n单次遍历真差集对账"]
    S4 --> S5["阶段 5: check --strict\n40 项反检测严格体检"]
    S5 --> S6["阶段 6: verify --fixture\n[互动点 3: 验收交付]"]
```

### 1. 给 AI Agent 的标准调用约定
- 所有分析命令统一附加 `--json`，避免 Agent 解析易变的人类排版文本；
- 若调用可选实机采集命令 `capture`，附加 `--non-interactive`，在需要人工操作浏览器登录/触发目标请求时明确提示用户；
- 在阶段 3（`locate`）结束后，Agent 必须向用户汇报参数来源与调用栈结论，并按成本从低到高定路线：
  - **L0 会话复用**：服务端下发或 4 态扰动无差异 → 直接复用，不写多余代码；
  - **L1 白盒纯算**：调用树清晰 → 直接用 Python/Node 还原算法；
  - **L2 分层补环境**：仅修改 `cases/<name>/env_patch.js`，严禁改动共享 `templates/env_base.js`。
- 阶段 4（`diff`）必须严格以 `sandbox_diff.missingApis` 为准按需补齐，补完后必须跑通阶段 5（`check <case> --strict --json`）和阶段 6（`verify <case> --fixture`）。
