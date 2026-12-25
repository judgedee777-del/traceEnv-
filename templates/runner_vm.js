#!/usr/bin/env node
/**
 * traceEnv 隔离沙箱执行器 v2（标准 Node 跑手）
 *
 * 启动方式：
 *   1. 分层模式（推荐）：
 *      node --allow-natives-syntax runner_vm.js --base-env env_base.js --patch-env env_patch.js --sdk target.js --entry entry.js [--session session.json]
 *   2. 单文件兼容模式：
 *      node --allow-natives-syntax runner_vm.js --env env.js --sdk target.js --entry entry.js [--session session.json]
 *   3. 常驻管道模式（毫秒级连续签名 / 多步有状态协议）：
 *      node --allow-natives-syntax runner_vm.js --base-env env_base.js --patch-env env_patch.js --sdk target.js --entry entry.js --daemon
 *      stdin 每行输入 JSON：{"id": 1, "payload": {...}} 或 {"cmd": "exit"}
 *   4. 反检测自检 / 真差集探针：
 *      node --allow-natives-syntax runner_vm.js --env env_base.js --self-check
 *      node --allow-natives-syntax runner_vm.js --base-env env_base.js --patch-env env_patch.js --probe-file probe_spec.json
 */
"use strict";

const fs = require("fs");
const path = require("path");
const readline = require("readline");
const vm = require("vm");
const nodeCrypto = require("crypto");

function parseArgs(argv) {
    const args = {
        env: "",
        baseEnv: "",
        patchEnv: [],
        sdk: [],
        sdkDir: "",
        entry: "",
        session: "",
        payload: "{}",
        timeout: 12000,
        debug: false,
        selfCheck: false,
        probeFile: "",
        daemon: false,
    };
    for (let i = 2; i < argv.length; i++) {
        const a = argv[i];
        if (a === "--env") args.env = argv[++i] || "";
        else if (a === "--base-env") args.baseEnv = argv[++i] || "";
        else if (a === "--patch-env") args.patchEnv.push(argv[++i] || "");
        else if (a === "--sdk") args.sdk.push(argv[++i] || "");
        else if (a === "--sdk-dir") args.sdkDir = argv[++i] || "";
        else if (a === "--entry") args.entry = argv[++i] || "";
        else if (a === "--session") args.session = argv[++i] || "";
        else if (a === "--payload") args.payload = argv[++i] || "{}";
        else if (a === "--timeout") args.timeout = Math.max(1000, parseInt(argv[++i] || "12000", 10) || 12000);
        else if (a === "--debug") args.debug = true;
        else if (a === "--self-check") args.selfCheck = true;
        else if (a === "--probe-file") args.probeFile = argv[++i] || "";
        else if (a === "--daemon") args.daemon = true;
    }
    return args;
}

function collectSdkFiles(args) {
    const files = [];
    if (args.sdkDir && fs.existsSync(args.sdkDir) && fs.statSync(args.sdkDir).isDirectory()) {
        const entries = fs.readdirSync(args.sdkDir).filter((f) => f.endsWith(".js")).sort();
        for (const name of entries) files.push(path.join(args.sdkDir, name));
    }
    for (const s of args.sdk) {
        if (s) files.push(s);
    }
    return files;
}

async function runEntryOnce(ctx, entryCode, entryName, payloadStr, timeoutMs) {
    Object.defineProperty(ctx, "__PAYLOAD__", {
        value: payloadStr,
        writable: true,
        enumerable: false,
        configurable: true,
    });
    let out = vm.runInContext(entryCode, ctx, { filename: entryName });
    if (out && (typeof out === "object" || typeof out === "function") && typeof out.then === "function") {
        let timerId = null;
        try {
            out = await Promise.race([
                out,
                new Promise((_, reject) => {
                    timerId = setTimeout(() => reject(new Error(`entry.js Promise 超时（>${timeoutMs}ms）`)), timeoutMs);
                }),
            ]);
        } finally {
            if (timerId !== null) clearTimeout(timerId);
        }
    }
    return out;
}

function runSelfCheck(ctx) {
    return vm.runInContext(`(() => {
        const cookieDeleteOk = (() => {
            try {
                const prev = document.cookie;
                document.cookie = "__traceenv_chk__=1; path=/";
                document.cookie = "__traceenv_chk__=; max-age=0; path=/";
                const after = document.cookie;
                return !after.includes("__traceenv_chk__") && after === prev;
            } catch (_) { return false; }
        })();
        const cryptoRandomOk = (() => {
            try {
                const arr = new Uint8Array(8);
                const ret = crypto.getRandomValues(arr);
                return ret === arr && arr.length === 8;
            } catch (_) { return false; }
        })();
        const toStringNoOwnSymbols = (() => {
            try { return Object.getOwnPropertySymbols(Function.prototype.toString).length === 0; }
            catch (_) { return false; }
        })();
        const nativeMethodsNoProto = (() => {
            try {
                return !Object.prototype.hasOwnProperty.call(setTimeout, "prototype")
                    && !Object.prototype.hasOwnProperty.call(atob, "prototype")
                    && !Object.prototype.hasOwnProperty.call(HTMLCanvasElement.prototype.getContext, "prototype")
                    && !Object.prototype.hasOwnProperty.call(Document.prototype.createElement, "prototype");
            } catch (_) { return false; }
        })();
        const navGetterIllegalThisThrows = (() => {
            try {
                const d = Object.getOwnPropertyDescriptor(Navigator.prototype, "userAgent");
                if (!d || typeof d.get !== "function") return false;
                d.get.call({});
                return false;
            } catch (e) {
                return e instanceof TypeError;
            }
        })();
        const urlInstanceofObject = (() => {
            try { return (new URL("https://example.com/a?x=1")) instanceof Object; }
            catch (_) { return false; }
        })();
        const textEncoderInstanceofObject = (() => {
            try { return (new TextEncoder()) instanceof Object && (new TextEncoder().encode("ab")) instanceof Uint8Array; }
            catch (_) { return false; }
        })();
        const docAllLenValid = (() => {
            try { return typeof document.all.length === "number"; }
            catch (_) { return false; }
        })();
        const anchorUrlParseOk = (() => {
            try {
                const a = document.createElement("a");
                a.href = "https://sub.example.com:8443/p/q?k=1#frag";
                return typeof HTMLAnchorElement !== "undefined"
                    && (a instanceof HTMLAnchorElement)
                    && a.hostname === "sub.example.com"
                    && a.pathname === "/p/q"
                    && a.search === "?k=1";
            } catch (_) { return false; }
        })();
        const webglAndFetchReady = (() => {
            try {
                const c = document.createElement("canvas");
                const gl = c.getContext("webgl");
                return typeof fetch === "function"
                    && !!gl
                    && typeof gl.getParameter === "function"
                    && typeof navigator.permissions === "object"
                    && typeof navigator.permissions.query === "function";
            } catch (_) { return false; }
        })();
        const isFirefox = /Firefox\\//i.test(String(navigator.userAgent || ""));
        const deviceMemoryValid = isFirefox
            ? (typeof navigator.deviceMemory === "undefined")
            : (typeof navigator.deviceMemory === "number" && navigator.deviceMemory <= 8);

        return {
            // 核心 13 项硬指标（向后兼容旧版自检）
            hasProcess: typeof window.process !== "undefined",
            hasDeno: typeof window.Deno !== "undefined",
            hasSetImmediate: typeof window.setImmediate !== "undefined",
            hasBuffer: typeof window.Buffer !== "undefined",
            hasMakeUndetectableLeak: typeof window.__MAKE_UNDETECTABLE__ !== "undefined",
            navHasOwnUA: Object.prototype.hasOwnProperty.call(navigator, "userAgent"),
            typeofDocAll: typeof document.all,
            docAllProtoOk: Object.getPrototypeOf(document.all) === HTMLAllCollection.prototype,
            pluginsTag: Object.prototype.toString.call(navigator.plugins),
            pluginsLen: navigator.plugins.length,
            navStr: String(navigator),
            fnToStringNative: Function.prototype.toString.call(navigator.plugins.item).includes("[native code]"),
            webdriver: navigator.webdriver,
            tzOffsetHours: new Date().getTimezoneOffset() / 60,
            // 进阶 19 项深度反检测指标
            docHasOwnCookie: Object.prototype.hasOwnProperty.call(document, "cookie"),
            docHasOwnAll: Object.prototype.hasOwnProperty.call(document, "all"),
            docProtoHasCookie: typeof Document !== "undefined" && !!Object.getOwnPropertyDescriptor(Document.prototype, "cookie"),
            screenHasOwnWidth: Object.prototype.hasOwnProperty.call(screen, "width"),
            locHasOwnHref: Object.prototype.hasOwnProperty.call(location, "href"),
            navHasOwnToStringTag: Object.prototype.hasOwnProperty.call(navigator, Symbol.toStringTag),
            canvasProtoHasGetContext: typeof HTMLCanvasElement !== "undefined" && typeof HTMLCanvasElement.prototype.getContext === "function",
            xhrProtoIsEventTarget: typeof XMLHttpRequest !== "undefined" && typeof EventTarget !== "undefined" && (XMLHttpRequest.prototype instanceof EventTarget),
            xhrTag: typeof XMLHttpRequest !== "undefined" ? Object.prototype.toString.call(new XMLHttpRequest()) : "",
            toStringHasProto: Object.prototype.hasOwnProperty.call(Function.prototype.toString, "prototype"),
            setTimeoutNative: Function.prototype.toString.call(setTimeout).includes("[native code]"),
            atobNative: Function.prototype.toString.call(atob).includes("[native code]"),
            noHelperLeak: typeof window.watch === "undefined"
                && typeof window.createConstructor === "undefined"
                && typeof window.safeFunction === "undefined"
                && typeof window.__TRACE_ENV_API__ === "undefined"
                && Object.keys(window).every((k) => !k.startsWith("__")),
            deviceMemoryValid,
            locationStrIsHref: String(location) === location.href,
            perfInstanceofObject: typeof performance !== "undefined" && (performance instanceof Object),
            cryptoInstanceofObject: typeof crypto !== "undefined" && (crypto instanceof Object),
            cryptoRandomOk,
            cookieDeleteOk,
            // v2 新增 8 项严苛反检测指标（共 40 项）
            toStringNoOwnSymbols,
            nativeMethodsNoProto,
            navGetterIllegalThisThrows,
            urlInstanceofObject,
            textEncoderInstanceofObject,
            docAllLenValid,
            anchorUrlParseOk,
            webglAndFetchReady,
        };
    })()`, ctx);
}

function runProbeApis(ctx, probeSpec) {
    Object.defineProperty(ctx, "__PROBE_SPEC__", {
        value: probeSpec,
        writable: true,
        enumerable: false,
        configurable: true,
    });
    const out = vm.runInContext(`(() => {
        const spec = __PROBE_SPEC__ || {};
        const sampleInstances = {
            Window: window,
            Document: document,
            HTMLDocument: document,
            Navigator: navigator,
            Screen: screen,
            Location: location,
            History: history,
            Storage: localStorage,
            Performance: performance,
            Crypto: crypto,
            PluginArray: navigator.plugins,
            MimeTypeArray: navigator.mimeTypes,
            Plugin: navigator.plugins && navigator.plugins[0],
            MimeType: navigator.mimeTypes && navigator.mimeTypes[0],
            Permissions: navigator.permissions,
            HTMLCanvasElement: (() => { try { return document.createElement("canvas"); } catch (_) { return null; } })(),
            HTMLAnchorElement: (() => { try { return document.createElement("a"); } catch (_) { return null; } })(),
            HTMLScriptElement: (() => { try { return document.createElement("script"); } catch (_) { return null; } })(),
            HTMLDivElement: (() => { try { return document.createElement("div"); } catch (_) { return null; } })(),
            HTMLBodyElement: document.body,
            HTMLHeadElement: document.head,
            HTMLHtmlElement: document.documentElement,
            XMLHttpRequest: (() => { try { return new XMLHttpRequest(); } catch (_) { return null; } })(),
        };
        try {
            const c = sampleInstances.HTMLCanvasElement;
            if (c) {
                sampleInstances.CanvasRenderingContext2D = c.getContext("2d");
                sampleInstances.WebGLRenderingContext = c.getContext("webgl");
                sampleInstances.WebGL2RenderingContext = c.getContext("webgl2");
            }
        } catch (_) {}
        try {
            if (typeof AudioContext === "function") sampleInstances.AudioContext = new AudioContext();
            if (typeof OfflineAudioContext === "function") sampleInstances.OfflineAudioContext = new OfflineAudioContext(1, 4500, 44100);
        } catch (_) {}

        function inspectTarget(iface, member) {
            const cleanMember = String(member || "").replace(/^(get|set)\\s+/, "").trim();
            if (!cleanMember) return { exists: true, status: "skip" };
            const inst = sampleInstances[iface];
            const ctor = globalThis[iface];
            const proto = ctor && ctor.prototype;

            if (!inst && !ctor) {
                return { exists: false, status: "missing_interface", detail: "globalThis." + iface + " is undefined" };
            }
            if (inst && (cleanMember in inst)) {
                let valType = "unknown";
                try { valType = typeof inst[cleanMember]; } catch (_) { valType = "getter_threw"; }
                return { exists: true, status: "present", valueType: valType };
            }
            if (proto && (cleanMember in proto)) {
                return { exists: true, status: "present_on_proto", valueType: "proto" };
            }
            if (ctor && (cleanMember in ctor)) {
                return { exists: true, status: "present_static", valueType: typeof ctor[cleanMember] };
            }
            return { exists: false, status: "missing_member", detail: iface + "." + cleanMember + " not found" };
        }

        const missingApis = [];
        const presentApis = [];
        for (const item of (spec.apis || [])) {
            const r = inspectTarget(item.interface, item.member);
            if (r.exists) presentApis.push({ ...item, ...r });
            else missingApis.push({ ...item, ...r });
        }

        const missingIfaces = [];
        for (const name of (spec.ifaces_present || [])) {
            if (typeof globalThis[name] === "undefined") {
                missingIfaces.push(name);
            }
        }

        const unexpectedPresent = [];
        for (const item of (spec.absent_probes || [])) {
            const tgtName = item.target || "Window";
            const prop = item.member || "";
            if (!prop) continue;
            const host = sampleInstances[tgtName] || (tgtName === "Window" ? window : null);
            if (host && (prop in host) && typeof host[prop] !== "undefined") {
                unexpectedPresent.push({ target: tgtName, member: prop, actualType: typeof host[prop], count: item.count || 1 });
            }
        }

        return {
            checkedApiCount: (spec.apis || []).length,
            presentApiCount: presentApis.length,
            missingApiCount: missingApis.length,
            missingApis,
            missingIfaces,
            unexpectedPresent,
        };
    })()`, ctx);
    delete ctx.__PROBE_SPEC__;
    return out;
}

async function main() {
    const args = parseArgs(process.argv);
    const primaryEnv = args.baseEnv || args.env;
    if (!primaryEnv) {
        console.error(
            "用法: node --allow-natives-syntax runner_vm.js (--env env.js | --base-env env_base.js [--patch-env env_patch.js]) " +
            "[--sdk a.js] [--sdk-dir sdk/] [--entry entry.js] [--session session.json] [--timeout 12000] [--daemon | --self-check | --probe-file spec.json]"
        );
        process.exit(1);
    }

    let sessionObj = {};
    if (args.session && fs.existsSync(args.session)) {
        sessionObj = JSON.parse(fs.readFileSync(args.session, "utf8"));
    }
    sessionObj.debug = !!args.debug;

    let makeUndetectable = null;
    try {
        makeUndetectable = new Function("return %GetUndetectable();");
    } catch (_) {}

    const sandbox = {
        URL,
        URLSearchParams,
        TextEncoder,
        TextDecoder,
        atob,
        btoa,
        console: {
            log: (...m) => { if (args.debug) console.error("[sandbox:log]", ...m); },
            warn: (...m) => { if (args.debug) console.error("[sandbox:warn]", ...m); },
            info: (...m) => { if (args.debug) console.error("[sandbox:info]", ...m); },
            debug: (...m) => { if (args.debug) console.error("[sandbox:debug]", ...m); },
            error: (...m) => console.error(...m),
        },
        setTimeout,
        clearTimeout,
        setInterval,
        clearInterval,
        queueMicrotask: globalThis.queueMicrotask,
        MessageChannel,
        crypto: globalThis.crypto,
        performance: globalThis.performance,
    };

    const patchFiles = args.patchEnv.filter((p) => p && fs.existsSync(path.resolve(p)));
    Object.defineProperties(sandbox, {
        __SESSION__: { value: sessionObj, writable: true, enumerable: false, configurable: true },
        __PAYLOAD__: { value: args.payload, writable: true, enumerable: false, configurable: true },
        __SHA256__: {
            value: (s) => nodeCrypto.createHash("sha256").update(String(s), "utf8").digest("hex"),
            writable: true,
            enumerable: false,
            configurable: true,
        },
        __MAKE_UNDETECTABLE__: { value: makeUndetectable, writable: true, enumerable: false, configurable: true },
        __TRACE_ENV_HAS_PATCH__: { value: patchFiles.length > 0, writable: true, enumerable: false, configurable: true },
    });

    const ctx = vm.createContext(sandbox);
    const baseCode = fs.readFileSync(path.resolve(primaryEnv), "utf8");
    vm.runInContext(baseCode, ctx, { filename: path.basename(primaryEnv) });

    for (const pf of patchFiles) {
        const patchCode = fs.readFileSync(path.resolve(pf), "utf8");
        vm.runInContext(patchCode, ctx, { filename: path.basename(pf) });
    }
    vm.runInContext("try { delete globalThis.__TRACE_ENV_API__; delete globalThis.__TRACE_ENV_HAS_PATCH__; } catch (_) {}", ctx);

    if (args.selfCheck) {
        const report = runSelfCheck(ctx);
        process.stdout.write(JSON.stringify(report, null, 2) + "\n");
        process.exit(0);
    }

    if (args.probeFile) {
        const spec = JSON.parse(fs.readFileSync(path.resolve(args.probeFile), "utf8"));
        const result = runProbeApis(ctx, spec);
        process.stdout.write(JSON.stringify(result, null, 2) + "\n");
        process.exit(0);
    }

    for (const sdkFile of collectSdkFiles(args)) {
        const code = fs.readFileSync(path.resolve(sdkFile), "utf8");
        vm.runInContext(code, ctx, { filename: path.basename(sdkFile) });
    }

    if (args.daemon) {
        const defaultEntryCode = args.entry && fs.existsSync(path.resolve(args.entry))
            ? fs.readFileSync(path.resolve(args.entry), "utf8")
            : "";
        const defaultEntryName = args.entry ? path.basename(args.entry) : "daemon_entry.js";
        process.stdout.write("__TRACE_ENV_DAEMON_READY__\n");

        const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
        for await (const rawLine of rl) {
            const line = rawLine.trim();
            if (!line) continue;
            let req;
            try {
                req = JSON.parse(line);
            } catch (e) {
                process.stdout.write("__TRACE_ENV_RESULT__" + JSON.stringify({ ok: false, error: "invalid_json: " + e.message }) + "\n");
                continue;
            }
            if (req.cmd === "exit" || req.cmd === "quit") {
                process.exit(0);
            }
            const payloadStr = typeof req.payload === "string" ? req.payload : JSON.stringify(req.payload ?? {});
            const code = typeof req.code === "string" ? req.code : defaultEntryCode;
            try {
                const out = await runEntryOnce(ctx, code, defaultEntryName, payloadStr, req.timeout || args.timeout);
                process.stdout.write("__TRACE_ENV_RESULT__" + JSON.stringify({ id: req.id ?? null, ok: true, result: out }) + "\n");
            } catch (err) {
                process.stdout.write("__TRACE_ENV_RESULT__" + JSON.stringify({ id: req.id ?? null, ok: false, error: err && err.stack ? err.stack : String(err) }) + "\n");
            }
        }
        process.exit(0);
    }

    if (args.entry) {
        const entryCode = fs.readFileSync(path.resolve(args.entry), "utf8");
        const out = await runEntryOnce(ctx, entryCode, path.basename(args.entry), args.payload, args.timeout);
        if (out !== undefined) {
            process.stdout.write("__TRACE_ENV_RESULT__" + JSON.stringify(out) + "\n");
        }
    }
    process.exit(0);
}

main().catch((err) => {
    console.error(err && err.stack ? err.stack : String(err));
    process.exit(1);
});
