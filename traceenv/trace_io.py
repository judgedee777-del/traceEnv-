# -*- coding: utf-8 -*-
"""Trace 轨迹读取工具：HTTP 报文解析、参数抽取、Cookie 归因与 JSCall 二进制调用树切片。"""

from __future__ import annotations

import collections
import json
import pathlib
import re
import struct
import subprocess
import sys
import urllib.parse

from .config import (
    SKIP_REQ_HEADERS,
    STATIC_EXTS,
    get_jscall_decoder,
    is_noise_origin,
    short_text,
)


def load_http_packets(
    trace_dir: pathlib.Path,
    host_filter: str = "",
    url_filter: str = "",
    include_static: bool = False,
) -> list[dict]:
    http_dir = trace_dir / "logs" / "http"
    packets: list[dict] = []
    if not http_dir.is_dir():
        return packets
    for fp in sorted(http_dir.glob("*.http_packet.json")):
        try:
            pkt = json.loads(fp.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            continue
        url = str(pkt.get("url") or "")
        parsed = urllib.parse.urlparse(url)
        if host_filter and host_filter not in parsed.netloc.lower():
            continue
        if url_filter and url_filter.lower() not in url.lower():
            continue
        if not include_static and parsed.path.lower().endswith(STATIC_EXTS):
            continue
        pkt["_file"] = fp.name
        packets.append(pkt)
    return packets


def extract_packet_params(pkt: dict) -> list[dict]:
    items: list[dict] = []
    params = pkt.get("params") or {}
    for q in params.get("query") or []:
        items.append({"where": "query", "name": str(q.get("name", "")), "value": str(q.get("value", ""))})
    for f in params.get("postForm") or []:
        items.append({"where": "form", "name": str(f.get("name", "")), "value": str(f.get("value", ""))})
    pj = params.get("postJson")
    if isinstance(pj, dict):
        items.extend(
            {"where": "json", "name": str(k), "value": str(v)}
            for k, v in pj.items()
            if isinstance(v, (str, int, float))
        )
    elif not params.get("postForm") and params.get("postText"):
        raw = str(params.get("postText"))
        try:
            j = json.loads(raw)
            if isinstance(j, dict):
                items.extend(
                    {"where": "json", "name": str(k), "value": str(v)}
                    for k, v in j.items()
                    if isinstance(v, (str, int, float))
                )
        except Exception:
            items.extend(
                {"where": "body", "name": k, "value": v}
                for k, v in urllib.parse.parse_qsl(raw, keep_blank_values=False)
            )
    for h in pkt.get("requestHeaders") or []:
        hn = str(h.get("name", ""))
        if hn.lower() not in SKIP_REQ_HEADERS:
            items.append({"where": "header", "name": hn, "value": str(h.get("value", ""))})
    for c in pkt.get("requestCookies") or []:
        items.append({"where": "cookie", "name": str(c.get("name", "")), "value": str(c.get("value", ""))})
    return items


def scan_cookie_attribution(trace_dir: pathlib.Path, packets: list[dict], host_filter: str = "") -> dict:
    srv: dict[str, list[dict]] = collections.defaultdict(list)
    js: dict[str, list[dict]] = collections.defaultdict(list)
    for pkt in packets:
        for rc in pkt.get("responseCookies") or []:
            if rc.get("name"):
                srv[str(rc["name"])].append(
                    {"httpOnly": bool(rc.get("httpOnly")), "sample": short_text(rc.get("value", ""), 50)}
                )
    cdir = trace_dir / "logs" / "cookie"
    if cdir.is_dir():
        for fp in sorted(cdir.glob("*.jsonl")):
            with fp.open("r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    if '"cookieWrites"' not in line and '"cookieSetAttempts"' not in line:
                        continue
                    try:
                        rec = json.loads(line)
                    except Exception:
                        continue
                    orig = str(rec.get("ctx_origin") or "")
                    if (
                        rec.get("source") != "document.cookie"
                        or is_noise_origin(orig)
                        or (host_filter and host_filter not in orig.lower())
                    ):
                        continue
                    cname = str(rec.get("name") or "")
                    if not cname:
                        continue
                    st = rec.get("stack") or []
                    top = st[0] if (isinstance(st, list) and st and isinstance(st[0], dict)) else {}
                    loc = (
                        f"{top.get('func') or 'anon'} @ {short_text(top.get('file', ''), 55)}:{top.get('line', '')}"
                        if top
                        else "-"
                    )
                    js[cname].append({"sample": short_text(rec.get("value", ""), 50), "stack_top": loc})
    out = {}
    for name in sorted(set(srv) | set(js)):
        in_s, in_j = name in srv, name in js
        owner = (
            "hybrid (Set-Cookie + JS)"
            if (in_s and in_j)
            else ("server (Set-Cookie 复用)" if in_s else "js (前端生成)")
        )
        out[name] = {
            "owner": owner,
            "http_only": any(x["httpOnly"] for x in srv.get(name, [])),
            "sample": js[name][-1]["sample"] if in_j else srv[name][-1]["sample"],
            "js_stack": js[name][0]["stack_top"] if in_j else "-",
        }
    return out


def load_jscall_dict(dict_path: pathlib.Path) -> dict[int, dict]:
    mapping: dict[int, dict] = {}
    if not dict_path.is_file():
        return mapping
    with dict_path.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if rec.get("type") in ("jscall_func_stats", "jscall_stats"):
                continue
            fid = rec.get("func_id")
            if isinstance(fid, int) and ("name" in rec or "url" in rec):
                mapping[fid] = rec
    return mapping


def slice_jscall_tree(bin_path: pathlib.Path, target_cid: int, max_anc: int = 12, max_ch: int = 15) -> dict | None:
    if not bin_path.is_file() or target_cid <= 0:
        return None
    data = bin_path.read_bytes()
    if len(data) < 16 or data[:4] != b"JSCT":
        return None
    fmap = load_jscall_dict(bin_path.with_name(bin_path.stem + ".dict.jsonl"))
    by_id: dict[int, tuple] = {}
    ch_map: dict[int, list[int]] = collections.defaultdict(list)
    for off in range(16, len(data) - 31, 32):
        cid, pcid, fid, dur, depth, argc, flags, _, _ = struct.unpack_from("<QQIIHHBBH", data, off)
        by_id[cid] = (pcid, fid, dur, depth, argc, flags)
        if pcid == target_cid and len(ch_map[pcid]) < max_ch:
            ch_map[pcid].append(cid)
    if target_cid not in by_id:
        return None

    def node(cid: int) -> dict:
        pcid, fid, dur, depth, argc, flags = by_id[cid]
        fm = fmap.get(fid) or {}
        return {
            "call_id": cid,
            "parent_call_id": pcid,
            "depth": depth,
            "argc": argc,
            "duration_us": dur,
            "name": fm.get("name") or "<anonymous>",
            "url": fm.get("url") or "",
            "line": fm.get("line", 0),
            "col": fm.get("column", 0),
            "native": bool(flags & 0x04),
            "ok": bool(flags & 0x02),
        }

    anc, cur, seen = [], target_cid, set()
    while cur in by_id and cur not in seen and len(anc) < max_anc:
        seen.add(cur)
        anc.append(node(cur))
        cur = by_id[cur][0]
    anc.reverse()
    return {
        "bin": bin_path.name,
        "target_call_id": target_cid,
        "ancestors": anc,
        "children": [node(c) for c in ch_map.get(target_cid, [])],
    }


def search_jscall_values(trace_dir: pathlib.Path, val_needle: str, param_needle: str, limit: int = 25) -> list[dict]:
    jscall_dir = trace_dir / "logs" / "jscall"
    val_files = list(trace_dir.glob("*_values.txt")) + list(trace_dir.glob("*_values.jsonl"))
    jscall_decoder = get_jscall_decoder()
    if not val_files and jscall_dir.is_dir() and jscall_decoder and jscall_decoder.is_file():
        for b in sorted(jscall_dir.glob("trace_jscall_process_*.bin")):
            if b.name.endswith((".detail.bin", ".opcode.bin")):
                continue
            if b.with_name(b.stem + ".detail.bin").is_file():
                ov = trace_dir / f"{b.stem}_values.txt"
                subprocess.run(
                    [sys.executable, str(jscall_decoder), str(b), "--values", "-o", str(ov)],
                    capture_output=True,
                    timeout=60,
                )
                if ov.is_file() and ov.stat().st_size > 0:
                    val_files.append(ov)
    vl, pl = val_needle.lower().strip(), param_needle.lower().strip()
    if not val_files or (not vl and not pl):
        return []
    pre = re.compile(r"(?<![a-z0-9_])" + re.escape(pl) + r"(?![a-z0-9_])", re.I) if (not vl and pl) else None
    hdr_re = re.compile(r"^\s*(.+?)\((\d+)\)\s+(\S+)\s+call_id=(\d+)")
    pid_re = re.compile(r"process_(\d+)")
    hits: list[dict] = []
    for vf in sorted(set(val_files)):
        pm = pid_re.search(vf.name)
        fpid, cur = (int(pm.group(1)) if pm else 0), None
        with vf.open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                m = hdr_re.match(line)
                if m:
                    cur = {
                        "file": vf.name,
                        "pid": fpid,
                        "func": m.group(1).strip(),
                        "argc": int(m.group(2)),
                        "location": m.group(3),
                        "call_id": int(m.group(4)),
                    }
                    continue
                if cur and ((vl and vl in line.lower()) or (pre and pre.search(line))):
                    hits.append({**cur, "matched_slot": short_text(line.strip(), 200)})
                    cur = None
                    if len(hits) >= limit:
                        return hits
    return hits
