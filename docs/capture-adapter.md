# 可选：对接外部内核级 DOMTrace 浏览器适配器

`traceEnv` 的核心能力（40 项反检测沙箱、分层补丁、`init / analyze / locate / diff / check / verify`、离线对拍与 `--daemon` 常驻管道）**完全不依赖任何外部定制浏览器**，克隆后即可直接运行。

如果你需要启用 Stage 1（`python trace_env.py capture ...`）进行真实页面 C++ 级 DOMTrace / JSCall 取证，可自行获取兼容的内核级取证浏览器（例如开源社区的定制 Firefox DOMTrace / Ruyitrace 构建），并通过环境变量接入：

## 环境变量配置

| 环境变量 | 说明 | 示例 |
| :--- | :--- | :--- |
| `TRACEENV_DOMTRACE_BIN` | 实机采集启动器脚本路径（供 `capture` 子命令透传调用） | `/path/to/domtrace.py` |
| `TRACEENV_JSCALL_DECODER` | 二进制 JSCall（`.bin` / `.detail.bin`）解码器脚本路径（供 `locate` 按需解码） | `/path/to/jscall_decode.py` |
| `TRACEENV_FIREFOX_BIN` | 定制取证浏览器可执行文件路径（供 `check` 展示就绪状态） | `/path/to/firefox` |

### PowerShell 示例
```powershell
$env:TRACEENV_DOMTRACE_BIN = "<path-to-capture>\domtrace.py"
$env:TRACEENV_JSCALL_DECODER = "<path-to-capture>\jscall_decode.py"
$env:TRACEENV_FIREFOX_BIN = "<path-to-browser>\firefox.exe"
python trace_env.py check
```

### Bash / Zsh 示例
```bash
export TRACEENV_DOMTRACE_BIN="/opt/trace/domtrace.py"
export TRACEENV_JSCALL_DECODER="/opt/trace/jscall_decode.py"
export TRACEENV_FIREFOX_BIN="/opt/trace/firefox/firefox"
python3 trace_env.py check
```

## 输入 Trace 目录协议

只要你的取证工具（或自定义脚本）按如下结构写入 `<case>/trace/`，即可直接享受 `analyze`、`locate`、`diff` 全套自动化分析能力（可参考 `examples/demo_guard/trace/` 样例）：

```text
<case>/trace/
├── page_domtrace.jsonl                  # DOMTrace 事件流（absent_probe / host_mutation / iface_probe / get / call）
├── trace_jscall_process_<pid>_values.txt # 可选：JSCall 真值解码文本（供 locate 反查入参/返回值）
└── logs/
    ├── http/*.http_packet.json          # HTTP 请求/响应报文与发起栈
    └── cookie/*.jsonl                   # document.cookie 写入栈记录
```

## 致谢与版权边界

本仓库自身代码采用 MIT 协议开源，**不包含也不分发任何第三方定制浏览器二进制文件或 MPL 2.0 上游解码器脚本**。外部取证浏览器与对应解码器请遵循各自上游仓库的开源许可协议独立获取。
