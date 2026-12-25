// 100% 脱敏自造靶场 SDK：模拟真实前端风控检测点与确定性签名生成
(function (global) {
    function fnv1aHex(str) {
        let h1 = 0x811c9dc5;
        let h2 = 0x01000193;
        for (let i = 0; i < str.length; i += 1) {
            const c = str.charCodeAt(i);
            h1 ^= c;
            h1 = Math.imul(h1, 0x01000193) >>> 0;
            h2 ^= (c + i) & 0xff;
            h2 = Math.imul(h2, 0x85ebca6b) >>> 0;
        }
        return h1.toString(16).padStart(8, "0") + h2.toString(16).padStart(8, "0");
    }

    function runEnvironmentChecks() {
        const checks = {};

        // 1. 宿主隔离：禁止暴露 Node/Deno 全局变量
        checks.noNodeLeak = typeof global.process === "undefined"
            && typeof global.Buffer === "undefined"
            && typeof global.Deno === "undefined";

        // 2. 自动化特征校验
        checks.webdriverClean = navigator.webdriver === false;

        // 3. document.all V8 undetectable 特性校验
        checks.docAllUndetectable = typeof document.all === "undefined"
            && typeof HTMLAllCollection !== "undefined"
            && Object.getPrototypeOf(document.all) === HTMLAllCollection.prototype;

        // 4. Function.prototype.toString 原生伪装校验
        checks.nativeToString = Function.prototype.toString.call(navigator.plugins.item).includes("[native code]")
            && !Object.prototype.hasOwnProperty.call(Function.prototype.toString, "prototype");

        // 5. 原型 getter 品牌校验（非法 this 必须抛 TypeError）
        checks.brandCheckThrows = (() => {
            try {
                const desc = Object.getOwnPropertyDescriptor(Navigator.prototype, "userAgent");
                desc.get.call({});
                return false;
            } catch (err) {
                return err instanceof TypeError;
            }
        })();

        // 6. Canvas 2D 图形接口可用性
        checks.canvasReady = (() => {
            try {
                const canvas = document.createElement("canvas");
                const ctx = canvas.getContext("2d");
                return !!ctx && ctx.measureText("traceEnv").width > 0;
            } catch (_) {
                return false;
            }
        })();

        // 7. 站点自定义扩展属性（演示通过 env_patch.js 精准补齐，零改动共享基座）
        checks.customSeedPresent = typeof navigator.customGuardSeed === "string"
            && navigator.customGuardSeed.length > 0;

        return checks;
    }

    global.DemoGuardSDK = {
        sign(payload) {
            const p = payload && typeof payload === "object" ? payload : {};
            const checks = runEnvironmentChecks();
            const failed = Object.keys(checks).filter((k) => !checks[k]);
            if (failed.length > 0) {
                throw new Error("Environment checks failed: " + failed.join(", "));
            }

            // 演示跨请求状态保活（常驻 --daemon 模式下 cookie 会递增保持）
            const match = /(?:^|;\s*)guard_seq=(\d+)/.exec(String(document.cookie || ""));
            const nextSeq = (match ? Number.parseInt(match[1], 10) : 0) + 1;
            document.cookie = "guard_seq=" + nextSeq + "; path=/";

            const raw = [
                String(p.action || "query"),
                String(p.page ?? 1),
                String(p.nonce || "fixed"),
                navigator.customGuardSeed,
                location.hostname,
            ].join("|");

            return {
                ok: true,
                passedChecks: Object.keys(checks).length,
                seed: navigator.customGuardSeed,
                seq: nextSeq,
                sign: "dg1_" + fnv1aHex(raw),
            };
        },
    };
})(window);
