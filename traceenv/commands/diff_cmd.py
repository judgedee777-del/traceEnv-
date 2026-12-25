# -*- coding: utf-8 -*-
"""阶段 4：单次流式遍历真差集对账（diff）+ 可选 --sync-session / --export-sdk。"""

from __future__ import annotations

import collections
import json
import os
import pathlib
import subprocess
import tempfile
import urllib.parse

from ..config import (
    ANTI_BOT_KEYS,
    SKIP_IFACES,
    TEMPLATES_DIR,
    detect_env_args,
    emit_output,
    is_noise_origin,
    resolve_trace_dir,
    short_text,
)
from ..trace_io import load_http_packets


def probe_sandbox_diff(case_dir: pathlib.Path | None, explicit_env: str, spec: dict) -> dict | None:
    env_args = detect_env_args(case_dir, explicit_env)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(spec, tf, ensure_ascii=False)
        spec_path = tf.name
    try:
        env = os.environ.copy()
        env["TZ"] = "Asia/Shanghai"
        proc = subprocess.run(
            ["node", "--allow-natives-syntax", str(TEMPLATES_DIR / "runner_vm.js"), *env_args, "--probe-file", spec_path],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=15,
        )
        return json.loads(proc.stdout) if proc.returncode == 0 and proc.stdout.strip() else None
    except Exception:
        return None
    finally:
        pathlib.Path(spec_path).unlink(missing_ok=True)


def sync_session_from_trace(
    case_dir: pathlib.Path,
    trace_dir: pathlib.Path,
    dom_extracted: dict,
    host_filter: str,
    profile_override: str,
    overwrite: bool,
    export_sdk: str,
) -> dict:
    session_path = case_dir / "session.json"
    existing = json.loads(session_path.read_text(encoding="utf-8")) if (session_path.is_file() and not overwrite) else {}
    extracted = dict(dom_extracted)
    cookies, http_only = collections.OrderedDict(), set()
    ls_map, ss_map = collections.OrderedDict(), collections.OrderedDict()

    for pkt in load_http_packets(trace_dir, host_filter=host_filter):
        hdrs = {str(h.get("name", "")).lower(): str(h.get("value", "")) for h in (pkt.get("requestHeaders") or [])}
        if "user-agent" in hdrs:
            extracted.setdefault("user_agent", hdrs["user-agent"])
        if (pkt.get("responseBody") or {}).get("kind") == "html":
            extracted.setdefault("page_url", str(pkt.get("url") or ""))
            if hdrs.get("referer"):
                extracted.setdefault("referrer", hdrs["referer"])
        for c in pkt.get("requestCookies") or []:
            if c.get("name"):
                cookies[str(c["name"])] = str(c.get("value", ""))
        for rc in pkt.get("responseCookies") or []:
            if rc.get("name"):
                cookies[str(rc["name"])] = str(rc.get("value", ""))
                if rc.get("httpOnly"):
                    http_only.add(str(rc["name"]))

    cookie_dir = trace_dir / "logs" / "cookie"
    for fp in sorted(cookie_dir.glob("*.jsonl")) if cookie_dir.is_dir() else []:
        with fp.open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"cookieReads"' not in line and '"cookieWrites"' not in line:
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                orig = str(rec.get("ctx_origin") or "")
                if is_noise_origin(orig) or (host_filter and host_filter not in orig.lower()):
                    continue
                if rec.get("url"):
                    extracted.setdefault("page_url", rec["url"])
                for part in str(rec.get("jar") or "").split(";"):
                    if "=" in part:
                        k, v = part.strip().split("=", 1)
                        if k:
                            cookies[k] = v

    storage_dir = trace_dir / "logs" / "storage"
    for fp in sorted(storage_dir.glob("*.jsonl")) if storage_dir.is_dir() else []:
        with fp.open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"storageOps"' not in line:
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                orig = str(rec.get("ctx_origin") or "")
                if is_noise_origin(orig) or (host_filter and host_filter not in orig.lower()):
                    continue
                if rec.get("url"):
                    extracted.setdefault("page_url", rec["url"])
                tmap = ls_map if rec.get("storageType") == "localStorage" else (ss_map if rec.get("storageType") == "sessionStorage" else None)
                key, op = rec.get("key"), rec.get("op")
                if tmap is None or not key:
                    continue
                if op == "setItem":
                    tmap[key] = str(rec.get("newValue") if rec.get("newValue") is not None else rec.get("value", ""))
                elif op == "getItem" and not rec.get("valueIsNull") and rec.get("value"):
                    tmap.setdefault(key, str(rec["value"]))
                elif op == "removeItem":
                    tmap.pop(key, None)
                elif op == "clear":
                    tmap.clear()

    merged = {**existing, **extracted}
    merged["profile"] = (
        profile_override.lower()
        if profile_override
        else ("firefox" if "firefox/" in str(merged.get("user_agent", "")).lower() else "chrome")
    )
    if cookies:
        merged["cookie_str"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
    if http_only:
        merged["http_only_cookies"] = sorted(http_only)
    if ls_map:
        merged["local_storage"] = {**(merged.get("local_storage") or {}), **ls_map}
    if ss_map:
        merged["session_storage"] = {**(merged.get("session_storage") or {}), **ss_map}
    session_path.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    exported = []
    if export_sdk:
        sdk_dir = case_dir / "sdk"
        sdk_dir.mkdir(exist_ok=True)
        for pkt in load_http_packets(trace_dir, url_filter=export_sdk, include_static=True):
            rb = pkt.get("responseBody") or {}
            txt, u = rb.get("text") or "", str(pkt.get("url") or "")
            if len(txt) >= 200 and (
                "javascript" in str(rb.get("contentType") or "").lower()
                or ".js" in urllib.parse.urlparse(u).path.lower()
            ):
                fn = pathlib.Path(urllib.parse.urlparse(u).path).name or "sdk.js"
                dst = sdk_dir / f"{len(exported) + 1:02d}_{fn if fn.endswith('.js') else fn + '.js'}"
                dst.write_text(txt, encoding="utf-8")
                exported.append(str(dst))

    return {
        "session_path": str(session_path),
        "profile": merged["profile"],
        "cookie_count": len(cookies),
        "http_only_count": len(http_only),
        "local_storage_count": len(merged.get("local_storage") or {}),
        "has_canvas_data_url": bool(merged.get("canvas_data_url")),
        "exported_sdks": exported,
    }


def cmd_diff(args) -> int:
    target_str = args.trace or args.case or ""
    if not target_str:
        print("请提供案例名或 trace 路径，例如：python trace_env.py diff examples/demo_guard")
        return 1
    trace_dir, case_dir = resolve_trace_dir(target_str)
    trace_path = trace_dir / "page_domtrace.jsonl"
    if not trace_path.is_file():
        print(f"未找到轨迹文件：{trace_path}")
        return 1

    host_filter = (args.host or "").lower().strip()
    absent_raw, iface_present, iface_disabled = collections.Counter(), collections.Counter(), collections.Counter()
    mutated_keys, nav_screen, api_usage, dims = set(), collections.Counter(), {}, collections.Counter()
    storage_keys, xhr_urls, dbg_sites, dom_sess = [], collections.Counter(), collections.Counter(), {}

    # 单次流式遍历：同时产出真差集输入 + 指纹热力 + Session 快照字段
    with trace_path.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            orig = str(rec.get("ctx_origin") or "")
            if is_noise_origin(orig) or (host_filter and host_filter not in orig.lower()):
                continue
            t = str(rec.get("type") or "")
            iface = str(rec.get("interface") or "")
            member = str(rec.get("member") or "")
            val = rec.get("value")

            if t == "absent_probe":
                prop = str(rec.get("name") or rec.get("prop") or member)
                if prop:
                    absent_raw[(str(rec.get("target") or iface or "Window"), prop)] += 1
            elif t == "iface_probe":
                name = str(rec.get("member") or rec.get("name") or "")
                if name:
                    (iface_disabled if rec.get("state") == "disabled" else iface_present)[name] += 1
            elif t == "host_mutation":
                prop = str(rec.get("name") or member)
                if prop:
                    mutated_keys.add((str(rec.get("target") or iface or "Window"), prop))
            elif t == "message_channel_created":
                dims["MessageChannel"] += 1
            elif t == "xhrNative" and rec.get("phase") in ("open", "", None):
                xhr_urls[f"{rec.get('method', '')} {rec.get('url', '')}"] += 1
            elif t == "debugger_detect":
                dbg_sites[f"{rec.get('file') or 'unknown'}:{rec.get('line', '')}"] += 1

            if iface and member and iface not in SKIP_IFACES and t in ("get", "set", "call"):
                key = (iface, member)
                slot = api_usage.get(key)
                if slot is None:
                    st = rec.get("stack") or []
                    top = st[0] if (isinstance(st, list) and st and isinstance(st[0], dict)) else {}
                    api_usage[key] = {
                        "interface": iface,
                        "member": member,
                        "count": 1,
                        "sample": short_text(val if t != "call" else (rec.get("return") or rec.get("args")), 80),
                        "stack": f"{top.get('func') or 'anon'} @ {short_text(top.get('file', ''), 50)}:{top.get('line', '')}"
                        if top
                        else "-",
                    }
                else:
                    slot["count"] += 1

            if "Navigator" in iface or "Plugin" in iface or "Screen" in iface:
                nav_screen[f"{iface}.{member} = {short_text(val, 60)}"] += 1
            for dim, kw in (
                ("Canvas", "Canvas"),
                ("WebGL", "WebGL"),
                ("Audio", "Audio"),
                ("Crypto", "Crypto"),
                ("Perf", "Performance"),
                ("Worker", "Worker"),
                ("IDB", "IDB"),
            ):
                if kw in iface:
                    dims[dim] += 1
            if "Storage" in iface and member in ("getItem", "setItem") and (rec.get("args") or []):
                ke = f"{member}({rec['args'][0]})"
                if ke not in storage_keys:
                    storage_keys.append(ke)

            # 顺手采集 Session 指纹快照（仅保留首次有效真值，供 --sync-session 零额外扫描直接复用）
            if args.sync_session or args.export_sdk:
                clean_m = member.replace("get ", "")
                if iface == "Navigator" and clean_m == "userAgent" and isinstance(val, str):
                    dom_sess.setdefault("user_agent", val)
                elif iface == "Navigator" and clean_m == "language" and isinstance(val, str):
                    dom_sess.setdefault("language", val)
                elif iface == "Screen" and clean_m in ("width", "height", "availWidth", "availHeight") and isinstance(val, (int, float)):
                    kmap = {
                        "width": "screen_width",
                        "height": "screen_height",
                        "availWidth": "avail_width",
                        "availHeight": "avail_height",
                    }
                    dom_sess.setdefault(kmap[clean_m], int(val))
                elif (
                    iface == "Window"
                    and clean_m in ("innerWidth", "innerHeight", "outerWidth", "outerHeight", "devicePixelRatio")
                    and isinstance(val, (int, float))
                ):
                    kmap = {
                        "innerWidth": "inner_width",
                        "innerHeight": "inner_height",
                        "outerWidth": "outer_width",
                        "outerHeight": "outer_height",
                        "devicePixelRatio": "device_pixel_ratio",
                    }
                    dom_sess.setdefault(kmap[clean_m], float(val) if clean_m == "devicePixelRatio" else int(val))
                elif iface == "HTMLCanvasElement" and member == "toDataURL" and isinstance(rec.get("return"), str) and rec["return"].startswith("data:image/"):
                    dom_sess.setdefault("canvas_data_url", rec["return"])
                elif iface == "WebGLRenderingContext" and member == "getParameter" and (rec.get("args") or []) and isinstance(rec.get("return"), str):
                    wmap = {
                        7936: "webgl_vendor",
                        7937: "webgl_renderer",
                        37445: "webgl_unmasked_vendor",
                        37446: "webgl_unmasked_renderer",
                    }
                    if rec["args"][0] in wmap:
                        dom_sess.setdefault(wmap[rec["args"][0]], rec["return"])

    absent_anti, absent_other, deduped = [], [], 0
    for (tgt, prop), cnt in absent_raw.most_common():
        if (tgt, prop) in mutated_keys:
            deduped += 1
            continue
        item = {"target": tgt, "member": prop, "count": cnt}
        (absent_anti if any(k in prop.lower() for k in ANTI_BOT_KEYS) else absent_other).append(item)

    top_apis = sorted(api_usage.values(), key=lambda x: x["count"], reverse=True)[:200]
    sandbox_diff = probe_sandbox_diff(
        case_dir,
        args.env or "",
        {
            "apis": top_apis,
            "ifaces_present": [k for k, _ in iface_present.most_common(80)],
            "absent_probes": absent_anti + absent_other[:40],
        },
    )

    sync_res = None
    if (args.sync_session or args.export_sdk) and case_dir:
        sync_res = sync_session_from_trace(
            case_dir,
            trace_dir,
            dom_sess,
            host_filter,
            args.profile or "",
            bool(args.overwrite),
            args.export_sdk or "",
        )

    payload = {
        "trace_path": str(trace_path),
        "dimensions": dict(dims),
        "absent_deduped": deduped,
        "absent_anti_bot_probes": absent_anti[:25],
        "sandbox_diff": sandbox_diff,
        "storage_keys": storage_keys[:20],
        "xhr_urls": [{"url": u, "count": v} for u, v in xhr_urls.most_common(12)],
        "debugger_sites": [{"loc": k, "count": v} for k, v in dbg_sites.most_common(8)],
        "sync_session": sync_res,
    }
    lines = [
        "# traceEnv 真·补环境对账清单",
        "",
        f"- **轨迹**：`{trace_path}` | **沙箱**：`{' '.join(detect_env_args(case_dir, args.env or ''))}`",
        f"- **热力**：Canvas={dims['Canvas']} | WebGL={dims['WebGL']} | Audio={dims['Audio']} | Crypto={dims['Crypto']} | Perf={dims['Perf']} | Worker={dims['Worker']} | IDB={dims['IDB']} | MsgCh={dims['MessageChannel']}",
        "",
    ]
    if sandbox_diff:
        lines.append(
            f"## 1. 沙箱实测缺漏（抽检 {sandbox_diff['checkedApiCount']} 项：已覆盖 {sandbox_diff['presentApiCount']} / **缺失 {sandbox_diff['missingApiCount']}**）"
        )
        lines.append("")
        if sandbox_diff["missingApis"]:
            lines.extend(["| 接口.成员 | 次数 | 缺漏类型 | 真机样例值 | 首个调用栈 |", "| --- | ---: | --- | --- | --- |"])
            for m in sandbox_diff["missingApis"][:30]:
                lines.append(f"| `{m['interface']}.{m['member']}` | {m['count']} | `{m['status']}` | `{m['sample'].replace('|', '/')}` | `{m['stack']}` |")
        else:
            lines.append("- **全部高频 API 已覆盖！**")
        if sandbox_diff["missingIfaces"]:
            lines.append("\n- **缺失全局接口**：`" + "`, `".join(sandbox_diff["missingIfaces"][:25]) + "`")
        if sandbox_diff["unexpectedPresent"]:
            lines.append(
                "\n- **⚠️ 多余暴露属性（absent_probe 但沙箱存在）**："
                + ", ".join(f"`{u['target']}.{u['member']}`({u['actualType']})" for u in sandbox_diff["unexpectedPresent"][:12])
            )
        lines.append("")

    lines.append(f"## 2. 高危反爬探针（已扣除 {deduped} 项 host_mutation 误报）\n")
    lines.extend(
        [f"- `{x['target']}.{x['member']}` ({x['count']}x)" for x in absent_anti[:20]]
        or [f"- （无典型反爬探针；其余缺失属性 {len(absent_other)} 项）"]
    )
    lines.extend(["", "## 3. Navigator / Screen / Plugins（Top 15）", ""] + [f"- [{v}x] `{k}`" for k, v in nav_screen.most_common(15)])
    if storage_keys:
        lines.extend(["", "## 4. Storage 读写顺序", ""] + [f"- `{s}`" for s in storage_keys[:20]])
    if xhr_urls:
        lines.extend(["", "## 5. XHR 外联请求", ""] + [f"- [{v}x] `{short_text(u, 110)}`" for u, v in xhr_urls.most_common(10)])
    if dbg_sites:
        lines.extend(["", "## 6. 反调试 debugger 命中", ""] + [f"- `{k}` ({v}x)" for k, v in dbg_sites.most_common(6)])
    if sync_res:
        lines.extend(
            [
                "",
                "## 7. 已同步 Session",
                f"- `{sync_res['session_path']}`（画像={sync_res['profile']}，Cookie={sync_res['cookie_count']}，localStorage={sync_res['local_storage_count']}，Canvas={sync_res['has_canvas_data_url']}）",
            ]
        )

    out_path = pathlib.Path(args.out).resolve() if args.out else ((case_dir / "reports" / "diff_report.md") if case_dir else None)
    emit_output(payload, lines, as_json=bool(args.json), report_path=out_path)
    return 0
