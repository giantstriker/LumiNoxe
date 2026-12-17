(function () {
  "use strict";

  // 0. Core Self-Stream Guard (blocks BOTH local & remote self-streaming BEFORE stream.js starts)
  // Prevents recursive screen capture freeze bugs on the host machine.
  (function initCoreSelfStreamGuard() {
    try {
      var host = (location.hostname || "").toLowerCase();
      var path = location.pathname || "";
      var nm = path.match(/^\/n\/([^/]+)/);
      var targetNodeId = nm ? decodeURIComponent(nm[1]) : "";
      var isStreamPage = /\/stream\.html$/i.test(path);
      var isDirectGateway = Boolean(window.__LNX_DIRECT_PORTS__);
      var isLoopback = !isDirectGateway && /^(localhost|127\.\d+\.\d+\.\d+|0\.0\.0\.0|\[?::1\]?)$/.test(host);
      var isLanHost = isLoopback || (!isDirectGateway && /^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.)/.test(host));
      var rawLang = (document.cookie.match(/(?:^|;\s*)lp_lang=([^;]+)/) || [null, navigator.language || "en"])[1] || "en";
      rawLang = decodeURIComponent(rawLang).toLowerCase().replace("_", "-");
      var I18N = {
        heading: "Self-Streaming Blocked",
        desc: "This browser is running on the host machine itself. Streaming a host to itself is disabled (both remote and local) to prevent recursive capture freezes. Please connect from a phone, tablet, or another PC.",
        banner: "🚫 Self-host detected: streaming to this PC itself is blocked to prevent screen freeze (you can still adjust Sunshine settings).",
        back: "← Back to Portal",
        close: "Close Tab",
      };
      if (rawLang.indexOf("zh-tw") === 0 || rawLang.indexOf("zh-hk") === 0 || rawLang.indexOf("hant") !== -1) {
        I18N = {
          heading: "已禁止本機自串流",
          desc: "偵測到目前瀏覽器執行於被控端本機上。為防止畫面無限遞迴擷取導致畫面凍結或異常，系統底層已禁止本機對自己發起遠端或本機串流。請使用手機、平板或其他電腦連線本機。",
          banner: "🚫 目前正在本機存取自身節點：底層已禁止自串流以防畫面凍結（仍可調整 Sunshine 設定）。",
          back: "← 返回控制門戶",
          close: "關閉分頁",
        };
      } else if (rawLang.indexOf("zh") === 0) {
        I18N = {
          heading: "已禁止本机自串流",
          desc: "检测到当前浏览器运行在被控端本机上。为防止画面无限递归捕获导致画面冻结或异常，系统底层已禁止本机对自己发起远程或本地串流。请使用手机、平板或其他电脑连接本机。",
          banner: "🚫 当前正在本机访问自身节点：底层已禁止自串流以防画面冻结（仍可调整 Sunshine 设置）。",
          back: "← 返回控制门户",
          close: "关闭标签页",
        };
      } else if (rawLang.indexOf("ja") === 0) {
        I18N = {
          heading: "自分自身への配信をブロックしました",
          desc: "このブラウザは配信元PC自身で動作しています。無限再帰キャプチャによる画面フリーズを防ぐため、リモート・ローカルを問わず自配信は禁止されています。スマホ・タブレット・別のPCから接続してください。",
          banner: "🚫 配信元PC自身からのアクセスを検出：画面フリーズ防止のため自配信は禁止されています（Sunshine設定の変更は可能です）。",
          back: "← ポータルへ戻る",
          close: "タブを閉じる",
        };
      }

      var selfDetected = isLoopback;
      var selfResolved = isLoopback;
      var trackedStreamSockets = [];
      var origFetch = typeof window.fetch === "function" ? window.fetch.bind(window) : null;
      var OrigWS = typeof window.WebSocket === "function" ? window.WebSocket : null;
      var OrigOpen = typeof window.open === "function" ? window.open.bind(window) : null;

      function isStreamApiUrl(u) {
        var s = String(u || "").toLowerCase();
        return s.indexOf("/api/host/stream/webrtc") !== -1 || s.indexOf("/api/host/stream/web_socket") !== -1;
      }

      function resolvePortalBackHref() {
        if (!isLanHost) return "/";
        try {
          var saved = localStorage.getItem("lp_portal_origin") || "";
          if (saved) return saved + "/";
        } catch (_e) {}
        return "";
      }

      function renderSelfBlockScreen() {
        var mount = function () {
          if (document.getElementById("lp-self-stream-block")) return;
          var backHref = resolvePortalBackHref();
          var el = document.createElement("div");
          el.id = "lp-self-stream-block";
          el.setAttribute("data-lp-popup", "1");
          ["mousedown","mouseup","pointerdown","pointerup","touchstart","touchend","wheel","click","keydown","keyup"].forEach(function (type) {
            el.addEventListener(type, function (event) { event.stopPropagation(); }, { passive: true });
          });
          el.style.cssText =
            "position:fixed;inset:0;z-index:2147483647;background:#F9F8F5;color:#292824;" +
            "display:flex;align-items:center;justify-content:center;padding:24px;box-sizing:border-box;" +
            "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','Microsoft YaHei',sans-serif;cursor:auto !important;";
          var box = document.createElement("div");
          box.style.cssText =
            "max-width:480px;width:100%;background:#FFFEFA;border:1px solid #E8B9B3;border-radius:18px;" +
            "padding:28px 24px;text-align:center;box-shadow:0 18px 42px rgba(41,40,36,.12);";
          var ico = document.createElement("div");
          ico.style.cssText = "line-height:1;margin-bottom:14px;";
          ico.innerHTML = '<svg aria-hidden="true" width="54" height="54" viewBox="0 0 54 54"><circle cx="27" cy="27" r="27" fill="#FCECEA"/><circle cx="27" cy="27" r="14" stroke="#9F3D31" stroke-width="2.4" fill="none"/><line x1="17.5" y1="17.5" x2="36.5" y2="36.5" stroke="#9F3D31" stroke-width="2.4" stroke-linecap="round"/></svg>';
          var h1 = document.createElement("h1");
          h1.style.cssText = "margin:0 0 12px;font-size:21px;color:#9F3D31;";
          h1.textContent = I18N.heading;
          var p = document.createElement("p");
          p.style.cssText = "margin:0 0 20px;font-size:14px;line-height:1.7;color:#706E65;";
          p.textContent = I18N.desc;
          var btn = document.createElement("button");
          btn.type = "button";
          btn.style.cssText =
            "padding:10px 22px;border-radius:11px;border:0;background:#D97757;color:#FFFEFA;" +
            "font-weight:700;font-size:14px;cursor:pointer;";
          btn.textContent = backHref ? I18N.back : I18N.close;
          btn.addEventListener("click", function () {
            if (backHref) {
              location.href = backHref;
            } else {
              window.close();
            }
          });
          box.appendChild(ico);
          box.appendChild(h1);
          if (targetNodeId) {
            var badge = document.createElement("div");
            badge.style.cssText =
              "display:inline-block;margin-bottom:16px;padding:4px 10px;border-radius:999px;" +
              "background:#1e293b;color:#94a3b8;font-size:12px;font-family:ui-monospace,Consolas,monospace;";
            badge.textContent = targetNodeId;
            box.appendChild(badge);
          }
          box.appendChild(p);
          box.appendChild(btn);
          el.appendChild(box);
          (document.body || document.documentElement).appendChild(el);
        };
        if (document.body) mount();
        else document.addEventListener("DOMContentLoaded", mount, { once: true });
      }

      function renderIndexSelfBanner() {
        var mount = function () {
          if (document.getElementById("lp-self-index-banner")) return;
          var bar = document.createElement("div");
          bar.id = "lp-self-index-banner";
          bar.style.cssText =
            "position:fixed;bottom:14px;left:50%;transform:translateX(-50%);z-index:10050;" +
            "max-width:min(92vw,720px);padding:10px 16px;border-radius:12px;" +
            "background:rgba(69,10,10,0.94);border:1px solid #ef4444;color:#fecaca;" +
            "font-size:13px;font-weight:600;line-height:1.5;box-shadow:0 10px 28px rgba(0,0,0,.45);" +
            "backdrop-filter:blur(8px);text-align:center;";
          bar.textContent = I18N.banner;
          document.body.appendChild(bar);
        };
        if (document.body) mount();
        else document.addEventListener("DOMContentLoaded", mount, { once: true });
      }

      function enforceSelfBlockNow() {
        selfDetected = true;
        window.__LP_SELF_STREAM_BLOCKED__ = true;
        for (var i = 0; i < trackedStreamSockets.length; i++) {
          try { trackedStreamSockets[i].close(4003, "self_stream_forbidden"); } catch (_e) {}
        }
        trackedStreamSockets = [];
        if (isStreamPage) {
          renderSelfBlockScreen();
        } else {
          renderIndexSelfBanner();
        }
      }

      function probeIdentityUrl(url) {
        if (!origFetch) return Promise.resolve(null);
        var ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
        var tid = ctrl ? setTimeout(function () { try { ctrl.abort(); } catch (_e) {} }, 450) : null;
        return origFetch(url, { mode: "cors", cache: "no-store", signal: ctrl ? ctrl.signal : undefined })
          .then(function (r) {
            if (tid) clearTimeout(tid);
            if (!r || !r.ok) return null;
            return r.json().catch(function () { return null; });
          })
          .catch(function () {
            if (tid) clearTimeout(tid);
            return null;
          });
      }

      // If running inside LumiNoxe Android APK, read its built-in native P2P hole-punching helper node_id
      try {
        var _ab = window.LumiNoxeAndroid || (window.parent && window.parent !== window && window.parent.LumiNoxeAndroid);
        if (_ab && typeof _ab.getLocalHelperNodeId === "function") {
          var _apkHid = String(_ab.getLocalHelperNodeId() || "").trim();
          if (_apkHid) window.__LP_LOCAL_HELPER_NODE_ID__ = _apkHid;
        }
      } catch (_apkHErr) {}

      var selfCheckPromise;
      if (isLoopback) {
        enforceSelfBlockNow();
        selfCheckPromise = Promise.resolve(true);
      } else if (isDirectGateway) {
        selfResolved = true;
        selfCheckPromise = Promise.resolve(false);
      } else {
        // Each probe marks whether it queries the TARGET host directly (isTarget) vs local loopback (127.0.0.1).
        // Loopback probes MUST match targetNodeId so Machine A can still stream Machine B over LAN or WAN!
        var probes = [{ url: "http://127.0.0.1:47999/lp-api/self-identity", isTarget: false }];
        if (isLanHost) {
          var pNum = parseInt(location.port || "8091", 10) || 8091;
          var bp = pNum + 1;
          probes.push({ url: "http://" + location.hostname + ":" + bp + "/lp-api/self-identity", isTarget: true });
          probes.push({ url: "http://127.0.0.1:" + bp + "/lp-api/self-identity", isTarget: false });
        } else {
          probes.push({ url: "http://127.0.0.1:8092/lp-api/self-identity", isTarget: false });
          probes.push({ url: "http://127.0.0.1:8091/lp-api/self-identity", isTarget: false });
        }
        selfCheckPromise = Promise.all(
          probes.map(function (p) {
            return probeIdentityUrl(p.url).then(function (d) {
              return { d: d, isTarget: p.isTarget };
            });
          })
        ).then(function (arr) {
          selfResolved = true;
          for (var i = 0; i < arr.length; i++) {
            var item = arr[i];
            var d = item && item.d;
            if (!d || !d.ok || !d.is_same_host) continue;
            var nid = String(d.node_id || "");
            var match = item.isTarget ? true : Boolean(nid && targetNodeId && nid === targetNodeId);
            if (!match && !item.isTarget && nid && targetNodeId && nid !== targetNodeId) {
              window.__LP_LOCAL_HELPER_NODE_ID__ = nid;
            }
            if (match) {
              enforceSelfBlockNow();
              if (!isLanHost && origFetch && nid && d.self_proof && d.bucket) {
                origFetch("/lp-api/self-guard/bind", {
                  method: "POST",
                  credentials: "same-origin",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({ node_id: nid, self_proof: d.self_proof, bucket: d.bucket }),
                }).catch(function () {});
              }
              return true;
            }
          }
          return false;
        });
      }

      // Gate stream-start HTTP requests (WebRTC offer / ICE) BEFORE they can reach web-server.exe
      // Also enforce explicit button-click-only stream claim (direct F5 refresh NEVER auto-streams or kicks active stream!)
      var CLICK_INTENT_KEY = "lp_stream_click_intent_v1";
      var gateLang = "en";
      if (rawLang.indexOf("zh-tw") === 0 || rawLang.indexOf("zh-hk") === 0 || rawLang.indexOf("hant") !== -1) gateLang = "zh-TW";
      else if (rawLang.indexOf("zh") === 0) gateLang = "zh-CN";
      else if (rawLang.indexOf("ja") === 0) gateLang = "ja";
      var GATE_TEXT = {
        "zh-CN": {
          title: "点击按钮以申请串流",
          desc: "为避免直接刷新页面或恢复标签页意外抢占现有会话，必须点击下方按钮发起一次新的串流申请；若已有其他设备正在串流，新申请将接管画面并断开旧连接。",
          btn_start: "▶ 点击开始 / 接管串流",
          btn_claiming: "⏳ 正在申请串流通道…",
          btn_back: "← 返回应用列表",
          hint_reload: "检测到页面刷新，已暂停自动连接",
        },
        "zh-TW": {
          title: "點擊按鈕以申請串流",
          desc: "為避免直接重新整理頁面或還原分頁意外頂號，必須點擊下方按鈕發起新的串流申請；若已有其他裝置正在串流，新申請將接管畫面並中斷舊連線。",
          btn_start: "▶ 點擊開始 / 接管串流",
          btn_claiming: "⏳ 正在申請串流通道…",
          btn_back: "← 返回應用列表",
          hint_reload: "偵測到頁面重新整理，已暫停自動連線",
        },
        en: {
          title: "Click to Request Stream",
          desc: "Direct page refresh or restored tabs will not auto-connect or hijack an active stream. Click below to start a new stream request (which will take over from any older active stream).",
          btn_start: "▶ Start / Take Over Stream",
          btn_claiming: "⏳ Requesting stream slot…",
          btn_back: "← Back to Apps",
          hint_reload: "Page reload detected — auto-connect paused",
        },
        ja: {
          title: "ボタンをクリックして配信を申請",
          desc: "ページ更新やタブ復元による意図しない乗っ取りを防ぐため、下のボタンを押して新しい配信申請を行ってください（既存の古い配信は自動的に終了します）。",
          btn_start: "▶ 配信を開始 / 引き継ぐ",
          btn_claiming: "⏳ 配信スロットを申請中…",
          btn_back: "← アプリ一覧へ戻る",
          hint_reload: "ページ再読み込みを検出したため自動接続を一時停止しました",
        },
      }[gateLang];

      function randId() {
        try {
          if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
            return crypto.randomUUID();
          }
        } catch (_re) {}
        return Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10);
      }

      // One-shot zero-extra-tap fullscreen helper:
      // Called SYNCHRONOUSLY inside the user's explicit stream-start click (either clicking an app card
      // on index.html or clicking Start/Takeover on stream.html). Enters fullscreen ONCE with zero extra
      // screen tap and NEVER re-forces fullscreen if the user later exits.
      var isMobileLike = /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent || "") ||
        (navigator.userAgentData && navigator.userAgentData.platform === "Android") ||
        (typeof navigator.maxTouchPoints === "number" && navigator.maxTouchPoints > 1 && window.innerWidth <= 1024);

      function enterOneShotFullscreen(targetDoc) {
        try {
          var doc = targetDoc || document;
          try {
            if (!targetDoc && window.top && window.top !== window && window.top.document) {
              doc = window.top.document;
            }
          } catch (_te) {}
          if (!doc || doc.fullscreenElement || doc.webkitFullscreenElement) return;
          var el = doc.documentElement || doc.body;
          if (!el) return;
          var fn = el.requestFullscreen || el.webkitRequestFullscreen;
          if (typeof fn !== "function") return;
          var p;
          try {
            p = fn.call(el, { navigationUI: "hide" });
          } catch (_optErr) {
            try { p = fn.call(el); } catch (_opt2) { p = null; }
          }
          var lockLandscapeOnce = function () {
            if (!isMobileLike) return;
            try {
              var scr = (doc.defaultView && doc.defaultView.screen) || screen;
              if (scr && scr.orientation && typeof scr.orientation.lock === "function") {
                var lp = scr.orientation.lock("landscape");
                if (lp && typeof lp.catch === "function") {
                  lp.catch(function () {
                    try {
                      var lp2 = scr.orientation.lock("landscape-primary");
                      if (lp2 && typeof lp2.catch === "function") lp2.catch(function () {});
                    } catch (_e2) {}
                  });
                }
              }
            } catch (_oe) {}
          };
          if (p && typeof p.then === "function") {
            p.then(lockLandscapeOnce, function () {});
          } else {
            lockLandscapeOnce();
          }
        } catch (_fe) {}
      }
      window.__LP_ENTER_ONESHOT_FS__ = enterOneShotFullscreen;

      function isInSameOriginHostFrame() {
        try {
          return Boolean(window.top && window.top !== window && window.top.location.origin === location.origin);
        } catch (_e) {
          return false;
        }
      }

      function toggleLumiNoxeFullscreen() {
        try {
          var topDoc = isInSameOriginHostFrame() ? window.top.document : null;
          if (document.fullscreenElement || document.webkitFullscreenElement) {
            var exLocal = document.exitFullscreen || document.webkitExitFullscreen;
            if (typeof exLocal === "function") {
              var p1 = exLocal.call(document);
              if (p1 && typeof p1.catch === "function") p1.catch(function () {});
            }
            return false;
          }
          if (topDoc && (topDoc.fullscreenElement || topDoc.webkitFullscreenElement)) {
            var exTop = topDoc.exitFullscreen || topDoc.webkitExitFullscreen;
            if (typeof exTop === "function") {
              var p2 = exTop.call(topDoc);
              if (p2 && typeof p2.catch === "function") p2.catch(function () {});
            }
            return false;
          }
          enterOneShotFullscreen(topDoc || document);
          return true;
        } catch (_tfe) {
          return false;
        }
      }
      window.__LP_TOGGLE_FS__ = toggleLumiNoxeFullscreen;

      // Dedicated F11 fullscreen shortcut (works standalone, inside fullscreen host iframe, and under Keyboard Lock)
      function onF11FullscreenKey(ev) {
        if (!ev || ev.code !== "F11" || ev.ctrlKey || ev.altKey || ev.shiftKey || ev.metaKey) return;
        if (!isStreamPage && !document.getElementById("lp-fs-stream-host")) return;
        ev.preventDefault();
        ev.stopImmediatePropagation();
        if (ev.type === "keydown" && !ev.repeat) {
          toggleLumiNoxeFullscreen();
        }
      }
      window.addEventListener("keydown", onF11FullscreenKey, true);
      window.addEventListener("keyup", onF11FullscreenKey, true);

      if (isStreamPage && isInSameOriginHostFrame()) {
        // Inside same-document fullscreen host iframe: closing stream returns cleanly to index.html
        try {
          window.close = function () {
            try { window.parent.postMessage({ type: "lp-close-stream-frame" }, location.origin); } catch (_ce) {}
          };
        } catch (_wc) {}
        // Sync Moonlight's sidebar Fullscreen toggle button with parent window.top fullscreen state
        document.addEventListener("click", function (ev) {
          var btn = ev && ev.target && typeof ev.target.closest === "function"
            ? ev.target.closest("#sidebar-root button")
            : null;
          if (!btn || btn.dataset.lpCustom) return;
          var txt = (btn.innerText || btn.textContent || "").trim().toLowerCase();
          if (
            txt.indexOf("fullscreen") !== -1 || txt.indexOf("全屏") !== -1 ||
            txt.indexOf("全螢幕") !== -1 || txt.indexOf("フルスクリーン") !== -1
          ) {
            try {
              ev.preventDefault();
              ev.stopImmediatePropagation();
              toggleLumiNoxeFullscreen();
            } catch (_fe2) {}
          }
        }, true);
      }

      function grantStreamClick(source, nid) {
        try {
          localStorage.setItem(
            CLICK_INTENT_KEY,
            JSON.stringify({
              token: randId(),
              source: String(source || "app_click"),
              nodeId: String(nid || targetNodeId || ""),
              ts: Date.now(),
            })
          );
        } catch (_ge) {}
      }
      window.__LP_GRANT_STREAM_CLICK__ = grantStreamClick;

      var streamTabId = randId();
      var streamDeviceId = "";
      try {
        streamDeviceId = localStorage.getItem("lp_stream_device_id_v1") || "";
        if (!streamDeviceId) {
          streamDeviceId = randId();
          localStorage.setItem("lp_stream_device_id_v1", streamDeviceId);
        }
      } catch (_de) {
        streamDeviceId = streamTabId;
      }

      var claimInfo = {
        tabId: streamTabId,
        deviceId: streamDeviceId,
        claimId: "",
        gen: 0,
        claimed: false,
      };
      window.__LP_STREAM_CLAIM_INFO__ = claimInfo;

      var wsBlockedWhileGated = false;
      var claimResolved = false;
      var resolveClaimReady = null;
      var claimReadyPromise = new Promise(function (resolve) {
        resolveClaimReady = resolve;
      });
      window.__LP_STREAM_CLAIM_READY__ = claimReadyPromise;

      function broadcastTabClaim() {
        try {
          if (typeof BroadcastChannel !== "undefined") {
            var bc = new BroadcastChannel("lp_stream_tab_lock");
            bc.postMessage({
              type: "claim",
              tabId: claimInfo.tabId,
              claimId: claimInfo.claimId,
              nodeId: targetNodeId,
              ts: Date.now(),
            });
            setTimeout(function () { try { bc.close(); } catch (_c) {} }, 250);
          }
        } catch (_bce) {}
      }

      function performStreamClaim() {
        if (claimInfo.claimed) return Promise.resolve(claimInfo);
        return selfCheckPromise.then(function (blocked) {
          if (blocked || selfDetected) {
            enforceSelfBlockNow();
            return Promise.reject(new Error("self_stream_forbidden"));
          }
          var doFinish = function (d) {
            if (d && d.ok) {
              claimInfo.claimId = String(d.claim_id || "");
              claimInfo.gen = Number(d.gen || 0) || 0;
            }
            claimInfo.claimed = true;
            claimResolved = true;
            broadcastTabClaim();
            if (resolveClaimReady) resolveClaimReady(claimInfo);
            return claimInfo;
          };
          if (targetNodeId && !isLanHost && origFetch) {
            return origFetch("/lp-api/nodes/" + encodeURIComponent(targetNodeId) + "/stream-claim", {
              method: "POST",
              credentials: "same-origin",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ tab_id: claimInfo.tabId, device_id: claimInfo.deviceId }),
            })
              .then(function (r) { return r && r.ok ? r.json().catch(function () { return null; }) : null; })
              .then(doFinish, function () { return doFinish(null); });
          }
          return doFinish(null);
        });
      }

      function renderStreamClickGate(isReloadNav) {
        var mount = function () {
          if (selfDetected || claimResolved || document.getElementById("lp-stream-gate-overlay")) return;
          var ov = document.createElement("div");
          ov.id = "lp-stream-gate-overlay";
          ov.setAttribute("data-lp-popup", "1");
          ov.className = "open";
          ov.style.cssText =
            "position:fixed;inset:0;z-index:10095;display:flex;align-items:center;justify-content:center;" +
            "background:radial-gradient(circle at top,#102241 0%,#060b16 74%);color:#f8fafc;padding:20px;" +
            "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','Microsoft YaHei',sans-serif;cursor:auto !important;";
          var card = document.createElement("div");
          card.style.cssText =
            "max-width:480px;width:100%;background:rgba(15,23,42,0.94);border:1px solid rgba(56,189,248,0.45);" +
            "border-radius:18px;padding:28px 24px;text-align:center;box-shadow:0 24px 64px rgba(0,0,0,0.68);cursor:auto !important;";
          var icon = document.createElement("div");
          icon.innerHTML = '<svg aria-hidden="true" width="56" height="56" viewBox="0 0 56 56"><circle cx="28" cy="28" r="28" fill="#faece4"/><rect x="13" y="16" width="30" height="21" rx="4" stroke="#ad4f32" stroke-width="2" fill="none"/><path d="M25 21l9 5.5-9 5.5zM21 41h14" stroke="#ad4f32" fill="#ad4f32" stroke-linejoin="round" stroke-linecap="round" stroke-width="1.6"/></svg>';
          icon.style.cssText = "font-size:42px;line-height:1;margin-bottom:12px;";
          var h2 = document.createElement("h2");
          h2.textContent = GATE_TEXT.title;
          h2.style.cssText = "margin:0 0 10px;font-size:20px;font-weight:700;color:#e0f2fe;";
          var p = document.createElement("p");
          p.textContent = GATE_TEXT.desc;
          p.style.cssText = "margin:0 0 16px;font-size:13.5px;line-height:1.65;color:#cbd5e1;";
          card.appendChild(icon);
          card.appendChild(h2);
          card.appendChild(p);
          if (isReloadNav) {
            var tag = document.createElement("div");
            tag.textContent = "ℹ " + GATE_TEXT.hint_reload;
            tag.style.cssText =
              "display:inline-block;margin:0 0 18px;padding:4px 12px;border-radius:999px;font-size:12px;font-weight:600;" +
              "background:rgba(245,158,11,0.16);border:1px solid rgba(251,191,36,0.42);color:#fde68a;";
            card.appendChild(tag);
          }
          var acts = document.createElement("div");
          acts.style.cssText = "display:flex;gap:10px;justify-content:center;flex-wrap:wrap;margin-top:4px;";
          var backBtn = document.createElement("button");
          backBtn.type = "button";
          backBtn.textContent = GATE_TEXT.btn_back;
          backBtn.style.cssText =
            "padding:10px 18px;border-radius:10px;border:1px solid rgba(148,163,184,0.35);background:#1e293b;" +
            "color:#e2e8f0;font-size:14px;font-weight:600;cursor:pointer !important;";
          backBtn.addEventListener("click", function (e) {
            e.preventDefault();
            e.stopPropagation();
            if (isInSameOriginHostFrame()) {
              try { window.parent.postMessage({ type: "lp-close-stream-frame" }, location.origin); return; } catch (_ce) {}
            }
            location.replace("./");
          });
          var goBtn = document.createElement("button");
          goBtn.type = "button";
          goBtn.id = "lp-stream-gate-go";
          goBtn.textContent = GATE_TEXT.btn_start;
          goBtn.style.cssText =
            "padding:10px 22px;border-radius:10px;border:1px solid rgba(56,189,248,0.7);background:#0284c7;" +
            "color:#ffffff;font-size:14px;font-weight:700;cursor:pointer !important;" +
            "box-shadow:0 8px 24px rgba(2,132,199,0.38);";
          goBtn.addEventListener("click", function (e) {
            e.preventDefault();
            e.stopPropagation();
            if (goBtn.disabled) return;
            // Enter fullscreen SYNCHRONOUSLY inside this single button click (one-shot, zero extra tap!)
            enterOneShotFullscreen();
            goBtn.disabled = true;
            goBtn.textContent = GATE_TEXT.btn_claiming;
            if (wsBlockedWhileGated) {
              grantStreamClick("reclaim_btn", targetNodeId);
              location.reload();
              return;
            }
            performStreamClaim().then(function () {
              if (ov && ov.parentNode) ov.parentNode.removeChild(ov);
              try {
                if (window.LumiNoxePlugins && typeof window.LumiNoxePlugins.syncUiCursor === "function") {
                  window.LumiNoxePlugins.syncUiCursor();
                }
              } catch (_se) {}
            }, function () {
              goBtn.disabled = false;
              goBtn.textContent = GATE_TEXT.btn_start;
            });
          });
          acts.appendChild(backBtn);
          acts.appendChild(goBtn);
          card.appendChild(acts);
          ov.appendChild(card);
          ["keydown", "keyup", "mousedown", "mouseup", "pointerdown", "pointerup", "touchstart", "touchend"].forEach(function (evName) {
            ov.addEventListener(evName, function (ev) { ev.stopPropagation(); });
          });
          (document.body || document.documentElement).appendChild(ov);
        };
        if (document.body) mount();
        else document.addEventListener("DOMContentLoaded", mount, { once: true });
      }

      if (isStreamPage) {
        var navType = "";
        try {
          var navEntries = performance.getEntriesByType && performance.getEntriesByType("navigation");
          if (navEntries && navEntries[0]) navType = String(navEntries[0].type || "");
        } catch (_ne) {}

        var explicitClickAuthorized = false;
        try {
          var rawIntent = localStorage.getItem(CLICK_INTENT_KEY);
          if (rawIntent) {
            var intent = JSON.parse(rawIntent);
            var fresh = intent && intent.ts && (Date.now() - Number(intent.ts)) < 12000;
            var nodeMatch = !intent.nodeId || !targetNodeId || intent.nodeId === targetNodeId;
            if (fresh && nodeMatch) {
              if (intent.source === "reclaim_btn") {
                explicitClickAuthorized = true;
                localStorage.removeItem(CLICK_INTENT_KEY);
              } else if (navType !== "reload" && navType !== "back_forward" && intent.source === "app_click") {
                explicitClickAuthorized = true;
                localStorage.removeItem(CLICK_INTENT_KEY);
              }
            } else {
              localStorage.removeItem(CLICK_INTENT_KEY);
            }
          }
        } catch (_ie) {}

        window.__LP_STREAM_NEEDS_CLICK__ = !explicitClickAuthorized;
        if (explicitClickAuthorized) {
          performStreamClaim().catch(function () {});
        } else {
          renderStreamClickGate(navType === "reload");
        }
      }

      var cancelSent = false;
      var streamHostIdNum = NaN;
      try {
        var qsHostId = new URLSearchParams(location.search || "").get("hostId");
        if (qsHostId !== null && qsHostId !== "") {
          var parsedHid = parseInt(qsHostId, 10);
          if (Number.isFinite(parsedHid)) streamHostIdNum = parsedHid;
        }
      } catch (_hpe) {}

      function sendHostCancelOnce(reason) {
        if (cancelSent) return false;
        if (!Number.isFinite(streamHostIdNum)) return false;
        if (selfDetected || !claimInfo.claimed) return false;
        if (window.__LP_MODE_SWITCHING__ || window.__LP_KICKED__) return false;
        cancelSent = true;
        window.__LP_HOST_CANCEL_SENT__ = true;
        if (!origFetch) return false;
        try {
          origFetch("./api/host/cancel", {
            method: "POST",
            credentials: "same-origin",
            keepalive: true,
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ host_id: streamHostIdNum }),
          }).catch(function () {});
        } catch (_ce) {}
        return true;
      }
      window.__LP_CANCEL_HOST_SESSION__ = sendHostCancelOnce;

      if (isStreamPage) {
        // Plan B: Terminate Sunshine session cleanly on browser close / tab unload / Exit Stream click
        // (skipped automatically during WebRTC<->WSS mode switch or when kicked by a newer device).
        window.addEventListener("pagehide", function () {
          sendHostCancelOnce("pagehide");
        });
        window.addEventListener("beforeunload", function () {
          sendHostCancelOnce("beforeunload");
        });
        document.addEventListener("click", function (ev) {
          var btn = ev && ev.target && typeof ev.target.closest === "function"
            ? ev.target.closest("#sidebar-root button")
            : null;
          if (!btn || btn.dataset.lpCustom) return;
          var isExit = btn.dataset.lpNativeExit === "1";
          if (!isExit) {
            var low = (btn.innerText || btn.textContent || "").trim().toLowerCase();
            isExit = low === "exit" || low.indexOf("退出") !== -1 || low.indexOf("終了") !== -1 || low.indexOf("salir") !== -1;
          }
          if (isExit) {
            window.__LP_USER_EXITED__ = true;
            sendHostCancelOnce("exit_btn");
          }
        }, true);

        // 1-Hour Inactivity Auto-Disconnect (works even if optional plugins are disabled)
        (function initOneHourIdleDisconnect() {
          var IDLE_LIMIT_MS = 60 * 60 * 1000; // 1 hour
          var IDLE_WARN_MS = 60 * 1000;       // 60s countdown warning before disconnect
          var lastActAt = Date.now();
          var lastMoveActAt = 0;
          var idleDisconnected = false;
          var warnEl = null;

          var IDLE_I18N = {
            "zh-CN": {
              warn: "⏱️ 已连续无操作 59 分钟，将于 {s} 秒后自动断开串流（任意操作可取消）",
              title: "⏱️ 已因 1 小时无操作自动断开",
              desc: "检测到连续 60 分钟无键鼠、触控或手柄操作，系统已自动断开串流并结束被控端会话，以节省带宽与显卡资源。",
              btn_back: "← 返回应用列表",
              btn_restart: "▶ 重新开始串流",
            },
            "zh-TW": {
              warn: "⏱️ 已連續無操作 59 分鐘，將於 {s} 秒後自動中斷串流（任意操作可取消）",
              title: "⏱️ 已因 1 小時無操作自動中斷",
              desc: "偵測到連續 60 分鐘無鍵鼠、觸控或手把操作，系統已自動中斷串流並結束被控端工作階段，以節省頻寬與顯示卡資源。",
              btn_back: "← 返回應用列表",
              btn_restart: "▶ 重新開始串流",
            },
            en: {
              warn: "⏱️ Inactive for 59 min — stream will disconnect in {s}s (move or press any key to cancel)",
              title: "⏱️ Disconnected After 1 Hour of Inactivity",
              desc: "No keyboard, mouse, touch, or gamepad input was detected for 60 minutes. The stream and host session have been cleanly closed.",
              btn_back: "← Back to Apps",
              btn_restart: "▶ Start New Stream",
            },
            ja: {
              warn: "⏱️ 59分間操作がありません。{s}秒後に自動切断されます（操作すると解除）",
              title: "⏱️ 1時間無操作のため自動切断しました",
              desc: "60分間キーボード・マウス・タッチ・コントローラー入力がなかったため、配信とホストセッションを自動終了しました。",
              btn_back: "← アプリ一覧へ戻る",
              btn_restart: "▶ 配信を再開",
            },
          }[gateLang];

          function hideWarnPill() {
            if (warnEl) warnEl.style.display = "none";
          }

          function showWarnPill(remSec) {
            if (!document.body) return;
            if (!warnEl) {
              warnEl = document.createElement("div");
              warnEl.id = "lp-idle-warn-pill";
              warnEl.style.cssText =
                "position:fixed;top:60px;left:50%;transform:translateX(-50%);z-index:99992;" +
                "max-width:min(92vw,640px);padding:8px 16px;border-radius:999px;" +
                "background:rgba(120,53,15,0.94);border:1px solid rgba(251,191,36,0.72);color:#fef3c7;" +
                "font-size:12.5px;font-weight:700;text-align:center;pointer-events:none;" +
                "box-shadow:0 8px 24px rgba(0,0,0,0.48);backdrop-filter:blur(8px);";
              document.body.appendChild(warnEl);
            }
            var topPx = 14;
            try {
              var hud = document.getElementById("lp-stats-hud");
              if (hud && hud.isConnected && getComputedStyle(hud).display !== "none") {
                var hr = hud.getBoundingClientRect();
                if (hr && hr.height > 4 && hr.bottom > 0) topPx = Math.round(hr.bottom + 10);
              }
            } catch (_he) {}
            warnEl.style.top = topPx + "px";
            warnEl.textContent = IDLE_I18N.warn.replace("{s}", String(Math.max(1, remSec)));
            warnEl.style.display = "block";
          }

          function markIdleActivity() {
            if (idleDisconnected) return;
            lastActAt = Date.now();
            hideWarnPill();
          }
          window.__LP_MARK_ACTIVITY__ = markIdleActivity;

          ["keydown", "keyup", "mousedown", "mouseup", "pointerdown", "touchstart", "wheel"].forEach(function (evName) {
            window.addEventListener(evName, markIdleActivity, { capture: true, passive: true });
          });
          var markMoveThrottled = function () {
            if (idleDisconnected) return;
            var now = Date.now();
            if (now - lastMoveActAt < 1000) return;
            lastMoveActAt = now;
            lastActAt = now;
            hideWarnPill();
          };
          window.addEventListener("mousemove", markMoveThrottled, { capture: true, passive: true });
          window.addEventListener("touchmove", markMoveThrottled, { capture: true, passive: true });

          function renderIdleDisconnectScreen() {
            var mount = function () {
              if (document.getElementById("lp-idle-disconnect-overlay")) return;
              var ov = document.createElement("div");
              ov.id = "lp-idle-disconnect-overlay";
              ov.setAttribute("data-lp-popup", "1");
              ov.className = "open";
              ov.style.cssText =
                "position:fixed;inset:0;z-index:10098;display:flex;align-items:center;justify-content:center;" +
                "background:radial-gradient(circle at top,#102241 0%,#060b16 74%);color:#f8fafc;padding:20px;" +
                "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','Microsoft YaHei',sans-serif;cursor:auto !important;";
              var card = document.createElement("div");
              card.style.cssText =
                "max-width:480px;width:100%;background:rgba(15,23,42,0.95);border:1px solid rgba(251,191,36,0.45);" +
                "border-radius:18px;padding:28px 24px;text-align:center;box-shadow:0 24px 64px rgba(0,0,0,0.68);cursor:auto !important;";
              var h2 = document.createElement("h2");
              h2.textContent = IDLE_I18N.title;
              h2.style.cssText = "margin:0 0 12px;font-size:20px;font-weight:700;color:#fde68a;";
              var p = document.createElement("p");
              p.textContent = IDLE_I18N.desc;
              p.style.cssText = "margin:0 0 20px;font-size:13.5px;line-height:1.65;color:#cbd5e1;";
              var acts = document.createElement("div");
              acts.style.cssText = "display:flex;gap:10px;justify-content:center;flex-wrap:wrap;";
              var backBtn = document.createElement("button");
              backBtn.type = "button";
              backBtn.textContent = IDLE_I18N.btn_back;
              backBtn.style.cssText =
                "padding:10px 18px;border-radius:10px;border:1px solid rgba(148,163,184,0.35);background:#1e293b;" +
                "color:#e2e8f0;font-size:14px;font-weight:600;cursor:pointer !important;";
              backBtn.addEventListener("click", function (e) {
                e.preventDefault();
                e.stopPropagation();
                if (isInSameOriginHostFrame()) {
                  try { window.parent.postMessage({ type: "lp-close-stream-frame" }, location.origin); return; } catch (_ce) {}
                }
                location.replace("./");
              });
              var restartBtn = document.createElement("button");
              restartBtn.type = "button";
              restartBtn.textContent = IDLE_I18N.btn_restart;
              restartBtn.style.cssText =
                "padding:10px 20px;border-radius:10px;border:1px solid rgba(56,189,248,0.7);background:#0284c7;" +
                "color:#ffffff;font-size:14px;font-weight:700;cursor:pointer !important;";
              restartBtn.addEventListener("click", function (e) {
                e.preventDefault();
                e.stopPropagation();
                enterOneShotFullscreen();
                grantStreamClick("reclaim_btn", targetNodeId);
                location.reload();
              });
              acts.appendChild(backBtn);
              acts.appendChild(restartBtn);
              card.appendChild(h2);
              card.appendChild(p);
              card.appendChild(acts);
              ov.appendChild(card);
              ["keydown", "keyup", "mousedown", "mouseup", "pointerdown", "pointerup", "touchstart", "touchend"].forEach(function (evName) {
                ov.addEventListener(evName, function (ev) { ev.stopPropagation(); });
              });
              (document.body || document.documentElement).appendChild(ov);
              try {
                if (window.LumiNoxePlugins && typeof window.LumiNoxePlugins.syncUiCursor === "function") {
                  window.LumiNoxePlugins.syncUiCursor();
                }
              } catch (_se) {}
            };
            if (document.body) mount();
            else document.addEventListener("DOMContentLoaded", mount, { once: true });
          }

          function executeIdleDisconnect() {
            if (idleDisconnected || window.__LP_KICKED__ || selfDetected) return;
            idleDisconnected = true;
            window.__LP_IDLE_DISCONNECTED__ = true;
            window.__LP_USER_EXITED__ = true;
            hideWarnPill();
            try {
              if (document.pointerLockElement && typeof document.exitPointerLock === "function") {
                document.exitPointerLock();
              }
            } catch (_pe) {}
            try {
              if (document.fullscreenElement && typeof document.exitFullscreen === "function") {
                document.exitFullscreen().catch(function () {});
              } else if (isInSameOriginHostFrame() && window.top.document.fullscreenElement) {
                window.top.document.exitFullscreen().catch(function () {});
              }
            } catch (_fe) {}
            // 1. Stop WebRTC / WS stream transport immediately
            try {
              var br = window.__LP_STREAM_BRIDGE__;
              if (br && br.stream && typeof br.stream.stop === "function") {
                Promise.resolve(br.stream.stop()).catch(function () {});
              }
            } catch (_se) {}
            for (var i = 0; i < trackedStreamSockets.length; i++) {
              try { trackedStreamSockets[i].close(1000, "idle_timeout"); } catch (_wsErr) {}
            }
            trackedStreamSockets = [];
            // 2. Release Hub lease (WAN)
            try {
              if (targetNodeId && !isLanHost && origFetch) {
                origFetch("/lp-api/nodes/" + encodeURIComponent(targetNodeId) + "/stream-lease/release", {
                  method: "POST",
                  credentials: "same-origin",
                  keepalive: true,
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({ tab_id: claimInfo.tabId, device_id: claimInfo.deviceId }),
                }).catch(function () {});
              }
            } catch (_le) {}
            // 3. Terminate Sunshine session cleanly (Plan B)
            sendHostCancelOnce("idle_1h");
            // 4. Show clean overlay card
            renderIdleDisconnectScreen();
          }

          var tickCount = 0;
          setInterval(function () {
            if (idleDisconnected || window.__LP_KICKED__ || selfDetected || !claimInfo.claimed) return;
            tickCount += 1;
            // Poll physical/virtual gamepads every 5s so controller gamers never get false idle timeout
            if (tickCount % 5 === 0) {
              try {
                var pads = navigator.getGamepads ? (navigator.getGamepads() || []) : [];
                for (var pi = 0; pi < pads.length; pi++) {
                  var p = pads[pi];
                  if (!p) continue;
                  var active = false;
                  if (p.buttons) {
                    for (var bi = 0; bi < p.buttons.length; bi++) {
                      if (p.buttons[bi] && p.buttons[bi].pressed) { active = true; break; }
                    }
                  }
                  if (!active && p.axes) {
                    for (var ai = 0; ai < p.axes.length; ai++) {
                      if (Math.abs(p.axes[ai]) > 0.22) { active = true; break; }
                    }
                  }
                  if (active) {
                    markIdleActivity();
                    break;
                  }
                }
              } catch (_gpe) {}
            }
            var elapsed = Date.now() - lastActAt;
            var remaining = IDLE_LIMIT_MS - elapsed;
            if (remaining <= 0) {
              executeIdleDisconnect();
            } else if (remaining <= IDLE_WARN_MS) {
              showWarnPill(Math.ceil(remaining / 1000));
            } else if (warnEl && warnEl.style.display !== "none") {
              hideWarnPill();
            }
          }, 1000);

          window.__LP_IDLE_GUARD__ = {
            limitMs: IDLE_LIMIT_MS,
            warnMs: IDLE_WARN_MS,
            getIdleMs: function () { return Date.now() - lastActAt; },
            markActivity: markIdleActivity,
            simulateIdleMs: function (ms) { lastActAt = Date.now() - Number(ms || 0); },
            triggerNow: executeIdleDisconnect,
          };
        })();

        // Fix upstream Moonlight Web v3.0.2 bug in WebRTC controlStream.sendBatchedInputs():
        // It sends MouseMoveAbsolute every requestAnimationFrame (60-120Hz) FOREVER because
        // it forgets to reset this.mouseState = { moveX: 0, moveY: 0 } in the absolute branch,
        // pinning the remote Windows cursor and preventing gyro mouse-aim or remote mouse movement!
        (function initAbsoluteMouseSpamFix() {
          function patchControlStreamAbsReset() {
            try {
              var br = window.__LP_STREAM_BRIDGE__;
              var cs = br && br.input && br.input.controlStream;
              if (!cs || cs.__lpAbsResetPatched || typeof cs.trySendOn !== "function") return;
              var origTrySendOn = cs.trySendOn.bind(cs);
              cs.trySendOn = function (ch, pkt) {
                var ret = origTrySendOn(ch, pkt);
                try {
                  if (
                    ch === cs.mouseAbsolute &&
                    cs.mouseState &&
                    "x" in cs.mouseState &&
                    pkt &&
                    pkt.inner &&
                    "referenceWidth" in pkt.inner
                  ) {
                    cs.mouseState = { moveX: 0, moveY: 0 };
                  }
                } catch (_e) {}
                return ret;
              };
              if (cs.mouseState && "x" in cs.mouseState) {
                cs.mouseState = { moveX: 0, moveY: 0 };
              }
              cs.__lpAbsResetPatched = true;
              if (absResetTimer) { clearInterval(absResetTimer); absResetTimer = null; }
            } catch (_e2) {}
          }
          window.__LP_PATCH_ABS_MOUSE_FIX__ = patchControlStreamAbsReset;
          var absResetTimer = setInterval(patchControlStreamAbsReset, 600);
        })();

        // Convert touchMode === "localCursor" from relative trackpad movement to
        // absolute tap-to-move ("tap anywhere to move cursor there and follow finger").
        (function initAbsLocalCursorPatch() {
          function setAbsLocalCursor(inp, clientX, clientY, rect) {
            if (!inp || !rect || typeof inp.calcNormalizedPosition !== "function") return;
            if (!inp.streamSize || inp.streamSize[0] <= 0 || inp.streamSize[1] <= 0) return;
            var pos = inp.calcNormalizedPosition(clientX, clientY, rect);
            if (!pos) return;
            inp.localCursorPosition = [pos[0] * inp.streamSize[0], pos[1] * inp.streamSize[1]];
            if (typeof inp.sendLocalCursorPosition === "function") {
              inp.sendLocalCursorPosition();
            }
          }

          function patchStreamInputLocalCursor() {
            try {
              var br = window.__LP_STREAM_BRIDGE__;
              var inp = br && br.input;
              if (!inp || inp.__lpAbsLocalCursorPatched) return;
              if (typeof inp.onTouchStart !== "function" || typeof inp.onTouchMove !== "function") return;

              var origOnTouchStart = inp.onTouchStart.bind(inp);
              var origOnTouchMove = inp.onTouchMove.bind(inp);

              inp.onTouchStart = function (e, rect) {
                try {
                  if (
                    this.config &&
                    this.config.touchMode === "localCursor" &&
                    this.primaryTouch == null &&
                    e &&
                    e.changedTouches &&
                    e.changedTouches.length > 0
                  ) {
                    var t0 = e.changedTouches[0];
                    setAbsLocalCursor(this, t0.clientX, t0.clientY, rect);
                  }
                } catch (_e0) {}
                return origOnTouchStart(e, rect);
              };

              inp.onTouchMove = function (e, rect) {
                if (!this.config || this.config.touchMode !== "localCursor") {
                  return origOnTouchMove(e, rect);
                }
                var primaryTouchId = this.primaryTouch;
                var matchedTouch = null;
                if (primaryTouchId != null && e && e.changedTouches) {
                  for (var i = 0; i < e.changedTouches.length; i++) {
                    if (e.changedTouches[i].identifier === primaryTouchId) {
                      matchedTouch = e.changedTouches[i];
                      break;
                    }
                  }
                }
                var origMoveLocal = this.moveLocalCursorClientCoordinates;
                this.moveLocalCursorClientCoordinates = function () {};
                try {
                  var ret = origOnTouchMove(e, rect);
                  if (
                    matchedTouch &&
                    this.touchMouseAction !== "scroll" &&
                    this.touchMouseAction !== "screenKeyboard"
                  ) {
                    setAbsLocalCursor(this, matchedTouch.clientX, matchedTouch.clientY, rect);
                  }
                  return ret;
                } finally {
                  this.moveLocalCursorClientCoordinates = origMoveLocal;
                }
              };

              inp.__lpAbsLocalCursorPatched = true;
              if (absLocalTimer) { clearInterval(absLocalTimer); absLocalTimer = null; }
            } catch (_e1) {}
          }
          window.__LP_PATCH_ABS_LOCAL_CURSOR__ = patchStreamInputLocalCursor;
          var absLocalTimer = setInterval(patchStreamInputLocalCursor, 600);
        })();

        // Smart / P2P-First WebRTC Strategy, libp2p DCUtR Pre-Coordination & 3-KPI ICE Diagnostics
        var ICE_HIST_KEY = "lp_ice_hist_v1";
        var ICE_STRAT_KEY = "lp_ice_strategy";
        var P2P_FALLBACK_KEY = "lp_p2p_fallback_turn";
        var P2P_UPGRADE_KEY = "lp_p2p_upgrade_now";
        var DIAG_SESSION_KEY = "lp_diag_session_v1";
        var BROWSER_CAPS_KEY = "lp_browser_caps_v1";
        var P2P_STAGE1_TIMEOUT_MS = 5000;

        var iceDiagState = {
          session_id: "s" + Date.now().toString(36) + Math.random().toString(36).slice(2, 7),
          startAt: Date.now(),
          offerStartAt: 0,
          offer_time_ms: null,
          answer_time_ms: null,
          first_srflx_ms: null,
          first_relay_ms: null,
          first_patch_ms: null,
          ice_connected_ms: null,
          first_frame_ms: null,
          candidates_gathered: 0,
          candidates_sent: 0,
          p2p_strategy: "smart",
          stage1Active: false,
          stage1TimeoutMs: P2P_STAGE1_TIMEOUT_MS,
          fallback_triggered: false,
          upgraded_to_p2p: false,
          upgrade_probes: 0,
          upgrade_probe_hits: 0,
          initial_route: "",
          final_route: "",
          p2p_secs: 0,
          turn_secs: 0,
          wss_secs: 0,
          dcutrPlan: null,
          netEpoch: 0,
          reported: false,
          stage1Timer: null,
        };

        function loadIceHistory() {
          try {
            var h = JSON.parse(localStorage.getItem(ICE_HIST_KEY) || "{}");
            return (h && typeof h === "object") ? h : {};
          } catch (_e) {
            return {};
          }
        }
        function saveIceHistory(h) {
          try { localStorage.setItem(ICE_HIST_KEY, JSON.stringify(h)); } catch (_e) {}
        }
        function getConfiguredIceStrategy() {
          try {
            var v = String(localStorage.getItem(ICE_STRAT_KEY) || "smart").trim().toLowerCase();
            if (v === "standard" || v === "p2p_first" || v === "smart") return v;
          } catch (_e) {}
          return "smart";
        }
        function loadCachedBrowserCaps() {
          try {
            var c = JSON.parse(sessionStorage.getItem(BROWSER_CAPS_KEY) || "null");
            if (c && c.ts && (Date.now() - Number(c.ts)) < 600000) return c;
          } catch (_e) {}
          return {};
        }

        // Restore logical 3-KPI session state across seamless P2P-upgrade or Stage-2 reloads
        try {
          var rawSess = sessionStorage.getItem(DIAG_SESSION_KEY);
          if (rawSess) {
            var sObj = JSON.parse(rawSess);
            if (sObj && sObj.ts && (Date.now() - Number(sObj.ts)) < 30000 && (!sObj.nodeId || sObj.nodeId === targetNodeId)) {
              if (sObj.session_id) iceDiagState.session_id = String(sObj.session_id);
              if (sObj.initial_route) iceDiagState.initial_route = String(sObj.initial_route);
              iceDiagState.p2p_secs = Number(sObj.p2p_secs || 0);
              iceDiagState.turn_secs = Number(sObj.turn_secs || 0);
              iceDiagState.wss_secs = Number(sObj.wss_secs || 0);
              iceDiagState.upgrade_probes = Number(sObj.upgrade_probes || 0);
              iceDiagState.upgrade_probe_hits = Number(sObj.upgrade_probe_hits || 0);
            }
            sessionStorage.removeItem(DIAG_SESSION_KEY);
          }
        } catch (_se) {}

        // Check whether this reload is Stage-2 fallback after Stage-1 P2P timeout
        var isStage2Fallback = false;
        try {
          var rawFb = sessionStorage.getItem(P2P_FALLBACK_KEY);
          if (rawFb) {
            sessionStorage.removeItem(P2P_FALLBACK_KEY);
            var fbObj = JSON.parse(rawFb);
            if (fbObj && fbObj.ts && (Date.now() - Number(fbObj.ts)) < 20000 && (!fbObj.nodeId || fbObj.nodeId === targetNodeId)) {
              isStage2Fallback = true;
              iceDiagState.fallback_triggered = true;
            }
          }
        } catch (_fbe) {}

        // Check whether this reload is a ZeroTier-style post-relay P2P upgrade attempt
        var isP2PUpgradeReload = false;
        try {
          var rawUp = sessionStorage.getItem(P2P_UPGRADE_KEY);
          if (rawUp) {
            sessionStorage.removeItem(P2P_UPGRADE_KEY);
            var upObj = JSON.parse(rawUp);
            if (upObj && upObj.ts && (Date.now() - Number(upObj.ts)) < 20000 && (!upObj.nodeId || upObj.nodeId === targetNodeId)) {
              isP2PUpgradeReload = true;
            }
          }
        } catch (_upe) {}

        var CONN_PREF_KEY = "lp_conn_preference";
        var FORCE_TURN_KEY = "lp_force_turn_once";
        function getConnPreference() {
          try {
            var p = String(localStorage.getItem(CONN_PREF_KEY) || "p2p_prefer").trim().toLowerCase();
            if (p === "p2p_only" && localStorage.getItem("lp_selected_stream_mode_v1") === "p2p") return "p2p_prefer";
            if (p === "p2p_prefer" || p === "quality_first" || p === "p2p_only") return p;
          } catch (_e) {}
          return "p2p_prefer";
        }
        var connPref = getConnPreference();
        var forceTurnOnce = false;
        try {
          if (typeof URLSearchParams === "function" && new URLSearchParams(location.search || "").get("lp_relay") === "1") {
            forceTurnOnce = true;
          }
          var rawFt = sessionStorage.getItem(FORCE_TURN_KEY);
          if (rawFt) {
            sessionStorage.removeItem(FORCE_TURN_KEY);
            var ftObj = JSON.parse(rawFt);
            if (ftObj && ftObj.ts && (Date.now() - Number(ftObj.ts)) < 20000 && (!ftObj.nodeId || ftObj.nodeId === targetNodeId)) {
              forceTurnOnce = true;
            }
          }
        } catch (_fte) {}

        // Seamless single-pass P2P pre-gather + relay trickle holdback (ZERO page reload, ZERO disconnect!)
        var preGatherV6 = [];
        var preGatherWaiters = [];
        var preGatherDone = false;
        var heldRelayQueues = [];
        var relayHoldReleased = false;
        var relayReleaseTimer = null;

        var notifyPreGatherReady = function () {
          if (preGatherWaiters.length) {
            var ws = preGatherWaiters.splice(0);
            for (var wi = 0; wi < ws.length; wi++) {
              try { ws[wi](); } catch (_we) {}
            }
          }
        };

        var waitForBrowserV6Cands = function (maxMs) {
          if (isLanHost || preGatherV6.length > 0 || preGatherDone) {
            return Promise.resolve(preGatherV6.slice());
          }
          return new Promise(function (resolve) {
            var done = false;
            var fin = function () {
              if (done) return;
              done = true;
              resolve(preGatherV6.slice());
            };
            preGatherWaiters.push(fin);
            setTimeout(fin, maxMs || 350);
          });
        };

        var releaseHeldRelayCandidates = function () {
          if (relayHoldReleased) return;
          relayHoldReleased = true;
          if (relayReleaseTimer) {
            clearTimeout(relayReleaseTimer);
            relayReleaseTimer = null;
          }
          var queues = heldRelayQueues.splice(0);
          for (var qi = 0; qi < queues.length; qi++) {
            try { queues[qi](); } catch (_re) {}
          }
        };

        var scheduleRelayReleaseAfterAnswer = function () {
          if (relayHoldReleased || relayReleaseTimer) return;
          relayReleaseTimer = setTimeout(function () {
            relayReleaseTimer = null;
            releaseHeldRelayCandidates();
          }, 900);
        };

        if (typeof window.RTCPeerConnection === "function") {
          (function wrapStreamRTC() {
            var BaseRTC = window.RTCPeerConnection;
            function LumiNoxeStreamRTC(cfg, constraints) {
              var nextCfg = cfg && typeof cfg === "object" ? Object.assign({}, cfg) : {};
              var hasTurn = Array.isArray(nextCfg.iceServers) && nextCfg.iceServers.some(function (s) {
                var u = Array.isArray(s.urls) ? s.urls.join(",") : String(s.urls || s.url || "");
                return /turns?:/i.test(u);
              });
              if (forceTurnOnce && connPref !== "p2p_only" && hasTurn) {
                nextCfg.iceTransportPolicy = "relay";
              }
              var pc = new BaseRTC(nextCfg, constraints);

              // Only hook stream-bearing PeerConnections (skip short-lived diagnostic/NAT probes that have no TURN or use stun-only when we're not in p2p_only)
              if (!isLanHost && !forceTurnOnce && connPref !== "p2p_only") {
                var origAddEvt = pc.addEventListener.bind(pc);
                // Passive native observer: capture global IPv6 UDP host/srflx candidates immediately for X-LP-Browser-Cands
                origAddEvt("icecandidate", function (ev) {
                  try {
                    if (!ev || !ev.candidate || !ev.candidate.candidate) {
                      preGatherDone = true;
                      notifyPreGatherReady();
                      return;
                    }
                    var cs = String(ev.candidate.candidate || "");
                    if (/\btyp\s+relay\b/i.test(cs)) return;
                    var parts = cs.trim().split(/\s+/);
                    // candidate:<foundation> <component> <proto> <priority> <ip> <port> typ <type>
                    if (parts.length >= 8 && String(parts[2] || "").toLowerCase() === "udp") {
                      var ipStr = String(parts[4] || "");
                      var portNum = parseInt(parts[5], 10);
                      if (
                        ipStr.indexOf(":") !== -1 &&
                        !/^fe80:/i.test(ipStr) &&
                        ipStr !== "::" &&
                        ipStr !== "::1" &&
                        portNum > 0 && portNum <= 65535
                      ) {
                        var tok = "[" + ipStr + "]:" + portNum;
                        if (preGatherV6.indexOf(tok) === -1 && preGatherV6.length < 8) {
                          preGatherV6.push(tok);
                          notifyPreGatherReady();
                        }
                      }
                    }
                  } catch (_ce) {}
                });

                // Hold back `typ relay` candidates from Trickle PATCH for 900ms post-Answer so P2P wins cleanly on 1st handshake
                var bufferedRelay = [];
                var bufferedEndEvent = null;
                var wrappedListeners = [];
                var flushThisPc = function () {
                  var items = bufferedRelay.splice(0);
                  var endEv = bufferedEndEvent;
                  bufferedEndEvent = null;
                  for (var li = 0; li < wrappedListeners.length; li++) {
                    var fn = wrappedListeners[li];
                    for (var bi = 0; bi < items.length; bi++) {
                      try { fn.call(pc, items[bi]); } catch (_fe) {}
                    }
                    if (endEv) {
                      try { fn.call(pc, endEv); } catch (_ee) {}
                    }
                  }
                };
                heldRelayQueues.push(flushThisPc);

                origAddEvt("iceconnectionstatechange", function () {
                  var st = String(pc.iceConnectionState || "");
                  if (st === "connected" || st === "completed") {
                    // P2P succeeded before relay hold expired -> discard held relay so we don't even trickle it!
                    bufferedRelay.length = 0;
                    bufferedEndEvent = null;
                  } else if (st === "failed" || st === "disconnected") {
                    releaseHeldRelayCandidates();
                  }
                });

                pc.addEventListener = function (type, listener, options) {
                  if (type === "icecandidate" && typeof listener === "function") {
                    wrappedListeners.push(listener);
                    var proxyListener = function (ev) {
                      if (relayHoldReleased) {
                        return listener.call(this, ev);
                      }
                      var candStr = ev && ev.candidate && ev.candidate.candidate ? String(ev.candidate.candidate) : "";
                      if (!candStr) {
                        if (bufferedRelay.length > 0) {
                          bufferedEndEvent = ev;
                          return;
                        }
                        return listener.call(this, ev);
                      }
                      if (/\btyp\s+relay\b/i.test(candStr)) {
                        bufferedRelay.push(ev);
                        return;
                      }
                      return listener.call(this, ev);
                    };
                    return origAddEvt(type, proxyListener, options);
                  }
                  return origAddEvt(type, listener, options);
                };
              }
              return pc;
            }
            LumiNoxeStreamRTC.prototype = BaseRTC.prototype;
            Object.setPrototypeOf(LumiNoxeStreamRTC, BaseRTC);
            window.RTCPeerConnection = LumiNoxeStreamRTC;
          })();
        }

        var cfgStrategy = getConfiguredIceStrategy();
        iceDiagState.p2p_strategy = cfgStrategy;
        (function decideStage1P2P() {
          if (isLanHost) {
            iceDiagState.stage1Active = false;
            return;
          }
          // Only strip TURN (reload-based Stage-1) when user explicitly requested p2p_only or forced p2p_first.
          // Default `smart` mode uses single-pass seamless auto-P2P (pre-Answer IPv6 punch + 900ms relay holdback) with ZERO disconnect/reload!
          if (connPref === "p2p_only") {
            iceDiagState.stage1Active = true;
            return;
          }
          if (forceTurnOnce || isStage2Fallback) {
            iceDiagState.stage1Active = false;
            return;
          }
          if (isP2PUpgradeReload || cfgStrategy === "p2p_first") {
            iceDiagState.stage1Active = true;
            return;
          }
          iceDiagState.stage1Active = false;
        })();

        // libp2p DCUtR pre-stream coordination (snappy 450ms ceiling so startup never stalls)
        var dcutrCoordPromise = null;
        var ensureDcutrCoordinated = function () {
          if (dcutrCoordPromise) return dcutrCoordPromise;
          if (isLanHost || !targetNodeId || !origFetch) {
            dcutrCoordPromise = Promise.resolve(null);
            return dcutrCoordPromise;
          }
          var hist = loadIceHistory();
          var rec = hist[targetNodeId] || {};
          var caps = loadCachedBrowserCaps();
          var recentFail = Boolean(rec.lastFailAt && (Date.now() - Number(rec.lastFailAt)) < 30 * 60 * 1000);
          try {
            var _ab2 = window.LumiNoxeAndroid || (window.parent && window.parent !== window && window.parent.LumiNoxeAndroid);
            if (_ab2 && typeof _ab2.getLocalHelperNodeId === "function") {
              var _apkHid2 = String(_ab2.getLocalHelperNodeId() || "").trim();
              if (_apkHid2) window.__LP_LOCAL_HELPER_NODE_ID__ = _apkHid2;
            }
          } catch (_apkHErr2) {}
          var localHelperNid = String(window.__LP_LOCAL_HELPER_NODE_ID__ || "").trim();
          var reqBody = {
            browser_nat: caps.nat || "unknown",
            browser_ipv6: Boolean(caps.hasV6),
            browser_udp_ok: caps.udpOk !== false,
            browser_mdns_only: Boolean(caps.mdnsOnly),
            recent_p2p_fail: recentFail,
            prev_p2p_ok: Boolean(rec.p2pOkCount > 0 || rec.lastRoute === "p2p"),
            local_helper_node_id: localHelperNid,
          };
          var coordHdrs = { "Content-Type": "application/json" };
          if (localHelperNid) coordHdrs["X-LP-Local-Helper"] = localHelperNid;
          var fetchP = origFetch("/lp-api/nodes/" + encodeURIComponent(targetNodeId) + "/p2p-coordinate", {
            method: "POST",
            credentials: "same-origin",
            headers: coordHdrs,
            body: JSON.stringify(reqBody),
          })
            .then(function (r) { return r && r.ok ? r.json().catch(function () { return null; }) : null; })
            .then(function (d) {
              if (d && d.ok && d.plan) {
                iceDiagState.dcutrPlan = d.plan;
                if (typeof d.net_epoch === "number") iceDiagState.netEpoch = d.net_epoch;
                if (d.host_netcheck || d.lan_helper) {
                  window.__LP_NET_DIAG_DATA__ = {
                    host_netcheck: d.host_netcheck || null,
                    lan_helper: d.lan_helper || null,
                    ts: Date.now(),
                  };
                }
                // Keep smart mode single-pass (zero disconnect/reload); DCUtR still warms up host port mapping & telemetry
                if (Number(d.plan.stage1_timeout_ms) > 0) {
                  iceDiagState.stage1TimeoutMs = Number(d.plan.stage1_timeout_ms);
                }
              }
              return d;
            })
            .catch(function () { return null; });
          var timerP = new Promise(function (resolve) { setTimeout(function () { resolve(null); }, 450); });
          dcutrCoordPromise = Promise.race([fetchP, timerP]);
          return dcutrCoordPromise;
        }

        function persistDiagSessionBeforeReload() {
          try {
            sessionStorage.setItem(DIAG_SESSION_KEY, JSON.stringify({
              ts: Date.now(),
              nodeId: targetNodeId,
              session_id: iceDiagState.session_id,
              initial_route: iceDiagState.initial_route,
              p2p_secs: Math.round(iceDiagState.p2p_secs * 10) / 10,
              turn_secs: Math.round(iceDiagState.turn_secs * 10) / 10,
              wss_secs: Math.round(iceDiagState.wss_secs * 10) / 10,
              upgrade_probes: iceDiagState.upgrade_probes,
              upgrade_probe_hits: iceDiagState.upgrade_probe_hits,
            }));
          } catch (_e) {}
        }

        function triggerStage2TurnFallback(reason) {
          if (connPref === "p2p_only") return; // Strictly forbid media relay in p2p_only mode
          if (!iceDiagState.stage1Active || iceDiagState.fallback_triggered || window.__LP_KICKED__) return;
          iceDiagState.stage1Active = false;
          iceDiagState.fallback_triggered = true;
          if (iceDiagState.stage1Timer) {
            clearTimeout(iceDiagState.stage1Timer);
            iceDiagState.stage1Timer = null;
          }
          try {
            var hist = loadIceHistory();
            var key = targetNodeId || "_lan";
            var rec = hist[key] || {};
            rec.lastFailAt = Date.now();
            rec.failCount = Number(rec.failCount || 0) + 1;
            hist[key] = rec;
            saveIceHistory(hist);
            persistDiagSessionBeforeReload();
            sessionStorage.setItem(P2P_FALLBACK_KEY, JSON.stringify({ ts: Date.now(), nodeId: targetNodeId, reason: String(reason || "timeout") }));
            sessionStorage.setItem("lp_p2p_upgrade_cooldown_until", String(Date.now() + 5 * 60 * 1000));
            localStorage.setItem(CLICK_INTENT_KEY, JSON.stringify({ ts: Date.now(), nodeId: targetNodeId, source: "reclaim_btn" }));
            window.__LP_MODE_SWITCHING__ = true;
          } catch (_e) {}
          location.reload();
        }

        function triggerP2PUpgradeReload(switchTransportToAuto) {
          if (window.__LP_KICKED__) return false;
          try {
            if (switchTransportToAuto) {
              var curCfg = JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}");
              if (curCfg && curCfg.dataTransport === "websocket") {
                curCfg.dataTransport = "auto";
                localStorage.setItem(SETTINGS_KEY, JSON.stringify(curCfg));
              }
            }
            var hist = loadIceHistory();
            var key = targetNodeId || "_lan";
            var rec = hist[key] || {};
            rec.lastFailAt = 0;
            hist[key] = rec;
            saveIceHistory(hist);
            persistDiagSessionBeforeReload();
            sessionStorage.setItem(P2P_UPGRADE_KEY, JSON.stringify({ ts: Date.now(), nodeId: targetNodeId }));
            localStorage.setItem(CLICK_INTENT_KEY, JSON.stringify({ ts: Date.now(), nodeId: targetNodeId, source: "reclaim_btn" }));
            window.__LP_MODE_SWITCHING__ = true;
            location.reload();
            return true;
          } catch (_e) {
            return false;
          }
        }

        function triggerTurnQualityFallback() {
          if (connPref === "p2p_only" || window.__LP_KICKED__) return false;
          try {
            persistDiagSessionBeforeReload();
            sessionStorage.setItem(FORCE_TURN_KEY, JSON.stringify({ ts: Date.now(), nodeId: targetNodeId }));
            localStorage.setItem(CLICK_INTENT_KEY, JSON.stringify({ ts: Date.now(), nodeId: targetNodeId, source: "reclaim_btn" }));
            window.__LP_MODE_SWITCHING__ = true;
            location.reload();
            return true;
          } catch (_e) {
            return false;
          }
        }

        var startStage1Watchdog = function () {
          if (connPref === "p2p_only") return;
          if (!iceDiagState.stage1Active || iceDiagState.stage1Timer) return;
          var waitMs = Math.max(3500, Number(iceDiagState.stage1TimeoutMs || P2P_STAGE1_TIMEOUT_MS));
          iceDiagState.stage1Timer = setTimeout(function () {
            if (!iceDiagState.stage1Active || iceDiagState.ice_connected_ms != null) return;
            triggerStage2TurnFallback("p2p_stage1_timeout");
          }, waitMs);
        }

        function postIceDiagPayload(payload, useBeacon) {
          if (isLanHost || !targetNodeId) return;
          var url = "/lp-api/nodes/" + encodeURIComponent(targetNodeId) + "/ice-diag";
          var bodyStr = JSON.stringify(payload);
          if (useBeacon && navigator.sendBeacon) {
            try {
              var blob = new Blob([bodyStr], { type: "application/json" });
              if (navigator.sendBeacon(url, blob)) return;
            } catch (_be) {}
          }
          if (!origFetch) return;
          try {
            origFetch(url, {
              method: "POST",
              credentials: "same-origin",
              keepalive: Boolean(useBeacon),
              headers: { "Content-Type": "application/json" },
              body: bodyStr,
            }).catch(function () {});
          } catch (_re) {}
        }

        window.__LP_ICE_STRATEGY__ = {
          get: getConfiguredIceStrategy,
          set: function (mode) {
            var m = String(mode || "").trim().toLowerCase();
            if (m !== "smart" && m !== "p2p_first" && m !== "standard") return false;
            try { localStorage.setItem(ICE_STRAT_KEY, m); } catch (_e) {}
            iceDiagState.p2p_strategy = m;
            return true;
          },
          isStage1Active: function () { return Boolean(iceDiagState.stage1Active); },
          getDcutrPlan: function () { return iceDiagState.dcutrPlan; },
          getHistory: loadIceHistory,
          triggerP2PUpgrade: triggerP2PUpgradeReload,
          triggerTurnQualityFallback: triggerTurnQualityFallback,
          getConnPreference: getConnPreference,
          setConnPreference: function (pref) {
            var p = String(pref || "").trim().toLowerCase();
            if (p !== "p2p_prefer" && p !== "quality_first" && p !== "p2p_only") return false;
            try { localStorage.setItem(CONN_PREF_KEY, p); } catch (_e) {}
            connPref = p;
            return true;
          },
          saveBrowserCaps: function (caps) {
            try {
              sessionStorage.setItem(BROWSER_CAPS_KEY, JSON.stringify(Object.assign({ ts: Date.now() }, caps || {})));
            } catch (_e) {}
          },
        };

        window.__LP_ICE_DIAG__ = {
          onCandidate: function (candStr) {
            var now = Date.now();
            iceDiagState.candidates_gathered += 1;
            var s = String(candStr || "");
            if (iceDiagState.first_srflx_ms == null && s.indexOf(" typ srflx") !== -1) {
              iceDiagState.first_srflx_ms = Math.max(0, now - iceDiagState.startAt);
            }
            if (iceDiagState.first_relay_ms == null && s.indexOf(" typ relay") !== -1) {
              iceDiagState.first_relay_ms = Math.max(0, now - iceDiagState.startAt);
            }
          },
          onPatchSent: function (count) {
            var now = Date.now();
            iceDiagState.candidates_sent += Number(count || 0);
            if (iceDiagState.first_patch_ms == null) {
              iceDiagState.first_patch_ms = Math.max(0, now - iceDiagState.startAt);
            }
          },
          onAnswer: function () {
            var now = Date.now();
            if (iceDiagState.answer_time_ms == null) {
              iceDiagState.answer_time_ms = Math.max(0, now - (iceDiagState.offerStartAt || iceDiagState.startAt));
            }
            if (iceDiagState.stage1Active) startStage1Watchdog();
          },
          onIceStateChange: function (state) {
            var st = String(state || "");
            if (st === "connected" || st === "completed") {
              if (iceDiagState.ice_connected_ms == null) {
                iceDiagState.ice_connected_ms = Math.max(0, Date.now() - iceDiagState.startAt);
              }
              if (iceDiagState.stage1Timer) {
                clearTimeout(iceDiagState.stage1Timer);
                iceDiagState.stage1Timer = null;
              }
            } else if ((st === "failed" || st === "disconnected") && iceDiagState.stage1Active && iceDiagState.ice_connected_ms == null) {
              triggerStage2TurnFallback("ice_" + st);
            }
          },
          onFirstFrame: function () {
            if (iceDiagState.first_frame_ms == null) {
              iceDiagState.first_frame_ms = Math.max(0, Date.now() - iceDiagState.startAt);
            }
          },
          addDuration: function (routeKind, deltaSecs) {
            var dt = Number(deltaSecs || 0);
            if (!(dt > 0 && dt < 30)) return;
            var rk = String(routeKind || "").toLowerCase();
            if (rk === "p2p" || rk.indexOf("p2p") === 0) iceDiagState.p2p_secs += dt;
            else if (rk === "turn" || rk === "relay" || rk.indexOf("turn") === 0) iceDiagState.turn_secs += dt;
            else if (rk === "wss" || rk === "ws") iceDiagState.wss_secs += dt;
          },
          recordUpgradeProbe: function (hit) {
            iceDiagState.upgrade_probes += 1;
            if (hit) iceDiagState.upgrade_probe_hits += 1;
          },
          flushDuration: function (useBeacon) {
            if (!iceDiagState.final_route && !iceDiagState.initial_route) return;
            postIceDiagPayload({
              session_id: iceDiagState.session_id,
              initial_route: iceDiagState.initial_route || iceDiagState.final_route || "unknown",
              final_route: iceDiagState.final_route || iceDiagState.initial_route || "unknown",
              selected_route: iceDiagState.final_route || iceDiagState.initial_route || "unknown",
              p2p_secs: Math.round(iceDiagState.p2p_secs * 10) / 10,
              turn_secs: Math.round(iceDiagState.turn_secs * 10) / 10,
              wss_secs: Math.round(iceDiagState.wss_secs * 10) / 10,
              upgrade_probes: iceDiagState.upgrade_probes,
              upgrade_probe_hits: iceDiagState.upgrade_probe_hits,
              upgraded_to_p2p: iceDiagState.upgraded_to_p2p,
              first_frame_ms: iceDiagState.first_frame_ms,
            }, Boolean(useBeacon));
          },
          reportRoute: function (info) {
            if (!info) return;
            var route = String(info.selected_route || info.route || "unknown");
            if (!iceDiagState.initial_route) iceDiagState.initial_route = route;
            iceDiagState.final_route = route;
            if (isP2PUpgradeReload && route.indexOf("p2p") === 0) {
              iceDiagState.upgraded_to_p2p = true;
            }
            try {
              var hist = loadIceHistory();
              var key = targetNodeId || "_lan";
              var rec = hist[key] || {};
              rec.lastRoute = route.indexOf("p2p") === 0 ? "p2p" : route;
              rec.lastUpdated = Date.now();
              if (route.indexOf("p2p") === 0) {
                rec.p2pOkCount = Number(rec.p2pOkCount || 0) + 1;
                rec.lastFailAt = 0;
              }
              hist[key] = rec;
              saveIceHistory(hist);
            } catch (_he) {}
            iceDiagState.reported = true;
            postIceDiagPayload({
              session_id: iceDiagState.session_id,
              initial_route: iceDiagState.initial_route,
              final_route: iceDiagState.final_route,
              selected_route: route,
              local_candidate: String(info.local_candidate || ""),
              remote_candidate: String(info.remote_candidate || ""),
              protocol: String(info.protocol || ""),
              relay_protocol: String(info.relay_protocol || ""),
              rtt_ms: info.rtt_ms != null ? Math.round(Number(info.rtt_ms)) : null,
              p2p_strategy: iceDiagState.p2p_strategy,
              fallback_triggered: iceDiagState.fallback_triggered,
              upgraded_to_p2p: iceDiagState.upgraded_to_p2p,
              upgrade_probes: iceDiagState.upgrade_probes,
              upgrade_probe_hits: iceDiagState.upgrade_probe_hits,
              p2p_secs: Math.round(iceDiagState.p2p_secs * 10) / 10,
              turn_secs: Math.round(iceDiagState.turn_secs * 10) / 10,
              wss_secs: Math.round(iceDiagState.wss_secs * 10) / 10,
              offer_time_ms: iceDiagState.offer_time_ms,
              answer_time_ms: iceDiagState.answer_time_ms,
              first_srflx_ms: iceDiagState.first_srflx_ms,
              first_relay_ms: iceDiagState.first_relay_ms,
              first_patch_ms: iceDiagState.first_patch_ms,
              ice_connected_ms: iceDiagState.ice_connected_ms,
              first_frame_ms: iceDiagState.first_frame_ms,
              candidates_gathered: iceDiagState.candidates_gathered,
              candidates_sent: iceDiagState.candidates_sent,
            }, false);
          },
          getSnapshot: function () { return Object.assign({}, iceDiagState); },
        };

        window.addEventListener("pagehide", function () {
          try {
            if (!window.__LP_MODE_SWITCHING__ && window.__LP_ICE_DIAG__) {
              window.__LP_ICE_DIAG__.flushDuration(true);
            }
          } catch (_pe) {}
        });
      }

      if (isStreamPage && origFetch) {
        window.fetch = function (input, init) {
          var url = typeof input === "string" ? input : (input && input.url) || "";
          if (isStreamApiUrl(url)) {
            return claimReadyPromise.then(function () {
              return selfCheckPromise.then(function (blocked) {
                if (blocked || selfDetected) {
                  enforceSelfBlockNow();
                  return Promise.reject(new Error("self_stream_forbidden"));
                }
                if (window.__LP_KICKED__) {
                  return Promise.reject(new Error("stream_kicked"));
                }
                var reqMethod = String((init && init.method) || (input && typeof input !== "string" && input.method) || "GET").toUpperCase();
                var isWebrtcEndpoint = /\/api\/host\/stream\/webrtc\/?(?:\?|$)/i.test(url);
                var preP = (isWebrtcEndpoint && (reqMethod === "OPTIONS" || reqMethod === "POST"))
                  ? Promise.all([
                      ensureDcutrCoordinated(),
                      reqMethod === "POST" ? waitForBrowserV6Cands(450) : Promise.resolve([]),
                    ])
                  : Promise.resolve([null, []]);
                return preP.then(function (preRes) {
                  var gatheredV6 = (Array.isArray(preRes) && Array.isArray(preRes[1])) ? preRes[1] : [];
                  // Attach explicit claim, tab, browser IPv6 pre-punch candidates & Stage-2 host-relay headers
                  var nextInit = init;
                  try {
                    var hdrs = new Headers((init && init.headers) || (input && typeof input !== "string" && input.headers) || undefined);
                    var hdrChanged = false;
                    if (claimInfo.claimId) { hdrs.set("X-LP-Stream-Claim", claimInfo.claimId); hdrChanged = true; }
                    if (claimInfo.tabId) { hdrs.set("X-LP-Stream-Tab", claimInfo.tabId); hdrChanged = true; }
                    if (isWebrtcEndpoint && reqMethod === "POST" && gatheredV6.length > 0) {
                      hdrs.set("X-LP-Browser-Cands", gatheredV6.join(","));
                      hdrChanged = true;
                    }
                    if (isWebrtcEndpoint && reqMethod === "POST") {
                      hdrs.set("X-LP-Stream-Mode", window.__LP_ACTIVE_FPS_SUBMODE__ === "p2p" ? "p2p" : "fps");
                      try {
                        var _ab3 = window.LumiNoxeAndroid || (window.parent && window.parent !== window && window.parent.LumiNoxeAndroid);
                        if (_ab3 && typeof _ab3.getLocalHelperNodeId === "function") {
                          var _apkHid3 = String(_ab3.getLocalHelperNodeId() || "").trim();
                          if (_apkHid3) window.__LP_LOCAL_HELPER_NODE_ID__ = _apkHid3;
                        }
                      } catch (_apkHErr3) {}
                      var lhId = String(window.__LP_LOCAL_HELPER_NODE_ID__ || "").trim();
                      if (lhId) hdrs.set("X-LP-Local-Helper", lhId);
                      hdrChanged = true;
                    }
                    if (isWebrtcEndpoint && reqMethod === "POST" && isStage2Fallback) {
                      // Stage-2 fallback: allow host-side TURN relay too in case single-sided TURN was blocked
                      hdrs.set("X-LP-Allow-Host-Relay", "1");
                      hdrChanged = true;
                    }
                    if (hdrChanged) {
                      nextInit = Object.assign({}, init || {}, { headers: hdrs });
                    }
                  } catch (_he) {}
                  if (isWebrtcEndpoint && reqMethod === "POST" && !iceDiagState.offerStartAt) {
                    iceDiagState.offerStartAt = Date.now();
                    iceDiagState.offer_time_ms = Math.max(0, iceDiagState.offerStartAt - iceDiagState.startAt);
                  }
                  return origFetch(input, nextInit).then(function (resp) {
                    if (!isWebrtcEndpoint || !resp || !resp.ok) return resp;
                    if (reqMethod === "OPTIONS" && iceDiagState.stage1Active) {
                      // Stage-1 P2P-first: strip turn:/turns: entries from Link header so browser allocates STUN/host only
                      var rawLink = resp.headers.get("Link") || "";
                      if (rawLink && /turns?:/i.test(rawLink)) {
                        var kept = rawLink.split(/,\s*(?=<)/).filter(function (part) {
                          return !/<turns?:/i.test(part);
                        });
                        var newHdrs = new Headers(resp.headers);
                        if (kept.length) newHdrs.set("Link", kept.join(", "));
                        else newHdrs.delete("Link");
                        return resp.arrayBuffer().then(function (buf) {
                          return new Response(buf, { status: resp.status, statusText: resp.statusText, headers: newHdrs });
                        });
                      }
                    }
                    if (reqMethod === "POST") {
                      if (iceDiagState.answer_time_ms == null && iceDiagState.offerStartAt) {
                        iceDiagState.answer_time_ms = Math.max(0, Date.now() - iceDiagState.offerStartAt);
                      }
                      try {
                        var hPunchHdr = resp.headers.get("X-LP-Helper-Punch") || "";
                        if (hPunchHdr) {
                          var hp = hPunchHdr.split(":");
                          window.__LP_HELPER_PUNCH__ = {
                            raw: hPunchHdr,
                            method: hp[0] || "helper",
                            elapsed: hp[1] || "",
                            helperNodeId: hp[2] || "",
                            helperLanIp: hp[3] || "",
                            helperLanPort: Number(hp[4] || 0) || 0,
                            ts: Date.now(),
                          };
                        }
                      } catch (_hpe) {}
                      scheduleRelayReleaseAfterAnswer();
                      if (iceDiagState.stage1Active) {
                        // Stage-1 P2P-first: strip remote `typ relay` candidates from Answer SDP so TURN cannot front-run P2P
                        return resp.text().then(function (sdpText) {
                          var filtered = sdpText.split(/\r?\n/).filter(function (ln) {
                            return !/^a=candidate:.*\btyp\s+relay\b/i.test(ln);
                          }).join("\r\n");
                          var ansHdrs = new Headers(resp.headers);
                          ansHdrs.delete("Content-Length");
                          startStage1Watchdog();
                          return new Response(filtered, { status: resp.status, statusText: resp.statusText, headers: ansHdrs });
                        });
                      }
                    }
                    return resp;
                  });
                });
              });
            });
          }
          return origFetch(input, init);
        };
      }

      // Gate stream WebSocket transport
      if (isStreamPage && OrigWS) {
        var GuardedWS = function (url, protocols) {
          if (isStreamApiUrl(url)) {
            if (selfDetected) {
              enforceSelfBlockNow();
              throw new Error("self_stream_forbidden");
            }
            if (!claimResolved) {
              wsBlockedWhileGated = true;
              throw new Error("stream_requires_explicit_click");
            }
            if (window.__LP_KICKED__) {
              throw new Error("stream_kicked");
            }
            // Append claim/tab query parameters for WS transport binding
            try {
              var uObj = new URL(String(url), location.href);
              if (claimInfo.claimId && !uObj.searchParams.has("lp_claim")) {
                uObj.searchParams.set("lp_claim", claimInfo.claimId);
              }
              if (claimInfo.tabId && !uObj.searchParams.has("lp_tab")) {
                uObj.searchParams.set("lp_tab", claimInfo.tabId);
              }
              url = uObj.toString();
            } catch (_wu) {}
          }
          var sock = protocols !== undefined ? new OrigWS(url, protocols) : new OrigWS(url);
          if (isStreamApiUrl(url)) {
            trackedStreamSockets.push(sock);
            selfCheckPromise.then(function (blocked) {
              if (blocked || selfDetected) {
                try { sock.close(4003, "self_stream_forbidden"); } catch (_e) {}
              }
            });
          }
          return sock;
        };
        GuardedWS.prototype = OrigWS.prototype;
        GuardedWS.CONNECTING = OrigWS.CONNECTING;
        GuardedWS.OPEN = OrigWS.OPEN;
        GuardedWS.CLOSING = OrigWS.CLOSING;
        GuardedWS.CLOSED = OrigWS.CLOSED;
        window.WebSocket = GuardedWS;
      }

      // On pre-stream page, block launching stream.html when self-host is detected,
      // and launch stream.html inside a same-document fullscreen iframe host so the user's
      // single click on an app icon enters fullscreen ONCE immediately with ZERO extra screen tap!
      if (!isStreamPage) {
        var lastTrustedGestureAt = 0;
        var markGesture = function (e) {
          if (e && e.isTrusted) {
            lastTrustedGestureAt = Date.now();
            try {
              var tgt = e.target;
              if (tgt && typeof tgt.closest === "function") {
                if (tgt.closest(".app-element, .app-list, a[href*='stream.html']")) {
                  grantStreamClick("app_click", targetNodeId);
                }
              }
            } catch (_ce) {}
          }
        };
        document.addEventListener("click", markGesture, true);
        document.addEventListener("keydown", function (e) {
          if (e && e.isTrusted && (e.key === "Enter" || e.key === " ")) {
            lastTrustedGestureAt = Date.now();
          }
        }, true);

        var activeStreamHostId = NaN;
        var cancelActiveFrameHost = function (reason) {
          var existing = document.getElementById("lp-stream-host-frame");
          var childAlreadyCancelled = false;
          try {
            if (existing && existing.contentWindow) {
              if (existing.contentWindow.__LP_MODE_SWITCHING__ || existing.contentWindow.__LP_KICKED__) {
                return;
              }
              if (existing.contentWindow.__LP_HOST_CANCEL_SENT__) {
                childAlreadyCancelled = true;
              } else if (typeof existing.contentWindow.__LP_CANCEL_HOST_SESSION__ === "function") {
                childAlreadyCancelled = Boolean(existing.contentWindow.__LP_CANCEL_HOST_SESSION__(reason));
              }
            }
          } catch (_cw) {}
          if (!childAlreadyCancelled && Number.isFinite(activeStreamHostId) && origFetch) {
            try {
              origFetch("./api/host/cancel", {
                method: "POST",
                credentials: "same-origin",
                keepalive: true,
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ host_id: activeStreamHostId }),
              }).catch(function () {});
            } catch (_pf) {}
          }
          activeStreamHostId = NaN;
        };

        var closeStreamHostFrame = function () {
          cancelActiveFrameHost("frame_close");
          var existing = document.getElementById("lp-stream-host-frame");
          if (existing && existing.parentNode) existing.parentNode.removeChild(existing);
          if (document.body) document.body.style.overflow = "";
          try {
            if (screen && screen.orientation && typeof screen.orientation.unlock === "function") {
              screen.orientation.unlock();
            }
          } catch (_ou) {}
          try {
            if (document.fullscreenElement && typeof document.exitFullscreen === "function") {
              document.exitFullscreen().catch(function () {});
            } else if (document.webkitFullscreenElement && typeof document.webkitExitFullscreen === "function") {
              document.webkitExitFullscreen();
            }
          } catch (_ex) {}
          // Refresh index.html app list after cancel settles so active-game badge clears immediately
          setTimeout(function () {
            try {
              var targets = document.querySelectorAll(".app-element, .app-list, #root");
              for (var ti = 0; ti < targets.length; ti++) {
                targets[ti].dispatchEvent(new CustomEvent("ml-gamereload", { bubbles: true }));
              }
            } catch (_re) {}
          }, 800);
        };

        window.addEventListener("pagehide", function () {
          if (document.getElementById("lp-stream-host-frame")) {
            cancelActiveFrameHost("parent_pagehide");
          }
        });
        window.addEventListener("beforeunload", function () {
          if (document.getElementById("lp-stream-host-frame")) {
            cancelActiveFrameHost("parent_beforeunload");
          }
        });

        window.addEventListener("message", function (ev) {
          if (!ev || ev.origin !== location.origin) return;
          if (ev.data && ev.data.type === "lp-close-stream-frame") {
            closeStreamHostFrame();
          }
        });

        var openStreamInFullscreenHost = function (urlStr) {
          var resolved = "";
          activeStreamHostId = NaN;
          try {
            var parsedU = new URL(urlStr, location.href);
            resolved = parsedU.toString();
            var ph = parsedU.searchParams.get("hostId");
            if (ph !== null && ph !== "") {
              var pn = parseInt(ph, 10);
              if (Number.isFinite(pn)) activeStreamHostId = pn;
            }
          } catch (_ue) {
            resolved = urlStr;
          }
          // 1. Enter fullscreen SYNCHRONOUSLY inside this app-card click gesture (one-shot, zero extra tap!)
          enterOneShotFullscreen(document);
          // 2. Mount full-viewport same-origin iframe directly inside the already-fullscreen document
          var old = document.getElementById("lp-stream-host-frame");
          if (old && old.parentNode) old.parentNode.removeChild(old);
          var ifr = document.createElement("iframe");
          ifr.id = "lp-stream-host-frame";
          ifr.src = resolved;
          ifr.allowFullscreen = true;
          ifr.setAttribute("allowfullscreen", "");
          ifr.setAttribute(
            "allow",
            "fullscreen; autoplay; gamepad; hid; keyboard-lock; gyroscope; accelerometer; clipboard-read; clipboard-write; microphone"
          );
          ifr.style.cssText =
            "position:fixed;inset:0;width:100%;height:100%;border:0;margin:0;padding:0;" +
            "z-index:2147483000;background:#000;";
          ifr.addEventListener("load", function () {
            try {
              var p = ifr.contentWindow && ifr.contentWindow.location && ifr.contentWindow.location.pathname;
              if (p && !/\/stream\.html$/i.test(p)) {
                closeStreamHostFrame();
              }
            } catch (_le) {}
          });
          if (document.body) {
            document.body.style.overflow = "hidden";
            document.body.appendChild(ifr);
            setTimeout(function () {
              try { if (ifr.contentWindow) ifr.contentWindow.focus(); } catch (_fe) {}
            }, 150);
          }
          return ifr.contentWindow || window;
        };

        if (OrigOpen) {
          window.open = function (url) {
            var uStr = String(url || "");
            if (uStr.toLowerCase().indexOf("stream.html") !== -1) {
              if (selfDetected) {
                renderIndexSelfBanner();
                try { alert(I18N.heading + "\n" + I18N.desc); } catch (_e) {}
                return null;
              }
              if (Date.now() - lastTrustedGestureAt < 4000) {
                grantStreamClick("app_click", targetNodeId);
              }
              return openStreamInFullscreenHost(uStr);
            }
            return OrigOpen.apply(window, arguments);
          };
        }
      }
    } catch (_sgErr) {}
  })();

  // 1. LumiNoxe Anti-QoS & Smooth WSS Default Bootstrap (Strategy #3 + #5)
  // Runs BEFORE moonlight-web's index.js / stream.js reads localStorage.mlSettings.
  var FLAG_V1 = "lp_qos_defaults_v1";
  var FLAG_V2 = "lp_qos_defaults_v2";
  var FLAG_V3 = "lp_qos_defaults_v3";
  var FLAG_V4 = "lp_qos_defaults_v4";
  var FLAG_V5 = "lp_qos_defaults_v5";
  var SETTINGS_KEY = "mlSettings";
  try {
    if (typeof localStorage !== "undefined") {
      var hasV1 = localStorage.getItem(FLAG_V1) === "1";
      var hasV2 = localStorage.getItem(FLAG_V2) === "1";
      var hasV3 = localStorage.getItem(FLAG_V3) === "1";
      var hasV4 = localStorage.getItem(FLAG_V4) === "1";
      var hasV5 = localStorage.getItem(FLAG_V5) === "1";
      if (!hasV1 || !hasV2 || !hasV3 || !hasV4 || !hasV5) {
        var changed = false;
        var raw = localStorage.getItem(SETTINGS_KEY);
        var cfg = {};
        if (raw) {
          try {
            var parsed = JSON.parse(raw);
            if (parsed && typeof parsed === "object") cfg = parsed;
          } catch (_e) {
            cfg = {};
          }
        }
        if (!hasV1) {
          var isLocalHost = /^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.|127\.|localhost$)/i.test(location.hostname || "");
          if (!isLocalHost) {
            if (!cfg.dataTransport || cfg.dataTransport === "auto") {
              cfg.dataTransport = "websocket";
            }
            if (cfg.bitrate == null || cfg.bitrate === 10000) {
              cfg.bitrate = 5000;
            }
          } else {
            if (cfg.bitrate == null || cfg.bitrate === 10000) {
              cfg.bitrate = 15000;
            }
          }
          localStorage.setItem(FLAG_V1, "1");
        }
        if (!hasV2) {
          if (cfg.canvasVsync == null || cfg.canvasVsync === false) {
            cfg.canvasVsync = true;
          }
          localStorage.setItem(FLAG_V2, "1");
        }
        if (!hasV3) {
          if (!cfg.touchMode || cfg.touchMode === "mouseRelative") {
            cfg.touchMode = "touch";
          }
          localStorage.setItem(FLAG_V3, "1");
        }
        if (!hasV4) {
          // Follow portal cookie / OS browser language for moonlight-web UI & context menu
          var ckLang = (document.cookie.match(/(?:^|;\s*)lp_lang=([^;]+)/) || [null, ""])[1];
          var sysLang = decodeURIComponent(ckLang || navigator.language || "en").toLowerCase().replace("_", "-");
          var mlLang = "en";
          if (sysLang.indexOf("zh") === 0) mlLang = "zh-CN";
          else if (sysLang.indexOf("ko") === 0) mlLang = "ko";
          else if (sysLang.indexOf("fr") === 0) mlLang = "fr";
          else if (sysLang.indexOf("pt") === 0) mlLang = "pt-BR";
          if ((!cfg.language || cfg.language === "en") && mlLang !== "en") {
            cfg.language = mlLang;
          }
          localStorage.setItem(FLAG_V4, "1");
        }
        if (!hasV5) {
          // Clear legacy forced enterFullscreenOnStreamStart so Moonlight Web does NOT swallow the
          // user's first tap or force re-fullscreen (one-shot zero-tap fullscreen now fires on stream launch click)
          if (cfg.enterFullscreenOnStreamStart === true) {
            cfg.enterFullscreenOnStreamStart = false;
            changed = true;
          }
          localStorage.setItem(FLAG_V5, "1");
        }
        if (changed || !hasV1 || !hasV2 || !hasV3 || !hasV4 || !hasV5) {
          localStorage.setItem(SETTINGS_KEY, JSON.stringify(cfg));
        }
      }
      // Guard against dead WebRTC Canvas pipeline on Android WebView / mobile / browsers without MediaStreamTrackProcessor:
      // Turning on "Use Canvas Renderer" forces moonlight-web to exclude the native hardware <video> pipeline (VideoElementRenderer),
      // causing stream connection to fail or stall when MediaStreamTrackProcessor / WebView Canvas VideoFrame is unsupported.
      try {
        var isApkWebView = false;
        try {
          isApkWebView = Boolean(
            window.LumiNoxeAndroid || (window.parent && window.parent !== window && window.parent.LumiNoxeAndroid)
          );
        } catch (_ae) {}
        var avoidWebRtcCanvas =
          isApkWebView ||
          /Android|iPhone|iPad|iPod/i.test(navigator.userAgent || "") ||
          typeof window.MediaStreamTrackProcessor !== "function";
        if (avoidWebRtcCanvas) {
          var rawCanvasCfg = localStorage.getItem(SETTINGS_KEY);
          if (rawCanvasCfg) {
            var cObj = JSON.parse(rawCanvasCfg);
            if (cObj && cObj.canvasRenderer === true && cObj.dataTransport !== "websocket") {
              cObj.canvasRenderer = false;
              localStorage.setItem(SETTINGS_KEY, JSON.stringify(cObj));
            }
          }
        }
      } catch (_ce) {}
    }
  } catch (_err) {}

  // Guard against Android/mobile WebCodecs falsely reporting 4:4:4 profiles (hev1.6.* / hvc1.6.* / av01.0.08M.*)
  // as supported: Sunshine NVENC negotiates video_codec=1024 (HEVC RExt 4:4:4), which immediately crashes mobile
  // hardware MediaCodec with "EncodingError: Decoding error." while 4:2:0 (hev1.1.6 / hev1.2.4) decodes smoothly.
  try {
    if (typeof VideoDecoder !== "undefined" && typeof VideoDecoder.isConfigSupported === "function" && !VideoDecoder.__lp444GuardPatched) {
      var _origIsCfgSup = VideoDecoder.isConfigSupported.bind(VideoDecoder);
      VideoDecoder.isConfigSupported = function (cfg) {
        try {
          var c = cfg && typeof cfg.codec === "string" ? cfg.codec.toLowerCase() : "";
          if (
            c.indexOf("hev1.6.") === 0 ||
            c.indexOf("hvc1.6.") === 0 ||
            c.indexOf("av01.0.08m.") === 0 ||
            c.indexOf("av01.1.") === 0 ||
            c.indexOf("av01.2.") === 0 ||
            c.indexOf("avc1.f4") === 0 ||
            c.indexOf("avc3.f4") === 0
          ) {
            return Promise.resolve({ supported: false, config: cfg });
          }
        } catch (_vcErr) {}
        return _origIsCfgSup(cfg);
      };
      VideoDecoder.__lp444GuardPatched = true;
    }
  } catch (_vdErr) {}

  // Two stream modes. Keep the legacy P2P profile for the direct bitrate target.
  (function initModeVideoProfiles() {
    var PROFILES_KEY = "lp_mode_video_profiles_v1";
    var LIMITS_KEY = "lp_backend_bitrate_limits_v1";
    var SELECTED_MODE_KEY = "lp_selected_stream_mode_v1";
    var CONN_PREF_KEY_SHARED = "lp_conn_preference";
    var MIGRATE_V2_KEY = "lp_mode_profiles_v2_5m15m";
    var MIGRATE_V3_ISO_KEY = "lp_mode_profiles_v3_iso";
    var LEGACY_PERF_KEY = "lp_perf_pref_v1";
    var VALID_SIZES = { "720p": 1, "1080p": 1, "1440p": 1, "4k": 1, "native": 1, "custom": 1 };
    var DEFAULT_LIMITS = {
      min_kbps: 1000,
      safe_max_kbps: 12000,
      fps_max_kbps: 25000,
      p2p_fallback_max_kbps: 40000,
      sunshine_max_kbps: 0,
      p2p_effective_max_kbps: 40000,
      p2p_max_fps: 90,
    };
    var DEFAULT_FPS = { bitrate: 15000, fps: 60, videoSize: "1080p", videoSizeCustom: { width: 1920, height: 1080 } };
    var DEFAULT_SAFE = { bitrate: 5000, fps: 60, videoSize: "1080p", videoSizeCustom: { width: 1920, height: 1080 } };
    var DEFAULT_P2P = { bitrate: 35000, fps: 60, videoSize: "1080p", videoSizeCustom: { width: 1920, height: 1080 } };

    var writingMlFromProfiles = false;
    var rawStorageSetItem = null;
    try {
      if (typeof Storage !== "undefined" && Storage.prototype && typeof Storage.prototype.setItem === "function") {
        rawStorageSetItem = Storage.prototype.setItem;
      }
    } catch (_se0) {}

    function writeLocalStorageRaw(k, v) {
      if (rawStorageSetItem) rawStorageSetItem.call(localStorage, k, v);
      else localStorage.setItem(k, v);
    }

    function readBackendLimits() {
      try {
        var o = JSON.parse(localStorage.getItem(LIMITS_KEY) || "null");
        if (o && typeof o === "object") {
          var minK = Math.max(500, Math.round(Number(o.min_kbps) || DEFAULT_LIMITS.min_kbps));
          var safeMax = Math.max(minK, Math.round(Number(o.safe_max_kbps) || DEFAULT_LIMITS.safe_max_kbps));
          var fpsMax = Math.max(minK, Math.round(Number(o.fps_max_kbps) || DEFAULT_LIMITS.fps_max_kbps));
          var p2pCap = Math.min(40000, Math.max(fpsMax, Math.round(Number(o.p2p_fallback_max_kbps) || DEFAULT_LIMITS.p2p_fallback_max_kbps)));
          var sunMax = Math.max(0, Math.round(Number(o.sunshine_max_kbps) || 0));
          return {
            min_kbps: minK,
            safe_max_kbps: safeMax,
            fps_max_kbps: fpsMax,
            p2p_fallback_max_kbps: p2pCap,
            sunshine_max_kbps: sunMax,
            p2p_effective_max_kbps: p2pCap,
            p2p_max_fps: 90,
          };
        }
      } catch (_e) {}
      return Object.assign({}, DEFAULT_LIMITS);
    }

    function setBackendLimits(raw) {
      if (!raw || typeof raw !== "object") return readBackendLimits();
      var prev = readBackendLimits();
      var merged = Object.assign({}, prev, raw);
      var minK = Math.max(500, Math.round(Number(merged.min_kbps) || DEFAULT_LIMITS.min_kbps));
      var sunMax = Math.max(0, Math.round(Number(merged.sunshine_max_kbps) || 0));
      var p2pCap = Math.min(40000, Math.max(25000, Math.round(Number(merged.p2p_fallback_max_kbps) || DEFAULT_LIMITS.p2p_fallback_max_kbps)));
      var clean = {
        min_kbps: minK,
        safe_max_kbps: Math.max(minK, Math.round(Number(merged.safe_max_kbps) || DEFAULT_LIMITS.safe_max_kbps)),
        fps_max_kbps: Math.max(minK, Math.round(Number(merged.fps_max_kbps) || DEFAULT_LIMITS.fps_max_kbps)),
        p2p_fallback_max_kbps: p2pCap,
        sunshine_max_kbps: sunMax,
        p2p_effective_max_kbps: p2pCap,
        p2p_max_fps: 90,
      };
      try { writeLocalStorageRaw(LIMITS_KEY, JSON.stringify(clean)); } catch (_e) {}
      return clean;
    }

    function normalizeMode(m) {
      if (m === "safe" || m === "p2p" || m === "fps") return m;
      return "fps";
    }

    function getBitrateBounds(mode, limitsOverride) {
      var lim = limitsOverride || readBackendLimits();
      var m = normalizeMode(mode);
      if (m === "safe") {
        return { min: lim.min_kbps, max: lim.safe_max_kbps, sunshineMax: lim.sunshine_max_kbps, isP2P: false };
      }
      if (m === "p2p") {
        return {
          min: lim.min_kbps,
          max: Math.min(40000, lim.p2p_effective_max_kbps || 40000),
          sunshineMax: lim.sunshine_max_kbps,
          isP2P: true,
        };
      }
      return { min: lim.min_kbps, max: lim.fps_max_kbps, sunshineMax: lim.sunshine_max_kbps, isP2P: false };
    }

    function getFpsBounds(mode) {
      var m = normalizeMode(mode);
      if (m === "p2p") return { min: 10, max: 90 };
      return { min: 10, max: 480 };
    }

    function clampFps(mode, val) {
      var fb = getFpsBounds(mode);
      var n = Number(val);
      if (!Number.isFinite(n)) n = 60;
      return Math.max(fb.min, Math.min(fb.max, Math.round(n)));
    }

    function clampBitrate(mode, val, limitsOverride) {
      var b = getBitrateBounds(mode, limitsOverride);
      var n = Number(val);
      if (!Number.isFinite(n)) {
        n = mode === "safe" ? DEFAULT_SAFE.bitrate : (mode === "p2p" ? Math.min(b.max, DEFAULT_P2P.bitrate) : DEFAULT_FPS.bitrate);
      }
      return Math.max(b.min, Math.min(b.max, Math.round(n)));
    }

    function readMlSettings() {
      try {
        var o = JSON.parse(localStorage.getItem(SETTINGS_KEY) || "null");
        if (o && typeof o === "object") return o;
      } catch (_e) {}
      return {};
    }

    function getModeFromSettings(ms) {
      if (isDirectGateway) return "p2p";
      // Authoritative active mode is SELECTED_MODE_KEY so Moonlight Web's native #transport
      // can NEVER accidentally hijack or flip the user's selected mode.
      try {
        var sel = String(localStorage.getItem(SELECTED_MODE_KEY) || "").trim().toLowerCase();
        if (sel === "p2p") return "fps";
        if (sel === "safe" || sel === "fps") return sel;
      } catch (_e) {}
      var cfg = ms || readMlSettings();
      if (cfg && cfg.dataTransport === "websocket") return "safe";
      return "fps";
    }

    function defaultForMode(mode) {
      if (mode === "safe") {
        return { bitrate: DEFAULT_SAFE.bitrate, fps: DEFAULT_SAFE.fps, videoSize: DEFAULT_SAFE.videoSize, videoSizeCustom: { width: 1920, height: 1080 } };
      }
      if (mode === "p2p") {
        var b = getBitrateBounds("p2p");
        var p2pDef = Math.min(b.max, DEFAULT_P2P.bitrate);
        return { bitrate: p2pDef, fps: DEFAULT_P2P.fps, videoSize: "1080p", videoSizeCustom: { width: 1920, height: 1080 } };
      }
      return { bitrate: DEFAULT_FPS.bitrate, fps: DEFAULT_FPS.fps, videoSize: DEFAULT_FPS.videoSize, videoSizeCustom: { width: 1920, height: 1080 } };
    }

    function sanitizeProfile(mode, raw, fallback) {
      var m = normalizeMode(mode);
      var fb = fallback || defaultForMode(m);
      var src = raw && typeof raw === "object" ? raw : {};
      var b = clampBitrate(m, src.bitrate != null ? src.bitrate : fb.bitrate);
      var f = clampFps(m, src.fps != null ? src.fps : fb.fps);
      var vs = String(src.videoSize || fb.videoSize || "1080p");
      if (!VALID_SIZES[vs]) vs = fb.videoSize || "1080p";
      var cw = Number((src.videoSizeCustom && src.videoSizeCustom.width) || (fb.videoSizeCustom && fb.videoSizeCustom.width) || 1920);
      var ch = Number((src.videoSizeCustom && src.videoSizeCustom.height) || (fb.videoSizeCustom && fb.videoSizeCustom.height) || 1080);
      if (!Number.isFinite(cw) || cw < 320 || cw > 7680) cw = 1920;
      if (!Number.isFinite(ch) || ch < 240 || ch > 4320) ch = 1080;
      return {
        bitrate: b,
        fps: Math.round(f),
        videoSize: vs,
        videoSizeCustom: { width: Math.round(cw), height: Math.round(ch) },
      };
    }

    function extractProfileFromMl(mode, ms, fallback) {
      return sanitizeProfile(mode, {
        bitrate: ms && ms.bitrate,
        fps: ms && ms.fps,
        videoSize: ms && ms.videoSize,
        videoSizeCustom: ms && ms.videoSizeCustom,
      }, fallback);
    }

    function profilesEqual(a, b) {
      if (!a || !b) return false;
      return (
        Number(a.bitrate) === Number(b.bitrate) &&
        Number(a.fps) === Number(b.fps) &&
        String(a.videoSize) === String(b.videoSize) &&
        Number(a.videoSizeCustom && a.videoSizeCustom.width) === Number(b.videoSizeCustom && b.videoSizeCustom.width) &&
        Number(a.videoSizeCustom && a.videoSizeCustom.height) === Number(b.videoSizeCustom && b.videoSizeCustom.height)
      );
    }

    function loadProfiles() {
      var ms = readMlSettings();
      var activeMode = getModeFromSettings(ms);
      var stored = null;
      try {
        stored = JSON.parse(localStorage.getItem(PROFILES_KEY) || "null");
      } catch (_e) {}
      if (stored && typeof stored === "object" && stored.fps && stored.safe) {
        var loaded = {
          fps: sanitizeProfile("fps", stored.fps, defaultForMode("fps")),
          safe: sanitizeProfile("safe", stored.safe, defaultForMode("safe")),
          p2p: sanitizeProfile("p2p", stored.p2p || defaultForMode("p2p"), defaultForMode("p2p")),
        };
        try {
          if (localStorage.getItem(MIGRATE_V2_KEY) !== "1") {
            var patched = false;
            if (loaded.safe.bitrate === 8000 || loaded.safe.bitrate < 5000) {
              loaded.safe.bitrate = DEFAULT_SAFE.bitrate;
              patched = true;
            }
            if (loaded.fps.bitrate === 20000 || loaded.fps.bitrate <= 10000) {
              loaded.fps.bitrate = DEFAULT_FPS.bitrate;
              patched = true;
            }
            if (patched || !stored.p2p) writeLocalStorageRaw(PROFILES_KEY, JSON.stringify(loaded));
            writeLocalStorageRaw(MIGRATE_V2_KEY, "1");
          } else if (!stored.p2p) {
            writeLocalStorageRaw(PROFILES_KEY, JSON.stringify(loaded));
          }
          // One-time cleanup if legacy r91 cross-contamination stamped identical values across all 3 modes
          if (localStorage.getItem(MIGRATE_V3_ISO_KEY) !== "1") {
            if (profilesEqual(loaded.fps, loaded.safe) && profilesEqual(loaded.fps, loaded.p2p)) {
              loaded = {
                fps: defaultForMode("fps"),
                safe: defaultForMode("safe"),
                p2p: defaultForMode("p2p"),
              };
              writeLocalStorageRaw(PROFILES_KEY, JSON.stringify(loaded));
            }
            writeLocalStorageRaw(MIGRATE_V3_ISO_KEY, "1");
          }
        } catch (_me) {}
        return loaded;
      }
      var legacyFps = null;
      try { legacyFps = JSON.parse(localStorage.getItem(LEGACY_PERF_KEY) || "null"); } catch (_e) {}
      var fpsSeed = activeMode === "fps"
        ? extractProfileFromMl("fps", ms, defaultForMode("fps"))
        : sanitizeProfile("fps",
            legacyFps ? { bitrate: legacyFps.bitrate, fps: legacyFps.fps } : null,
            defaultForMode("fps")
          );
      var safeSeed = activeMode === "safe"
        ? extractProfileFromMl("safe", ms, defaultForMode("safe"))
        : defaultForMode("safe");
      var p2pSeed = activeMode === "p2p"
        ? extractProfileFromMl("p2p", ms, defaultForMode("p2p"))
        : defaultForMode("p2p");
      var initObj = { fps: fpsSeed, safe: safeSeed, p2p: p2pSeed };
      try {
        writeLocalStorageRaw(PROFILES_KEY, JSON.stringify(initObj));
        writeLocalStorageRaw(MIGRATE_V2_KEY, "1");
        writeLocalStorageRaw(MIGRATE_V3_ISO_KEY, "1");
      } catch (_e) {}
      return initObj;
    }

    function saveProfiles(profiles) {
      var clean = {
        fps: sanitizeProfile("fps", profiles && profiles.fps, defaultForMode("fps")),
        safe: sanitizeProfile("safe", profiles && profiles.safe, defaultForMode("safe")),
        p2p: sanitizeProfile("p2p", profiles && profiles.p2p, defaultForMode("p2p")),
      };
      try { writeLocalStorageRaw(PROFILES_KEY, JSON.stringify(clean)); } catch (_e) {}
      return clean;
    }

    function getProfile(mode) {
      var m = normalizeMode(mode);
      return loadProfiles()[m];
    }

    function saveModeProfile(mode, fields) {
      var m = normalizeMode(mode);
      var all = loadProfiles();
      var base = all[m];
      var merged = Object.assign({}, base, fields || {});
      if (fields && fields.videoSizeCustom) {
        merged.videoSizeCustom = Object.assign({}, base.videoSizeCustom, fields.videoSizeCustom);
      }
      all[m] = sanitizeProfile(m, merged, defaultForMode(m));
      return saveProfiles(all)[m];
    }

    function applyModeToMlSettings(targetMode, overrides, opts) {
      var m = isDirectGateway ? "p2p" : (targetMode === "safe" ? "safe" : "fps");
      var o = opts || {};
      var all = loadProfiles();
      var prof = overrides ? saveModeProfile(m, overrides) : sanitizeProfile(m, all[m], defaultForMode(m));
      var ms = readMlSettings();
      if (m === "safe") {
        ms.dataTransport = "websocket";
        ms.canvasVsync = true;
      } else if (m === "p2p") {
        ms.dataTransport = "webrtc";
        var isApkDirect = false;
        try {
          isApkDirect = Boolean(
            window.LumiNoxeAndroid || (window.parent && window.parent !== window && window.parent.LumiNoxeAndroid)
          );
        } catch (_ae1) {}
        if (
          ms.canvasRenderer === true &&
          (isApkDirect || /Android|iPhone|iPad|iPod/i.test(navigator.userAgent || "") || typeof window.MediaStreamTrackProcessor !== "function")
        ) {
          ms.canvasRenderer = false;
        }
      } else {
        var reqDt = o.transport === "webrtc" ? "webrtc" : (ms.dataTransport === "webrtc" && !o.forceAuto ? "webrtc" : "auto");
        ms.dataTransport = reqDt;
        var isApkWv = false;
        try {
          isApkWv = Boolean(
            window.LumiNoxeAndroid || (window.parent && window.parent !== window && window.parent.LumiNoxeAndroid)
          );
        } catch (_ae2) {}
        if (
          ms.canvasRenderer === true &&
          (isApkWv || /Android|iPhone|iPad|iPod/i.test(navigator.userAgent || "") || typeof window.MediaStreamTrackProcessor !== "function")
        ) {
          ms.canvasRenderer = false;
        }
      }
      ms.bitrate = prof.bitrate;
      ms.fps = prof.fps;
      ms.videoSize = prof.videoSize;
      ms.videoSizeCustom = { width: prof.videoSizeCustom.width, height: prof.videoSizeCustom.height };
      writingMlFromProfiles = true;
      try {
        writeLocalStorageRaw(SETTINGS_KEY, JSON.stringify(ms));
        writeLocalStorageRaw(FLAG_V1, "1");
        writeLocalStorageRaw(SELECTED_MODE_KEY, m);
        if (m === "fps" && !isDirectGateway) {
          var curPref = String(localStorage.getItem(CONN_PREF_KEY_SHARED) || "");
          if (curPref === "p2p_only" || !curPref) {
            writeLocalStorageRaw(CONN_PREF_KEY_SHARED, "p2p_prefer");
          }
        } else if (isDirectGateway) {
          writeLocalStorageRaw(CONN_PREF_KEY_SHARED, "p2p_only");
        }
      } catch (_e) {
      } finally {
        writingMlFromProfiles = false;
      }
      return { mode: m, profile: prof, mlSettings: ms };
    }

    // Guard localStorage.setItem("mlSettings", ...) while our two-mode panel is active on index.html:
    // Moonlight Web's native SettingsMenu.onSettingsChange() re-serializes ALL fields whenever the user changes
    // unrelated settings (HDR, Codec, Audio, Gamepad, Sidebar), which would otherwise overwrite bitrate/fps/videoSize/dataTransport
    // with stale values from the hidden single-mode controls!
    try {
      if (rawStorageSetItem && !Storage.prototype.__lpMlSettingsGuardPatched) {
        Storage.prototype.setItem = function (key, value) {
          if (
            this === localStorage &&
            key === SETTINGS_KEY &&
            !writingMlFromProfiles &&
            window.__LP_MODE_PANEL_ACTIVE__ === true
          ) {
            try {
              var parsed = JSON.parse(String(value || "{}"));
              if (parsed && typeof parsed === "object") {
                var actMode = getModeFromSettings(parsed);
                var actProf = getProfile(actMode);
                if (isDirectGateway || actMode === "p2p") {
                  parsed.dataTransport = "webrtc";
                } else if (actMode === "safe") {
                  parsed.dataTransport = "websocket";
                } else {
                  parsed.dataTransport = parsed.dataTransport === "webrtc" ? "webrtc" : "auto";
                }
                parsed.bitrate = actProf.bitrate;
                parsed.fps = actProf.fps;
                parsed.videoSize = actProf.videoSize;
                parsed.videoSizeCustom = {
                  width: actProf.videoSizeCustom.width,
                  height: actProf.videoSizeCustom.height,
                };
                return rawStorageSetItem.call(this, key, JSON.stringify(parsed));
              }
            } catch (_ge) {}
          }
          return rawStorageSetItem.call(this, key, value);
        };
        Storage.prototype.__lpMlSettingsGuardPatched = true;
      }
    } catch (_gpErr) {}

    function formatSummary(prof, mode) {
      var p = sanitizeProfile(mode || "fps", prof, defaultForMode(mode || "fps"));
      var bitTxt = p.bitrate >= 1000
        ? (p.bitrate % 1000 === 0 ? (p.bitrate / 1000) + " Mbps" : (p.bitrate / 1000).toFixed(1) + " Mbps")
        : p.bitrate + " Kbps";
      var resTxt = p.videoSize === "custom"
        ? (p.videoSizeCustom.width + "×" + p.videoSizeCustom.height)
        : (p.videoSize === "native" ? "Native" : p.videoSize.toUpperCase().replace("P", "p"));
      return bitTxt + " · " + resTxt + " · " + p.fps + "fps";
    }

    // Keep mlSettings aligned & clamped with the active mode profile on boot (before Moonlight Web reads mlSettings).
    // On stream.html in FPS mode, automatically select the P2P sub-profile when launching on LAN,
    // after a P2P upgrade reload, or when recent history confirmed P2P (otherwise start with Relay sub-profile).
    try {
      if (!isDirectGateway && localStorage.getItem(SELECTED_MODE_KEY) === "p2p" && localStorage.getItem(CONN_PREF_KEY_SHARED) === "p2p_only") {
        writeLocalStorageRaw(CONN_PREF_KEY_SHARED, "p2p_prefer");
      } else if (isDirectGateway) {
        writeLocalStorageRaw(CONN_PREF_KEY_SHARED, "p2p_only");
      }
      var bootMs = readMlSettings();
      var bootMode = getModeFromSettings(bootMs);
      var bootProfiles = loadProfiles();
      var isBootStream = /\/stream\.html$/i.test(location.pathname || "");
      var isBootLan = /^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.|127\.|localhost$)/i.test(location.hostname || "");
      var bootProfileKey = isDirectGateway ? "p2p" : bootMode;
      if (!isDirectGateway && bootMode === "fps" && isBootStream) {
        var useP2pSub = false;
        try {
          var stratApi = window.__LP_ICE_STRATEGY__;
          var diagSnap = window.__LP_ICE_DIAG__ && typeof window.__LP_ICE_DIAG__.getSnapshot === "function"
            ? window.__LP_ICE_DIAG__.getSnapshot() : null;
          var nmBoot = (location.pathname || "").match(/^\/n\/([^/]+)/);
          var nidBoot = nmBoot ? decodeURIComponent(nmBoot[1]) : "";
          var histBoot = stratApi && typeof stratApi.getHistory === "function" ? stratApi.getHistory() : {};
          var hRec = (nidBoot && histBoot[nidBoot]) || {};
          var isFb = Boolean(diagSnap && diagSnap.fallback_triggered);
          var isStage1Up = Boolean(stratApi && stratApi.isStage1Active && stratApi.isStage1Active());
          if (!isFb && (isBootLan || isStage1Up || hRec.lastRoute === "p2p")) {
            useP2pSub = true;
          }
        } catch (_spErr) {}
        bootProfileKey = useP2pSub ? "p2p" : "fps";
        window.__LP_ACTIVE_FPS_SUBMODE__ = useP2pSub ? "p2p" : "relay";
      } else {
        window.__LP_ACTIVE_FPS_SUBMODE__ = isDirectGateway ? "p2p" : "relay";
      }
      var bp = bootProfiles[bootProfileKey] || bootProfiles[bootMode];
      if (bp) {
        var expectedDt = (isDirectGateway || bootMode === "p2p") ? "webrtc" : (bootMode === "safe" ? "websocket" : (bootMs.dataTransport === "webrtc" ? "webrtc" : "auto"));
        var needsSync =
          String(bootMs.dataTransport || "") !== expectedDt ||
          Number(bootMs.bitrate) !== bp.bitrate ||
          Number(bootMs.fps) !== bp.fps ||
          String(bootMs.videoSize || "") !== bp.videoSize ||
          !bootMs.videoSizeCustom ||
          Number(bootMs.videoSizeCustom.width) !== bp.videoSizeCustom.width ||
          Number(bootMs.videoSizeCustom.height) !== bp.videoSizeCustom.height;
        if (needsSync) {
          bootMs.dataTransport = expectedDt;
          bootMs.bitrate = bp.bitrate;
          bootMs.fps = bp.fps;
          bootMs.videoSize = bp.videoSize;
          bootMs.videoSizeCustom = { width: bp.videoSizeCustom.width, height: bp.videoSizeCustom.height };
          writeLocalStorageRaw(SETTINGS_KEY, JSON.stringify(bootMs));
        }
        writeLocalStorageRaw(SELECTED_MODE_KEY, bootMode);
      }
    } catch (_bs) {}

    window.__LP_MODE_PROFILES__ = {
      STORAGE_KEY: PROFILES_KEY,
      LIMITS_KEY: LIMITS_KEY,
      getMode: getModeFromSettings,
      getBackendLimits: readBackendLimits,
      setBackendLimits: setBackendLimits,
      getBitrateBounds: getBitrateBounds,
      getFpsBounds: getFpsBounds,
      clampBitrate: clampBitrate,
      clampFps: clampFps,
      loadProfiles: loadProfiles,
      getProfile: getProfile,
      saveProfiles: saveProfiles,
      saveModeProfile: saveModeProfile,
      applyModeToMlSettings: applyModeToMlSettings,
      formatSummary: formatSummary,
    };
  })();

  // 2. Fix upstream moonlight-web v3.0.2 Canvas black-screen flicker bug on WebSocket mode:
  //    Upstream unconditionally runs `canvas.width = r; canvas.height = o; ctx.clearRect(0,0,r,o)`
  //    60 times/sec on every frame! Reassigning canvas.width/height to the SAME value destroys the
  //    GPU backing store and blanks the canvas to black per HTML5 spec.
  try {
    if (typeof HTMLCanvasElement !== "undefined") {
      var wDesc = Object.getOwnPropertyDescriptor(HTMLCanvasElement.prototype, "width");
      var hDesc = Object.getOwnPropertyDescriptor(HTMLCanvasElement.prototype, "height");
      if (wDesc && wDesc.get && wDesc.set && !HTMLCanvasElement.prototype.__lpCanvasPatched) {
        Object.defineProperty(HTMLCanvasElement.prototype, "width", {
          configurable: true,
          enumerable: wDesc.enumerable,
          get: function () { return wDesc.get.call(this); },
          set: function (v) {
            try {
              if (this.classList && this.classList.contains("video-stream") && wDesc.get.call(this) === Number(v)) {
                return;
              }
              wDesc.set.call(this, v);
            } catch (_we) {}
          },
        });
        Object.defineProperty(HTMLCanvasElement.prototype, "height", {
          configurable: true,
          enumerable: hDesc.enumerable,
          get: function () { return hDesc.get.call(this); },
          set: function (v) {
            try {
              if (this.classList && this.classList.contains("video-stream") && hDesc.get.call(this) === Number(v)) {
                return;
              }
              hDesc.set.call(this, v);
            } catch (_he) {}
          },
        });
        HTMLCanvasElement.prototype.__lpCanvasPatched = true;
      }
    }
    if (typeof CanvasRenderingContext2D !== "undefined" && !CanvasRenderingContext2D.prototype.__lpClearPatched) {
      var origClear = CanvasRenderingContext2D.prototype.clearRect;
      CanvasRenderingContext2D.prototype.clearRect = function (x, y, w, h) {
        var c = this.canvas;
        if (c && c.classList && c.classList.contains("video-stream")) {
          return;
        }
        return origClear.call(this, x, y, w, h);
      };
      CanvasRenderingContext2D.prototype.__lpClearPatched = true;
    }
  } catch (_e2) {}

  // 3. Unified Back-to-Portal native icon button (both WAN & LAN) + automatic same-LAN redirect on WAN
  try {
    var pathMatch = location.pathname.match(/^\/n\/([^/]+)\/?(?:index\.html)?$/);
    var isAlreadyLan = /^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.|127\.|localhost$)/i.test(location.hostname || "");
    if (pathMatch) {
      var nodeId = decodeURIComponent(pathMatch[1]);
      var rawLang = (document.cookie.match(/(?:^|;\s*)lp_lang=([^;]+)/) || [null, navigator.language || "en"])[1] || "en";
      rawLang = decodeURIComponent(rawLang).toLowerCase().replace("_", "-");
      var backLabel = "Back to Portal";
      if (rawLang.indexOf("zh-tw") === 0 || rawLang.indexOf("zh-hk") === 0 || rawLang.indexOf("hant") !== -1) {
        backLabel = "返回門戶";
      } else if (rawLang.indexOf("zh") === 0) {
        backLabel = "返回门户";
      } else if (rawLang.indexOf("ja") === 0) {
        backLabel = "ポータルへ戻る";
      }

      // Resolve portal target URL so BOTH WAN and LAN share the exact same Back-to-Portal button
      var portalHref = "";
      try {
        if (!isAlreadyLan) {
          portalHref = "/";
          localStorage.setItem("lp_portal_origin", location.origin);
        } else {
          var sp = new URLSearchParams(location.search || "");
          var qp = sp.get("lp_portal");
          if (qp && /^https?:\/\//i.test(qp)) {
            localStorage.setItem("lp_portal_origin", qp.replace(/\/+$/, ""));
            sp.delete("lp_portal");
            var cleanQs = sp.toString();
            if (window.history && history.replaceState) {
              history.replaceState(null, "", location.pathname + (cleanQs ? "?" + cleanQs : "") + (location.hash || ""));
            }
          } else if (document.referrer && /^https?:\/\//i.test(document.referrer)) {
            try {
              var refOrigin = new URL(document.referrer).origin;
              if (!/^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.|127\.|localhost$)/i.test(new URL(document.referrer).hostname)) {
                localStorage.setItem("lp_portal_origin", refOrigin);
              }
            } catch (_re) {}
          }
          var savedOrigin = localStorage.getItem("lp_portal_origin") || "";
          if (savedOrigin) portalHref = savedOrigin + "/";
        }
      } catch (_pe0) {}

      // Hide Moonlight Web's redundant internal auth/admin buttons (auth & admin are handled by LumiNoxe Hub)
      if (!document.getElementById("lp-hide-login-style")) {
        var hl = document.createElement("style");
        hl.id = "lp-hide-login-style";
        hl.textContent = "button.login-button,.login-button,button.logout-button,.logout-button,button.admin-button,.admin-button{display:none !important;}";
        (document.head || document.documentElement).appendChild(hl);
      }

      if (portalHref) {
        var injectBackPortalBtn = function () {
          if (!document.getElementById("lp-back-portal-style")) {
            var st = document.createElement("style");
            st.id = "lp-back-portal-style";
            var homeSvg =
              "data:image/svg+xml," +
              encodeURIComponent(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="white">' +
                '<path d="M10 20v-6h4v6h5v-8h3L12 3 2 12h3v8z"/>' +
                '</svg>'
              );
            st.textContent =
              "button.lp-back-portal-btn{" +
              "background-image:url('" + homeSvg + "');" +
              "background-position:center;" +
              "background-repeat:no-repeat;" +
              "background-size:var(--ml-topbar-icon-size,48px);" +
              "width:var(--ml-topbar-icon-button,70px);" +
              "height:var(--ml-topbar-icon-button,70px);" +
              "}" +
              "button.lp-back-portal-btn.lp-back-portal-float{" +
              "position:fixed;top:12px;right:16px;z-index:10002;margin:0;" +
              "}";
            (document.head || document.documentElement).appendChild(st);
          }
          var actions = document.querySelector(".top-line-actions");
          var btn = document.getElementById("lp-back-portal-btn");
          if (!btn) {
            if (!actions && !document.body) return false;
            btn = document.createElement("button");
            btn.id = "lp-back-portal-btn";
            btn.type = "button";
            btn.className = "lp-back-portal-btn";
            btn.title = backLabel + " (" + (portalHref === "/" ? location.origin + "/" : portalHref) + ")";
            btn.setAttribute("aria-label", backLabel);
            btn.addEventListener("click", function () {
              window.location.href = portalHref;
            });
          }
          if (actions) {
            btn.classList.remove("lp-back-portal-float");
            if (btn.parentElement !== actions) actions.appendChild(btn);
            return true;
          }
          if (document.body) {
            btn.classList.add("lp-back-portal-float");
            if (btn.parentElement !== document.body) document.body.appendChild(btn);
          }
          return false;
        };
        if (!injectBackPortalBtn()) {
          var backMo = new MutationObserver(function () {
            if (injectBackPortalBtn()) backMo.disconnect();
          });
          backMo.observe(document.documentElement, { childList: true, subtree: true });
        }
      }

      // Display client version badge in top bar on pre-stream page (both HTTPS and LAN)
      try {
        var ver = window.__LP_CLIENT_VERSION__ || "";
        var rev = window.__LP_OVERLAY_REV__ ? (" · r" + window.__LP_OVERLAY_REV__) : "";
        if (ver) {
          var injectVerBadge = function () {
            var actions = document.querySelector(".top-line-actions");
            if (!actions) return false;
            var el = document.getElementById("lp-client-ver-badge");
            if (!el) {
              el = document.createElement("span");
              el.id = "lp-client-ver-badge";
              el.style.cssText =
                "display:inline-flex;align-items:center;padding:4px 10px;border-radius:999px;" +
                "background:rgba(15,23,42,0.72);border:1px solid rgba(148,163,184,0.32);" +
                "color:#cbd5e1;font-size:12px;font-weight:600;font-family:ui-monospace,Consolas,monospace;" +
                "margin-right:8px;align-self:center;white-space:nowrap;user-select:none;";
            }
            var verTxt = "LumiNoxe v" + ver + rev;
            if (el.textContent !== verTxt) el.textContent = verTxt;
            if (el.parentElement !== actions) {
              actions.insertBefore(el, actions.firstChild);
            }
            return true;
          };
          if (!injectVerBadge()) {
            var verMo = new MutationObserver(function () {
              if (injectVerBadge()) verMo.disconnect();
            });
            verMo.observe(document.documentElement, { childList: true, subtree: true });
          }
        }
      } catch (_ve) {}

      // Portal now offers explicit separate HTTPS vs LAN buttons; never hijack HTTPS clicks into HTTP LAN.
    }
  } catch (_e3) {}

  try {
    if (window.LumiNoxePlugins) {
      window.LumiNoxePlugins.register({
        id: "qos_defaults",
        icon: "🛡️",
        scope: "all",
        core: true,
        order: 20,
        name: {
          "zh-CN": "防自串流与弱网默认优化",
          "zh-TW": "防自串流與弱網預設最佳化",
          en: "Self-Stream Guard & QoS Defaults",
          ja: "自配信防止・QoS最適化",
        },
        desc: {
          "zh-CN": "底层防自串流拦截、画布防闪烁、返回门户与版本徽章",
          "zh-TW": "底層防自串流攔截、畫布防閃爍、返回門戶與版本徽章",
          en: "Self-stream blocking, canvas flicker fix, back-to-portal & version badge",
          ja: "自配信ブロック、ちらつき修正、ポータル戻るボタン",
        },
      });
    }
  } catch (_e4) {}
})();
