# 40 项浏览器环境反检测硬指标全解

`templates/env_base.js` 搭配 `templates/runner_vm.js --self-check` 内置了 **40 项**自动化反检测硬指标（14 项核心 + 18 项进阶 + 8 项 v2 严苛指标），并针对 **Chrome / Firefox 双内核画像** 保持严格自洽。

执行一键验证：

```bash
python trace_env.py check
# 或直接运行 Node 单元测试
npm test
```

---

## 一、宿主隔离与零泄漏（6 项）

| 指标键名 | 期望值 | 原理与防护意义 |
| :--- | :---: | :--- |
| `hasProcess` | `false` | `vm.createContext` 隔离上下文，确保 `window.process` 为 `undefined` |
| `hasDeno` | `false` | 屏蔽 Deno 运行时特征 |
| `hasSetImmediate` | `false` | 屏蔽 Node 特有 `setImmediate` 泄漏 |
| `hasBuffer` | `false` | 屏蔽 Node `Buffer` 泄漏 |
| `hasMakeUndetectableLeak` | `false` | 加载完毕后清理内部桥接 `__MAKE_UNDETECTABLE__` |
| `noHelperLeak` | `true` | IIFE 闭包封装 + 加载完 `env_patch.js` 后立即 `delete __TRACE_ENV_API__`，确保 `window` 上无 `watch`/`createConstructor`/`__*` 等辅助符号 |

## 二、原型链挂载与 `Illegal invocation` 品牌校验（9 项）

| 指标键名 | 期望值 | 原理与防护意义 |
| :--- | :---: | :--- |
| `navHasOwnUA` | `false` | `userAgent` 必须位于 `Navigator.prototype` 而非 `navigator` 自有属性 |
| `docHasOwnCookie` | `false` | `cookie` 必须定义在 `Document.prototype` |
| `docProtoHasCookie` | `true` | `Object.getOwnPropertyDescriptor(Document.prototype, "cookie")` 存在 |
| `docHasOwnAll` | `false` | `all` 位于原型而非 `document` 自有属性 |
| `screenHasOwnWidth` | `false` | `width` 位于 `Screen.prototype` |
| `locHasOwnHref` | `false` | `href` 为访问器属性，不以普通自有数据属性暴露 |
| `navHasOwnToStringTag` | `false` | `Symbol.toStringTag` 挂载在 `Navigator.prototype` |
| `canvasProtoHasGetContext` | `true` | `HTMLCanvasElement.prototype.getContext` 存在 |
| `navGetterIllegalThisThrows` | `true` | 使用非法 `this`（如 `{}`）调用原型 getter 必须抛出 `TypeError: Illegal invocation` |

## 三、`Function.prototype.toString` 无痕原生伪装（6 项）

| 指标键名 | 期望值 | 原理与防护意义 |
| :--- | :---: | :--- |
| `fnToStringNative` | `true` | `Function.prototype.toString.call(fn)` 返回 `function xxx() { [native code] }` |
| `setTimeoutNative` | `true` | 全局 `setTimeout` 通过原生伪装检测 |
| `atobNative` | `true` | 全局 `atob` 通过原生伪装检测 |
| `toStringHasProto` | `false` | 原生 `Function.prototype.toString` 不应存在 `.prototype` 属性 |
| `toStringNoOwnSymbols` | `true` | 使用闭包 `WeakMap` 映射函数名，**零私有 Symbol 泄漏**（抗 `Object.getOwnPropertySymbols` 检测） |
| `nativeMethodsNoProto` | `true` | 通过对象简写方法构造原生函数，确保无 `.prototype` 且不可被 `new` 调用 |

## 四、`document.all` V8 Undetectable 与 DOM 语义（5 项）

| 指标键名 | 期望值 | 原理与防护意义 |
| :--- | :---: | :--- |
| `typeofDocAll` | `"undefined"` | 借助 Node `--allow-natives-syntax` 与 V8 `%GetUndetectable()` 还原 `typeof document.all === "undefined"` |
| `docAllProtoOk` | `true` | `Object.getPrototypeOf(document.all) === HTMLAllCollection.prototype` |
| `docAllLenValid` | `true` | `document.all.length` 正常返回文档节点计数 |
| `anchorUrlParseOk` | `true` | `document.createElement("a")` 完整解析 `hostname` / `pathname` / `search` 且为 `HTMLAnchorElement` 实例 |
| `cookieDeleteOk` | `true` | `document.cookie` 支持 `max-age=0` 与过期 `expires` 正确删除键 |

## 五、跨 Realm 收敛与 Web API 一致性（8 项）

| 指标键名 | 期望值 | 原理与防护意义 |
| :--- | :---: | :--- |
| `perfInstanceofObject` | `true` | 沙箱内 `performance instanceof Object === true`（消除跨 Realm `Object` 差异） |
| `cryptoInstanceofObject` | `true` | 沙箱内 `crypto instanceof Object === true` |
| `cryptoRandomOk` | `true` | `crypto.getRandomValues(new Uint8Array(16))` 正常填充随机字节 |
| `urlInstanceofObject` | `true` | 沙箱内 `new URL(...) instanceof Object === true` |
| `textEncoderInstanceofObject` | `true` | 沙箱内 `new TextEncoder() instanceof Object === true` |
| `xhrProtoIsEventTarget` | `true` | `XMLHttpRequest.prototype instanceof EventTarget === true` |
| `xhrTag` | `"[object XMLHttpRequest]"` | `Object.prototype.toString.call(new XMLHttpRequest())` 准确 |
| `webglAndFetchReady` | `true` | `fetch`、WebGL `getParameter`、`navigator.permissions.query` 完整可用 |

## 六、双内核画像自洽与指纹保真（6 项）

| 指标键名 | 期望值 | 原理与防护意义 |
| :--- | :---: | :--- |
| `pluginsTag` | `"[object PluginArray]"` | `navigator.plugins` 类型标签准确 |
| `pluginsLen` | `5` | 内置 5 项标准 PDF 插件条目 |
| `navStr` | `"[object Navigator]"` | `String(navigator)` 准确 |
| `webdriver` | `false` | `navigator.webdriver === false` |
| `locationStrIsHref` | `true` | `String(location) === location.href` |
| `deviceMemoryValid` | `true` | **双核自洽关键项**：Chrome 画像提供合理数值（`<= 8`），Firefox 画像精确保持 `undefined` |
| `tzOffsetHours` | `-8` | 统一时区（`TZ=Asia/Shanghai`）对齐预期偏移 |
