// 脱敏靶场签名调用入口（由 runner_vm.js 执行，返回值通过 __TRACE_ENV_RESULT__ 协议回传）
(function () {
    const payload = typeof __PAYLOAD__ === "string" && __PAYLOAD__
        ? JSON.parse(__PAYLOAD__)
        : {};
    return window.DemoGuardSDK.sign(payload);
})();
