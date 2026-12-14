(function () {
  "use strict";
  // 1. LumiNoxe Anti-QoS & Smooth WSS Default Bootstrap (Strategy #3 + #5)
  // Runs BEFORE moonlight-web's index.js / stream.js reads localStorage.mlSettings.
  var FLAG_V1 = "lp_qos_defaults_v1";
  var FLAG_V2 = "lp_qos_defaults_v2";
  var FLAG_V3 = "lp_qos_defaults_v3";
  var FLAG_V4 = "lp_qos_defaults_v4";
  var SETTINGS_KEY = "mlSettings";
  try {
    if (typeof localStorage !== "undefined") {
      var hasV1 = localStorage.getItem(FLAG_V1) === "1";
      var hasV2 = localStorage.getItem(FLAG_V2) === "1";
      var hasV3 = localStorage.getItem(FLAG_V3) === "1";
      var hasV4 = localStorage.getItem(FLAG_V4) === "1";
      if (!hasV1 || !hasV2 || !hasV3 || !hasV4) {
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
          // Default mobile/touch devices to enter fullscreen automatically on stream start
          var isMobile = /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent || "") ||
            (typeof navigator.maxTouchPoints === "number" && navigator.maxTouchPoints > 1 && window.innerWidth <= 1024);
          if (isMobile && (cfg.enterFullscreenOnStreamStart == null || cfg.enterFullscreenOnStreamStart === false)) {
            cfg.enterFullscreenOnStreamStart = true;
          }
          localStorage.setItem(FLAG_V4, "1");
        }
        localStorage.setItem(SETTINGS_KEY, JSON.stringify(cfg));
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

  // 3. Host Right-Click Context Menu: "本地串流" (Open local LAN 192.168.x.x:port URL in a new tab)
  try {
    var pathMatch = location.pathname.match(/^\/n\/([^/]+)\/?(?:index\.html)?$/);
    var isAlreadyLan = /^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.|127\.|localhost$)/i.test(location.hostname || "");
    if (pathMatch && !isAlreadyLan) {
      var nodeId = decodeURIComponent(pathMatch[1]);
      var rawLang = (document.cookie.match(/(?:^|;\s*)lp_lang=([^;]+)/) || [null, navigator.language || "en"])[1] || "en";
      rawLang = decodeURIComponent(rawLang).toLowerCase().replace("_", "-");
      var localLabel = "Local Stream";
      var noLanTip = "LAN IP not reported yet. Please update and restart the PC client.";
      if (rawLang.indexOf("zh-tw") === 0 || rawLang.indexOf("zh-hk") === 0 || rawLang.indexOf("hant") !== -1) {
        localLabel = "本地串流";
        noLanTip = "尚未取得被控端區域網路 IP，請更新並重啟電腦端 LumiNoxe 用戶端。";
      } else if (rawLang.indexOf("zh") === 0) {
        localLabel = "本地串流";
        noLanTip = "尚未获取到被控端局域网 IP，请更新并重启电脑端 LumiNoxe 客户端。";
      } else if (rawLang.indexOf("ja") === 0) {
        localLabel = "ローカル配信";
        noLanTip = "LAN IPが未取得です。PC版クライアントを更新して再起動してください。";
      }

      var cachedLanUrl = "";
      var cachedLanIp = "";
      var serverSameLan = false;
      var viewerLanIps = [];
      var pingState = "pending"; // "pending" | "ok" | "mixed_blocked" | "unreachable"
      var inSameLan = false;

      var same24 = function (a, b) {
        if (!a || !b) return false;
        var pa = String(a).split(".");
        var pb = String(b).split(".");
        return pa.length === 4 && pb.length === 4 && pa[0] === pb[0] && pa[1] === pb[1] && pa[2] === pb[2];
      };
      var recomputeSameLan = function () {
        // Gate 1: Server MUST confirm same router/public IP (never falsely match two different 192.168.1.x LANs!)
        if (!serverSameLan || !cachedLanUrl || !cachedLanIp) {
          inSameLan = false;
          return;
        }
        // Gate 2: If browser exposes local private IPv4, /24 subnet MUST ALSO match
        if (viewerLanIps.length > 0 && !viewerLanIps.some(function (vip) { return same24(vip, cachedLanIp); })) {
          inSameLan = false;
          return;
        }
        // Gate 3: Reachability ping must not have failed
        inSameLan = (pingState === "ok" || pingState === "mixed_blocked");
      };
      var runLanPing = function (url) {
        if (!url) return;
        var t0 = performance.now();
        var ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
        var tid = ctrl ? setTimeout(function () { ctrl.abort(); }, 900) : null;
        fetch(url, { mode: "no-cors", cache: "no-store", signal: ctrl ? ctrl.signal : undefined })
          .then(function () {
            if (tid) clearTimeout(tid);
            pingState = "ok";
            recomputeSameLan();
          })
          .catch(function () {
            if (tid) clearTimeout(tid);
            var dt = performance.now() - t0;
            pingState = (location.protocol === "https:" && dt < 40) ? "mixed_blocked" : "unreachable";
            recomputeSameLan();
          });
      };

      // Probe controlling device's local private IPv4 (if exposed by browser) for /24 subnet check
      try {
        var RTC = window.RTCPeerConnection || window.webkitRTCPeerConnection;
        if (RTC) {
          var probePc = new RTC({ iceServers: [] });
          probePc.createDataChannel("lan");
          probePc.onicecandidate = function (ev) {
            if (!ev || !ev.candidate || !ev.candidate.candidate) {
              recomputeSameLan();
              try { probePc.close(); } catch (_ce) {}
              return;
            }
            var m = ev.candidate.candidate.match(/\b((?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3})\b/);
            if (m && viewerLanIps.indexOf(m[1]) === -1) {
              viewerLanIps.push(m[1]);
              recomputeSameLan();
            }
          };
          probePc.createOffer().then(function (o) { return probePc.setLocalDescription(o); }).catch(function () {});
          setTimeout(function () { recomputeSameLan(); try { probePc.close(); } catch (_ce2) {} }, 400);
        }
      } catch (_pe) {}

      var fetchLanInfo = function () {
        return fetch("/lp-api/nodes/" + encodeURIComponent(nodeId) + "/lan-info", {
          credentials: "same-origin",
          cache: "no-store",
        })
          .then(function (r) { return r.ok ? r.json() : null; })
          .then(function (d) {
            if (d && d.ok) {
              if (d.lan_url) cachedLanUrl = d.lan_url;
              if (d.lan_ip) cachedLanIp = d.lan_ip;
              serverSameLan = Boolean(d.same_lan_subnet || d.same_public_ip);
              if (serverSameLan && cachedLanUrl && pingState === "pending") {
                runLanPing(cachedLanUrl);
              }
              recomputeSameLan();
            }
            return cachedLanUrl;
          })
          .catch(function () { return cachedLanUrl; });
      };
      fetchLanInfo();

      // Auto-redirect to local LAN streaming URL when clicking a host/app card in the same LAN subnet
      document.addEventListener("click", function (ev) {
        if (!inSameLan || !cachedLanUrl) return;
        var tgt = ev.target;
        if (!tgt || typeof tgt.closest !== "function") return;
        if (tgt.closest("#context-menu") || tgt.closest("button") || tgt.closest("input") || tgt.closest("select")) return;
        var card = tgt.closest(".host-element, .app-element, .host-box, .app-box");
        if (card) {
          ev.preventDefault();
          ev.stopPropagation();
          window.open(cachedLanUrl, "_blank", "noopener");
        }
      }, true);

      var injectMenuItem = function (cm) {
        if (!cm || cm.classList.contains("context-menu-disabled")) return;
        var list = cm.querySelector(".context-menu-list");
        if (!list || list.querySelector("[data-lp-local-stream='1']")) return;
        var items = list.querySelectorAll(".context-menu-element");
        if (items.length < 2) return;

        var li = document.createElement("li");
        li.setAttribute("data-lp-local-stream", "1");
        var p = document.createElement("p");
        p.className = "context-menu-element";
        p.style.color = "#4ade80";
        p.style.fontWeight = "600";
        p.textContent = localLabel;
        if (cachedLanUrl) p.title = cachedLanUrl;

        var openLocal = function (ev) {
          ev.preventDefault();
          ev.stopPropagation();
          cm.classList.add("context-menu-disabled");
          if (cachedLanUrl) {
            window.open(cachedLanUrl, "_blank", "noopener");
            return;
          }
          fetchLanInfo().then(function (url) {
            if (url) {
              window.open(url, "_blank", "noopener");
            } else {
              window.alert(noLanTip);
            }
          });
        };
        p.addEventListener("click", openLocal);
        p.addEventListener("contextmenu", openLocal, { passive: false });
        li.appendChild(p);

        // Insert right after the 2nd item ("打开" / "Open") if present, else append
        if (list.children.length >= 2) {
          list.insertBefore(li, list.children[2] || null);
        } else {
          list.appendChild(li);
        }
      };

      var startObserver = function () {
        var cm = document.getElementById("context-menu");
        if (cm) {
          var mo = new MutationObserver(function () { injectMenuItem(cm); });
          mo.observe(cm, { attributes: true, childList: true, subtree: true });
          injectMenuItem(cm);
          return true;
        }
        return false;
      };

      if (!startObserver()) {
        document.addEventListener("DOMContentLoaded", function () {
          if (!startObserver() && document.body) {
            var bodyMo = new MutationObserver(function () {
              if (startObserver()) bodyMo.disconnect();
            });
            bodyMo.observe(document.body, { childList: true, subtree: true });
          }
        });
      }
    }
  } catch (_e3) {}
})();
