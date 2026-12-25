# -*- coding: utf-8 -*-
"""traceEnv CLI 参数定义与统一命令入口（7 个正交子命令，全支持 --json）。"""

from __future__ import annotations

import argparse
import sys

from .commands import (
    cmd_analyze,
    cmd_capture,
    cmd_check,
    cmd_diff,
    cmd_init,
    cmd_locate,
    cmd_verify,
)

VERSION = "1.0.0"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="trace-env",
        description="traceEnv — 40 项反检测隔离 JS 浏览器沙箱与 6 阶段 AI-CLI 前端分析工作流",
    )
    p.add_argument("-V", "--version", action="version", version=f"traceEnv {VERSION}")
    sub = p.add_subparsers(dest="subcmd", required=True)

    p_init = sub.add_parser("init", help="轻量初始化分层案例目录（capture --case 会自动调用）")
    p_init.add_argument("name", help="站点/案例名")
    p_init.add_argument("--url", default="", help="目标 URL")
    p_init.add_argument("--dir", default="", help="自定义目录")
    p_init.add_argument("--profile", choices=["chrome", "firefox"], default="chrome")
    p_init.add_argument("--force", action="store_true")
    p_init.add_argument("--json", action="store_true")
    p_init.set_defaults(func=cmd_init)

    p_cap = sub.add_parser(
        "capture",
        help="[阶段 1] 调用可选外部 DOMTrace 采集适配器取证（自动建目录，支持 Gate / Deterministic / Source / Closure / WASM）",
    )
    p_cap.add_argument("--url", default="", help="目标网址")
    p_cap.add_argument("--case", default="", help="案例名（未建目录则自动初始化）")
    p_cap.add_argument("--out", default="", help="自定义输出目录")
    p_cap.add_argument("--mode", choices=["full", "probe", "light"], default="full")
    p_cap.add_argument("--detail-script", default="", help="JSCall 深抓参数/返回值的脚本子串")
    p_cap.add_argument("--dump-source", default="", help="自动落盘 JS 源码的 URL 子串")
    p_cap.add_argument("--closure-url", default="", help="抓取混淆闭包变量的脚本 URL 子串")
    p_cap.add_argument("--wasm", action="store_true", help="开启 WASM 转储与边界调用追踪")
    p_cap.add_argument("--unfilter", default="", help="解除默认成员黑名单（逗号分隔）")
    p_cap.add_argument("--deterministic", action="store_true", help="固定时间增量 + 随机种子（对拍模式）")
    p_cap.add_argument("--fixed-time", type=int, default=None)
    p_cap.add_argument("--seed", type=int, default=None)
    p_cap.add_argument("--gate", action="store_true", help="开启 Gate 门控录制")
    p_cap.add_argument("--gate-file", default="", help="外部可控 Gate 文件路径")
    p_cap.add_argument("--headless", action="store_true")
    p_cap.add_argument("--wait", type=int, default=10)
    p_cap.add_argument("--exception", action="store_true")
    p_cap.add_argument("--analyze-only", default="")
    p_cap.add_argument("--keyword", default="")
    p_cap.add_argument("--with-report", action="store_true", help="额外生成原始采集分析报告（默认跳过避免重叠）")
    p_cap.add_argument("--non-interactive", action="store_true", help="禁用交互式 input()，供 AI/脚本调用")
    p_cap.set_defaults(func=cmd_capture)

    p_ana = sub.add_parser("analyze", help="[阶段 2] HTTP 接口盘点 + Cookie 归因 + 内置加密识别 + 可选 4 态打靶")
    p_ana.add_argument("target", help="案例名或采集目录")
    p_ana.add_argument("--host", default="")
    p_ana.add_argument("--url-filter", default="")
    p_ana.add_argument("--param", default="", help="聚焦分析/打靶的参数名或请求头名")
    p_ana.add_argument("--include-static", action="store_true")
    p_ana.add_argument("--probe", action="store_true", help="4 态扰动打靶验证服务端是否真校验")
    p_ana.add_argument("--impersonate", default="chrome")
    p_ana.add_argument("--proxy", default="")
    p_ana.add_argument("--json", action="store_true")
    p_ana.set_defaults(func=cmd_analyze)

    p_loc = sub.add_parser("locate", help="[阶段 3] 反查加密入口（XHR/HTTP 栈 + JSCall 真值 + 同 PID 调用树切片）")
    p_loc.add_argument("target", help="案例名或采集目录")
    p_loc.add_argument("--param", default="")
    p_loc.add_argument("--value", default="", help="密文或明文片段（精确优先）")
    p_loc.add_argument("--url-filter", default="")
    p_loc.add_argument("--call-id", type=int, default=0)
    p_loc.add_argument("--pid", type=int, default=0)
    p_loc.add_argument("--json", action="store_true")
    p_loc.set_defaults(func=cmd_locate)

    p_diff = sub.add_parser("diff", help="[阶段 4] 单次遍历真差集对账 + 可选 --sync-session / --export-sdk")
    p_diff.add_argument("case", nargs="?", default="", help="案例名或 trace 目录")
    p_diff.add_argument("--trace", default="", help="兼容旧参数：page_domtrace.jsonl 路径或采集目录")
    p_diff.add_argument("--host", default="")
    p_diff.add_argument("--env", default="")
    p_diff.add_argument("--out", default="")
    p_diff.add_argument("--sync-session", action="store_true", help="同一次遍历顺手从 Trace 自动抽取 session.json")
    p_diff.add_argument("--profile", choices=["chrome", "firefox"], default="", help="配合 --sync-session 显式指定画像")
    p_diff.add_argument("--overwrite", action="store_true", help="配合 --sync-session 全量覆盖旧 session.json")
    p_diff.add_argument("--export-sdk", default="", help="将命中的 JS HTTP 响应体导出到 cases/<case>/sdk/")
    p_diff.add_argument("--json", action="store_true")
    p_diff.set_defaults(func=cmd_diff)

    p_chk = sub.add_parser("check", help="[阶段 5] 无参数=全链路与双画像 40 项体检；带案例/文件=指定沙箱 40 项自检")
    p_chk.add_argument("env", nargs="?", default="")
    p_chk.add_argument("--strict", action="store_true")
    p_chk.add_argument("--profile", choices=["chrome", "firefox"], default="")
    p_chk.add_argument("--json", action="store_true")
    p_chk.set_defaults(func=cmd_check)

    p_ver = sub.add_parser("verify", help="[阶段 6] 离线 fixture 对拍或 curl_cffi 5 次真实验证")
    p_ver.add_argument("case", help="案例名或目录")
    p_ver.add_argument("-n", "--runs", type=int, default=5)
    p_ver.add_argument("--delay", type=float, default=2.0)
    p_ver.add_argument("--impersonate", default="")
    p_ver.add_argument("--proxy", default="")
    p_ver.add_argument("--daemon", action="store_true")
    p_ver.add_argument("--fixture", action="store_true")
    p_ver.add_argument("--debug", action="store_true")
    p_ver.set_defaults(func=cmd_verify)

    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))
