# -*- coding: utf-8 -*-
"""阶段 0/1：分层案例初始化（init）与可选外部 DOMTrace 采集适配器（capture）。"""

from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys

from ..config import (
    CASES_DIR,
    DEFAULT_UA_CHROME,
    DEFAULT_UA_FIREFOX,
    TEMPLATES_DIR,
    TRACE_ENV_ROOT,
    emit_output,
    get_domtrace_script,
)


def ensure_case_init(
    name: str,
    url: str = "",
    out_dir: str = "",
    profile: str = "chrome",
    force: bool = False,
) -> pathlib.Path:
    """初始化分层隔离案例目录（共享 env_base.js + 案例独立 env_patch.js）。"""
    target_dir = pathlib.Path(out_dir).resolve() if out_dir else (CASES_DIR / name)
    target_dir.mkdir(parents=True, exist_ok=True)
    for sub in ("trace", "sdk"):
        (target_dir / sub).mkdir(exist_ok=True)

    prof = (profile or "chrome").lower()
    ua = DEFAULT_UA_FIREFOX if prof == "firefox" else DEFAULT_UA_CHROME

    patch_dst = target_dir / "env_patch.js"
    if (not patch_dst.exists() and not (target_dir / "env.js").exists()) or force:
        shutil.copy2(TEMPLATES_DIR / "env_patch_template.js", patch_dst)

    verify_dst = target_dir / "verify.py"
    if not verify_dst.exists() or force:
        tpl = (TEMPLATES_DIR / "verify_template.py").read_text(encoding="utf-8")
        verify_dst.write_text(tpl.replace("__TRACE_ENV_ROOT_PLACEHOLDER__", str(TRACE_ENV_ROOT)), encoding="utf-8")

    entry_js = target_dir / "entry.js"
    if not entry_js.exists() or force:
        entry_js.write_text(
            "// 调用站方 SDK（sdk/ 目录自动按序加载）并返回签名对象（支持同步对象或 Promise）\n"
            "(function () {\n"
            "    const payload = JSON.parse(__PAYLOAD__ || '{}');\n"
            "    return { ok: true, ua: navigator.userAgent, payload };\n"
            "})();\n",
            encoding="utf-8",
        )

    session_json = target_dir / "session.json"
    if not session_json.exists() or force:
        session_json.write_text(
            json.dumps(
                {
                    "profile": prof,
                    "user_agent": ua,
                    "page_url": url or "https://example.com/",
                    "referrer": "",
                    "cookie_str": "",
                    "http_only_cookies": [],
                    "local_storage": {},
                    "session_storage": {},
                },
                ensure_ascii=False,
                indent=2,
            ) + "\n",
            encoding="utf-8",
        )

    fixture_json = target_dir / "fixture.json"
    if not fixture_json.exists() or force:
        fixture_json.write_text(
            json.dumps(
                {
                    "description": f"{name} 离线确定性对拍样本",
                    "samples": [],
                },
                ensure_ascii=False,
                indent=2,
            ) + "\n",
            encoding="utf-8",
        )
    return target_dir


def cmd_init(args) -> int:
    name = args.name.strip()
    if not name:
        print("请提供站点/案例名，例如：python trace_env.py init my_target")
        return 1
    target_dir = ensure_case_init(name, url=args.url, out_dir=args.dir, profile=args.profile, force=args.force)
    payload = {
        "case": name,
        "dir": str(target_dir),
        "profile": args.profile,
        "layout": "layered (shared env_base.js + env_patch.js)",
    }
    lines = [
        f"[traceEnv] 已初始化分层案例目录：{target_dir}（画像：{args.profile}）",
        "  - env_patch.js / sdk/ / entry.js / session.json / fixture.json / verify.py / trace/",
    ]
    emit_output(payload, lines, as_json=bool(args.json))
    return 0


def cmd_capture(args) -> int:
    domtrace_script = get_domtrace_script()
    if not domtrace_script or not domtrace_script.is_file():
        print(
            "[traceEnv] 未配置可选的外部 DOMTrace 采集适配器（环境变量 TRACEENV_DOMTRACE_BIN）。\n"
            "  - 若需离线体验完整工作流，可直接运行内置脱敏靶场：\n"
            "      python trace_env.py analyze examples/demo_guard --json\n"
            "      python trace_env.py diff examples/demo_guard --host demo.example.test --json\n"
            "  - 若需对接定制浏览器做实机取证，请参阅 docs/capture-adapter.md。"
        )
        return 1

    cmd = [sys.executable, str(domtrace_script)]
    if args.analyze_only:
        cmd.extend(["--analyze-only", args.analyze_only])
        if args.url:
            cmd.extend(["--url", args.url])
        return subprocess.run(cmd).returncode

    if args.url:
        cmd.extend(["--url", args.url])
    if args.mode == "full":
        cmd.extend(["--jscall", "--http", "--ws", "--cookie", "--storage", "--env-probe", "--per-func-limit", "200"])
        if args.detail_script:
            cmd.extend(["--detail-script", args.detail_script])
    elif args.mode == "probe":
        cmd.extend(["--env-probe", "--cookie", "--storage"])
    else:
        cmd.extend(["--http", "--cookie", "--storage"])

    for flag, val in (
        ("--dump-source", args.dump_source),
        ("--closure-url", args.closure_url),
        ("--unfilter", args.unfilter),
        ("--gate-file", args.gate_file),
        ("--keyword", args.keyword),
    ):
        if val:
            cmd.extend([flag, val])
    for flag, enabled in (
        ("--exception", args.exception),
        ("--wasm", args.wasm),
        ("--deterministic", args.deterministic),
        ("--gate", args.gate),
        ("--non-interactive", args.non_interactive),
    ):
        if enabled:
            cmd.append(flag)
    if args.fixed_time is not None:
        cmd.extend(["--fixed-time", str(args.fixed_time)])
    if args.seed is not None:
        cmd.extend(["--seed", str(args.seed)])
    if args.headless:
        cmd.extend(["--headless", "--wait", str(args.wait)])
    if not args.with_report:
        cmd.append("--skip-report")

    if args.case:
        cdir = ensure_case_init(args.case, url=args.url)
        cmd.extend(["--out", str(cdir / "trace")])
    elif args.out:
        cmd.extend(["--out", args.out])
    return subprocess.run(cmd).returncode
