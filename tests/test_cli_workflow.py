#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""traceEnv CLI 全链路自动化测试（纯 Python 标准库 unittest，零第三方依赖）。"""

import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLI = ROOT / "trace_env.py"
DEMO_CASE = ROOT / "examples" / "demo_guard"

sys.path.insert(0, str(ROOT))
import trace_env  # noqa: E402


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )


class TraceEnvWorkflowTests(unittest.TestCase):
    def tearDown(self) -> None:
        # 清理 demo_guard 下测试运行期间生成的 reports 目录，保持仓库工作树干净
        reports_dir = DEMO_CASE / "reports"
        if reports_dir.is_dir():
            shutil.rmtree(reports_dir, ignore_errors=True)

    def test_01_check_core_and_dual_profiles(self):
        proc = run_cli("check", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        data = json.loads(proc.stdout)
        self.assertTrue(data["ok"])
        self.assertIn("demo_guard", data.get("examples", []))

    def test_02_check_demo_guard_strict(self):
        proc = run_cli("check", "examples/demo_guard", "--strict", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        data = json.loads(proc.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["core_failed"], [])
        self.assertEqual(data["advanced_failed"], [])

    def test_03_init_creates_layered_case_in_temp_dir(self):
        with tempfile.TemporaryDirectory(prefix="traceenv_init_") as tmp:
            proc = run_cli("init", "unit_demo", "--url", "https://unit.example.test/app", "--dir", tmp, "--json")
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
            target = pathlib.Path(tmp)
            for fname in ("env_patch.js", "entry.js", "session.json", "fixture.json", "verify.py"):
                self.assertTrue((target / fname).is_file(), f"缺少初始化文件: {fname}")
            self.assertTrue((target / "sdk").is_dir())
            self.assertTrue((target / "trace").is_dir())

    def test_04_analyze_demo_guard_params_crypto_and_cookies(self):
        proc = run_cli("analyze", "examples/demo_guard", "--host", "demo.example.test", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        data = json.loads(proc.stdout)
        self.assertEqual(data["http_packet_count"], 1)

        cookies = data["cookie_attribution"]
        self.assertEqual(cookies["sid"]["owner"], "server (Set-Cookie 复用)")
        self.assertTrue(cookies["sid"]["http_only"])
        self.assertEqual(cookies["guard_fp"]["owner"], "js (前端生成)")

        findings = {f["param"]: f["hypotheses"] for f in data["crypto_findings"]}
        self.assertTrue(any("SHA-256" in h for h in findings.get("sign", [])))
        self.assertTrue(any("v2#" in h for h in findings.get("X-Guard-Token", [])))

    def test_05_locate_demo_guard_entry(self):
        proc = run_cli("locate", "examples/demo_guard", "--param", "sign", "--value", "9f86d081", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        data = json.loads(proc.stdout)
        self.assertGreaterEqual(len(data["jscall_hits"]), 1)
        self.assertEqual(data["jscall_hits"][0]["func"], "DemoGuardSDK.sign")
        self.assertGreaterEqual(len(data["source_hits"]), 1)

    def test_06_diff_detects_missing_api_and_clears_after_patch(self):
        raw_proc = run_cli(
            "diff", "examples/demo_guard", "--host", "demo.example.test",
            "--env", "templates/env_base.js", "--json",
        )
        self.assertEqual(raw_proc.returncode, 0, raw_proc.stderr or raw_proc.stdout)
        raw_data = json.loads(raw_proc.stdout)
        self.assertEqual(raw_data["absent_deduped"], 1)
        self.assertEqual(raw_data["sandbox_diff"]["missingApiCount"], 1)
        self.assertEqual(raw_data["sandbox_diff"]["missingApis"][0]["member"], "get customGuardSeed")

        patched_proc = run_cli("diff", "examples/demo_guard", "--host", "demo.example.test", "--json")
        self.assertEqual(patched_proc.returncode, 0, patched_proc.stderr or patched_proc.stdout)
        patched_data = json.loads(patched_proc.stdout)
        self.assertEqual(patched_data["sandbox_diff"]["missingApiCount"], 0)
        anti_bot_names = {x["member"] for x in patched_data["absent_anti_bot_probes"]}
        self.assertIn("__playwright", anti_bot_names)
        self.assertIn("_phantom", anti_bot_names)

    def test_07_verify_demo_guard_fixture_daemon_and_cold(self):
        proc_daemon = run_cli("verify", "examples/demo_guard", "--fixture")
        self.assertEqual(proc_daemon.returncode, 0, proc_daemon.stderr or proc_daemon.stdout)
        self.assertIn("2/2 通过", proc_daemon.stdout)

        proc_cold = subprocess.run(
            [sys.executable, str(DEMO_CASE / "verify.py"), "--fixture", "--no-daemon"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        self.assertEqual(proc_cold.returncode, 0, proc_cold.stderr or proc_cold.stdout)
        self.assertIn("2/2 通过", proc_cold.stdout)

    def test_08_builtin_crypto_identifier(self):
        self.assertEqual(trace_env._identify_crypto_value("550e8400-e29b-41d4-a716-446655440000"), ["UUID"])
        self.assertEqual(trace_env._identify_crypto_value("eyJhbGciOiJIUzI1NiJ9.eyJ1IjoxfQ.abc123def"), ["JWT"])
        self.assertTrue(any("MD5" in h for h in trace_env._identify_crypto_value("d41d8cd98f00b204e9800998ecf8427e")))
        self.assertTrue(any("SHA-256" in h for h in trace_env._identify_crypto_value("a" * 64)))

    def test_09_module_entrypoint_and_version_flag(self):
        ver = run_cli("--version")
        self.assertEqual(ver.returncode, 0, ver.stderr)
        self.assertIn("traceEnv 1.0.0", ver.stdout)

        mod = subprocess.run(
            [sys.executable, "-m", "traceenv", "check", "examples/demo_guard", "--strict", "--json"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        self.assertEqual(mod.returncode, 0, mod.stderr or mod.stdout)
        data = json.loads(mod.stdout)
        self.assertTrue(data["ok"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
