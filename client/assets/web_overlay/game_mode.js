/* LumiNoxe Plugin: Game Mode & 3D Pointer Lock (game_mode)
 * Replaces Moonlight Web's obsolete "Lock Mouse" sidebar button with "Game Mode"
 * and provides a rock-solid 3D infinite-turning Pointer Lock + Local-First Mouse Feel engine.
 *
 * Why HTML5 games (like 4399) suppress IME automatically without switching to En:
 *   Windows Chromium sets TSF TextInputType = TEXT_INPUT_TYPE_NONE whenever focus stays on
 *   a non-editable element (<canvas> / <div tabindex="0">). In Moonlight Web, a hidden
 *   <textarea class="hiddeninput"> exists for virtual IME and remote Windows has its own IME.
 *
 * Game Mode & 3D Pointer Lock solves BOTH sides:
 *   1. True 3D infinite turning (360°): reliably engages Pointer Lock + forces StreamInput
 *      mouseMode = "relative" (both via native stream.js and direct bridge sync), verifies real
 *      Promise / pointerlockchange state (never silently fails), handles iframe focus & Chrome's
 *      1.25s post-Esc cooldown with mousedown + click re-lock, and locks Escape in fullscreen
 *      (including parent window.top fullscreen host iframe) so short Esc opens game menus without
 *      dropping Pointer Lock.
 *   2. Local-first mouse feel (Plan A): omits unadjustedMovement in "local" mode so local OS /
 *      touchpad sensitivity & acceleration curve are preserved, removes window-size distortion
 *      with 1:1 sub-pixel accumulator scaling, and neutralizes remote host mouse scaling.
 *   3. Dual-end IME lock: disables .hiddeninput textarea locally + engages Win32 _WinImeLocker
 *      on controlled PC (and local PC IME-only via 127.0.0.1:47999).
 */
(function () {
  "use strict";
  if (!/\/stream\.html$/i.test(location.pathname || "")) return;

  var PREF_KEY = "lp_game_mode_v1";
  var MOUSE_FEEL_KEY = "lp_mouse_feel_v1";
  var gameModeOn = false;
  var heartbeatTimer = null;
  var pointerLockPatched = false;
  var rawOrigRequestPointerLock = null;
  var activeCtx = null;
  var boundHandlers = null;
  var hiddenInputObserver = null;
  var mouseAccX = 0;
  var mouseAccY = 0;
  var lastLockError = "";
  var lastLockRejectAt = 0;
  var lockToastPending = false;
  var suppressNextCanvasClick = false;
  var boundTopFsDoc = null;

  function loadMouseFeel() {
    var def = { source: "local", sens: 1.0 };
    try {
      var raw = JSON.parse(localStorage.getItem(MOUSE_FEEL_KEY) || "null");
      if (raw && typeof raw === "object") {
        if (raw.source === "raw" || raw.source === "local") def.source = raw.source;
        var s = Number(raw.sens);
        if (Number.isFinite(s) && s >= 0.2 && s <= 3.0) def.sens = Math.round(s * 20) / 20;
      }
    } catch (_e) {}
    return def;
  }
  function saveMouseFeel(cfg) {
    try {
      localStorage.setItem(MOUSE_FEEL_KEY, JSON.stringify(cfg));
    } catch (_e) {}
  }
  var mouseFeel = loadMouseFeel();

  var I18N = {
    "zh-CN": {
      btn: "游戏模式",
      on_toast_locked: "🎮 游戏模式已开启：已锁定鼠标（3D 无限转向）并禁用双端输入法，长按 Esc 唤出侧边栏",
      on_toast_pending: "🎮 游戏模式已开启（已禁输入法）：请轻点一下画面锁定鼠标开启 3D 无限转向",
      off_toast: "🎮 游戏模式已关闭：已解除鼠标锁定并恢复输入法",
      locked_toast: "🔒 鼠标已锁定：3D 无限转向已生效（短按 Esc 解锁/游戏菜单，长按 Esc 唤出侧边栏）",
      cooldown_toast: "⏳ 浏览器刚解锁冷却中，请 1 秒后再点一下画面锁定鼠标",
      relock_hint: "🖱️ 点击画面锁定鼠标（开启 3D 无限转向）",
      cooldown_hint: "⏳ 刚退出锁定，请稍等 1 秒再点击画面锁定（3D 无限转向）",
      mf_title: "鼠标灵敏度（以本地为准）",
      mf_local: "本地手感",
      mf_raw: "硬件原始",
      mf_reset: "重置",
    },
    "zh-TW": {
      btn: "遊戲模式",
      on_toast_locked: "🎮 遊戲模式已開啟：已鎖定滑鼠（3D 無限轉向）並停用雙端輸入法，長按 Esc 喚出側邊欄",
      on_toast_pending: "🎮 遊戲模式已開啟（已禁輸入法）：請輕點一下畫面鎖定滑鼠開啟 3D 無限轉向",
      off_toast: "🎮 遊戲模式已關閉：已解除滑鼠鎖定並恢復輸入法",
      locked_toast: "🔒 滑鼠已鎖定：3D 無限轉向已生效（短按 Esc 解鎖/遊戲選單，長按 Esc 喚出側邊欄）",
      cooldown_toast: "⏳ 瀏覽器剛解鎖冷卻中，請 1 秒後再點一下畫面鎖定滑鼠",
      relock_hint: "🖱️ 點擊畫面鎖定滑鼠（開啟 3D 無限轉向）",
      cooldown_hint: "⏳ 剛退出鎖定，請稍等 1 秒再點擊畫面鎖定（3D 無限轉向）",
      mf_title: "滑鼠靈敏度（以本地為準）",
      mf_local: "本地手感",
      mf_raw: "硬體原始",
      mf_reset: "重設",
    },
    en: {
      btn: "Game Mode",
      on_toast_locked: "🎮 Game Mode ON: Pointer Locked (360° 3D turn) & IME disabled — hold Esc for sidebar",
      on_toast_pending: "🎮 Game Mode ON (IME disabled): Click the stream once to lock mouse for 360° 3D turn",
      off_toast: "🎮 Game Mode OFF: Pointer unlocked & IME restored",
      locked_toast: "🔒 Mouse Locked: 360° 3D infinite turning active (hold Esc for sidebar)",
      cooldown_toast: "⏳ Browser pointer-lock cooldown (~1s) — click stream again to lock",
      relock_hint: "🖱️ Click stream to lock mouse (360° 3D infinite turning)",
      cooldown_hint: "⏳ Pointer lock cooldown — wait 1s then click stream to lock (3D turn)",
      mf_title: "Mouse Feel (Local-First)",
      mf_local: "Local OS",
      mf_raw: "Raw Input",
      mf_reset: "Reset",
    },
    ja: {
      btn: "ゲームモード",
      on_toast_locked: "🎮 ゲームモードON：マウス固定（3D無限回転）＆双方向IME無効化（Esc長押しでメニュー）",
      on_toast_pending: "🎮 ゲームモードON（IME無効）：画面を1回クリックして3D無限回転を有効化",
      off_toast: "🎮 ゲームモードOFF：マウス固定解除＆IME復帰",
      locked_toast: "🔒 マウス固定完了：3D無限回転が有効です（Esc長押しでメニュー）",
      cooldown_toast: "⏳ 解除直後のクールダウン中です。1秒後にもう一度クリックしてください",
      relock_hint: "🖱️ 画面クリックでマウス固定（3D無限回転）",
      cooldown_hint: "⏳ 1秒待ってから画面をクリックしてマウス固定（3D無限回転）",
      mf_title: "マウス感度（ローカル基準）",
      mf_local: "ローカル",
      mf_raw: "Raw入力",
      mf_reset: "初期化",
    },
  };

  function loadPref() {
    try {
      var raw = localStorage.getItem(PREF_KEY);
      if (raw !== null) return raw === "1" || raw === "true";
      var tc = JSON.parse(localStorage.getItem("lp_touch_controls_v4") || "null");
      if (tc && typeof tc.gameMode === "boolean") return tc.gameMode;
    } catch (_e) {}
    return false;
  }

  function savePref(val) {
    try {
      localStorage.setItem(PREF_KEY, val ? "1" : "0");
    } catch (_e) {}
  }

  function isOwnOverlayEditable(el) {
    if (!el || typeof el.closest !== "function") return false;
    return Boolean(el.closest("#lp-tc-drawer, #lp-tc-menu, #lp-gyro-panel, #lp-afk-menu, #lp-mode-menu, #lp-plugin-mgr"));
  }

  function isStreamCanvasTarget(el) {
    if (!el || typeof el.closest !== "function") return false;
    if (el.closest("#sidebar-root, #lp-sidebar-handle, #modal-overlay, #notification-list, #lp-stats-hud, #lp-tc-ball, #lp-afk-pill, #lp-zoom-pill, #lp-bg-pill, #lp-bg-card, #lp-tc-menu, #lp-tc-backdrop, #lp-afk-menu, #lp-mode-menu, #lp-gyro-panel, #lp-gyro-backdrop, #lp-vkbd, #lp-tc-editbar, #lp-tc-drawer, #lp-gp-pop, #lp-gp-backdrop, #lp-plugin-mgr, #lp-plugin-backdrop, #lp-confirm-backdrop, #lp-confirm, #lp-stream-gate-overlay, #lp-kicked-overlay, [data-lp-popup='1']")) {
      return false;
    }
    return Boolean(el.closest("#input, #root, .video-stream") || el === document.body || el === document.documentElement);
  }

  function isRelativeDropdown() {
    var sel = document.getElementById("mouseMode");
    if (sel && typeof sel.value === "string") {
      return sel.value === "relative";
    }
    try {
      var br = window.__LP_STREAM_BRIDGE__;
      if (br && br.input && typeof br.input.getConfig === "function") {
        var c = br.input.getConfig();
        if (c && c.mouseMode === "relative") return true;
      }
    } catch (_e) {}
    return false;
  }

  function wantsPointerLock() {
    return Boolean(gameModeOn || isRelativeDropdown());
  }

  function syncKeyboardLock(wantLock) {
    try {
      var topFs = null;
      var kb = navigator.keyboard;
      try {
        if (window.top && window.top !== window && window.top.document) {
          topFs = window.top.document.fullscreenElement || window.top.document.webkitFullscreenElement;
          if (window.top.navigator && window.top.navigator.keyboard) {
            kb = window.top.navigator.keyboard;
          }
        }
      } catch (_tf) {}
      var isFs = Boolean(document.fullscreenElement || document.webkitFullscreenElement || topFs);
      if (wantLock) {
        if (kb && typeof kb.lock === "function" && isFs) {
          kb.lock().catch(function () {});
        }
      } else {
        if (kb && typeof kb.unlock === "function") {
          kb.unlock();
        }
      }
    } catch (_ke) {}
  }

  function enforceBridgeRelativeMode() {
    try {
      var br = window.__LP_STREAM_BRIDGE__;
      if (!br || !br.input) return;
      patchBridgeSendText();
      if (typeof br.input.getConfig === "function" && typeof br.input.setConfig === "function") {
        var cfg = br.input.getConfig();
        if (cfg && cfg.mouseMode !== "relative") {
          br.input.setConfig(Object.assign({}, cfg, { mouseMode: "relative" }));
        }
      }
    } catch (_e) {}
  }

  function handlePointerLockRejection(err) {
    var name = (err && err.name) ? String(err.name) : "PointerLockError";
    lastLockError = name;
    lastLockRejectAt = Date.now();
    lockToastPending = false;
    if (activeCtx) {
      var T = I18N[activeCtx.lang] || I18N.en;
      if (name === "SecurityError" && wantsPointerLock()) {
        activeCtx.ui.toast(T.cooldown_toast, { durationMs: 10000 });
      }
      syncRelockHint(activeCtx);
      syncMouseFeelUi(activeCtx.lang);
    }
  }

  function patchPointerLockSensitivitySource() {
    if (pointerLockPatched) return;
    if (typeof Element === "undefined" || typeof Element.prototype.requestPointerLock !== "function") return;
    rawOrigRequestPointerLock = Element.prototype.requestPointerLock;
    Element.prototype.requestPointerLock = function (opts) {
      var el = this;
      var ret;
      try {
        if (el && el.id === "input") {
          if (mouseFeel.source === "local") {
            // Omit unadjustedMovement so Chromium honors the user's LOCAL Windows mouse/touchpad sensitivity & curve!
            ret = rawOrigRequestPointerLock.call(el);
          } else if (arguments.length > 0 && opts && opts.unadjustedMovement) {
            ret = rawOrigRequestPointerLock.call(el, { unadjustedMovement: true });
          } else {
            // Preserve 0-arg fallback retries (e.g. after NotSupportedError) without re-injecting unadjustedMovement!
            ret = rawOrigRequestPointerLock.call(el);
          }
        } else {
          ret = arguments.length > 0 ? rawOrigRequestPointerLock.apply(el, arguments) : rawOrigRequestPointerLock.call(el);
        }
      } catch (syncErr) {
        if (el && el.id === "input" && opts && opts.unadjustedMovement) {
          try {
            ret = rawOrigRequestPointerLock.call(el);
          } catch (syncErr2) {
            handlePointerLockRejection(syncErr2);
            throw syncErr2;
          }
        } else {
          throw syncErr;
        }
      }
      if (el && el.id === "input" && ret && typeof ret.then === "function") {
        // Observe real outcome without breaking caller's Promise chain
        ret.then(
          function () {
            lastLockError = "";
            if (document.pointerLockElement) {
              enforceBridgeRelativeMode();
            }
          },
          function (err) {
            if (err && err.name === "NotSupportedError" && opts && opts.unadjustedMovement) {
              // Let stream.js or our fallback retry cleanly without unadjustedMovement
              return;
            }
            handlePointerLockRejection(err);
          }
        );
      }
      return ret;
    };
    pointerLockPatched = true;
  }

  function isAnyUiOpenForLockGuard() {
    if (document.body && (document.body.classList.contains("lp-ui-cursor-open") || document.body.classList.contains("lp-edit-mode"))) {
      return true;
    }
    var sr = document.getElementById("sidebar-root");
    if (sr && sr.classList.contains("sidebar-show")) return true;
    var mo = document.getElementById("modal-overlay");
    if (mo && !mo.classList.contains("modal-disabled")) return true;
    if (document.getElementById("lp-confirm-backdrop") || document.getElementById("lp-confirm")) return true;
    return false;
  }

  function requestNativePointerLock(opts) {
    if (isAnyUiOpenForLockGuard()) {
      return false;
    }
    var showToastOnSuccess = Boolean(opts && opts.showToast);
    if (document.pointerLockElement) {
      enforceBridgeRelativeMode();
      syncKeyboardLock(true);
      if (activeCtx) {
        syncRelockHint(activeCtx);
        syncMouseFeelUi(activeCtx.lang);
      }
      return true;
    }
    patchPointerLockSensitivitySource();
    if (showToastOnSuccess) lockToastPending = true;

    // 1. Always keep StreamInput bridge patched & ready for relative 1:1 mouse deltas
    patchBridgeSendText();

    // 2. Prefer triggering Moonlight Web's native Lock Mouse button so stream.js cleanly switches
    //    this.inputConfig.mouseMode = "relative" and records previousMouseMode.
    var nativeBtn = document.querySelector('[data-lp-native-lock-mouse="1"]');
    var invokedNative = false;
    if (nativeBtn && nativeBtn.isConnected) {
      try {
        nativeBtn.click();
        invokedNative = true;
      } catch (_e) {}
    }

    // 3. Always ensure StreamInput.config.mouseMode = "relative" even if nativeBtn was unmounted
    //    (e.g. by stream.js checkFullyImmersed) or unrecognized locale!
    enforceBridgeRelativeMode();

    if (invokedNative) {
      return true;
    }

    // 4. Direct fallback when nativeBtn is absent
    var inp = document.getElementById("input");
    if (inp && typeof inp.requestPointerLock === "function") {
      try {
        focusRawInput();
        var p = mouseFeel.source === "raw"
          ? inp.requestPointerLock({ unadjustedMovement: true })
          : inp.requestPointerLock();
        if (p && typeof p.catch === "function") {
          p.catch(function (err) {
            if (err && err.name === "NotSupportedError" && rawOrigRequestPointerLock) {
              try {
                var p2 = rawOrigRequestPointerLock.call(inp);
                if (p2 && typeof p2.catch === "function") p2.catch(handlePointerLockRejection);
              } catch (e2) {
                handlePointerLockRejection(e2);
              }
            }
          });
        }
        return true;
      } catch (_e3) {
        try {
          if (rawOrigRequestPointerLock) rawOrigRequestPointerLock.call(inp);
          else inp.requestPointerLock();
          return true;
        } catch (e4) {
          handlePointerLockRejection(e4);
        }
      }
    }
    return false;
  }

  function exitNativePointerLock() {
    lockToastPending = false;
    try {
      if (document.pointerLockElement && typeof document.exitPointerLock === "function") {
        document.exitPointerLock();
      }
    } catch (_e) {}
  }

  function hasFinePointerOrDesktop(ctx) {
    try {
      if (window.matchMedia && window.matchMedia("(any-pointer: fine)").matches) return true;
    } catch (_e) {}
    return Boolean(!ctx || (!ctx.isAndroid && !ctx.isTouch));
  }

  var relockHintEl = null;
  function syncRelockHint(ctx) {
    if (!document.body) return;
    var show = Boolean(
      wantsPointerLock() &&
      hasFinePointerOrDesktop(ctx) &&
      !document.pointerLockElement &&
      !document.body.classList.contains("lp-ui-cursor-open") &&
      !document.body.classList.contains("lp-edit-mode")
    );
    if (!show) {
      if (relockHintEl) relockHintEl.style.display = "none";
      return;
    }
    if (!relockHintEl) {
      relockHintEl = document.createElement("div");
      relockHintEl.id = "lp-gm-relock-hint";
      relockHintEl.style.cssText =
        "position:fixed;bottom:18px;left:50%;transform:translateX(-50%);z-index:9998;" +
        "padding:7px 16px;border-radius:999px;background:rgba(15,23,42,0.88);color:#e0f2fe;" +
        "border:1px solid rgba(52,211,153,0.68);font-size:12.5px;font-weight:700;pointer-events:none;" +
        "box-shadow:0 6px 22px rgba(0,0,0,0.48);backdrop-filter:blur(6px);white-space:nowrap;";
      document.body.appendChild(relockHintEl);
    }
    var T = I18N[ctx.lang] || I18N.en;
    var inCooldown = lastLockError === "SecurityError" && (Date.now() - lastLockRejectAt) < 1600;
    var msg = inCooldown ? T.cooldown_hint : T.relock_hint;
    if (relockHintEl.textContent !== msg) relockHintEl.textContent = msg;
    relockHintEl.style.display = "block";
    if (inCooldown) {
      setTimeout(function () {
        if (activeCtx) syncRelockHint(activeCtx);
      }, 1400);
    }
  }

  // Inject HTML5-game-grade IME/selection guard styles (keeps Chromium TSF strictly in TEXT_INPUT_TYPE_NONE)
  function ensureImeGuardStyle() {
    if (document.getElementById("lp-gm-ime-style")) return;
    var st = document.createElement("style");
    st.id = "lp-gm-ime-style";
    st.textContent =
      "body.lp-game-mode, body.lp-game-mode #input, body.lp-game-mode #root, body.lp-game-mode canvas, body.lp-game-mode video {" +
      "  ime-mode: disabled !important;" +
      "  -webkit-user-modify: read-only !important;" +
      "  user-select: none !important;" +
      "  -webkit-user-select: none !important;" +
      "}" +
      "body.lp-game-mode textarea.hiddeninput, body.lp-game-mode input.hiddeninput {" +
      "  display: none !important;" +
      "  visibility: hidden !important;" +
      "  pointer-events: none !important;" +
      "}";
    (document.head || document.documentElement).appendChild(st);
  }

  function noopFocus() {}

  // Lock or unlock Moonlight Web's hidden <textarea class="hiddeninput"> so Chromium keeps
  // Windows TSF in TEXT_INPUT_TYPE_NONE (just like 4399 / Poki / Unity WebGL HTML5 <canvas> games!)
  function syncHiddenTextboxes(lock) {
    try {
      var list = document.querySelectorAll("textarea.hiddeninput, input.hiddeninput");
      for (var i = 0; i < list.length; i++) {
        var el = list[i];
        if (lock) {
          el.disabled = true;
          el.readOnly = true;
          el.tabIndex = -1;
          el.setAttribute("inputmode", "none");
          el.setAttribute("aria-hidden", "true");
          el.style.display = "none";
          if (!el.__lpOrigFocus) {
            el.__lpOrigFocus = el.focus;
          }
          try { el.focus = noopFocus; } catch (_fe) {}
          if (document.activeElement === el && typeof el.blur === "function") el.blur();
        } else {
          el.disabled = false;
          el.readOnly = false;
          el.removeAttribute("tabindex");
          el.removeAttribute("inputmode");
          el.removeAttribute("aria-hidden");
          el.style.display = "";
          if (el.__lpOrigFocus) {
            try { el.focus = el.__lpOrigFocus; } catch (_fe2) {}
            delete el.__lpOrigFocus;
          }
        }
      }
    } catch (_e) {}
  }

  function focusRawInput() {
    var inp = document.getElementById("input");
    if (!inp) return;
    if (inp.tabIndex !== 0) inp.tabIndex = 0;
    inp.setAttribute("inputmode", "none");
    inp.setAttribute("autocomplete", "off");
    inp.setAttribute("autocorrect", "off");
    inp.setAttribute("spellcheck", "false");
    inp.removeAttribute("contenteditable");
    try {
      // If running inside our same-origin fullscreen host iframe, drop any stray focus in parent index.html
      if (window.top && window.top !== window && window.top.document && window.top.location.origin === location.origin) {
        var topAe = window.top.document.activeElement;
        if (topAe && topAe.tagName !== "IFRAME" && typeof topAe.blur === "function") {
          topAe.blur();
        }
        window.focus();
      }
    } catch (_tf) {}
    try {
      var ae = document.activeElement;
      if (ae && ae !== inp && !isOwnOverlayEditable(ae) && typeof ae.blur === "function") {
        ae.blur();
      }
      inp.focus({ preventScroll: true });
    } catch (_e) {}
  }

  function patchBridgeSendText() {
    var br = window.__LP_STREAM_BRIDGE__;
    if (!br || !br.input) return;
    if (br.input.__lpMousePatched) return;
    if (typeof br.input.sendText === "function") {
      var origText = br.input.sendText.bind(br.input);
      br.input.sendText = function (txt) {
        if (gameModeOn) return;
        return origText(txt);
      };
    }
    // Eliminate Moonlight Web's browser-window-size distortion (deltaX / rect.width * streamSize[0])
    // and send 1:1 local pixels * localSens with fractional sub-pixel accumulator!
    if (typeof br.input.sendMouseMoveClientCoordinates === "function" && typeof br.input.sendMouseMove === "function") {
      br.input.sendMouseMoveClientCoordinates = function (dx, dy, _rect) {
        var s = mouseFeel.sens || 1.0;
        var fx = (Number(dx) || 0) * s + mouseAccX;
        var fy = (Number(dy) || 0) * s + mouseAccY;
        var ix = fx < 0 ? Math.ceil(fx) : Math.floor(fx);
        var iy = fy < 0 ? Math.ceil(fy) : Math.floor(fy);
        mouseAccX = fx - ix;
        mouseAccY = fy - iy;
        if (ix > 32767) ix = 32767;
        else if (ix < -32767) ix = -32767;
        if (iy > 32767) iy = 32767;
        else if (iy < -32767) iy = -32767;
        if (ix !== 0 || iy !== 0) {
          br.input.sendMouseMove(ix, iy);
        }
      };
    }
    br.input.__lpMousePatched = true;
  }

  function bindMouseModeDropdown() {
    var sel = document.getElementById("mouseMode");
    if (!sel || sel.dataset.lpGmBound === "1") return;
    sel.dataset.lpGmBound = "1";
    sel.addEventListener("change", function () {
      if (!activeCtx || !hasFinePointerOrDesktop(activeCtx)) return;
      if (sel.value === "relative") {
        activeCtx.ui.closeSidebar();
        requestNativePointerLock({ showToast: true });
        syncRelockHint(activeCtx);
        syncMouseFeelUi(activeCtx.lang);
      } else {
        if (!gameModeOn) {
          exitNativePointerLock();
          syncKeyboardLock(false);
        }
        syncRelockHint(activeCtx);
        syncMouseFeelUi(activeCtx.lang);
      }
    });
  }

  function ensureMouseFeelSidebarControl(lang) {
    var streamSec = document.querySelector("#sidebar-parent .sidebar-stream");
    if (!streamSec) return;
    bindMouseModeDropdown();
    var box = document.getElementById("lp-mouse-feel-box");
    if (!box) {
      box = document.createElement("div");
      box.id = "lp-mouse-feel-box";
      box.style.cssText =
        "margin:6px 0 4px;padding:7px 8px;border-radius:8px;" +
        "background:rgba(15,23,42,0.58);border:1px solid rgba(56,189,248,0.28);";
      box.innerHTML =
        '<div style="display:flex;align-items:center;justify-content:space-between;gap:6px;margin-bottom:5px;">' +
        '  <span id="lpmf-title" style="font-size:11px;font-weight:700;color:#cbd5e1;"></span>' +
        '  <span id="lpmf-val" style="font-size:11px;font-weight:700;color:#7dd3fc;font-family:ui-monospace,Consolas,monospace;"></span>' +
        "</div>" +
        '<div style="display:grid;grid-template-columns:1fr 1fr;gap:4px;margin-bottom:6px;">' +
        '  <button type="button" id="lpmf-local" data-lp-custom="1" style="font-size:11px !important;padding:4px 6px !important;min-height:24px !important;"></button>' +
        '  <button type="button" id="lpmf-raw" data-lp-custom="1" style="font-size:11px !important;padding:4px 6px !important;min-height:24px !important;"></button>' +
        "</div>" +
        '<div style="display:flex;align-items:center;gap:6px;">' +
        '  <input id="lpmf-slider" type="range" min="0.2" max="3.0" step="0.05" style="flex:1;margin:0;accent-color:#38bdf8;cursor:pointer;">' +
        '  <button type="button" id="lpmf-reset" data-lp-custom="1" style="flex:0 0 auto;font-size:10.5px !important;padding:3px 6px !important;min-height:22px !important;"></button>' +
        "</div>";
      ["mousedown", "pointerdown", "click", "touchstart"].forEach(function (evName) {
        box.addEventListener(evName, function (e) { e.stopPropagation(); });
      });
      box.querySelector("#lpmf-local").addEventListener("click", function (e) {
        e.preventDefault();
        mouseFeel.source = "local";
        mouseAccX = 0; mouseAccY = 0;
        saveMouseFeel(mouseFeel);
        syncMouseFeelUi(lang);
      });
      box.querySelector("#lpmf-raw").addEventListener("click", function (e) {
        e.preventDefault();
        mouseFeel.source = "raw";
        mouseAccX = 0; mouseAccY = 0;
        saveMouseFeel(mouseFeel);
        syncMouseFeelUi(lang);
      });
      box.querySelector("#lpmf-slider").addEventListener("input", function (e) {
        var v = Math.round(Number(e.target.value) * 20) / 20;
        if (Number.isFinite(v) && v >= 0.2 && v <= 3.0) {
          mouseFeel.sens = v;
          saveMouseFeel(mouseFeel);
          syncMouseFeelUi(lang);
        }
      });
      box.querySelector("#lpmf-reset").addEventListener("click", function (e) {
        e.preventDefault();
        mouseFeel.sens = 1.0;
        mouseAccX = 0; mouseAccY = 0;
        saveMouseFeel(mouseFeel);
        syncMouseFeelUi(lang);
      });
      streamSec.appendChild(box);
    }
    syncMouseFeelUi(lang);
  }

  function syncMouseFeelUi(lang) {
    var box = document.getElementById("lp-mouse-feel-box");
    if (!box) return;
    var T = I18N[lang] || I18N.en;
    var tl = box.querySelector("#lpmf-title");
    var vl = box.querySelector("#lpmf-val");
    var bLoc = box.querySelector("#lpmf-local");
    var bRaw = box.querySelector("#lpmf-raw");
    var sld = box.querySelector("#lpmf-slider");
    var rst = box.querySelector("#lpmf-reset");
    var vTxt = Number(mouseFeel.sens || 1).toFixed(2) + "×";
    if (tl && tl.textContent !== T.mf_title) tl.textContent = T.mf_title;
    if (vl && vl.textContent !== vTxt) vl.textContent = vTxt;
    if (bLoc) {
      if (bLoc.textContent !== T.mf_local) bLoc.textContent = T.mf_local;
      bLoc.style.background = mouseFeel.source === "local" ? "rgba(14,165,233,0.34)" : "rgba(30,41,59,0.72)";
      bLoc.style.borderColor = mouseFeel.source === "local" ? "rgba(56,189,248,0.85)" : "rgba(148,163,184,0.28)";
    }
    if (bRaw) {
      if (bRaw.textContent !== T.mf_raw) bRaw.textContent = T.mf_raw;
      bRaw.style.background = mouseFeel.source === "raw" ? "rgba(14,165,233,0.34)" : "rgba(30,41,59,0.72)";
      bRaw.style.borderColor = mouseFeel.source === "raw" ? "rgba(56,189,248,0.85)" : "rgba(148,163,184,0.28)";
    }
    if (sld && Number(sld.value) !== mouseFeel.sens) sld.value = String(mouseFeel.sens);
    if (rst && rst.textContent !== T.mf_reset) rst.textContent = T.mf_reset;
  }

  function postGameModeSignal(ctx, remoteEnabled, localEnabled, keepalive) {
    var bodyRemote = JSON.stringify({
      enabled: Boolean(remoteEnabled),
      ttl_sec: 30,
      neutralize_mouse: Boolean(remoteEnabled),
    });
    try {
      if (ctx.isLan) {
        var bp = (parseInt(location.port || "8091", 10) || 8091) + 1;
        fetch("http://" + location.hostname + ":" + bp + "/lp-api/game-mode", {
          method: "POST",
          mode: "cors",
          keepalive: Boolean(keepalive),
          headers: { "Content-Type": "application/json" },
          body: bodyRemote,
        }).catch(function () {});
      } else if (ctx.nodeId) {
        fetch("/lp-api/nodes/" + encodeURIComponent(ctx.nodeId) + "/game-mode", {
          method: "POST",
          credentials: "same-origin",
          keepalive: Boolean(keepalive),
          headers: { "Content-Type": "application/json" },
          body: bodyRemote,
        }).catch(function () {});
      }
    } catch (_e1) {}
    // Also lock/unlock local Windows controlling PC's IME (NEVER neutralize local controlling PC's mouse!)
    try {
      fetch("http://127.0.0.1:47999/lp-api/game-mode", {
        method: "POST",
        mode: "cors",
        keepalive: Boolean(keepalive),
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: Boolean(localEnabled), ttl_sec: 30, neutralize_mouse: false }),
      }).catch(function () {});
    } catch (_e2) {}
  }

  function renderBtn(btn, lang) {
    var T = I18N[lang] || I18N.en;
    var lbl = gameModeOn ? ("🎮 " + T.btn + " ✓") : ("🎮 " + T.btn);
    if (btn.firstChild && btn.firstChild.nodeType === 3) {
      if (btn.firstChild.nodeValue !== lbl) btn.firstChild.nodeValue = lbl;
    } else {
      btn.insertBefore(document.createTextNode(lbl), btn.firstChild);
    }
    btn.style.borderColor = gameModeOn ? "rgba(52,211,153,0.72)" : "";
    btn.style.background = gameModeOn ? "rgba(16,185,129,0.24)" : "";
  }

  function applyState(ctx, showNotice) {
    var T = I18N[ctx.lang] || I18N.en;
    if (document.body) {
      document.body.classList.toggle("lp-game-mode", gameModeOn);
    }
    syncHiddenTextboxes(gameModeOn);
    patchBridgeSendText();
    ctx.sidebar.refresh();
    if (heartbeatTimer) {
      clearInterval(heartbeatTimer);
      heartbeatTimer = null;
    }
    if (gameModeOn) {
      if (!isAnyUiOpenForLockGuard()) focusRawInput();
      var vis = document.visibilityState === "visible";
      var foc = vis && (typeof document.hasFocus !== "function" || document.hasFocus());
      postGameModeSignal(ctx, vis, foc, false);
      heartbeatTimer = setInterval(function () {
        patchBridgeSendText();
        if (document.pointerLockElement) enforceBridgeRelativeMode();
        if (!gameModeOn) return;
        syncHiddenTextboxes(true);
        var v = document.visibilityState === "visible";
        var f = v && (typeof document.hasFocus !== "function" || document.hasFocus());
        postGameModeSignal(ctx, v, f, false);
      }, 12000);
      syncKeyboardLock(true);
      if (showNotice) {
        // Delay brief verification so toast reflects ACTUAL pointer lock status,
        // stays below the top performance HUD (zero overlap), and fades out after 10s!
        setTimeout(function () {
          if (!gameModeOn) return;
          ctx.ui.toast(document.pointerLockElement ? T.on_toast_locked : T.on_toast_pending, { durationMs: 10000 });
        }, 160);
      }
    } else {
      exitNativePointerLock();
      try {
        var brOff = window.__LP_STREAM_BRIDGE__;
        var csOff = brOff && brOff.input && brOff.input.controlStream;
        if (csOff && csOff.mouseState && "x" in csOff.mouseState) {
          csOff.mouseState = { moveX: 0, moveY: 0 };
        }
      } catch (_co) {}
      postGameModeSignal(ctx, false, false, false);
      syncKeyboardLock(false);
      if (showNotice) ctx.ui.toast(T.off_toast, { durationMs: 10000 });
    }
    syncRelockHint(ctx);
    syncMouseFeelUi(ctx.lang);
    ctx.events.emit("gameMode:change", { enabled: gameModeOn });
  }

  function hideNativeLockMouseButton() {
    var btns = document.querySelectorAll("#sidebar-parent button, .sidebar-stream button");
    for (var i = 0; i < btns.length; i++) {
      var b = btns[i];
      if (b.dataset.lpCustom) continue;
      var txt = (b.innerText || b.textContent || "").trim().toLowerCase();
      if (
        txt.indexOf("lock mouse") !== -1 || txt.indexOf("锁定鼠标") !== -1 || txt.indexOf("鎖定滑鼠") !== -1 ||
        txt.indexOf("bloquear") !== -1 || txt.indexOf("verrouill") !== -1 || txt.indexOf("마우스 잠금") !== -1 ||
        txt.indexOf("마우스 가두기") !== -1 || txt.indexOf("マウス固定") !== -1
      ) {
        b.dataset.lpNativeLockMouse = "1";
        b.dataset.lpDone = "1";
        b.style.display = "none";
      }
    }
  }

  function setup(ctx) {
    activeCtx = ctx;
    gameModeOn = loadPref();

    ensureImeGuardStyle();

    // HTML5-game-grade key guard: preventDefault() on Shift (sprint!), modifiers, letters, digits,
    // punctuation, arrows, Space/Tab/F1-F10 during Game Mode so Chromium treats every key as raw
    // game input and NEVER wakes or toggles the local OS IME (Shift En/CN switch, composition box).
    // Note: does NOT stopImmediatePropagation() so stream.js still forwards physical e.code to Sunshine!
    var IME_PREVENT_CODES = {
      ShiftLeft: 1, ShiftRight: 1, ControlLeft: 1, ControlRight: 1, AltLeft: 1, AltRight: 1,
      CapsLock: 1, Space: 1, Tab: 1, Enter: 1, Backspace: 1,
      Convert: 1, NonConvert: 1, KanaMode: 1, Lang1: 1, Lang2: 1,
      Backquote: 1, Minus: 1, Equal: 1, BracketLeft: 1, BracketRight: 1, Backslash: 1,
      Semicolon: 1, Quote: 1, Comma: 1, Period: 1, Slash: 1, IntlBackslash: 1,
      ArrowUp: 1, ArrowDown: 1, ArrowLeft: 1, ArrowRight: 1,
      F1: 1, F2: 1, F3: 1, F4: 1, F5: 1, F6: 1, F7: 1, F8: 1, F9: 1, F10: 1,
    };
    function isRawGameKeyCode(code) {
      if (!code) return false;
      if (IME_PREVENT_CODES[code]) return true;
      return /^(?:Key[A-Z]|Digit[0-9]|Numpad[0-9])$/.test(code);
    }

    var blockImeEvent = function (e) {
      if (!gameModeOn || isOwnOverlayEditable(e.target) || isAnyUiOpenForLockGuard()) return;
      if (e.target && typeof e.target.closest === "function" && e.target.closest("#sidebar-root, [data-lp-popup='1'], #modal-overlay")) {
        return;
      }
      e.preventDefault();
      e.stopImmediatePropagation();
      syncHiddenTextboxes(true);
      focusRawInput();
    };
    var onFocusIn = function (e) {
      if (!gameModeOn || isAnyUiOpenForLockGuard()) return;
      var t = e && e.target;
      if (!t || t.id === "input" || isOwnOverlayEditable(t)) return;
      if (typeof t.closest === "function" && t.closest("#sidebar-root, [data-lp-popup='1'], #modal-overlay")) return;
      syncHiddenTextboxes(true);
      try { if (typeof t.blur === "function") t.blur(); } catch (_be) {}
      focusRawInput();
    };
    var onKey = function (e) {
      // Never interfere with dedicated F11 fullscreen shortcut
      if (e.code === "F11" && !e.ctrlKey && !e.altKey && !e.shiftKey && !e.metaKey) return;
      // Ctrl+Alt+L hotkey: toggle unified Game Mode (3D infinite turning + disable IME)
      if (e.type === "keydown" && !e.repeat && e.ctrlKey && e.altKey && !e.shiftKey && !e.metaKey && e.code === "KeyL") {
        if (hasFinePointerOrDesktop(ctx)) {
          e.preventDefault();
          e.stopImmediatePropagation();
          gameModeOn = !gameModeOn;
          savePref(gameModeOn);
          ctx.ui.closeSidebar();
          applyState(ctx, true);
          if (gameModeOn) {
            focusRawInput();
            requestNativePointerLock({ showToast: false });
          }
        }
        return;
      }
      if (!gameModeOn || isOwnOverlayEditable(e.target)) return;
      if (isAnyUiOpenForLockGuard()) {
        return;
      }
      var ae = document.activeElement;
      if (!ae || ae.id !== "input") {
        if (!isOwnOverlayEditable(ae)) {
          syncHiddenTextboxes(true);
          focusRawInput();
        }
      }
      // Leave Escape untouched so plugin_core.js long-press Esc & short Esc work identically
      if (e.code === "Escape") return;
      if (
        e.key === "Process" ||
        e.keyCode === 229 ||
        e.isComposing ||
        isRawGameKeyCode(e.code) ||
        (e.ctrlKey && (e.code === "Space" || e.code === "KeyW" || e.code === "KeyR" || e.code === "KeyT")) ||
        (e.shiftKey && e.code === "Space")
      ) {
        e.preventDefault();
      }
    };
    var onFocus = function () {
      if (!gameModeOn) return;
      syncHiddenTextboxes(true);
      if (!isAnyUiOpenForLockGuard()) focusRawInput();
      postGameModeSignal(ctx, true, true, false);
    };
    var onBlur = function () {
      if (!gameModeOn) return;
      postGameModeSignal(ctx, document.visibilityState === "visible", false, false);
    };
    var onVis = function () {
      if (!gameModeOn) return;
      var vis = document.visibilityState === "visible";
      if (vis) {
        syncHiddenTextboxes(true);
        if (!isAnyUiOpenForLockGuard()) focusRawInput();
      }
      postGameModeSignal(ctx, vis, vis && (typeof document.hasFocus !== "function" || document.hasFocus()), false);
    };
    var onFs = function () {
      if (gameModeOn || document.pointerLockElement) {
        syncKeyboardLock(true);
      }
      if (gameModeOn && !isAnyUiOpenForLockGuard()) {
        syncHiddenTextboxes(true);
        focusRawInput();
      }
    };
    var onExit = function () {
      if (gameModeOn) postGameModeSignal(ctx, false, false, true);
    };

    var onPointerLockChange = function () {
      mouseAccX = 0;
      mouseAccY = 0;
      patchBridgeSendText();
      var locked = Boolean(document.pointerLockElement);
      if (locked) {
        // Race guard: if sidebar or any UI popup opened while Pointer Lock was settling,
        // immediately exit Pointer Lock so clicks NEVER pass through the sidebar to the game!
        if (isAnyUiOpenForLockGuard()) {
          exitNativePointerLock();
          return;
        }
        lastLockError = "";
        enforceBridgeRelativeMode();
        syncKeyboardLock(true);
        if (gameModeOn) {
          syncHiddenTextboxes(true);
          focusRawInput();
        }
        if (lockToastPending) {
          lockToastPending = false;
          var T = I18N[ctx.lang] || I18N.en;
          ctx.ui.toast(T.locked_toast, { durationMs: 10000 });
        }
      } else {
        if (!gameModeOn) syncKeyboardLock(false);
      }
      syncRelockHint(ctx);
      syncMouseFeelUi(ctx.lang);
      if (ctx.ui && typeof ctx.ui.syncCursor === "function") ctx.ui.syncCursor();
    };

    var onPointerLockError = function () {
      if (!document.pointerLockElement) {
        handlePointerLockRejection({ name: "SecurityError" });
      }
    };

    var onCanvasMouseDown = function (e) {
      if (!wantsPointerLock() || e.button !== 0 || document.pointerLockElement) return;
      if (isAnyUiOpenForLockGuard()) return;
      if (!isStreamCanvasTarget(e.target)) return;
      // Consume the re-lock click so clicking back into a 3D game does not fire an accidental shot.
      // Do NOT preventDefault if the document isn't focused yet (e.g. first click inside iframe),
      // so the browser grants focus cleanly and onCanvasClick can also lock as fallback!
      var hasDocFocus = typeof document.hasFocus !== "function" || document.hasFocus();
      if (hasDocFocus) {
        e.preventDefault();
        e.stopPropagation();
        suppressNextCanvasClick = true;
      } else {
        e.stopPropagation();
        suppressNextCanvasClick = false;
      }
      focusRawInput();
      requestNativePointerLock({ showToast: false });
    };

    var onCanvasClick = function (e) {
      if (suppressNextCanvasClick && document.pointerLockElement) {
        suppressNextCanvasClick = false;
        e.preventDefault();
        e.stopPropagation();
        return;
      }
      suppressNextCanvasClick = false;
      if (!wantsPointerLock() || e.button !== 0 || document.pointerLockElement) return;
      if (isAnyUiOpenForLockGuard()) return;
      if (!isStreamCanvasTarget(e.target)) return;
      e.preventDefault();
      e.stopPropagation();
      focusRawInput();
      requestNativePointerLock({ showToast: false });
    };

    var onUiCursorState = function (info) {
      if (gameModeOn && !(info && info.uiOpen) && !isAnyUiOpenForLockGuard()) {
        syncHiddenTextboxes(true);
        focusRawInput();
      }
      syncRelockHint(ctx);
      syncMouseFeelUi(ctx.lang);
    };

    boundHandlers = {
      blockImeEvent: blockImeEvent,
      onFocusIn: onFocusIn,
      onKey: onKey,
      onFocus: onFocus,
      onBlur: onBlur,
      onVis: onVis,
      onFs: onFs,
      onExit: onExit,
      onPointerLockChange: onPointerLockChange,
      onPointerLockError: onPointerLockError,
      onCanvasMouseDown: onCanvasMouseDown,
      onCanvasClick: onCanvasClick,
      onUiCursorState: onUiCursorState,
    };
    ["keypress", "input", "compositionstart", "compositionupdate", "compositionend", "beforeinput", "textInput"].forEach(function (ev) {
      window.addEventListener(ev, blockImeEvent, true);
      document.addEventListener(ev, blockImeEvent, true);
    });
    document.addEventListener("focusin", onFocusIn, true);
    window.addEventListener("keydown", onKey, true);
    window.addEventListener("keyup", onKey, true);
    window.addEventListener("mousedown", onCanvasMouseDown, true);
    window.addEventListener("click", onCanvasClick, true);
    document.addEventListener("pointerlockchange", onPointerLockChange);
    document.addEventListener("pointerlockerror", onPointerLockError);
    ctx.events.on("cursor:uiState", onUiCursorState);
    window.addEventListener("focus", onFocus);
    window.addEventListener("blur", onBlur);
    document.addEventListener("visibilitychange", onVis);
    document.addEventListener("fullscreenchange", onFs);
    try {
      if (window.top && window.top !== window && window.top.document && window.top.location.origin === location.origin) {
        boundTopFsDoc = window.top.document;
        boundTopFsDoc.addEventListener("fullscreenchange", onFs);
      }
    } catch (_tf) {}
    window.addEventListener("pagehide", onExit);
    window.addEventListener("beforeunload", onExit);

    patchPointerLockSensitivitySource();
    patchBridgeSendText();
    hideNativeLockMouseButton();
    ensureMouseFeelSidebarControl(ctx.lang);
    if (document.body) {
      hiddenInputObserver = new MutationObserver(function () {
        patchBridgeSendText();
        hideNativeLockMouseButton();
        ensureMouseFeelSidebarControl(ctx.lang);
        if (gameModeOn) syncHiddenTextboxes(true);
        if (document.pointerLockElement) enforceBridgeRelativeMode();
        if (hiddenInputObserver) hiddenInputObserver.takeRecords();
      });
      hiddenInputObserver.observe(document.body, { childList: true, subtree: true });
    }

    ctx.sidebar.registerButton({
      id: "game_mode",
      dataAttr: "data-lp-game-mode-btn",
      order: 15,
      insertBeforeSelector: '[data-lp-native-lock-mouse="1"]',
      render: function (btn) {
        hideNativeLockMouseButton();
        renderBtn(btn, ctx.lang);
      },
      onClick: function () {
        gameModeOn = !gameModeOn;
        savePref(gameModeOn);
        // Close sidebar FIRST so applyState() & focusRawInput() immediately drop button focus
        // and lock Chromium TSF to TEXT_INPUT_TYPE_NONE before the first Shift/WASD keypress!
        ctx.ui.closeSidebar();
        applyState(ctx, true);
        if (gameModeOn) {
          syncHiddenTextboxes(true);
          focusRawInput();
          // Immediately engage Pointer Lock (3D infinite turning) within the sidebar click's user gesture
          requestNativePointerLock({ showToast: false });
          requestAnimationFrame(function () {
            if (gameModeOn && !isAnyUiOpenForLockGuard()) {
              syncHiddenTextboxes(true);
              focusRawInput();
            }
          });
        }
      },
    });

    applyState(ctx, false);
  }

  function teardown(ctx) {
    gameModeOn = false;
    applyState(ctx, false);
    ctx.sidebar.unregisterButton("game_mode");
    if (hiddenInputObserver) {
      hiddenInputObserver.disconnect();
      hiddenInputObserver = null;
    }
    if (boundHandlers) {
      ["keypress", "input", "compositionstart", "compositionupdate", "compositionend", "beforeinput", "textInput"].forEach(function (ev) {
        window.removeEventListener(ev, boundHandlers.blockImeEvent, true);
        document.removeEventListener(ev, boundHandlers.blockImeEvent, true);
      });
      document.removeEventListener("focusin", boundHandlers.onFocusIn, true);
      window.removeEventListener("keydown", boundHandlers.onKey, true);
      window.removeEventListener("keyup", boundHandlers.onKey, true);
      window.removeEventListener("mousedown", boundHandlers.onCanvasMouseDown, true);
      window.removeEventListener("click", boundHandlers.onCanvasClick, true);
      document.removeEventListener("pointerlockchange", boundHandlers.onPointerLockChange);
      document.removeEventListener("pointerlockerror", boundHandlers.onPointerLockError);
      ctx.events.off("cursor:uiState", boundHandlers.onUiCursorState);
      window.removeEventListener("focus", boundHandlers.onFocus);
      window.removeEventListener("blur", boundHandlers.onBlur);
      document.removeEventListener("visibilitychange", boundHandlers.onVis);
      document.removeEventListener("fullscreenchange", boundHandlers.onFs);
      if (boundTopFsDoc) {
        try { boundTopFsDoc.removeEventListener("fullscreenchange", boundHandlers.onFs); } catch (_e) {}
        boundTopFsDoc = null;
      }
      window.removeEventListener("pagehide", boundHandlers.onExit);
      window.removeEventListener("beforeunload", boundHandlers.onExit);
      boundHandlers = null;
    }
    var mfBox = document.getElementById("lp-mouse-feel-box");
    if (mfBox && mfBox.parentNode) mfBox.parentNode.removeChild(mfBox);
    var imeSt = document.getElementById("lp-gm-ime-style");
    if (imeSt && imeSt.parentNode) imeSt.parentNode.removeChild(imeSt);
    activeCtx = null;
  }

  window.__LP_GAME_MODE__ = {
    isEnabled: function () { return gameModeOn; },
    isPointerLocked: function () { return Boolean(document.pointerLockElement); },
    setEnabled: function (on) {
      if (!activeCtx) return;
      gameModeOn = Boolean(on);
      savePref(gameModeOn);
      applyState(activeCtx, true);
    },
  };

  if (window.LumiNoxePlugins) {
    window.LumiNoxePlugins.register({
      id: "game_mode",
      icon: "🎮",
      scope: "stream",
      order: 60,
      defaultEnabled: true,
      name: {
        "zh-CN": "游戏模式（3D无限转向+禁输入法）",
        "zh-TW": "遊戲模式（3D無限轉向+禁輸入法）",
        en: "Game Mode (360° Lock + No IME)",
        ja: "ゲームモード（3D無限回転＋IME無効）",
      },
      desc: {
        "zh-CN": "锁定鼠标实现 3D 游戏无限转向（支持游戏模式/相对模式/Ctrl+Alt+L），并禁用双端输入法",
        "zh-TW": "鎖定滑鼠實現 3D 遊戲無限轉向（支援遊戲模式/相對模式/Ctrl+Alt+L），並停用雙端輸入法",
        en: "Engages Pointer Lock for 360° 3D turning (Game Mode / Relative / Ctrl+Alt+L) & disables IME",
        ja: "ポインタロックで3D無限回転を有効化し、ローカル・リモート双方のIMEを無効化",
      },
      setup: setup,
      teardown: teardown,
    });
  }
})();
