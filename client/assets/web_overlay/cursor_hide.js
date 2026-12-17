/* LumiNoxe Plugin: Hide Local Cursor (cursor_hide)
 * Hides the controlling device's local mouse cursor over the stream canvas by default,
 * while automatically restoring the OS cursor whenever:
 *  - the mouse moves outside the browser viewport,
 *  - the sidebar (#sidebar-root.sidebar-show) is open,
 *  - ANY secondary menu, modal, popup, virtual keyboard, edit bar, or plugin panel is open (body.lp-ui-cursor-open),
 *  - or the mouse hovers over floating controls (#sidebar-button, #lp-tc-ball, #lp-stats-hud, pills).
 */
(function () {
  "use strict";
  if (!/\/stream\.html$/i.test(location.pathname || "")) return;

  var PREF_KEY = "lp_hide_local_cursor_v1";
  var STYLE_ID = "lp-cursor-hide-style";
  var hideActive = true;

  function loadHidePref() {
    try {
      var raw = localStorage.getItem(PREF_KEY);
      if (raw !== null) return raw !== "0" && raw !== "false";
      // Migrate legacy touch_controls preference if present
      var tc = JSON.parse(localStorage.getItem("lp_touch_controls_v4") || "null");
      if (tc && typeof tc.hideLocalCursor === "boolean") return tc.hideLocalCursor;
    } catch (_e) {}
    return true;
  }

  function saveHidePref(val) {
    try {
      localStorage.setItem(PREF_KEY, val ? "1" : "0");
    } catch (_e) {}
  }

  var LABELS = {
    "zh-CN": "隐藏本地鼠标",
    "zh-TW": "隱藏本地滑鼠",
    en: "Hide Cursor",
    ja: "カーソル非表示",
  };

  function ensureStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var st = document.createElement("style");
    st.id = STYLE_ID;
    st.textContent =
      "body.stream.lp-hide-cursor:not(.lp-edit-mode):not(.lp-ui-cursor-open)," +
      "body.stream.lp-hide-cursor:not(.lp-edit-mode):not(.lp-ui-cursor-open) #input," +
      "body.stream.lp-hide-cursor:not(.lp-edit-mode):not(.lp-ui-cursor-open) #root," +
      "body.stream.lp-hide-cursor:not(.lp-edit-mode):not(.lp-ui-cursor-open) #root *," +
      "body.stream.lp-hide-cursor:not(.lp-edit-mode):not(.lp-ui-cursor-open) .video-stream {" +
      "  cursor: none !important;" +
      "}" +
      /* Even when sidebar & popups are closed, hovering floating trigger tabs/pills/HUD always shows cursor */
      "body.stream #sidebar-root .sidebar-background," +
      "body.stream #sidebar-root .sidebar-background *," +
      "body.stream #lp-sidebar-handle," +
      "body.stream #lp-sidebar-handle *," +
      "body.stream #modal-overlay:not(.modal-disabled)," +
      "body.stream #modal-overlay:not(.modal-disabled) *," +
      "body.stream #notification-list," +
      "body.stream #notification-list *," +
      "body.stream #lp-stats-hud," +
      "body.stream #lp-stats-hud *," +
      "body.stream #lp-tc-ball," +
      "body.stream #lp-tc-backdrop," +
      "body.stream #lp-tc-menu," +
      "body.stream #lp-tc-menu *," +
      "body.stream #lp-afk-menu," +
      "body.stream #lp-afk-menu *," +
      "body.stream #lp-mode-menu," +
      "body.stream #lp-mode-menu *," +
      "body.stream #lp-gyro-backdrop," +
      "body.stream #lp-gyro-panel," +
      "body.stream #lp-gyro-panel *," +
      "body.stream #lp-vkbd," +
      "body.stream #lp-vkbd *," +
      "body.stream #lp-tc-editbar," +
      "body.stream #lp-tc-editbar *," +
      "body.stream #lp-tc-drawer," +
      "body.stream #lp-tc-drawer *," +
      "body.stream #lp-gp-backdrop," +
      "body.stream #lp-gp-pop," +
      "body.stream #lp-gp-pop *," +
      "body.stream #lp-bg-card," +
      "body.stream #lp-bg-card *," +
      "body.stream #lp-bg-pill," +
      "body.stream #lp-afk-pill," +
      "body.stream #lp-zoom-pill," +
      "body.stream #lp-plugin-backdrop," +
      "body.stream #lp-plugin-mgr," +
      "body.stream #lp-plugin-mgr *," +
      "body.stream #lp-confirm-backdrop," +
      "body.stream #lp-confirm," +
      "body.stream #lp-confirm *," +
      "body.stream #lp-kicked-overlay," +
      "body.stream #lp-kicked-overlay *," +
      "body.stream #lp-stream-gate-overlay," +
      "body.stream #lp-stream-gate-overlay *," +
      "body.stream [data-lp-popup='1']," +
      "body.stream [data-lp-popup='1'] * {" +
      "  cursor: auto !important;" +
      "}" +
      "body.stream #sidebar-root button," +
      "body.stream #lp-sidebar-handle," +
      "body.stream #sidebar-root select," +
      "body.stream #sidebar-root .select-polyfill-display," +
      "body.stream #sidebar-root .select-polyfill-list p," +
      "body.stream #modal-overlay:not(.modal-disabled) button," +
      "body.stream #lp-tc-ball," +
      "body.stream #lp-bg-pill," +
      "body.stream #lp-afk-pill," +
      "body.stream #lp-zoom-pill," +
      "body.stream #lp-tc-menu button," +
      "body.stream #lp-tc-menu input[type='range']," +
      "body.stream #lp-afk-menu button," +
      "body.stream #lp-mode-menu button," +
      "body.stream #lp-gyro-panel button," +
      "body.stream #lp-gyro-panel input[type='range']," +
      "body.stream #lp-vkbd button," +
      "body.stream #lp-tc-editbar button," +
      "body.stream #lp-tc-drawer button," +
      "body.stream #lp-gp-pop button," +
      "body.stream #lp-plugin-mgr button," +
      "body.stream #lp-stream-gate-overlay button," +
      "body.stream #lp-kicked-overlay button {" +
      "  cursor: pointer !important;" +
      "}";
    (document.head || document.documentElement).appendChild(st);
  }

  function applyBodyClass(enabled) {
    if (!document.body) return;
    document.body.classList.toggle("lp-hide-cursor", Boolean(enabled));
  }

  function renderBtn(btn, lang) {
    var txt = LABELS[lang] || LABELS.en;
    var lbl = hideActive ? ("🖱️ " + txt + " ✓") : ("🖱️ " + txt);
    if (btn.firstChild && btn.firstChild.nodeType === 3) {
      if (btn.firstChild.nodeValue !== lbl) btn.firstChild.nodeValue = lbl;
    } else {
      btn.insertBefore(document.createTextNode(lbl), btn.firstChild);
    }
    btn.style.borderColor = hideActive ? "rgba(56,189,248,0.65)" : "";
    btn.style.background = hideActive ? "rgba(14,165,233,0.22)" : "";
  }

  function setup(ctx) {
    hideActive = loadHidePref();
    ensureStyle();
    applyBodyClass(hideActive);
    ctx.sidebar.registerButton({
      id: "cursor_hide",
      dataAttr: "data-lp-cursor-btn",
      order: 85,
      render: function (btn) { renderBtn(btn, ctx.lang); },
      onClick: function (_e, btn) {
        hideActive = !hideActive;
        saveHidePref(hideActive);
        applyBodyClass(hideActive);
        renderBtn(btn, ctx.lang);
        ctx.ui.syncCursor();
      },
    });
    ctx.ui.syncCursor();
  }

  function teardown(ctx) {
    applyBodyClass(false);
    ctx.sidebar.unregisterButton("cursor_hide");
    var st = document.getElementById(STYLE_ID);
    if (st && st.parentNode) st.parentNode.removeChild(st);
    ctx.ui.syncCursor();
  }

  if (window.LumiNoxePlugins) {
    window.LumiNoxePlugins.register({
      id: "cursor_hide",
      icon: "🖱️",
      scope: "stream",
      order: 50,
      defaultEnabled: true,
      name: {
        "zh-CN": "隐藏本地鼠标",
        "zh-TW": "隱藏本地滑鼠",
        en: "Hide Local Cursor",
        ja: "ローカルカーソル非表示",
      },
      desc: {
        "zh-CN": "串流画布默认隐藏本机鼠标；打开侧边栏、任意二级菜单/弹窗或移出窗口时自动显示",
        "zh-TW": "串流畫布預設隱藏本機滑鼠；開啟側邊欄、任意二級選單/彈窗或移出視窗時自動顯示",
        en: "Hides local cursor on stream canvas; auto-shows on sidebar, popups, or outside viewport",
        ja: "配信画面でカーソルを隠し、サイドバー・メニュー表示や画面外で自動復帰",
      },
      setup: setup,
      teardown: teardown,
    });
  }
})();
