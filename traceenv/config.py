# -*- coding: utf-8 -*-
"""traceEnv 全局路径解析、常量表、可选外部适配器与输出格式化辅助。"""

from __future__ import annotations

import json
import os
import pathlib

TRACE_ENV_ROOT = pathlib.Path(__file__).resolve().parent.parent
TEMPLATES_DIR = TRACE_ENV_ROOT / "templates"
CASES_DIR = TRACE_ENV_ROOT / "cases"
EXAMPLES_DIR = TRACE_ENV_ROOT / "examples"

NOISE_ORIGINS = (
    "about:",
    "chrome:",
    "resource:",
    "moz-extension:",
    "moz-nullprincipal:",
    "[Expanded Principal",
)

STATIC_EXTS = (
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico", ".bmp",
    ".css", ".woff", ".woff2", ".ttf", ".otf", ".eot", ".map", ".mp4", ".mp3",
)

ANTI_BOT_KEYS = (
    "webdriver", "phantom", "nightmare", "selenium", "domautomation", "cdc_", "__fxdriver",
    "_phantom", "callphantom", "__playwright", "__puppeteer", "awesomium", "process", "deno",
    "buffer", "setimmediate", "require", "chrome", "activex", "driver", "headless",
)

DYNAMIC_HINTS = (
    "sign", "sig", "token", "nonce", "digest", "hmac", "checksum",
    "ua", "fp", "param", "enc", "cipher", "verify", "ticket", "auth", "hash", "payload", "timestamp",
)

SKIP_IFACES = {
    "", "Unknown", "Object", "Object.prototype", "Array", "Array.prototype", "String", "String.prototype",
    "RegExp", "Map", "Set", "WeakMap", "Math", "JSON", "Function", "Function.prototype",
    "Promise", "Date", "Number", "Symbol", "Error",
}

SKIP_REQ_HEADERS = {
    "host", "user-agent", "accept", "accept-language", "accept-encoding", "connection", "referer", "origin",
    "content-type", "content-length", "sec-fetch-dest", "sec-fetch-mode", "sec-fetch-site", "sec-fetch-user",
    "upgrade-insecure-requests", "pragma", "cache-control", "te", "priority", "cookie",
}

DEFAULT_UA_CHROME = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
)
DEFAULT_UA_FIREFOX = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:162.0) "
    "Gecko/20100101 Firefox/162.0"
)


def optional_path_from_env(var_name: str) -> pathlib.Path | None:
    raw = os.environ.get(var_name, "").strip()
    if not raw:
        return None
    p = pathlib.Path(raw).expanduser().resolve()
    return p if p.exists() else None


def get_domtrace_script() -> pathlib.Path | None:
    return optional_path_from_env("TRACEENV_DOMTRACE_BIN")


def get_jscall_decoder() -> pathlib.Path | None:
    return optional_path_from_env("TRACEENV_JSCALL_DECODER")


def get_firefox_bin() -> pathlib.Path | None:
    return optional_path_from_env("TRACEENV_FIREFOX_BIN")


def resolve_case_dir(arg: str) -> pathlib.Path:
    p = pathlib.Path(arg)
    if p.is_dir():
        return p.resolve()
    name = arg.strip()
    in_cases = (CASES_DIR / name).resolve()
    if in_cases.is_dir():
        return in_cases
    in_examples = (EXAMPLES_DIR / name).resolve()
    if in_examples.is_dir():
        return in_examples
    return in_cases


def resolve_trace_dir(arg: str) -> tuple[pathlib.Path, pathlib.Path | None]:
    p = pathlib.Path(arg)
    if p.is_file() and p.name.endswith(".jsonl"):
        return p.parent.resolve(), (p.parent.parent.resolve() if p.parent.name == "trace" else None)
    if p.is_dir():
        if (p / "page_domtrace.jsonl").is_file() or (p / "logs").is_dir():
            return p.resolve(), (p.parent.resolve() if p.name == "trace" else None)
        if (p / "trace").is_dir():
            return (p / "trace").resolve(), p.resolve()
    cdir = resolve_case_dir(arg)
    if (cdir / "trace").is_dir():
        return (cdir / "trace").resolve(), cdir
    return p.resolve(), None


def is_noise_origin(orig: str) -> bool:
    return bool(orig) and orig.startswith(NOISE_ORIGINS)


def short_text(v: object, limit: int = 100) -> str:
    txt = str(v if v is not None else "").replace("\r", " ").replace("\n", " ")
    return txt if len(txt) <= limit else txt[: limit - 3] + "..."


def detect_env_args(case_dir: pathlib.Path | None, explicit: str = "") -> list[str]:
    base_env = TEMPLATES_DIR / "env_base.js"
    if explicit:
        p = pathlib.Path(explicit)
        if p.is_file():
            return ["--env", str(p.resolve())]
        cdir = resolve_case_dir(explicit)
        if cdir.is_dir():
            case_dir = cdir
    if case_dir and case_dir.is_dir():
        patch_js, legacy_env = case_dir / "env_patch.js", case_dir / "env.js"
        args = (
            ["--base-env", str(base_env), "--patch-env", str(patch_js)]
            if patch_js.is_file()
            else ["--env", str(legacy_env if legacy_env.is_file() else base_env)]
        )
        if (case_dir / "session.json").is_file():
            args.extend(["--session", str(case_dir / "session.json")])
        return args
    return ["--env", str(base_env)]


def emit_output(
    payload: dict,
    lines: list[str],
    as_json: bool,
    report_path: pathlib.Path | None = None,
) -> None:
    md = "\n".join(lines) + "\n"
    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(md, encoding="utf-8")
        payload["report_path"] = str(report_path)
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(md, end="")
        if report_path is not None:
            print(f"[traceEnv] 报告已保存：{report_path}")
