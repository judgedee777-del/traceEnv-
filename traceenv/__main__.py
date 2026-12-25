# -*- coding: utf-8 -*-
"""支持 `python -m traceenv <subcmd>` 直接调用 CLI。"""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
