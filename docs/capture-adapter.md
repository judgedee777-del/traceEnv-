# 可选：对接上游 ruyiPage（DOMTrace / JSCall 内核级取证）

`traceEnv` 的核心能力（40 项反检测沙箱、分层补丁、`init / analyze / locate / diff / check / verify`、离线对拍与 `--daemon` 常驻管道）**完全不依赖任何外部定制浏览器**，克隆后即可直接运行。

如果你需要启用 **Stage 1（`capture`）** 进行真实页面 C++ 级 DOMTrace / JSCall 取证，推荐对接开源上游项目 **[qdykernel/ruyiPage](https://github.com/qdykernel/ruyiPage)** 及其配套定制 Firefox 内核。

---

## 1. 获取上游 ruyiPage 与 DOMTrace 内核

可通过以下两种方式之一独立安装上游项目（遵循其原有 BSD-3-Clause / MPL 2.0 协议）：

```bash
# 方式 A：通过本项目的可选依赖组安装 ruyiPage
pip install -e ".[capture]"

# 或方式 B：直接从 PyPI 安装官方上游包
pip install ruyiPage --upgrade

# 安装上游配套的定制 Firefox runtime（含 MOZ_DOM_* 内核级追踪能力）
python -m ruyipage install
python -m ruyipage path
```

- 上游项目主页：https://github.com/qdykernel/ruyiPage
- 上游 63 个 `MOZ_DOM_*` 追踪开关文档：`trace/trace-cheatsheet.md`（见上游仓库）
- 上游 JSCall 二进制解码器：`trace/tools/jscall_decode.py`（见上游仓库，MPL 2.0）

---

## 2. 通过环境变量接入 `traceEnv`

获取上游定制浏览器与启动/解码脚本后，只需配置对应环境变量即可与 `traceEnv` 联调：

| 环境变量 | 说明 | 示例 |
| :--- | :--- | :--- |
| `TRACEENV_DOMTRACE_BIN` | 实机采集启动器脚本路径（供 `capture` 子命令透传调用） | `/path/to/domtrace.py` |
| `TRACEENV_JSCALL_DECODER` | 上游二进制 JSCall（`.bin` / `.detail.bin`）解码器脚本路径（供 `locate` 按需解码） | `/path/to/jscall_decode.py` |
| `TRACEENV_FIREFOX_BIN` | 上游定制取证 Firefox 可执行文件路径（供 `check` 展示就绪状态） | `/path/to/firefox` |

### PowerShell 示例
```powershell
$env:TRACEENV_DOMTRACE_BIN = "<path-to-capture>\domtrace.py"
$env:TRACEENV_JSCALL_DECODER = "<path-to-ruyipage>\trace\tools\jscall_decode.py"
$env:TRACEENV_FIREFOX_BIN = "<path-to-ruyipage-runtime>\firefox.exe"
python trace_env.py check
```

### Bash / Zsh 示例
```bash
export TRACEENV_DOMTRACE_BIN="/opt/trace/domtrace.py"
export TRACEENV_JSCALL_DECODER="/opt/ruyiPage/trace/tools/jscall_decode.py"
export TRACEENV_FIREFOX_BIN="/opt/ruyiPage/firefox/firefox"
python3 trace_env.py check
```

---

## 3. 输入 Trace 目录协议（兼容任意自定义采集器）

只要上游 `ruyiPage / DOMTrace` 或你自己的采集脚本按如下目录结构输出到 `<case>/trace/`，即可直接使用 `analyze`、`locate`、`diff` 全套自动化分析能力（完整样例见 `examples/demo_guard/trace/`）：

```text
<case>/trace/
├── page_domtrace.jsonl                  # DOMTrace 事件流（absent_probe / host_mutation / iface_probe / get / call）
├── trace_jscall_process_<pid>_values.txt # 可选：JSCall 真值解码文本（供 locate 反查入参/返回值）
└── logs/
    ├── http/*.http_packet.json          # HTTP 请求/响应报文与发起栈
    ├── cookie/*.jsonl                   # document.cookie 读写栈记录
    └── jscall/trace_jscall_process_*.bin # 可选：JSCT 二进制调用流（供 locate 切调用树）
```

---

## 4. 致谢与版权边界

- 特别感谢 **[qdykernel/ruyiPage](https://github.com/qdykernel/ruyiPage)** 提供出色的过检测 Firefox 内核与 C++ 级 `DOMTrace / JSCall` 追踪能力。
- 本仓库自身代码采用 **MIT** 协议开源，**不包含也不再分发**任何上游定制浏览器二进制文件或 MPL 2.0 上游解码器脚本；外部依赖请直接通过上游官方渠道获取并遵循其许可协议。
