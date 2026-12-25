#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
traceEnv 标准验收模板 v2（支持共享基座 + 案例补丁、多 SDK 目录、常驻 Daemon 管道与离线 Fixture 对拍）

用法：
    1. 在 entry.js 中编写调用目标 SDK 并返回结果的脚本
    2. 离线确定性对拍（零第三方依赖）：python verify.py --fixture [--daemon]
    3. 实网连续验证（需可选安装 curl_cffi）：python verify.py -n 5 --delay 2.0 [--impersonate chrome] [--daemon]
"""

import argparse
import json
import os
import pathlib
import subprocess
import sys
import time

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

CASE_DIR = pathlib.Path(__file__).resolve().parent
_DEFAULT_SHARED_ROOT = pathlib.Path(r"__TRACE_ENV_ROOT_PLACEHOLDER__")
if CASE_DIR.parent.name in ("cases", "examples") and (CASE_DIR.parents[1] / "templates").is_dir():
    TRACE_ENV_ROOT = CASE_DIR.parents[1]
elif _DEFAULT_SHARED_ROOT.is_dir() and (_DEFAULT_SHARED_ROOT / "templates").is_dir():
    TRACE_ENV_ROOT = _DEFAULT_SHARED_ROOT
else:
    TRACE_ENV_ROOT = CASE_DIR
SHARED_TEMPLATES = TRACE_ENV_ROOT / "templates"

RUNNER_JS = (SHARED_TEMPLATES / "runner_vm.js") if (SHARED_TEMPLATES / "runner_vm.js").is_file() else (CASE_DIR / "runner_vm.js")
BASE_ENV_JS = SHARED_TEMPLATES / "env_base.js"
PATCH_ENV_JS = CASE_DIR / "env_patch.js"
LEGACY_ENV_JS = CASE_DIR / "env.js"
SDK_DIR = CASE_DIR / "sdk"
SDK_JS = CASE_DIR / "target_sdk.js"
ENTRY_JS = CASE_DIR / "entry.js"
SESSION_JSON = CASE_DIR / "session.json"
FIXTURE_JSON = CASE_DIR / "fixture.json"
MARKER = "__TRACE_ENV_RESULT__"
DAEMON_READY = "__TRACE_ENV_DAEMON_READY__"


def _build_node_cmd(payload: dict | None = None, debug: bool = False, daemon: bool = False) -> list[str]:
    cmd = ["node", "--allow-natives-syntax", str(RUNNER_JS)]
    if PATCH_ENV_JS.is_file() and BASE_ENV_JS.is_file():
        cmd.extend(["--base-env", str(BASE_ENV_JS), "--patch-env", str(PATCH_ENV_JS)])
    elif LEGACY_ENV_JS.is_file():
        cmd.extend(["--env", str(LEGACY_ENV_JS)])
    elif BASE_ENV_JS.is_file():
        cmd.extend(["--env", str(BASE_ENV_JS)])
    else:
        raise FileNotFoundError(f"未找到环境脚本：{PATCH_ENV_JS} 或 {LEGACY_ENV_JS}")

    if SDK_DIR.is_dir() and any(SDK_DIR.glob("*.js")):
        cmd.extend(["--sdk-dir", str(SDK_DIR)])
    if SDK_JS.is_file():
        cmd.extend(["--sdk", str(SDK_JS)])
    if ENTRY_JS.is_file():
        cmd.extend(["--entry", str(ENTRY_JS)])
    if SESSION_JSON.is_file():
        cmd.extend(["--session", str(SESSION_JSON)])
    if daemon:
        cmd.append("--daemon")
    elif payload is not None:
        cmd.extend(["--payload", json.dumps(payload, ensure_ascii=False)])
    if debug:
        cmd.append("--debug")
    return cmd


class TraceEnvDaemon:
    """常驻 Node vm 沙箱管道（毫秒级连续签名 / 跨请求保留内存与 Cookie 状态）。"""

    def __init__(self, debug: bool = False):
        self.debug = debug
        self._proc: subprocess.Popen | None = None
        self._seq = 0

    def __enter__(self) -> "TraceEnvDaemon":
        env = os.environ.copy()
        env["TZ"] = "Asia/Shanghai"
        self._proc = subprocess.Popen(
            _build_node_cmd(debug=self.debug, daemon=True),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=sys.stderr if self.debug else subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
        assert self._proc.stdout is not None
        ready_line = self._proc.stdout.readline().strip()
        if ready_line != DAEMON_READY:
            err = self._proc.stderr.read() if (self._proc.stderr and not self.debug) else ""
            raise RuntimeError(f"traceEnv daemon 启动失败: got={ready_line!r}\n{err}")
        return self

    def sign(self, payload: dict, timeout: int = 12000) -> dict:
        if not self._proc or self._proc.poll() is not None:
            raise RuntimeError("traceEnv daemon 未运行或已退出")
        assert self._proc.stdin is not None and self._proc.stdout is not None
        self._seq += 1
        req = {"id": self._seq, "payload": payload, "timeout": timeout}
        self._proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
        self._proc.stdin.flush()
        while True:
            line = self._proc.stdout.readline()
            if not line:
                err = self._proc.stderr.read() if (self._proc.stderr and not self.debug) else ""
                raise RuntimeError(f"traceEnv daemon 意外断开:\n{err}")
            if line.startswith(MARKER):
                resp = json.loads(line[len(MARKER):])
                if not resp.get("ok"):
                    raise RuntimeError(f"traceEnv daemon 签名异常: {resp.get('error')}")
                return resp.get("result")

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._proc and self._proc.poll() is None:
            try:
                assert self._proc.stdin is not None
                self._proc.stdin.write('{"cmd":"exit"}\n')
                self._proc.stdin.flush()
                self._proc.wait(timeout=3)
            except Exception:
                self._proc.kill()


def sign_with_trace_env(payload: dict, debug: bool = False, daemon: TraceEnvDaemon | None = None) -> dict:
    """调用隔离 Node vm 沙箱生成签名（优先复用常驻 daemon，否则单次冷启动）。"""
    if daemon is not None:
        return daemon.sign(payload)

    env = os.environ.copy()
    env["TZ"] = "Asia/Shanghai"
    proc = subprocess.run(
        _build_node_cmd(payload=payload, debug=debug, daemon=False),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=15,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"traceEnv 签名失败:\n{proc.stderr}")
    matched = [line for line in proc.stdout.splitlines() if line.startswith(MARKER)]
    if not matched:
        raise RuntimeError(f"未提取到 {MARKER} 输出:\n{proc.stdout[-400:]}\n{proc.stderr[-400:]}")
    return json.loads(matched[-1][len(MARKER):])


def run_fixture_check(debug: bool = False, use_daemon: bool = True) -> int:
    """离线确定性对拍：读取 fixture.json 中样本逐条比对 expected 字段，不发线上请求。"""
    if not FIXTURE_JSON.is_file():
        print(f"未找到离线对拍样本：{FIXTURE_JSON}")
        return 1
    data = json.loads(FIXTURE_JSON.read_text(encoding="utf-8"))
    samples = data.get("samples") or []
    if not samples:
        print(f"fixture.json 中尚无 samples（请填写 payload 与 expected 后重试）：{FIXTURE_JSON}")
        return 0

    passed = 0

    def _run_all(dm: TraceEnvDaemon | None) -> None:
        nonlocal passed
        for idx, s in enumerate(samples, 1):
            actual = sign_with_trace_env(s.get("payload") or {}, debug=debug, daemon=dm)
            expected = s.get("expected") or {}
            mismatches = []
            for k, v in expected.items():
                if actual.get(k) != v:
                    mismatches.append(f"{k}: actual={actual.get(k)!r} != expected={v!r}")
            ok = not mismatches
            if ok:
                passed += 1
            print(f"[fixture {idx}/{len(samples)}] {'PASS' if ok else 'FAIL'} | {'; '.join(mismatches) or '完全匹配'}")

    if use_daemon:
        with TraceEnvDaemon(debug=debug) as dm:
            _run_all(dm)
    else:
        _run_all(None)

    print(f"\n离线对拍汇总：{passed}/{len(samples)} 通过")
    return 0 if passed == len(samples) else 1


def run_once(
    session,
    seq: int,
    debug: bool = False,
    proxy: str | None = None,
    daemon: TraceEnvDaemon | None = None,
) -> tuple[bool, str]:
    """TODO: 按目标站修改请求构造与业务成功判定。"""
    sign_res = sign_with_trace_env({"page": seq}, debug=debug, daemon=daemon)
    # 示例：替换为真实目标请求
    # kw = {"proxies": {"http": proxy, "https": proxy}} if proxy else {}
    # resp = session.get("https://api.example.test/data", params={"page": seq, "sign": sign_res["sign"]}, timeout=15, **kw)
    # return resp.status_code == 200, f"HTTP {resp.status_code} len={len(resp.text)}"
    return bool(sign_res), f"[TEMPLATE sign-only] ok: {str(sign_res)[:100]}"


def main() -> int:
    p = argparse.ArgumentParser(description="traceEnv 验收脚本")
    p.add_argument("-n", "--runs", type=int, default=5, help="连续验证次数（默认 5）")
    p.add_argument("--delay", type=float, default=2.0, help="请求间隔秒数（默认 2.0）")
    p.add_argument("--impersonate", default="chrome", help="curl_cffi TLS 指纹（chrome / firefox133）")
    p.add_argument("--debug", action="store_true", help="开启 env.js Proxy 调试日志")
    p.add_argument("--proxy", default="", help="HTTP 代理，例如 http://127.0.0.1:7890")
    p.add_argument("--daemon", action="store_true", help="启用常驻 Node 沙箱管道（毫秒级连续签名/保活状态）")
    p.add_argument("--no-daemon", action="store_true", help="在 --fixture 模式下强制使用单次冷启动")
    p.add_argument("--fixture", action="store_true", help="仅运行 fixture.json 离线确定性对拍（不发线上请求）")
    args = p.parse_args()

    if args.fixture:
        return run_fixture_check(debug=args.debug, use_daemon=not args.no_daemon)

    try:
        from curl_cffi import requests as cffi_requests
    except ImportError:
        print("实网 TLS 验证需要可选依赖 curl_cffi，请先安装：pip install curl_cffi")
        return 1

    passed = 0
    sess_kw = {"proxies": {"http": args.proxy, "https": args.proxy}} if args.proxy else {}
    daemon_ctx = TraceEnvDaemon(debug=args.debug) if args.daemon else None
    try:
        if daemon_ctx is not None:
            daemon_ctx.__enter__()
        with cffi_requests.Session(impersonate=args.impersonate, **sess_kw) as sess:
            for i in range(1, args.runs + 1):
                t0 = time.perf_counter()
                try:
                    ok, info = run_once(sess, i, debug=args.debug, proxy=args.proxy or None, daemon=daemon_ctx)
                    ms = int((time.perf_counter() - t0) * 1000)
                    if ok:
                        passed += 1
                    print(f"[{i}/{args.runs}] {'PASS' if ok else 'FAIL'} ({ms}ms) | {info}")
                except Exception as e:
                    ms = int((time.perf_counter() - t0) * 1000)
                    print(f"[{i}/{args.runs}] ERROR ({ms}ms) | {e}")
                if i < args.runs:
                    time.sleep(args.delay)
    finally:
        if daemon_ctx is not None:
            daemon_ctx.__exit__(None, None, None)

    print(f"\n验证汇总：{passed}/{args.runs} 通过")
    return 0 if passed == args.runs else 1


if __name__ == "__main__":
    sys.exit(main())
