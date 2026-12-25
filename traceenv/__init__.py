# -*- coding: utf-8 -*-
"""traceEnv 核心包：40 项反检测隔离 JS 浏览器沙箱与 6 阶段 AI-CLI 工作流。"""

from .cli import build_parser, main
from .crypto import identify_crypto_value, shannon_entropy

__version__ = "1.0.0"

__all__ = [
    "__version__",
    "build_parser",
    "main",
    "identify_crypto_value",
    "shannon_entropy",
]
