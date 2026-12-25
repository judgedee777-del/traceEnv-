import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawn, spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "..");
const RUNNER = path.join(ROOT, "templates", "runner_vm.js");
const ENV_BASE = path.join(ROOT, "templates", "env_base.js");
const DEMO_DIR = path.join(ROOT, "examples", "demo_guard");

const EXPECTED_40 = {
  // 核心 14 项
  hasProcess: false,
  hasDeno: false,
  hasSetImmediate: false,
  hasBuffer: false,
  hasMakeUndetectableLeak: false,
  navHasOwnUA: false,
  typeofDocAll: "undefined",
  docAllProtoOk: true,
  pluginsTag: "[object PluginArray]",
  pluginsLen: 5,
  navStr: "[object Navigator]",
  fnToStringNative: true,
  webdriver: false,
  tzOffsetHours: -8,
  // 进阶 18 项
  docHasOwnCookie: false,
  docHasOwnAll: false,
  docProtoHasCookie: true,
  screenHasOwnWidth: false,
  locHasOwnHref: false,
  navHasOwnToStringTag: false,
  canvasProtoHasGetContext: true,
  xhrProtoIsEventTarget: true,
  xhrTag: "[object XMLHttpRequest]",
  toStringHasProto: false,
  setTimeoutNative: true,
  atobNative: true,
  noHelperLeak: true,
  deviceMemoryValid: true,
  locationStrIsHref: true,
  perfInstanceofObject: true,
  cryptoInstanceofObject: true,
  cryptoRandomOk: true,
  cookieDeleteOk: true,
  // v2 新增 8 项
  toStringNoOwnSymbols: true,
  nativeMethodsNoProto: true,
  navGetterIllegalThisThrows: true,
  urlInstanceofObject: true,
  textEncoderInstanceofObject: true,
  docAllLenValid: true,
  anchorUrlParseOk: true,
  webglAndFetchReady: true,
};

function runSelfCheckWithProfile(profile, extraArgs = []) {
  const tmpFile = path.join(os.tmpdir(), `traceenv-sess-${profile}-${Date.now()}-${Math.random().toString(16).slice(2)}.json`);
  const ua = profile === "firefox"
    ? "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:134.0) Gecko/20100101 Firefox/134.0"
    : "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36";
  fs.writeFileSync(tmpFile, JSON.stringify({ profile, user_agent: ua }), "utf8");
  try {
    const proc = spawnSync(
      process.execPath,
      ["--allow-natives-syntax", RUNNER, ...extraArgs, "--session", tmpFile, "--self-check"],
      { encoding: "utf8", env: { ...process.env, TZ: "Asia/Shanghai" }, timeout: 10000 },
    );
    assert.equal(proc.status, 0, proc.stderr || proc.stdout);
    return JSON.parse(proc.stdout);
  } finally {
    fs.rmSync(tmpFile, { force: true });
  }
}

test("S1: env_base.js Chrome 画像通过全部 40 项严格反检测指标", () => {
  const report = runSelfCheckWithProfile("chrome", ["--env", ENV_BASE]);
  for (const [k, expected] of Object.entries(EXPECTED_40)) {
    assert.equal(report[k], expected, `Chrome 反检测指标失败: ${k}`);
  }
});

test("S2: env_base.js Firefox 画像通过全部 40 项严格反检测指标（含无 deviceMemory 自洽性）", () => {
  const report = runSelfCheckWithProfile("firefox", ["--env", ENV_BASE]);
  for (const [k, expected] of Object.entries(EXPECTED_40)) {
    assert.equal(report[k], expected, `Firefox 反检测指标失败: ${k}`);
  }
});

test("S3: 分层加载 env_base.js + env_patch.js 后零全局辅助泄漏且通过 40 项自检", () => {
  const report = runSelfCheckWithProfile("chrome", [
    "--base-env", ENV_BASE,
    "--patch-env", path.join(DEMO_DIR, "env_patch.js"),
  ]);
  assert.equal(report.noHelperLeak, true);
  assert.equal(report.toStringNoOwnSymbols, true);
  assert.equal(report.navGetterIllegalThisThrows, true);
});

test("S4: --probe-file 能精准识别缺失 API 并在挂载 env_patch.js 后差集归零", () => {
  const specFile = path.join(os.tmpdir(), `traceenv-probe-${Date.now()}.json`);
  const spec = {
    apis: [
      { interface: "Navigator", member: "get userAgent" },
      { interface: "Navigator", member: "get customGuardSeed" },
    ],
    ifaces_present: ["Navigator", "HTMLCanvasElement", "Crypto"],
    absent_probes: [
      { target: "Window", member: "__playwright" },
      { target: "Window", member: "_phantom" },
    ],
  };
  fs.writeFileSync(specFile, JSON.stringify(spec), "utf8");
  try {
    const rawProc = spawnSync(
      process.execPath,
      ["--allow-natives-syntax", RUNNER, "--env", ENV_BASE, "--probe-file", specFile],
      { encoding: "utf8", timeout: 10000 },
    );
    assert.equal(rawProc.status, 0, rawProc.stderr);
    const rawDiff = JSON.parse(rawProc.stdout);
    assert.equal(rawDiff.missingApiCount, 1);
    assert.equal(rawDiff.missingApis[0].member, "get customGuardSeed");
    assert.equal(rawDiff.unexpectedPresent.length, 0);

    const patchedProc = spawnSync(
      process.execPath,
      [
        "--allow-natives-syntax", RUNNER,
        "--base-env", ENV_BASE,
        "--patch-env", path.join(DEMO_DIR, "env_patch.js"),
        "--probe-file", specFile,
      ],
      { encoding: "utf8", timeout: 10000 },
    );
    assert.equal(patchedProc.status, 0, patchedProc.stderr);
    const patchedDiff = JSON.parse(patchedProc.stdout);
    assert.equal(patchedDiff.missingApiCount, 0);
    assert.equal(patchedDiff.missingIfaces.length, 0);
    assert.equal(patchedDiff.unexpectedPresent.length, 0);
  } finally {
    fs.rmSync(specFile, { force: true });
  }
});

test("S5: --daemon 常驻管道连续处理多请求并保持沙箱内 document.cookie 状态", async () => {
  const child = spawn(
    process.execPath,
    [
      "--allow-natives-syntax", RUNNER,
      "--base-env", ENV_BASE,
      "--patch-env", path.join(DEMO_DIR, "env_patch.js"),
      "--sdk-dir", path.join(DEMO_DIR, "sdk"),
      "--entry", path.join(DEMO_DIR, "entry.js"),
      "--session", path.join(DEMO_DIR, "session.json"),
      "--daemon",
    ],
    { env: { ...process.env, TZ: "Asia/Shanghai" } },
  );

  const lines = [];
  let waitResolve = null;
  let buffer = "";
  child.stdout.setEncoding("utf8");
  child.stdout.on("data", (chunk) => {
    buffer += chunk;
    let nl;
    while ((nl = buffer.indexOf("\n")) >= 0) {
      const line = buffer.slice(0, nl).trim();
      buffer = buffer.slice(nl + 1);
      if (!line) continue;
      lines.push(line);
      if (waitResolve) {
        const fn = waitResolve;
        waitResolve = null;
        fn();
      }
    }
  });

  async function nextLine() {
    while (lines.length === 0) {
      await new Promise((r) => { waitResolve = r; });
    }
    return lines.shift();
  }

  try {
    const ready = await nextLine();
    assert.equal(ready, "__TRACE_ENV_DAEMON_READY__");

    for (let i = 1; i <= 3; i += 1) {
      child.stdin.write(JSON.stringify({ id: i, payload: { action: "query", page: i, nonce: "n001" } }) + "\n");
      const line = await nextLine();
      assert.ok(line.startsWith("__TRACE_ENV_RESULT__"));
      const resp = JSON.parse(line.slice("__TRACE_ENV_RESULT__".length));
      assert.equal(resp.ok, true);
      assert.equal(resp.id, i);
      assert.equal(resp.result.seq, i, `常驻沙箱内 cookie 计数应递增为 ${i}`);
      assert.equal(resp.result.passedChecks, 7);
    }

    child.stdin.write('{"cmd":"exit"}\n');
    const exitCode = await new Promise((resolve) => child.on("close", resolve));
    assert.equal(exitCode, 0);
  } finally {
    if (!child.killed) child.kill();
  }
});
