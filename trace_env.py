#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
traceEnv 零安装直跑入口（向后兼容 `python trace_env.py <subcmd>`）。
核心实现已模块化拆分至 `traceenv/` 包，亦支持 `pip install -e .` 后全局调用 `trace-env` 或 `python -m traceenv`。
"""

import sys

from traceenv import __version__
from traceenv.cli import build_parser, main
from traceenv.crypto import identify_crypto_value as _identify_crypto_value

__all__ = ["__version__", "build_parser", "main", "_identify_crypto_value"]

if __name__ == "__main__":
    sys.exit(main())
