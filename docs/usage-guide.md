# traceEnv 使用规范与最佳实践

本文档规定 `traceEnv` 的 4 种标准使用场景、工程红线与常见问题排障方法。

---

## 一、环境要求

| 依赖 | 版本要求 | 用途 | 必要性 |
| :--- | :--- | :--- | :---: |
| **Node.js** | `>= 18.0`（推荐 20/22） | 运行隔离 `vm` 沙箱与 `--allow-natives-syntax` | **必需** |
| **Python** | `>= 3.10` | 运行 `trace_env.py` CLI、测试与压测 | **必需** |
| `curl_cffi` | 最新版 | 实网 TLS 指纹连续验证与 4 态扰动打靶 | 可选 |
| 外部 DOMTrace 浏览器 | — | Stage 1 实机取证采集（详见 [capture-adapter.md](capture-adapter.md)） | 可选 |

---

## 二、4 种标准使用场景

### 场景 1：30 秒开箱自检与内置靶场全链路演示（零外部浏览器依赖）

```bash
# 1. 核心组件 + Chrome/Firefox 双画像 40 项反检测基座体检
python trace_env.py check

# 2. 对内置脱敏靶场执行 API 盘点、加密特征初判与 Cookie 归因
python trace_env.py analyze examples/demo_guard --host demo.example.test --json

# 3. 结合 HTTP 栈与 JSCall 日志反查签名函数入口
python trace_env.py locate examples/demo_guard --param sign --value 9f86d081 --json

# 4. 单次流式遍历真差集对账（对比无补丁基座 vs 分层补丁）
python trace_env.py diff examples/demo_guard --host demo.example.test --env templates/env_base.js --json
python trace_env.py diff examples/demo_guard --host demo.example.test --json

# 5. 对案例执行 40 项严格反检测自检
python trace_env.py check examples/demo_guard --strict --json

# 6. 离线确定性对拍（不发任何网络请求，默认使用 --daemon 常驻管道）
python trace_env.py verify examples/demo_guard --fixture
```

---

### 场景 2：新建独立研究案例（纯补环境与离线对拍工作流）

```bash
# 1. 初始化分层案例目录（自动位于 cases/<name>/，默认被 .gitignore 保护）
python trace_env.py init my_target --url https://demo.example.test/app --profile chrome
```

初始化后的标准目录结构：

```text
cases/my_target/
├── env_patch.js      # 本目标独有的差异补丁（通过 __TRACE_ENV_API__ 编写，零改基座）
├── sdk/              # 目标脚本目录（runner_vm.js 按文件名排序自动加载）
├── entry.js          # 签名调用入口（读取 __PAYLOAD__ 并返回对象或 Promise）
├── session.json      # 指纹画像、UA、URL、Cookie 快照
├── fixture.json      # 离线对拍样本：{"samples": [{"payload": {...}, "expected": {...}}]}
├── verify.py         # 验收脚本（支持 --fixture / --daemon / -n 5）
└── trace/            # 可选：存放外部采集的 DOMTrace/HTTP 日志
```

标准开发闭环：
1. 将待分析 JS 放入 `cases/my_target/sdk/`；
2. 编写 `entry.js` 调用目标导出函数并返回结果；
3. 仅在 `env_patch.js` 中补全目标特有属性/原型（参考 `examples/demo_guard/env_patch.js`）；
4. 执行 `python trace_env.py check my_target --strict --json` 确保未引入任何全局泄漏或检测回退；
5. 在 `fixture.json` 填入期望输出，执行 `python trace_env.py verify my_target --fixture` 完成回归校验。

---

### 场景 3：接入可选内核级 DOMTrace 浏览器（完整 6 阶段取证工作流）

配置好 [capture-adapter.md](capture-adapter.md) 中的环境变量后，按 6 阶段推进：

1. **取证 (`capture`)**：支持 `--mode full`、`--gate` 窗口开关、`--deterministic --seed 1337` 固定时间/随机源、`--dump-source`、`--closure-url`、`--wasm`；
2. **盘点 (`analyze`)**：输出非静态 API 清单、高熵动态参数、密码学算法族假设、Cookie 归因（服务端 `Set-Cookie` vs JS 写入栈）及可选 4 态扰动打靶（`--probe`）；
3. **定位 (`locate`)**：串联 XHR/HTTP 发起栈 + JSCall 真值 + 同 PID 调用树切片 + 源码上下文；
4. **对账 (`diff`)**：单次流式遍历自动扣除 `host_mutation` 误报、置顶反爬探针、实跑沙箱比对缺失与多余暴露属性，并支持 `--sync-session` 与 `--export-sdk`；
5. **体检 (`check --strict`)**：40 项反检测基座全绿验收；
6. **验证 (`verify`)**：先跑 `--fixture` 离线对拍，再跑 `-n 5 --delay 2.0 --daemon` 连续验收。

---

### 场景 4：作为 Python 高吞吐常驻签名引擎嵌入

在高频调用场景中，**严禁每次签名重新 `subprocess.run(node ...)`**，应使用 `TraceEnvDaemon` 上下文管理器复用常驻 V8 沙箱（实测吞吐提升 >300x）：

```python
from examples.demo_guard.verify import TraceEnvDaemon

with TraceEnvDaemon() as daemon:
    for page in range(1, 101):
        res = daemon.sign({"action": "query", "page": page, "nonce": "n001"})
        print(page, res["sign"])
```

---

## 三、强制工程规范（必须遵守）

1. **严禁修改共享基座迁就单个目标**：`templates/env_base.js` 是通用 40 项反检测底座，一切目标特有属性必须写在 `cases/<name>/env_patch.js` 中，由 `runner_vm.js` 分层加载并在完成后销毁 `__TRACE_ENV_API__`。
2. **保持指纹与传输层同源一致**：`session.json` 中的 `profile`（`chrome` / `firefox`）与 `user_agent` 必须与 HTTP 客户端 TLS 指纹（`curl_cffi` `impersonate`）一致，避免出现 Firefox UA 搭配 Chrome 特有 `navigator.deviceMemory` 的缝合指纹。
3. **不向公开仓库提交敏感产物**：`cases/` 目录默认已被 `.gitignore` 忽略，请勿将真实业务 Cookie、Token、抓包原始日志或第三方闭源脚本提交至 Git。
4. **能复用不计算、能纯算不补环境**：优先依据 `analyze` 与 `locate` 证据定路线，避免对已废弃或服务端下发的参数做无意义补环境。
