/* LumiNoxe Frontend Plugin Runtime & Plugin Manager (schema v2)
 * Decouples all LumiNoxe enhancements from moonlight-web's core streaming engine.
 */
(function () {
  "use strict";
  if (window.LumiNoxePlugins && window.LumiNoxePlugins.__v === 2) return;

  var PREFS_KEY = "lp_plugins_enabled_v1";
  var SEEN_SIGS_KEY = "lp_plugin_seen_sigs_v1";

  function detectLang() {
    try {
      var ck = (document.cookie.match(/(?:^|;\s*)lp_lang=([^;]+)/) || [null, ""])[1];
      var ml = "";
      try {
        var cfg = JSON.parse(localStorage.getItem("mlSettings") || "null");
        if (cfg && cfg.language) ml = cfg.language;
      } catch (_e) {}
      var raw = decodeURIComponent(ck || ml || navigator.language || "en").toLowerCase().replace("_", "-");
      if (raw.indexOf("zh-tw") === 0 || raw.indexOf("zh-hk") === 0 || raw.indexOf("hant") !== -1) return "zh-TW";
      if (raw.indexOf("zh") === 0) return "zh-CN";
      if (raw.indexOf("ja") === 0) return "ja";
    } catch (_e2) {}
    return "en";
  }

  var LANG = detectLang();
  var PATH = location.pathname || "";
  var NM = PATH.match(/^\/n\/([^/]+)/);
  var NODE_ID = NM ? decodeURIComponent(NM[1]) : "";
  var IS_STREAM = /\/stream\.html$/i.test(PATH);
  var IS_INDEX = !IS_STREAM && (/^\/n\/[^/]+\/?(?:index\.html)?$/i.test(PATH) || /^\/(?:index\.html)?$/i.test(PATH));
  var IS_LAN = /^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.|127\.|localhost$|\[?::1\]?$)/i.test(location.hostname || "");
  var IS_ANDROID = /Android/i.test(navigator.userAgent || "") ||
    Boolean(navigator.userAgentData && navigator.userAgentData.platform === "Android");
  var IS_TOUCH = (navigator.maxTouchPoints > 0) ||
    Boolean(window.matchMedia && window.matchMedia("(pointer: coarse)").matches);

  var UI_TEXT = {
    "zh-CN": {
      title: "🧩 前端插件管理",
      sub: "Moonlight Web 仅保留核心串流能力，其余前端功能均可独立开关",
      sb_btn: "🧩 插件管理",
      top_btn: "插件",
      core_tag: "核心常驻",
      scope_all: "全局",
      scope_stream: "串流页",
      scope_index: "选单页",
      reload_hint: "部分插件变更将在刷新页面后完全生效",
      reload_btn: "立即刷新",
      close: "关闭",
      on: "已启用",
      off: "已停用",
      other_page: "在另一页面生效",
      esc_hold_open: "按住 Esc 唤出侧边栏",
      esc_tip: "长按 Esc 可唤出侧边栏",
      sb_fs: "全屏",
      sb_stats: "性能浮窗",
      sb_exit: "退出串流",
      sb_mouseMode: "鼠标模式",
      sb_touchMode: "触控模式",
      opt_relative: "相对模式",
      opt_follow: "跟随模式",
      opt_localCursor: "本地光标",
      opt_pointAndDrag: "点击拖动",
      opt_touch: "直接触控",
    },
    "zh-TW": {
      title: "🧩 前端外掛管理",
      sub: "Moonlight Web 僅保留核心串流能力，其餘前端功能皆可獨立開關",
      sb_btn: "🧩 外掛管理",
      top_btn: "外掛",
      core_tag: "核心常駐",
      scope_all: "全域",
      scope_stream: "串流頁",
      scope_index: "選單頁",
      reload_hint: "部分外掛變更將在重新整理頁面後完全生效",
      reload_btn: "立即重新整理",
      close: "關閉",
      on: "已啟用",
      off: "已停用",
      other_page: "於另一頁面生效",
      esc_hold_open: "按住 Esc 喚出側邊欄",
      esc_tip: "長按 Esc 可喚出側邊欄",
      sb_fs: "全螢幕",
      sb_stats: "效能浮窗",
      sb_exit: "退出串流",
      sb_mouseMode: "滑鼠模式",
      sb_touchMode: "觸控模式",
      opt_relative: "相對模式",
      opt_follow: "跟隨模式",
      opt_localCursor: "本地游標",
      opt_pointAndDrag: "點擊拖曳",
      opt_touch: "直接觸控",
    },
    en: {
      title: "🧩 Frontend Plugins",
      sub: "Moonlight Web handles core streaming; all enhancements are modular plugins",
      sb_btn: "🧩 Plugins",
      top_btn: "Plugins",
      core_tag: "Core",
      scope_all: "Global",
      scope_stream: "Stream",
      scope_index: "Pre-Stream",
      reload_hint: "Some plugin changes take full effect after reloading",
      reload_btn: "Reload",
      close: "Close",
      on: "ON",
      off: "OFF",
      other_page: "Active on other page",
      esc_hold_open: "Hold Esc to open sidebar",
      esc_tip: "Hold Esc to open sidebar",
      sb_fs: "Fullscreen",
      sb_stats: "Stats HUD",
      sb_exit: "Exit Stream",
      sb_mouseMode: "Mouse Mode",
      sb_touchMode: "Touch Mode",
      opt_relative: "Relative",
      opt_follow: "Follow",
      opt_localCursor: "Local Cursor",
      opt_pointAndDrag: "Point & Drag",
      opt_touch: "Direct Touch",
    },
    ja: {
      title: "🧩 フロントエンドプラグイン",
      sub: "Moonlight Web は基本配信のみ担当し、拡張機能はすべてプラグイン化されています",
      sb_btn: "🧩 プラグイン",
      top_btn: "プラグイン",
      core_tag: "コア常駐",
      scope_all: "全体",
      scope_stream: "配信画面",
      scope_index: "選択画面",
      reload_hint: "一部の変更はページ再読み込み後に反映されます",
      reload_btn: "再読み込み",
      close: "閉じる",
      on: "有効",
      off: "無効",
      other_page: "別画面で有効",
      esc_hold_open: "Esc長押しでサイドバーを開く",
      esc_tip: "Esc長押しでサイドバーを開く",
      sb_fs: "全画面",
      sb_stats: "性能HUD",
      sb_exit: "配信終了",
      sb_mouseMode: "マウスモード",
      sb_touchMode: "タッチモード",
      opt_relative: "相対モード",
      opt_follow: "追従モード",
      opt_localCursor: "ローカルカーソル",
      opt_pointAndDrag: "タップ＆ドラッグ",
      opt_touch: "ダイレクトタッチ",
    },
  };
  var T = UI_TEXT[LANG] || UI_TEXT.en;

  function loadPrefs() {
    try {
      var raw = JSON.parse(localStorage.getItem(PREFS_KEY) || "{}");
      return raw && typeof raw === "object" ? raw : {};
    } catch (_e) {
      return {};
    }
  }
  function savePrefs(prefs) {
    try {
      localStorage.setItem(PREFS_KEY, JSON.stringify(prefs));
    } catch (_e) {}
  }

  var prefs = loadPrefs();
  var plugins = new Map();
  var activeSet = new Set();
  var listeners = new Map();
  var popups = new Map(); // id -> { el, close }
  var sidebarButtons = new Map(); // id -> spec
  var needsReload = false;
  var lastUiCursorOpen = null;

  function loadSeenSigs() {
    try {
      var raw = JSON.parse(localStorage.getItem(SEEN_SIGS_KEY) || "{}");
      return raw && typeof raw === "object" ? raw : {};
    } catch (_e) { return {}; }
  }
  function saveSeenSigs(map) {
    try { localStorage.setItem(SEEN_SIGS_KEY, JSON.stringify(map)); } catch (_e) {}
  }

  var seenSigs = loadSeenSigs();
  var manifestMap = {};
  (function indexManifest() {
    try {
      var list = Array.isArray(window.__LP_PLUGIN_MANIFEST__) ? window.__LP_PLUGIN_MANIFEST__ : [];
      for (var i = 0; i < list.length; i++) {
        var m = list[i];
        if (m && m.id) manifestMap[m.id] = Object.assign({}, m);
      }
    } catch (_e) {}
  })();

  function getPluginSig(id) {
    try {
      var m = manifestMap[id];
      if (m && m.sig) return String(m.sig);
      var def = plugins ? plugins.get(id) : null;
      if (def && def.rev) return String(def.rev);
      return window.__LP_OVERLAY_REV__ ? ("r" + window.__LP_OVERLAY_REV__) : "";
    } catch (_e) {
      return "";
    }
  }

  function isPluginUpdated(id) {
    var sig = getPluginSig(id);
    if (!sig) return false;
    var prev = seenSigs[id];
    return Boolean(prev && prev !== sig);
  }

  function hasAnyUpdatedPlugin() {
    var keys = Object.keys(manifestMap);
    for (var i = 0; i < keys.length; i++) {
      if (isPluginUpdated(keys[i])) return true;
    }
    return false;
  }

  function markAllSigsSeen() {
    try {
      var changed = false;
      var keys = Object.keys(manifestMap);
      for (var i = 0; i < keys.length; i++) {
        var id = keys[i];
        var sig = getPluginSig(id);
        if (sig && seenSigs[id] !== sig) {
          seenSigs[id] = sig;
          changed = true;
        }
      }
      if (changed) saveSeenSigs(seenSigs);
      var tb = document.getElementById("lp-plugin-topbar-btn");
      if (tb) {
        var revSuffix = window.__LP_OVERLAY_REV__ ? (" · r" + window.__LP_OVERLAY_REV__) : "";
        tb.textContent = "🧩 " + T.top_btn + revSuffix + (hasAnyUpdatedPlugin() ? " ●" : "");
      }
    } catch (_e) {}
  }

  function initSeenBaselineIfEmpty() {
    try {
      var keys = Object.keys(manifestMap);
      if (keys.length === 0) return;
      var hasRealSigs = false;
      for (var i = 0; i < keys.length; i++) {
        if (manifestMap[keys[i]] && manifestMap[keys[i]].sig) {
          hasRealSigs = true;
          break;
        }
      }
      if (Object.keys(seenSigs).length === 0 && hasRealSigs) {
        markAllSigsSeen();
      }
    } catch (_e) {}
  }
  initSeenBaselineIfEmpty();

  // Compatibility fallback: older schema=2 client builds (e.g. r61 exe) patch HTML
  // without inline `sig` fields, while `./lp-overlay/manifest.json` ALWAYS carries
  // full per-module sha256 digests. Hydrate from manifest.json when needed!
  (function hydrateSigsFromManifestJson() {
    try {
      var keys = Object.keys(manifestMap);
      var needsFetch = keys.length === 0;
      if (!needsFetch) {
        for (var i = 0; i < keys.length; i++) {
          if (!manifestMap[keys[i]] || !manifestMap[keys[i]].sig) {
            needsFetch = true;
            break;
          }
        }
      }
      if (!needsFetch || typeof fetch !== "function") return;
      var revQ = window.__LP_OVERLAY_REV__ ? ("?v=" + encodeURIComponent(window.__LP_OVERLAY_REV__)) : "";
      fetch("./lp-overlay/manifest.json" + revQ, { cache: "no-store", credentials: "same-origin" })
        .then(function (r) { return r && r.ok ? r.json() : null; })
        .then(function (data) {
          if (!data || !Array.isArray(data.modules)) return;
          var updatedAny = false;
          for (var j = 0; j < data.modules.length; j++) {
            var mod = data.modules[j];
            if (!mod || !mod.id) continue;
            var sha = String(mod.sha256 || "");
            var sig = sha ? sha.slice(0, 4) : "";
            var cur = manifestMap[mod.id] || { id: mod.id, file: mod.file || (mod.id + ".js"), scope: mod.scope || "stream", core: Boolean(mod.core) };
            if (sig && cur.sig !== sig) {
              cur.sig = sig;
              updatedAny = true;
            }
            if (mod.size && !cur.size) cur.size = Number(mod.size) || 0;
            manifestMap[mod.id] = cur;
          }
          initSeenBaselineIfEmpty();
          if (updatedAny) {
            applySidebarButtons();
            if (mgrOpen) renderManager();
            var tb = document.getElementById("lp-plugin-topbar-btn");
            if (tb) {
              var revSuffix = window.__LP_OVERLAY_REV__ ? (" · r" + window.__LP_OVERLAY_REV__) : "";
              tb.textContent = "🧩 " + T.top_btn + revSuffix + (hasAnyUpdatedPlugin() ? " ●" : "");
            }
          }
        })
        .catch(function () {});
    } catch (_e) {}
  })();

  function pickText(val) {
    if (typeof val === "string") return val;
    if (val && typeof val === "object") {
      return val[LANG] || val["zh-CN"] || val.en || "";
    }
    return "";
  }

  function emit(ev, data) {
    var arr = listeners.get(ev);
    if (!arr) return;
    for (var i = 0; i < arr.length; i++) {
      try { arr[i](data); } catch (_e) {}
    }
  }
  function on(ev, fn) {
    if (typeof fn !== "function") return;
    if (!listeners.has(ev)) listeners.set(ev, []);
    var arr = listeners.get(ev);
    if (arr.indexOf(fn) === -1) arr.push(fn);
  }
  function off(ev, fn) {
    var arr = listeners.get(ev);
    if (!arr) return;
    var idx = arr.indexOf(fn);
    if (idx >= 0) arr.splice(idx, 1);
  }

  function isEnabled(id, defaultEnabled) {
    var def = plugins.get(id);
    if (def && def.core) return true;
    if (Object.prototype.hasOwnProperty.call(prefs, id)) {
      return Boolean(prefs[id]);
    }
    if (typeof defaultEnabled === "boolean") return defaultEnabled;
    if (def && typeof def.defaultEnabled === "boolean") return def.defaultEnabled;
    return true;
  }

  function getSafeTopOverlayOffset() {
    try {
      var hud = document.getElementById("lp-stats-hud");
      if (hud && hud.isConnected) {
        var cs = getComputedStyle(hud);
        if (cs.display !== "none" && cs.visibility !== "hidden" && parseFloat(cs.opacity || "1") > 0.05) {
          var r = hud.getBoundingClientRect();
          if (r && r.height > 4 && r.bottom > 0) {
            return Math.max(14, Math.round(r.bottom + 10));
          }
        }
      }
    } catch (_e) {}
    return 14;
  }

  function syncTopToastOffset() {
    try {
      var topPx = getSafeTopOverlayOffset() + "px";
      var ct = document.getElementById("lp-core-toast");
      if (ct && ct.style.top !== topPx) ct.style.top = topPx;
      var tt = document.getElementById("lp-tc-toast");
      if (tt && tt.style.top !== topPx) tt.style.top = topPx;
      var ep = document.getElementById("lp-esc-hold-pill");
      if (ep) {
        var escTop = Math.max(46, getSafeTopOverlayOffset()) + "px";
        if (ep.style.top !== escTop) ep.style.top = escTop;
      }
    } catch (_e) {}
  }

  function toast(msg, opts) {
    try {
      var durationMs = 2600;
      if (typeof opts === "number" && opts > 0) {
        durationMs = opts;
      } else if (opts && typeof opts === "object" && Number(opts.durationMs) > 0) {
        durationMs = Number(opts.durationMs);
      }
      var initTop = getSafeTopOverlayOffset();
      var el = document.getElementById("lp-core-toast");
      if (!el && document.body) {
        el = document.createElement("div");
        el.id = "lp-core-toast";
        el.style.cssText =
          "position:fixed;top:" + initTop + "px;left:50%;transform:translateX(-50%);z-index:99990;" +
          "max-width:min(92vw,680px);padding:8px 16px;border-radius:999px;" +
          "background:rgba(15,23,42,0.92);color:#f8fafc;border:1px solid rgba(96,165,250,0.48);" +
          "font-size:12.5px;font-weight:600;line-height:1.35;text-align:center;pointer-events:none;" +
          "box-shadow:0 8px 24px rgba(0,0,0,0.48);backdrop-filter:blur(8px);" +
          "transition:opacity 0.7s ease, top 0.2s ease;opacity:0;";
        document.body.appendChild(el);
      }
      if (!el) return;
      el.style.top = initTop + "px";
      el.textContent = String(msg || "");
      el.classList.add("open");
      el.style.opacity = "1";
      clearTimeout(el.__lpTimer);
      el.__lpTimer = setTimeout(function () {
        el.classList.remove("open");
        el.style.opacity = "0";
      }, durationMs);
    } catch (_e) {}
  }

  function isSidebarOpen() {
    var sr = document.getElementById("sidebar-root");
    return Boolean(sr && sr.classList.contains("sidebar-show"));
  }

  function exitAnyPointerLock() {
    try {
      if (document.pointerLockElement && typeof document.exitPointerLock === "function") {
        document.exitPointerLock();
      }
    } catch (_e1) {}
    try {
      if (window.top && window.top !== window && window.top.document && window.top.document.pointerLockElement && typeof window.top.document.exitPointerLock === "function") {
        window.top.document.exitPointerLock();
      }
    } catch (_e2) {}
  }

  function openMoonlightSidebar() {
    try {
      closeAllPopups();
      exitAnyPointerLock();
      var sr = document.getElementById("sidebar-root");
      if (sr && sr.style.visibility === "hidden") sr.style.visibility = "visible";
      var sbBtn = document.getElementById("sidebar-button");
      if (!isSidebarOpen() && sbBtn) {
        sbBtn.click();
      }
      syncUiCursor();
      syncSidebarAnchorToStream();
      // Guard against async requestPointerLock / stream.js checkFullyImmersed races in fullscreen Game Mode
      setTimeout(function () {
        if (isSidebarOpen()) {
          exitAnyPointerLock();
          var sr2 = document.getElementById("sidebar-root");
          if (sr2 && sr2.style.visibility === "hidden") sr2.style.visibility = "visible";
          syncUiCursor();
        }
      }, 60);
    } catch (_e) {}
  }

  function closeMoonlightSidebar() {
    try {
      var sbBtn = document.getElementById("sidebar-button");
      if (isSidebarOpen() && sbBtn) {
        sbBtn.click();
      }
      syncUiCursor();
      syncSidebarAnchorToStream();
    } catch (_e) {}
  }

  function toggleMoonlightSidebar() {
    if (isSidebarOpen()) closeMoonlightSidebar();
    else openMoonlightSidebar();
  }

  // ==================== Long-Press ESC to Open Sidebar ====================
  // Desktop streaming UX:
  //  - Short tap Esc (< 550ms): passes normal Esc through to the remote PC/game.
  //  - Hold Esc (>= 550ms): opens the sidebar cleanly (exits Pointer Lock, restores
  //    local cursor, triggers BEFORE Chrome's ~1.2s exit-fullscreen hold, and does NOT
  //    send a stray Esc to the remote game).
  //  - When a local popup/modal or the sidebar itself is already open: Esc closes it.
  function setupEscLongPressSidebar() {
    if (!IS_STREAM) return;
    var HOLD_MS = 550;
    var REPEAT_HOLD_MS = 260;
    var PILL_DELAY_MS = 140;

    var escHolding = false;
    var escTriggered = false;
    var holdTimer = null;
    var pillTimer = null;
    var pillEl = null;
    var barEl = null;

    function ensureEscPill() {
      if (pillEl) return;
      if (!document.getElementById("lp-esc-hold-style")) {
        var st = document.createElement("style");
        st.id = "lp-esc-hold-style";
        st.textContent =
          "#lp-esc-hold-pill{position:fixed;top:46px;left:50%;transform:translateX(-50%) scale(0.96);z-index:10070;" +
          "display:flex;flex-direction:column;align-items:center;gap:6px;padding:8px 16px 9px;border-radius:12px;" +
          "background:rgba(15,23,42,0.92);border:1px solid rgba(96,165,250,0.55);color:#f1f5f9;" +
          "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','Microsoft YaHei',sans-serif;" +
          "font-size:12.5px;font-weight:700;pointer-events:none;opacity:0;transition:opacity .12s,transform .12s;" +
          "box-shadow:0 10px 28px rgba(0,0,0,0.52);backdrop-filter:blur(8px);white-space:nowrap;}" +
          "#lp-esc-hold-pill.show{opacity:1;transform:translateX(-50%) scale(1);}" +
          "#lp-esc-hold-track{width:140px;height:4px;border-radius:999px;background:rgba(148,163,184,0.25);overflow:hidden;}" +
          "#lp-esc-hold-bar{width:0%;height:100%;border-radius:999px;background:linear-gradient(90deg,#38bdf8,#34d399);transform-origin:left center;}";
        (document.head || document.documentElement).appendChild(st);
      }
      pillEl = document.createElement("div");
      pillEl.id = "lp-esc-hold-pill";
      var lbl = document.createElement("div");
      lbl.textContent = "⌨️ " + T.esc_hold_open;
      var track = document.createElement("div");
      track.id = "lp-esc-hold-track";
      barEl = document.createElement("div");
      barEl.id = "lp-esc-hold-bar";
      track.appendChild(barEl);
      pillEl.appendChild(lbl);
      pillEl.appendChild(track);
      (document.body || document.documentElement).appendChild(pillEl);
    }

    function showEscPill(remainingMs) {
      try {
        ensureEscPill();
        barEl.style.transition = "none";
        barEl.style.width = "0%";
        pillEl.classList.add("show");
        void barEl.offsetWidth;
        barEl.style.transition = "width " + Math.max(80, remainingMs) + "ms linear";
        barEl.style.width = "100%";
      } catch (_e) {}
    }

    function hideEscPill() {
      if (!pillEl) return;
      pillEl.classList.remove("show");
      if (barEl) {
        barEl.style.transition = "none";
        barEl.style.width = "0%";
      }
    }

    function clearTimers() {
      if (holdTimer) { clearTimeout(holdTimer); holdTimer = null; }
      if (pillTimer) { clearTimeout(pillTimer); pillTimer = null; }
      hideEscPill();
    }

    function isLocalOverlayEditable(el) {
      if (!el || typeof el.closest !== "function") return false;
      if (el.id === "input" || el.classList.contains("hiddeninput")) return false;
      var tag = (el.tagName || "").toUpperCase();
      var editable = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
      if (!editable) return false;
      return Boolean(el.closest("#lp-tc-drawer,#lp-tc-menu,#lp-gyro-panel,#lp-afk-menu,#lp-mode-menu,#lp-plugin-mgr,#sidebar-root,#modal-overlay"));
    }

    function hasLocalPopupOpen() {
      if (mgrOpen) return true;
      var found = false;
      popups.forEach(function (item) {
        if (found) return;
        if (item.el && item.el.isConnected && item.el.classList && item.el.classList.contains("open")) {
          found = true;
        }
      });
      if (found) return true;
      return Boolean(document.querySelector("#lp-tc-menu.open,#lp-afk-menu.open,#lp-mode-menu.open,#lp-gyro-panel.open,#lp-vkbd.open,#lp-tc-drawer.open,#lp-gp-pop.open,#lp-bg-card.open,#lp-plugin-mgr.open"));
    }

    function replayShortEscape() {
      try {
        var kd = new KeyboardEvent("keydown", { key: "Escape", code: "Escape", keyCode: 27, which: 27, bubbles: true, cancelable: true });
        var ku = new KeyboardEvent("keyup", { key: "Escape", code: "Escape", keyCode: 27, which: 27, bubbles: true, cancelable: true });
        try { kd.__lpEscReplay = true; ku.__lpEscReplay = true; } catch (_p) {}
        var br = window.__LP_STREAM_BRIDGE__;
        if (br && br.input && typeof br.input.onKeyDown === "function" && typeof br.input.onKeyUp === "function") {
          br.input.onKeyDown(kd);
          setTimeout(function () {
            try { br.input.onKeyUp(ku); } catch (_e2) {}
          }, 35);
          return;
        }
        var target = document.getElementById("input") || window;
        target.dispatchEvent(kd);
        setTimeout(function () {
          try { target.dispatchEvent(ku); } catch (_e3) {}
        }, 35);
      } catch (_e) {}
    }

    function beginHold(totalMs, showPillImmediately) {
      clearTimers();
      escHolding = true;
      escTriggered = false;
      if (showPillImmediately) {
        showEscPill(totalMs);
      } else {
        pillTimer = setTimeout(function () {
          pillTimer = null;
          if (escHolding) showEscPill(Math.max(100, totalMs - PILL_DELAY_MS));
        }, PILL_DELAY_MS);
      }
      holdTimer = setTimeout(function () {
        holdTimer = null;
        if (!escHolding) return;
        escHolding = false;
        escTriggered = true;
        hideEscPill();
        openMoonlightSidebar();
      }, totalMs);
    }

    window.addEventListener("keydown", function (e) {
      if (!e || e.__lpEscReplay) return;
      if (e.code !== "Escape" && e.key !== "Escape") return;
      if (e.ctrlKey || e.altKey || e.metaKey || e.shiftKey) return;
      if (isLocalOverlayEditable(e.target)) return;

      // 1. If Plugin Manager or any secondary LumiNoxe popup is open, Esc closes it immediately
      if (mgrOpen) {
        e.preventDefault();
        e.stopImmediatePropagation();
        if (!e.repeat) {
          clearTimers();
          escHolding = false;
          escTriggered = true;
          closeManager();
        }
        return;
      }
      if (hasLocalPopupOpen()) {
        e.preventDefault();
        e.stopImmediatePropagation();
        if (!e.repeat) {
          clearTimers();
          escHolding = false;
          escTriggered = true;
          closeAllPopups();
        }
        return;
      }

      // 2. If sidebar is already open, Esc closes it (unless this is still the same hold that opened it)
      if (isSidebarOpen()) {
        e.preventDefault();
        e.stopImmediatePropagation();
        if (!e.repeat && !escTriggered) {
          clearTimers();
          escHolding = false;
          escTriggered = true;
          closeMoonlightSidebar();
        }
        return;
      }

      // 3. Sidebar is closed: distinguish short tap (<550ms -> remote Esc) vs long hold (>=550ms -> open sidebar)
      e.preventDefault();
      e.stopImmediatePropagation();
      if (escTriggered) return;
      if (!e.repeat) {
        beginHold(HOLD_MS, false);
      } else if (!escHolding) {
        // Fallback when browser consumed initial Esc keydown to exit windowed Pointer Lock
        beginHold(REPEAT_HOLD_MS, true);
      }
    }, true);

    window.addEventListener("keyup", function (e) {
      if (!e || e.__lpEscReplay) return;
      if (e.code !== "Escape" && e.key !== "Escape") return;

      if (escTriggered) {
        e.preventDefault();
        e.stopImmediatePropagation();
        clearTimers();
        escTriggered = false;
        escHolding = false;
        return;
      }
      if (escHolding) {
        e.preventDefault();
        e.stopImmediatePropagation();
        clearTimers();
        escHolding = false;
        replayShortEscape();
      }
    }, true);

    window.addEventListener("blur", function () {
      clearTimers();
      escHolding = false;
      escTriggered = false;
    });
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState !== "visible") {
        clearTimers();
        escHolding = false;
        escTriggered = false;
      }
    });
  }

  // ==================== Unified UI Cursor Visibility Engine ====================
  // Guarantees local mouse cursor is ALWAYS visible across the entire viewport whenever
  // the sidebar, ANY secondary menu, modal, drawer, virtual keyboard, or plugin popup is open.
  var KNOWN_POPUP_SELECTOR =
    "#lp-tc-menu.open,#lp-tc-backdrop.open,#lp-afk-menu.open,#lp-mode-menu.open," +
    "#lp-gyro-panel.open,#lp-gyro-backdrop.open,#lp-vkbd.open,#lp-tc-editbar.open," +
    "#lp-tc-drawer.open,#lp-gp-pop.open,#lp-gp-backdrop.open,#lp-bg-card.open," +
    "#lp-plugin-mgr.open,#lp-plugin-backdrop.open,#lp-self-stream-block,#lp-stream-gate-overlay.open,#lp-kicked-overlay.open,[data-lp-popup='1'].open";

  function isAnyUiOverlayOpen() {
    if (!document.body) return false;
    var sr = document.getElementById("sidebar-root");
    if (sr && sr.classList.contains("sidebar-show")) return true;
    var mo = document.getElementById("modal-overlay");
    if (mo && !mo.classList.contains("modal-disabled")) return true;
    if (document.body.classList.contains("lp-edit-mode")) return true;
    if (document.querySelector(KNOWN_POPUP_SELECTOR)) return true;
    var found = false;
    popups.forEach(function (item) {
      if (found) return;
      var el = item.el;
      if (el && el.isConnected && el.classList && el.classList.contains("open")) {
        found = true;
      }
    });
    return found;
  }

  function syncUiCursor() {
    if (!document.body) return false;
    var open = isAnyUiOverlayOpen();
    if (open) {
      // Never allow Pointer Lock to remain active while sidebar or any UI popup is open
      // (prevents clicks on sidebar buttons from passing through to #input / remote game!)
      exitAnyPointerLock();
    }
    if (open !== lastUiCursorOpen) {
      lastUiCursorOpen = open;
      document.body.classList.toggle("lp-ui-cursor-open", open);
      emit("cursor:uiState", { uiOpen: open });
    }
    return open;
  }

  function registerPopup(id, el, closeFn) {
    if (!id) return;
    if (el && el.setAttribute) {
      el.setAttribute("data-lp-popup", "1");
    }
    popups.set(id, { el: el || null, close: typeof closeFn === "function" ? closeFn : null });
    syncUiCursor();
  }

  function closeAllPopups(exceptId) {
    popups.forEach(function (item, pid) {
      if (exceptId && pid === exceptId) return;
      if (item.close) {
        try { item.close(); } catch (_e) {}
      } else if (item.el && item.el.classList) {
        item.el.classList.remove("open");
      }
    });
    emit("popup:closeAll", { exceptId: exceptId || "" });
    syncUiCursor();
  }

  function attachMiniSig(btn, pluginId) {
    if (!btn || !pluginId) return;
    var sig = getPluginSig(pluginId);
    if (!sig) return;
    var updated = isPluginUpdated(pluginId);
    var tag = btn.querySelector(".lp-btn-sig");
    var txt = (updated ? "↑" : "#") + sig;
    if (!tag) {
      btn.style.position = "relative";
      tag = document.createElement("span");
      tag.className = "lp-btn-sig";
      tag.textContent = txt;
      btn.appendChild(tag);
    } else if (tag.textContent !== txt) {
      tag.textContent = txt;
    }
    tag.classList.toggle("updated", updated);
    var m = manifestMap[pluginId];
    var kb = m && m.size ? (" · " + (m.size / 1024).toFixed(1) + "KB") : "";
    var tip = pluginId + " #" + sig + kb + (window.__LP_OVERLAY_REV__ ? (" (r" + window.__LP_OVERLAY_REV__ + ")") : "");
    if (btn.title !== tip) btn.title = tip;
  }

  function ensureMiniSigStyle() {
    if (document.getElementById("lp-mini-sig-style")) return;
    var st = document.createElement("style");
    st.id = "lp-mini-sig-style";
    st.textContent =
      /* Unified LumiNoxe compact sidebar shell (always active regardless of optional plugins) */
      "#sidebar-root .sidebar-content{padding:8px !important;border-radius:10px !important;max-width:236px !important;}" +
      "#sidebar-root .sidebar-stream-buttons{display:grid !important;grid-template-columns:1fr 1fr !important;gap:5px !important;margin-bottom:6px !important;}" +
      "#sidebar-root .sidebar-stream button{font-size:12px !important;font-weight:600 !important;padding:6px 8px !important;margin:0 !important;" +
      "min-height:30px !important;border-radius:7px !important;border-width:1px !important;box-shadow:none !important;line-height:1.2 !important;white-space:nowrap !important;transform:none !important;}" +
      "#sidebar-root .sidebar-stream button:hover{transform:none !important;box-shadow:none !important;}" +
      "#sidebar-root .sidebar-stream label{font-size:11px !important;margin:4px 0 2px !important;display:block !important;color:#cbd5e1 !important;}" +
      "#sidebar-root .sidebar-stream select,#sidebar-root .sidebar-stream .select-polyfill-display{font-size:12px !important;padding:4px 7px !important;margin:0 0 4px !important;max-width:none !important;width:100% !important;box-sizing:border-box !important;border-radius:6px !important;border-width:1px !important;}" +
      "#sidebar-root button[data-lp-legacy-hidden='1']{display:none !important;}" +
      "#sidebar-root button[data-lp-native-exit='1']{grid-column:1 / -1 !important;" +
      "border-color:rgba(248,113,113,0.55) !important;background:rgba(127,29,29,0.38) !important;color:#fecaca !important;}" +
      "#sidebar-root button[data-lp-native-exit='1']:hover{border-color:rgba(248,113,113,0.88) !important;background:rgba(153,27,27,0.55) !important;}" +
      ".lp-btn-sig{position:absolute;right:3px;bottom:1px;font-size:8px;line-height:1;font-weight:700;" +
      "font-family:ui-monospace,Consolas,monospace;color:rgba(148,163,184,0.72);pointer-events:none;letter-spacing:-0.2px;}" +
      ".lp-btn-sig.updated{color:#6ee7b7;}";
    (document.head || document.documentElement).appendChild(st);
  }

  // Permanently hide obsolete upstream Moonlight Web buttons (Send Keycode / native Keyboard / Lock Mouse)
  // and keep the refactored LumiNoxe sidebar shell + version header consistent even if optional plugins are off.
  function normalizeNativeSidebarShell() {
    var sb = document.getElementById("sidebar-parent");
    if (!sb) return;
    var btns = sb.querySelectorAll("button");
    for (var i = 0; i < btns.length; i++) {
      var b = btns[i];
      if (b.dataset.lpCustom) continue;
      if (b.dataset.lpCoreNorm === "1") continue;
      var txt = (b.innerText || b.textContent || "").trim().toLowerCase();
      if (
        txt.indexOf("keycode") !== -1 || txt.indexOf("按键码") !== -1 || txt.indexOf("按鍵碼") !== -1 ||
        txt.indexOf("キーコード") !== -1 || txt.indexOf("código de tecla") !== -1 || txt.indexOf("code clé") !== -1 || txt.indexOf("키코드") !== -1
      ) {
        b.dataset.lpCoreNorm = "1";
        b.dataset.lpLegacyHidden = "1";
        b.style.display = "none";
      } else if (
        txt === "keyboard" || txt === "键盘" || txt === "鍵盤" || txt === "teclado" ||
        txt === "clavier" || txt === "키보드" || txt === "キーボード" ||
        txt.indexOf("keyboard") !== -1 || txt.indexOf("键盘") !== -1 || txt.indexOf("鍵盤") !== -1
      ) {
        b.dataset.lpCoreNorm = "1";
        b.dataset.lpNativeIme = "1";
        b.dataset.lpLegacyHidden = "1";
        b.style.display = "none";
      } else if (
        txt.indexOf("lock mouse") !== -1 || txt.indexOf("锁定鼠标") !== -1 || txt.indexOf("鎖定滑鼠") !== -1 ||
        txt.indexOf("bloquear") !== -1 || txt.indexOf("verrouiller") !== -1 || txt.indexOf("마우스 잠금") !== -1 || txt.indexOf("マウス固定") !== -1
      ) {
        b.dataset.lpCoreNorm = "1";
        b.dataset.lpNativeLockMouse = "1";
        b.dataset.lpLegacyHidden = "1";
        b.style.display = "none";
      } else if (
        txt.indexOf("fullscreen") !== -1 || txt.indexOf("全屏") !== -1 || txt.indexOf("全螢幕") !== -1 ||
        txt.indexOf("pantalla completa") !== -1 || txt.indexOf("plein écran") !== -1 || txt.indexOf("전체 화면") !== -1 || txt.indexOf("全画面") !== -1
      ) {
        b.dataset.lpCoreNorm = "1";
        b.dataset.lpNativeFs = "1";
        if (b.textContent !== T.sb_fs) b.textContent = T.sb_fs;
      } else if (
        txt === "stats" || txt.indexOf("统计") !== -1 || txt.indexOf("統計") !== -1 ||
        txt.indexOf("estadísticas") !== -1 || txt.indexOf("statistiques") !== -1 || txt.indexOf("통계") !== -1 || txt.indexOf("性能浮窗") !== -1 || txt.indexOf("效能浮窗") !== -1
      ) {
        b.dataset.lpCoreNorm = "1";
        b.dataset.lpNativeStats = "1";
        if (b.textContent !== T.sb_stats) b.textContent = T.sb_stats;
      } else if (
        txt === "exit" || txt.indexOf("退出") !== -1 || txt.indexOf("salir") !== -1 ||
        txt.indexOf("quitter") !== -1 || txt.indexOf("종료") !== -1 || txt.indexOf("終了") !== -1
      ) {
        b.dataset.lpCoreNorm = "1";
        b.dataset.lpNativeExit = "1";
        if (b.textContent !== T.sb_exit) b.textContent = T.sb_exit;
      }
    }

    var optLabels = {
      relative: T.opt_relative,
      mouseRelative: T.opt_relative,
      follow: T.opt_follow,
      localCursor: T.opt_localCursor,
      pointAndDrag: T.opt_pointAndDrag,
      touch: T.opt_touch,
    };
    sb.querySelectorAll("label").forEach(function (lbl) {
      if (lbl.dataset.lpCoreNorm === "1") return;
      var forId = lbl.getAttribute("for") || "";
      var ltxt = (lbl.textContent || "").trim().toLowerCase();
      if (forId === "mouseMode" || ltxt.indexOf("mouse mode") !== -1 || ltxt.indexOf("鼠标模式") !== -1 || ltxt.indexOf("滑鼠模式") !== -1) {
        lbl.dataset.lpCoreNorm = "1";
        if (lbl.textContent !== T.sb_mouseMode) lbl.textContent = T.sb_mouseMode;
      } else if (forId === "touchMode" || ltxt.indexOf("touch mode") !== -1 || ltxt.indexOf("触摸模式") !== -1 || ltxt.indexOf("觸控模式") !== -1) {
        lbl.dataset.lpCoreNorm = "1";
        if (lbl.textContent !== T.sb_touchMode) lbl.textContent = T.sb_touchMode;
      }
    });
    sb.querySelectorAll("select option").forEach(function (opt) {
      if (opt.dataset.lpCoreNorm === "1") return;
      var mapped = optLabels[opt.value];
      if (mapped) {
        opt.dataset.lpCoreNorm = "1";
        if (opt.textContent !== mapped) opt.textContent = mapped;
      }
    });
    sb.querySelectorAll(".select-polyfill-list p, .select-polyfill-display").forEach(function (el) {
      var val = el.value;
      if (val && optLabels[val] && el.textContent !== optLabels[val]) {
        el.textContent = optLabels[val];
      } else if (el.classList.contains("select-polyfill-display")) {
        var low = (el.textContent || "").trim().toLowerCase();
        var byText = {
          relative: T.opt_relative, "相对模式": T.opt_relative, "相對模式": T.opt_relative,
          follow: T.opt_follow, "跟随模式": T.opt_follow, "跟隨模式": T.opt_follow,
          "local cursor": T.opt_localCursor, "本地光标": T.opt_localCursor, "本地游標": T.opt_localCursor,
          "point and drag": T.opt_pointAndDrag, "点击拖动": T.opt_pointAndDrag, "點擊拖曳": T.opt_pointAndDrag,
          touch: T.opt_touch, "触摸": T.opt_touch, "直接触控": T.opt_touch, "直接觸控": T.opt_touch,
        };
        if (byText[low] && el.textContent !== byText[low]) el.textContent = byText[low];
      }
    });

    // Always render LumiNoxe version header at the top of the sidebar
    var ver = window.__LP_CLIENT_VERSION__ || "";
    var rev = window.__LP_OVERLAY_REV__ ? (" · r" + window.__LP_OVERLAY_REV__) : "";
    if (ver) {
      var verTxt = "LumiNoxe v" + ver + rev;
      var vf = sb.querySelector("#lp-sb-ver");
      var host = sb.querySelector(".sidebar-stream") || sb;
      if (!vf) {
        vf = document.createElement("div");
        vf.id = "lp-sb-ver";
        vf.style.cssText =
          "margin:0 0 6px;padding:0 0 5px;border-bottom:1px solid rgba(148,163,184,0.22);" +
          "font-size:11px;color:#94a3b8;text-align:center;font-family:ui-monospace,Consolas,monospace;user-select:none;";
        vf.textContent = verTxt;
        host.insertBefore(vf, host.firstChild);
      } else if (vf.textContent !== verTxt) {
        vf.textContent = verTxt;
      }
    }
  }

  // ==================== Unified Sidebar Button Registry ====================
  function applySidebarButtons() {
    var container = document.querySelector("#sidebar-parent .sidebar-stream-buttons, .sidebar-stream .sidebar-stream-buttons");
    if (!container) return;
    ensureMiniSigStyle();
    normalizeNativeSidebarShell();
    var specs = Array.from(sidebarButtons.values()).sort(function (a, b) {
      return (a.order || 100) - (b.order || 100);
    });
    for (var i = 0; i < specs.length; i++) {
      var spec = specs[i];
      var existing = container.querySelector('[data-lp-plugin-btn="' + spec.id + '"]');
      if (spec.visible === false) {
        if (existing && existing.parentNode) existing.parentNode.removeChild(existing);
        continue;
      }
      var btn = existing;
      if (!btn) {
        btn = document.createElement("button");
        btn.type = "button";
        btn.dataset.lpPluginBtn = spec.id;
        btn.dataset.lpCustom = "1";
        if (spec.dataAttr) btn.setAttribute(spec.dataAttr, "1");
        btn.addEventListener("click", (function (s, b) {
          return function (e) {
            e.preventDefault();
            e.stopPropagation();
            if (typeof s.onClick === "function") s.onClick(e, b);
            syncUiCursor();
          };
        })(spec, btn));
        // Insert before Exit button if present so Exit always stays at the bottom-right
        var exitBtn = null;
        var allBtns = container.querySelectorAll("button");
        for (var j = 0; j < allBtns.length; j++) {
          var t = (allBtns[j].textContent || "").trim().toLowerCase();
          if (t === "exit" || t.indexOf("退出") !== -1 || t.indexOf("終了") !== -1 || t.indexOf("salir") !== -1) {
            exitBtn = allBtns[j];
            break;
          }
        }
        if (spec.insertBeforeSelector) {
          var anchor = container.querySelector(spec.insertBeforeSelector);
          if (anchor && anchor.parentNode === container) {
            container.insertBefore(btn, anchor);
          } else if (exitBtn && exitBtn.parentNode === container) {
            container.insertBefore(btn, exitBtn);
          } else {
            container.appendChild(btn);
          }
        } else if (exitBtn && exitBtn.parentNode === container) {
          container.insertBefore(btn, exitBtn);
        } else {
          container.appendChild(btn);
        }
      }
      if (typeof spec.render === "function") {
        try { spec.render(btn); } catch (_e) {}
      } else if (spec.label) {
        var lbl = pickText(spec.label);
        var curLbl = btn.firstChild && btn.firstChild.nodeType === 3 ? btn.firstChild.nodeValue : "";
        if (curLbl !== lbl) {
          if (btn.firstChild && btn.firstChild.nodeType === 3) btn.firstChild.nodeValue = lbl;
          else btn.insertBefore(document.createTextNode(lbl), btn.firstChild);
        }
      }
      attachMiniSig(btn, spec.pluginId || (spec.id === "plugin_mgr" ? "plugin_core" : spec.id));
    }
    // Also attach subtle micro-serials onto touch_controls & gyro sidebar buttons
    var extraMap = [
      ["[data-lp-open-btn='1']", "touch_controls"],
      ["[data-lp-vkbd-btn='1']", "touch_controls"],
      ["[data-lp-afk-btn='1']", "touch_controls"],
      ["[data-lp-mode-btn='1']", "touch_controls"],
      ["[data-lp-gyro-btn='1']", "gyro_motion"],
    ];
    for (var k = 0; k < extraMap.length; k++) {
      var eb = container.querySelector(extraMap[k][0]);
      if (eb) attachMiniSig(eb, extraMap[k][1]);
    }
    // Deterministic button ordering grouped by function category & importance:
    //  Row 1 (Core play & display):   Game Mode (10) | Fullscreen (20)
    //  Row 2 (Telemetry & transport): Stats HUD (30) | Mode Switch (40)
    //  Row 3 (Mouse & keyboard):      Hide Cursor (50) | Virtual Keyboard (60)
    //  Row 4 (Touch & motion):        Touch Keys (70) | Gyro Motion (80)
    //  Row 5 (Utility & plugins):     AFK Mode (90) | Plugin Manager (100)
    //  Row 6 (Session end, full-row): Exit Stream (999)
    var SIDEBAR_PRIORITY = {
      game_mode: 10,
      native_fs: 20,
      native_stats: 30,
      tc_mode: 40,
      cursor_hide: 50,
      tc_vkbd: 60,
      tc_vkeys: 70,
      gyro_motion: 80,
      tc_afk: 90,
      plugin_mgr: 100,
      native_exit: 999,
    };
    function getBtnSortPriority(btnEl) {
      if (btnEl.dataset.lpLegacyHidden === "1") return -1;
      if (btnEl.dataset.lpNativeExit === "1") return SIDEBAR_PRIORITY.native_exit;
      if (btnEl.dataset.lpNativeFs === "1") return SIDEBAR_PRIORITY.native_fs;
      if (btnEl.dataset.lpNativeStats === "1") return SIDEBAR_PRIORITY.native_stats;
      var pid = btnEl.dataset.lpPluginBtn || "";
      if (pid && Object.prototype.hasOwnProperty.call(SIDEBAR_PRIORITY, pid)) {
        return SIDEBAR_PRIORITY[pid];
      }
      var sp = pid ? sidebarButtons.get(pid) : null;
      return (sp && typeof sp.order === "number") ? (200 + sp.order) : 500;
    }
    var visibleBtns = [];
    var directBtns = container.children;
    for (var m = 0; m < directBtns.length; m++) {
      var child = directBtns[m];
      if (child.tagName === "BUTTON" && child.dataset.lpLegacyHidden !== "1") {
        visibleBtns.push(child);
      }
    }
    var sortedBtns = visibleBtns.slice().sort(function (a, b) {
      return getBtnSortPriority(a) - getBtnSortPriority(b);
    });
    var needsReorder = false;
    for (var r = 0; r < sortedBtns.length; r++) {
      if (visibleBtns[r] !== sortedBtns[r]) {
        needsReorder = true;
        break;
      }
    }
    if (needsReorder) {
      for (var s = 0; s < sortedBtns.length; s++) {
        container.appendChild(sortedBtns[s]);
      }
    }
  }

  function registerSidebarButton(spec) {
    if (!spec || !spec.id) return;
    sidebarButtons.set(spec.id, spec);
    applySidebarButtons();
  }

  function unregisterSidebarButton(id) {
    sidebarButtons.delete(id);
    var el = document.querySelector('[data-lp-plugin-btn="' + id + '"]');
    if (el && el.parentNode) el.parentNode.removeChild(el);
  }

  // ==================== Plugin Context & Lifecycle ====================
  function makeCtx(pluginId) {
    return {
      lang: LANG,
      t: pickText,
      nodeId: NODE_ID,
      isLan: IS_LAN,
      isStreamPage: IS_STREAM,
      isIndexPage: IS_INDEX,
      isAndroid: IS_ANDROID,
      isTouch: IS_TOUCH,
      clientVersion: window.__LP_CLIENT_VERSION__ || "",
      overlayRev: window.__LP_OVERLAY_REV__ || 0,
      events: { on: on, off: off, emit: emit },
      ui: {
        toast: toast,
        registerPopup: registerPopup,
        closeAllPopups: closeAllPopups,
        syncCursor: syncUiCursor,
        openSidebar: openMoonlightSidebar,
        closeSidebar: closeMoonlightSidebar,
        toggleSidebar: toggleMoonlightSidebar,
      },
      sidebar: {
        registerButton: registerSidebarButton,
        unregisterButton: unregisterSidebarButton,
        refresh: applySidebarButtons,
      },
      bridge: {
        get: function () { return window.__LP_STREAM_BRIDGE__ || null; },
      },
      storage: {
        get: function (k, fallback) {
          try {
            var v = localStorage.getItem("lp_plg_" + pluginId + "_" + k);
            return v === null ? fallback : JSON.parse(v);
          } catch (_e) {
            return fallback;
          }
        },
        set: function (k, val) {
          try {
            localStorage.setItem("lp_plg_" + pluginId + "_" + k, JSON.stringify(val));
          } catch (_e) {}
        },
      },
    };
  }

  function runPluginSetup(def) {
    if (activeSet.has(def.id)) return;
    activeSet.add(def.id);
    if (typeof def.setup === "function") {
      try {
        def.setup(makeCtx(def.id));
      } catch (err) {
        console.warn("[LumiNoxePlugins] setup failed:", def.id, err);
      }
    }
    emit("plugin:enabled", { id: def.id });
  }

  function runPluginTeardown(def) {
    if (!activeSet.has(def.id)) return;
    activeSet.delete(def.id);
    if (typeof def.teardown === "function") {
      try {
        def.teardown(makeCtx(def.id));
      } catch (err) {
        console.warn("[LumiNoxePlugins] teardown failed:", def.id, err);
      }
    } else {
      needsReload = true;
    }
    emit("plugin:disabled", { id: def.id });
  }

  function register(def) {
    if (!def || !def.id) return false;
    var norm = Object.assign(
      {
        scope: "stream",
        core: false,
        defaultEnabled: true,
        order: 100,
        icon: "🧩",
        name: def.id,
        desc: "",
      },
      def
    );
    plugins.set(norm.id, norm);
    var enabled = isEnabled(norm.id, norm.defaultEnabled);
    if (enabled && typeof norm.setup === "function") {
      if (document.readyState === "loading" && !norm.immediate) {
        document.addEventListener("DOMContentLoaded", function () {
          if (isEnabled(norm.id, norm.defaultEnabled)) runPluginSetup(norm);
        }, { once: true });
      } else {
        runPluginSetup(norm);
      }
    }
    if (mgrOpen) renderManager();
    return enabled;
  }

  function setEnabled(id, onFlag) {
    var def = plugins.get(id);
    if (def && def.core) return true;
    var next = Boolean(onFlag);
    prefs[id] = next;
    savePrefs(prefs);
    if (def) {
      if (next) {
        if (typeof def.setup === "function") {
          runPluginSetup(def);
        } else {
          needsReload = true;
        }
      } else {
        runPluginTeardown(def);
      }
    } else {
      needsReload = true;
    }
    if (mgrOpen) renderManager();
    return next;
  }

  // ==================== Built-in Plugin Manager Modal UI ====================
  var mgrBackdrop = null;
  var mgrPanel = null;
  var mgrOpen = false;

  var MANIFEST_FALLBACK_META = {
    plugin_core: {
      icon: "⚙️",
      name: { "zh-CN": "插件核心引擎", "zh-TW": "外掛核心引擎", en: "Plugin Runtime Core", ja: "プラグインコア" },
      desc: { "zh-CN": "统一管理前端插件生命周期、菜单事件与指针状态", "zh-TW": "統一管理前端外掛生命週期、選單事件與指標狀態", en: "Manages frontend plugin lifecycle, events, and cursor state", ja: "プラグインのライフサイクルとUI状態を統合管理" },
    },
    qos_defaults: {
      icon: "🛡️",
      name: { "zh-CN": "防自串流与弱网默认优化", "zh-TW": "防自串流與弱網預設最佳化", en: "Self-Stream Guard & QoS Defaults", ja: "自配信防止・QoS最適化" },
      desc: { "zh-CN": "底层防自串流拦截、画布防闪烁、返回门户与版本徽章", "zh-TW": "底層防自串流攔截、畫布防閃爍、返回門戶與版本徽章", en: "Self-stream blocking, canvas flicker fix, back-to-portal & version badge", ja: "自配信ブロック、ちらつき修正、ポータル戻るボタン" },
    },
    sunshine_sync: {
      icon: "⚡",
      name: { "zh-CN": "Sunshine 设置一体化联动", "zh-TW": "Sunshine 設定一體化聯動", en: "Sunshine Unified Settings", ja: "Sunshine 設定連動" },
      desc: { "zh-CN": "在串流前选单双向同步编码器、码率、音频、麦克风与手柄设置", "zh-TW": "在串流前選單雙向同步編碼器、碼率、音訊、麥克風與手把設定", en: "Two-way Sunshine encoder, bitrate, audio, mic & gamepad sync", ja: "配信前画面でSunshineのエンコーダや音声設定を双方向同期" },
    },
    stats_hud: {
      icon: "📊",
      name: { "zh-CN": "实时性能浮窗", "zh-TW": "即時效能浮窗", en: "Realtime Stats HUD", ja: "リアルタイム性能HUD" },
      desc: { "zh-CN": "顶部显示 FPS、延迟、码率、P2P/TURN 链路类型与多端会话租约", "zh-TW": "頂部顯示 FPS、延遲、碼率、P2P/TURN 鏈路與工作階段租約", en: "Top bar HUD for FPS, RTT, bitrate, P2P/TURN path & lease", ja: "FPS・遅延・ビットレート・P2P/TURN経路を上部表示" },
    },
    cursor_hide: {
      icon: "🖱️",
      name: { "zh-CN": "隐藏本地鼠标", "zh-TW": "隱藏本地滑鼠", en: "Hide Local Cursor", ja: "ローカルカーソル非表示" },
      desc: { "zh-CN": "串流画布默认隐藏控制端鼠标，打开侧边栏/二级菜单或移出窗口自动显示", "zh-TW": "串流畫布預設隱藏控制端滑鼠，開啟側邊欄/二級選單或移出視窗自動顯示", en: "Hides local cursor on stream canvas; auto-restores on sidebar/popups/outside", ja: "配信画面でカーソルを隠し、メニュー表示・画面外で自動復帰" },
    },
    game_mode: {
      icon: "🎮",
      name: { "zh-CN": "游戏模式（双端禁输入法）", "zh-TW": "遊戲模式（雙端禁輸入法）", en: "Game Mode (Disable IME)", ja: "ゲームモード（IME無効化）" },
      desc: { "zh-CN": "禁用控制端与被控端输入法，所有按键作为原生硬件键盘信号直出", "zh-TW": "停用控制端與被控端輸入法，所有按鍵作為原生硬體鍵盤訊號直出", en: "Disables IME on both local browser and controlled Windows host", ja: "ローカル・リモート双方のIMEを無効化し生キー信号として送信" },
    },
    gyro_motion: {
      icon: "🎯",
      name: { "zh-CN": "体感陀螺仪透传", "zh-TW": "體感陀螺儀透傳", en: "Motion & Gyro Passthrough", ja: "ジャイロ体感透過" },
      desc: { "zh-CN": "支持手机陀螺仪与外接 PS4/PS5/NS 手柄陀螺仪透传及鼠标/摇杆映射", "zh-TW": "支援手機與外接 PS4/PS5/NS 手把陀螺儀透傳及滑鼠/搖桿映射", en: "Phone & WebHID PS4/PS5/Switch gyro passthrough and stick/mouse aim", ja: "スマホ・PS4/PS5/Switchジャイロ透過とマウス/スティック変換" },
    },
    touch_controls: {
      icon: "🕹️",
      name: { "zh-CN": "触控虚拟按键 / 键盘 / 挂机", "zh-TW": "觸控虛擬按鍵 / 鍵盤 / 掛機", en: "Touch Controls, Keyboard & AFK", ja: "仮想パッド・キーボード・省電力" },
      desc: { "zh-CN": "虚拟按键与手柄、104 键虚拟键盘、挂机降码率、模式切换与手势缩放", "zh-TW": "虛擬按鍵與手把、104 鍵虛擬鍵盤、掛機降碼率、模式切換與手勢縮放", en: "Virtual touch/gamepad overlay, 104-key keyboard, AFK saver & pinch zoom", ja: "仮想キー/パッド、104キーキーボード、省電力・ピンチ拡大" },
    },
  };

  function ensureManagerDom() {
    if (mgrPanel) return;
    if (!document.getElementById("lp-plugin-core-style")) {
      var st = document.createElement("style");
      st.id = "lp-plugin-core-style";
      st.textContent =
        "#lp-plugin-backdrop{position:fixed;inset:0;z-index:10030;background:rgba(2,6,23,.62);backdrop-filter:blur(4px);display:none;cursor:auto !important;}" +
        "#lp-plugin-backdrop.open{display:block;}" +
        "#lp-plugin-mgr{position:fixed;top:50%;left:50%;transform:translate(-50%,-50%);z-index:10031;width:min(92vw,540px);max-height:84vh;overflow:auto;" +
        "background:#0f172a;border:1px solid rgba(96,165,250,.38);border-radius:16px;padding:18px;color:#e2e8f0;display:none;" +
        "box-shadow:0 24px 64px rgba(0,0,0,.65);font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','Microsoft YaHei',sans-serif;cursor:auto !important;}" +
        "#lp-plugin-mgr.open{display:block;}" +
        "#lp-plugin-mgr *{box-sizing:border-box;cursor:auto !important;}" +
        "#lp-plugin-mgr button,#lp-plugin-mgr label.lp-plg-sw,#lp-plugin-mgr input{cursor:pointer !important;}" +
        ".lp-plg-hdr{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:6px;}" +
        ".lp-plg-hdr h3{margin:0;font-size:17px;font-weight:700;color:#f8fafc;}" +
        ".lp-plg-sub{margin:0 0 14px;font-size:12px;color:#94a3b8;line-height:1.5;}" +
        ".lp-plg-list{display:flex;flex-direction:column;gap:8px;}" +
        ".lp-plg-item{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:10px 12px;border-radius:11px;background:rgba(30,41,59,.78);border:1px solid rgba(148,163,184,.18);}" +
        ".lp-plg-info{min-width:0;flex:1;}" +
        ".lp-plg-title{display:flex;align-items:center;gap:6px;flex-wrap:wrap;font-size:13px;font-weight:700;color:#f1f5f9;}" +
        ".lp-plg-desc{margin-top:3px;font-size:11.5px;color:#94a3b8;line-height:1.45;}" +
        ".lp-plg-tag{font-size:10px;font-weight:600;padding:1px 6px;border-radius:999px;background:rgba(56,189,248,.16);color:#7dd3fc;border:1px solid rgba(56,189,248,.3);}" +
        ".lp-plg-tag.core{background:rgba(16,185,129,.16);color:#6ee7b7;border-color:rgba(16,185,129,.35);}" +
        ".lp-plg-sig{font-size:10px;font-weight:700;padding:1px 6px;border-radius:6px;font-family:ui-monospace,Consolas,monospace;background:rgba(148,163,184,.14);color:#cbd5e1;border:1px solid rgba(148,163,184,.28);}" +
        ".lp-plg-sig.updated{background:rgba(16,185,129,.22);color:#6ee7b7;border-color:rgba(52,211,153,.55);}" +
        ".lp-plg-btn-toggle{flex:0 0 auto;min-width:66px;padding:6px 11px;border-radius:999px;border:1px solid rgba(148,163,184,.35);background:#1e293b;color:#94a3b8;font-size:12px;font-weight:700;}" +
        ".lp-plg-btn-toggle.on{background:rgba(37,99,235,.28);border-color:#60a5fa;color:#dbeafe;}" +
        ".lp-plg-btn-toggle:disabled{opacity:.65;cursor:not-allowed !important;}" +
        ".lp-plg-ftr{margin-top:14px;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;border-top:1px solid rgba(148,163,184,.16);padding-top:12px;}" +
        ".lp-plg-ver{font-size:11px;color:#64748b;font-family:ui-monospace,Consolas,monospace;}" +
        ".lp-plg-reload{padding:6px 12px;border-radius:8px;border:1px solid #38bdf8;background:#0284c7;color:#fff;font-size:12px;font-weight:600;}" +
        ".lp-plg-close{padding:5px 10px;border-radius:8px;border:1px solid rgba(148,163,184,.3);background:#1e293b;color:#e2e8f0;font-size:12px;font-weight:600;}";
      (document.head || document.documentElement).appendChild(st);
    }

    mgrBackdrop = document.createElement("div");
    mgrBackdrop.id = "lp-plugin-backdrop";
    mgrBackdrop.setAttribute("data-lp-popup", "1");
    mgrBackdrop.addEventListener("click", function (e) {
      e.stopPropagation();
      closeManager();
    });

    mgrPanel = document.createElement("div");
    mgrPanel.id = "lp-plugin-mgr";
    mgrPanel.setAttribute("data-lp-popup", "1");
    ["keydown", "keyup", "mousedown", "mouseup", "pointerdown", "pointerup", "click", "touchstart", "touchend"].forEach(function (ev) {
      mgrPanel.addEventListener(ev, function (e) { e.stopPropagation(); });
    });

    (document.body || document.documentElement).appendChild(mgrBackdrop);
    (document.body || document.documentElement).appendChild(mgrPanel);
    registerPopup("plugin_mgr", mgrPanel, closeManager);
  }

  function buildCombinedPluginList() {
    var byId = new Map();
    var manifest = Array.isArray(window.__LP_PLUGIN_MANIFEST__) ? window.__LP_PLUGIN_MANIFEST__ : [];
    for (var i = 0; i < manifest.length; i++) {
      var m = manifest[i];
      if (!m || !m.id) continue;
      var fb = MANIFEST_FALLBACK_META[m.id] || {};
      byId.set(m.id, {
        id: m.id,
        file: m.file || "",
        scope: m.scope || "stream",
        core: Boolean(m.core),
        order: (i + 1) * 10,
        icon: fb.icon || "🧩",
        name: fb.name || m.id,
        desc: fb.desc || "",
        live: false,
      });
    }
    plugins.forEach(function (def, id) {
      var prev = byId.get(id) || {};
      byId.set(id, {
        id: id,
        file: prev.file || (id + ".js"),
        scope: def.scope || prev.scope || "stream",
        core: Boolean(def.core || prev.core),
        order: typeof def.order === "number" ? def.order : (prev.order || 100),
        icon: def.icon || prev.icon || "🧩",
        name: def.name || prev.name || id,
        desc: def.desc || prev.desc || "",
        live: true,
      });
    });
    return Array.from(byId.values()).sort(function (a, b) {
      return (a.order || 100) - (b.order || 100);
    });
  }

  function renderManager() {
    if (!mgrPanel) return;
    var items = buildCombinedPluginList();
    mgrPanel.textContent = "";

    var hdr = document.createElement("div");
    hdr.className = "lp-plg-hdr";
    var h3 = document.createElement("h3");
    h3.textContent = T.title;
    var xBtn = document.createElement("button");
    xBtn.type = "button";
    xBtn.className = "lp-plg-close";
    xBtn.textContent = "✕";
    xBtn.addEventListener("click", closeManager);
    hdr.appendChild(h3);
    hdr.appendChild(xBtn);
    mgrPanel.appendChild(hdr);

    var sub = document.createElement("p");
    sub.className = "lp-plg-sub";
    sub.textContent = T.sub;
    mgrPanel.appendChild(sub);

    var list = document.createElement("div");
    list.className = "lp-plg-list";
    for (var i = 0; i < items.length; i++) {
      var item = items[i];
      var row = document.createElement("div");
      row.className = "lp-plg-item";

      var info = document.createElement("div");
      info.className = "lp-plg-info";
      var ttl = document.createElement("div");
      ttl.className = "lp-plg-title";
      var nmSpan = document.createElement("span");
      nmSpan.textContent = item.icon + " " + pickText(item.name);
      ttl.appendChild(nmSpan);

      var scopeTag = document.createElement("span");
      scopeTag.className = "lp-plg-tag";
      scopeTag.textContent = item.scope === "all" ? T.scope_all : (item.scope === "index" ? T.scope_index : T.scope_stream);
      ttl.appendChild(scopeTag);

      var sigVal = getPluginSig(item.id);
      if (sigVal) {
        var upd = isPluginUpdated(item.id);
        var sigTag = document.createElement("span");
        sigTag.className = "lp-plg-sig" + (upd ? " updated" : "");
        sigTag.textContent = (upd ? "↑ #" : "#") + sigVal;
        var mInfo = manifestMap[item.id];
        sigTag.title = (mInfo && mInfo.file ? mInfo.file : item.file) +
          (mInfo && mInfo.size ? (" · " + (mInfo.size / 1024).toFixed(1) + " KB") : "") +
          (upd ? (" (" + (seenSigs[item.id] || "") + " → " + sigVal + ")") : "");
        ttl.appendChild(sigTag);
      }

      if (item.core) {
        var cTag = document.createElement("span");
        cTag.className = "lp-plg-tag core";
        cTag.textContent = T.core_tag;
        ttl.appendChild(cTag);
      }

      var desc = document.createElement("div");
      desc.className = "lp-plg-desc";
      desc.textContent = pickText(item.desc);
      info.appendChild(ttl);
      info.appendChild(desc);

      var tBtn = document.createElement("button");
      tBtn.type = "button";
      var en = isEnabled(item.id, true);
      tBtn.className = "lp-plg-btn-toggle" + (en ? " on" : "");
      tBtn.disabled = item.core;
      tBtn.textContent = en ? T.on : T.off;
      tBtn.addEventListener("click", (function (pid, curEn) {
        return function () {
          setEnabled(pid, !curEn);
        };
      })(item.id, en));

      row.appendChild(info);
      row.appendChild(tBtn);
      list.appendChild(row);
    }
    mgrPanel.appendChild(list);

    var ftr = document.createElement("div");
    ftr.className = "lp-plg-ftr";
    var verEl = document.createElement("span");
    verEl.className = "lp-plg-ver";
    var cv = window.__LP_CLIENT_VERSION__ ? ("v" + window.__LP_CLIENT_VERSION__) : "";
    var rv = window.__LP_OVERLAY_REV__ ? ("r" + window.__LP_OVERLAY_REV__) : "";
    verEl.textContent = "LumiNoxe Plugins " + [cv, rv].filter(Boolean).join(" · ") + " (" + items.length + ")";
    ftr.appendChild(verEl);

    if (needsReload) {
      var rBtn = document.createElement("button");
      rBtn.type = "button";
      rBtn.className = "lp-plg-reload";
      rBtn.textContent = T.reload_btn;
      rBtn.title = T.reload_hint;
      rBtn.addEventListener("click", function () { location.reload(); });
      ftr.appendChild(rBtn);
    }
    mgrPanel.appendChild(ftr);
  }

  function openManager() {
    ensureManagerDom();
    closeMoonlightSidebar();
    closeAllPopups("plugin_mgr");
    try {
      if (document.pointerLockElement && document.exitPointerLock) document.exitPointerLock();
    } catch (_e) {}
    mgrOpen = true;
    renderManager();
    mgrBackdrop.classList.add("open");
    mgrPanel.classList.add("open");
    syncUiCursor();
  }

  function closeManager() {
    mgrOpen = false;
    if (mgrBackdrop) mgrBackdrop.classList.remove("open");
    if (mgrPanel) mgrPanel.classList.remove("open");
    markAllSigsSeen();
    applySidebarButtons();
    syncUiCursor();
  }

  // ==================== Stream-Edge Sidebar Anchoring & Refactored Trigger Handle ====================
  // Keeps Moonlight Web's native #sidebar-button intact in DOM as the canonical toggle interface
  // (stream.js binds its click handler + sidebar-button-unobtrusive + sidebar-edge-* classes),
  // while replacing the fragile transform-clipped 30px native trigger with an independent fixed
  // floating handle (#lp-sidebar-handle) docked flush to the rendered stream edge.
  var lastAnchorKey = "";
  var sidebarHandleEl = null;

  function getSidebarEdge() {
    var sr = document.getElementById("sidebar-root");
    if (sr) {
      if (sr.classList.contains("sidebar-edge-right")) return "right";
      if (sr.classList.contains("sidebar-edge-up")) return "up";
      if (sr.classList.contains("sidebar-edge-down")) return "down";
      if (sr.classList.contains("sidebar-edge-left")) return "left";
    }
    try {
      var cfg = JSON.parse(localStorage.getItem("mlSettings") || "null");
      if (cfg && cfg.sidebarEdge && /^(left|right|up|down)$/.test(cfg.sidebarEdge)) {
        return cfg.sidebarEdge;
      }
    } catch (_e) {}
    return "left";
  }

  function isSidebarHandleUnobtrusive() {
    var sb = document.getElementById("sidebar-button");
    if (sb && sb.classList.contains("sidebar-button-unobtrusive")) return true;
    try {
      var cfg = JSON.parse(localStorage.getItem("mlSettings") || "null");
      if (cfg && cfg.hideSidebarButton === true) return true;
    } catch (_e) {}
    return false;
  }

  function ensureSidebarAnchorStyle() {
    if (document.getElementById("lp-sidebar-anchor-style")) return;
    var st = document.createElement("style");
    st.id = "lp-sidebar-anchor-style";
    st.textContent =
      /* Anchor sidebar panel cleanly to the rendered stream frame edge */
      "#sidebar-root.sidebar-overlay{" +
      "z-index:5002 !important;clip-path:none !important;pointer-events:none !important;}" +
      "#sidebar-root.sidebar-overlay.sidebar-show{" +
      "visibility:visible !important;}" +
      "#sidebar-root.sidebar-overlay.sidebar-edge-left{" +
      "left:var(--lp-stream-left,0px) !important;right:auto !important;" +
      "top:var(--lp-stream-mid-y,var(--stream-video-middle,50%)) !important;bottom:auto !important;}" +
      "#sidebar-root.sidebar-overlay.sidebar-edge-right{" +
      "right:var(--lp-stream-right,0px) !important;left:auto !important;" +
      "top:var(--lp-stream-mid-y,var(--stream-video-middle,50%)) !important;bottom:auto !important;}" +
      "#sidebar-root.sidebar-overlay.sidebar-edge-up{" +
      "top:var(--lp-stream-top,0px) !important;bottom:auto !important;" +
      "left:var(--lp-stream-mid-x,50%) !important;right:auto !important;}" +
      "#sidebar-root.sidebar-overlay.sidebar-edge-down{" +
      "bottom:var(--lp-stream-bottom,0px) !important;top:auto !important;" +
      "left:var(--lp-stream-mid-x,50%) !important;right:auto !important;}" +
      /* Keep native #sidebar-button alive in DOM for stream.js API, but visually replaced by #lp-sidebar-handle */
      "#sidebar-root.sidebar-overlay #sidebar-button{" +
      "position:absolute !important;width:1px !important;height:1px !important;min-width:0 !important;min-height:0 !important;" +
      "padding:0 !important;margin:0 !important;border:0 !important;opacity:0 !important;overflow:hidden !important;" +
      "pointer-events:none !important;}" +
      /* Clean slide-in / slide-out without the old fragile +40px magic offset */
      "#sidebar-root.sidebar-overlay .sidebar-background{" +
      "gap:0 !important;transition:transform 0.18s cubic-bezier(.22,1,.36,1),opacity 0.16s ease,visibility 0.16s ease !important;}" +
      "#sidebar-root.sidebar-overlay.sidebar-edge-left:not(.sidebar-show) .sidebar-background{" +
      "transform:translate(-100%,-50%) !important;opacity:0 !important;visibility:hidden !important;pointer-events:none !important;}" +
      "#sidebar-root.sidebar-overlay.sidebar-edge-right:not(.sidebar-show) .sidebar-background{" +
      "transform:translate(100%,-50%) !important;opacity:0 !important;visibility:hidden !important;pointer-events:none !important;}" +
      "#sidebar-root.sidebar-overlay.sidebar-edge-up:not(.sidebar-show) .sidebar-background{" +
      "transform:translate(-50%,-100%) !important;opacity:0 !important;visibility:hidden !important;pointer-events:none !important;}" +
      "#sidebar-root.sidebar-overlay.sidebar-edge-down:not(.sidebar-show) .sidebar-background{" +
      "transform:translate(-50%,100%) !important;opacity:0 !important;visibility:hidden !important;pointer-events:none !important;}" +
      "#sidebar-root.sidebar-overlay.sidebar-edge-left.sidebar-show .sidebar-background," +
      "#sidebar-root.sidebar-overlay.sidebar-edge-right.sidebar-show .sidebar-background{" +
      "transform:translate(0,-50%) !important;opacity:1 !important;visibility:visible !important;pointer-events:all !important;}" +
      "#sidebar-root.sidebar-overlay.sidebar-edge-up.sidebar-show .sidebar-background," +
      "#sidebar-root.sidebar-overlay.sidebar-edge-down.sidebar-show .sidebar-background{" +
      "transform:translate(-50%,0) !important;opacity:1 !important;visibility:visible !important;pointer-events:all !important;}" +
      "#sidebar-root.sidebar-overlay:not(.sidebar-show) .sidebar-content," +
      "#sidebar-root.sidebar-overlay:not(.sidebar-show) .sidebar-content *{" +
      "opacity:0 !important;visibility:hidden !important;pointer-events:none !important;}" +
      "#sidebar-root.sidebar-overlay.sidebar-show .sidebar-content{" +
      "opacity:1 !important;visibility:visible !important;pointer-events:auto !important;}" +
      "#sidebar-root.sidebar-overlay.sidebar-show .sidebar-content button," +
      "#sidebar-root.sidebar-overlay.sidebar-show .sidebar-content select," +
      "#sidebar-root.sidebar-overlay.sidebar-show .sidebar-content input," +
      "#sidebar-root.sidebar-overlay.sidebar-show .sidebar-content label{" +
      "pointer-events:auto !important;visibility:visible !important;}" +
      /* Refactored independent floating sidebar trigger handle */
      "#lp-sidebar-handle{" +
      "position:fixed;z-index:5005;display:flex;align-items:center;justify-content:center;" +
      "padding:0;margin:0;border:1px solid rgba(56,189,248,0.52);" +
      "background:linear-gradient(180deg,rgba(15,23,42,0.84),rgba(12,26,46,0.92));" +
      "color:#e0f2fe;backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);" +
      "box-shadow:0 4px 18px rgba(0,0,0,0.48),inset 0 1px 0 rgba(255,255,255,0.12);" +
      "cursor:pointer !important;pointer-events:all !important;user-select:none;-webkit-user-select:none;" +
      "touch-action:manipulation;opacity:0.86;" +
      "transition:left 0.18s cubic-bezier(.22,1,.36,1),top 0.18s cubic-bezier(.22,1,.36,1),opacity 0.18s ease,background 0.16s ease,border-color 0.16s ease,box-shadow 0.16s ease;}" +
      "#lp-sidebar-handle:hover,#lp-sidebar-handle:focus-visible,#lp-sidebar-handle.lp-open{" +
      "opacity:1 !important;border-color:rgba(56,189,248,0.92);" +
      "background:linear-gradient(180deg,rgba(14,116,144,0.92),rgba(15,23,42,0.96));" +
      "box-shadow:0 6px 22px rgba(14,165,233,0.38);outline:none;}" +
      "#lp-sidebar-handle.lp-unobtrusive:not(.lp-open){opacity:0.24;}" +
      "#lp-sidebar-handle.lp-edge-left{width:24px;height:52px;border-left:none;border-radius:0 12px 12px 0;transform:translate(0,-50%);}" +
      "#lp-sidebar-handle.lp-edge-right{width:24px;height:52px;border-right:none;border-radius:12px 0 0 12px;transform:translate(-100%,-50%);}" +
      "#lp-sidebar-handle.lp-edge-up{width:52px;height:24px;border-top:none;border-radius:0 0 12px 12px;transform:translate(-50%,0);}" +
      "#lp-sidebar-handle.lp-edge-down{width:52px;height:24px;border-bottom:none;border-radius:12px 12px 0 0;transform:translate(-50%,-100%);}" +
      "#lp-sidebar-handle svg{width:16px;height:16px;display:block;pointer-events:none;transition:transform 0.2s ease;}" +
      "#lp-sidebar-handle.lp-edge-left svg{transform:rotate(0deg);}" +
      "#lp-sidebar-handle.lp-edge-left.lp-open svg{transform:rotate(180deg);}" +
      "#lp-sidebar-handle.lp-edge-right svg{transform:rotate(180deg);}" +
      "#lp-sidebar-handle.lp-edge-right.lp-open svg{transform:rotate(0deg);}" +
      "#lp-sidebar-handle.lp-edge-up svg{transform:rotate(90deg);}" +
      "#lp-sidebar-handle.lp-edge-up.lp-open svg{transform:rotate(-90deg);}" +
      "#lp-sidebar-handle.lp-edge-down svg{transform:rotate(-90deg);}" +
      "#lp-sidebar-handle.lp-edge-down.lp-open svg{transform:rotate(90deg);}";
    (document.head || document.documentElement).appendChild(st);
  }

  function ensureSidebarHandle() {
    if (!IS_STREAM) return null;
    if (sidebarHandleEl && sidebarHandleEl.isConnected) return sidebarHandleEl;
    var existing = document.getElementById("lp-sidebar-handle");
    if (existing) {
      sidebarHandleEl = existing;
      return sidebarHandleEl;
    }
    if (!document.body) return null;
    ensureSidebarAnchorStyle();
    var btn = document.createElement("button");
    btn.id = "lp-sidebar-handle";
    btn.type = "button";
    btn.setAttribute("aria-label", "Toggle Sidebar");
    btn.title = T.esc_tip;
    btn.innerHTML =
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<polyline points="9 6 15 12 9 18"></polyline>' +
      "</svg>";
    ["pointerdown", "pointerup", "mousedown", "mouseup", "touchstart", "touchend"].forEach(function (evName) {
      btn.addEventListener(evName, function (e) {
        e.stopPropagation();
      });
    });
    btn.addEventListener("click", function (e) {
      e.preventDefault();
      e.stopPropagation();
      toggleMoonlightSidebar();
      // Sync handle position again right after CSS slide transition settles
      setTimeout(syncSidebarAnchorToStream, 210);
    });
    document.body.appendChild(btn);
    sidebarHandleEl = btn;
    return btn;
  }

  function getRenderedStreamRect() {
    var vw = window.innerWidth || document.documentElement.clientWidth || 0;
    var vh = window.innerHeight || document.documentElement.clientHeight || 0;
    if (vw <= 0 || vh <= 0) return null;
    var nodes = document.querySelectorAll("video.video-stream, canvas.video-stream, .video-stream");
    var el = null;
    var r = null;
    var bestArea = 0;
    for (var i = 0; i < nodes.length; i++) {
      var cand = nodes[i];
      try {
        var cs = getComputedStyle(cand);
        if (cs.display === "none" || cs.visibility === "hidden") continue;
      } catch (_e) {}
      var cr = cand.getBoundingClientRect();
      if (!cr || cr.width < 16 || cr.height < 16) continue;
      var area = cr.width * cr.height;
      if (area > bestArea) {
        bestArea = area;
        el = cand;
        r = cr;
      }
    }
    if (!el || !r) return { left: 0, top: 0, width: vw, height: vh };
    var iw = 0, ih = 0;
    if (el.tagName === "VIDEO") {
      iw = el.videoWidth || 0;
      ih = el.videoHeight || 0;
    } else if (el.tagName === "CANVAS") {
      iw = el.width || 0;
      ih = el.height || 0;
    }
    var x = r.left, y = r.top, w = r.width, h = r.height;
    if (iw > 0 && ih > 0) {
      var vidAspect = iw / ih;
      var boxAspect = r.width / r.height;
      if (boxAspect > vidAspect + 0.001) {
        var s1 = r.height / ih;
        w = iw * s1;
        x = r.left + (r.width - w) / 2;
      } else if (boxAspect < vidAspect - 0.001) {
        var s2 = r.width / iw;
        h = ih * s2;
        y = r.top + (r.height - h) / 2;
      }
    }
    var left = Math.max(0, Math.min(vw - 48, x));
    var right = Math.min(vw, Math.max(left + 48, x + w));
    var top = Math.max(0, Math.min(vh - 48, y));
    var bottom = Math.min(vh, Math.max(top + 48, y + h));
    return { left: left, top: top, width: right - left, height: bottom - top };
  }

  function syncSidebarAnchorToStream() {
    if (!IS_STREAM) return;
    var sr = document.getElementById("sidebar-root");
    ensureSidebarAnchorStyle();
    var handle = ensureSidebarHandle();
    var rect = getRenderedStreamRect();
    if (!rect) return;
    var vw = window.innerWidth || document.documentElement.clientWidth || rect.width;
    var vh = window.innerHeight || document.documentElement.clientHeight || rect.height;
    var left = Math.round(rect.left);
    var right = Math.max(0, Math.round(vw - (rect.left + rect.width)));
    var top = Math.round(rect.top);
    var bottom = Math.max(0, Math.round(vh - (rect.top + rect.height)));
    var midX = Math.round(rect.left + rect.width / 2);
    var midY = Math.round(rect.top + rect.height / 2);
    var open = Boolean(sr && sr.classList.contains("sidebar-show"));
    var edge = getSidebarEdge();
    var unobtrusive = isSidebarHandleUnobtrusive();
    var panelW = 0;
    var panelH = 0;
    if (sr && open) {
      var sc = sr.querySelector(".sidebar-content") || sr.querySelector(".sidebar-background");
      if (sc) {
        var scr = sc.getBoundingClientRect();
        panelW = Math.ceil(scr.width || 0);
        panelH = Math.ceil(scr.height || 0);
        if (panelH > 0 && panelH < vh - 16) {
          midY = Math.max(Math.ceil(panelH / 2) + 8, Math.min(vh - Math.ceil(panelH / 2) - 8, midY));
        }
      }
    }
    var key = [left, right, top, bottom, midX, midY, open ? 1 : 0, edge, unobtrusive ? 1 : 0, panelW, panelH].join(",");
    if (key === lastAnchorKey) return;
    lastAnchorKey = key;
    if (sr) {
      sr.style.setProperty("--lp-stream-left", left + "px");
      sr.style.setProperty("--lp-stream-right", right + "px");
      sr.style.setProperty("--lp-stream-top", top + "px");
      sr.style.setProperty("--lp-stream-bottom", bottom + "px");
      sr.style.setProperty("--lp-stream-mid-x", midX + "px");
      sr.style.setProperty("--lp-stream-mid-y", midY + "px");
    }
    if (handle) {
      handle.classList.toggle("lp-open", open);
      handle.classList.toggle("lp-unobtrusive", unobtrusive);
      handle.classList.remove("lp-edge-left", "lp-edge-right", "lp-edge-up", "lp-edge-down");
      handle.classList.add("lp-edge-" + edge);
      handle.setAttribute("aria-expanded", open ? "true" : "false");
      var hx = left;
      var hy = midY;
      if (edge === "left") {
        hx = open ? Math.min(vw - 26, left + (panelW || 230)) : left;
        hy = Math.max(32, Math.min(vh - 32, midY));
      } else if (edge === "right") {
        var streamRightX = vw - right;
        hx = open ? Math.max(26, streamRightX - (panelW || 230)) : streamRightX;
        hy = Math.max(32, Math.min(vh - 32, midY));
      } else if (edge === "up") {
        hx = Math.max(32, Math.min(vw - 32, midX));
        hy = open ? Math.min(vh - 26, top + (panelH || 220)) : top;
      } else if (edge === "down") {
        var streamBottomY = vh - bottom;
        hx = Math.max(32, Math.min(vw - 32, midX));
        hy = open ? Math.max(26, streamBottomY - (panelH || 220)) : streamBottomY;
      }
      handle.style.left = Math.round(hx) + "px";
      handle.style.top = Math.round(hy) + "px";
    }
  }

  // Isolate #sidebar-root from stream.js document-level mouse/pointer/wheel/touch listeners
  // so clicking or dragging sidebar buttons/selects/sliders NEVER passes through to the remote game
  // and NEVER triggers stream.js document.onMouseButtonDown's e.preventDefault() / focusInput()!
  function isolateSidebarRoot(sr) {
    if (!sr || sr.dataset.lpEventsIsolated === "1") return;
    sr.dataset.lpEventsIsolated = "1";
    [
      "mousedown", "mouseup", "mousemove",
      "pointerdown", "pointerup", "pointermove",
      "click", "dblclick", "contextmenu", "wheel",
      "touchstart", "touchmove", "touchend", "touchcancel"
    ].forEach(function (evName) {
      sr.addEventListener(evName, function (e) {
        if (!sr.classList.contains("sidebar-show")) return;
        e.stopPropagation();
      });
    });
  }

  // ==================== Bootstrap Observers & Pre-Stream Topbar Button ====================
  function bootstrapRuntime() {
    // Watch sidebar-root & modal-overlay class changes immediately so local cursor reacts in 0ms!
    var sr = document.getElementById("sidebar-root");
    if (sr) {
      isolateSidebarRoot(sr);
      new MutationObserver(function () {
        applySidebarButtons();
        syncUiCursor();
        syncSidebarAnchorToStream();
      }).observe(sr, { attributes: true, attributeFilter: ["class"], childList: true, subtree: true });
    }
    var mo = document.getElementById("modal-overlay");
    if (mo) {
      new MutationObserver(syncUiCursor).observe(mo, { attributes: true, attributeFilter: ["class"] });
    }
    if (IS_STREAM) {
      ensureSidebarAnchorStyle();
      ensureSidebarHandle();
      syncSidebarAnchorToStream();
      var sbBtn = document.getElementById("sidebar-button");
      if (sbBtn) {
        if (!sbBtn.title) sbBtn.title = T.esc_tip;
        new MutationObserver(syncSidebarAnchorToStream).observe(sbBtn, { attributes: true, attributeFilter: ["class"] });
      }
      window.addEventListener("resize", syncSidebarAnchorToStream, { passive: true });
      window.addEventListener("orientationchange", syncSidebarAnchorToStream, { passive: true });
      document.addEventListener("fullscreenchange", syncSidebarAnchorToStream, { passive: true });
      document.addEventListener("loadedmetadata", syncSidebarAnchorToStream, true);
      document.addEventListener("playing", syncSidebarAnchorToStream, true);
      document.addEventListener("resize", syncSidebarAnchorToStream, true);
      registerSidebarButton({
        id: "plugin_mgr",
        dataAttr: "data-lp-plugin-mgr-btn",
        order: 95,
        label: T.sb_btn,
        onClick: function () { openManager(); },
      });
      setInterval(function () {
        syncUiCursor();
        syncSidebarAnchorToStream();
        syncTopToastOffset();
      }, 200);
      setupEscLongPressSidebar();
    } else if (IS_INDEX) {
      var mountTopBtn = function () {
        var actions = document.querySelector(".top-line-actions");
        if (!actions) return false;
        if (document.getElementById("lp-plugin-topbar-btn")) return true;
        var btn = document.createElement("button");
        btn.id = "lp-plugin-topbar-btn";
        btn.type = "button";
        btn.title = T.title;
        var revSuffix = window.__LP_OVERLAY_REV__ ? (" · r" + window.__LP_OVERLAY_REV__) : "";
        var updDot = hasAnyUpdatedPlugin() ? " ●" : "";
        btn.textContent = "🧩 " + T.top_btn + revSuffix + updDot;
        btn.style.cssText =
          "display:inline-flex;align-items:center;gap:4px;padding:6px 11px;border-radius:9px;" +
          "background:rgba(30,41,59,0.85);border:1px solid rgba(96,165,250,0.42);color:#e0f2fe;" +
          "font-size:12px;font-weight:700;margin-right:8px;align-self:center;cursor:pointer;white-space:nowrap;";
        btn.addEventListener("click", function (e) {
          e.preventDefault();
          e.stopPropagation();
          openManager();
        });
        var verBadge = document.getElementById("lp-client-ver-badge");
        if (verBadge && verBadge.parentElement === actions) {
          actions.insertBefore(btn, verBadge.nextSibling);
        } else {
          actions.insertBefore(btn, actions.firstChild);
        }
        return true;
      };
      if (!mountTopBtn()) {
        var idxMo = new MutationObserver(function () {
          if (mountTopBtn()) idxMo.disconnect();
        });
        idxMo.observe(document.documentElement, { childList: true, subtree: true });
      }
    }
    syncUiCursor();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bootstrapRuntime, { once: true });
  } else {
    bootstrapRuntime();
  }

  var api = {
    __v: 2,
    lang: LANG,
    t: pickText,
    register: register,
    isEnabled: isEnabled,
    setEnabled: setEnabled,
    list: buildCombinedPluginList,
    on: on,
    off: off,
    emit: emit,
    toast: toast,
    registerPopup: registerPopup,
    closeAllPopups: closeAllPopups,
    syncUiCursor: syncUiCursor,
    registerSidebarButton: registerSidebarButton,
    unregisterSidebarButton: unregisterSidebarButton,
    refreshSidebar: applySidebarButtons,
    getStreamRect: getRenderedStreamRect,
    syncSidebarAnchor: syncSidebarAnchorToStream,
    toggleSidebar: toggleMoonlightSidebar,
    openSidebar: openMoonlightSidebar,
    closeSidebar: closeMoonlightSidebar,
    openManager: openManager,
    closeManager: closeManager,
  };

  window.LumiNoxePlugins = api;
  api.register({
    id: "plugin_core",
    icon: "⚙️",
    scope: "all",
    core: true,
    order: 10,
    name: MANIFEST_FALLBACK_META.plugin_core.name,
    desc: MANIFEST_FALLBACK_META.plugin_core.desc,
  });
})();
