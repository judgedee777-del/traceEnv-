#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
traceEnv 沙箱运行态性能压测脚本：
对比单次 subprocess 冷启动 vs --daemon 常驻管道在连续签名场景下的延迟（Avg/P50/P99）与吞吐量（QPS）。
"""

import argparse
import pathlib
import statistics
import sys
import time

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEMO_DIR = ROOT / "examples" / "demo_guard"
sys.path.insert(0, str(DEMO_DIR))

import verify as demo_verify  # noqa: E402


def percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((len(sorted_vals) - 1) * p))))
    return sorted_vals[idx]


def bench_cold(runs: int) -> dict:
    latencies = []
    t_start = time.perf_counter()
    for i in range(runs):
        t0 = time.perf_counter()
        res = demo_verify.sign_with_trace_env({"action": "query", "page": i + 1, "nonce": "n001"}, daemon=None)
        assert res["ok"] and res["passedChecks"] == 7
        latencies.append((time.perf_counter() - t0) * 1000.0)
    total_s = time.perf_counter() - t_start
    latencies.sort()
    return {
        "mode": "subprocess 冷启动",
        "runs": runs,
        "avg_ms": statistics.mean(latencies),
        "p50_ms": percentile(latencies, 0.50),
        "p99_ms": percentile(latencies, 0.99),
        "qps": runs / total_s if total_s > 0 else 0.0,
    }


def bench_daemon(runs: int) -> dict:
    latencies = []
    with demo_verify.TraceEnvDaemon() as dm:
        # 1 次预热
        dm.sign({"action": "query", "page": 0, "nonce": "warmup"})
        t_start = time.perf_counter()
        for i in range(runs):
            t0 = time.perf_counter()
            res = demo_verify.sign_with_trace_env({"action": "query", "page": i + 1, "nonce": "n001"}, daemon=dm)
            assert res["ok"] and res["passedChecks"] == 7
            latencies.append((time.perf_counter() - t0) * 1000.0)
        total_s = time.perf_counter() - t_start
    latencies.sort()
    return {
        "mode": "--daemon 常驻管道",
        "runs": runs,
        "avg_ms": statistics.mean(latencies),
        "p50_ms": percentile(latencies, 0.50),
        "p99_ms": percentile(latencies, 0.99),
        "qps": runs / total_s if total_s > 0 else 0.0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="traceEnv 冷启动 vs 常驻管道压测对比")
    parser.add_argument("--cold-runs", type=int, default=15, help="冷启动采样次数（默认 15）")
    parser.add_argument("--daemon-runs", type=int, default=100, help="常驻管道采样次数（默认 100）")
    args = parser.parse_args()

    cold = bench_cold(args.cold_runs)
    daemon = bench_daemon(args.daemon_runs)
    speedup = daemon["qps"] / cold["qps"] if cold["qps"] > 0 else 0.0

    print("| 运行模式 | 样本数 | 平均耗时 (ms) | P50 (ms) | P99 (ms) | 吞吐 (QPS) |")
    print("| :--- | :---: | :---: | :---: | :---: | :---: |")
    for row in (cold, daemon):
        print(
            f"| {row['mode']} | {row['runs']} | {row['avg_ms']:.2f} | "
            f"{row['p50_ms']:.2f} | {row['p99_ms']:.2f} | {row['qps']:.1f} |"
        )
    print(f"\n吞吐加速比：{speedup:.1f}x（P50 延迟降低 {(1 - daemon['p50_ms'] / cold['p50_ms']) * 100:.1f}%）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
