# -*- coding: utf-8 -*-
"""阶段 6：离线 Fixture 确定性对拍或真网 TLS 多次验证（支持 --daemon 常驻管道）。"""

from __future__ import annotations

import subprocess
import sys

from ..config import resolve_case_dir


def cmd_verify(args) -> int:
    case_dir = resolve_case_dir(args.case)
    verify_py = case_dir / "verify.py"
    if not verify_py.is_file():
        print(f"未找到验证脚本：{verify_py}")
        return 1
    cmd = [sys.executable, str(verify_py)]
    if args.fixture:
        cmd.append("--fixture")
    else:
        cmd.extend(["-n", str(args.runs), "--delay", str(args.delay)])
        if args.impersonate:
            cmd.extend(["--impersonate", args.impersonate])
        if args.proxy:
            cmd.extend(["--proxy", args.proxy])
        if args.daemon:
            cmd.append("--daemon")
    if args.debug:
        cmd.append("--debug")
    return subprocess.run(cmd).returncode
