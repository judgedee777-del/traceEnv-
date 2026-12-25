# -*- coding: utf-8 -*-
"""阶段 3：反查加密入口（HTTP 栈 + JSCall 真值 + 同 PID 调用树切片 + 本地源码定位）。"""

from __future__ import annotations

import json
import re

from ..config import emit_output, is_noise_origin, resolve_trace_dir, short_text
from ..trace_io import extract_packet_params, load_http_packets, search_jscall_values, slice_jscall_tree


def cmd_locate(args) -> int:
    trace_dir, case_dir = resolve_trace_dir(args.target)
    if not trace_dir.is_dir():
        print(f"未找到采集目录：{trace_dir}")
        return 1

    param = (args.param or "").strip()
    value = (args.value or "").strip()
    url_filter = (args.url_filter or "").strip()
    exp_cid = int(args.call_id or 0)
    match_needles = [value] if value else ([param] if param else [])

    net_sites = []
    for pkt in load_http_packets(trace_dir, url_filter=url_filter):
        if match_needles:
            blob = json.dumps(
                {"url": pkt.get("url"), "headers": pkt.get("requestHeaders"), "params": pkt.get("params")},
                ensure_ascii=False,
            ).lower()
            if not any(n.lower() in blob for n in match_needles) and not (
                param and any(it["name"].lower() == param.lower() for it in extract_packet_params(pkt))
            ):
                continue
        st = pkt.get("stack") or {}
        net_sites.append(
            {
                "method": pkt.get("method"),
                "status": pkt.get("status"),
                "url": short_text(pkt.get("url"), 110),
                "pid": st.get("pid", 0),
                "stack": [
                    f"{fr.get('functionName') or 'anon'} @ {short_text(fr.get('filename', ''), 70)}:{fr.get('lineNumber', '')}:{fr.get('columnNumber', '')}"
                    for fr in (st.get("stacktrace") or [])[:8]
                    if isinstance(fr, dict)
                ],
            }
        )
        if len(net_sites) >= 10:
            break

    dom_hits = []
    dom_path = trace_dir / "page_domtrace.jsonl"
    if dom_path.is_file() and (match_needles or url_filter):
        dre = re.compile(r"(?<![a-z0-9_])" + re.escape(param) + r"(?![a-z0-9_])", re.I) if (not value and param) else None
        with dom_path.open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                low = line.lower()
                if not ((url_filter and url_filter.lower() in low) or (value and value.lower() in low) or (dre and dre.search(line))):
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                if is_noise_origin(str(rec.get("ctx_origin") or "")):
                    continue
                t, iface, member = str(rec.get("type") or ""), str(rec.get("interface") or ""), str(rec.get("member") or "")
                if t == "xhrNative" or "cookie" in member.lower() or "Storage" in iface or (value and t in ("call", "set")):
                    st = rec.get("stack") or []
                    dom_hits.append(
                        {
                            "type": t,
                            "pid": int(rec.get("pid") or 0),
                            "api": f"{iface}.{member}",
                            "origin_call_id": int(rec.get("origin_call_id") or rec.get("jscall_current_call_id") or 0),
                            "value": short_text(rec.get("value") or rec.get("args") or "", 110),
                            "stack": [
                                f"{fr.get('func') or 'anon'} @ {short_text(fr.get('file', ''), 65)}:{fr.get('line', '')}"
                                for fr in (st[:4] if isinstance(st, list) else [])
                                if isinstance(fr, dict)
                            ],
                        }
                    )
                    if len(dom_hits) >= 15:
                        break

    jscall_hits = search_jscall_values(trace_dir, value, param, limit=25)
    target_pairs = [(int(args.pid or 0), exp_cid)] if exp_cid > 0 else []
    if not target_pairs:
        for h in jscall_hits[:3]:
            pair = (int(h.get("pid") or 0), int(h["call_id"]))
            if pair not in target_pairs:
                target_pairs.append(pair)
        for h in dom_hits[:3]:
            if h["origin_call_id"] > 0:
                pair = (h["pid"], h["origin_call_id"])
                if pair not in target_pairs:
                    target_pairs.append(pair)

    jdir = trace_dir / "logs" / "jscall"
    bins = (
        sorted(
            [p for p in jdir.glob("trace_jscall_process_*.bin") if not p.name.endswith((".detail.bin", ".opcode.bin"))],
            key=lambda p: p.stat().st_size,
            reverse=True,
        )
        if jdir.is_dir()
        else []
    )
    trees = []
    for pid_hint, cid in target_pairs[:3]:
        cands = [b for b in bins if pid_hint > 0 and f"_{pid_hint}." in b.name] or bins
        for b in cands:
            sl = slice_jscall_tree(b, cid)
            if sl:
                trees.append(sl)
                break

    src_hits = []
    if param and len(param) >= 3:
        for sd in [d for d in (trace_dir / "logs" / "eval", (case_dir / "sdk") if case_dir else None) if d and d.is_dir()]:
            for jsf in sorted(sd.glob("*.js")):
                txt = jsf.read_text(encoding="utf-8", errors="replace")
                idx = txt.find(param)
                if idx != -1:
                    src_hits.append(
                        {
                            "file": str(jsf),
                            "offset": idx,
                            "snippet": short_text(txt[max(0, idx - 60) : idx + len(param) + 100], 160),
                        }
                    )
                    if len(src_hits) >= 8:
                        break

    advice = (
        "优先 L1 纯算（JSCall 真值已抓到清晰入参/返回值，可加 `--deterministic` 逐字节对拍）"
        if (jscall_hits and all("eval" not in h["location"] for h in jscall_hits[:5]))
        else (
            "建议先用 `capture --mode full --detail-script <目标脚本>` 采集 JSCall 真值，或配合浏览器 DevTools XHR 断点定位"
            if not bins
            else "L2/L3 分层补环境或隔离沙箱执行（加密落在混淆/eval/JSVMP 中）"
        )
    )
    payload = {
        "trace_dir": str(trace_dir),
        "query": {"param": param, "value": value, "url_filter": url_filter, "call_id": exp_cid},
        "jscall_hits": jscall_hits,
        "call_trees": trees,
        "network_sites": net_sites,
        "dom_hits": dom_hits,
        "source_hits": src_hits,
        "route_advice": advice,
    }

    lines = [
        "# traceEnv 加密入口与调用链定位报告",
        "",
        f"- **检索**：param=`{param or '-'}` | value=`{short_text(value, 50) or '-'}` | url=`{url_filter or '-'}` | call_id=`{exp_cid or 'auto'}`",
        f"- **路线建议**：{advice}",
        "",
        f"## 1. JSCall 真值命中（{len(jscall_hits)} 条）",
        "",
    ]
    for h in jscall_hits[:15]:
        lines.extend(
            [
                f"- `call_id={h['call_id']}` (pid={h['pid']}) **{h['func']}({h['argc']})** @ `{h['location']}`",
                f"  - `{h['matched_slot']}`",
            ]
        )
    if not jscall_hits:
        lines.append("- （无命中）")

    lines.extend(["", f"## 2. 加密调用树切片（{len(trees)} 棵）", ""])
    for t in trees:
        lines.append(f"### call_id={t['target_call_id']}（`{t['bin']}`）")
        for i, nd in enumerate(t["ancestors"]):
            mark = "  **<-- TARGET**" if nd["call_id"] == t["target_call_id"] else ""
            lines.append(
                f"{'  ' * i}- `#{nd['call_id']}` `{nd['name']}({nd['argc']})` @ `{short_text(nd['url'], 70)}:{nd['line']}:{nd['col']}`{mark}"
            )
        for ch in t["children"][:10]:
            lines.append(
                f"  - sub `#{ch['call_id']}` `{ch['name']}({ch['argc']})` @ `{short_text(ch['url'], 70)}:{ch['line']}` ({ch['duration_us']}us)"
            )
    if not trees:
        lines.append("- （未切出调用树）")

    lines.extend(["", f"## 3. 发包点与 DOM 栈（HTTP {len(net_sites)} / DOM {len(dom_hits)}）", ""])
    for ns in net_sites[:6]:
        lines.append(f"- HTTP `{ns['method']} {ns['status']}` `{ns['url']}`")
        lines.extend(f"  - `{fr}`" for fr in ns["stack"][:5])
    for dh in dom_hits[:8]:
        lines.append(f"- DOM `{dh['type']} {dh['api']}` (call_id={dh['origin_call_id']}) | `{dh['value']}`")
    if src_hits:
        lines.extend(
            ["", "## 4. 本地落盘 JS 命中", ""]
            + [f"- `{s['file']}` @{s['offset']}: `{s['snippet']}`" for s in src_hits]
        )

    emit_output(
        payload,
        lines,
        as_json=bool(args.json),
        report_path=(case_dir / "reports" / "locate_report.md") if case_dir else None,
    )
    return 0
