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
  const htmlRoot = document.documentElement;
  try { htmlRoot.dataset.lpTheme = localStorage.getItem("lp_theme") || "light"; } catch {}
  function themeLabel() {
    const dark = htmlRoot.dataset.lpTheme === "dark";
    const pair = LANG.startsWith("zh") ? ["暗色","明亮"] : LANG === "ja" ? ["ダーク","ライト"] : ["Dark","Light"];
    return dark ? "☀ " + pair[1] : "☾ " + pair[0];
  }
  function switchTheme(e, btn) {
    const mode = htmlRoot.dataset.lpTheme === "dark" ? "light" : "dark";
    htmlRoot.dataset.lpTheme = mode;
    try { localStorage.setItem("lp_theme", mode); } catch {}
    btn.textContent = themeLabel();
  }
  var theme = document.createElement("style");
  theme.id = "lp-paper-theme";
  theme.textContent = `
/* Load before host styles. Layered important rules override legacy plugin themes
   without changing visibility, input handling or the stream canvas. */
@layer lumiPaper {
  :root {
    --lp-paper:#f9f8f5; --lp-oat:#f0eee6; --lp-card:#fffefa; --lp-line:#e5e3db;
    --lp-ink:#292824; --lp-muted:#706e65; --lp-clay:#d97757; --lp-rust:#ad4f32;
    --lp-green:#34684f; --lp-sage:#e6efe7; --lp-peach:#faece4; --lp-red:#9f3d31;
    --lp-serif:Georgia,"Noto Serif SC","Songti SC",SimSun,"Yu Mincho",serif;
    --lp-shadow:0 8px 32px #33250d18;
  }
  body {font-family:system-ui,"Microsoft YaHei",sans-serif!important;text-shadow:none!important}
  :is(button,a,input,select):focus-visible {outline:2px solid var(--lp-clay)!important;outline-offset:2px}
  :is(#lp-plugin-mgr,#lp-net-diag-card,#lp-gyro-panel,#lp-mode-menu,#lp-afk-menu,#lp-tc-menu,#lp-tc-drawer,#lp-tc-editbar,#sidebar-parent,.modal-content,.context-menu-content,.notification-element,#lp-vkbd) {
    color:var(--lp-ink)!important;background:var(--lp-card)!important;border:1px solid var(--lp-line)!important;
    box-shadow:var(--lp-shadow)!important;border-radius:16px!important;backdrop-filter:none!important;text-shadow:none!important;
  }
  :is(#lp-plugin-backdrop,#lp-gyro-backdrop,#lp-net-diag-modal,.modal-background) {background:rgba(43,38,30,.36)!important;backdrop-filter:none!important}
  :is(#lp-plugin-mgr,#lp-gyro-panel,#lp-mode-menu,#lp-afk-menu,#lp-tc-menu,#lp-tc-drawer,#lp-tc-editbar,#sidebar-parent,#lp-vkbd,.modal-content,#lp-net-diag-card) :is(button,label,h3,p,b,.lp-mc-title,.lpg-label,.nd-title,.nd-v,.lp-plg-title) {
    color:var(--lp-ink)!important;text-shadow:none!important
  }
  :is(#lp-plugin-mgr,#lp-gyro-panel,#lp-net-diag-card) :is(h3,.nd-title) {font:700 19px var(--lp-serif)!important}
  :is(#lp-plugin-mgr,#lp-gyro-panel,#lp-mode-menu,#lp-afk-menu,#lp-tc-menu,#lp-tc-drawer,#lp-tc-editbar,#sidebar-parent,#lp-vkbd,.modal-content,#lp-net-diag-card) button,
  #lp-back-portal-btn,#lp-plugin-topbar-btn,html.lp-index #root button {
    border:1px solid #dbd7cb!important;background-color:var(--lp-paper)!important;color:var(--lp-ink)!important;
    text-shadow:none!important;box-shadow:none!important;transform:none!important;transition:background-color .15s,border-color .15s!important
  }
  :is(#lp-plugin-mgr,#lp-gyro-panel,#lp-mode-menu,#lp-afk-menu,#lp-tc-menu,#lp-tc-drawer,#lp-tc-editbar,#sidebar-parent,#lp-vkbd,.modal-content,#lp-net-diag-card) button:hover:enabled,
  html.lp-index #root button:hover:enabled {border-color:var(--lp-clay)!important;background-color:var(--lp-peach)!important}
  :is(#lp-plugin-mgr,#lp-gyro-panel,#lp-mode-menu,#lp-afk-menu,#lp-tc-menu,#lp-tc-editbar,#lp-vkbd,#sidebar-parent) button:is(.on,.active,.lp-on,[aria-pressed=true],[style*="rgba(14, 165, 233"]) {
    color:var(--lp-green)!important;background:var(--lp-sage)!important;border-color:#91ac99!important
  }
  #lp-plugin-mgr button.lp-plg-reload,#lp-gyro-panel button.lpg-cal-btn,#lp-tc-drawer button.lp-primary {
    color:white!important;background:var(--lp-rust)!important;border-color:transparent!important
  }
  :is(.lp-plg-item,.nd-box,.lpg-seg,#lp-mouse-feel-box,.lp-chip) {background:var(--lp-paper)!important;border-color:var(--lp-line)!important;color:var(--lp-ink)!important}
  :is(.lp-plg-sub,.lp-plg-desc,.lp-plg-ver,.lp-hint,.lp-mc-sub,.lpg-desc,.lpg-live,#lp-sb-ver,#lp-client-ver-badge,#lp-net-diag-card .nd-k) {color:var(--lp-muted)!important}
  .lp-plg-tag,#lp-client-ver-badge {background:var(--lp-peach)!important;border-color:#ead8cd!important;color:var(--lp-rust)!important}
  .lp-plg-tag.core,.lp-mc-chk {background:var(--lp-sage)!important;color:var(--lp-green)!important}
  :is(.lp-err,.lpg-warn,.lp-danger) {color:var(--lp-red)!important}
  :is(.lp-index,#sidebar-parent,#lp-tc-drawer,#lp-gyro-panel,.modal-content) :is(select,option,input:not([type=range],[type=checkbox],[type=radio]),.select-polyfill-display,.select-polyfill-options) {
    background:var(--lp-paper)!important;color:var(--lp-ink)!important;box-shadow:none!important;text-shadow:none!important;
    border:1px solid #dad6ca!important;border-radius:9px!important;font-family:inherit!important;min-width:0!important;box-sizing:border-box!important
  }
  input[type=range] {appearance:auto!important;accent-color:var(--lp-rust)!important;box-shadow:none!important;background:none!important;border:none!important}
  input[type=checkbox] {appearance:none!important;box-sizing:border-box!important;width:36px!important;height:21px!important;flex:none!important;
    border:0!important;box-shadow:none!important;border-radius:18px!important;background:#c5c1b7!important;position:relative!important}
  input[type=checkbox]:checked {background:var(--lp-rust)!important}
  input[type=checkbox]::after {content:""!important;width:15px;height:15px;position:absolute;top:3px!important;left:3px!important;
    background:white;border-radius:50%;transform:none!important;opacity:1!important;box-shadow:0 1px 3px #28201029}
  input[type=checkbox]:checked::after {transform:translateX(15px)!important}
  input:disabled {opacity:.54!important}

  /* Application library and pre-stream settings */
  .lp-index body,.lp-index body:before {background:var(--lp-paper)!important;color:var(--lp-ink)!important;font-size:14px!important}
  .lp-index #root {max-width:1160px;margin:auto;padding:0 3vw 42px}
  .lp-index #root :is(h1,h2,h3,.host-name,.app-name,label) {color:var(--lp-ink)!important;text-shadow:none!important;background:none!important;-webkit-text-fill-color:currentColor!important}
  .lp-index #root :is(h1,h2,h3) {font-family:var(--lp-serif)!important;letter-spacing:-.02em!important}
  .lp-index #root h1 {font-size:clamp(23px,3.4vw,34px)!important;margin:0!important}
  .lp-index .top-line {padding:26px 0 20px!important;border-bottom:1px solid var(--lp-line)}
  .lp-index .top-line-actions,.lp-index .actions-list {flex-wrap:wrap!important;align-items:center!important;gap:8px!important}
  .lp-index .actions-list {padding:16px 0!important}
  .lp-index #root button {font-size:13px!important;margin:0!important}
  .lp-index #root :is(.open-settings,.host-add,.logout-button,.admin-button) {background-color:#665f52!important;width:38px!important;height:38px!important;background-size:22px!important}
  .lp-index #root :is(.open-settings,.host-add,.logout-button,.admin-button):hover:enabled {background-color:var(--lp-rust)!important}
  .lp-index :is(.host-element,.app-element>div) {background:var(--lp-card)!important;color:var(--lp-ink)!important;border:1px solid var(--lp-line)!important;box-shadow:0 4px 16px #33250d08!important;border-radius:16px!important;transition:border-color .18s,box-shadow .18s,background-color .18s!important}
  .lp-index .host-element {width:214px!important;overflow:hidden!important}
  .lp-index .host-element:hover,.lp-index .app-element:hover>div {border-color:var(--lp-clay)!important;box-shadow:0 8px 24px #33250d14!important;background:#fffaf3!important}
  .lp-index .host-element>div {padding:16px 16px 14px!important;gap:12px!important;background:transparent!important;border:0!important;box-shadow:none!important}
  .lp-index .host-image {width:176px!important;height:112px!important;padding:20px 42px!important;box-sizing:border-box!important;object-fit:contain!important;border-radius:12px!important;background:linear-gradient(145deg,#4f483f 0%,#35312b 100%)!important;border:1px solid #5f574c!important;box-shadow:inset 0 1px 0 rgba(255,255,255,.1),0 4px 12px rgba(41,40,36,.12)!important;transform:none!important;transition:background .18s,border-color .18s!important}
  .lp-index .host-element:hover .host-image {background:linear-gradient(145deg,#b85839 0%,#8d3e25 100%)!important;border-color:var(--lp-clay)!important;transform:none!important;box-shadow:inset 0 1px 0 rgba(255,255,255,.14),0 6px 16px rgba(173,79,50,.22)!important}
  .lp-index .host-image-overlay {top:72px!important;width:30px!important;height:30px!important;padding:5px!important;box-sizing:border-box!important;border-radius:999px!important;background:rgba(159,61,49,.92)!important;box-shadow:0 2px 10px rgba(0,0,0,.32)!important}
  .lp-index .host-image-overlay:is([src=""],[src="null"],[src="undefined"],:not([src])) {display:none!important}
  .lp-index .host-name {font-size:14.5px!important;font-weight:700!important;letter-spacing:.01em!important;line-height:1.35!important;max-width:100%!important;overflow:hidden!important;text-overflow:ellipsis!important;white-space:nowrap!important}
  .lp-index .app-element>div {padding:10px 10px 12px!important;gap:8px!important}
  .lp-index .app-image {box-shadow:none!important;border-radius:12px!important;background:linear-gradient(155deg,#ece7dc 0%,#e0d9c8 100%)!important;border:1px solid var(--lp-line)!important}
  .lp-index .app-active .app-image {border-color:var(--lp-clay)!important;outline:2px solid var(--lp-clay)!important}
  html.lp-index #root #lp-back-portal-btn {background-color:#746554!important;width:36px!important;height:36px!important;background-size:21px!important}
  html.lp-index #root #lp-back-portal-btn:hover {background-color:var(--lp-rust)!important}
  html.lp-index #root [data-variant=back-button] {padding:8px 16px!important}
  .lp-index #root .settings > div:not([class]):has(>label) {padding:12px 14px;background:var(--lp-card);border:1px solid var(--lp-line);border-radius:13px;min-width:0}
  .lp-index #root .settings > div:not([class])>select {margin-left:10px}
  .lp-index #root .settings {width:100%!important;margin:0!important;padding:0!important;gap:12px 16px!important;background:none!important;box-shadow:none!important;border:0!important}
  .lp-index #root .settings h3 {font-size:21px!important;margin:14px 0 0!important;padding-bottom:9px!important;border-color:var(--lp-line)!important}
  .lp-index .settings :is(.input-div,.lp-mode-prof-bar,.lp-sun-topbar) {background:var(--lp-card)!important;border:1px solid var(--lp-line)!important;border-radius:13px!important;box-shadow:none!important;min-width:0!important}
  .lp-index .settings .input-div {padding:12px 14px!important;min-height:52px;box-sizing:border-box}
  .lp-index .settings .input-div:hover {border-color:#cfc7b7!important}
  .lp-index .settings label {font-size:13px!important;font-weight:500!important;line-height:1.55!important;overflow-wrap:anywhere;white-space:normal!important}
  .lp-index .settings :is(input[type=number],select,.select-polyfill-display) {padding:8px 10px!important;font-size:13px!important;appearance:auto!important}
  .lp-index .settings .lp-sun-topbar {background:var(--lp-oat)!important;padding:14px!important}
  .lp-index :is(.lp-sun-meta,.lp-sun-topbar,.lp-mode-prof-hint,.lp-mp-tag) {color:var(--lp-muted)!important}
  .lp-index .lp-mp-tag {padding:3px 7px!important;background:var(--lp-oat)!important}
  .lp-index :is(.lp-sun-badge.ok,.safe .lp-mp-summary,.mode-safe .lp-mp-panel-banner) {color:var(--lp-green)!important}
  .lp-index :is(.lp-sun-badge.err,.lp-sun-badge.warn,.lp-sun-mini-btn.danger) {color:var(--lp-red)!important}
  .lp-index #root .lp-mode-prof-btn {background:var(--lp-paper)!important;box-shadow:none!important;border-radius:13px!important;padding:16px!important;white-space:normal!important}
  .lp-index #root .lp-mode-prof-btn.active {background:var(--lp-peach)!important;border-color:var(--lp-clay)!important}
  .lp-index #root .lp-mode-prof-btn.active.safe {background:var(--lp-sage)!important;border-color:#7b9f88!important}
  .lp-index #root .lp-fps-subtab {background:var(--lp-card)!important;border:1px solid var(--lp-line)!important;border-radius:11px!important;padding:10px 13px!important;white-space:normal!important;color:var(--lp-ink)!important}
  .lp-index #root .lp-fps-subtab.active {background:var(--lp-peach)!important;border-color:var(--lp-clay)!important}
  .lp-index #root .lp-fps-subtab.active.sub-p2p {background:var(--lp-sage)!important;border-color:#7b9f88!important}
  .lp-index .lp-fps-subtitle {color:var(--lp-ink)!important;font-weight:700!important}
  .lp-index .lp-fps-subsum {color:var(--lp-rust)!important}
  .lp-index .lp-fps-subtab.sub-p2p .lp-fps-subsum,.lp-index .lp-fps-subpanel.sub-p2p .lp-mp-panel-banner {color:var(--lp-green)!important}
  .lp-index .lp-fps-subpanel.sub-p2p .lp-bitrate-range-pill {background:var(--lp-sage)!important;border-color:#bdd3c4!important;color:var(--lp-green)!important}
  .lp-index .lp-mp-title {color:var(--lp-ink)!important;font:700 18px var(--lp-serif)!important}
  .lp-index :is(.lp-mp-summary,.lp-mp-panel-banner,.lp-mp-badge,.lp-bitrate-range-pill,.lp-help-q) {color:var(--lp-rust)!important}
  .lp-index .safe .lp-mp-badge,.lp-index .safe .lp-mp-summary,.lp-index .mode-safe .lp-mp-panel-banner {color:var(--lp-green)!important}
  .lp-index :is(.lp-mp-badge,.lp-bitrate-range-pill,.lp-help-q) {background:#fffaf5!important;border:1px solid #e5d5ca!important}
  .lp-index .lp-mode-prof-panel {background:var(--lp-paper)!important;border-color:var(--lp-line)!important}
  .lp-index #lp-help-tooltip {background:#36352f!important;color:#fffefa!important;border-color:transparent!important;box-shadow:var(--lp-shadow)!important}
  .settings > .input-div.lp-native-video-hidden {display:none!important}
  @media(max-width:720px){
    .lp-index .top-line {gap:12px!important;padding:18px 0 12px!important}
    .lp-index .top-line-actions {flex-basis:100%!important;justify-content:flex-end!important}
    .lp-index #lp-client-ver-badge {margin:0!important;font-size:11px!important}
    .lp-index #root .settings,.lp-index .lp-mode-prof-tabs,.lp-index .lp-fps-subtabs,.lp-index .lp-mode-prof-panel.active,.lp-index .lp-fps-subpanel.active {grid-template-columns:minmax(0,1fr)!important}
    .lp-index #root .lp-mode-prof-btn {padding:11px!important}
  }

  /* Compact controls over live video */
  .lp-plg-sig,#lp-vkbd-bar,#lp-vkbd-bar .vk-title,#lp-nd-status,#lp-net-diag-card .nd-box>div[style*="color:#94a3b8"] {color:var(--lp-muted)!important}
  .lp-plg-sig.updated {color:var(--lp-green)!important}
  #lp-vkbd .vk-key,#lp-vkbd .vk-leds {background:var(--lp-paper)!important;border-color:#d7d1c4!important;color:var(--lp-ink)!important}
  #lp-vkbd .vk-mod,#lp-vkbd .vk-fn {background:var(--lp-oat)!important}
  #lp-vkbd .vk-sub {color:var(--lp-muted)!important}
  #lp-vkbd .vk-pressed,#lp-vkbd .vk-pressed .vk-sub {color:white!important;background:var(--lp-rust)!important}
  #lp-vkbd .vk-led.on {color:var(--lp-green)!important}
  #lp-vkbd .vk-led.on i {background:var(--lp-green)!important;box-shadow:none!important}
  #sidebar-parent :is(select,.select-polyfill-display) {font-size:12px!important}
  #sidebar-parent button[data-lp-cursor-btn] {font-size:11px!important}
  #sidebar-parent .sidebar-stream-buttons button {padding-inline:3px!important}
  #sidebar-root .sidebar-background {background:transparent!important;box-shadow:none!important;border:none!important;backdrop-filter:none!important}
  #sidebar-root .sidebar-content {width:244px!important;max-width:244px!important;scrollbar-color:#c2b9aa transparent!important}
  #sidebar-root .sidebar-stream-buttons {grid-template-columns:repeat(2,minmax(0,1fr))!important}
  #sidebar-parent button[data-lp-native-exit] {background:#f8e6df!important;color:var(--lp-red)!important;border-color:#e8c9bb!important}
  #lp-mouse-feel-box :is(div,span),#sidebar-parent label {color:var(--lp-ink)!important}
  #lp-sidebar-handle,#lp-tc-ball {background:#fffaf1eb!important;color:var(--lp-rust)!important;border-color:#d6cbbb!important;box-shadow:none!important;backdrop-filter:none!important}
  #lp-sidebar-handle:hover {background:var(--lp-peach)!important}
  #lp-stats-hud {font-variant-numeric:tabular-nums!important;background:rgba(39,38,34,.91)!important;border:1px solid #fff3!important;box-shadow:none!important;backdrop-filter:none!important;border-radius:13px!important}
  #lp-stats-hud :is(.lp-k,.lp-sub) {color:#e1dccf!important}
  #lp-stats-hud .lp-good {color:#abdab2!important}
  #lp-stats-hud .lp-warn {color:#ffc192!important}
  #lp-stats-hud .lp-diag-trig,#lp-hud-traffic {background:#fff1!important;color:#ffd5ba!important;border-color:#fff3!important;border-radius:6px!important;padding:2px 5px!important}
  #lp-stats-hud .lp-diag-trig {margin:0!important;box-shadow:none!important}
  #lp-stats-hud {cursor:auto!important;box-sizing:border-box!important}
  #lp-self-index-banner {background:#f7e6dc!important;color:var(--lp-red)!important;box-shadow:var(--lp-shadow)!important;border-color:#dbbaaa!important;backdrop-filter:none!important}
  #lp-kicked-overlay {backdrop-filter:none!important}
  #lp-net-diag-modal {padding-top:var(--lp-diag-top,12px)!important}
  #lp-net-diag-card {box-sizing:border-box!important;max-height:100%!important;width:min(560px,96vw)!important;line-height:1.55!important;font-variant-numeric:tabular-nums}
  #lp-net-diag-card :is(.lp-good,.nd-v.lp-good) {color:var(--lp-green)!important}
  #lp-net-diag-card :is(.lp-warn,.nd-v.lp-warn,.nd-v.lp-bad,.lp-bad) {color:var(--lp-red)!important}
  #lp-net-diag-card .lp-sub {color:var(--lp-muted)!important}
  #lp-net-diag-card .nd-box {padding:12px!important}
  #lp-net-diag-card .nd-box>.nd-k:first-child {color:var(--lp-rust)!important}
  #lp-net-diag-card .nd-btn {margin:0!important}
  #lp-net-diag-card .nd-row {overflow-wrap:anywhere}
  #lp-net-diag-card .nd-grid {grid-template-columns:repeat(2,minmax(0,1fr))!important}
  #lp-nd-traffic .nd-meter {display:flex;height:6px;background:var(--lp-line);border-radius:6px;overflow:hidden;margin:8px 0}
  #lp-nd-traffic .nd-meter i:first-child {background:var(--lp-clay)}
  #lp-nd-traffic .nd-meter i:last-child {background:#669378}
  :is(#lp-stream-gate-overlay,#lp-self-stream-block,#lp-idle-disconnect-overlay,#lp-kicked-overlay) {
    background:var(--lp-paper)!important;color:var(--lp-ink)!important;overflow:auto!important;box-sizing:border-box;cursor:auto!important
  }
  :is(#lp-stream-gate-overlay,#lp-self-stream-block,#lp-idle-disconnect-overlay,#lp-kicked-overlay)>div:first-child {
    background:var(--lp-card)!important;border:1px solid var(--lp-line)!important;box-shadow:var(--lp-shadow)!important;border-radius:20px!important;margin:auto;box-sizing:border-box
  }
  :is(#lp-stream-gate-overlay,#lp-self-stream-block,#lp-idle-disconnect-overlay,#lp-kicked-overlay) :is(h1,h2,h3) {color:var(--lp-ink)!important;text-shadow:none!important;font:700 23px var(--lp-serif)!important}
  :is(#lp-stream-gate-overlay,#lp-self-stream-block,#lp-idle-disconnect-overlay,#lp-kicked-overlay) p {color:var(--lp-muted)!important;line-height:1.8!important}
  :is(#lp-stream-gate-overlay,#lp-self-stream-block,#lp-idle-disconnect-overlay,#lp-kicked-overlay) button {
    background:var(--lp-oat)!important;color:var(--lp-ink)!important;border:0!important;box-shadow:none!important;margin:0!important
  }
  :is(#lp-stream-gate-overlay,#lp-self-stream-block,#lp-idle-disconnect-overlay,#lp-kicked-overlay) button:last-child {background:var(--lp-rust)!important;color:white!important}
  :is(#lp-core-toast,#lp-esc-hold-pill,#lp-afk-pill,#lp-p2p-upgrade-pill,#lp-turn-fallback-pill,#lp-idr-pill,#lp-idle-warn-pill,#lp-gm-relock-hint) {
    background:#34312bf5!important;color:#fff8ef!important;border-color:#ffffff35!important;box-shadow:none!important;backdrop-filter:none!important
  }
  #lp-esc-hold-bar {background:var(--lp-clay)!important}
  :root[data-lp-theme=dark] {
    color-scheme:dark;--lp-paper:#14191e;--lp-oat:#29323b;--lp-card:#1e252c;--lp-line:#414c57;
    --lp-ink:#f5efe6;--lp-muted:#bbc2ca;--lp-clay:#f09b78;--lp-rust:#e98968;
    --lp-green:#98dfb8;--lp-sage:#233d36;--lp-peach:#482f29;--lp-red:#ffa29b
  }
  html #lp-tc-ball,html #lp-sidebar-handle{background:var(--lp-card)!important;opacity:.68}
  html #lp-tc-ball:hover,html #lp-sidebar-handle:hover{opacity:1}
  html :is(#lp-tc-menu,#lp-mode-menu,#lp-afk-menu,#sidebar-parent,#lp-tc-drawer){
    background:var(--lp-card)!important;backdrop-filter:none!important
  }
  #lp-confirm-backdrop{position:fixed;inset:0;z-index:99999;background:rgba(17,24,39,.56);display:flex;align-items:center;justify-content:center;padding:16px;box-sizing:border-box;pointer-events:auto;touch-action:none}
  #lp-confirm{position:relative;width:min(380px,calc(100vw - 32px));max-width:100%;box-sizing:border-box;background:var(--lp-card);color:var(--lp-ink);padding:22px;border:1px solid var(--lp-line);border-radius:18px;box-shadow:0 18px 48px rgba(0,0,0,.36);pointer-events:auto;touch-action:manipulation;font-family:inherit}
  #lp-confirm p{width:100%;margin:0 0 18px;font-size:15.5px;font-weight:700;line-height:1.45;color:var(--lp-ink)}
  #lp-confirm .lp-confirm-actions,html #lp-tc-drawer .lp-dfoot{display:flex;flex-wrap:wrap;justify-content:flex-end;gap:12px}
  #lp-confirm button,#lp-theme-btn{border-radius:11px;background:var(--lp-oat);color:var(--lp-ink);border:1px solid var(--lp-line);padding:11px 16px;min-height:46px;font-size:14.5px;font-weight:600;cursor:pointer;touch-action:manipulation;-webkit-tap-highlight-color:transparent}
  #lp-confirm .lp-confirm-actions button{flex:1 1 120px}
  #lp-confirm button.lp-confirm-ok,html #lp-tc-drawer button.lp-danger,html #lp-tc-editbar #lpe-rst,html #sidebar-parent button.lp-interrupt{
    color:#fffefa!important;border-color:transparent!important;background:#c04835!important;font-weight:700!important
  }
  html #lp-tc-drawer button.lp-danger,html #lp-tc-editbar #lpe-rst,html #sidebar-parent button.lp-interrupt{
    color:var(--lp-red)!important;border-color:currentColor!important;background:transparent!important
  }
  html #lp-tc-drawer button.lp-danger{flex-basis:100%}
  html #lp-tc-editbar.open{display:grid;grid-template-columns:repeat(4,auto);gap:12px}
  html #lp-tc-editbar summary{cursor:pointer;min-width:48px;min-height:48px;display:grid;place-items:center}
  html #lp-tc-editbar details[open] button{display:block;width:100%;margin-top:12px}
  html #lp-tc-editbar details{grid-column:3;grid-row:1}
  html #lp-tc-editbar #lpe-snap{grid-column:1;grid-row:2}
  html #lp-tc-editbar #lpe-done{grid-row:1}
  html #lp-tc-editbar #lpe-done{grid-column:4}
  html #lp-tc-menu .lp-g2,html #lp-afk-menu .lp-g2{gap:12px;margin-bottom:12px}
  html body :is(#sidebar-parent,#lp-confirm,#lp-tc-menu,#lp-tc-drawer,#lp-plugin-mgr,#lp-gp-pop,#lp-tc-editbar) :focus{
    outline:3px solid var(--lp-clay)!important;outline-offset:2px!important
  }
  button:active{filter:brightness(.78)}
  button:disabled,button[aria-busy=true]{opacity:.55;cursor:wait}
  #lp-actions{position:fixed;bottom:calc(16px + env(safe-area-inset-bottom));left:50%;transform:translateX(-50%);font:12px system-ui;color:white;background:#101828ac;padding:5px 12px;border-radius:16px;pointer-events:none;z-index:89000;white-space:nowrap}
  @media(max-width:600px) and (orientation:portrait){
    :is(#lp-tc-menu,#lp-mode-menu,#lp-afk-menu,#lp-tc-editbar,#lp-tc-drawer,#lp-confirm,#lp-gp-pop,#sidebar-parent) button{min-height:42px!important}
    html :is(#lp-tc-menu,#lp-mode-menu,#lp-afk-menu,#lp-tc-drawer).open{
      top:auto!important;left:0!important;bottom:0!important;transform:none!important;width:100%!important;max-width:none!important;
      box-sizing:border-box;margin:0;max-height:85dvh!important;overflow:auto;padding-bottom:calc(16px + env(safe-area-inset-bottom))!important
    }
    #lp-confirm{width:min(420px,calc(100vw - 24px))!important}
  }
  @media(max-width:540px){
    .lp-index .settings .input-div:has(>#lp-set-conn-pref) {flex-wrap:wrap!important}
    .lp-index #root .settings #lp-set-conn-pref {width:100%!important;max-width:none!important}
    #lp-net-diag-card .nd-title {font-size:16px!important}
    #lp-stats-hud .lp-line {gap:3px!important;justify-content:flex-start!important}
    #lp-stats-hud .lp-diag-trig {flex-shrink:0!important;order:-1;margin:0!important}
    #lp-net-diag-card .nd-grid {grid-template-columns:minmax(0,1fr)!important}
    #lp-net-diag-card .nd-actions {gap:4px!important}
  }
}
`;
  (document.head || document.documentElement).appendChild(theme);

  var IS_STREAM = /\/stream\.html$/i.test(PATH);
  if (!IS_STREAM) document.documentElement.classList.add("lp-index");
  var IS_INDEX = !IS_STREAM && (/^\/n\/[^/]+\/?(?:index\.html)?$/i.test(PATH) || /^\/(?:index\.html)?$/i.test(PATH));
  var IS_LAN = /^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.|127\.|localhost$|\[?::1\]?$)/i.test(location.hostname || "");
  var IS_ANDROID = /Android/i.test(navigator.userAgent || "") ||
    Boolean(navigator.userAgentData && navigator.userAgentData.platform === "Android");
  var IS_TOUCH = (navigator.maxTouchPoints > 0) ||
    Boolean(window.matchMedia && window.matchMedia("(pointer: coarse)").matches);

  // Ensure display cutout / notch edge-to-edge full bleed on mobile viewports (no black side strips)
  (function ensureViewportFitCover() {
    if (!IS_ANDROID && !IS_TOUCH) return;
    try {
      var head = document.head || document.documentElement;
      if (!head) return;
      var meta = document.querySelector('meta[name="viewport"]');
      if (!meta) {
        meta = document.createElement("meta");
        meta.name = "viewport";
        meta.content = "width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no, viewport-fit=cover";
        head.appendChild(meta);
      } else {
        var c = String(meta.getAttribute("content") || "");
        if (!/viewport-fit\s*=\s*cover/i.test(c)) {
          meta.setAttribute("content", c ? (c + ", viewport-fit=cover") : "width=device-width, initial-scale=1.0, viewport-fit=cover");
        }
      }
    } catch (_ve) {}
  })();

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
  function setupNavigation() {
    const hint = document.createElement("div");
    hint.id = "lp-actions";
    hint.hidden = true;
    document.body.append(hint);
    let device = matchMedia("(pointer:coarse)").matches ? "touch" : "mouse";
    function panel() {
      return document.querySelector("#lp-confirm") ||
        document.querySelector("#lp-net-diag-modal.open,#lp-tc-drawer.open,#lp-tc-menu.open,#lp-gp-pop.open,#lp-afk-menu.open,#lp-mode-menu.open,#lp-plugin-mgr.open,#lp-gyro-panel.open") ||
        (isSidebarOpen() && document.querySelector("#sidebar-parent"));
    }
    function syncHint() {
      const box = panel();
      hint.hidden = !box || device === "touch";
      if (hint.hidden) return;
      const zh = LANG.startsWith("zh");
      hint.textContent = device === "pad" ? (zh ? "A 确认 · B 返回 · 十字键选择" : "A Select · B Back · D-Pad Move")
        : (zh ? "Enter 确认 · Esc 返回 · 方向键选择" : "Enter Select · Esc Back · Arrows Move");
    }
    function show(type) {
      if (type !== device) device = type;
      syncHint();
    }
    window.addEventListener("pointerdown", e => show(e.pointerType), true);
    function move(container,key) {
      const controls = [...container.querySelectorAll("button:enabled,input:enabled,select:enabled,summary,a[href],[tabindex='0']")].filter(b=>b.getClientRects().length);
      const current = document.activeElement;
      if (!controls.includes(current)) return controls[0]?.focus();
      const center = b => {const r=b.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]};
      const [x,y] = center(current);
      const horizontal = key==="Left" || key==="Right";
      const sign = key==="Left" || key==="Up" ? -1 : 1;
      let best, distance=Infinity;
      for (const b of controls) {
        const [u,v] = center(b);
        const along = sign*(horizontal ? u-x : v-y);
        const cross = horizontal ? v-y : u-x;
        const score = Math.hypot(along,cross*2);
        if (along>1 && score<distance) {best=b;distance=score}
      }
      best?.focus();
    }
    function page(step) {
      const tabs = [...document.querySelectorAll("#lp-tc-menu.open,#lp-mode-menu.open,#lp-afk-menu.open")];
      if (!tabs.length) return false;
      const ids = ["lp-tc-menu","lp-mode-menu","lp-afk-menu"];
      const next = ids[(ids.indexOf(tabs[0].id)+step+3)%3];
      window.dispatchEvent(new CustomEvent("lp-page",{detail:next}));
      return true;
    }
    window.addEventListener("keydown",e=>{
      if (!e.isTrusted || e.altKey || e.ctrlKey || e.metaKey) return;
      const box=panel();
      // Never intercept Tab or any game key when no local overlay/sidebar is open!
      if (!box) { if (!hint.hidden) hint.hidden = true; return; }
      show("keys");
      if (box.id==="lp-confirm" && e.key==="Escape") {
        e.preventDefault();e.stopImmediatePropagation();if (typeof box.__lpClose === "function") box.__lpClose(false);syncHint();return;
      }
      if (e.target.matches?.("input,textarea,select,[contenteditable=true]")) return;
      if (box.id==="lp-confirm" && e.key==="Tab") return;
      if (e.key==="Tab" && box.id==="sidebar-parent") closeMoonlightSidebar();
      else if (e.key.startsWith("Arrow")) move(box,e.key.slice(5));
      else if (["KeyQ","KeyE"].includes(e.code) && box.id!=="lp-confirm" && page(e.code==="KeyQ"?-1:1)) {}
      else if (["Enter"," "].includes(e.key) && box.contains(document.activeElement)) {
        if (!e.repeat) document.activeElement.click();
      } else return;
      e.preventDefault();e.stopImmediatePropagation();
      syncHint();
    },true);
    function showConfirmModal(opts) {
      const o = opts || {};
      if (document.getElementById("lp-confirm-backdrop") || document.getElementById("lp-confirm")) {
        return Promise.resolve(false);
      }
      try {
        if (document.pointerLockElement && document.exitPointerLock) document.exitPointerLock();
      } catch (_e) {}

      const backdrop = document.createElement("div");
      backdrop.id = "lp-confirm-backdrop";
      backdrop.setAttribute("data-lp-popup", "1");

      const box = document.createElement("div");
      box.id = "lp-confirm";
      box.setAttribute("data-lp-popup", "1");
      box.setAttribute("role", "dialog");
      box.setAttribute("aria-modal", "true");

      const msgEl = document.createElement("p");
      msgEl.textContent = String(o.message || "");

      const actions = document.createElement("div");
      actions.className = "lp-confirm-actions";

      const cancelBtn = document.createElement("button");
      cancelBtn.type = "button";
      cancelBtn.textContent = String(o.cancelText || (LANG.startsWith("zh") ? "取消" : "Cancel"));

      const okBtn = document.createElement("button");
      okBtn.type = "button";
      okBtn.className = "lp-confirm-ok";
      okBtn.textContent = String(o.okText || (LANG.startsWith("zh") ? "确认" : "Confirm"));

      actions.append(cancelBtn, okBtn);
      box.append(msgEl, actions);
      backdrop.appendChild(box);

      // Isolate ALL touch/pointer/mouse/key events from reaching Moonlight's document listeners
      // (fixes mobile click swallow AND click-through into the remote stream).
      const isolateEvs = [
        "touchstart", "touchmove", "touchend", "touchcancel",
        "pointerdown", "pointermove", "pointerup", "pointercancel",
        "mousedown", "mouseup", "mousemove", "wheel", "contextmenu",
        "click", "dblclick", "keydown", "keyup", "keypress",
      ];
      isolateEvs.forEach((evName) => {
        backdrop.addEventListener(evName, (ev) => {
          ev.stopPropagation();
          // Block synthetic stream/scroll activation when tapping empty backdrop, while allowing button clicks
          if (ev.target === backdrop && (evName === "touchstart" || evName === "pointerdown" || evName === "mousedown")) {
            ev.preventDefault();
          }
        });
      });

      const mount = () => {
        const host = (document.fullscreenElement && document.fullscreenElement.append) ? document.fullscreenElement : document.body;
        if (host && backdrop.parentNode !== host) {
          host.append(backdrop);
        }
      };
      mount();

      const onFsChange = () => {
        if (backdrop.isConnected) mount();
      };
      document.addEventListener("fullscreenchange", onFsChange);
      syncUiCursor();

      return new Promise((resolve) => {
        let settled = false;
        const finish = (accepted) => {
          if (settled) return;
          settled = true;
          document.removeEventListener("fullscreenchange", onFsChange);
          backdrop.remove();
          syncUiCursor();
          syncHint();
          resolve(Boolean(accepted));
        };
        box.__lpClose = finish;

        cancelBtn.addEventListener("click", (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
          finish(false);
        });
        okBtn.addEventListener("click", (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
          finish(true);
        });
        try { cancelBtn.focus({ preventScroll: true }); } catch (_e) {}
        syncHint();
      });
    }
    window.__LP_SHOW_CONFIRM__ = showConfirmModal;

    const approved = new WeakSet();
    window.addEventListener("click", e => {
      const btn = e.target.closest?.("#sidebar-parent button");
      if (!btn || approved.has(btn) || (!btn.matches("[data-lp-native-exit='1']") && !/^(exit|quit|disconnect|退出|断开|斷開|終了|切断|salir)/i.test(btn.textContent.trim()))) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      const approveClick = () => {
        const targetBtn = btn.isConnected ? btn : document.querySelector("#sidebar-parent [data-lp-native-exit='1']");
        if (targetBtn && targetBtn.isConnected) {
          approved.add(targetBtn);
          try { targetBtn.click(); } finally { approved.delete(targetBtn); }
          return;
        }
        try {
          const br = window.__LP_STREAM_BRIDGE__;
          if (br && br.stream && typeof br.stream.stop === "function") {
            Promise.resolve(br.stream.stop()).finally(() => { window.location.replace("./"); });
            return;
          }
        } catch (_e) {}
        window.location.replace("./");
      };
      showConfirmModal({
        message: btn.textContent.trim() + "?",
        cancelText: LANG.startsWith("zh") ? "取消" : "Cancel",
        okText: btn.textContent.trim(),
      }).then((accepted) => {
        if (accepted) approveClick();
      });
    }, true);
    let previous = [];
    let lastPadBox = null;
    setInterval(()=>{
      if (document.hidden || !document.hasFocus()) return;
      const box=panel();
      if (!box) {
        if (!hint.hidden) hint.hidden = true;
        previous = [];
        lastPadBox = null;
        return;
      }
      syncHint();
      const pad = Array.from(navigator.getGamepads?.() || []).find(p=>p && p.mapping==="standard" && !p.id.includes("LumiNoxe Virtual"));
      if (!pad) {previous=[];lastPadBox=box;return}
      const now=pad.buttons.map(b=>b.pressed);
      now[12] ||= pad.axes[1]<-.6; now[13] ||= pad.axes[1]>.6;
      now[14] ||= pad.axes[0]<-.6; now[15] ||= pad.axes[0]>.6;
      if (box !== lastPadBox) {
        lastPadBox = box;
        previous = now;
        return;
      }
      const key=now.findIndex((v,i)=>v&&!previous[i]);
      previous=now;
      if (key<0) return;
      show("pad");
      if (key===1) {
        if (box.id==="lp-confirm" && typeof box.__lpClose === "function") box.__lpClose(false);
        else if (box.id==="lp-net-diag-modal") box.classList.remove("open");
        else if (box.id==="sidebar-parent") closeMoonlightSidebar();
        else if (mgrOpen) closeManager();
        else closeAllPopups();
      } else if (key>=12 && key<=15) move(box,["Up","Down","Left","Right"][key-12]);
      else if (key===0 && box.contains(document.activeElement)) document.activeElement.click();
      else if (box.id!=="lp-confirm" && (key===4 || key===5)) page(key===4?-1:1);
    },80);
  }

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
    // Keep sidebar buttons clean without corner serial badges; full plugin hashes remain visible in Plugin Manager.
    if (!btn || !pluginId) return;
    var oldTag = btn.querySelector(".lp-btn-sig");
    if (oldTag && oldTag.parentNode) oldTag.parentNode.removeChild(oldTag);
    var sig = getPluginSig(pluginId);
    if (!sig) return;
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
      /* Unified LumiNoxe compact sidebar shell (single source of truth; mobile-scrollable & strictly prevents overflow) */
      "#sidebar-root .sidebar-content{padding:8px !important;border-radius:10px !important;width:244px !important;max-width:244px !important;" +
      "max-height:calc(100vh - 16px) !important;max-height:calc(100dvh - 16px) !important;box-sizing:border-box !important;" +
      "overflow-x:hidden !important;overflow-y:auto !important;overscroll-behavior:contain !important;-webkit-overflow-scrolling:touch !important;" +
      "touch-action:pan-y !important;scrollbar-width:thin;scrollbar-color:rgba(56,189,248,0.45) transparent;}" +
      "#sidebar-root .sidebar-content::-webkit-scrollbar{width:4px;}" +
      "#sidebar-root .sidebar-content::-webkit-scrollbar-track{background:transparent;}" +
      "#sidebar-root .sidebar-content::-webkit-scrollbar-thumb{background:rgba(56,189,248,0.45);border-radius:999px;}" +
      "#sidebar-root .sidebar-content *{touch-action:pan-y !important;}" +
      "#sidebar-root .sidebar-content input[type='range']{touch-action:pan-x !important;}" +
      "#sidebar-root .sidebar-stream{width:100% !important;max-width:100% !important;box-sizing:border-box !important;}" +
      "#sidebar-root .sidebar-stream-buttons{display:grid !important;grid-template-columns:minmax(0,1fr) minmax(0,1fr) !important;gap:5px !important;margin-bottom:6px !important;width:100% !important;box-sizing:border-box !important;}" +
      "#sidebar-root .sidebar-stream-buttons button{width:100% !important;}" +
      "#sidebar-root .sidebar-stream button{min-width:0 !important;max-width:100% !important;box-sizing:border-box !important;" +
      "font-size:12px !important;font-weight:600 !important;padding:6px 6px !important;margin:0 !important;" +
      "min-height:30px !important;border-radius:7px !important;border-width:1px !important;box-shadow:none !important;line-height:1.2 !important;" +
      "white-space:nowrap !important;overflow:hidden !important;text-overflow:ellipsis !important;transform:none !important;}" +
      "#sidebar-root .sidebar-stream button:hover{transform:none !important;box-shadow:none !important;}" +
      "#sidebar-root .sidebar-stream label{font-size:11px !important;margin:4px 0 2px !important;display:block !important;color:#cbd5e1 !important;}" +
      "#sidebar-root .sidebar-stream select,#sidebar-root .sidebar-stream .select-polyfill-display{font-size:12px !important;padding:4px 7px !important;margin:0 0 4px !important;max-width:none !important;width:100% !important;box-sizing:border-box !important;border-radius:6px !important;border-width:1px !important;}" +
      "@media (max-height:540px){" +
      "#sidebar-root .sidebar-content{padding:6px !important;width:244px !important;max-width:244px !important;}" +
      "#sidebar-root .sidebar-stream-buttons{gap:4px !important;margin-bottom:4px !important;}" +
      "#sidebar-root .sidebar-stream button{font-size:11.5px !important;padding:4px 5px !important;min-height:26px !important;}" +
      "#sidebar-root .sidebar-stream label{font-size:10.5px !important;margin:3px 0 1px !important;}" +
      "#sidebar-root .sidebar-stream select,#sidebar-root .sidebar-stream .select-polyfill-display{font-size:11.5px !important;padding:3px 6px !important;margin:0 0 3px !important;}" +
      "}" +
      "#sidebar-root button[data-lp-legacy-hidden='1']{display:none !important;}" +
      "#sidebar-root button[data-lp-native-exit='1']{grid-column:1 / -1 !important;" +
      "border-color:rgba(248,113,113,0.55) !important;background:rgba(127,29,29,0.38) !important;color:#fecaca !important;}" +
      "#sidebar-root button[data-lp-native-exit='1']:hover{border-color:rgba(248,113,113,0.88) !important;background:rgba(153,27,27,0.55) !important;}" +
      ".lp-btn-sig{display:none !important;}";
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
        b.title = "F11";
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
            if (!exitBtn.classList.contains("lp-interrupt")) exitBtn.classList.add("lp-interrupt");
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
    if (needsReorder && !sidebarPointerDown) {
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
    ["pointerdown", "pointerup", "mousedown", "mouseup", "touchstart", "touchmove", "touchend", "touchcancel"].forEach(function (evName) {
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
    var bestObjFit = "";
    for (var i = 0; i < nodes.length; i++) {
      var cand = nodes[i];
      var candFit = "";
      try {
        var cs = getComputedStyle(cand);
        if (cs.display === "none" || cs.visibility === "hidden") continue;
        candFit = String(cs.objectFit || "").toLowerCase();
      } catch (_e) {}
      var cr = cand.getBoundingClientRect();
      if (!cr || cr.width < 16 || cr.height < 16) continue;
      var area = cr.width * cr.height;
      if (area > bestArea) {
        bestArea = area;
        el = cand;
        r = cr;
        bestObjFit = candFit;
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
    if (iw > 0 && ih > 0 && bestObjFit !== "fill" && bestObjFit !== "cover") {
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
    if (!IS_STREAM || sidebarPointerDown) return;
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
        } else if (panelH >= vh - 16) {
          // Short viewport (e.g. Android landscape): keep scrollable sidebar centered from top:8px to bottom:8px
          midY = Math.round(vh / 2);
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
        hx = open ? Math.min(vw - 26, left + (panelW || 244)) : left;
        hy = Math.max(32, Math.min(vh - 32, midY));
      } else if (edge === "right") {
        var streamRightX = vw - right;
        hx = open ? Math.max(26, streamRightX - (panelW || 244)) : streamRightX;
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

  var sidebarPointerDown = false;

  // Isolate #sidebar-root from stream.js document-level mouse/pointer/wheel/touch listeners
  // so clicking or dragging sidebar buttons/selects/sliders NEVER passes through to the remote game
  // and NEVER triggers stream.js document.onMouseButtonDown's e.preventDefault() / focusInput()!
  function isolateSidebarRoot(sr) {
    if (!sr || sr.dataset.lpEventsIsolated === "1") return;
    sr.dataset.lpEventsIsolated = "1";
    sr.addEventListener("pointerdown", function () {
      if (!sr.classList.contains("sidebar-show")) return;
      sidebarPointerDown = true;
      exitAnyPointerLock();
    }, true);
    sr.addEventListener("mousedown", function () {
      if (!sr.classList.contains("sidebar-show")) return;
      sidebarPointerDown = true;
      exitAnyPointerLock();
    }, true);
    var clearDown = function () { sidebarPointerDown = false; };
    window.addEventListener("pointerup", clearDown, true);
    window.addEventListener("pointercancel", clearDown, true);
    window.addEventListener("mouseup", clearDown, true);
    window.addEventListener("blur", clearDown);
    [
      "mousedown", "mouseup", "mousemove",
      "pointerdown", "pointerup", "pointermove",
      "click", "dblclick", "contextmenu"
    ].forEach(function (evName) {
      sr.addEventListener(evName, function (e) {
        if (!sr.classList.contains("sidebar-show")) return;
        e.stopPropagation();
      });
    });
    // Passive wheel isolation so PC mouse wheel scrolls .sidebar-content smoothly
    sr.addEventListener("wheel", function (e) {
      if (!sr.classList.contains("sidebar-show")) return;
      e.stopPropagation();
    }, { passive: true });

    // Dedicated Android/iOS touch-drag vertical scroll inside .sidebar-content
    // (works reliably even when the swipe starts on a <button> or inside a transformed fixed overlay,
    // while leaving horizontal <input type="range"> drags and normal taps untouched!)
    var scDrag = { active: false, dragged: false, startY: 0, startTop: 0, lastDragEndAt: 0 };
    sr.addEventListener("touchstart", function (e) {
      if (!sr.classList.contains("sidebar-show")) return;
      e.stopPropagation();
      if (!e.touches || e.touches.length !== 1) {
        scDrag.active = false;
        return;
      }
      var tgt = e.target;
      if (tgt && tgt.tagName === "INPUT" && tgt.type === "range") {
        scDrag.active = false;
        return;
      }
      var sc = sr.querySelector(".sidebar-content");
      if (!sc || sc.scrollHeight <= sc.clientHeight + 2) {
        scDrag.active = false;
        return;
      }
      scDrag.active = true;
      scDrag.dragged = false;
      scDrag.startY = e.touches[0].clientY;
      scDrag.startTop = sc.scrollTop;
    }, { passive: true });

    sr.addEventListener("touchmove", function (e) {
      if (!sr.classList.contains("sidebar-show")) return;
      e.stopPropagation();
      if (!scDrag.active || !e.touches || e.touches.length !== 1) return;
      var sc = sr.querySelector(".sidebar-content");
      if (!sc) return;
      var dy = e.touches[0].clientY - scDrag.startY;
      if (!scDrag.dragged && Math.abs(dy) > 6) {
        scDrag.dragged = true;
      }
      if (scDrag.dragged) {
        sc.scrollTop = scDrag.startTop - dy;
        e.preventDefault();
      }
    }, { passive: false });

    var endTouchDrag = function (e) {
      if (!sr.classList.contains("sidebar-show")) return;
      e.stopPropagation();
      if (scDrag.dragged) scDrag.lastDragEndAt = Date.now();
      scDrag.active = false;
      scDrag.dragged = false;
    };
    sr.addEventListener("touchend", endTouchDrag, { passive: true });
    sr.addEventListener("touchcancel", endTouchDrag, { passive: true });
    sr.addEventListener("click", function (e) {
      if (scDrag.lastDragEndAt && (Date.now() - scDrag.lastDragEndAt) < 220) {
        e.preventDefault();
        e.stopPropagation();
      }
    }, true);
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
        // Skip forced DOM layout reads while actively gaming in Pointer Lock
        if (document.pointerLockElement) return;
        syncUiCursor();
        syncSidebarAnchorToStream();
        syncTopToastOffset();
      }, 1500);
      registerSidebarButton({id:"theme",order:94,render:b=>{if(b.textContent!==themeLabel()) b.textContent=themeLabel()},onClick:switchTheme});
      setupNavigation();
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
        const toggle = document.createElement("button");
        toggle.id = "lp-theme-btn";
        toggle.textContent = themeLabel();
        toggle.onclick = e => switchTheme(e,toggle);
        actions.append(toggle);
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
