<div align="center">

<img src="docs/assets/cover.png" alt="traceEnv 封面" width="100%" />

<br />
<br />

[![CI](https://img.shields.io/github/actions/workflow/status/judgedee777-del/traceEnv-/ci.yml?branch=main&style=for-the-badge&logo=githubactions&logoColor=white&label=CI)](https://github.com/judgedee777-del/traceEnv-/actions/workflows/ci.yml)
[![Node.js](https://img.shields.io/badge/Node.js-%3E%3D18.0-339933?style=for-the-badge&logo=nodedotjs&logoColor=white)](https://nodejs.org/)
[![Python](https://img.shields.io/badge/Python-%3E%3D3.10-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Anti-Detection](https://img.shields.io/badge/Anti--Detection-40%2F40%20Dual--Profile-2ea043?style=for-the-badge&logo=shield&logoColor=white)](docs/anti-detection-40.md)
[![Speedup](https://img.shields.io/badge/Daemon%20Pipeline-325x%20Faster-39c5cf?style=for-the-badge&logo=lightning&logoColor=white)](#性能压测与-40-项反检测矩阵)
[![License](https://img.shields.io/badge/License-MIT-8b949e?style=for-the-badge)](LICENSE)

<p align="center">
  <strong>40 项反检测隔离 JS 浏览器沙箱基座 + 面向 AI-CLI 协同的 6 阶段自动化前端分析工作流</strong><br />
  零第三方强依赖（纯 Python 3.10+ &amp; Node.js 18+）· 分层补丁隔离 · 单次遍历真差集对账 · <code>--daemon</code> 毫秒级常驻 V8 管道
</p>

<p align="center">
  <a href="#30-秒快速上手零外部浏览器依赖">⚡ 30 秒体验</a> ·
  <a href="#性能压测与-40-项反检测矩阵">📊 性能与反检测</a> ·
  <a href="#核心模块详解">🧩 模块详解</a> ·
  <a href="#6-阶段工作流端到端演示">🖥️ 实战演示</a> ·
  <a href="#上游生态与致谢">🤝 上游生态</a> ·
  <a href="#深度技术文档">📚 文档索引</a>
</p>

> **上游生态说明**：本项目 Stage 1 的内核级取证与轨迹日志协议适配自开源项目 [**qdykernel/ruyiPage**](https://github.com/qdykernel/ruyiPage) 配套定制 Firefox 内核的 **DOMTrace / JSCall（`MOZ_DOM_*`）** 追踪体系，详见 [上游生态与致谢](#上游生态与致谢) 及 [接入指南](docs/capture-adapter.md)。

</div>

---

## 为什么做 `traceEnv`？

在现代前端反爬/安全分析与浏览器环境仿真（俗称“补环境”）中，传统零散脚本普遍存在 **4 个工程顽疾**：

| 传统“手写补环境”痛点 | `traceEnv` 的系统化工程解 |
| :--- | :--- |
| **宿主泄露 & 原型穿帮**：一跑就被 `process`、`Function.prototype.toString`、自有属性挂载或双核缝合指纹识破 | 沉淀 **40 项硬核反检测基座**（[templates/env_base.js](templates/env_base.js)），Chrome / Firefox 双画像强自洽，通过严格自动化门禁 |
| **瞎猜缺什么 API**：全靠报错驱动一遍遍试错，极易被站方反爬探针（`__playwright` / `_phantom`）带偏 | **单次流式真差集对账（`diff`）**：自动扣除 `host_mutation` 误报，实跑沙箱精确列出缺失 API 与多余暴露属性 |
| **一站点一坨屎山**：每接一个目标就复制一份几千行的环境文件，基座升级无法复用 | **强分层隔离**：共享基座不动，目标差异只写几十行 [env_patch.js](templates/env_patch_template.js)，加载后自动销毁桥接变量 |
| **冷启动慢 & AI 难协同**：每次调 `node` 子进程耗时 ~85ms；输出是杂乱文本，AI Agent 难以编排 | **`--daemon` 常驻管道提速 325x（P50 0.22ms）** + 7 个正交子命令全支持 `--json`，开箱接入 Claude Code / Codex / Antigravity |

---

## 性能压测与 40 项反检测矩阵

<div align="center">
  <img src="docs/assets/benchmark-daemon.png" alt="traceEnv --daemon 常驻管道 325x 性能对比与 40 项反检测矩阵" width="96%" />
</div>

<br />

在 Windows 11 + Node.js `v22.16.0` + Python `3.13` 下，使用内置靶场 [`examples/demo_guard/`](examples/demo_guard/)（每次完整运行 7 项浏览器环境检测 + Cookie 读写 + 签名计算）执行 `python scripts/benchmark.py` 实测结果：

| 运行模式 | 样本数 | 平均耗时 (ms) | P50 (ms) | P99 (ms) | 吞吐 (QPS) | 关键特性 |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `subprocess` 冷启动 | 15 | 83.90 | 83.15 | 88.36 | 11.9 | 每次冷起 Node V8 上下文 |
| **`--daemon` 常驻管道** | 100 | **0.26** | **0.22** | **0.65** | **3878.0** | **325.4x 吞吐加速 · P50 延迟 -99.7% · 跨请求保活 Cookie** |

---

## 6 阶段工作流端到端演示

仓库内置 100% 脱敏自造靶场 [`examples/demo_guard/`](examples/demo_guard/)（包含合成 DOMTrace / HTTP / Cookie / JSCall 轨迹与 7 项环境探针），**无需安装任何定制浏览器**，克隆即可跑通完整 6 阶段闭环：

<div align="center">
  <img src="docs/assets/workflow-terminal.png" alt="traceEnv 6 阶段 AI-CLI 端到端演示输出" width="96%" />
</div>

```mermaid
flowchart LR
    C0["0. check\n双画像 40 项基座体检"] --> C1["1. capture (可选)\n内核级 DOMTrace/JSCall 采集"]
    C1 --> C2["2. analyze --json\n接口盘点 · 加密初判 · Cookie 归因"]
    C2 --> C3["3. locate --json\nHTTP 栈 + JSCall 调用树反查"]
    C3 --> C4["4. diff --json\n单次遍历真差集 -> 仅补 env_patch.js"]
    C4 --> C5["5. check <case> --strict\n案例 40 项严格反检测门禁"]
    C5 --> C6["6. verify --fixture / --daemon\n确定性对拍与常驻管道验证"]
```

---

## 核心模块详解

项目已完成 **PEP 621 标准模块化包重构**（`traceenv/` 包 + `pyproject.toml`），同时保留零安装直跑入口 `trace_env.py`：

### 一、Python 工作流引擎（`traceenv/`，零第三方强依赖）

| 模块 | 文件路径 | 核心职责 |
| :--- | :--- | :--- |
| **CLI 与配置中心** | [traceenv/cli.py](traceenv/cli.py)<br>[traceenv/config.py](traceenv/config.py) | 统一注册 7 个正交子命令与 `--version` / `--json` 输出规范；管理路径解析、双画像默认 UA 与可选外部采集环境变量 |
| **内置加密特征识别** | [traceenv/crypto.py](traceenv/crypto.py) | 零依赖香农信息熵计算与密文/编码特征推断（UUID / JWT / MD5 / SHA-1 / SHA-256 / 分组密文 / `Salted__` / 压缩 Base64 / 版本前缀包） |
| **Trace 与二进制解析** | [traceenv/trace_io.py](traceenv/trace_io.py) | 解析 HTTP 报文、提取多位置动态参数、构建服务端/JS Cookie 归因矩阵，并支持 `JSCT` 二进制 JSCall 同 PID 调用树切片 |
| **分层初始化与采集** | [traceenv/commands/init_cmd.py](traceenv/commands/init_cmd.py) | `init` 一键创建标准分层目录（`env_patch.js` / `sdk/` / `entry.js` / `session.json` / `fixture.json` / `verify.py`）；`capture` 对接可选外部 DOMTrace 浏览器 |
| **分析与定位引擎** | [traceenv/commands/analyze_cmd.py](traceenv/commands/analyze_cmd.py)<br>[traceenv/commands/locate_cmd.py](traceenv/commands/locate_cmd.py) | `analyze` 输出接口盘点 + 加密初判 + 可选 4 态扰动打靶（`--probe`）；`locate` 串联 HTTP 栈、DOM 事件、JSCall 真值与本地源码切片 |
| **单次遍历真差集对账** | [traceenv/commands/diff_cmd.py](traceenv/commands/diff_cmd.py) | `diff` 单次流式扫描 `page_domtrace.jsonl`，扣除 `host_mutation` 误报并实跑隔离沙箱比对缺漏/多余属性；可选 `--sync-session` 与 `--export-sdk` |
| **40 项门禁与验证器** | [traceenv/commands/check_cmd.py](traceenv/commands/check_cmd.py)<br>[traceenv/commands/verify_cmd.py](traceenv/commands/verify_cmd.py) | `check` 执行 Chrome/Firefox 双画像 40 项严格反检测体检；`verify` 驱动离线 Fixture 确定性对拍或真网多次验证（支持 `--daemon`） |

### 二、Node.js 隔离沙箱基座（`templates/`）

| 文件 | 核心职责 |
| :--- | :--- |
| [templates/env_base.js](templates/env_base.js) | **40 项反检测共享浏览器基座**：IIFE 隔离、`WeakMap` 零 Symbol 原生 `toString` 伪装、全原型链与 `Illegal invocation` 校验、V8 `%GetUndetectable()` 模拟 `document.all`、跨 Realm `Object` 收敛、Chrome / Firefox 双画像自洽 |
| [templates/runner_vm.js](templates/runner_vm.js) | **V8 `vm.createContext` 执行调度器**：支持 `--base-env` + `--patch-env` 分层加载、自动清理 `__TRACE_ENV_API__`、执行 `--self-check`（40 项体检）、`--probe-file`（真差集实跑探测）与 `--daemon`（行级 JSON 常驻管道） |
| [templates/env_patch_template.js](templates/env_patch_template.js) | 站点差异补丁标准模板（仅放目标特有属性、DOM 节点或外部桥接，严禁污染共享基座） |
| [templates/verify_template.py](templates/verify_template.py) | 案例验证模板（封装 `SandboxDaemon` 常驻管道复用类，支持 `--fixture` 离线对拍与实网 TLS 验证） |

---

## 30 秒快速上手（零外部浏览器依赖）

### 安装与运行方式（任选其一）

```bash
git clone https://github.com/judgedee777-del/traceEnv-.git
cd traceEnv-

# 方式 A：零安装直接运行（推荐快速体验）
python trace_env.py --version

# 方式 B：以标准 Python 模块运行
python -m traceenv check

# 方式 C：本地可编辑安装为全局命令 `trace-env`（PEP 621）
pip install -e .
trace-env --version
```

### 一键跑通内置脱敏靶场 `examples/demo_guard` 全 6 阶段

```bash
# 1. 核心组件 + Chrome / Firefox 双画像 40 项反检测基座体检
python trace_env.py check

# 2. 阶段 2：请求接口盘点、密码学特征初判与 Cookie 归因
python trace_env.py analyze examples/demo_guard --host demo.example.test --json

# 3. 阶段 3：串联 HTTP 栈、JSCall 真值与源码反查签名函数入口
python trace_env.py locate examples/demo_guard --param sign --value 9f86d081 --json

# 4. 阶段 4：单次遍历真差集对账（先测裸基座精准报缺，再测挂载 env_patch.js 后缺漏归零）
python trace_env.py diff examples/demo_guard --host demo.example.test --env templates/env_base.js --json
python trace_env.py diff examples/demo_guard --host demo.example.test --json

# 5. 阶段 5：对靶场案例执行 40 项严格反检测门禁
python trace_env.py check examples/demo_guard --strict --json

# 6. 阶段 6：离线确定性对拍（默认复用 --daemon 常驻 V8 管道）
python trace_env.py verify examples/demo_guard --fixture
```

<details>
<summary>📌 展开查看 7 个子命令速查表</summary>

| 子命令 | 阶段 | 核心用途 |
| :--- | :---: | :--- |
| `init <case>` | 初始化 | 创建位于 `cases/<case>/` 的标准分层案例目录（支持 `--profile chrome\|firefox`） |
| `capture` | 阶段 1 | 可选：调用环境变量 `TRACEENV_DOMTRACE_BIN` 指定的外部内核级 DOMTrace 浏览器取证 |
| `analyze <case>` | 阶段 2 | 盘点非静态 HTTP 接口、识别高熵加密参数、输出 Cookie 归因矩阵，支持 `--probe` 4 态扰动打靶 |
| `locate <case>` | 阶段 3 | 按参数名/密文片段/call_id 反查发包栈、DOM 写入点、JSCall 真值与同 PID 调用树切片 |
| `diff <case>` | 阶段 4 | 单次扫描轨迹扣除误报并实跑沙箱比对缺漏；支持 `--sync-session` 同步指纹与 `--export-sdk` 导出脚本 |
| `check [case]` | 阶段 5 | 无参数执行双画像 40 项健康体检；带目标对指定案例执行 `--strict` 40 项反检测门禁 |
| `verify <case>` | 阶段 6 | 执行 `--fixture` 离线确定性对拍，或开启 `--daemon` 进行高频常驻沙箱验证 |

</details>

---

## 使用规范与最佳实践

新建你自己的私有分析案例（自动创建在已被 `.gitignore` 忽略的 `cases/` 目录，防止误提交敏感数据）：

```bash
python trace_env.py init my_target --url https://demo.example.test/app --profile chrome
```

### 3 条核心工程红线
1. **严格分层隔离**：绝不为了迁就单个目标去改共享基座 `templates/env_base.js`；所有站点特有属性、DOM 与桥接一律写入 `cases/<name>/env_patch.js`。
2. **指纹与 TLS 同源**：`session.json` 中的 `profile`（`chrome` / `firefox`）与 `user_agent` 必须与传输层 `impersonate` 保持一致，杜绝双核缝合指纹。
3. **隐私绝对隔离**：`cases/` 与 `**/reports/` 默认忽略，严禁将真实业务 Cookie、会话令牌或抓包轨迹提交到公开仓库。

---

## 自动化测试（14 项全绿 · 零第三方测试框架依赖）

GitHub Actions 已配置在 **Ubuntu + Windows × Node 20 / 22 × Python 3.12** 四矩阵下持续回归：

```bash
# 1. Node.js 原生测试（5 项）：Chrome/Firefox 40 项自检、分层零泄漏、--probe-file 差集、--daemon 保活
npm test

# 2. Python 原生 unittest（9 项）：全 7 个子命令 + 模块入口 + demo_guard 端到端闭环 + 加密特征识别
python tests/test_cli_workflow.py

# 3. 性能压测（subprocess 冷启动 vs --daemon 常驻管道）
python scripts/benchmark.py
```

---

## 深度技术文档

| 文档 | 内容简介 |
| :--- | :--- |
| [使用规范与 4 大场景手册（docs/usage-guide.md）](docs/usage-guide.md) | 详述离线补环境、Trace 差集对账、`--daemon` 高频调用与目录规范 |
| [40 项反检测硬指标全解（docs/anti-detection-40.md）](docs/anti-detection-40.md) | 逐条拆解 13 项核心指标 + 27 项进阶指标的检测原理与反制实现 |
| [AI Coding Agent 协同指南（docs/ai-agent-workflow.md）](docs/ai-agent-workflow.md) | 如何在 Claude Code / Codex / Antigravity 中编排全量 `--json` 自动化闭环 |
| [外部内核级采集适配器（docs/capture-adapter.md）](docs/capture-adapter.md) | 可选：通过环境变量 `TRACEENV_*` 接入定制浏览器的 DOMTrace / JSCall 协议约定 |

---

## 目录结构

```text
traceEnv/
├── pyproject.toml                   # PEP 621 标准 Python 打包配置（安装后提供 trace-env 命令）
├── package.json                     # Node.js 沙箱原生测试与 40 项自检脚本
├── trace_env.py                     # 零安装直跑入口（向后兼容 python trace_env.py）
├── traceenv/                        # 模块化核心 Python 包（零第三方强依赖）
│   ├── cli.py                       # CLI 参数解析（--version / 7 子命令分发）
│   ├── config.py                    # 路径解析、常量表与外部适配器配置
│   ├── crypto.py                    # 零依赖香农熵与加密/编码特征识别器
│   ├── trace_io.py                  # HTTP / Cookie 归因与 JSCall 二进制调用树切片
│   └── commands/                    # init / analyze / locate / diff / check / verify 独立模块
├── templates/                       # 40 项反检测共享基座（env_base.js / runner_vm.js / 补丁模板）
├── examples/demo_guard/             # 100% 脱敏自造靶场（零外部浏览器依赖跑通 6 阶段）
├── scripts/benchmark.py             # 冷启动 vs --daemon 常驻管道压测脚本
├── tests/                           # Node 5 项 + Python 9 项自动化测试套件
└── docs/                            # 封面图、实测可视化图表 + 4 篇深度技术手册
```

---

## 上游生态与致谢

`traceEnv` 的日志解析协议（`page_domtrace.jsonl`、`JSCT` 二进制调用流、`absent_probe / host_mutation / iface_probe` 宿主探测事件）与 Stage 1 实机取证思路，建立在开源项目 **[qdykernel/ruyiPage](https://github.com/qdykernel/ruyiPage)** 提供的定制 Firefox 内核 **DOMTrace / JSCall（`MOZ_DOM_*` 追踪能力）** 之上。在此向原作者与社区贡献者致以诚挚感谢！

### 生态分工与版权边界

| 层级 | 负责项目 | 核心职责 | 开源协议 |
| :--- | :--- | :--- | :---: |
| **底层内核与实时取证** | **[qdykernel/ruyiPage](https://github.com/qdykernel/ruyiPage)**<br>（含 DOMTrace / JSCall / `jscall_decode.py`） | C++ 内核级 DOM/API 追踪、指纹伪装、二进制 JSCall 录制与解码 | BSD-3-Clause / MPL 2.0 |
| **上层分析、沙箱与工作流** | **`traceEnv`（本仓库）** | 6 阶段 AI-CLI 编排、加密初判、单次遍历真差集对账、40 项反检测 Node 隔离沙箱基座、`--daemon` 常驻管道 | MIT |

- **合规解耦引入**：为尊重上游版权与保持协议清晰，本仓库**不复制也不分发**上游 Firefox 二进制或 MPL 2.0 解码器源码，而是通过可选依赖 `pip install -e ".[capture]"` 与环境变量适配器按需对接（详见 [docs/capture-adapter.md](docs/capture-adapter.md)）。
- **离线独立可用**：即使不安装上游浏览器，`traceEnv` 自身 40 项反检测沙箱、分层补丁、CLI 工作流与脱敏靶场 `examples/demo_guard` 仍可 100% 独立运行。

---

## 免责声明（Disclaimer）

本项目仅用于 **浏览器运行时机制研究、JavaScript 沙箱隔离测试、前端安全评估与合法授权范围内的教育与研发用途**。仓库中所有示例与测试样本均为独立编写的脱敏演示代码，不包含任何第三方商业站点源码、密钥或上游定制浏览器二进制文件。请严格遵守所在国家与地区的法律法规，切勿用于任何未经授权的采集或破坏行为。

## License

[MIT](LICENSE)
