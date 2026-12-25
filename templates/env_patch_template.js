// ============================================================================
// 站点专属补环境补丁（env_patch.js）
// 运行时由 runner_vm.js 在共享基座 templates/env_base.js 之后加载，加载完毕后自动清理 __TRACE_ENV_API__。
//
// 可用工具（零全局泄漏）：
//   const { createConstructor, defineProtoGetters, safeFunction, makeMethod, watch, profile, state } = __TRACE_ENV_API__;
//   state 包含：{ nav, doc, loc, screen, webgl, cookies, session }
//
// 使用建议：
//   1. 先跑 `python trace_env.py diff <case>` 查看“Trace vs 当前沙箱”真实缺失清单；
//   2. 只把本站点特有的 DOM / 接口 / 指纹覆写或 XHR/fetch 桥接写在这里，保持简洁可维护。
// ============================================================================

(function () {
    if (typeof __TRACE_ENV_API__ === "undefined") {
        return;
    }
    const { createConstructor, defineProtoGetters, safeFunction, makeMethod, watch, state } = __TRACE_ENV_API__;
    void createConstructor;
    void defineProtoGetters;
    void safeFunction;
    void makeMethod;
    void watch;
    void state;

    // 示例：补充站点特定全局状态或原型属性
    // state.doc.title = "目标页面标题";
    // Object.defineProperty(Navigator.prototype, "customProp", {
    //     get: makeMethod("get customProp", function () { return "value"; }, 0),
    //     enumerable: true,
    //     configurable: true,
    // });
})();
