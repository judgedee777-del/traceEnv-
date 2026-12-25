# -*- coding: utf-8 -*-
"""内置零依赖密码学与编码特征识别器（毫秒级，无需外部进程）。"""

from __future__ import annotations

import base64
import collections
import math
import re


def shannon_entropy(text: str) -> float:
    """计算字符串香农信息熵（bits/char）。"""
    if not text:
        return 0.0
    n = len(text)
    return -sum((c / n) * math.log2(c / n) for c in collections.Counter(text).values())


def identify_crypto_value(val: str) -> list[str]:
    """根据字符集、字节对齐、魔数头与信息熵快速推断密文/签名/编码类型。"""
    s = (val or "").strip()
    n = len(s)
    if n < 8:
        return []
    hyps: list[str] = []
    if re.fullmatch(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", s):
        return ["UUID"]
    if s.count(".") == 2 and all(re.fullmatch(r"[A-Za-z0-9_-]+", p) for p in s.split(".")):
        return ["JWT"]
    if "#" in s[:16] and not s.startswith("#"):
        prefix, body = s.split("#", 1)
        hyps.append(f"带版本前缀({prefix}#) 自定义编码/二进制包(len={len(body)})")
    if re.fullmatch(r"[0-9a-fA-F]+", s):
        hex_map = {
            32: "MD5 / AES-128块(16B)",
            40: "SHA-1(20B)",
            64: "SHA-256 / SM3 / HMAC-SHA256(32B)",
            128: "SHA-512(64B)",
        }
        if n in hex_map:
            hyps.append(hex_map[n])
        elif n % 32 == 0 and n >= 32:
            hyps.append(f"Hex 分组密文(AES/SM4, {n // 2}B)")
        else:
            hyps.append(f"Hex 串({n // 2}B)")
        return hyps
    if re.fullmatch(r"[A-Za-z0-9+/=_-]+", s) and n >= 16:
        try:
            padded = s.replace("-", "+").replace("_", "/") + "=" * ((-n) % 4)
            raw = base64.b64decode(padded, validate=True)
            if raw.startswith(b"Salted__"):
                hyps.append("OpenSSL AES(Salted__)")
            elif raw.startswith((b"\x78\x9c", b"\x78\xda", b"\x1f\x8b")):
                hyps.append("zlib/gzip 压缩后 Base64")
            elif raw[:1] in (b"{", b"["):
                hyps.append("Base64 JSON")
            elif len(raw) % 16 == 0 and len(raw) >= 16:
                hyps.append(f"Base64 对称密文/结构({len(raw)}B)")
            else:
                hyps.append(f"Base64/换表编码({len(raw)}B)")
        except Exception:
            if shannon_entropy(s) >= 4.5:
                hyps.append("自定义字符表/换表 Base64")
    if not hyps and shannon_entropy(s) >= 4.2:
        hyps.append(f"高熵密文/Token(熵={shannon_entropy(s):.2f})")
    return hyps[:3]
