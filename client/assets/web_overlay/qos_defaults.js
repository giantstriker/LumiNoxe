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
      var isLoopback = /^(localhost|127\.\d+\.\d+\.\d+|0\.0\.0\.0|\[?::1\]?)$/.test(host);
      var isLanHost = isLoopback || /^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.)/.test(host);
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
          desc: "偵測到目前瀏覽器執行於被控端本機上。為防止畫面無限遞迴擷取導致螢幕卡死或異常，系統底層已禁止本機對自己發起遠端或本機串流。請使用手機、平板或其他電腦連線本機。",
          banner: "🚫 目前正在本機存取自身節點：底層已禁止自串流以防螢幕卡死（仍可調整 Sunshine 設定）。",
          back: "← 返回控制門戶",
          close: "關閉分頁",
        };
      } else if (rawLang.indexOf("zh") === 0) {
        I18N = {
          heading: "已禁止本机自串流",
          desc: "检测到当前浏览器运行在被控端本机上。为防止画面无限递归捕获导致屏幕卡死或异常，系统底层已禁止本机对自己发起远程或本地串流。请使用手机、平板或其他电脑连接本机。",
          banner: "🚫 当前正在本机访问自身节点：底层已禁止自串流以防屏幕卡死（仍可调整 Sunshine 设置）。",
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
          el.style.cssText =
            "position:fixed;inset:0;z-index:2147483647;background:#09111f;color:#e2e8f0;" +
            "display:flex;align-items:center;justify-content:center;padding:24px;box-sizing:border-box;" +
            "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','Microsoft YaHei',sans-serif;cursor:auto !important;";
          var box = document.createElement("div");
          box.style.cssText =
            "max-width:480px;width:100%;background:#111c32;border:1px solid #7f1d1d;border-radius:16px;" +
            "padding:28px 24px;text-align:center;box-shadow:0 20px 50px rgba(0,0,0,.5);";
          var ico = document.createElement("div");
          ico.style.cssText = "font-size:44px;margin-bottom:10px;";
          ico.textContent = "🚫";
          var h1 = document.createElement("h1");
          h1.style.cssText = "margin:0 0 12px;font-size:21px;color:#fca5a5;";
          h1.textContent = I18N.heading;
          var p = document.createElement("p");
          p.style.cssText = "margin:0 0 20px;font-size:14px;line-height:1.7;color:#cbd5e1;";
          p.textContent = I18N.desc;
          var btn = document.createElement("button");
          btn.type = "button";
          btn.style.cssText =
            "padding:10px 20px;border-radius:10px;border:0;background:#2563eb;color:#fff;" +
            "font-weight:600;font-size:14px;cursor:pointer;";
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

      var selfCheckPromise;
      if (isLoopback) {
        enforceSelfBlockNow();
        selfCheckPromise = Promise.resolve(true);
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
          desc: "为避免直接刷新页面或恢复标签页意外顶号，必须点击下方按钮发起一次新的串流申请；若已有其他设备正在串流，新申请将接管画面并断开旧连接。",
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
              var topDoc = window.top.document;
              if (topDoc.fullscreenElement && !document.fullscreenElement) {
                ev.preventDefault();
                ev.stopImmediatePropagation();
                if (typeof topDoc.exitFullscreen === "function") {
                  topDoc.exitFullscreen().catch(function () {});
                }
              }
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
          icon.textContent = "🎬";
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
                // Attach explicit claim & tab headers to WebRTC start so Hub binds without race
                var nextInit = init;
                try {
                  if (claimInfo.claimId || claimInfo.tabId) {
                    var hdrs = new Headers((init && init.headers) || (input && typeof input !== "string" && input.headers) || undefined);
                    if (claimInfo.claimId) hdrs.set("X-LP-Stream-Claim", claimInfo.claimId);
                    if (claimInfo.tabId) hdrs.set("X-LP-Stream-Tab", claimInfo.tabId);
                    nextInit = Object.assign({}, init || {}, { headers: hdrs });
                  }
                } catch (_he) {}
                return origFetch(input, nextInit);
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

        var closeStreamHostFrame = function () {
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
        };

        window.addEventListener("message", function (ev) {
          if (!ev || ev.origin !== location.origin) return;
          if (ev.data && ev.data.type === "lp-close-stream-frame") {
            closeStreamHostFrame();
          }
        });

        var openStreamInFullscreenHost = function (urlStr) {
          var resolved = "";
          try {
            resolved = new URL(urlStr, location.href).toString();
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
              cfg.bitrate = 8000;
            }
          } else {
            if (cfg.bitrate == null || cfg.bitrate === 10000) {
              cfg.bitrate = 20000;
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
    }
  } catch (_err) {}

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
            if (this.classList && this.classList.contains("video-stream") && wDesc.get.call(this) === Number(v)) {
              return;
            }
            wDesc.set.call(this, v);
          },
        });
        Object.defineProperty(HTMLCanvasElement.prototype, "height", {
          configurable: true,
          enumerable: hDesc.enumerable,
          get: function () { return hDesc.get.call(this); },
          set: function (v) {
            if (this.classList && this.classList.contains("video-stream") && hDesc.get.call(this) === Number(v)) {
              return;
            }
            hDesc.set.call(this, v);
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
