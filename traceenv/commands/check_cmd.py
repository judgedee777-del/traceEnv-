# -*- coding: utf-8 -*-
"""阶段 5：无参数=全链路与双画像 40 项基座体检；带目标=指定案例 40 项反检测门禁。"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import tempfile

from ..config import (
    CASES_DIR,
    DEFAULT_UA_CHROME,
    DEFAULT_UA_FIREFOX,
    EXAMPLES_DIR,
    TEMPLATES_DIR,
    detect_env_args,
    emit_output,
    get_domtrace_script,
    get_firefox_bin,
    get_jscall_decoder,
    resolve_case_dir,
)

CORE_CHECKS = {
    "hasProcess": False,
    "hasDeno": False,
    "hasSetImmediate": False,
    "hasBuffer": False,
    "hasMakeUndetectableLeak": False,
    "navHasOwnUA": False,
    "typeofDocAll": "undefined",
    "docAllProtoOk": True,
    "pluginsTag": "[object PluginArray]",
    "navStr": "[object Navigator]",
    "fnToStringNative": True,
    "webdriver": False,
    "tzOffsetHours": -8,
}

ADV_CHECKS = {
    "docHasOwnCookie": False,
    "docHasOwnAll": False,
    "docProtoHasCookie": True,
    "screenHasOwnWidth": False,
    "locHasOwnHref": False,
    "navHasOwnToStringTag": False,
    "canvasProtoHasGetContext": True,
    "xhrProtoIsEventTarget": True,
    "xhrTag": "[object XMLHttpRequest]",
    "toStringHasProto": False,
    "setTimeoutNative": True,
    "atobNative": True,
    "noHelperLeak": True,
    "deviceMemoryValid": True,
    "locationStrIsHref": True,
    "perfInstanceofObject": True,
    "cryptoInstanceofObject": True,
    "cryptoRandomOk": True,
    "cookieDeleteOk": True,
    "toStringNoOwnSymbols": True,
    "nativeMethodsNoProto": True,
    "navGetterIllegalThisThrows": True,
    "urlInstanceofObject": True,
    "textEncoderInstanceofObject": True,
    "docAllLenValid": True,
    "anchorUrlParseOk": True,
    "webglAndFetchReady": True,
}


def run_self_check(env_args: list[str], strict: bool, profile_override: str = "") -> tuple[bool, dict]:
    tmp_sess = None
    run_args = list(env_args)
    if profile_override:
        ua = DEFAULT_UA_FIREFOX if profile_override == "firefox" else DEFAULT_UA_CHROME
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
            json.dump({"profile": profile_override, "user_agent": ua}, tf)
            tmp_sess = tf.name
        run_args = [
            x for i, x in enumerate(run_args) if not (x == "--session" or (i > 0 and run_args[i - 1] == "--session"))
        ] + ["--session", tmp_sess]

    env = os.environ.copy()
    env["TZ"] = "Asia/Shanghai"
    try:
        proc = subprocess.run(
            ["node", "--allow-natives-syntax", str(TEMPLATES_DIR / "runner_vm.js"), *run_args, "--self-check"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=10,
        )
    finally:
        if tmp_sess:
            pathlib.Path(tmp_sess).unlink(missing_ok=True)
    if proc.returncode != 0:
        return False, {"error": proc.stderr.strip()}

    rep = json.loads(proc.stdout)
    c_fail = [{"key": k, "actual": rep.get(k), "expected": v} for k, v in CORE_CHECKS.items() if rep.get(k) != v]
    a_fail = [{"key": k, "actual": rep.get(k), "expected": v} for k, v in ADV_CHECKS.items() if k in rep and rep.get(k) != v]
    a_tot = sum(1 for k in ADV_CHECKS if k in rep)
    ok = (not c_fail) and (not strict or not a_fail)
    return ok, {
        "env_args": run_args,
        "ok": ok,
        "core_passed": len(CORE_CHECKS) - len(c_fail),
        "core_total": len(CORE_CHECKS),
        "core_failed": c_fail,
        "advanced_passed": a_tot - len(a_fail),
        "advanced_total": a_tot,
        "advanced_failed": a_fail,
    }


def cmd_check(args) -> int:
    target = (args.env or "").strip()
    if not target and not args.profile:
        core_checks = []
        for fn in ("env_base.js", "env_patch_template.js", "runner_vm.js", "verify_template.py"):
            core_checks.append((f"templates/{fn}", (TEMPLATES_DIR / fn).is_file()))
        core_checks.append(("node", bool(shutil.which("node"))))

        ok_ch, rep_ch = run_self_check(["--env", str(TEMPLATES_DIR / "env_base.js")], strict=True, profile_override="chrome")
        ok_ff, rep_ff = run_self_check(["--env", str(TEMPLATES_DIR / "env_base.js")], strict=True, profile_override="firefox")
        core_checks.append(
            (f"env_base.js Chrome 画像 ({rep_ch.get('core_passed', 0) + rep_ch.get('advanced_passed', 0)}/40)", ok_ch)
        )
        core_checks.append(
            (f"env_base.js Firefox 画像 ({rep_ff.get('core_passed', 0) + rep_ff.get('advanced_passed', 0)}/40)", ok_ff)
        )

        optional_checks = []
        try:
            import curl_cffi  # noqa: F401
            optional_checks.append(("python curl_cffi (实网 TLS 验证可选)", True))
        except Exception:
            optional_checks.append(("python curl_cffi (实网 TLS 验证可选)", False))
        optional_checks.append(("TRACEENV_DOMTRACE_BIN (实机取证适配器可选)", bool(get_domtrace_script())))
        optional_checks.append(("TRACEENV_JSCALL_DECODER (二进制调用解码器可选)", bool(get_jscall_decoder())))
        optional_checks.append(("TRACEENV_FIREFOX_BIN (定制浏览器可选)", bool(get_firefox_bin())))

        all_ok = all(ok for _, ok in core_checks)
        cases = sorted(p.name for p in CASES_DIR.iterdir() if p.is_dir()) if CASES_DIR.is_dir() else []
        examples = sorted(p.name for p in EXAMPLES_DIR.iterdir() if p.is_dir()) if EXAMPLES_DIR.is_dir() else []
        payload = {
            "ok": all_ok,
            "checks": [{"name": k, "ok": v, "required": True} for k, v in core_checks],
            "optional_checks": [{"name": k, "ok": v, "required": False} for k, v in optional_checks],
            "cases": cases,
            "examples": examples,
        }
        lines = (
            ["=== traceEnv 核心与 40 项沙箱基座体检 ==="]
            + [f"  [{'PASS' if ok else 'FAIL'}] {k}" for k, ok in core_checks]
            + ["--- 可选扩展组件（未配置不影响核心沙箱与离线工作流） ---"]
            + [f"  [{'OK  ' if ok else 'OPT '}] {k}" for k, ok in optional_checks]
            + [
                f"  内置示例（{len(examples)}）：{', '.join(examples) or '无'}",
                f"  本地案例（{len(cases)}）：{', '.join(cases) or '无'}",
                f"\n结论：{'核心组件与双画像 40 项基座全部就绪！' if all_ok else '存在核心 FAIL 项，请修复'}",
            ]
        )
        emit_output(payload, lines, as_json=bool(args.json))
        return 0 if all_ok else 1

    p = pathlib.Path(target)
    case_dir = None if p.is_file() else resolve_case_dir(target)
    if target and not p.is_file() and (not case_dir or not case_dir.is_dir()):
        print(f"[FAIL] 未找到目标环境文件或案例：{target}")
        return 1
    env_args = detect_env_args(case_dir, str(p.resolve()) if p.is_file() else "")
    ok, res = run_self_check(env_args, strict=bool(args.strict), profile_override=args.profile or "")
    lines = [f"=== traceEnv 40 项反检测自检（{' '.join(env_args)}） ==="]
    if "error" in res:
        lines.append(f"  [FAIL] 执行报错：{res['error']}")
    else:
        lines.append(
            f"  核心指标：{res['core_passed']}/{res['core_total']} | 进阶指标：{res['advanced_passed']}/{res['advanced_total']}（{'严格' if args.strict else '默认'}）"
        )
        for f in res["core_failed"]:
            lines.append(f"  [FAIL] {f['key']}: 实际={f['actual']!r}（期望={f['expected']!r}）")
        for f in res["advanced_failed"]:
            lines.append(f"  [{'FAIL' if args.strict else 'WARN'}] {f['key']}: 实际={f['actual']!r}（期望={f['expected']!r}）")
        lines.append(f"\n结论：{'通过！' if ok else '存在未通过项！'}")
    emit_output(res, lines, as_json=bool(args.json))
    return 0 if ok else 1
