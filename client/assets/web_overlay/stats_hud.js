(function () {
  "use strict";
  if (window.__LP_STATS_HUD__) return;
  window.__LP_STATS_HUD__ = true;

  // 1. Intercept RTCPeerConnection before stream.js runs so we can read real WebRTC telemetry
  const pcs = new Set();
  window.__LP_RTCPCS__ = pcs;
  const OrigRTC = window.RTCPeerConnection;
  if (typeof OrigRTC === "function") {
    function WrappedRTC(...args) {
      const pc = new OrigRTC(...args);
      pcs.add(pc);
      pc.addEventListener("connectionstatechange", () => {
        if (pc.connectionState === "closed") pcs.delete(pc);
      });
      return pc;
    }
    WrappedRTC.prototype = OrigRTC.prototype;
    Object.setPrototypeOf(WrappedRTC, OrigRTC);
    window.RTCPeerConnection = WrappedRTC;
  }

  let T = null;

  // 1b. Bounded in-memory stream diagnostics ring buffer (zero secrets, fixed 120-event cap)
  const diagEvents = [];
  const DIAG_MAX = 120;
  let initialReconnects = 0;
  try {
    const r = JSON.parse(sessionStorage.getItem("lp_bg_resume_v1") || "null");
    if (r && r.ts && (Date.now() - r.ts) < 45000 && Number(r.tries) > 0) {
      initialReconnects = Number(r.tries);
    }
  } catch (_e) {}

  const diag = {
    idrResets: 0,
    reconnects: initialReconnects,
    wsCloses: 0,
    lastIdrAt: 0,
    lastVideoMsgAt: 0,
    recoveringIdr: false,
    record(type, data) {
      diagEvents.push({
        t: Math.round(performance.now()),
        type: String(type || "event"),
        data: data || {},
      });
      if (diagEvents.length > DIAG_MAX) diagEvents.shift();
    },
    snapshot() {
      return {
        idrResets: this.idrResets,
        reconnects: this.reconnects,
        wsCloses: this.wsCloses,
        recoveringIdr: this.recoveringIdr,
        events: diagEvents.slice(),
      };
    },
  };
  window.__LP_DIAG__ = diag;

  let idrPillEl = null;
  let idrHideTimer = null;
  function setRecoveringPill(active, labelTxt) {
    diag.recoveringIdr = Boolean(active);
    if (!active) {
      if (idrHideTimer) { clearTimeout(idrHideTimer); idrHideTimer = null; }
      if (idrPillEl) idrPillEl.classList.remove("visible");
      return;
    }
    if (!idrPillEl && document.body) {
      idrPillEl = document.createElement("div");
      idrPillEl.id = "lp-idr-pill";
      document.body.appendChild(idrPillEl);
    }
    if (idrPillEl) {
      if (labelTxt) idrPillEl.textContent = labelTxt;
      idrPillEl.classList.add("visible");
    }
    if (idrHideTimer) clearTimeout(idrHideTimer);
    idrHideTimer = setTimeout(() => {
      diag.recoveringIdr = false;
      if (idrPillEl) idrPillEl.classList.remove("visible");
    }, 1500);
  }

  // Passively observe moonlight-web WebCodecs pollRequestIdr() console.debug without altering behavior
  if (typeof console !== "undefined" && typeof console.debug === "function") {
    const origDebug = console.debug.bind(console);
    console.debug = function (...args) {
      try {
        if (args.length > 0 && typeof args[0] === "string" && args[0].includes("Requesting idr because of decode queue size")) {
          diag.idrResets += 1;
          diag.lastIdrAt = performance.now();
          diag.record("decoder_idr_reset", { count: diag.idrResets });
          setRecoveringPill(true, T ? T.recoveringFrame : "画面恢复中…");
        }
      } catch (_e) {}
      return origDebug(...args);
    };
  }

  // 1c. Intercept WebSocket before stream.js runs to measure real-time incoming bitrate on WSS 443 transport
  const wsMetrics = { rxBytes: 0, openCount: 0, msgCount: 0 };
  window.__LP_WS_METRICS__ = wsMetrics;
  const OrigWS = window.WebSocket;
  if (typeof OrigWS === "function") {
    try {
      window.WebSocket = new Proxy(OrigWS, {
        construct(target, args, newTarget) {
          const ws = Reflect.construct(target, args, newTarget);
          let countedOpen = false;
          const markOpen = () => {
            if (!countedOpen) {
              countedOpen = true;
              wsMetrics.openCount += 1;
            }
          };
          const markClose = (ev) => {
            const code = ev && typeof ev.code === "number" ? ev.code : 0;
            if (code === 4009) {
              window.__LP_KICKED__ = true;
              diag.record("stream_kicked", { via: "ws_4009" });
              if (typeof window.__LP_ON_KICKED__ === "function") {
                try { window.__LP_ON_KICKED__(); } catch (_ke) {}
              }
            }
            if (countedOpen) {
              countedOpen = false;
              wsMetrics.openCount = Math.max(0, wsMetrics.openCount - 1);
              diag.wsCloses += 1;
              diag.record("ws_close", { code });
            }
          };
          ws.addEventListener("open", markOpen);
          ws.addEventListener("close", markClose);
          ws.addEventListener("error", markClose);
          ws.addEventListener("message", (ev) => {
            markOpen();
            const d = ev.data;
            let sz = 0;
            if (d instanceof ArrayBuffer) {
              sz = d.byteLength;
              if (sz >= 2) {
                const hdr = new Uint8Array(d, 0, 2);
                if (hdr[0] === 1) {
                  const now = performance.now();
                  diag.lastVideoMsgAt = now;
                  if (diag.recoveringIdr && hdr[1] !== 0) {
                    const cost = diag.lastIdrAt > 0 ? Math.round(now - diag.lastIdrAt) : 0;
                    diag.record("idr_recovered", { ms: cost });
                    setRecoveringPill(false);
                  }
                }
              }
            } else if (ArrayBuffer.isView(d)) sz = d.byteLength;
            else if (typeof Blob !== "undefined" && d instanceof Blob) sz = d.size;
            else if (typeof d === "string") sz = d.length;
            if (sz > 0) {
              wsMetrics.rxBytes += sz;
              wsMetrics.msgCount += 1;
            }
          });
          return ws;
        },
      });
    } catch (_e) {}
  }

  // 1d. Single-window enforcement:
  //     - BroadcastChannel immediately closes older tabs in the same browser (0ms, works for WSS & WebRTC)
  //     - Per-tab sessionStorage tab_id + persistent device_id + server IP/gen check kicks cross-browser/cross-device
  //       old windows while allowing same-tab refresh / mode-switch seamlessly.
  (function initStreamLeaseLifecycle() {
    const m = location.pathname.match(/^\/n\/([^/]+)\//);
    if (!m) return;
    const nodeId = decodeURIComponent(m[1]);
    const leaseUrl = `/lp-api/nodes/${encodeURIComponent(nodeId)}/stream-lease`;
    const releaseUrl = `/lp-api/nodes/${encodeURIComponent(nodeId)}/stream-release`;

    const randId = () => (typeof crypto !== "undefined" && crypto.randomUUID)
      ? crypto.randomUUID()
      : (Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10));

    let tabId = "";
    let deviceId = "";
    try {
      tabId = sessionStorage.getItem("lp_stream_tab_id_v1") || "";
      if (!tabId) {
        tabId = randId();
        sessionStorage.setItem("lp_stream_tab_id_v1", tabId);
      }
      deviceId = localStorage.getItem("lp_stream_device_id_v1") || "";
      if (!deviceId) {
        deviceId = randId();
        localStorage.setItem("lp_stream_device_id_v1", deviceId);
      }
    } catch (_se) {
      tabId = randId();
      deviceId = tabId;
    }

    const triggerKicked = (via) => {
      if (window.__LP_KICKED__) return;
      window.__LP_KICKED__ = true;
      diag.record("stream_kicked", { via });
      if (typeof window.__LP_ON_KICKED__ === "function") {
        try { window.__LP_ON_KICKED__(); } catch (_ke) {}
      }
    };

    // Instant 0ms same-browser multi-window preemption via BroadcastChannel
    try {
      if (typeof BroadcastChannel !== "undefined") {
        const bc = new BroadcastChannel("lp_stream_tab_lock");
        bc.onmessage = (ev) => {
          const msg = ev && ev.data;
          if (msg && msg.type === "claim" && msg.tabId && msg.tabId !== tabId) {
            triggerKicked("same_browser_new_tab");
          }
        };
        bc.postMessage({ type: "claim", tabId, nodeId, ts: Date.now() });
      }
    } catch (_bce) {}

    let myGen = 0;
    const pollLease = () => {
      if (window.__LP_KICKED__) return;
      const pc = pickActivePC();
      if (!pc || pc.connectionState !== "connected") return;
      fetch(leaseUrl, {
        method: "POST",
        credentials: "same-origin",
        keepalive: true,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ gen: myGen, tab_id: tabId, device_id: deviceId }),
      })
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (!d || !d.ok) return;
          if (d.kicked) {
            triggerKicked("webrtc_lease");
          } else if (!myGen && d.gen) {
            myGen = Number(d.gen) || 0;
          }
        })
        .catch(() => {});
    };
    setInterval(pollLease, 5000);
    setTimeout(pollLease, 1500);
    const releaseNow = () => {
      try {
        if (navigator.sendBeacon) {
          navigator.sendBeacon(releaseUrl, new Blob(["1"], { type: "text/plain" }));
        } else {
          fetch(releaseUrl, { method: "POST", credentials: "same-origin", keepalive: true }).catch(() => {});
        }
      } catch (_e) {}
    };
    window.addEventListener("pagehide", releaseNow);
    window.addEventListener("beforeunload", releaseNow);
  })();

  // 2. 4-language labels matching LumiNoxe Hub cookie / browser locale
  function detectLang() {
    const m = document.cookie.match(/(?:^|;\s*)lp_lang=([^;]+)/);
    const raw = (m ? decodeURIComponent(m[1]) : (navigator.language || "en")).toLowerCase().replace("_", "-");
    if (raw.startsWith("zh-tw") || raw.startsWith("zh-hk") || raw.startsWith("zh-mo") || raw.includes("hant")) return "zh-TW";
    if (raw.startsWith("zh")) return "zh-CN";
    if (raw.startsWith("ja")) return "ja";
    return "en";
  }

  const I18N = {
    "zh-CN": {
      rtt: "延迟",
      fps: "帧数",
      bitrate: "码率",
      format: "格式",
      decode: "解码",
      jitter: "抖动",
      loss: "丢包",
      drop: "丢帧",
      route: "链路",
      p2p: "P2P 直连",
      turn: "TURN 中转",
      ws: "WSS 443 伪装",
      connecting: "连接中...",
      afkTag: "省流挂机中",
      idrReset: "重置",
      reconn: "重连",
      recoveringFrame: "画面恢复中…",
      nat: "NAT",
      natLocal: "本端",
      natHost: "被控",
      natOpen: "公网",
      natCone: "圆锥",
      natSym: "对称(NAT4)",
      natBlocked: "受限",
      natUnknown: "检测中",
    },
    "zh-TW": {
      rtt: "延遲",
      fps: "幀數",
      bitrate: "碼率",
      format: "格式",
      decode: "解碼",
      jitter: "抖動",
      loss: "掉包",
      drop: "掉幀",
      route: "連線",
      p2p: "P2P 直連",
      turn: "TURN 中繼",
      ws: "WSS 443 偽裝",
      connecting: "連線中...",
      afkTag: "省流掛機中",
      idrReset: "重置",
      reconn: "重連",
      recoveringFrame: "畫面恢復中…",
      nat: "NAT",
      natLocal: "本端",
      natHost: "被控",
      natOpen: "公網",
      natCone: "圓錐",
      natSym: "對稱(NAT4)",
      natBlocked: "受限",
      natUnknown: "檢測中",
    },
    en: {
      rtt: "Latency",
      fps: "FPS",
      bitrate: "Bitrate",
      format: "Format",
      decode: "Decode",
      jitter: "Jitter",
      loss: "Loss",
      drop: "Drop",
      route: "Route",
      p2p: "P2P Direct",
      turn: "TURN Relay",
      ws: "WSS 443 Stealth",
      connecting: "Connecting...",
      afkTag: "AFK Saver",
      idrReset: "Resets",
      reconn: "Reconn",
      recoveringFrame: "Recovering frame…",
      nat: "NAT",
      natLocal: "Local",
      natHost: "Host",
      natOpen: "Open",
      natCone: "Cone",
      natSym: "Sym(NAT4)",
      natBlocked: "Blocked",
      natUnknown: "...",
    },
    ja: {
      rtt: "遅延",
      fps: "フレーム",
      bitrate: "ビットレート",
      format: "形式",
      decode: "デコード",
      jitter: "ジッター",
      loss: "ロス",
      drop: "ドロップ",
      route: "経路",
      p2p: "P2P 直接",
      turn: "TURN 中継",
      ws: "WSS 443 偽装",
      connecting: "接続中...",
      afkTag: "省エネ待機中",
      idrReset: "リセット",
      reconn: "再接続",
      recoveringFrame: "映像を回復中…",
      nat: "NAT",
      natLocal: "端末",
      natHost: "ホスト",
      natOpen: "公開",
      natCone: "コーン",
      natSym: "対称(NAT4)",
      natBlocked: "制限",
      natUnknown: "検出中",
    },
  };
  T = I18N[detectLang()] || I18N.en;

  // 3. Inject sleek compact HUD styles & hide bloated native .video-stats
  const style = document.createElement("style");
  style.textContent = `
    .video-stats { display: none !important; }
    #lp-stats-hud {
      position: fixed;
      top: 10px;
      left: 12px;
      z-index: 99999;
      pointer-events: none;
      user-select: none;
      background: rgba(10, 18, 34, 0.78);
      backdrop-filter: blur(8px);
      -webkit-backdrop-filter: blur(8px);
      border: 1px solid rgba(148, 163, 184, 0.25);
      border-radius: 10px;
      padding: 8px 12px;
      color: #e2e8f0;
      font: 500 12px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", Consolas, monospace;
      box-shadow: 0 6px 20px rgba(0, 0, 0, 0.35);
      min-width: 196px;
      display: none;
    }
    #lp-stats-hud.visible { display: block; }
    #lp-stats-hud .lp-row {
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      gap: 14px;
    }
    #lp-stats-hud .lp-k { color: #94a3b8; font-size: 11px; }
    #lp-stats-hud .lp-v { font-weight: 700; font-variant-numeric: tabular-nums; color: #f8fafc; }
    #lp-stats-hud .lp-good { color: #4ade80; }
    #lp-stats-hud .lp-warn { color: #fbbf24; }
    #lp-stats-hud .lp-bad  { color: #f87171; }
    #lp-stats-hud .lp-sub  { color: #cbd5e1; font-weight: 500; font-size: 11px; }
    #lp-stats-hud .lp-afk  {
      margin-top: 4px;
      padding-top: 4px;
      border-top: 1px solid rgba(148, 163, 184, 0.18);
      color: #fde68a;
      font-size: 11px;
      font-weight: 700;
      text-align: center;
    }
    #lp-idr-pill {
      position: fixed;
      top: 12px;
      right: 14px;
      z-index: 99998;
      pointer-events: none;
      user-select: none;
      background: rgba(15, 23, 42, 0.82);
      border: 1px solid rgba(251, 191, 36, 0.35);
      border-radius: 999px;
      padding: 4px 11px;
      color: #fde68a;
      font: 600 11px/1.3 -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
      opacity: 0;
      transition: opacity 0.16s ease;
    }
    #lp-idr-pill.visible { opacity: 1; }
  `;
  (document.head || document.documentElement).appendChild(style);

  let hud = null;
  let prev = null;
  let prevWs = null;
  let prevVid = null;
  let timer = null;
  let lastPingMs = null;
  let lastPingAt = 0;
  let pingInFlight = false;
  let natStarted = false;
  let localNatType = "unknown";
  let hostNatType = "unknown";

  function labelNat(kind) {
    if (kind === "open") return T.natOpen;
    if (kind === "cone") return T.natCone;
    if (kind === "symmetric") return T.natSym;
    if (kind === "blocked") return T.natBlocked;
    return T.natUnknown;
  }

  function startNatDetectionOnce() {
    if (natStarted) return;
    natStarted = true;
    // 1. Fetch controlled PC's NAT type from Hub (skipped on direct local LAN URL)
    const m = location.pathname.match(/^\/n\/([^/]+)\//);
    const isLan = /^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.|127\.|localhost$)/i.test(location.hostname || "");
    if (m && !isLan) {
      fetch(`/lp-api/nodes/${encodeURIComponent(decodeURIComponent(m[1]))}/lan-info`, {
        credentials: "same-origin",
        cache: "no-store",
      })
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (d && d.ok && d.host_nat) hostNatType = String(d.host_nat);
        })
        .catch(() => {});
    } else if (isLan) {
      hostNatType = "open";
    }
    // 2. Probe controlling browser's NAT type via dual-STUN srflx port comparison
    try {
      const RTC = OrigRTC || window.RTCPeerConnection;
      if (typeof RTC !== "function") return;
      const pc = new RTC({
        iceServers: [
          { urls: "stun:stun.miwifi.com:3478" },
          { urls: "stun:stun.qq.com:3478" },
          { urls: "stun:stun.cloudflare.com:3478" },
        ],
      });
      pc.createDataChannel("nat");
      const srflxPairs = new Set();
      const srflxPorts = new Set();
      let hostPublic = false;
      let finished = false;
      const finish = () => {
        if (finished) return;
        finished = true;
        try { pc.close(); } catch (_e) {}
        if (hostPublic) localNatType = "open";
        else if (srflxPorts.size > 1) localNatType = "symmetric";
        else if (srflxPairs.size >= 1) localNatType = "cone";
        else localNatType = "blocked";
      };
      pc.onicecandidate = (ev) => {
        if (!ev || !ev.candidate || !ev.candidate.candidate) {
          finish();
          return;
        }
        const cand = ev.candidate.candidate;
        const ms = cand.match(/\b(\d{1,3}(?:\.\d{1,3}){3})\s+(\d+)\s+typ\s+(srflx|host)\b/);
        if (!ms) return;
        const ip = ms[1], port = ms[2], typ = ms[3];
        if (typ === "srflx") {
          srflxPairs.add(`${ip}:${port}`);
          srflxPorts.add(port);
          if (srflxPorts.size > 1) finish();
        } else if (typ === "host") {
          if (!/^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.|127\.|169\.254\.)/.test(ip)) {
            hostPublic = true;
          }
        }
      };
      pc.createOffer().then((o) => pc.setLocalDescription(o)).catch(finish);
      setTimeout(finish, 2200);
    } catch (_ne) {}
  }

  function ensureHud() {
    if (hud) return hud;
    hud = document.createElement("div");
    hud.id = "lp-stats-hud";
    (document.body || document.documentElement).appendChild(hud);
    return hud;
  }

  function cleanCodec(mime) {
    if (!mime) return "";
    const raw = String(mime).replace(/^video\//i, "").toUpperCase();
    if (raw === "H265" || raw === "HEVC") return "HEVC";
    if (raw === "H264" || raw === "AVC") return "H.264";
    if (raw === "AV1" || raw === "AV01") return "AV1";
    return raw;
  }

  function rttClass(ms) {
    if (ms == null) return "";
    if (ms <= 30) return "lp-good";
    if (ms <= 75) return "lp-warn";
    return "lp-bad";
  }

  function pickActivePC() {
    let fallback = null;
    for (const pc of pcs) {
      if (pc.connectionState === "connected") return pc;
      if (pc.connectionState !== "closed") fallback = pc;
    }
    return fallback;
  }

  function parseNativeFallback(nativeEl) {
    const out = { codec: "", fps: null, width: null, height: null, rtt: null, framesDecoded: null };
    if (!nativeEl) return out;
    const txt = nativeEl.innerText || "";
    const mc = txt.match(/codec[:\s]+([A-Za-z0-9._-]+)/i);
    if (mc) out.codec = cleanCodec(mc[1]);
    const mr = txt.match(/(\d{3,4})\s*[x×]\s*(\d{3,4})/);
    if (mr) {
      out.width = Number(mr[1]);
      out.height = Number(mr[2]);
    } else {
      const mw = txt.match(/width[:\s]+(\d{3,4})/i);
      const mh = txt.match(/height[:\s]+(\d{3,4})/i);
      if (mw && mh) {
        out.width = Number(mw[1]);
        out.height = Number(mh[1]);
      }
    }
    const mf = txt.match(/(?:^|\s)fps[:\s]+([\d.]+)/i);
    if (mf) out.fps = Number(mf[1]);
    const mfd = txt.match(/framesDecoded[:\s]+(\d+)/i);
    if (mfd) out.framesDecoded = Number(mfd[1]);
    return out;
  }

  function probeWsRtt() {
    const now = performance.now();
    if (pingInFlight || (now - lastPingAt) < 2000) return;
    pingInFlight = true;
    const t0 = performance.now();
    fetch("/lp-api/health", { cache: "no-store" })
      .then((r) => {
        if (r && r.ok) {
          lastPingMs = Math.max(0.5, performance.now() - t0);
          lastPingAt = performance.now();
        }
      })
      .catch(() => {})
      .finally(() => {
        pingInFlight = false;
      });
  }

  function formatBitrate(mbps) {
    if (mbps == null || !Number.isFinite(mbps)) return "--";
    if (mbps < 1.0 && mbps > 0) return `${Math.round(mbps * 1000)} Kbps`;
    return `${mbps.toFixed(1)} Mbps`;
  }

  function renderHud(m) {
    const el = ensureHud();
    const rttTxt = m.rttMs != null ? `${m.rttMs.toFixed(1)} ms` : T.connecting;
    const fpsTxt = m.fps != null ? `${Math.round(m.fps)} fps` : "--";
    const bitTxt = formatBitrate(m.mbps);
    const fmtParts = [];
    if (m.codec) fmtParts.push(m.codec);
    if (m.width && m.height) fmtParts.push(`${m.width}×${m.height}`);
    const fmtTxt = fmtParts.length ? fmtParts.join(" · ") : "--";

    const extra = [];
    if (m.decodeMs != null) extra.push(`${T.decode} ${m.decodeMs.toFixed(1)}ms`);
    if (m.jitterMs != null) extra.push(`${T.jitter} ${m.jitterMs.toFixed(1)}ms`);

    const health = [];
    if (m.lossPct != null) health.push(`${T.loss} ${m.lossPct.toFixed(1)}%`);
    if (m.dropped > 0) health.push(`${T.drop} ${m.dropped}`);

    const routeCls = m.routeKind === "p2p" ? "lp-good" : (m.routeKind === "ws" ? "lp-good" : (m.routeKind === "turn" ? "lp-warn" : "lp-sub"));
    const routeTxt = m.routeKind === "p2p" ? T.p2p : (m.routeKind === "turn" ? T.turn : (m.routeKind === "ws" ? T.ws : "--"));

    let html =
      `<div class="lp-row"><span class="lp-k">${T.rtt}</span><span class="lp-v ${rttClass(m.rttMs)}">${rttTxt}</span></div>` +
      `<div class="lp-row"><span class="lp-k">${T.fps}</span><span class="lp-v">${fpsTxt}</span></div>` +
      `<div class="lp-row"><span class="lp-k">${T.bitrate}</span><span class="lp-v">${bitTxt}</span></div>` +
      `<div class="lp-row"><span class="lp-k">${T.format}</span><span class="lp-v">${fmtTxt}</span></div>` +
      `<div class="lp-row"><span class="lp-k">${T.route}</span><span class="lp-v ${routeCls}">${routeTxt}</span></div>`;
    const bothSym = localNatType === "symmetric" && hostNatType === "symmetric";
    const anyBlocked = localNatType === "blocked" || hostNatType === "blocked";
    const natCls = (bothSym || anyBlocked) ? "lp-warn" : ((localNatType === "cone" || localNatType === "open" || hostNatType === "cone" || hostNatType === "open") ? "lp-good" : "lp-sub");
    html += `<div class="lp-row"><span class="lp-k">${T.nat}</span><span class="lp-sub ${natCls}">${T.natLocal} ${labelNat(localNatType)} / ${T.natHost} ${labelNat(hostNatType)}</span></div>`;
    if (extra.length) {
      html += `<div class="lp-row"><span class="lp-k"></span><span class="lp-sub">${extra.join(" · ")}</span></div>`;
    }
    if (health.length) {
      const hCls = (m.lossPct && m.lossPct >= 1) || m.dropped > 0 ? "lp-warn" : "lp-sub";
      html += `<div class="lp-row"><span class="lp-k"></span><span class="${hCls}">${health.join(" · ")}</span></div>`;
    }
    if (diag.idrResets > 0 || diag.reconnects > 0) {
      const dParts = [];
      if (diag.idrResets > 0) dParts.push(`${T.idrReset} ${diag.idrResets}`);
      if (diag.reconnects > 0) dParts.push(`${T.reconn} ${diag.reconnects}`);
      html += `<div class="lp-row"><span class="lp-k"></span><span class="lp-sub">${dParts.join(" · ")}</span></div>`;
    }
    const afk = window.__LP_AFK_STATE__;
    if (afk && afk.active) {
      html += `<div class="lp-afk">🌙 ${T.afkTag}${afk.kbps ? ` (${afk.kbps} Kbps)` : ""}</div>`;
    }
    el.innerHTML = html;
  }

  async function sampleOnce(nativeEl) {
    startNatDetectionOnce();
    const nowWall = performance.now();
    const m = {
      rttMs: null,
      fps: null,
      mbps: null,
      codec: "",
      width: null,
      height: null,
      decodeMs: null,
      jitterMs: null,
      lossPct: null,
      dropped: 0,
      routeKind: "",
    };

    const pc = pickActivePC();
    if (pc && typeof pc.getStats === "function") {
      try {
        const report = await pc.getStats();
        let inboundVideo = null;
        let selectedPair = null;
        let transportStat = null;
        const codecs = new Map();
        const localCands = new Map();
        const remoteCands = new Map();

        report.forEach((s) => {
          if (s.type === "codec") codecs.set(s.id, s);
          else if (s.type === "local-candidate") localCands.set(s.id, s);
          else if (s.type === "remote-candidate") remoteCands.set(s.id, s);
          else if (s.type === "transport") transportStat = s;
          else if (s.type === "inbound-rtp" && (s.kind === "video" || s.mediaType === "video")) inboundVideo = s;
          else if (s.type === "candidate-pair") {
            if (s.nominated || s.state === "succeeded") {
              if (!selectedPair || s.nominated) selectedPair = s;
            }
          }
        });

        if (selectedPair) {
          if (typeof selectedPair.currentRoundTripTime === "number") {
            m.rttMs = selectedPair.currentRoundTripTime * 1000;
          }
          const lc = localCands.get(selectedPair.localCandidateId);
          const rc = remoteCands.get(selectedPair.remoteCandidateId);
          if ((lc && lc.candidateType === "relay") || (rc && rc.candidateType === "relay")) {
            m.routeKind = "turn";
          } else if (lc || rc) {
            m.routeKind = "p2p";
          }
        }

        const totalRxBytes = Number(
          (inboundVideo && inboundVideo.bytesReceived) ||
          (transportStat && transportStat.bytesReceived) ||
          (selectedPair && selectedPair.bytesReceived) ||
          0
        );

        if (inboundVideo || totalRxBytes > 0) {
          const now = (inboundVideo && inboundVideo.timestamp) || nowWall;
          const frames = Number((inboundVideo && inboundVideo.framesDecoded) || 0);
          const decTime = Number((inboundVideo && inboundVideo.totalDecodeTime) || 0);
          const pktsRecv = Number((inboundVideo && inboundVideo.packetsReceived) || 0);
          const pktsLost = Number((inboundVideo && inboundVideo.packetsLost) || 0);
          const dropped = Number((inboundVideo && inboundVideo.framesDropped) || 0);

          if (inboundVideo) {
            if (inboundVideo.frameWidth) m.width = inboundVideo.frameWidth;
            if (inboundVideo.frameHeight) m.height = inboundVideo.frameHeight;
            if (typeof inboundVideo.framesPerSecond === "number") m.fps = inboundVideo.framesPerSecond;
            if (typeof inboundVideo.jitter === "number") m.jitterMs = inboundVideo.jitter * 1000;
            if (inboundVideo.codecId && codecs.has(inboundVideo.codecId)) {
              m.codec = cleanCodec(codecs.get(inboundVideo.codecId).mimeType);
            }
          }

          if (prev && nowWall > prev.wallTs) {
            const dtSec = (now > prev.ts && (now - prev.ts) > 50) ? ((now - prev.ts) / 1000) : ((nowWall - prev.wallTs) / 1000);
            if (dtSec > 0) {
              const dBytes = Math.max(0, totalRxBytes - prev.bytes);
              if (totalRxBytes > 0) m.mbps = (dBytes * 8) / (dtSec * 1e6);

              const dFrames = Math.max(0, frames - prev.frames);
              if (m.fps == null && dFrames > 0) m.fps = dFrames / dtSec;
              if (dFrames > 0 && decTime >= prev.decTime) {
                m.decodeMs = ((decTime - prev.decTime) / dFrames) * 1000;
              }
              if (inboundVideo) {
                const dRecv = Math.max(0, pktsRecv - prev.pktsRecv);
                const dLost = Math.max(0, pktsLost - prev.pktsLost);
                const tot = dRecv + dLost;
                m.lossPct = tot > 0 ? (dLost / tot) * 100 : 0;
                m.dropped = Math.max(0, dropped - prev.dropped);
              }
            }
          }
          prev = { ts: now, wallTs: nowWall, bytes: totalRxBytes, frames, decTime, pktsRecv, pktsLost, dropped };
        }
      } catch (_e) {}
    }

    // Real-time WebSocket byte-rate meter (fixes missing bitrate on WSS 443 camouflage transport!)
    if (prevWs && nowWall > prevWs.ts) {
      const dtSec = (nowWall - prevWs.ts) / 1000;
      const dWsBytes = Math.max(0, wsMetrics.rxBytes - prevWs.bytes);
      if (m.mbps == null && dtSec > 0 && (wsMetrics.rxBytes > 0 || wsMetrics.openCount > 0)) {
        m.mbps = (dWsBytes * 8) / (dtSec * 1e6);
      }
    }
    prevWs = { ts: nowWall, bytes: wsMetrics.rxBytes };

    // Fallback metadata from moonlight-web native stats (e.g. WebSocket transport)
    const fb = parseNativeFallback(nativeEl);
    if (!m.codec && fb.codec) m.codec = fb.codec;
    if (!m.width && fb.width) { m.width = fb.width; m.height = fb.height; }
    if (m.fps == null && fb.fps != null) m.fps = fb.fps;
    if (!m.routeKind && (!pc || wsMetrics.openCount > 0)) m.routeKind = "ws";

    // Fallback video resolution & FPS from <video> playback quality / native framesDecoded delta
    const v = document.querySelector("video");
    if (!m.width && v && v.videoWidth && v.videoHeight) {
      m.width = v.videoWidth;
      m.height = v.videoHeight;
    }
    let curFrames = fb.framesDecoded;
    if (curFrames == null && v && typeof v.getVideoPlaybackQuality === "function") {
      try { curFrames = v.getVideoPlaybackQuality().totalVideoFrames; } catch (_e) {}
    }
    if (curFrames != null) {
      if (m.fps == null && prevVid && nowWall > prevVid.ts) {
        const dtSec = (nowWall - prevVid.ts) / 1000;
        const df = Math.max(0, curFrames - prevVid.frames);
        if (dtSec > 0 && df > 0) m.fps = df / dtSec;
      }
      prevVid = { ts: nowWall, frames: curFrames };
    }

    // Probe lightweight RTT over HTTPS/443 when running in WebSocket mode (no WebRTC RTT available)
    if (m.rttMs == null && m.routeKind === "ws") {
      probeWsRtt();
      if (lastPingMs != null) m.rttMs = lastPingMs;
    }

    renderHud(m);
  }

  function syncVisibility(nativeEl) {
    const show = Boolean(nativeEl && !nativeEl.hidden);
    const el = ensureHud();
    if (show) {
      el.classList.add("visible");
      if (!timer) {
        sampleOnce(nativeEl);
        timer = setInterval(() => sampleOnce(nativeEl), 1000);
      }
    } else {
      el.classList.remove("visible");
      if (timer) {
        clearInterval(timer);
        timer = null;
      }
      prev = null;
      prevWs = null;
      prevVid = null;
    }
  }

  function watchNativeStats() {
    let attached = null;
    const attach = (el) => {
      if (!el || attached === el) return;
      attached = el;
      const attrObs = new MutationObserver(() => syncVisibility(el));
      attrObs.observe(el, { attributes: true, attributeFilter: ["hidden"] });
      syncVisibility(el);
    };

    const existing = document.querySelector(".video-stats");
    if (existing) attach(existing);

    const bodyObs = new MutationObserver(() => {
      const el = document.querySelector(".video-stats");
      if (el) attach(el);
    });
    if (document.body) {
      bodyObs.observe(document.body, { childList: true, subtree: true });
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", watchNativeStats);
  } else {
    watchNativeStats();
  }
})();
