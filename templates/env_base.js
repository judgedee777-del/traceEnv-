// ============================================================================
// traceEnv 通用补环境基座 v2（基于 protorype_env.js 升级定型）
// 配套执行器：runner_vm.js（node --allow-natives-syntax + 隔离 vm.createContext）
//
// 内置对抗能力（40 项反检测自检全绿）：
//   1. 整体 IIFE 闭包隔离 + vm.createContext，零 Node/辅助函数全局泄漏；通过临时 __TRACE_ENV_API__ 向 env_patch.js 透传工具
//   2. safeFunction 改用闭包 WeakMap 映射（零私有 Symbol 泄漏），makeMethod 统一生成无 .prototype 原生简写方法
//   3. defineProtoGetters 全面走原型 getter + Illegal invocation 品牌校验（非法 this 抛 TypeError）
//   4. document.all 采用 V8 %GetUndetectable() + HTMLAllCollection.prototype（含 length getter，过 typeof === "undefined" 检测）
//   5. 跨 Realm 收敛：Performance / Crypto / URL / URLSearchParams / TextEncoder / TextDecoder / MessageChannel 全为沙箱内 Object 子类
//   6. 支持 profile: "chrome" | "firefox" 自洽双指纹（自动按 UA 推断或显式指定，避免双核缝合指纹）
//   7. 内置 Storage / Cookie（支持 max-age<=0 & expires 删除）/ PluginArray / Canvas 2D + TextMetrics / WebGL / AudioContext /
//      Permissions / Fetch / XHR（继承 EventTarget）/ HTMLAnchorElement（完整 URL 解析）/ Media / MutationObserver
// ============================================================================

(function () {
    const __SESS__ = typeof __SESSION__ !== "undefined" && __SESSION__ ? __SESSION__ : {};
    const __ENV_DEBUG__ = !!__SESS__.debug;

    // 推断浏览器内核画像（避免用 Chrome 指纹缝合 Firefox UA 或反向）
    const _uaInit = String(
        __SESS__.user_agent ||
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
    );
    const _profile = String(__SESS__.profile || (/Firefox\//i.test(_uaInit) ? "firefox" : "chrome")).toLowerCase();
    const _isFirefox = _profile === "firefox";

    // 日志输出函数（调试模式走 stderr，避免污染 stdout 签名输出）
    function logToConsole(msg) {
        if (__ENV_DEBUG__ && typeof console !== "undefined" && typeof console.error === "function") {
            console.error(msg);
        }
    }

    // 环境代理（5 项去重拦截：get/set/has/getOwnPropertyDescriptor/ownKeys）
    function watch(obj, name) {
        if (!__ENV_DEBUG__) {
            return obj;
        }
        const loggedOperations = new Set();
        const truncateValue = (value) => {
            let str;
            try {
                str = typeof value === "symbol" ? `Symbol(${value.description || ""})` : String(value);
            } catch (_) {
                str = "[Unprintable]";
            }
            return str.length > 30 ? str.substring(0, 30) + "..." : str;
        };

        return new Proxy(obj, {
            get(target, property, receiver) {
                const value = Reflect.get(target, property, receiver);
                const type = typeof value;
                const propName = typeof property === "symbol" ? `Symbol(${property.description || ""})` : String(property);
                const operationId = `get:${name}:${propName}:${type}`;
                if (!loggedOperations.has(operationId)) {
                    loggedOperations.add(operationId);
                    if (type === "function") {
                        logToConsole(`对象=>${name},读取属性:${propName},这是一个名为 ${truncateValue(value.name || "anonymous")} 的函数`);
                    } else {
                        logToConsole(`对象=>${name},读取属性:${propName},值为:${truncateValue(value)},类型为:${type}`);
                    }
                }
                return value;
            },
            set(target, property, newValue, receiver) {
                const valueType = typeof newValue;
                const propName = typeof property === "symbol" ? `Symbol(${property.description || ""})` : String(property);
                const operationId = `set:${name}:${propName}:${valueType}`;
                if (!loggedOperations.has(operationId)) {
                    loggedOperations.add(operationId);
                    logToConsole(`对象=>${name},设置属性:${propName},值为:${truncateValue(newValue)},类型为:${valueType}`);
                }
                return Reflect.set(target, property, newValue, receiver);
            },
            has(target, property) {
                const propName = typeof property === "symbol" ? `Symbol(${property.description || ""})` : String(property);
                const operationId = `has:${name}:${propName}`;
                if (!loggedOperations.has(operationId)) {
                    loggedOperations.add(operationId);
                    logToConsole(`对象=>${name},检查属性存在:${propName}, 使用 in 操作符`);
                }
                return Reflect.has(target, property);
            },
            getOwnPropertyDescriptor(target, property) {
                const desc = Object.getOwnPropertyDescriptor(target, property);
                const propName = typeof property === "symbol" ? `Symbol(${property.description || ""})` : String(property);
                const operationId = `getOwnPropertyDescriptor:${name}:${propName}`;
                if (!loggedOperations.has(operationId)) {
                    loggedOperations.add(operationId);
                    logToConsole(`对象=>${name},获取属性描述符检测:${propName},值为:${desc ? "存在" : "undefined"}`);
                }
                return desc;
            },
            ownKeys(target) {
                const keys = Reflect.ownKeys(target);
                const operationId = `ownKeys:${name}:${keys.length}`;
                if (!loggedOperations.has(operationId)) {
                    loggedOperations.add(operationId);
                    const displayKeys = truncateValue(keys.map((k) => (typeof k === "symbol" ? `Symbol(${k.description || ""})` : String(k))).join(", "));
                    logToConsole(`对象=>${name},枚举属性,共 ${keys.length} 个属性:${displayKeys}`);
                }
                return keys;
            },
        });
    }

    // 安全函数：基于闭包 WeakMap 伪装 Function.prototype.toString（零私有 Symbol 泄漏，且 toString 自身无 .prototype）
    const safeFunction = (function () {
        const $call = Function.prototype.call;
        const $toString = Function.prototype.toString;
        const nativeStringMap = new WeakMap();

        const myToString = ({
            toString() {
                if (typeof this === "function" && nativeStringMap.has(this)) {
                    return nativeStringMap.get(this);
                }
                return $call.call($toString, this);
            },
        }).toString;

        nativeStringMap.set(myToString, "function toString() { [native code] }");
        Object.defineProperty(Function.prototype, "toString", {
            value: myToString,
            writable: true,
            enumerable: false,
            configurable: true,
        });

        return function safeFunction(func, customName) {
            if (typeof func !== "function") return func;
            const fnName = customName !== undefined ? customName : (func.name || "");
            nativeStringMap.set(func, "function" + (fnName ? " " + fnName : "") + "() { [native code] }");
            return func;
        };
    })();

    // 生成无 .prototype 属性的原生风格方法（不可被 new，过 hasOwnProperty("prototype") 检测）
    function makeMethod(name, impl, arity) {
        const method = ({
            [name](...args) {
                return impl.apply(this, args);
            },
        })[name];
        const expectedLen = typeof arity === "number" ? arity : impl.length;
        try {
            Object.defineProperty(method, "length", { value: expectedLen, configurable: true });
            Object.defineProperty(method, "name", { value: name, configurable: true });
        } catch (_) {}
        return safeFunction(method, name);
    }

    // 品牌校验辅助：校验 receiver 必须继承自指定 prototype（否则抛 Illegal invocation）
    function _checkBrand(proto, receiver) {
        if (!receiver || (typeof receiver !== "object" && typeof receiver !== "function") || !proto.isPrototypeOf(receiver)) {
            throw new TypeError("Illegal invocation");
        }
    }

    // 在原型上挂原生 getter（支持动态 backingStore、可选可写字段、以及默认 Illegal invocation 品牌校验）
    function defineProtoGetters(proto, backingStore, writableKeys, skipBrandCheck) {
        const writableSet = new Set(writableKeys || []);
        Object.keys(backingStore).forEach((key) => {
            const getter = ({
                [key]() {
                    if (!skipBrandCheck) _checkBrand(proto, this);
                    return backingStore[key];
                },
            })[key];
            Object.defineProperty(getter, "name", { value: "get " + key, configurable: true });
            safeFunction(getter, "get " + key);
            const desc = {
                get: getter,
                enumerable: true,
                configurable: true,
            };
            if (writableSet.has(key)) {
                const setter = ({
                    [key](v) {
                        if (!skipBrandCheck) _checkBrand(proto, this);
                        backingStore[key] = v;
                    },
                })[key];
                Object.defineProperty(setter, "name", { value: "set " + key, configurable: true });
                safeFunction(setter, "set " + key);
                desc.set = setter;
            }
            Object.defineProperty(proto, key, desc);
        });
    }

    // 类构造函数（保留 protorype_env.js 签名与 "yuan" 校验；方法统一走 makeMethod 无 .prototype；toStringTag 仅挂 prototype）
    function createConstructor(constructorName, enableStrictMode, propertiesList, prototypeMethods, parentConstructorName) {
        const constructorFunction = function (element, propertySetter, validationToken) {
            if (enableStrictMode && validationToken !== "yuan") {
                throw new TypeError("Illegal constructor");
            }
            if (propertySetter && typeof propertySetter === "function") {
                propertySetter(this);
            }
            if (element && typeof element === "object") {
                Object.keys(element).forEach((key) => {
                    if (!Object.prototype.hasOwnProperty.call(this, key)) {
                        this[key] = element[key];
                    }
                });
            }
        };

        Object.defineProperty(constructorFunction, "name", { value: constructorName, configurable: true });

        if (parentConstructorName && globalThis[parentConstructorName]) {
            const ParentConstructor = globalThis[parentConstructorName];
            constructorFunction.prototype = Object.create(ParentConstructor.prototype);
            Object.defineProperty(constructorFunction.prototype, "constructor", {
                value: constructorFunction,
                writable: true,
                enumerable: false,
                configurable: true,
            });
        }

        Object.defineProperty(constructorFunction.prototype, Symbol.toStringTag, {
            value: constructorName,
            writable: false,
            enumerable: false,
            configurable: true,
        });

        Object.keys(prototypeMethods || {}).forEach((methodName) => {
            const value = prototypeMethods[methodName];
            if (typeof value === "function") {
                const wrapped = makeMethod(methodName, value, value.length);
                Object.defineProperty(constructorFunction.prototype, methodName, {
                    value: wrapped,
                    writable: true,
                    enumerable: true,
                    configurable: true,
                });
            } else {
                const protoRef = constructorFunction.prototype;
                const getter = ({
                    [methodName]() {
                        _checkBrand(protoRef, this);
                        return value;
                    },
                })[methodName];
                Object.defineProperty(getter, "name", { value: "get " + methodName, configurable: true });
                safeFunction(getter, "get " + methodName);
                Object.defineProperty(constructorFunction.prototype, methodName, {
                    get: getter,
                    enumerable: true,
                    configurable: true,
                });
            }
        });

        safeFunction(constructorFunction, constructorName);
        globalThis[constructorName] = constructorFunction;
        return constructorFunction;
    }

    // ============================================================================
    // 1. 包装宿主注入函数 & 跨 Realm 敏感对象（彻底消除 Node 源码泄漏与 instanceof Object === false）
    // ============================================================================
    const window = globalThis;
    globalThis.window = window;

    const _hostSetTimeout = globalThis.setTimeout;
    const _hostClearTimeout = globalThis.clearTimeout;
    const _hostSetInterval = globalThis.setInterval;
    const _hostClearInterval = globalThis.clearInterval;
    const _hostQueueMicrotask = globalThis.queueMicrotask;
    const _hostAtob = globalThis.atob;
    const _hostBtoa = globalThis.btoa;
    const _hostPerformance = globalThis.performance;
    const _hostCrypto = globalThis.crypto;
    const _HostURL = globalThis.URL;
    const _HostURLSearchParams = globalThis.URLSearchParams;
    const _HostTextEncoder = globalThis.TextEncoder;
    const _HostTextDecoder = globalThis.TextDecoder;
    const _HostMessageChannel = globalThis.MessageChannel;

    if (typeof _hostSetTimeout === "function") {
        globalThis.setTimeout = makeMethod("setTimeout", function (fn, delay, ...rest) {
            return _hostSetTimeout(fn, delay, ...rest);
        }, 1);
    }
    if (typeof _hostClearTimeout === "function") {
        globalThis.clearTimeout = makeMethod("clearTimeout", function (id) {
            return _hostClearTimeout(id);
        }, 0);
    }
    if (typeof _hostSetInterval === "function") {
        globalThis.setInterval = makeMethod("setInterval", function (fn, delay, ...rest) {
            return _hostSetInterval(fn, delay, ...rest);
        }, 1);
    }
    if (typeof _hostClearInterval === "function") {
        globalThis.clearInterval = makeMethod("clearInterval", function (id) {
            return _hostClearInterval(id);
        }, 0);
    }
    globalThis.queueMicrotask = makeMethod("queueMicrotask", function (cb) {
        if (typeof _hostQueueMicrotask === "function") return _hostQueueMicrotask(cb);
        Promise.resolve().then(cb);
    }, 1);

    if (typeof _hostAtob === "function") {
        globalThis.atob = makeMethod("atob", function (str) {
            return _hostAtob(String(str));
        }, 1);
    }
    if (typeof _hostBtoa === "function") {
        globalThis.btoa = makeMethod("btoa", function (str) {
            return _hostBtoa(String(str));
        }, 1);
    }

    // 跨 Realm 构造器沙箱化：URLSearchParams / URL / TextEncoder / TextDecoder / MessageChannel
    const _uspInnerMap = new WeakMap();
    if (typeof _HostURLSearchParams === "function") {
        function URLSearchParams(init) {
            if (!(this instanceof URLSearchParams)) {
                throw new TypeError("Failed to construct 'URLSearchParams': Please use the 'new' operator.");
            }
            const inner = init instanceof URLSearchParams ? new _HostURLSearchParams(_uspInnerMap.get(init)) : new _HostURLSearchParams(init);
            _uspInnerMap.set(this, inner);
        }
        const _getUsp = (self) => {
            const inner = _uspInnerMap.get(self);
            if (!inner) throw new TypeError("Illegal invocation");
            return inner;
        };
        Object.defineProperty(URLSearchParams.prototype, Symbol.toStringTag, { value: "URLSearchParams", configurable: true });
        for (const m of ["append", "delete", "get", "getAll", "has", "set", "sort", "toString", "entries", "keys", "values", "forEach"]) {
            URLSearchParams.prototype[m] = makeMethod(m, function (...args) {
                const inner = _getUsp(this);
                return inner[m](...args);
            });
        }
        URLSearchParams.prototype[Symbol.iterator] = URLSearchParams.prototype.entries;
        Object.defineProperty(URLSearchParams.prototype, "size", {
            get: makeMethod("get size", function () { return _getUsp(this).size; }, 0),
            enumerable: true,
            configurable: true,
        });
        safeFunction(URLSearchParams, "URLSearchParams");
        globalThis.URLSearchParams = URLSearchParams;
    }

    const _urlInnerMap = new WeakMap();
    if (typeof _HostURL === "function") {
        function URL(url, base) {
            if (!(this instanceof URL)) {
                throw new TypeError("Failed to construct 'URL': Please use the 'new' operator.");
            }
            const inner = base !== undefined ? new _HostURL(String(url), String(base)) : new _HostURL(String(url));
            _urlInnerMap.set(this, inner);
        }
        const _getUrl = (self) => {
            const inner = _urlInnerMap.get(self);
            if (!inner) throw new TypeError("Illegal invocation");
            return inner;
        };
        Object.defineProperty(URL.prototype, Symbol.toStringTag, { value: "URL", configurable: true });
        for (const k of ["href", "protocol", "username", "password", "host", "hostname", "port", "pathname", "search", "hash"]) {
            Object.defineProperty(URL.prototype, k, {
                get: makeMethod("get " + k, function () { return _getUrl(this)[k]; }, 0),
                set: makeMethod("set " + k, function (v) { _getUrl(this)[k] = v; }, 1),
                enumerable: true,
                configurable: true,
            });
        }
        Object.defineProperty(URL.prototype, "origin", {
            get: makeMethod("get origin", function () { return _getUrl(this).origin; }, 0),
            enumerable: true,
            configurable: true,
        });
        Object.defineProperty(URL.prototype, "searchParams", {
            get: makeMethod("get searchParams", function () {
                const inner = _getUrl(this);
                const wrapper = Object.create(globalThis.URLSearchParams.prototype);
                _uspInnerMap.set(wrapper, inner.searchParams);
                return wrapper;
            }, 0),
            enumerable: true,
            configurable: true,
        });
        URL.prototype.toString = makeMethod("toString", function () { return _getUrl(this).toString(); }, 0);
        URL.prototype.toJSON = makeMethod("toJSON", function () { return _getUrl(this).toJSON(); }, 0);
        URL.createObjectURL = makeMethod("createObjectURL", function () { return "blob:" + _locState.origin + "/" + window.crypto.randomUUID(); }, 1);
        URL.revokeObjectURL = makeMethod("revokeObjectURL", function () {}, 1);
        if (typeof _HostURL.canParse === "function") {
            URL.canParse = makeMethod("canParse", function (u, b) { return b !== undefined ? _HostURL.canParse(u, b) : _HostURL.canParse(u); }, 1);
        }
        safeFunction(URL, "URL");
        globalThis.URL = URL;
    }

    if (typeof _HostTextEncoder === "function") {
        const _teInner = new WeakMap();
        function TextEncoder() {
            if (!(this instanceof TextEncoder)) throw new TypeError("Illegal constructor");
            _teInner.set(this, new _HostTextEncoder());
        }
        Object.defineProperty(TextEncoder.prototype, Symbol.toStringTag, { value: "TextEncoder", configurable: true });
        Object.defineProperty(TextEncoder.prototype, "encoding", {
            get: makeMethod("get encoding", function () {
                if (!_teInner.has(this)) throw new TypeError("Illegal invocation");
                return "utf-8";
            }, 0),
            enumerable: true,
            configurable: true,
        });
        TextEncoder.prototype.encode = makeMethod("encode", function (input = "") {
            const inner = _teInner.get(this);
            if (!inner) throw new TypeError("Illegal invocation");
            const hostBytes = inner.encode(String(input));
            const out = new Uint8Array(hostBytes.length);
            for (let i = 0; i < hostBytes.length; i++) out[i] = hostBytes[i];
            return out;
        }, 0);
        TextEncoder.prototype.encodeInto = makeMethod("encodeInto", function (src, dest) {
            const inner = _teInner.get(this);
            if (!inner) throw new TypeError("Illegal invocation");
            const encoded = this.encode(src);
            const n = Math.min(encoded.length, dest.length);
            for (let i = 0; i < n; i++) dest[i] = encoded[i];
            return { read: String(src).length, written: n };
        }, 2);
        safeFunction(TextEncoder, "TextEncoder");
        globalThis.TextEncoder = TextEncoder;
    }

    if (typeof _HostTextDecoder === "function") {
        const _tdInner = new WeakMap();
        function TextDecoder(label, options) {
            if (!(this instanceof TextDecoder)) throw new TypeError("Illegal constructor");
            _tdInner.set(this, new _HostTextDecoder(label, options));
        }
        Object.defineProperty(TextDecoder.prototype, Symbol.toStringTag, { value: "TextDecoder", configurable: true });
        for (const k of ["encoding", "fatal", "ignoreBOM"]) {
            Object.defineProperty(TextDecoder.prototype, k, {
                get: makeMethod("get " + k, function () {
                    const inner = _tdInner.get(this);
                    if (!inner) throw new TypeError("Illegal invocation");
                    return inner[k];
                }, 0),
                enumerable: true,
                configurable: true,
            });
        }
        TextDecoder.prototype.decode = makeMethod("decode", function (input, options) {
            const inner = _tdInner.get(this);
            if (!inner) throw new TypeError("Illegal invocation");
            if (input === undefined) return inner.decode();
            if (ArrayBuffer.isView(input)) {
                const copy = new Uint8Array(input.byteLength);
                const view = new Uint8Array(input.buffer, input.byteOffset, input.byteLength);
                for (let i = 0; i < view.length; i++) copy[i] = view[i];
                return inner.decode(copy, options);
            }
            return inner.decode(input, options);
        }, 0);
        safeFunction(TextDecoder, "TextDecoder");
        globalThis.TextDecoder = TextDecoder;
    }

    // ============================================================================
    // 2. 基础原型链（EventTarget -> Node -> Element -> HTMLElement / Window / Document）
    // ============================================================================
    createConstructor("EventTarget", true, [], {
        addEventListener: function addEventListener() {},
        removeEventListener: function removeEventListener() {},
        dispatchEvent: function dispatchEvent() { return true; },
    });
    createConstructor("Event", false, [], {
        preventDefault: function preventDefault() {},
        stopPropagation: function stopPropagation() {},
        stopImmediatePropagation: function stopImmediatePropagation() {},
    });
    createConstructor("CustomEvent", false, [], {}, "Event");

    // 沙箱化 MessagePort / MessageChannel（保持 instanceof Object === true）
    createConstructor("MessagePort", true, [], {
        postMessage: function postMessage(msg) {
            if (this._peer) {
                const peer = this._peer;
                globalThis.setTimeout(() => {
                    if (typeof peer.onmessage === "function") peer.onmessage({ data: msg });
                }, 0);
            }
        },
        start: function start() {},
        close: function close() {},
    }, "EventTarget");
    function MessageChannel() {
        if (!(this instanceof MessageChannel)) throw new TypeError("Illegal constructor");
        const p1 = new MessagePort({ onmessage: null }, null, "yuan");
        const p2 = new MessagePort({ onmessage: null }, null, "yuan");
        p1._peer = p2;
        p2._peer = p1;
        this.port1 = p1;
        this.port2 = p2;
    }
    Object.defineProperty(MessageChannel.prototype, Symbol.toStringTag, { value: "MessageChannel", configurable: true });
    safeFunction(MessageChannel, "MessageChannel");
    globalThis.MessageChannel = MessageChannel;
    void _HostMessageChannel;

    createConstructor("Node", true, [], {
        appendChild: function appendChild(child) { return child; },
        removeChild: function removeChild(child) { return child; },
        insertBefore: function insertBefore(node) { return node; },
        cloneNode: function cloneNode() { return this; },
        contains: function contains() { return false; },
    }, "EventTarget");
    createConstructor("Element", true, [], {
        getAttribute: function getAttribute() { return null; },
        setAttribute: function setAttribute() {},
        removeAttribute: function removeAttribute() {},
        hasAttribute: function hasAttribute() { return false; },
        getElementsByTagName: function getElementsByTagName() { return new HTMLCollection({ length: 0 }, null, "yuan"); },
        querySelector: function querySelector() { return null; },
        querySelectorAll: function querySelectorAll() { return new NodeList({ length: 0 }, null, "yuan"); },
        getBoundingClientRect: function getBoundingClientRect() {
            return { top: 0, left: 0, bottom: 0, right: 0, width: 0, height: 0, x: 0, y: 0 };
        },
    }, "Node");
    createConstructor("HTMLElement", true, [], {}, "Element");
    createConstructor("HTMLScriptElement", true, [], {}, "HTMLElement");
    createConstructor("HTMLCanvasElement", true, [], {}, "HTMLElement");
    createConstructor("HTMLHeadElement", true, [], {}, "HTMLElement");
    createConstructor("HTMLBodyElement", true, [], {}, "HTMLElement");
    createConstructor("HTMLHtmlElement", true, [], {}, "HTMLElement");
    createConstructor("HTMLDivElement", true, [], {}, "HTMLElement");
    createConstructor("HTMLSpanElement", true, [], {}, "HTMLElement");
    createConstructor("HTMLInputElement", true, [], {}, "HTMLElement");
    createConstructor("HTMLFormElement", true, [], {}, "HTMLElement");
    createConstructor("HTMLStyleElement", true, [], {}, "HTMLElement");
    createConstructor("HTMLLinkElement", true, [], {}, "HTMLElement");
    createConstructor("HTMLImageElement", true, [], {}, "HTMLElement");
    createConstructor("HTMLIFrameElement", true, [], {}, "HTMLElement");

    // HTMLAnchorElement（完整 URL 解析，许多站用 createElement('a') 解析 hostname/pathname/search）
    const _anchorUrlMap = new WeakMap();
    function _getAnchorState(inst) {
        _checkBrand(HTMLAnchorElement.prototype, inst);
        let st = _anchorUrlMap.get(inst);
        if (!st) {
            st = { href: "", protocol: ":", host: "", hostname: "", port: "", pathname: "", search: "", hash: "", origin: "" };
            _anchorUrlMap.set(inst, st);
        }
        return st;
    }
    createConstructor("HTMLAnchorElement", true, [], {}, "HTMLElement");
    Object.defineProperty(HTMLAnchorElement.prototype, "href", {
        get: makeMethod("get href", function () { return _getAnchorState(this).href; }, 0),
        set: makeMethod("set href", function (v) {
            const st = _getAnchorState(this);
            const raw = String(v || "");
            try {
                const u = new globalThis.URL(raw, _locState.href);
                st.href = u.href;
                st.protocol = u.protocol;
                st.host = u.host;
                st.hostname = u.hostname;
                st.port = u.port;
                st.pathname = u.pathname;
                st.search = u.search;
                st.hash = u.hash;
                st.origin = u.origin;
            } catch (_) {
                st.href = raw;
            }
        }, 1),
        enumerable: true,
        configurable: true,
    });
    for (const field of ["protocol", "host", "hostname", "port", "pathname", "search", "hash", "origin"]) {
        Object.defineProperty(HTMLAnchorElement.prototype, field, {
            get: makeMethod("get " + field, function () { return _getAnchorState(this)[field]; }, 0),
            enumerable: true,
            configurable: true,
        });
    }
    HTMLAnchorElement.prototype.toString = makeMethod("toString", function () { return _getAnchorState(this).href; }, 0);

    createConstructor("HTMLMediaElement", true, [], {
        canPlayType: function canPlayType(type) {
            const t = String(type || "").toLowerCase();
            if (t.indexOf("audio/ogg") === 0 || t.indexOf("audio/wav") === 0 || t.indexOf("video/mp4") === 0 || t.indexOf("video/webm") === 0) return "probably";
            if (t.indexOf("audio/mpeg") === 0 || t.indexOf("audio/x-m4a") === 0 || t.indexOf("audio/aac") === 0 || t.indexOf("audio/mp3") === 0) return "maybe";
            return "";
        },
    }, "HTMLElement");
    createConstructor("HTMLVideoElement", true, [], {}, "HTMLMediaElement");
    createConstructor("HTMLAudioElement", true, [], {}, "HTMLMediaElement");

    createConstructor("HTMLCollection", true, [], {
        item: function item(i) { return this[i] || null; },
        namedItem: function namedItem() { return null; },
    });
    createConstructor("NodeList", true, [], {
        item: function item(i) { return this[i] || null; },
        forEach: function forEach(cb, thisArg) {
            for (let i = 0; i < (this.length || 0); i++) cb.call(thisArg, this[i], i, this);
        },
    });
    createConstructor("HTMLAllCollection", true, [], {
        item: function item(i) { return this[i] || null; },
        namedItem: function namedItem() { return null; },
    });
    Object.defineProperty(HTMLAllCollection.prototype, "length", {
        get: makeMethod("get length", function () { return 0; }, 0),
        enumerable: true,
        configurable: true,
    });

    createConstructor("Plugin", true, [], {
        item: function item(i) { return this[i] || null; },
        namedItem: function namedItem() { return null; },
    });
    createConstructor("PluginArray", true, [], {
        item: function item(i) { return this[i] || null; },
        namedItem: function namedItem(n) {
            for (let i = 0; i < this.length; i++) {
                if (this[i] && this[i].name === n) return this[i];
            }
            return null;
        },
        refresh: function refresh() {},
    });
    createConstructor("MimeType", true, [], {});
    createConstructor("MimeTypeArray", true, [], {
        item: function item(i) { return this[i] || null; },
        namedItem: function namedItem() { return null; },
    });
    createConstructor("TextMetrics", true, [], {});
    createConstructor("CanvasRenderingContext2D", true, [], {
        fillRect: function fillRect() {},
        clearRect: function clearRect() {},
        strokeRect: function strokeRect() {},
        fillText: function fillText() {},
        strokeText: function strokeText() {},
        beginPath: function beginPath() {},
        closePath: function closePath() {},
        moveTo: function moveTo() {},
        lineTo: function lineTo() {},
        arc: function arc() {},
        stroke: function stroke() {},
        fill: function fill() {},
        rect: function rect() {},
        clip: function clip() {},
        save: function save() {},
        restore: function restore() {},
        scale: function scale() {},
        translate: function translate() {},
        rotate: function rotate() {},
        drawImage: function drawImage() {},
        isPointInPath: function isPointInPath() { return false; },
        measureText: function measureText(t) {
            const w = String(t || "").length * 8.125;
            return new TextMetrics({
                width: w,
                actualBoundingBoxAscent: 8.6083984375,
                actualBoundingBoxDescent: 1.4013671875,
                actualBoundingBoxLeft: -1.8017578125,
                actualBoundingBoxRight: Math.max(0, w),
                fontBoundingBoxAscent: 10,
                fontBoundingBoxDescent: 2,
            }, null, "yuan");
        },
        getImageData: function getImageData(x, y, w, h) {
            const ww = Math.max(1, Number(w) || 1);
            const hh = Math.max(1, Number(h) || 1);
            return { width: ww, height: hh, data: new Uint8ClampedArray(ww * hh * 4) };
        },
    });

    // WebGL 基础指纹桩（支持 Chrome / Firefox 自洽参数及 __SESSION__ 覆写）
    const _webglState = {
        vendor: __SESS__.webgl_vendor || (_isFirefox ? "Mozilla" : "WebKit"),
        renderer: __SESS__.webgl_renderer || (_isFirefox ? "ANGLE (NVIDIA, NVIDIA GeForce GTX 980 Direct3D11 vs_5_0 ps_5_0), or similar" : "WebKit WebGL"),
        unmaskedVendor: __SESS__.webgl_unmasked_vendor || (_isFirefox ? "Google Inc. (NVIDIA)" : "Google Inc. (NVIDIA)"),
        unmaskedRenderer: __SESS__.webgl_unmasked_renderer || "ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0, D3D11)",
        version: "WebGL 1.0 (OpenGL ES 2.0 Chromium)",
        shadingVersion: "WebGL GLSL ES 1.0 (OpenGL ES GLSL ES 1.0 Chromium)",
        extensions: [
            "ANGLE_instanced_arrays", "EXT_blend_minmax", "EXT_color_buffer_half_float",
            "EXT_float_blend", "EXT_frag_depth", "EXT_shader_texture_lod",
            "EXT_texture_filter_anisotropic", "OES_element_index_uint",
            "OES_standard_derivatives", "OES_texture_float", "OES_texture_float_linear",
            "OES_texture_half_float", "OES_vertex_array_object", "WEBGL_color_buffer_float",
            "WEBGL_compressed_texture_s3tc", "WEBGL_debug_renderer_info", "WEBGL_debug_shaders",
            "WEBGL_depth_texture", "WEBGL_draw_buffers", "WEBGL_lose_context",
        ],
    };
    createConstructor("WebGLShader", true, [], {});
    createConstructor("WebGLProgram", true, [], {});
    createConstructor("WebGLBuffer", true, [], {});
    createConstructor("WebGLShaderPrecisionFormat", true, [], {});
    createConstructor("WEBGL_debug_renderer_info", true, [], {});
    const _webglMethods = {
        getExtension: function getExtension(name) {
            if (name === "WEBGL_debug_renderer_info") {
                return new WEBGL_debug_renderer_info({ UNMASKED_VENDOR_WEBGL: 37445, UNMASKED_RENDERER_WEBGL: 37446 }, null, "yuan");
            }
            if (_webglState.extensions.includes(String(name))) return {};
            return null;
        },
        getSupportedExtensions: function getSupportedExtensions() { return _webglState.extensions.slice(); },
        getParameter: function getParameter(pname) {
            switch (pname) {
                case 7936: return _webglState.vendor;
                case 7937: return _webglState.renderer;
                case 7938: return _webglState.version;
                case 35724: return _webglState.shadingVersion;
                case 37445: return _webglState.unmaskedVendor;
                case 37446: return _webglState.unmaskedRenderer;
                case 3379: return 16384; // MAX_TEXTURE_SIZE
                case 3386: return new Int32Array([32767, 32767]); // MAX_VIEWPORT_DIMS
                case 34076: return 16384; // MAX_CUBE_MAP_TEXTURE_SIZE
                case 35661: return 32; // MAX_COMBINED_TEXTURE_IMAGE_UNITS
                case 34921: return 16; // MAX_VERTEX_ATTRIBS
                case 36347: return 4096; // MAX_VERTEX_UNIFORM_VECTORS
                case 36348: return 30; // MAX_VARYING_VECTORS
                case 36349: return 1024; // MAX_FRAGMENT_UNIFORM_VECTORS
                case 3415: return 8; // STENCIL_BITS
                case 3414: return 24; // DEPTH_BITS
                default: return 0;
            }
        },
        getShaderPrecisionFormat: function getShaderPrecisionFormat() {
            return new WebGLShaderPrecisionFormat({ rangeMin: 127, rangeMax: 127, precision: 23 }, null, "yuan");
        },
        getContextAttributes: function getContextAttributes() {
            return { alpha: true, antialias: true, depth: true, premultipliedAlpha: true, preserveDrawingBuffer: false, stencil: false };
        },
        createShader: function createShader() { return new WebGLShader({}, null, "yuan"); },
        shaderSource: function shaderSource() {},
        compileShader: function compileShader() {},
        createProgram: function createProgram() { return new WebGLProgram({}, null, "yuan"); },
        attachShader: function attachShader() {},
        linkProgram: function linkProgram() {},
        useProgram: function useProgram() {},
        createBuffer: function createBuffer() { return new WebGLBuffer({}, null, "yuan"); },
        bindBuffer: function bindBuffer() {},
        bufferData: function bufferData() {},
        getAttribLocation: function getAttribLocation() { return 0; },
        getUniformLocation: function getUniformLocation() { return {}; },
        enableVertexAttribArray: function enableVertexAttribArray() {},
        vertexAttribPointer: function vertexAttribPointer() {},
        uniform2f: function uniform2f() {},
        clearColor: function clearColor() {},
        clear: function clear() {},
        drawArrays: function drawArrays() {},
        readPixels: function readPixels(x, y, w, h, f, t, pixels) {
            if (pixels && typeof pixels.length === "number") {
                for (let i = 0; i < pixels.length; i++) pixels[i] = (i * 37 + 128) & 255;
            }
        },
        viewport: function viewport() {},
    };
    createConstructor("WebGLRenderingContext", true, [], _webglMethods);
    createConstructor("WebGL2RenderingContext", true, [], _webglMethods);

    // AudioContext / OfflineAudioContext 基础指纹桩
    createConstructor("AudioNode", true, [], {
        connect: function connect(dest) { return dest; },
        disconnect: function disconnect() {},
    }, "EventTarget");
    createConstructor("AudioBuffer", true, [], {
        getChannelData: function getChannelData() {
            const arr = new Float32Array(4500);
            for (let i = 0; i < arr.length; i++) arr[i] = Math.sin(i * 0.1) * 0.0001;
            return arr;
        },
    });
    const _audioProtoMethods = {
        createOscillator: function createOscillator() {
            return new AudioNode({ type: "triangle", frequency: { value: 10000, setValueAtTime: makeMethod("setValueAtTime", () => {}) }, start: makeMethod("start", () => {}), stop: makeMethod("stop", () => {}) }, null, "yuan");
        },
        createDynamicsCompressor: function createDynamicsCompressor() {
            const p = (v) => ({ value: v, setValueAtTime: makeMethod("setValueAtTime", () => {}) });
            return new AudioNode({ threshold: p(-50), knee: p(40), ratio: p(12), reduction: 0, attack: p(0), release: p(0.25) }, null, "yuan");
        },
        createAnalyser: function createAnalyser() {
            return new AudioNode({ fftSize: 2048, frequencyBinCount: 1024, getFloatFrequencyData: makeMethod("getFloatFrequencyData", () => {}), getByteFrequencyData: makeMethod("getByteFrequencyData", () => {}) }, null, "yuan");
        },
        createGain: function createGain() {
            return new AudioNode({ gain: { value: 1, setValueAtTime: makeMethod("setValueAtTime", () => {}) } }, null, "yuan");
        },
        close: function close() { return Promise.resolve(); },
    };
    createConstructor("BaseAudioContext", true, [], _audioProtoMethods, "EventTarget");
    createConstructor("AudioContext", false, [], {}, "BaseAudioContext");
    createConstructor("OfflineAudioContext", false, [], {
        startRendering: function startRendering() {
            const buf = new AudioBuffer({ length: 4500, sampleRate: 44100, numberOfChannels: 1 }, null, "yuan");
            if (typeof this.oncomplete === "function") {
                const cb = this.oncomplete;
                globalThis.setTimeout(() => cb({ renderedBuffer: buf }), 0);
            }
            return Promise.resolve(buf);
        },
    }, "BaseAudioContext");
    // 覆写 AudioContext / OfflineAudioContext 构造以带默认 destination / sampleRate
    const _BaseAC = globalThis.AudioContext;
    const _BaseOAC = globalThis.OfflineAudioContext;
    function AudioContext() {
        return new _BaseAC({ state: "running", sampleRate: 44100, destination: new AudioNode({ maxChannelCount: 2 }, null, "yuan") }, null, "yuan");
    }
    AudioContext.prototype = _BaseAC.prototype;
    Object.defineProperty(AudioContext.prototype, "constructor", { value: AudioContext, writable: true, configurable: true });
    safeFunction(AudioContext, "AudioContext");
    globalThis.AudioContext = AudioContext;
    globalThis.webkitAudioContext = AudioContext;

    function OfflineAudioContext(channels, length, sampleRate) {
        return new _BaseOAC({
            state: "suspended",
            sampleRate: sampleRate || 44100,
            length: length || 4500,
            destination: new AudioNode({ maxChannelCount: channels || 1 }, null, "yuan"),
            oncomplete: null,
        }, null, "yuan");
    }
    OfflineAudioContext.prototype = _BaseOAC.prototype;
    Object.defineProperty(OfflineAudioContext.prototype, "constructor", { value: OfflineAudioContext, writable: true, configurable: true });
    safeFunction(OfflineAudioContext, "OfflineAudioContext");
    globalThis.OfflineAudioContext = OfflineAudioContext;
    globalThis.webkitOfflineAudioContext = OfflineAudioContext;

    createConstructor("WindowProperties", true, [], {}, "EventTarget");
    createConstructor("Window", true, [], {}, "WindowProperties");
    Object.setPrototypeOf(window, Window.prototype);

    createConstructor("Storage", true, [], {
        getItem: function getItem(key) {
            const k = String(key);
            return Object.prototype.hasOwnProperty.call(this, k) ? this[k] : null;
        },
        setItem: function setItem(key, value) {
            this[String(key)] = String(value);
        },
        removeItem: function removeItem(key) {
            delete this[String(key)];
        },
        clear: function clear() {
            for (const k of Object.keys(this)) {
                if (typeof this[k] !== "function") delete this[k];
            }
        },
        key: function key(index) {
            const keys = Object.keys(this).filter((k) => typeof this[k] !== "function");
            return index >= 0 && index < keys.length ? keys[index] : null;
        },
    });
    Object.defineProperty(Storage.prototype, "length", {
        get: makeMethod("get length", function () {
            _checkBrand(Storage.prototype, this);
            return Object.keys(this).filter((k) => typeof this[k] !== "function").length;
        }, 0),
        enumerable: false,
        configurable: true,
    });

    createConstructor("PermissionStatus", true, [], { state: "prompt", onchange: null }, "EventTarget");
    createConstructor("Permissions", true, [], {
        query: function query() {
            return Promise.resolve(new PermissionStatus({}, null, "yuan"));
        },
    });
    createConstructor("ServiceWorkerContainer", true, [], {
        register: function register() { return Promise.resolve({}); },
    }, "EventTarget");
    createConstructor("NetworkInformation", true, [], {}, "EventTarget");
    createConstructor("Navigator", true, [], {
        sendBeacon: function sendBeacon() { return true; },
        javaEnabled: function javaEnabled() { return false; },
    });
    createConstructor("Location", true, [], {});
    createConstructor("ScreenOrientation", true, [], {
        angle: 0,
        type: "landscape-primary",
    }, "EventTarget");
    createConstructor("Screen", true, [], {});
    createConstructor("History", true, [], {
        back: function back() {},
        forward: function forward() {},
        go: function go() {},
        pushState: function pushState() {},
        replaceState: function replaceState() {},
    });
    createConstructor("Performance", true, [], {
        now: function now() {
            return _hostPerformance && typeof _hostPerformance.now === "function" ? _hostPerformance.now() : Date.now();
        },
        getEntriesByType: function getEntriesByType() { return []; },
        getEntriesByName: function getEntriesByName() { return []; },
        mark: function mark() {},
        measure: function measure() {},
    }, "EventTarget");
    const _perfState = {
        timeOrigin: _hostPerformance && typeof _hostPerformance.timeOrigin === "number" ? _hostPerformance.timeOrigin : Date.now(),
        timing: { navigationStart: Date.now() - 1200 },
    };
    defineProtoGetters(Performance.prototype, _perfState);
    globalThis.performance = watch(new Performance({}, null, "yuan"), "window.performance");

    createConstructor("Crypto", true, [], {
        getRandomValues: function getRandomValues(typedArray) {
            if (!typedArray || typeof typedArray.byteLength !== "number") {
                throw new TypeError("Failed to execute 'getRandomValues' on 'Crypto': parameter 1 is not of type 'ArrayBufferView'.");
            }
            if (_hostCrypto && typeof _hostCrypto.getRandomValues === "function") {
                const hostBuf = new Uint8Array(typedArray.byteLength);
                _hostCrypto.getRandomValues(hostBuf);
                const view = new Uint8Array(typedArray.buffer, typedArray.byteOffset, typedArray.byteLength);
                for (let i = 0; i < hostBuf.length; i++) view[i] = hostBuf[i];
            } else {
                const view = new Uint8Array(typedArray.buffer, typedArray.byteOffset, typedArray.byteLength);
                for (let i = 0; i < view.length; i++) view[i] = Math.floor(Math.random() * 256);
            }
            return typedArray;
        },
        randomUUID: function randomUUID() {
            if (_hostCrypto && typeof _hostCrypto.randomUUID === "function") {
                return _hostCrypto.randomUUID();
            }
            return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
                const r = (Math.random() * 16) | 0;
                return (c === "x" ? r : (r & 0x3) | 0x8).toString(16);
            });
        },
    });
    defineProtoGetters(Crypto.prototype, {
        subtle: _hostCrypto && _hostCrypto.subtle ? _hostCrypto.subtle : {},
    });
    globalThis.crypto = watch(new Crypto({}, null, "yuan"), "window.crypto");

    // ============================================================================
    // 3. Canvas 2D/WebGL（原型方法 + WeakMap 私有状态）+ Document + Cookie + undetectable document.all
    // ============================================================================
    const _DEFAULT_CANVAS_PNG =
        "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAASwAAACWCAYAAABkW7XSAAACzUlEQVR4Xu3ZvY3UUBhA0W/bIIUiSAgIgA6gBWiAAgihACAjpQR+JAIS6AEIqQNZsker0cwir1ZCV5wjWTN+88ZydPWefTEAEReR+wQQLKDDCgvIECwgQ7CADMECMgQLyBAsIEOwgAzBAjIEC8jYE6zbM/N1Zm4dRq72dGbuz8yTmXk/M19m5s3hV4CdBAvIECwg4zrBWo7H69j2/4cz82H9/n1m7l6xJbw8d/FoZj4ezgDO2BusHzPzbA3Pt5l5NzOf1vHtWlucFsfB2ubemZmfl6655z6A/9SeUBw/dH+5fn4+WjEtXs3MrxPBWsZerCuwze+ZubcGDOCsmwjW2zNvD09tCa2wgGu7iWA9X+P0ej1fLFu+ByeCtWwlT821ugL+ak+wAP4pwQIyBAvIECwgQ7CADMECMgQLyBAsIEOwgAzBAjIEC8gQLCBDsIAMwQIyBAvIECwgQ7CADMECMgQLyBAsIEOwgAzBAjL+AFCQPJel/QFhAAAAAElFTkSuQmCC";

    const _canvasStateMap = new WeakMap();
    function _getCanvasState(inst) {
        _checkBrand(HTMLCanvasElement.prototype, inst);
        let st = _canvasStateMap.get(inst);
        if (!st) {
            st = {
                width: 300,
                height: 150,
                ctx2d: new CanvasRenderingContext2D({
                    canvas: inst,
                    fillStyle: "#000000",
                    strokeStyle: "#000000",
                    font: "10px sans-serif",
                    lineWidth: 1,
                    lineCap: "butt",
                    textBaseline: "alphabetic",
                    shadowOffsetX: 0,
                    shadowOffsetY: 0,
                    shadowBlur: 0,
                    shadowColor: "rgba(0, 0, 0, 0)",
                }, null, "yuan"),
                webgl: null,
                webgl2: null,
            };
            _canvasStateMap.set(inst, st);
        }
        return st;
    }

    Object.defineProperties(HTMLCanvasElement.prototype, {
        width: {
            get: makeMethod("get width", function () { return _getCanvasState(this).width; }, 0),
            set: makeMethod("set width", function (v) { _getCanvasState(this).width = Number(v) || 0; }, 1),
            enumerable: true,
            configurable: true,
        },
        height: {
            get: makeMethod("get height", function () { return _getCanvasState(this).height; }, 0),
            set: makeMethod("set height", function (v) { _getCanvasState(this).height = Number(v) || 0; }, 1),
            enumerable: true,
            configurable: true,
        },
        getContext: {
            value: makeMethod("getContext", function (type) {
                const st = _getCanvasState(this);
                const t = String(type || "").toLowerCase();
                if (t === "2d") return st.ctx2d;
                if (t === "webgl" || t === "experimental-webgl") {
                    if (!st.webgl) st.webgl = new WebGLRenderingContext({ canvas: this }, null, "yuan");
                    return st.webgl;
                }
                if (t === "webgl2") {
                    if (!st.webgl2) st.webgl2 = new WebGL2RenderingContext({ canvas: this }, null, "yuan");
                    return st.webgl2;
                }
                return null;
            }, 1),
            writable: true,
            enumerable: true,
            configurable: true,
        },
        toDataURL: {
            value: makeMethod("toDataURL", function () {
                _checkBrand(HTMLCanvasElement.prototype, this);
                return __SESS__.canvas_data_url || _DEFAULT_CANVAS_PNG;
            }, 0),
            writable: true,
            enumerable: true,
            configurable: true,
        },
    });

    function _createCanvas() {
        return watch(new HTMLCanvasElement({}, null, "yuan"), "document.createElement(canvas)");
    }

    createConstructor("Document", true, [], {
        createElement: function createElement(tagName) {
            const tag = String(tagName || "").toLowerCase();
            if (tag === "script") return watch(new HTMLScriptElement({ tagName: "SCRIPT", src: "", type: "", async: false, style: {} }, null, "yuan"), "document.createElement(script)");
            if (tag === "canvas") return _createCanvas();
            if (tag === "a") return watch(new HTMLAnchorElement({ tagName: "A", style: {} }, null, "yuan"), "document.createElement(a)");
            if (tag === "img") return watch(new HTMLImageElement({ tagName: "IMG", src: "", width: 0, height: 0, complete: true, style: {} }, null, "yuan"), "document.createElement(img)");
            if (tag === "iframe") return watch(new HTMLIFrameElement({ tagName: "IFRAME", src: "", contentWindow: window, contentDocument: window.document, style: {} }, null, "yuan"), "document.createElement(iframe)");
            if (tag === "input") return watch(new HTMLInputElement({ tagName: "INPUT", type: "text", value: "", style: {} }, null, "yuan"), "document.createElement(input)");
            if (tag === "form") return watch(new HTMLFormElement({ tagName: "FORM", action: "", method: "get", style: {} }, null, "yuan"), "document.createElement(form)");
            if (tag === "span") return watch(new HTMLSpanElement({ tagName: "SPAN", style: {} }, null, "yuan"), "document.createElement(span)");
            if (tag === "style") return watch(new HTMLStyleElement({ tagName: "STYLE", style: {} }, null, "yuan"), "document.createElement(style)");
            if (tag === "link") return watch(new HTMLLinkElement({ tagName: "LINK", href: "", rel: "", style: {} }, null, "yuan"), "document.createElement(link)");
            if (tag === "video") return watch(new HTMLVideoElement({ tagName: "VIDEO", style: {} }, null, "yuan"), "document.createElement(video)");
            if (tag === "audio") return watch(new HTMLAudioElement({ tagName: "AUDIO", style: {} }, null, "yuan"), "document.createElement(audio)");
            return watch(new HTMLDivElement({ tagName: tag.toUpperCase(), style: {} }, null, "yuan"), `document.createElement(${tag})`);
        },
        createEvent: function createEvent() {
            return { initEvent: makeMethod("initEvent", function () {}, 1) };
        },
        getElementsByTagName: function getElementsByTagName(tagName) {
            const tag = String(tagName || "").toLowerCase();
            if (tag === "head") return watch(new HTMLCollection({ 0: _docState.head, length: 1 }, null, "yuan"), "HTMLCollection(head)");
            if (tag === "body") return watch(new HTMLCollection({ 0: _docState.body, length: 1 }, null, "yuan"), "HTMLCollection(body)");
            return watch(new HTMLCollection({ length: 0 }, null, "yuan"), `HTMLCollection(${tag})`);
        },
        getElementById: function getElementById() { return null; },
        hasFocus: function hasFocus() { return true; },
        querySelector: function querySelector() { return null; },
        querySelectorAll: function querySelectorAll() { return watch(new NodeList({ length: 0 }, null, "yuan"), "NodeList"); },
    }, "Node");
    createConstructor("HTMLDocument", true, [], {}, "Document");

    const _COOKIE_DIRECTIVES = new Set(["expires", "max-age", "path", "domain", "samesite", "secure", "httponly", "priority", "partitioned"]);
    const _cookieStore = Object.create(null);
    function _parseCookiePairs(cookieStr, singleMode) {
        const out = [];
        const parts = String(cookieStr || "").split(";");
        if (singleMode) {
            let mainPair = null;
            let shouldDelete = false;
            for (let i = 0; i < parts.length; i++) {
                const part = parts[i].trim();
                if (!part) continue;
                const eq = part.indexOf("=");
                if (eq === -1) continue;
                const k = part.slice(0, eq).trim();
                const v = part.slice(eq + 1).trim();
                if (!k) continue;
                if (mainPair === null) {
                    mainPair = [k, v];
                } else {
                    const low = k.toLowerCase();
                    if (low === "max-age") {
                        const sec = Number(v);
                        if (!Number.isNaN(sec) && sec <= 0) shouldDelete = true;
                    } else if (low === "expires") {
                        const ts = Date.parse(v);
                        if (!Number.isNaN(ts) && ts <= Date.now()) shouldDelete = true;
                    }
                }
            }
            if (mainPair) out.push([mainPair[0], mainPair[1], shouldDelete]);
            return out;
        }
        for (let i = 0; i < parts.length; i++) {
            const part = parts[i].trim();
            const eq = part.indexOf("=");
            if (!part || eq === -1) continue;
            const k = part.slice(0, eq).trim();
            const v = part.slice(eq + 1).trim();
            if (!k || _COOKIE_DIRECTIVES.has(k.toLowerCase())) continue;
            out.push([k, v, false]);
        }
        return out;
    }

    let _docAll;
    if (typeof __MAKE_UNDETECTABLE__ === "function") {
        _docAll = __MAKE_UNDETECTABLE__();
        Object.setPrototypeOf(_docAll, HTMLAllCollection.prototype);
    } else {
        _docAll = new HTMLAllCollection({}, null, "yuan");
    }

    const _rawDocumentElement = watch(new HTMLHtmlElement({ tagName: "HTML", style: {} }, null, "yuan"), "document.documentElement");
    const _rawHead = watch(new HTMLHeadElement({ tagName: "HEAD", childElementCount: 12 }, null, "yuan"), "document.head");
    const _rawBody = watch(new HTMLBodyElement({ tagName: "BODY", childElementCount: 8, style: {} }, null, "yuan"), "document.body");
    const _docState = {
        documentElement: _rawDocumentElement,
        head: _rawHead,
        body: _rawBody,
        referrer: "",
        domain: "example.com",
        URL: "https://example.com/",
        documentURI: "https://example.com/",
        readyState: "complete",
        visibilityState: "visible",
        hidden: false,
        title: "",
        characterSet: "UTF-8",
        charset: "UTF-8",
        compatMode: "CSS1Compat",
        currentScript: null,
        activeElement: _rawBody,
        location: null,
    };

    defineProtoGetters(Document.prototype, _docState, ["title", "domain"]);
    Object.defineProperty(Document.prototype, "all", {
        get: makeMethod("get all", function () {
            _checkBrand(Document.prototype, this);
            return _docAll;
        }, 0),
        enumerable: true,
        configurable: true,
    });
    Object.defineProperty(Document.prototype, "cookie", {
        get: makeMethod("get cookie", function () {
            _checkBrand(Document.prototype, this);
            return Object.keys(_cookieStore).map((k) => `${k}=${_cookieStore[k]}`).join("; ");
        }, 0),
        set: makeMethod("set cookie", function (val) {
            _checkBrand(Document.prototype, this);
            for (const [k, v, shouldDelete] of _parseCookiePairs(val, true)) {
                if (shouldDelete) {
                    delete _cookieStore[k];
                } else {
                    _cookieStore[k] = v;
                }
            }
        }, 1),
        enumerable: true,
        configurable: true,
    });

    const _rawDocument = new HTMLDocument({}, null, "yuan");
    window.document = watch(_rawDocument, "window.document");

    // ============================================================================
    // 4. Navigator（原型 getter + Illegal invocation + Chrome/Firefox 自洽双画像）
    // ============================================================================
    const _plugins = new PluginArray({
        0: new Plugin({ name: "PDF Viewer", filename: "internal-pdf-viewer", description: "Portable Document Format", length: 2 }, null, "yuan"),
        1: new Plugin({ name: "Chrome PDF Viewer", filename: "internal-pdf-viewer", description: "Portable Document Format", length: 2 }, null, "yuan"),
        2: new Plugin({ name: "Chromium PDF Viewer", filename: "internal-pdf-viewer", description: "Portable Document Format", length: 2 }, null, "yuan"),
        3: new Plugin({ name: "Microsoft Edge PDF Viewer", filename: "internal-pdf-viewer", description: "Portable Document Format", length: 2 }, null, "yuan"),
        4: new Plugin({ name: "WebKit built-in PDF", filename: "internal-pdf-viewer", description: "Portable Document Format", length: 2 }, null, "yuan"),
        length: 5,
    }, null, "yuan");
    const _mimeTypes = new MimeTypeArray({
        0: new MimeType({ type: "application/pdf", suffixes: "pdf", description: "Portable Document Format" }, null, "yuan"),
        1: new MimeType({ type: "text/pdf", suffixes: "pdf", description: "Portable Document Format" }, null, "yuan"),
        length: 2,
    }, null, "yuan");

    const _chromeMajor = (_uaInit.match(/Chrome\/(\d+)/) || [])[1] || "134";
    const _navState = {
        userAgent: _uaInit,
        appName: "Netscape",
        appCodeName: "Mozilla",
        appVersion: _isFirefox ? "5.0 (Windows)" : _uaInit.replace(/^Mozilla\//, ""),
        platform: "Win32",
        product: "Gecko",
        productSub: _isFirefox ? "20100101" : "20030107",
        vendor: _isFirefox ? "" : "Google Inc.",
        vendorSub: "",
        language: __SESS__.language || "zh-CN",
        languages: Object.freeze(__SESS__.languages || ["zh-CN", "zh"]),
        webdriver: false,
        cookieEnabled: true,
        onLine: true,
        doNotTrack: _isFirefox ? "unspecified" : null,
        hardwareConcurrency: Number(__SESS__.hardware_concurrency) || 12,
        maxTouchPoints: Number(__SESS__.max_touch_points) || 0,
        pdfViewerEnabled: true,
        plugins: _plugins,
        mimeTypes: _mimeTypes,
        permissions: new Permissions({}, null, "yuan"),
        serviceWorker: new ServiceWorkerContainer({}, null, "yuan"),
        connection: new NetworkInformation({ effectiveType: "4g", rtt: 50, downlink: 10, saveData: false }, null, "yuan"),
    };
    if (_isFirefox) {
        _navState.oscpu = "Windows NT 10.0; Win64; x64";
        _navState.buildID = "20181001000000";
    } else {
        _navState.deviceMemory = Number(__SESS__.device_memory) || 8;
        _navState.userAgentData = {
            brands: [
                { brand: "Chromium", version: _chromeMajor },
                { brand: "Not:A-Brand", version: "24" },
                { brand: "Google Chrome", version: _chromeMajor },
            ],
            mobile: false,
            platform: "Windows",
            getHighEntropyValues: makeMethod("getHighEntropyValues", function () {
                return Promise.resolve({
                    architecture: "x86",
                    bitness: "64",
                    mobile: false,
                    model: "",
                    platform: "Windows",
                    platformVersion: "15.0.0",
                    uaFullVersion: `${_chromeMajor}.0.0.0`,
                });
            }, 1),
        };
    }

    defineProtoGetters(Navigator.prototype, _navState);
    const _rawNavigator = new Navigator({}, null, "yuan");
    Object.defineProperty(globalThis, "navigator", {
        value: watch(_rawNavigator, "window.navigator"),
        writable: true,
        enumerable: true,
        configurable: true,
    });
    Object.defineProperty(globalThis, "clientInformation", {
        value: globalThis.navigator,
        writable: true,
        enumerable: true,
        configurable: true,
    });

    // ============================================================================
    // 5. Location / Screen / History / XMLHttpRequest / Fetch / Storage / 常用 Web API
    // ============================================================================
    const _locState = {
        href: "https://example.com/",
        protocol: "https:",
        host: "example.com",
        hostname: "example.com",
        port: "",
        pathname: "/",
        search: "",
        hash: "",
        origin: "https://example.com",
    };
    function _applyLocation(urlStr) {
        const s = String(urlStr || "");
        _locState.href = s;
        try {
            const u = new globalThis.URL(s);
            _locState.protocol = u.protocol;
            _locState.host = u.host;
            _locState.hostname = u.hostname;
            _locState.port = u.port || "";
            _locState.pathname = u.pathname;
            _locState.search = u.search;
            _locState.hash = u.hash;
            _locState.origin = u.origin;
        } catch (e) {}
    }
    defineProtoGetters(Location.prototype, _locState);
    Object.defineProperty(Location.prototype, "href", {
        get: makeMethod("get href", function () {
            _checkBrand(Location.prototype, this);
            return _locState.href;
        }, 0),
        set: makeMethod("set href", function (v) {
            _checkBrand(Location.prototype, this);
            _applyLocation(v);
        }, 1),
        enumerable: true,
        configurable: true,
    });
    Location.prototype.toString = makeMethod("toString", function () {
        _checkBrand(Location.prototype, this);
        return _locState.href;
    }, 0);
    Location.prototype.valueOf = makeMethod("valueOf", function () { return this; }, 0);
    Location.prototype.assign = makeMethod("assign", function (u) { _applyLocation(u); }, 1);
    Location.prototype.replace = makeMethod("replace", function (u) { _applyLocation(u); }, 1);
    Location.prototype.reload = makeMethod("reload", function () {}, 0);

    const _rawLocation = new Location({}, null, "yuan");
    window.location = watch(_rawLocation, "window.location");
    _docState.location = window.location;

    const _screenW = Number(__SESS__.screen_width) || 1920;
    const _screenH = Number(__SESS__.screen_height) || 1080;
    const _screenState = {
        width: _screenW,
        height: _screenH,
        availWidth: Number(__SESS__.avail_width) || _screenW,
        availHeight: Number(__SESS__.avail_height) || (_screenH - 48),
        colorDepth: 24,
        pixelDepth: 24,
        orientation: new ScreenOrientation({}, null, "yuan"),
    };
    defineProtoGetters(Screen.prototype, _screenState);
    window.screen = watch(new Screen({}, null, "yuan"), "window.screen");

    window.history = watch(new History({ length: 4 }, null, "yuan"), "window.history");

    createConstructor("XMLHttpRequestEventTarget", true, [], {}, "EventTarget");
    createConstructor("XMLHttpRequest", false, [], {
        open: function open(method, url) {
            this._method = method;
            this._url = url;
            this.readyState = 1;
        },
        setRequestHeader: function setRequestHeader(k, v) {
            if (!this._headers) this._headers = {};
            this._headers[k] = v;
        },
        send: function send() {
            this.readyState = 4;
            this.status = 200;
            this.responseText = "{}";
            this.response = "{}";
        },
        getAllResponseHeaders: function getAllResponseHeaders() { return ""; },
        getResponseHeader: function getResponseHeader() { return null; },
        abort: function abort() { this.readyState = 0; },
    }, "XMLHttpRequestEventTarget");

    const _BaseXHR = globalThis.XMLHttpRequest;
    const XMLHttpRequestCtor = function XMLHttpRequest() {
        return new _BaseXHR({
            readyState: 0,
            status: 0,
            statusText: "",
            responseText: "",
            response: "",
            responseType: "",
            timeout: 0,
            withCredentials: false,
            onreadystatechange: null,
            onload: null,
            onerror: null,
            _headers: {},
        }, null, "yuan");
    };
    XMLHttpRequestCtor.prototype = _BaseXHR.prototype;
    Object.defineProperty(XMLHttpRequestCtor.prototype, "constructor", {
        value: XMLHttpRequestCtor,
        writable: true,
        enumerable: false,
        configurable: true,
    });
    XMLHttpRequestCtor.UNSENT = 0;
    XMLHttpRequestCtor.OPENED = 1;
    XMLHttpRequestCtor.HEADERS_RECEIVED = 2;
    XMLHttpRequestCtor.LOADING = 3;
    XMLHttpRequestCtor.DONE = 4;
    safeFunction(XMLHttpRequestCtor, "XMLHttpRequest");
    window.XMLHttpRequest = XMLHttpRequestCtor;

    // Fetch 基础桩（原生方法无 .prototype，业务需网络桥接时在 env_patch.js 覆写）
    window.fetch = makeMethod("fetch", function () {
        return Promise.resolve({
            ok: true,
            status: 200,
            statusText: "OK",
            headers: { get: makeMethod("get", () => null, 1) },
            text: makeMethod("text", () => Promise.resolve("{}"), 0),
            json: makeMethod("json", () => Promise.resolve({}), 0),
            arrayBuffer: makeMethod("arrayBuffer", () => Promise.resolve(new ArrayBuffer(0)), 0),
        });
    }, 1);

    createConstructor("MutationObserver", false, [], {
        observe: function observe() {},
        disconnect: function disconnect() {},
        takeRecords: function takeRecords() { return []; },
    });

    window.getComputedStyle = makeMethod("getComputedStyle", function () {
        return { getPropertyValue: makeMethod("getPropertyValue", function () { return ""; }, 1) };
    }, 1);
    window.matchMedia = makeMethod("matchMedia", function (query) {
        return {
            matches: false,
            media: String(query || ""),
            onchange: null,
            addListener: makeMethod("addListener", function () {}, 1),
            removeListener: makeMethod("removeListener", function () {}, 1),
            addEventListener: makeMethod("addEventListener", function () {}, 2),
            removeEventListener: makeMethod("removeEventListener", function () {}, 2),
        };
    }, 1);
    window.requestAnimationFrame = makeMethod("requestAnimationFrame", function (cb) {
        return globalThis.setTimeout(() => { if (typeof cb === "function") cb(window.performance.now()); }, 16);
    }, 1);
    window.cancelAnimationFrame = makeMethod("cancelAnimationFrame", function (id) {
        globalThis.clearTimeout(id);
    }, 1);

    window.innerWidth = Number(__SESS__.inner_width) || _screenW;
    window.innerHeight = Number(__SESS__.inner_height) || (_screenH - 143);
    window.outerWidth = Number(__SESS__.outer_width) || _screenW;
    window.outerHeight = Number(__SESS__.outer_height) || (_screenH - 41);
    window.screenLeft = 0;
    window.screenTop = 0;
    window.screenX = 0;
    window.screenY = 0;
    window.devicePixelRatio = Number(__SESS__.device_pixel_ratio) || (_isFirefox ? 1 : 1.25);
    if (!_isFirefox) {
        window.chrome = {
            runtime: {},
            loadTimes: makeMethod("loadTimes", () => ({}), 0),
            csi: makeMethod("csi", () => ({}), 0),
        };
    }
    window.self = window;
    window.top = window;
    window.parent = window;
    window.frames = window;

    window.localStorage = watch(new Storage({}, null, "yuan"), "window.localStorage");
    window.sessionStorage = watch(new Storage({}, null, "yuan"), "window.sessionStorage");

    // ============================================================================
    // 6. 动态注入 __SESSION__（由 runner_vm.js 或业务脚本传入）
    // ============================================================================
    const _RESERVED_STORAGE_KEYS = new Set(["getItem", "setItem", "removeItem", "clear", "key", "length"]);
    if (__SESS__) {
        const httpOnlySet = new Set(__SESS__.http_only_cookies || []);
        if (__SESS__.cookie_str) {
            for (const k of Object.keys(_cookieStore)) delete _cookieStore[k];
            for (const [k, v] of _parseCookiePairs(__SESS__.cookie_str, false)) {
                if (!httpOnlySet.has(k)) _cookieStore[k] = v;
            }
        }
        if (__SESS__.local_storage && typeof __SESS__.local_storage === "object") {
            window.localStorage.clear();
            for (const [k, v] of Object.entries(__SESS__.local_storage)) {
                if (!_RESERVED_STORAGE_KEYS.has(k)) window.localStorage[k] = String(v);
            }
        }
        if (__SESS__.session_storage && typeof __SESS__.session_storage === "object") {
            window.sessionStorage.clear();
            for (const [k, v] of Object.entries(__SESS__.session_storage)) {
                if (!_RESERVED_STORAGE_KEYS.has(k)) window.sessionStorage[k] = String(v);
            }
        }
        if (__SESS__.user_agent) {
            _navState.userAgent = __SESS__.user_agent;
            _navState.appVersion = _isFirefox ? "5.0 (Windows)" : __SESS__.user_agent.replace(/^Mozilla\//, "");
        }
        if (__SESS__.page_url) {
            _applyLocation(__SESS__.page_url);
            _docState.URL = __SESS__.page_url;
            _docState.documentURI = __SESS__.page_url;
            try {
                _docState.domain = new globalThis.URL(__SESS__.page_url).hostname;
            } catch (e) {}
        }
        if (__SESS__.referrer) _docState.referrer = __SESS__.referrer;
    }

    if (typeof __MAKE_UNDETECTABLE__ !== "undefined") {
        delete globalThis.__MAKE_UNDETECTABLE__;
    }

    // 仅当 runner_vm.js 明确声明后续有 env_patch.js 时，通过不可枚举符号向补丁层传递基座工具（加载完补丁后立即删除）
    if (typeof __TRACE_ENV_HAS_PATCH__ !== "undefined" && __TRACE_ENV_HAS_PATCH__) {
        Object.defineProperty(globalThis, "__TRACE_ENV_API__", {
            value: {
                createConstructor,
                defineProtoGetters,
                safeFunction,
                makeMethod,
                watch,
                profile: _profile,
                state: {
                    nav: _navState,
                    doc: _docState,
                    loc: _locState,
                    screen: _screenState,
                    webgl: _webglState,
                    cookies: _cookieStore,
                    session: __SESS__,
                },
            },
            writable: true,
            enumerable: false,
            configurable: true,
        });
    }

    // ============================================================================
    // 7. 站方定制补环境扩展区（建议单站点补丁写在案例的 env_patch.js 中）
    // ============================================================================
})();
