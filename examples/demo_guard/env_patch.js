// 站点专属补环境补丁示例（不改动共享 templates/env_base.js）
// 依据 `python trace_env.py diff examples/demo_guard` 对账结果，仅补全本站特有的 Navigator.customGuardSeed
(function () {
    if (typeof __TRACE_ENV_API__ === "undefined") {
        return;
    }
    const { defineProtoGetters, state } = __TRACE_ENV_API__;

    state.doc.title = "Demo Guard Sandbox Target";

    // 使用基座提供的 defineProtoGetters 自动挂载原型 getter、原生 toString 伪装与 Illegal invocation 品牌校验
    defineProtoGetters(Navigator.prototype, {
        customGuardSeed: "demo-seed-2026",
    });
})();
