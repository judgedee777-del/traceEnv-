# -*- coding: utf-8 -*-
"""阶段 2：HTTP 请求盘点、Cookie 归因、内置加密特征识别与可选 4 态扰动打靶。"""

from __future__ import annotations

import collections
import json
import urllib.parse

from ..config import DYNAMIC_HINTS, emit_output, resolve_trace_dir, short_text
from ..crypto import identify_crypto_value, shannon_entropy
from ..trace_io import extract_packet_params, load_http_packets, scan_cookie_attribution


def probe_http_packet(pkt: dict, param_name: str, impersonate: str = "chrome", proxy: str = "") -> dict:
    """使用 curl_cffi 对指定参数执行 valid / flip_last / garbage / absent 四态扰动打靶。"""
    from curl_cffi import requests as cffi_requests

    url, method = str(pkt.get("url") or ""), str(pkt.get("method") or "GET").upper()
    skip_h = {"host", "content-length", "accept-encoding", "connection"}
    base_headers = {
        str(h["name"]): str(h.get("value", ""))
        for h in (pkt.get("requestHeaders") or [])
        if str(h.get("name", "")).lower() not in skip_h
    }
    raw_body = (pkt.get("params") or {}).get("postText") or ""
    parsed = urllib.parse.urlparse(url)
    qpairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)

    where, orig_val = None, None
    for k, v in qpairs:
        if k == param_name:
            where, orig_val = "query", v
            break
    if not where:
        for k, v in base_headers.items():
            if k.lower() == param_name.lower():
                where, orig_val, param_name = "header", v, k
                break
    if not where and raw_body:
        try:
            j = json.loads(raw_body)
            if isinstance(j, dict) and param_name in j:
                where, orig_val = "json", str(j[param_name])
        except Exception:
            for k, v in urllib.parse.parse_qsl(raw_body, keep_blank_values=True):
                if k == param_name:
                    where, orig_val = "form", v
                    break
    if not where or orig_val is None:
        return {"ok": False, "error": f"在请求 {url} 中未找到参数 {param_name}"}

    variants = {}
    kw = {"proxies": {"http": proxy, "https": proxy}} if proxy else {}
    with cffi_requests.Session(impersonate=impersonate, **kw) as sess:
        for mode in ("valid", "flip_last", "garbage", "absent"):
            mv = (
                orig_val
                if mode == "valid"
                else (
                    None
                    if mode == "absent"
                    else (
                        "traceenv_garbage_0000"
                        if mode == "garbage"
                        else (orig_val[:-1] + ("a" if orig_val[-1:] != "a" else "b"))
                    )
                )
            )
            hdrs, q, body = dict(base_headers), list(qpairs), raw_body
            if where == "query":
                q = [(k, mv if k == param_name else v) for k, v in q if not (k == param_name and mv is None)]
            elif where == "header":
                hdrs.pop(param_name, None) if mv is None else hdrs.__setitem__(param_name, mv)
            elif where == "json":
                j = json.loads(raw_body)
                j.pop(param_name, None) if mv is None else j.__setitem__(param_name, mv)
                body = json.dumps(j, ensure_ascii=False)
            elif where == "form":
                fp = [
                    (k, mv if k == param_name else v)
                    for k, v in urllib.parse.parse_qsl(raw_body, keep_blank_values=True)
                    if not (k == param_name and mv is None)
                ]
                body = urllib.parse.urlencode(fp)
            req_url = urllib.parse.urlunparse(parsed._replace(query=urllib.parse.urlencode(q)))
            try:
                r = sess.request(method, req_url, headers=hdrs, data=body.encode("utf-8") if body else None, timeout=12)
                variants[mode] = {"status": r.status_code, "len": len(r.text), "head": short_text(r.text, 90)}
            except Exception as exc:
                variants[mode] = {"status": -1, "error": str(exc)}

    v0 = variants.get("valid", {})
    diffs = [
        m
        for m in ("flip_last", "garbage", "absent")
        if variants.get(m, {}).get("status") != v0.get("status")
        or abs(variants.get(m, {}).get("len", 0) - v0.get("len", 0)) > 40
        or variants.get(m, {}).get("head") != v0.get("head")
    ]
    verdict = (
        f"服务端【疑似真校验】{param_name}（触发差异：{', '.join(diffs)}）"
        if diffs
        else f"4 态响应无差异，{param_name} 可能可复用/弱校验（请核对 valid 响应）"
    )
    return {
        "ok": True,
        "url": url,
        "method": method,
        "where": where,
        "param": param_name,
        "variants": variants,
        "verdict": verdict,
    }


def cmd_analyze(args) -> int:
    trace_dir, case_dir = resolve_trace_dir(args.target)
    if not trace_dir.is_dir():
        print(f"未找到采集目录：{trace_dir}")
        return 1

    host_filter = (args.host or "").lower().strip()
    url_filter = (args.url_filter or "").strip()
    param_target = (args.param or "").strip()
    packets = load_http_packets(
        trace_dir,
        host_filter=host_filter,
        url_filter=url_filter,
        include_static=bool(args.include_static),
    )

    xhr_fallback = []
    if not packets and (trace_dir / "page_domtrace.jsonl").is_file():
        seen = set()
        with (trace_dir / "page_domtrace.jsonl").open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"xhrNative"' not in line:
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                if rec.get("type") != "xhrNative" or rec.get("phase") not in ("open", ""):
                    continue
                u = str(rec.get("url") or "")
                if (host_filter and host_filter not in u.lower()) or (url_filter and url_filter.lower() not in u.lower()):
                    continue
                k = (rec.get("method", "GET"), u)
                if k not in seen:
                    seen.add(k)
                    xhr_fallback.append({"method": k[0], "url": u, "origin_call_id": rec.get("origin_call_id", 0)})

    endpoints, param_samples, probe_pkt = [], collections.OrderedDict(), None
    for pkt in packets:
        url, method, status = str(pkt.get("url") or ""), str(pkt.get("method") or "GET"), pkt.get("status")
        susp = []
        for it in extract_packet_params(pkt):
            n, v = it["name"], it["value"]
            is_dyn = (
                (param_target and n.lower() == param_target.lower())
                or (any(h in n.lower() for h in DYNAMIC_HINTS) and len(v) >= 6)
                or (len(v) >= 24 and shannon_entropy(v) >= 3.5)
            )
            if is_dyn:
                susp.append({"where": it["where"], "name": n, "len": len(v), "sample": short_text(v, 64)})
                if n not in param_samples or len(v) > len(param_samples[n]["value"]):
                    param_samples[n] = {"where": it["where"], "value": v, "url": url, "method": method}
                if param_target and n.lower() == param_target.lower() and probe_pkt is None:
                    probe_pkt = pkt
        lf = (pkt.get("stack") or {}).get("lastFrame") or {}
        stack_top = (
            f"{lf.get('functionName') or 'anon'} @ {short_text(lf.get('filename', ''), 50)}:{lf.get('lineNumber', '')}"
            if isinstance(lf, dict) and lf
            else "-"
        )
        endpoints.append(
            {
                "method": method,
                "status": status,
                "url": url,
                "suspicious_params": susp[:6],
                "set_cookies": [c.get("name") for c in (pkt.get("responseCookies") or []) if c.get("name")],
                "stack_top": stack_top,
            }
        )

    cookie_attr = scan_cookie_attribution(trace_dir, packets, host_filter=host_filter)

    def _rank(kv):
        pn, info = kv
        r = {"form": 0, "json": 0, "body": 0, "header": 1, "query": 2, "cookie": 4}.get(info["where"], 3)
        if info["where"] == "cookie":
            r = 3 if (cookie_attr.get(pn) or {}).get("owner", "").startswith("js") else 5
        return (r, -len(info["value"]))

    ordered_names = [k for k, _ in sorted(param_samples.items(), key=_rank)]
    inspect_names = [param_target] if (param_target and param_target in param_samples) else ordered_names[:8]
    crypto_findings = [
        {
            "param": pn,
            "where": param_samples[pn]["where"],
            "len": len(param_samples[pn]["value"]),
            "entropy": round(shannon_entropy(param_samples[pn]["value"]), 2),
            "sample": short_text(param_samples[pn]["value"], 80),
            "url": short_text(param_samples[pn]["url"], 90),
            "hypotheses": identify_crypto_value(param_samples[pn]["value"]),
        }
        for pn in inspect_names
    ]

    probe_res = None
    if args.probe:
        tpkt = probe_pkt or (packets[-1] if packets else None)
        pp = param_target or (inspect_names[0] if inspect_names else "")
        probe_res = (
            probe_http_packet(tpkt, pp, impersonate=args.impersonate, proxy=args.proxy)
            if (tpkt and pp)
            else {"ok": False, "error": "缺少目标报文或参数"}
        )

    hints = []
    if inspect_names:
        fp, fv = inspect_names[0], param_samples[inspect_names[0]]["value"][:24]
        cname = case_dir.name if case_dir else str(trace_dir)
        hints.append(f'python trace_env.py locate {cname} --param "{fp}" --value "{fv}" --json')
        if not probe_res and packets:
            hints.append(f'python trace_env.py analyze {cname} --param "{fp}" --probe')

    payload = {
        "trace_dir": str(trace_dir),
        "http_packet_count": len(packets),
        "xhr_fallback_count": len(xhr_fallback),
        "endpoints": endpoints[:40],
        "xhr_fallback": xhr_fallback[:30],
        "crypto_findings": crypto_findings,
        "cookie_attribution": cookie_attr,
        "probe_result": probe_res,
        "next_hints": hints,
    }
    lines = [
        "# traceEnv 请求链与加密初判报告",
        "",
        f"- **采集目录**：`{trace_dir}` | **非静态 HTTP 报文**：`{len(packets)}`"
        + (f" | XHR 降级：`{len(xhr_fallback)}`" if xhr_fallback else ""),
        "",
        "## 1. 核心接口盘点",
        "",
    ]
    if endpoints:
        lines.extend(
            ["| # | 方法 | 状态 | URL | 疑似动态参数 | Set-Cookie | 发起栈 |", "| ---: | --- | ---: | --- | --- | --- | --- |"]
        )
        for i, ep in enumerate(endpoints[:30], 1):
            sp = ", ".join(f"{x['where']}:{x['name']}({x['len']})" for x in ep["suspicious_params"][:4]) or "-"
            sc = ", ".join(ep["set_cookies"][:3]) or "-"
            lines.append(
                f"| {i} | {ep['method']} | {ep['status']} | `{short_text(ep['url'], 70)}` | `{sp}` | `{sc}` | `{ep['stack_top']}` |"
            )
    else:
        lines.extend(
            [f"- `{x['method']}` `{short_text(x['url'], 100)}` (call_id={x['origin_call_id']})" for x in xhr_fallback[:20]]
            or ["- （无 HTTP/XHR 记录）"]
        )

    lines.extend(["", "## 2. 疑似加密参数特征识别", ""])
    for cf in crypto_findings:
        lines.append(
            f"- **`{cf['param']}`**（{cf['where']}，len={cf['len']}，熵={cf['entropy']}）→ `{' / '.join(cf['hypotheses']) or '需结合 JSCall 确认'}`"
        )
        lines.append(f"  - 样例：`{cf['sample']}` | 接口：`{cf['url']}`")
    if not crypto_findings:
        lines.append("- （未检测到高熵动态参数，可用 `--param <名>` 指定）")

    lines.extend(["", "## 3. Cookie 归因矩阵", ""])
    if cookie_attr:
        lines.extend(["| Cookie 名 | 归属 | HttpOnly | 样例 | JS 写入栈 |", "| --- | --- | --- | --- | --- |"])
        for cn, inf in list(cookie_attr.items())[:25]:
            lines.append(
                f"| `{cn}` | {inf['owner']} | {'是' if inf['http_only'] else '否'} | `{inf['sample']}` | `{inf['js_stack']}` |"
            )
    else:
        lines.append("- （无 Cookie 记录）")

    if probe_res:
        lines.extend(["", "## 4. 4 态扰动打靶结果", ""])
        if probe_res.get("ok"):
            lines.append(f"- **结论**：{probe_res['verdict']}")
            for m, st in probe_res["variants"].items():
                lines.append(f"  - `{m}`：status={st.get('status')} len={st.get('len', 0)} | `{st.get('head') or st.get('error')}`")
        else:
            lines.append(f"- 失败：{probe_res.get('error')}")
    if hints:
        lines.extend(["", "## 建议下一步", ""] + [f"- `{h}`" for h in hints])

    emit_output(
        payload,
        lines,
        as_json=bool(args.json),
        report_path=(case_dir / "reports" / "analyze_report.md") if case_dir else None,
    )
    return 0
