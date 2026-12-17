(function () {
  "use strict";
  if (window.__LP_STATS_HUD__) return;
  window.__LP_STATS_HUD__ = true;

  // 1. Intercept RTCPeerConnection before stream.js runs so we can read real WebRTC telemetry
  //    and detect P2P <-> TURN candidate-pair switches in real time even when HUD is hidden!
  const pcs = new Set();
  window.__LP_RTCPCS__ = pcs;
  let onRtcTransportChanged = null;
  // On remote WAN links, give WebRTC a 1-frame (16ms) playout cushion to absorb 3-8ms natural
  // internet jitter without missing VSync / dropping frames; keep 0ms on ultra-low-jitter LAN.
  const TARGET_PLAYOUT_DELAY_HINT = /^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.|127\.|localhost$)/i.test(location.hostname || "")
    ? 0
    : 0.016;
  const applyLowLatencyPlayout = (pc) => {
    try {
      if (!pc || typeof pc.getReceivers !== "function") return;
      for (const r of pc.getReceivers()) {
        if (!r || !r.track || r.track.kind !== "video") continue;
        if ("playoutDelayHint" in r && r.playoutDelayHint !== TARGET_PLAYOUT_DELAY_HINT) {
          try { r.playoutDelayHint = TARGET_PLAYOUT_DELAY_HINT; } catch (_e) {}
        }
      }
    } catch (_e) {}
  };
  const attachIceTransportWatch = (pc) => {
    try {
      applyLowLatencyPlayout(pc);
      const bindIce = (iceTr) => {
        if (!iceTr || iceTr.__lpIceWatched) return;
        iceTr.__lpIceWatched = true;
        if (typeof iceTr.addEventListener === "function") {
          iceTr.addEventListener("selectedcandidatepairchange", () => {
            if (typeof onRtcTransportChanged === "function") onRtcTransportChanged();
          });
          iceTr.addEventListener("statechange", () => {
            if (typeof onRtcTransportChanged === "function") onRtcTransportChanged();
          });
        }
      };
      if (typeof pc.getReceivers === "function") {
        for (const r of pc.getReceivers()) {
          if (r && r.transport && r.transport.iceTransport) bindIce(r.transport.iceTransport);
        }
      }
      if (pc.sctp && pc.sctp.transport && pc.sctp.transport.iceTransport) {
        bindIce(pc.sctp.transport.iceTransport);
      }
    } catch (_e) {}
  };
  const OrigRTC = window.RTCPeerConnection;
  if (typeof OrigRTC === "function") {
    function WrappedRTC(...args) {
      const pc = new OrigRTC(...args);
      pcs.add(pc);
      pc.addEventListener("connectionstatechange", () => {
        attachIceTransportWatch(pc);
        if (window.__LP_ICE_DIAG__ && typeof window.__LP_ICE_DIAG__.onIceStateChange === "function") {
          window.__LP_ICE_DIAG__.onIceStateChange(pc.connectionState);
        }
        if (pc.connectionState === "closed") pcs.delete(pc);
        else if (typeof onRtcTransportChanged === "function") onRtcTransportChanged();
      });
      pc.addEventListener("iceconnectionstatechange", () => {
        attachIceTransportWatch(pc);
        if (window.__LP_ICE_DIAG__ && typeof window.__LP_ICE_DIAG__.onIceStateChange === "function") {
          window.__LP_ICE_DIAG__.onIceStateChange(pc.iceConnectionState);
        }
        if (typeof onRtcTransportChanged === "function") onRtcTransportChanged();
      });
      pc.addEventListener("track", (ev) => {
        try {
          if (ev && ev.receiver && ev.track && ev.track.kind === "video") {
            if ("playoutDelayHint" in ev.receiver) ev.receiver.playoutDelayHint = TARGET_PLAYOUT_DELAY_HINT;
          }
        } catch (_e) {}
        attachIceTransportWatch(pc);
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

  let detectedStreamTransport = "";
  let triggerLeaseNow = null;

  const trafficStats = {
    serverTurnBytes: 0,
    serverWssBytes: 0,
    serverConfirmedWssBytes: 0,
    localHelperBytes: 0,
    localDirectBytes: 0,
    serverRelayMbps: 0,
    localTotalMbps: 0,
    localHelperMbps: 0,
    p2pDirectMbps: 0,
    quotaCounted: false,
    lastPcObj: null,
    lastPcBytes: 0,
    lastPcTs: 0,
    lastWsBytes: 0,
    lastWsTs: 0,
  };

  function formatBytesCompact(bytes) {
    const b = Math.max(0, Number(bytes) || 0);
    if (b < 1024) return `${Math.round(b)}B`;
    if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)}KB`;
    if (b < 1024 * 1024 * 1024) return `${(b / (1024 * 1024)).toFixed(1)}MB`;
    return `${(b / (1024 * 1024 * 1024)).toFixed(2)}GB`;
  }

  function isHelperCandidateMatch(routeKind, routeDetail, remoteAddr, remotePort) {
    const hp = window.__LP_HELPER_PUNCH__;
    if (!hp || routeKind !== "p2p") return false;
    if (hp.helperLanIp && remoteAddr) {
      if (String(remoteAddr) === String(hp.helperLanIp)) return true;
      if (hp.helperLanPort && Number(remotePort) === Number(hp.helperLanPort)) return true;
    }
    return Boolean(!remoteAddr && (routeDetail === "host" || routeDetail === "v4"));
  }

  function getTrafficSnapshot() {
    const effServerWss = Math.max(trafficStats.serverWssBytes, trafficStats.serverConfirmedWssBytes);
    const serverTotal = trafficStats.serverTurnBytes + effServerWss;
    const localTotal = trafficStats.localHelperBytes + trafficStats.localDirectBytes;
    const grandTotal = serverTotal + localTotal;
    const serverPct = grandTotal > 0 ? Math.min(100, Math.max(0, (serverTotal / grandTotal) * 100)) : 0;
    return {
      serverTurnBytes: trafficStats.serverTurnBytes,
      serverWssBytes: effServerWss,
      serverConfirmedWssBytes: trafficStats.serverConfirmedWssBytes,
      serverTotalBytes: serverTotal,
      localHelperBytes: trafficStats.localHelperBytes,
      localDirectBytes: trafficStats.localDirectBytes,
      localTotalBytes: localTotal,
      grandTotalBytes: grandTotal,
      serverPct,
      localPct: grandTotal > 0 ? Math.max(0, 100 - serverPct) : 0,
      serverRelayMbps: trafficStats.serverRelayMbps,
      localTotalMbps: trafficStats.localTotalMbps,
      localHelperMbps: trafficStats.localHelperMbps,
      p2pDirectMbps: trafficStats.p2pDirectMbps,
      quotaCounted: trafficStats.quotaCounted,
    };
  }

  function accumulateTrafficSample(opts) {
    const now = performance.now();
    const isLanHost = /^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.|127\.|localhost$)/i.test(location.hostname || "");
    let dServer = 0;
    let dLocalHelper = 0;
    let dLocalDirect = 0;
    let dtSec = 1.0;

    if (opts.pc && opts.pcBytes != null && opts.pcBytes >= 0) {
      if (trafficStats.lastPcObj !== opts.pc || opts.pcBytes < trafficStats.lastPcBytes) {
        trafficStats.lastPcObj = opts.pc;
        trafficStats.lastPcBytes = opts.pcBytes;
        trafficStats.lastPcTs = now;
      } else {
        const dt = Math.max(0.2, (now - trafficStats.lastPcTs) / 1000);
        dtSec = dt;
        const dB = Math.max(0, opts.pcBytes - trafficStats.lastPcBytes);
        trafficStats.lastPcBytes = opts.pcBytes;
        trafficStats.lastPcTs = now;
        if (dB > 0) {
          if (opts.routeKind === "turn") {
            trafficStats.serverTurnBytes += dB;
            dServer += dB;
          } else if (opts.routeKind === "p2p") {
            if (opts.isHelperRoute) {
              trafficStats.localHelperBytes += dB;
              dLocalHelper += dB;
            } else {
              trafficStats.localDirectBytes += dB;
              dLocalDirect += dB;
            }
          }
        }
      }
    }

    if (opts.wsBytes != null && opts.wsBytes >= 0) {
      if (trafficStats.lastWsTs === 0 || opts.wsBytes < trafficStats.lastWsBytes) {
        trafficStats.lastWsBytes = opts.wsBytes;
        trafficStats.lastWsTs = now;
      } else {
        const dtW = Math.max(0.2, (now - trafficStats.lastWsTs) / 1000);
        const dW = Math.max(0, opts.wsBytes - trafficStats.lastWsBytes);
        trafficStats.lastWsBytes = opts.wsBytes;
        trafficStats.lastWsTs = now;
        if (dW > 0) {
          if (!isLanHost) {
            trafficStats.serverWssBytes += dW;
            dServer += dW;
          } else {
            trafficStats.localDirectBytes += dW;
            dLocalDirect += dW;
          }
          dtSec = dtW;
        }
      }
    }

    trafficStats.serverRelayMbps = (dServer * 8) / (dtSec * 1e6);
    trafficStats.localHelperMbps = (dLocalHelper * 8) / (dtSec * 1e6);
    trafficStats.p2pDirectMbps = (dLocalDirect * 8) / (dtSec * 1e6);
    trafficStats.localTotalMbps = ((dLocalHelper + dLocalDirect) * 8) / (dtSec * 1e6);
  }

  // Standalone lightweight transport probe (works 100% independently of HUD visibility / plugin toggle!)
  async function probeTransportKind() {
    try {
      const pc = pickActivePC();
      if (pc && typeof pc.getStats === "function" && pc.connectionState !== "closed") {
        const stats = await pc.getStats();
        let selectedPairId = "";
        let transportId = "";
        let activePair = null;
        stats.forEach((rep) => {
          if (rep.type === "inbound-rtp" && (rep.kind === "video" || rep.mediaType === "video") && rep.transportId) {
            transportId = rep.transportId;
          }
        });
        if (transportId) {
          const tr = stats.get(transportId);
          if (tr && tr.selectedCandidatePairId) selectedPairId = tr.selectedCandidatePairId;
        }
        if (!selectedPairId) {
          stats.forEach((rep) => {
            if (rep.type === "transport" && rep.selectedCandidatePairId) selectedPairId = rep.selectedCandidatePairId;
          });
        }
        if (selectedPairId) activePair = stats.get(selectedPairId) || null;
        if (!activePair) {
          stats.forEach((rep) => {
            if (rep.type === "candidate-pair" && rep.state === "succeeded" && rep.nominated) activePair = rep;
          });
        }
        if (activePair) {
          const lc = stats.get(activePair.localCandidateId);
          const rc = stats.get(activePair.remoteCandidateId);
          const lt = lc && lc.candidateType ? String(lc.candidateType) : "";
          const rt = rc && rc.candidateType ? String(rc.candidateType) : "";
          if (lt === "relay" || rt === "relay") return "relay";
          if (lt || rt) return "p2p";
        }
      }
    } catch (_pe) {}
    if (wsMetrics.openCount > 0) return "ws";
    return "";
  }

  let transportCheckScheduled = false;
  onRtcTransportChanged = () => {
    if (transportCheckScheduled || window.__LP_KICKED__) return;
    transportCheckScheduled = true;
    setTimeout(async () => {
      transportCheckScheduled = false;
      const tr = await probeTransportKind();
      if (tr && tr !== detectedStreamTransport) {
        detectedStreamTransport = tr;
        if (typeof triggerLeaseNow === "function") {
          try { triggerLeaseNow(); } catch (_e) {}
        }
      }
    }, 60);
  };

  // 1d. Single-host / cloud-relay-only preemption:
  //     - NEVER claims or kicks until explicit user click completes (window.__LP_STREAM_CLAIM_READY__).
  //     - Same host (nodeId): new click ALWAYS kicks older stream (Sunshine supports 1 stream per host).
  //     - Across DIFFERENT hosts: P2P (LAN/WAN direct) is unlimited; ONLY cloud-relay (TURN/WSS) counts
  //       toward the per-account cloud bandwidth cap.
  (function initStreamLeaseLifecycle() {
    const m = location.pathname.match(/^\/n\/([^/]+)\//);
    if (!m) return;
    const nodeId = decodeURIComponent(m[1]);
    const leaseUrl = `/lp-api/nodes/${encodeURIComponent(nodeId)}/stream-lease`;
    const releaseUrl = `/lp-api/nodes/${encodeURIComponent(nodeId)}/stream-release`;

    const randId = () => (typeof crypto !== "undefined" && crypto.randomUUID)
      ? crypto.randomUUID()
      : (Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10));

    const claimInfo = window.__LP_STREAM_CLAIM_INFO__ || {
      tabId: randId(),
      deviceId: (function () {
        try {
          let d = localStorage.getItem("lp_stream_device_id_v1") || "";
          if (!d) { d = randId(); localStorage.setItem("lp_stream_device_id_v1", d); }
          return d;
        } catch (_e) { return randId(); }
      })(),
      claimId: "",
      gen: 0,
      claimed: false,
    };

    const forceCloseLocalTransports = () => {
      try {
        for (const pc of pcs) {
          try { pc.close(); } catch (_pe) {}
        }
      } catch (_e1) {}
      try {
        const br = window.__LP_STREAM_BRIDGE__;
        if (br && br.stream && typeof br.stream.stop === "function") {
          Promise.resolve(br.stream.stop()).catch(() => {});
        }
      } catch (_e2) {}
    };

    const renderFallbackKickedOverlay = (reason) => {
      if (document.getElementById("lp-kicked-overlay") || document.getElementById("lp-bg-card")?.classList.contains("open")) {
        return;
      }
      const l = detectLang();
      const isRelay = reason === "relay_limit";
      const tx = {
        "zh-CN": {
          t: isRelay ? "⚠ 云端中转名额已被新连接接管" : "⚠ 当前电脑已被新的串流申请接管",
          s: isRelay
            ? "另一台设备已发起新的云端中转（TURN/WSS）串流，账号同时仅保留 1 路云端中转（P2P 直连不限）。"
            : "当前电脑已在其他窗口或设备发起了新的串流申请，本连接已自动断开。如需切回，请点击下方按钮重新申请。",
          back: "← 返回应用列表",
          reclaim: "▶ 重新申请并接管串流",
        },
        "zh-TW": {
          t: isRelay ? "⚠ 雲端中繼名額已被新連線接管" : "⚠ 目前電腦已被新的串流申請接管",
          s: isRelay
            ? "另一台裝置已發起新的雲端中繼（TURN/WSS）串流，帳號同時僅保留 1 路雲端中繼（P2P 直連不限）。"
            : "目前電腦已在其他視窗或裝置發起新的串流申請，本連線已自動中斷。如需切回，請點擊下方按鈕重新申請。",
          back: "← 返回應用列表",
          reclaim: "▶ 重新申請並接管串流",
        },
        en: {
          t: isRelay ? "⚠ Cloud Relay Slot Taken Over" : "⚠ Host Stream Taken Over",
          s: isRelay
            ? "Another device started a cloud-relayed (TURN/WSS) stream. Only 1 cloud relay stream is allowed per account (direct P2P is unlimited)."
            : "A newer stream request was started for this host on another tab or device, so this older session was closed.",
          back: "← Back to Apps",
          reclaim: "▶ Request & Take Over Stream",
        },
        ja: {
          t: isRelay ? "⚠ クラウド中継枠が引き継がれました" : "⚠ このPCの配信が引き継がれました",
          s: isRelay
            ? "別端末で新しいクラウド中継（TURN/WSS）配信が開始されました（P2P直結は台数無制限です）。"
            : "このPCに対して別のウィンドウまたは端末から新しい配信申請が開始されたため、この接続は終了しました。",
          back: "← アプリ一覧へ戻る",
          reclaim: "▶ 再申請して配信を引き継ぐ",
        },
      }[l] || {
        t: "⚠ Taken Over by New Stream",
        s: "A newer stream request replaced this session.",
        back: "← Back to Apps",
        reclaim: "▶ Request & Take Over Stream",
      };
      const ov = document.createElement("div");
      ov.id = "lp-kicked-overlay";
      for (const type of ["mousedown","mouseup","pointerdown","pointerup","touchstart","touchend","wheel","click","keydown","keyup"]) {
        ov.addEventListener(type, event => event.stopPropagation(), { passive: true });
      }
      ov.setAttribute("data-lp-popup", "1");
      ov.className = "open";
      ov.style.cssText =
        "position:fixed;inset:0;z-index:10096;display:flex;align-items:center;justify-content:center;" +
        "background:rgba(2,6,23,0.82);backdrop-filter:blur(8px);padding:20px;color:#f8fafc;" +
        "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','Microsoft YaHei',sans-serif;cursor:auto !important;";
      ov.innerHTML =
        `<div style="max-width:460px;width:100%;background:#0f172a;border:1px solid rgba(251,191,36,0.45);border-radius:16px;padding:24px;text-align:center;box-shadow:0 24px 64px rgba(0,0,0,0.65);">` +
        `<h3 style="margin:0 0 10px;font-size:18px;color:#fde68a;">${tx.t}</h3>` +
        `<p style="margin:0 0 18px;font-size:13.5px;line-height:1.6;color:#cbd5e1;">${tx.s}</p>` +
        `<div style="display:flex;gap:10px;justify-content:center;flex-wrap:wrap;">` +
        `<button type="button" id="lpk-back" style="padding:9px 16px;border-radius:9px;border:1px solid rgba(148,163,184,0.35);background:#1e293b;color:#e2e8f0;font-size:13.5px;font-weight:600;cursor:pointer;">${tx.back}</button>` +
        `<button type="button" id="lpk-go" style="padding:9px 18px;border-radius:9px;border:1px solid #38bdf8;background:#0284c7;color:#fff;font-size:13.5px;font-weight:700;cursor:pointer;">${tx.reclaim}</button>` +
        `</div></div>`;
      ov.querySelector("#lpk-back").addEventListener("click", () => {
        try {
          if (window.top && window.top !== window && window.top.location.origin === location.origin) {
            window.parent.postMessage({ type: "lp-close-stream-frame" }, location.origin);
            return;
          }
        } catch (_e) {}
        location.replace("./");
      });
      ov.querySelector("#lpk-go").addEventListener("click", () => {
        try {
          if (typeof window.__LP_GRANT_STREAM_CLICK__ === "function") {
            window.__LP_GRANT_STREAM_CLICK__("reclaim_btn", nodeId);
          }
          if (typeof window.__LP_ENTER_ONESHOT_FS__ === "function") {
            window.__LP_ENTER_ONESHOT_FS__();
          }
        } catch (_e) {}
        location.reload();
      });
      (document.body || document.documentElement).appendChild(ov);
    };

    const triggerKicked = (via, reason) => {
      if (window.__LP_KICKED__) return;
      window.__LP_KICKED__ = true;
      window.__LP_KICK_REASON__ = reason || "same_node";
      diag.record("stream_kicked", { via, reason: window.__LP_KICK_REASON__ });
      forceCloseLocalTransports();
      if (typeof window.__LP_ON_KICKED__ === "function") {
        try { window.__LP_ON_KICKED__(window.__LP_KICK_REASON__); } catch (_ke) {}
      } else {
        renderFallbackKickedOverlay(window.__LP_KICK_REASON__);
      }
    };

    const startLeaseAfterClaim = (info) => {
      const activeInfo = info || claimInfo;
      let myGen = Number(activeInfo.gen || 0) || 0;
      let myClaimId = String(activeInfo.claimId || "");
      const myTabId = String(activeInfo.tabId || claimInfo.tabId);
      const myDeviceId = String(activeInfo.deviceId || claimInfo.deviceId);

      // Instant 0ms same-browser preemption ONLY when targeting the SAME host (nodeId)!
      // Streaming DIFFERENT hosts in two tabs via P2P is fully allowed!
      try {
        if (typeof BroadcastChannel !== "undefined") {
          const bc = new BroadcastChannel("lp_stream_tab_lock");
          bc.onmessage = (ev) => {
            const msg = ev && ev.data;
            if (!msg || msg.type !== "claim") return;
            if (msg.nodeId && nodeId && msg.nodeId !== nodeId) return;
            if (msg.claimId && myClaimId && msg.claimId !== myClaimId) {
              triggerKicked("same_browser_new_claim", "same_node");
            } else if (msg.tabId && msg.tabId !== myTabId) {
              triggerKicked("same_browser_new_tab", "same_node");
            }
          };
        }
      } catch (_bce) {}

      const pollLease = async () => {
        if (window.__LP_KICKED__) return;
        // Always probe real transport BEFORE posting lease so hidden/disabled HUD still tracks P2P <-> TURN!
        try {
          const tr = await probeTransportKind();
          if (tr) detectedStreamTransport = tr;
        } catch (_pt) {}
        if (window.__LP_KICKED__) return;
        fetch(leaseUrl, {
          method: "POST",
          credentials: "same-origin",
          keepalive: true,
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            gen: myGen,
            claim_id: myClaimId,
            tab_id: myTabId,
            device_id: myDeviceId,
            transport: detectedStreamTransport,
            turn_relay_bytes: Math.round(trafficStats.serverTurnBytes),
            wss_relay_bytes: Math.round(trafficStats.serverWssBytes),
            local_helper_bytes: Math.round(trafficStats.localHelperBytes),
            p2p_direct_bytes: Math.round(trafficStats.localDirectBytes),
          }),
        })
          .then((r) => (r.ok ? r.json() : null))
          .then((d) => {
            if (!d || !d.ok) return;
            if (d.server_relay && typeof d.server_relay === "object") {
              const sw = Number(d.server_relay.server_wss_bytes || 0);
              if (Number.isFinite(sw) && sw > trafficStats.serverConfirmedWssBytes) {
                trafficStats.serverConfirmedWssBytes = sw;
              }
              trafficStats.quotaCounted = Boolean(d.server_relay.quota_counted);
            }
            if (d.kicked) {
              triggerKicked("webrtc_lease", d.reason || "same_node");
            } else {
              if (!myGen && d.gen) myGen = Number(d.gen) || 0;
              if (!myClaimId && d.claim_id) myClaimId = String(d.claim_id);
            }
          })
          .catch(() => {});
      };
      triggerLeaseNow = pollLease;
      setInterval(pollLease, 2500);
      setTimeout(pollLease, 1200);

      const releaseNow = () => {
        if (window.__LP_KICKED__ || !activeInfo.claimed) return;
        const payload = JSON.stringify({ claim_id: myClaimId, tab_id: myTabId });
        try {
          if (navigator.sendBeacon) {
            navigator.sendBeacon(releaseUrl, new Blob([payload], { type: "application/json" }));
          } else {
            fetch(releaseUrl, {
              method: "POST",
              credentials: "same-origin",
              keepalive: true,
              headers: { "Content-Type": "application/json" },
              body: payload,
            }).catch(() => {});
          }
        } catch (_e) {}
      };
      window.addEventListener("pagehide", releaseNow);
      window.addEventListener("beforeunload", releaseNow);
    };

    if (window.__LP_STREAM_CLAIM_READY__ && typeof window.__LP_STREAM_CLAIM_READY__.then === "function") {
      window.__LP_STREAM_CLAIM_READY__.then(startLeaseAfterClaim).catch(() => {});
    } else {
      startLeaseAfterClaim(claimInfo);
    }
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
      ws: "WSS 443 隧道",
      connecting: "连接中...",
      afkTag: "低带宽待机",
      idrReset: "重置",
      reconn: "重连",
      recoveringFrame: "画面恢复中…",
      nat: "NAT",
      natLocal: "本端",
      natHost: "被控",
      natOpen: "公网",
      natCone: "圆锥",
      natSym: "对称(NAT4)",
      natLan: "局域网",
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
      ws: "WSS 443 隧道",
      connecting: "連線中...",
      afkTag: "低頻寬待機",
      idrReset: "重置",
      reconn: "重連",
      recoveringFrame: "畫面恢復中…",
      nat: "NAT",
      natLocal: "本端",
      natHost: "被控",
      natOpen: "公網",
      natCone: "圓錐",
      natSym: "對稱(NAT4)",
      natLan: "區網",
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
      natLan: "LAN",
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
      natLan: "LAN",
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
      top: 6px;
      left: 50%;
      transform: translateX(-50%);
      z-index: 99999;
      pointer-events: none;
      user-select: none;
      background: rgba(10, 18, 34, 0.76);
      backdrop-filter: blur(8px);
      -webkit-backdrop-filter: blur(8px);
      border: 1px solid rgba(148, 163, 184, 0.24);
      border-radius: 9px;
      padding: 4px 10px;
      color: #e2e8f0;
      font: 500 11px/1.45 -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", Consolas, monospace;
      box-shadow: 0 4px 16px rgba(0, 0, 0, 0.35);
      max-width: calc(100vw - 16px);
      display: none;
    }
    #lp-stats-hud.visible { display: block; }
    #lp-stats-hud .lp-line {
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    #lp-stats-hud .lp-sep { color: rgba(148, 163, 184, 0.45); }
    #lp-stats-hud .lp-k { color: #94a3b8; font-size: 10.5px; }
    #lp-stats-hud .lp-v { font-weight: 700; font-variant-numeric: tabular-nums; color: #f8fafc; }
    #lp-stats-hud .lp-good { color: #4ade80; }
    #lp-stats-hud .lp-warn { color: #fbbf24; }
    #lp-stats-hud .lp-bad  { color: #f87171; }
    #lp-stats-hud .lp-sub  { color: #cbd5e1; font-weight: 500; font-size: 10.5px; }
    #lp-stats-hud .lp-afk-inline { color: #fde68a; font-weight: 700; }
    #lp-stats-hud .lp-diag-trig {
      pointer-events: auto;
      cursor: pointer !important;
      border: 1px solid rgba(56, 189, 248, 0.35);
      background: rgba(14, 165, 233, 0.16);
      color: #7dd3fc;
      border-radius: 5px;
      padding: 0 5px;
      font: 600 10px/1.4 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      margin-left: 2px;
    }
    #lp-stats-hud .lp-diag-trig:hover { background: rgba(14, 165, 233, 0.32); color: #e0f2fe; }
    #lp-net-diag-modal {
      position: fixed;
      inset: 0;
      z-index: 10090;
      display: none;
      align-items: center;
      justify-content: center;
      background: rgba(2, 6, 23, 0.65);
      backdrop-filter: blur(4px);
      padding: 12px;
      box-sizing: border-box;
      cursor: auto !important;
      pointer-events: auto;
      touch-action: none;
      overscroll-behavior: contain;
    }
    #lp-net-diag-modal.open { display: flex; }
    #lp-net-diag-card {
      width: min(460px, 96vw);
      max-height: calc(100dvh - var(--lp-diag-top, 12px) - 16px);
      overflow-y: auto;
      -webkit-overflow-scrolling: touch;
      touch-action: pan-y !important;
      overscroll-behavior: contain;
      pointer-events: auto;
      background: rgba(10, 18, 34, 0.96);
      border: 1px solid rgba(56, 189, 248, 0.38);
      border-radius: 14px;
      padding: 14px 16px;
      color: #e2e8f0;
      font: 500 12px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
      box-shadow: 0 20px 56px rgba(0, 0, 0, 0.65);
    }
    #lp-net-diag-card * { touch-action: pan-y; }
    #lp-net-diag-card .nd-hdr { display:flex; align-items:center; justify-content:space-between; margin-bottom:10px; padding-bottom:8px; border-bottom:1px solid rgba(148,163,184,0.18); }
    #lp-net-diag-card .nd-title { font-size:14px; font-weight:700; color:#e0f2fe; }
    #lp-net-diag-card .nd-close { border:0; background:rgba(148,163,184,0.15); color:#cbd5e1; border-radius:6px; padding:3px 8px; cursor:pointer !important; font-weight:700; }
    #lp-net-diag-card .nd-grid { display:grid; grid-template-columns:1fr 1fr; gap:6px 12px; margin-bottom:10px; }
    #lp-net-diag-card .nd-row { display:flex; justify-content:space-between; gap:8px; font-variant-numeric:tabular-nums; }
    #lp-net-diag-card .nd-k { color:#94a3b8; }
    #lp-net-diag-card .nd-v { font-weight:700; color:#f8fafc; text-align:right; }
    #lp-net-diag-card .nd-box { background:rgba(15,23,42,0.8); border:1px solid rgba(148,163,184,0.18); border-radius:10px; padding:9px 11px; margin-bottom:10px; }
    #lp-net-diag-card .nd-actions { display:flex; flex-wrap:wrap; gap:8px; margin-bottom:10px; }
    #lp-net-diag-card .nd-btn { flex:1 1 130px; border:1px solid rgba(56,189,248,0.45); background:rgba(2,132,199,0.22); color:#e0f2fe; border-radius:8px; padding:7px 10px; font-weight:600; font-size:12px; cursor:pointer !important; }
    #lp-net-diag-card .nd-btn:hover { background:rgba(2,132,199,0.4); }
    #lp-net-diag-card .nd-btn:disabled { opacity:0.5; cursor:not-allowed !important; }
    #lp-net-diag-card .nd-ctrl { display:flex; align-items:center; justify-content:space-between; gap:10px; margin-top:6px; }
    #lp-net-diag-card select { background:#0f172a; color:#f8fafc; border:1px solid rgba(148,163,184,0.35); border-radius:6px; padding:4px 8px; font-size:12px; cursor:pointer !important; }
    #lp-net-diag-card table { width:100%; border-collapse:collapse; font-size:11px; margin-top:6px; font-variant-numeric:tabular-nums; }
    #lp-net-diag-card th, #lp-net-diag-card td { padding:3px 5px; border-bottom:1px solid rgba(148,163,184,0.14); text-align:right; }
    #lp-net-diag-card th:first-child, #lp-net-diag-card td:first-child { text-align:left; }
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
  let localHasV6 = false;
  let hostNatType = "unknown";
  let hostNatLevel = 0;
  let hostNatLabel = "";
  let hostNetCheck = null;
  let lanHelperInfo = null;
  let latestHelperPunchTest = null;
  let hostHasV6 = false;
  let hostPossibleCgnat = false;
  let hostPortMapProto = "";
  let hostPortMapVerified = false;
  let hostNetEpoch = 0;
  let lastLoggedRoute = "";

  function isGlobalIpv6(ip) {
    if (!ip || ip.indexOf(":") === -1) return false;
    const low = ip.toLowerCase().replace(/^\[|\]$/g, "");
    if (low === "::1" || low.startsWith("fe80:") || low.startsWith("fc") || low.startsWith("fd") || low.startsWith("::ffff:")) return false;
    return /^[23][0-9a-f]{0,3}:/.test(low);
  }

  function labelNat(kind, hasV6) {
    let base = T.natUnknown;
    if (kind === "open") base = T.natOpen;
    else if (kind === "cone") base = T.natCone;
    else if (kind === "symmetric") base = T.natSym;
    else if (kind === "lan") base = T.natLan;
    else if (kind === "blocked") base = T.natBlocked;
    return hasV6 && kind !== "lan" ? `${base}+v6` : base;
  }

  function startNatDetectionOnce() {
    if (natStarted) return;
    natStarted = true;
    // 1. Fetch controlled PC's NAT type & IPv6 status from Hub (skipped on direct local LAN URL)
    const m = location.pathname.match(/^\/n\/([^/]+)\//);
    const isLan = /^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.|127\.|localhost$)/i.test(location.hostname || "");
    if (m && !isLan) {
      const encNid = encodeURIComponent(decodeURIComponent(m[1]));
      fetch(`/lp-api/nodes/${encNid}/lan-info`, {
        credentials: "same-origin",
        cache: "no-store",
      })
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (d && d.ok) {
            if (d.host_nat) hostNatType = String(d.host_nat);
            if (typeof d.host_ipv6 === "boolean") hostHasV6 = d.host_ipv6;
            if (typeof d.possible_cgnat === "boolean") hostPossibleCgnat = d.possible_cgnat;
            if (d.port_mapping && typeof d.port_mapping === "object") {
              hostPortMapProto = String(d.port_mapping.protocol || "");
              hostPortMapVerified = Boolean(d.port_mapping.mapping_verified);
            }
            if (typeof d.net_epoch === "number") hostNetEpoch = d.net_epoch;
          }
        })
        .catch(() => {});
      const lhHdrs = {};
      if (window.__LP_LOCAL_HELPER_NODE_ID__) lhHdrs["X-LP-Local-Helper"] = String(window.__LP_LOCAL_HELPER_NODE_ID__);
      fetch(`/lp-api/nodes/${encNid}/net-diag`, {
        credentials: "same-origin",
        cache: "no-store",
        headers: lhHdrs,
      })
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (d && d.ok) {
            if (d.host_netcheck && typeof d.host_netcheck === "object") {
              hostNetCheck = d.host_netcheck;
              if (d.host_netcheck.host_nat) hostNatType = String(d.host_netcheck.host_nat);
              if (typeof d.host_netcheck.nat_level === "number") hostNatLevel = d.host_netcheck.nat_level;
              if (d.host_netcheck.nat_label) hostNatLabel = String(d.host_netcheck.nat_label);
              if (typeof d.host_netcheck.host_ipv6 === "boolean") hostHasV6 = d.host_netcheck.host_ipv6;
              if (typeof d.host_netcheck.possible_cgnat === "boolean") hostPossibleCgnat = d.host_netcheck.possible_cgnat;
              if (d.host_netcheck.port_mapping && typeof d.host_netcheck.port_mapping === "object") {
                hostPortMapProto = String(d.host_netcheck.port_mapping.protocol || "");
                hostPortMapVerified = Boolean(d.host_netcheck.port_mapping.mapping_verified);
              }
            }
            if (d.lan_helper && typeof d.lan_helper === "object") {
              lanHelperInfo = d.lan_helper;
            }
          }
        })
        .catch(() => {});
    } else if (isLan) {
      hostNatType = "lan";
      const lanPort = (Number(location.port) || 8091) + 1;
      fetch(`${location.protocol}//${location.hostname}:${lanPort}/lp-api/net-diag`, {
        mode: "cors",
        cache: "no-store",
      })
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (d && d.ok && d.host_netcheck) {
            hostNetCheck = d.host_netcheck;
            if (typeof d.host_netcheck.nat_level === "number") hostNatLevel = d.host_netcheck.nat_level;
            if (d.host_netcheck.nat_label) hostNatLabel = String(d.host_netcheck.nat_label);
            if (typeof d.host_netcheck.has_ipv6 === "boolean") hostHasV6 = d.host_netcheck.has_ipv6;
          }
        })
        .catch(() => {});
    }
    // 2. Probe controlling browser's NAT type via multi-STUN srflx comparison (grouped by local socket raddr:rport)
    try {
      const RTC = OrigRTC || window.RTCPeerConnection;
      if (typeof RTC !== "function") return;
      const pc = new RTC({
        iceServers: [
          { urls: "stun:stun.hitv.com:3478" },
          { urls: "stun:stun.chat.bilibili.com:3478" },
          { urls: "stun:stun.cloudflare.com:3478" },
        ],
      });
      pc.createDataChannel("nat");
      const srflxByLocal = new Map();
      let totalSrflx = 0;
      let hostPublicV4 = false;
      let sawMdns = false;
      let finished = false;
      const finish = () => {
        if (finished) return;
        finished = true;
        try { pc.close(); } catch (_e) {}
        let sym = false;
        srflxByLocal.forEach((ports) => {
          if (ports.size > 1) sym = true;
        });
        if (hostPublicV4) localNatType = "open";
        else if (sym) localNatType = "symmetric";
        else if (totalSrflx >= 1) localNatType = "cone";
        else localNatType = localHasV6 ? "open" : "blocked";
        if (window.__LP_ICE_STRATEGY__ && typeof window.__LP_ICE_STRATEGY__.saveBrowserCaps === "function") {
          window.__LP_ICE_STRATEGY__.saveBrowserCaps({
            nat: localNatType,
            hasV6: localHasV6,
            udpOk: localNatType !== "blocked",
            mdnsOnly: sawMdns && !localHasV6 && !hostPublicV4,
          });
        }
      };
      pc.onicecandidate = (ev) => {
        if (!ev || !ev.candidate || !ev.candidate.candidate) {
          finish();
          return;
        }
        const cand = ev.candidate.candidate;
        if (cand.indexOf(".local ") !== -1) sawMdns = true;
        const m4 = cand.match(/\b(\d{1,3}(?:\.\d{1,3}){3})\s+(\d+)\s+typ\s+(srflx|host)\b/);
        if (m4) {
          const ip = m4[1], port = m4[2], typ = m4[3];
          if (typ === "srflx") {
            const mr = cand.match(/\braddr\s+(\S+)\s+rport\s+(\d+)\b/);
            const key = mr ? `${mr[1]}:${mr[2]}` : "default";
            if (!srflxByLocal.has(key)) srflxByLocal.set(key, new Set());
            const ports = srflxByLocal.get(key);
            ports.add(port);
            totalSrflx += 1;
            if (ports.size > 1 && localHasV6) finish();
          } else if (typ === "host") {
            if (!/^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.|127\.|169\.254\.)/.test(ip)) {
              hostPublicV4 = true;
            }
          }
          return;
        }
        const m6 = cand.match(/\b([0-9a-fA-F:]+:[0-9a-fA-F:]+)\s+\d+\s+typ\s+(host|srflx)\b/);
        if (m6 && isGlobalIpv6(m6[1])) {
          localHasV6 = true;
        }
      };
      pc.createOffer().then((o) => pc.setLocalDescription(o)).catch(finish);
      setTimeout(finish, 2600);
    } catch (_ne) {}
  }

  function ensureHud() {
    if (hud) return hud;
    hud = document.createElement("div");
    hud.id = "lp-stats-hud";
    hud.setAttribute("data-lp-popup", "1");
    // Keep the diagnostic trigger isolated even as the metrics DOM refreshes.
    for (const type of ["mouseup", "pointerup", "touchend", "wheel", "keydown", "keyup"]) {
      hud.addEventListener(type, event => event.stopPropagation(), { passive: true });
    }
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
    const hp = window.__LP_HELPER_PUNCH__;
    const hpLabels = {
      ipv6_direct: "IPv6",
      upnp_mapped: "UPnP",
      lan_direct: "局域网",
      stun_direct: "直连",
      stride_predict: "步长预测",
      pba_window: "PBA块",
      birthday_collision: "多端口概率",
    };
    const isHelperRoute = isHelperCandidateMatch(m.routeKind, m.routeDetail, m.remoteAddress, m.remotePort);
    const baseRouteTxt = m.routeKind === "p2p" ? (isHelperRoute ? "P2P协同" : T.p2p) : (m.routeKind === "turn" ? T.turn : (m.routeKind === "ws" ? T.ws : "--"));
    const routeTxt = isHelperRoute
      ? `${baseRouteTxt}(${hpLabels[hp.method] || hp.method})`
      : ((m.routeDetail && (m.routeKind === "p2p" || m.routeKind === "turn")) ? `${baseRouteTxt}(${m.routeDetail})` : baseRouteTxt);

    const sep = `<span class="lp-sep">·</span>`;
    const line1Parts = [
      `<span class="lp-v ${rttClass(m.rttMs)}">${rttTxt}</span>`,
      `<span class="lp-v">${fpsTxt}</span>`,
      `<span class="lp-v">${bitTxt}</span>`,
    ];
    if (fmtTxt !== "--") line1Parts.push(`<span class="lp-sub">${fmtTxt}</span>`);
    line1Parts.push(`<span class="lp-v ${routeCls}">${routeTxt}</span>`);

    const bothV6 = localHasV6 && hostHasV6;
    const bothSym = localNatType === "symmetric" && hostNatType === "symmetric" && !bothV6 && !hostPortMapVerified;
    const anyBlocked = (localNatType === "blocked" || hostNatType === "blocked") && !bothV6;
    const natCls = (bothSym || anyBlocked) ? "lp-warn" : ((bothV6 || hostPortMapVerified || localNatType === "cone" || localNatType === "open" || hostNatType === "cone" || hostNatType === "open" || hostNatType === "lan") ? "lp-good" : "lp-sub");
    let hostNatSuffix = "";
    if (hostPortMapVerified && hostPortMapProto && hostPortMapProto !== "none") {
      hostNatSuffix = `+${hostPortMapProto.toUpperCase()}`;
    } else if (hostPossibleCgnat && !hostHasV6) {
      hostNatSuffix = "(CGNAT)";
    }
    const hostNatShort = hostNatLevel >= 1 && hostNatLevel <= 7
      ? `NAT${hostNatLevel}${hostHasV6 ? "+v6" : ""}`
      : labelNat(hostNatType, hostHasV6);
    const helperTag = (lanHelperInfo && lanHelperInfo.available)
      ? ` · 🤝${lanHelperInfo.helper_display_name || lanHelperInfo.helper_node_id}`
      : "";
    const line2Parts = [
      `<span class="${natCls}">${T.nat} ${T.natLocal}:${labelNat(localNatType, localHasV6)} / ${T.natHost}:${hostNatShort}${hostNatSuffix}${helperTag}</span>`,
    ];
    const tfSnap = getTrafficSnapshot();
    const srvPctInt = Math.round(tfSnap.serverPct);
    const srvCls = tfSnap.grandTotalBytes === 0
      ? "lp-sub"
      : (tfSnap.serverPct <= 5 ? "lp-good" : (tfSnap.serverPct <= 60 ? "lp-warn" : "lp-bad"));
    const locKindLbl = tfSnap.localHelperBytes > tfSnap.localDirectBytes ? "本地协同" : "本地直连";
    line2Parts.push(
      `<span class="${srvCls}" id="lp-hud-traffic">云端中转 ${formatBytesCompact(tfSnap.serverTotalBytes)}(${srvPctInt}%) · ${locKindLbl} ${formatBytesCompact(tfSnap.localTotalBytes)}</span>`
    );
    if (extra.length) {
      line2Parts.push(`<span class="lp-sub">${extra.join(" ")}</span>`);
    }
    if (health.length) {
      const hCls = (m.lossPct && m.lossPct >= 1) || m.dropped > 0 ? "lp-warn" : "lp-sub";
      line2Parts.push(`<span class="${hCls}">${health.join(" ")}</span>`);
    }
    if (diag.idrResets > 0 || diag.reconnects > 0) {
      const dParts = [];
      if (diag.idrResets > 0) dParts.push(`${T.idrReset}:${diag.idrResets}`);
      if (diag.reconnects > 0) dParts.push(`${T.reconn}:${diag.reconnects}`);
      line2Parts.push(`<span class="lp-sub">${dParts.join(" ")}</span>`);
    }
    const afk = window.__LP_AFK_STATE__;
    if (afk && afk.active) {
      line2Parts.push(`<span class="lp-afk-inline">🌙 ${T.afkTag}${afk.kbps ? `(${afk.kbps}K)` : ""}</span>`);
    } else if (abrState.active && abrState.currentKbps > 0 && abrState.currentKbps < abrState.baseKbps) {
      line2Parts.push(`<span class="lp-warn">⚡ABR ${(abrState.currentKbps / 1000).toFixed(1)}M</span>`);
    }
    line1Parts.push(`<button type="button" class="lp-diag-trig" data-lp-open-diag="1" title="网络质量诊断">诊断</button>`);

    el.innerHTML =
      `<div class="lp-line">${line1Parts.join(sep)}</div>` +
      `<div class="lp-line">${line2Parts.join(sep)}</div>`;
    const trig = el.querySelector("[data-lp-open-diag='1']");
    if (trig) {
      ["mousedown", "pointerdown", "touchstart"].forEach((evName) => {
        trig.addEventListener(evName, (ev) => ev.stopPropagation(), evName === "touchstart" ? { passive: true } : false);
      });
      trig.addEventListener("click", (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        if (window.__LP_NET_DIAG__ && typeof window.__LP_NET_DIAG__.open === "function") {
          window.__LP_NET_DIAG__.open();
        }
      });
    }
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
      jitterBufMs: null,
      lossPct: null,
      dropped: 0,
      routeKind: "",
      routeDetail: "",
      remoteAddress: "",
      remotePort: 0,
    };

    const pc = pickActivePC();
    if (pc) applyLowLatencyPlayout(pc);
    let activePairTotalBytes = null;
    if (pc && typeof pc.getStats === "function") {
      try {
        const report = await pc.getStats();
        let inboundVideo = null;
        let transportStat = null;
        const codecs = new Map();
        const localCands = new Map();
        const remoteCands = new Map();
        const pairs = new Map();
        const transports = new Map();

        report.forEach((s) => {
          if (s.type === "codec") codecs.set(s.id, s);
          else if (s.type === "local-candidate") localCands.set(s.id, s);
          else if (s.type === "remote-candidate") remoteCands.set(s.id, s);
          else if (s.type === "candidate-pair") pairs.set(s.id, s);
          else if (s.type === "transport") {
            transports.set(s.id, s);
            if (!transportStat || s.selectedCandidatePairId) transportStat = s;
          } else if (s.type === "inbound-rtp" && (s.kind === "video" || s.mediaType === "video")) {
            inboundVideo = s;
          }
        });

        // Authoritative W3C selection: inbound-rtp -> transport.selectedCandidatePairId -> fallback by active traffic
        let selectedPair = null;
        const vidTransport = (inboundVideo && inboundVideo.transportId) ? transports.get(inboundVideo.transportId) : null;
        const activeTransport = (vidTransport && vidTransport.selectedCandidatePairId) ? vidTransport : transportStat;
        if (activeTransport && activeTransport.selectedCandidatePairId) {
          selectedPair = pairs.get(activeTransport.selectedCandidatePairId) || null;
        }
        if (!selectedPair) {
          let bestScore = -1;
          pairs.forEach((p) => {
            if (p.state !== "succeeded" && !p.nominated) return;
            const traffic = Number(p.bytesReceived || 0) + Number(p.bytesSent || 0);
            const score = (p.nominated ? 1e15 : 0) + (p.state === "succeeded" ? 1e12 : 0) + traffic;
            if (score > bestScore) {
              bestScore = score;
              selectedPair = p;
            }
          });
        }

        if (selectedPair) {
          if (typeof selectedPair.currentRoundTripTime === "number") {
            m.rttMs = selectedPair.currentRoundTripTime * 1000;
          }
          const lc = localCands.get(selectedPair.localCandidateId);
          const rc = remoteCands.get(selectedPair.remoteCandidateId);
          const lType = (lc && lc.candidateType) || "";
          const rType = (rc && rc.candidateType) || "";
          const lProto = ((lc && lc.protocol) || "").toLowerCase();
          const lRelayProto = ((lc && lc.relayProtocol) || "").toLowerCase();
          const lAddr = (lc && (lc.address || lc.ip)) || "";
          const rAddr = (rc && (rc.address || rc.ip)) || "";
          m.remoteAddress = String(rAddr || "");
          m.remotePort = Number((rc && rc.port) || 0);
          activePairTotalBytes = Number(selectedPair.bytesReceived || 0) + Number(selectedPair.bytesSent || 0);
          const isV6 = (lAddr.indexOf(":") !== -1) || (rAddr.indexOf(":") !== -1);
          let diagRouteName = "unknown";
          if (lType === "relay" || rType === "relay") {
            m.routeKind = "turn";
            const rp = lRelayProto || lProto || "udp";
            if (rp === "tls") {
              m.routeDetail = "TLS";
              diagRouteName = "turn_tls";
            } else if (rp === "tcp") {
              m.routeDetail = "TCP";
              diagRouteName = "turn_tcp";
            } else {
              m.routeDetail = isV6 ? "v6" : "UDP";
              diagRouteName = "turn_udp";
            }
          } else if (lc || rc) {
            m.routeKind = "p2p";
            if (isV6) {
              m.routeDetail = "v6";
              diagRouteName = "p2p_ipv6";
            } else {
              const pairLabel = (lType && rType) ? `${lType}↔${rType}` : (lType || rType || "UDP");
              m.routeDetail = (lType === "host" && rType === "host") ? "host" : pairLabel;
              diagRouteName = "p2p_udp";
            }
          }
          const routeSig = `${m.routeKind}:${lType}->${rType}:${lRelayProto || lProto}:${isV6 ? "v6" : "v4"}`;
          if (routeSig !== lastLoggedRoute) {
            lastLoggedRoute = routeSig;
            diag.record("ice_route", {
              route: m.routeKind,
              diagRoute: diagRouteName,
              localType: lType,
              remoteType: rType,
              v6: isV6,
              protocol: lProto,
              relayProtocol: lRelayProto,
              authoritative: Boolean(activeTransport && activeTransport.selectedCandidatePairId),
            });
            if (window.__LP_ICE_DIAG__ && typeof window.__LP_ICE_DIAG__.reportRoute === "function") {
              window.__LP_ICE_DIAG__.reportRoute({
                selected_route: diagRouteName,
                local_candidate: lType,
                remote_candidate: rType,
                protocol: lProto,
                relay_protocol: lRelayProto,
                rtt_ms: m.rttMs,
              });
            }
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
          const jbDelay = Number((inboundVideo && inboundVideo.jitterBufferDelay) || 0);
          const jbEmitted = Number((inboundVideo && inboundVideo.jitterBufferEmittedCount) || 0);

          if (inboundVideo) {
            if (inboundVideo.framesDecoded > 0 && window.__LP_ICE_DIAG__ && typeof window.__LP_ICE_DIAG__.onFirstFrame === "function") {
              window.__LP_ICE_DIAG__.onFirstFrame();
            }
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
              const dJbEmit = jbEmitted - (prev.jbEmitted || 0);
              if (dJbEmit > 0 && jbDelay >= (prev.jbDelay || 0)) {
                m.jitterBufMs = ((jbDelay - (prev.jbDelay || 0)) / dJbEmit) * 1000;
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
          prev = { ts: now, wallTs: nowWall, bytes: totalRxBytes, frames, decTime, pktsRecv, pktsLost, dropped, jbDelay, jbEmitted };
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

    // Report real active transport ("p2p" / "relay" / "ws") to Hub immediately upon detection/change
    // so Hub exempts zero-cost P2P from account-wide relay quota and enforces relay cap cleanly.
    const nextTr = m.routeKind === "p2p"
      ? "p2p"
      : (m.routeKind === "turn"
        ? "relay"
        : ((m.routeKind === "ws" && wsMetrics.openCount > 0) ? "ws" : ""));
    if (nextTr && nextTr !== detectedStreamTransport) {
      detectedStreamTransport = nextTr;
      if (typeof triggerLeaseNow === "function") {
        try { triggerLeaseNow(); } catch (_te) {}
      }
      if (nextTr === "p2p" && typeof maybeUnlockP2PBitrateCeiling === "function") {
        try { maybeUnlockP2PBitrateCeiling(); } catch (_pe) {}
      } else if (nextTr === "relay" && typeof maybeAlignRelayBitrateCeiling === "function") {
        try { maybeAlignRelayBitrateCeiling(); } catch (_re) {}
      }
    }

    const isHelperActiveNow = isHelperCandidateMatch(m.routeKind, m.routeDetail, m.remoteAddress, m.remotePort);
    const effPcBytes = (activePairTotalBytes != null && activePairTotalBytes > 0)
      ? activePairTotalBytes
      : ((prev && prev.bytes > 0) ? prev.bytes : null);
    accumulateTrafficSample({
      pc,
      pcBytes: effPcBytes,
      wsBytes: wsMetrics.rxBytes,
      routeKind: m.routeKind,
      isHelperRoute: isHelperActiveNow,
    });

    onSampleQualityUpdate(m);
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

  let pluginActive = true;

  function applyStatsPluginEnabled(on) {
    pluginActive = Boolean(on);
    const el = document.getElementById("lp-stats-hud");
    if (!pluginActive) {
      if (el) el.classList.remove("visible");
      if (timer) {
        clearInterval(timer);
        timer = null;
      }
    } else {
      const nativeEl = document.querySelector(".video-stats");
      if (nativeEl) syncVisibility(nativeEl);
    }
  }

  // Background traffic accounting loop (keeps Server Relay vs Local Direct/Helper byte totals accurate even when HUD is hidden!)
  let bgTrafficTimer = null;
  function ensureBgTrafficLoop() {
    if (bgTrafficTimer) return;
    bgTrafficTimer = setInterval(async () => {
      if (window.__LP_KICKED__ || timer) return;
      try {
        const pc = pickActivePC();
        let routeKind = "";
        let routeDetail = "";
        let remoteAddr = "";
        let remotePort = 0;
        let pairBytes = null;
        if (pc && typeof pc.getStats === "function" && pc.connectionState !== "closed") {
          const rep = await pc.getStats();
          let selId = "";
          let trId = "";
          let activePair = null;
          rep.forEach((s) => {
            if (s.type === "inbound-rtp" && (s.kind === "video" || s.mediaType === "video") && s.transportId) trId = s.transportId;
          });
          if (trId && rep.get(trId) && rep.get(trId).selectedCandidatePairId) selId = rep.get(trId).selectedCandidatePairId;
          if (!selId) rep.forEach((s) => { if (s.type === "transport" && s.selectedCandidatePairId) selId = s.selectedCandidatePairId; });
          if (selId) activePair = rep.get(selId) || null;
          if (!activePair) rep.forEach((s) => { if (s.type === "candidate-pair" && s.state === "succeeded" && s.nominated) activePair = s; });
          if (activePair) {
            const lc = rep.get(activePair.localCandidateId);
            const rc = rep.get(activePair.remoteCandidateId);
            const lt = (lc && lc.candidateType) || "";
            const rt = (rc && rc.candidateType) || "";
            remoteAddr = String((rc && (rc.address || rc.ip)) || "");
            remotePort = Number((rc && rc.port) || 0);
            pairBytes = Number(activePair.bytesReceived || 0) + Number(activePair.bytesSent || 0);
            if (lt === "relay" || rt === "relay") {
              routeKind = "turn";
            } else if (lt || rt) {
              routeKind = "p2p";
              routeDetail = (lt === "host" && rt === "host") ? "host" : (rt || lt);
            }
          }
        }
        if (!routeKind && wsMetrics.openCount > 0) routeKind = "ws";
        accumulateTrafficSample({
          pc,
          pcBytes: pairBytes,
          wsBytes: wsMetrics.rxBytes,
          routeKind,
          isHelperRoute: isHelperCandidateMatch(routeKind, routeDetail, remoteAddr, remotePort),
        });
      } catch (_be) {}
    }, 1500);
  }
  ensureBgTrafficLoop();

  function startStatsHud() {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", watchNativeStats, { once: true });
    } else {
      watchNativeStats();
    }
  }

  // ==================== ZeroTier-Style Post-Relay Continuous P2P Upgrader & 3-KPI Duration Tracker ====================
  (function initZeroTierP2PUpgrader() {
    const mNode = location.pathname.match(/^\/n\/([^/]+)\//);
    const nodeId = mNode ? decodeURIComponent(mNode[1]) : "";
    const isLan = /^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.|127\.|localhost$)/i.test(location.hostname || "");
    if (!nodeId || isLan) return;

    const PROBE_SCHEDULE_MS = [5000, 20000, 60000, 120000];
    let probeStep = 0;
    let probeTimer = null;
    let probeInFlight = false;
    let upgradeDismissedAt = 0;
    let upgradePillEl = null;
    let lastDurTickAt = Date.now();
    let lastFlushAt = Date.now();
    let lastKnownEpoch = 0;

    function isUpgradeCooldownActive() {
      try {
        const until = Number(sessionStorage.getItem("lp_p2p_upgrade_cooldown_until") || "0");
        return Number.isFinite(until) && until > Date.now();
      } catch (_e) {
        return false;
      }
    }

    function clearUpgradeCooldown() {
      try { sessionStorage.removeItem("lp_p2p_upgrade_cooldown_until"); } catch (_e) {}
    }

    function removeUpgradePill() {
      if (upgradePillEl && upgradePillEl.parentNode) {
        upgradePillEl.parentNode.removeChild(upgradePillEl);
      }
      upgradePillEl = null;
    }

    function showUpgradePill(probeResult) {
      if (window.__LP_KICKED__) return;
      if (isUpgradeCooldownActive()) return;
      if (upgradeDismissedAt && (Date.now() - upgradeDismissedAt) < 180000) return;
      // Do not recreate/flash the pill if it is already displayed on screen
      if (upgradePillEl && document.body && document.body.contains(upgradePillEl)) return;
      const isOnWss = detectedStreamTransport === "ws";
      // Optional auto-upgrade mode (user-configurable via localStorage.lp_p2p_auto_upgrade = "1")
      try {
        if (localStorage.getItem("lp_p2p_auto_upgrade") === "1") {
          if (window.__LP_ICE_STRATEGY__ && typeof window.__LP_ICE_STRATEGY__.triggerP2PUpgrade === "function") {
            window.__LP_ICE_STRATEGY__.triggerP2PUpgrade(isOnWss);
            return;
          }
        }
      } catch (_ae) {}

      removeUpgradePill();
      const pill = document.createElement("div");
      pill.id = "lp-p2p-upgrade-pill";
      pill.setAttribute("data-lp-popup", "1");
      const hudEl = document.getElementById("lp-stats-hud");
      let topPx = 12;
      if (hudEl && hudEl.classList.contains("visible")) {
        const rect = hudEl.getBoundingClientRect();
        if (rect && rect.height > 0) topPx = Math.round(rect.bottom + 10);
      }
      pill.style.cssText =
        `position:fixed;top:${topPx}px;left:50%;transform:translateX(-50%);z-index:10065;` +
        "display:flex;align-items:center;gap:8px;padding:6px 12px;border-radius:999px;" +
        "background:rgba(6,78,59,0.92);border:1px solid rgba(52,211,153,0.65);color:#ecfdf5;" +
        "font:600 12px/1.3 -apple-system,BlinkMacSystemFont,'Segoe UI','Microsoft YaHei',sans-serif;" +
        "box-shadow:0 8px 24px rgba(0,0,0,0.45);backdrop-filter:blur(8px);cursor:auto !important;";
      const rttPart = probeResult.rttMs != null ? ` ${probeResult.rttMs}ms` : "";
      const famPart = probeResult.isHelper ? (probeResult.methodLabel || "协同穿透") : (probeResult.isV6 ? "IPv6" : "IPv4");
      const lbl = document.createElement("span");
      lbl.textContent = probeResult.isHelper
        ? `⚡ P2P 协同直连已就绪 (${famPart}${rttPart})`
        : `⚡ P2P 直连已就绪 (${famPart}${rttPart})`;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = "一键切直连";
      btn.style.cssText =
        "border:0;border-radius:999px;padding:4px 10px;background:#10b981;color:#022c22;" +
        "font-weight:700;font-size:11.5px;cursor:pointer !important;";
      btn.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        if (window.__LP_ICE_STRATEGY__ && typeof window.__LP_ICE_STRATEGY__.triggerP2PUpgrade === "function") {
          window.__LP_ICE_STRATEGY__.triggerP2PUpgrade(isOnWss);
        }
      });
      const closeBtn = document.createElement("button");
      closeBtn.type = "button";
      closeBtn.textContent = "✕";
      closeBtn.style.cssText =
        "border:0;background:transparent;color:#a7f3d0;font-size:12px;padding:2px 4px;cursor:pointer !important;";
      closeBtn.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        upgradeDismissedAt = Date.now();
        removeUpgradePill();
      });
      ["mousedown", "mouseup", "pointerdown", "pointerup", "touchstart", "touchend", "click"].forEach((evName) => {
        pill.addEventListener(evName, (ev) => ev.stopPropagation(), evName.startsWith("touch") ? { passive: true } : false);
      });
      pill.appendChild(lbl);
      pill.appendChild(btn);
      pill.appendChild(closeBtn);
      (document.body || document.documentElement).appendChild(pill);
      upgradePillEl = pill;
    }

    async function runDirectP2PProbeOnce() {
      if (probeInFlight || window.__LP_KICKED__) return null;
      if (!canProbeDirect()) return null;
      const RTC = OrigRTC || window.RTCPeerConnection;
      if (typeof RTC !== "function") return null;

      probeInFlight = true;
      let pc = null;
      try {
        pc = new RTC({
          iceServers: [
            { urls: "stun:stun.hitv.com:3478" },
            { urls: "stun:stun.chat.bilibili.com:3478" },
          ],
        });
        pc.createDataChannel("lp-p2p-probe");
        const offer = await pc.createOffer();
        await pc.setLocalDescription(offer);

        // Wait up to 650ms for host/srflx candidates to embed in localDescription for bilateral punching
        await new Promise((resolve) => {
          let done = false;
          const fin = () => { if (!done) { done = true; resolve(); } };
          pc.onicecandidate = (ev) => {
            if (!ev || !ev.candidate || !ev.candidate.candidate) fin();
          };
          setTimeout(fin, 650);
        });

        const offerSdp = (pc.localDescription && pc.localDescription.sdp) || offer.sdp || "";
        const resp = await fetch(`/lp-api/nodes/${encodeURIComponent(nodeId)}/p2p-probe`, {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ offer_sdp: offerSdp }),
        });
        if (!resp.ok) {
          if (window.__LP_ICE_DIAG__ && window.__LP_ICE_DIAG__.recordUpgradeProbe) {
            window.__LP_ICE_DIAG__.recordUpgradeProbe(false);
          }
          return null;
        }
        const data = await resp.json();
        if (!data || !data.ok || !data.answer_sdp) {
          if (window.__LP_ICE_DIAG__ && window.__LP_ICE_DIAG__.recordUpgradeProbe) {
            window.__LP_ICE_DIAG__.recordUpgradeProbe(false);
          }
          return null;
        }
        if (typeof data.net_epoch === "number") lastKnownEpoch = data.net_epoch;
        await pc.setRemoteDescription({ type: "answer", sdp: data.answer_sdp });

        // Scheme G: Dual-path IPv4 vs IPv6 quality comparison (wait 250ms after first success to compare both)
        const result = await new Promise((resolve) => {
          let settled = false;
          let pollIv = null;
          let hardTo = null;
          let compareTo = null;
          let bestV4 = null;
          let bestV6 = null;
          const finish = (val) => {
            if (settled) return;
            settled = true;
            if (pollIv) clearInterval(pollIv);
            if (hardTo) clearTimeout(hardTo);
            if (compareTo) clearTimeout(compareTo);
            resolve(val);
          };
          const emitBest = () => {
            if (!bestV4 && !bestV6) return finish(null);
            let winner = bestV6 || bestV4;
            if (bestV4 && bestV6) {
              const r4 = bestV4.rttMs != null ? bestV4.rttMs : 9999;
              const r6 = bestV6.rttMs != null ? bestV6.rttMs : 9999;
              winner = (r6 <= r4 + 5) ? bestV6 : bestV4;
            }
            finish({
              ok: true,
              isV6: winner.isV6,
              rttMs: winner.rttMs,
              v4RttMs: bestV4 ? bestV4.rttMs : null,
              v6RttMs: bestV6 ? bestV6.rttMs : null,
              preferredFamily: winner.isV6 ? "ipv6" : "ipv4",
            });
          };
          const checkStats = async () => {
            if (settled || !pc || pc.connectionState === "closed") return;
            try {
              const st = await pc.getStats();
              const lcMap = new Map();
              const rcMap = new Map();
              st.forEach((r) => {
                if (r.type === "local-candidate") lcMap.set(r.id, r);
                else if (r.type === "remote-candidate") rcMap.set(r.id, r);
              });
              st.forEach((r) => {
                if (r.type === "candidate-pair" && (r.state === "succeeded" || Number(r.responsesReceived || 0) > 0)) {
                  const lc = lcMap.get(r.localCandidateId);
                  const rc = rcMap.get(r.remoteCandidateId);
                  const lt = (lc && lc.candidateType) || "";
                  const rt = (rc && rc.candidateType) || "";
                  if (lt !== "relay" && rt !== "relay") {
                    const lAddr = (lc && (lc.address || lc.ip)) || "";
                    const rAddr = (rc && (rc.address || rc.ip)) || "";
                    const isV6 = lAddr.indexOf(":") !== -1 || rAddr.indexOf(":") !== -1;
                    const rttMs = typeof r.currentRoundTripTime === "number"
                      ? Math.round(r.currentRoundTripTime * 1000)
                      : null;
                    const cand = { isV6, rttMs };
                    if (isV6) {
                      if (!bestV6 || (rttMs != null && (bestV6.rttMs == null || rttMs < bestV6.rttMs))) bestV6 = cand;
                    } else {
                      if (!bestV4 || (rttMs != null && (bestV4.rttMs == null || rttMs < bestV4.rttMs))) bestV4 = cand;
                    }
                  }
                }
              });
              if (bestV4 && bestV6) {
                emitBest();
              } else if ((bestV4 || bestV6) && !compareTo) {
                compareTo = setTimeout(emitBest, 260);
              }
            } catch (_se) {}
          };
          pc.oniceconnectionstatechange = () => {
            if (pc.iceConnectionState === "connected" || pc.iceConnectionState === "completed") {
              checkStats();
            }
          };
          pollIv = setInterval(checkStats, 200);
          hardTo = setTimeout(emitBest, 3200);
        });

        let finalResult = result;
        let hit = Boolean(finalResult && finalResult.ok);
        if (!hit && canProbeDirect() && lanHelperInfo && lanHelperInfo.available) {
          try {
            const hpHdrs = {};
            if (window.__LP_LOCAL_HELPER_NODE_ID__) hpHdrs["X-LP-Local-Helper"] = String(window.__LP_LOCAL_HELPER_NODE_ID__);
            const hpResp = await fetch(`/lp-api/nodes/${encodeURIComponent(nodeId)}/helper-punch-test`, {
              method: "POST",
              credentials: "same-origin",
              cache: "no-store",
              headers: hpHdrs,
            });
            const hpData = hpResp && hpResp.ok ? await hpResp.json().catch(() => null) : null;
            if (hpData && hpData.ok) {
              const hpMap = {
                ipv6_direct: "IPv6协同",
                upnp_mapped: "UPnP协同",
                lan_direct: "局域网协同",
                stun_direct: "直连协同",
                stride_predict: "步长预测",
                pba_window: "PBA块",
                birthday_collision: "多端口概率",
              };
              finalResult = {
                ok: true,
                isHelper: true,
                method: hpData.method || "helper",
                methodLabel: hpMap[hpData.method] || "协同穿透",
                rttMs: hpData.rtt_ms != null ? Math.round(Number(hpData.rtt_ms)) : null,
              };
              hit = true;
            }
          } catch (_hpe) {}
        }
        if (window.__LP_ICE_DIAG__ && window.__LP_ICE_DIAG__.recordUpgradeProbe) {
          window.__LP_ICE_DIAG__.recordUpgradeProbe(hit);
        }
        if (hit && canProbeDirect()) {
          diag.record("p2p_probe_succeeded", finalResult);
          showUpgradePill(finalResult);
        }
        return finalResult;
      } catch (_pe) {
        return null;
      } finally {
        probeInFlight = false;
        if (pc) {
          try { pc.close(); } catch (_ce) {}
        }
      }
    }

    function canProbeDirect() {
      return !window.__LP_KICKED__ && (detectedStreamTransport === "relay" || detectedStreamTransport === "ws") &&
        window.__LP_MODE_PROFILES__?.getMode() === "fps";
    }

    function scheduleNextProbe(delayMs) {
      if (probeTimer !== null) clearTimeout(probeTimer);
      probeTimer = null;
      if (!canProbeDirect()) return;
      const delay = delayMs ?? PROBE_SCHEDULE_MS[probeStep];
      probeTimer = setTimeout(async () => {
        probeTimer = null;
        if (!canProbeDirect()) return;
        if (!isUpgradeCooldownActive() && !upgradePillEl && !probeInFlight) {
          probeStep = Math.min(probeStep + 1, PROBE_SCHEDULE_MS.length - 1);
          await runDirectP2PProbeOnce();
        }
        if (probeTimer === null) scheduleNextProbe();
      }, delay);
    }

    // 3-KPI Duration Accounting + Host Network Epoch Watcher (works even when HUD is hidden!)
    setInterval(async () => {
      if (window.__LP_KICKED__) return;
      const now = Date.now();
      const dtSecs = (now - lastDurTickAt) / 1000;
      lastDurTickAt = now;
      if (!detectedStreamTransport) {
        const probed = await probeTransportKind();
        if (probed) detectedStreamTransport = probed;
      }
      if (!canProbeDirect()) {
        if (probeTimer !== null) clearTimeout(probeTimer);
        probeTimer = null;
        probeStep = 0;
        removeUpgradePill();
      } else if (probeTimer === null && !probeInFlight) {
        scheduleNextProbe();
      }
      if (detectedStreamTransport && window.__LP_ICE_DIAG__ && typeof window.__LP_ICE_DIAG__.addDuration === "function") {
        window.__LP_ICE_DIAG__.addDuration(detectedStreamTransport, dtSecs);
        if ((now - lastFlushAt) >= 30000) {
          lastFlushAt = now;
          window.__LP_ICE_DIAG__.flushDuration(false);
        }
      }
      // If currently on relay/ws, poll host net_epoch every ~30s to detect host IPv6/UPnP recovery
      if ((detectedStreamTransport === "relay" || detectedStreamTransport === "ws") && (now - lastFlushAt) < 3000) {
        try {
          const r = await fetch(`/lp-api/nodes/${encodeURIComponent(nodeId)}/lan-info`, { credentials: "same-origin", cache: "no-store" });
          if (r.ok) {
            const d = await r.json();
            if (d && d.ok && typeof d.net_epoch === "number") {
              if (lastKnownEpoch > 0 && d.net_epoch > lastKnownEpoch) {
                clearUpgradeCooldown();
                probeStep = 0;
                scheduleNextProbe(1000);
              }
              lastKnownEpoch = d.net_epoch;
            }
          }
        } catch (_ne) {}
      }
    }, 2000);

    // Re-trigger immediate P2P probe on browser network change (e.g. Wi-Fi <-> 5G switch)
    window.addEventListener("online", () => {
      if (detectedStreamTransport === "relay" || detectedStreamTransport === "ws") {
        clearUpgradeCooldown();
        probeStep = 0;
        scheduleNextProbe(1500);
      }
    });
    if (navigator.connection && typeof navigator.connection.addEventListener === "function") {
      try {
        navigator.connection.addEventListener("change", () => {
          if (detectedStreamTransport === "relay" || detectedStreamTransport === "ws") {
            clearUpgradeCooldown();
            probeStep = 0;
            scheduleNextProbe(2000);
          }
        });
      } catch (_ce) {}
    }

    window.__LP_P2P_UPGRADER__ = {
      probeNow: runDirectP2PProbeOnce,
      setAutoUpgrade: function (enabled) {
        try { localStorage.setItem("lp_p2p_auto_upgrade", enabled ? "1" : "0"); } catch (_e) {}
      },
      isAutoUpgrade: function () {
        try { return localStorage.getItem("lp_p2p_auto_upgrade") === "1"; } catch (_e) { return false; }
      },
    };
    scheduleNextProbe(PROBE_SCHEDULE_MS[0]);
  })();

  // ==================== Layer 2 & 3: Bottleneck Analyzer, Scheme E ABR, Scheme H Bufferbloat & Diagnostics UI ====================
  // v2 key resets legacy opt-in because Sunshine /api/runtime/bitrate can stall NVENC HEVC streams
  const ABR_STORAGE_KEY = "lp_abr_enabled_v2";
  try { localStorage.removeItem("lp_abr_enabled"); } catch (_e) {}
  const mNodeDiag = location.pathname.match(/^\/n\/([^/]+)\//);
  const DIAG_NODE_ID = mNodeDiag ? decodeURIComponent(mNodeDiag[1]) : "";
  const DIAG_IS_LAN = /^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.|127\.|localhost$)/i.test(location.hostname || "");

  function readConfiguredBitrateKbps() {
    try {
      const cfg = JSON.parse(localStorage.getItem("mlSettings") || "{}");
      const b = Number(cfg && cfg.bitrate);
      if (Number.isFinite(b) && b >= 500) return Math.round(b);
    } catch (_e) {}
    return DIAG_IS_LAN ? 15000 : 5000;
  }

  function isAbrEnabled() {
    try {
      const raw = localStorage.getItem(ABR_STORAGE_KEY);
      if (raw === "1") return true;
      if (raw === "0") return false;
    } catch (_e) {}
    return false; // Opt-in only: never silently throttle user's configured 5M/15M stream bitrate
  }

  const abrState = {
    enabled: isAbrEnabled(),
    active: false,
    tripped: false,
    tripReason: "",
    baseKbps: readConfiguredBitrateKbps(),
    currentKbps: readConfiguredBitrateKbps(),
    badStreak: 0,
    goodStreak: 0,
    lastAdjustAt: 0,
    preAdjustRtt: 0,
    severeP2PStreak: 0,
    steppedTestRunning: false,
  };

  let baselineRttMs = null;
  let latestMetrics = null;
  let latestAnalysis = null;
  let latestBenchResult = null;
  let latestSteppedResults = [];
  let diagModalEl = null;
  let turnFallbackPillEl = null;
  let turnFallbackDismissedAt = 0;

  let p2pCeilingBoosted = false;
  function maybeUnlockP2PBitrateCeiling() {
    if (p2pCeilingBoosted || !DIAG_NODE_ID || DIAG_IS_LAN) return;
    const afkOn = Boolean(window.__LP_AFK_STATE__ && window.__LP_AFK_STATE__.active);
    if (afkOn) return;
    p2pCeilingBoosted = true;
    // Wait briefly so Hub records `transport="p2p"` on the active stream slot before unlocking relay bitrate cap
    setTimeout(async () => {
      if (detectedStreamTransport !== "p2p") {
        p2pCeilingBoosted = false;
        return;
      }
      if (window.__LP_AFK_STATE__ && window.__LP_AFK_STATE__.active) return;
      try {
        const mpApi = window.__LP_MODE_PROFILES__;
        let sunMax = 0;
        let p2pTarget = 0;
        const r = await fetch(`/lp-api/nodes/${encodeURIComponent(DIAG_NODE_ID)}/sunshine/coupled`, {
          credentials: "same-origin",
          cache: "no-store",
        });
        if (r && r.ok) {
          const j = await r.json().catch(() => null);
          if (j && j.ok && j.bitrate_limits) {
            if (mpApi && mpApi.setBackendLimits) mpApi.setBackendLimits(j.bitrate_limits);
            sunMax = Number(j.bitrate_limits.sunshine_max_kbps || 0);
          }
        }
        if (mpApi) {
          const profs = mpApi.loadProfiles();
          p2pTarget = Number((profs && profs.p2p && profs.p2p.bitrate) || 0);
        }
        const curCfgKbps = readConfiguredBitrateKbps();
        // When running over true P2P, align to the user's P2P sub-mode bitrate (capped at 40000 Kbps)
        const desiredP2P = Math.min(40000, p2pTarget >= 1000 ? p2pTarget : curCfgKbps);
        const targetKbps = sunMax >= 1000 ? Math.min(sunMax, desiredP2P) : desiredP2P;
        if (Math.abs(targetKbps - curCfgKbps) > 500) {
          const res = await postSunshineRuntimeBitrate(targetKbps);
          if (res && res.ok) {
            abrState.baseKbps = targetKbps;
            abrState.currentKbps = targetKbps;
            diag.record("p2p_bitrate_unlocked", { kbps: targetKbps, sunMax });
          }
        }
      } catch (_e) {}
    }, 1500);
  }

  let relayCeilingAligned = false;
  function maybeAlignRelayBitrateCeiling() {
    if (relayCeilingAligned || !DIAG_NODE_ID || DIAG_IS_LAN) return;
    if (window.__LP_AFK_STATE__ && window.__LP_AFK_STATE__.active) return;
    relayCeilingAligned = true;
    setTimeout(async () => {
      if (detectedStreamTransport !== "relay") {
        relayCeilingAligned = false;
        return;
      }
      if (window.__LP_AFK_STATE__ && window.__LP_AFK_STATE__.active) return;
      try {
        const mpApi = window.__LP_MODE_PROFILES__;
        if (!mpApi || mpApi.getMode() !== "fps") return;
        const profs = mpApi.loadProfiles();
        const relayTarget = Math.min(25000, Math.max(1000, Number((profs && profs.fps && profs.fps.bitrate) || 15000)));
        const curCfgKbps = readConfiguredBitrateKbps();
        if (curCfgKbps > relayTarget + 500 || curCfgKbps > 25000) {
          const res = await postSunshineRuntimeBitrate(relayTarget);
          if (res && res.ok) {
            abrState.baseKbps = relayTarget;
            abrState.currentKbps = relayTarget;
            diag.record("relay_bitrate_aligned", { kbps: relayTarget });
          }
        }
      } catch (_e) {}
    }, 1200);
  }

  function postSunshineRuntimeBitrate(kbps) {
    const val = Math.max(1000, Math.min(200000, Math.round(Number(kbps) || 8000)));
    if (!DIAG_NODE_ID) return Promise.resolve({ ok: false });
    const url = DIAG_IS_LAN
      ? `${location.protocol}//${location.hostname}:${(Number(location.port) || 8091) + 1}/lp-api/bitrate`
      : `/lp-api/nodes/${encodeURIComponent(DIAG_NODE_ID)}/bitrate`;
    return fetch(url, {
      method: "POST",
      credentials: DIAG_IS_LAN ? "omit" : "same-origin",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ bitrate_kbps: val }),
    })
      .then((r) => (r.ok ? r.json().catch(() => ({ ok: true })) : { ok: false }))
      .catch(() => ({ ok: false }));
  }

  function classifyNetworkBottleneck(m, targetKbps, baseRtt) {
    const targetMbps = (targetKbps || 8000) / 1000;
    const actualMbps = m.mbps != null ? m.mbps : 0;
    const loss = m.lossPct != null ? m.lossPct : 0;
    const rtt = m.rttMs != null ? m.rttMs : 0;
    const jitter = m.jitterMs != null ? m.jitterMs : 0;
    const jbMs = m.jitterBufMs != null ? m.jitterBufMs : 0;
    const decodeMs = m.decodeMs != null ? m.decodeMs : 0;
    const rttDelta = (baseRtt != null && m.rttMs != null) ? Math.max(0, rtt - baseRtt) : 0;

    // Conservative 75% safe bitrate rule (Scheme H)
    const safeRecMbps = actualMbps > 1
      ? Math.max(2, Math.min(targetMbps, Math.round(actualMbps * 0.78 * 2) / 2))
      : Math.max(2, Math.round(targetMbps * 0.75 * 2) / 2);

    if (loss >= 3.0 && targetMbps >= 5 && actualMbps > 0.5 && actualMbps < targetMbps * 0.72 && rttDelta < 25) {
      return {
        code: "udp_throttled",
        grade: "较差",
        gradeCls: "lp-bad",
        cause: "疑似 UDP 吞吐量受限（高丢包且 RTT 未明显暴涨）",
        recMbps: safeRecMbps,
        advice: "建议运行「阶梯码率压测」或「HTTPS vs UDP 对比」，或尝试切换 IPv6 / TURN 路径",
      };
    }
    if (rttDelta >= 18 && (loss >= 0.5 || jitter >= 8 || jbMs >= 45)) {
      return {
        code: "bufferbloat",
        grade: "一般",
        gradeCls: "lp-warn",
        cause: `上行缓冲膨胀 / 码率超出上行余量（RTT 较基线 +${Math.round(rttDelta)}ms，丢包 ${loss.toFixed(1)}%）`,
        recMbps: safeRecMbps,
        advice: `当前目标码率已触发家宽上行队列积压，建议在串流前「设置 → 帧速模式 → P2P」将码率固定调至 ${safeRecMbps} Mbps（比动态 ABR 更稳定跟手）`,
      };
    }
    if (loss >= 2.0 || (jitter >= 18 && rttDelta >= 18)) {
      return {
        code: "congestion",
        grade: "较差",
        gradeCls: "lp-bad",
        cause: `网络拥塞或跨网抖动（丢包 ${loss.toFixed(1)}%，抖动 ${jitter.toFixed(1)}ms）`,
        recMbps: safeRecMbps,
        advice: "建议开启智能动态码率降码稳帧，或在体验优先模式下测试备用链路",
      };
    }
    if (loss >= 0.8 || jbMs >= 65) {
      return {
        code: "packet_loss_jb",
        grade: "一般",
        gradeCls: "lp-warn",
        cause: `链路偶发丢包或重传缓冲偏高（丢包 ${loss.toFixed(1)}%，抖动缓冲 ${jbMs.toFixed(0)}ms）`,
        recMbps: (rttDelta >= 15 || loss >= 1.0) ? safeRecMbps : Math.round(targetMbps * 10) / 10,
        advice: `网络存在丢包触发 NACK 重传缓冲，建议将 P2P 码率降至 ${safeRecMbps} Mbps 以消除重传卡顿`,
      };
    }
    if (decodeMs >= 14 || (m.dropped >= 4 && loss < 0.5 && jbMs < 50)) {
      return {
        code: "decoder_slow",
        grade: "一般",
        gradeCls: "lp-warn",
        cause: `控制端解码耗时偏高（${decodeMs.toFixed(1)}ms / 丢帧 ${m.dropped}）`,
        recMbps: Math.round(targetMbps * 10) / 10,
        advice: "网络链路正常，建议改用硬件解码（H.264/HEVC）或降低分辨率/帧率",
      };
    }
    if (m.routeKind === "turn" || m.routeKind === "ws") {
      return {
        code: "relay_limited",
        grade: loss < 0.5 && rtt < 70 ? "良好" : "一般",
        gradeCls: loss < 0.5 && rtt < 70 ? "lp-good" : "lp-warn",
        cause: m.routeKind === "ws" ? "当前走 WSS 443 回退隧道" : "当前经云端 TURN 中转",
        recMbps: Math.round(targetMbps * 10) / 10,
        advice: "后台正周期性探测直连，可用时将提示一键升级 P2P",
      };
    }
    if (loss < 0.2 && jitter < 6 && rttDelta < 15) {
      return {
        code: "excellent",
        grade: "优秀",
        gradeCls: "lp-good",
        cause: "暂未发现异常",
        recMbps: Math.round(targetMbps * 10) / 10,
        advice: "链路健康，适合当前高码率低延迟串流",
      };
    }
    return {
      code: "good",
      grade: "良好",
      gradeCls: "lp-good",
      cause: "轻微波动，整体稳定",
      recMbps: Math.round(targetMbps * 10) / 10,
      advice: "保持当前设置即可",
    };
  }

  function showTurnQualityFallbackPill(analysis) {
    if (turnFallbackPillEl || window.__LP_KICKED__) return;
    if (turnFallbackDismissedAt && (Date.now() - turnFallbackDismissedAt) < 180000) return;
    const pill = document.createElement("div");
    pill.id = "lp-turn-fallback-pill";
    pill.setAttribute("data-lp-popup", "1");
    const hudEl = document.getElementById("lp-stats-hud");
    let topPx = 12;
    if (hudEl && hudEl.classList.contains("visible")) {
      const rect = hudEl.getBoundingClientRect();
      if (rect && rect.height > 0) topPx = Math.round(rect.bottom + 10);
    }
    pill.style.cssText =
      `position:fixed;top:${topPx}px;left:50%;transform:translateX(-50%);z-index:10064;` +
      "display:flex;align-items:center;gap:8px;padding:6px 12px;border-radius:999px;" +
      "background:rgba(120,53,15,0.92);border:1px solid rgba(251,191,36,0.65);color:#fef3c7;" +
      "font:600 12px/1.3 -apple-system,BlinkMacSystemFont,'Segoe UI','Microsoft YaHei',sans-serif;" +
      "box-shadow:0 8px 24px rgba(0,0,0,0.45);cursor:auto !important;";
    const txt = document.createElement("span");
    txt.textContent = `⚠ P2P 链路严重受限 (${analysis.code === "udp_throttled" ? "疑似UDP限速" : "持续高丢包"})`;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = "尝试 TURN 中转";
    btn.style.cssText =
      "border:0;border-radius:999px;padding:4px 10px;background:#f59e0b;color:#451a03;" +
      "font-weight:700;font-size:11.5px;cursor:pointer !important;";
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (window.__LP_ICE_STRATEGY__ && typeof window.__LP_ICE_STRATEGY__.triggerTurnQualityFallback === "function") {
        window.__LP_ICE_STRATEGY__.triggerTurnQualityFallback();
      }
    });
    const xBtn = document.createElement("button");
    xBtn.type = "button";
    xBtn.textContent = "✕";
    xBtn.style.cssText = "border:0;background:transparent;color:#fde68a;font-size:12px;padding:2px 4px;cursor:pointer !important;";
    xBtn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      turnFallbackDismissedAt = Date.now();
      if (turnFallbackPillEl && turnFallbackPillEl.parentNode) turnFallbackPillEl.parentNode.removeChild(turnFallbackPillEl);
      turnFallbackPillEl = null;
    });
    ["mousedown", "mouseup", "pointerdown", "pointerup", "touchstart", "touchend", "click"].forEach((evName) => {
      pill.addEventListener(evName, (ev) => ev.stopPropagation(), evName.startsWith("touch") ? { passive: true } : false);
    });
    pill.appendChild(txt);
    pill.appendChild(btn);
    pill.appendChild(xBtn);
    (document.body || document.documentElement).appendChild(pill);
    turnFallbackPillEl = pill;
  }

  function onSampleQualityUpdate(m) {
    latestMetrics = m;
    if (m.rttMs != null && m.rttMs > 0 && m.rttMs < 2000) {
      if (baselineRttMs == null || m.rttMs < baselineRttMs) {
        baselineRttMs = m.rttMs;
      } else {
        // Slowly drift baseline up slightly (0.5%/s) so route shifts don't pin an obsolete minimum forever
        baselineRttMs = baselineRttMs * 0.995 + m.rttMs * 0.005;
      }
    }
    const targetKbps = abrState.active ? abrState.currentKbps : abrState.baseKbps;
    latestAnalysis = classifyNetworkBottleneck(m, targetKbps, baselineRttMs);
    if (diagModalEl && diagModalEl.classList.contains("open")) {
      renderNetDiagModalBody();
    }

    // Scheme E: Experimental Adaptive Bitrate with strict settle grace period & freeze circuit-breaker
    // (Sunshine /api/runtime/bitrate reconfigures NVENC HEVC and can stall WebRTC decoding; never loop!)
    const afkOn = Boolean(window.__LP_AFK_STATE__ && window.__LP_AFK_STATE__.active);
    if (abrState.enabled && !abrState.tripped && !afkOn && !abrState.steppedTestRunning && DIAG_NODE_ID && m.routeKind !== "ws") {
      const now = Date.now();
      const sinceAdj = abrState.lastAdjustAt > 0 ? (now - abrState.lastAdjustAt) : 1e9;
      const loss = m.lossPct != null ? m.lossPct : 0;
      const jitter = m.jitterMs != null ? m.jitterMs : 0;
      const jbMs = m.jitterBufMs != null ? m.jitterBufMs : 0;
      const rttDelta = (baselineRttMs != null && m.rttMs != null) ? Math.max(0, m.rttMs - baselineRttMs) : 0;

      // Circuit breaker: if calling /api/runtime/bitrate caused HEVC decode freeze or RTT spike within 1.5..6s, trip & halt ABR!
      if (sinceAdj >= 1500 && sinceAdj <= 6000) {
        const decodeFrozen = (m.mbps != null && m.mbps > 0.4) && (m.fps == null || m.fps < 5 || m.decodeMs == null);
        const rttSpiked = (m.rttMs != null && abrState.preAdjustRtt > 0 && (m.rttMs - abrState.preAdjustRtt) >= 28);
        if (decodeFrozen || rttSpiked) {
          abrState.tripped = true;
          abrState.tripReason = "检测到编码器动态改码率引起画面停顿/延迟飙升，已自动熔断暂停本次会话 ABR";
          abrState.badStreak = 0;
          diag.record("abr_circuit_breaker", { fps: m.fps, rttMs: m.rttMs, preRtt: abrState.preAdjustRtt });
        }
      }

      // 10s post-adjust settle grace period: ignore residual encoder reset bursts
      if (!abrState.tripped && sinceAdj >= 10000) {
        const curMbps = abrState.currentKbps / 1000;
        const isBloat = rttDelta >= 22 && (loss >= 0.8 || jitter >= 10 || jbMs >= 50);
        const isSevere = loss >= 5.0 || (rttDelta >= 45 && (loss >= 1.0 || jitter >= 12));
        const isBad = loss >= 3.0 || isBloat;

        if (isBad) {
          abrState.badStreak += 1;
          abrState.goodStreak = 0;
          // One-way emergency downscale with 25s minimum cooldown (never repeatedly reconfigure encoder!)
          if (abrState.badStreak >= 4 && sinceAdj >= 25000) {
            let nextKbps = Math.round(abrState.currentKbps * (isSevere ? 0.72 : 0.8));
            if ((isSevere || isBloat) && m.mbps != null && m.mbps >= 4.0 && m.mbps < curMbps * 0.85) {
              nextKbps = Math.min(nextKbps, Math.max(4000, Math.round(m.mbps * 820)));
            }
            nextKbps = Math.max(2000, Math.min(abrState.baseKbps, nextKbps));
            if (nextKbps < abrState.currentKbps - 500) {
              abrState.preAdjustRtt = m.rttMs != null ? m.rttMs : (baselineRttMs || 0);
              abrState.currentKbps = nextKbps;
              abrState.active = true;
              abrState.lastAdjustAt = now;
              abrState.badStreak = 0;
              diag.record("abr_downscale", { kbps: nextKbps, loss: Number(loss.toFixed(2)), rttDelta: Math.round(rttDelta), jbMs: Math.round(jbMs) });
              postSunshineRuntimeBitrate(nextKbps);
            }
          }
        } else {
          abrState.badStreak = 0;
        }
      }
    }

    // Scheme I: Quality-first fallback prompt when P2P stays severely throttled/congested
    const connPref = (window.__LP_ICE_STRATEGY__ && window.__LP_ICE_STRATEGY__.getConnPreference)
      ? window.__LP_ICE_STRATEGY__.getConnPreference()
      : "p2p_prefer";
    if (connPref === "quality_first" && !DIAG_IS_LAN && m.routeKind === "p2p" && (latestAnalysis.code === "udp_throttled" || (m.lossPct != null && m.lossPct > 8))) {
      abrState.severeP2PStreak += 1;
      if (abrState.severeP2PStreak >= 10) {
        showTurnQualityFallbackPill(latestAnalysis);
      }
    } else {
      abrState.severeP2PStreak = 0;
    }
  }

  async function runHttpsVsUdpBenchmark() {
    if (!DIAG_NODE_ID || DIAG_IS_LAN) {
      return { error: "仅公网/云端会话支持 HTTPS 对比测速" };
    }
    const pingUrl = `/lp-api/nodes/${encodeURIComponent(DIAG_NODE_ID)}/net-diag/ping`;
    const dlUrl = `/lp-api/nodes/${encodeURIComponent(DIAG_NODE_ID)}/net-diag/download?bytes=2097152`;

    // 1. Measure Idle RTT (3 pings)
    const idleRtts = [];
    for (let i = 0; i < 3; i++) {
      const t0 = performance.now();
      const r = await fetch(pingUrl, { credentials: "same-origin", cache: "no-store" });
      if (r.ok) idleRtts.push(performance.now() - t0);
    }
    const idleRttMs = idleRtts.length ? Math.round(idleRtts.reduce((a, b) => a + b, 0) / idleRtts.length) : null;

    // 2. Download 2MB incompressible HTTPS stream while sampling Loaded RTT concurrently (Bufferbloat!)
    const loadedRtts = [];
    let dlDone = false;
    const loadPingLoop = (async () => {
      while (!dlDone && loadedRtts.length < 4) {
        const t0 = performance.now();
        try {
          const r = await fetch(pingUrl, { credentials: "same-origin", cache: "no-store" });
          if (r.ok) loadedRtts.push(performance.now() - t0);
        } catch (_e) {}
        await new Promise((res) => setTimeout(res, 150));
      }
    })();

    const tStart = performance.now();
    const dlResp = await fetch(dlUrl, { credentials: "same-origin", cache: "no-store" });
    const buf = dlResp.ok ? await dlResp.arrayBuffer() : null;
    const dtSec = Math.max(0.05, (performance.now() - tStart) / 1000);
    dlDone = true;
    await loadPingLoop;

    const httpsMbps = buf ? Math.round(((buf.byteLength * 8) / (dtSec * 1e6)) * 10) / 10 : null;
    const loadedRttMs = loadedRtts.length ? Math.round(Math.max(...loadedRtts)) : null;
    const bufferbloatMs = (idleRttMs != null && loadedRttMs != null) ? Math.max(0, loadedRttMs - idleRttMs) : null;
    const udpMbps = latestMetrics && latestMetrics.mbps != null ? Math.round(latestMetrics.mbps * 10) / 10 : null;

    let verdict = "链路正常";
    if (httpsMbps != null && udpMbps != null && httpsMbps >= 20 && udpMbps < httpsMbps * 0.35 && latestMetrics && (latestMetrics.lossPct || 0) >= 3) {
      verdict = "疑似 UDP 路径存在吞吐量限制（HTTPS 远高于 WebRTC UDP）";
    } else if (bufferbloatMs != null && bufferbloatMs >= 50) {
      verdict = `检测到明显缓冲膨胀（负载 RTT +${bufferbloatMs}ms），建议控制码率在可用带宽 75% 以内`;
    }
    const safeRecKbps = httpsMbps != null ? Math.max(2000, Math.round(httpsMbps * 750)) : abrState.baseKbps;
    latestBenchResult = { httpsMbps, udpMbps, idleRttMs, loadedRttMs, bufferbloatMs, verdict, safeRecKbps };

    fetch(`/lp-api/nodes/${encodeURIComponent(DIAG_NODE_ID)}/net-diag/report`, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        https_mbps: httpsMbps,
        udp_mbps: udpMbps,
        idle_rtt_ms: idleRttMs,
        loaded_rtt_ms: loadedRttMs,
        bufferbloat_ms: bufferbloatMs,
        bottleneck: latestAnalysis ? latestAnalysis.code : "unknown",
        recommended_kbps: safeRecKbps,
      }),
    }).catch(() => {});

    return latestBenchResult;
  }

  async function runSteppedBitrateTest(onProgress) {
    if (!DIAG_NODE_ID || abrState.steppedTestRunning) return [];
    const stepsMbps = [2, 5, 10, 15, 20];
    const restoreKbps = abrState.baseKbps;
    abrState.steppedTestRunning = true;
    latestSteppedResults = [];
    try {
      for (let i = 0; i < stepsMbps.length; i++) {
        const targetM = stepsMbps[i];
        await postSunshineRuntimeBitrate(targetM * 1000);
        if (typeof onProgress === "function") onProgress(`正在压测 ${targetM} Mbps (${i + 1}/${stepsMbps.length})…`);
        await new Promise((res) => setTimeout(res, 2400));
        const cur = latestMetrics || {};
        const row = {
          target_mbps: targetM,
          actual_mbps: cur.mbps != null ? Math.round(cur.mbps * 100) / 100 : 0,
          loss_pct: cur.lossPct != null ? Math.round(cur.lossPct * 10) / 10 : 0,
          rtt_ms: cur.rttMs != null ? Math.round(cur.rttMs) : 0,
        };
        latestSteppedResults.push(row);
        if (typeof onProgress === "function") onProgress();
        // Early stop if severe packet loss (>18%) to avoid freezing stream
        if (row.loss_pct >= 18) break;
      }
    } finally {
      abrState.steppedTestRunning = false;
      await postSunshineRuntimeBitrate(restoreKbps);
    }

    // Compute highest clean step & 75% safe recommendation
    let bestCleanM = 2;
    for (const r of latestSteppedResults) {
      if (r.loss_pct < 1.5 && r.actual_mbps >= r.target_mbps * 0.7) {
        bestCleanM = r.target_mbps;
      }
    }
    const recKbps = Math.max(2000, Math.round(bestCleanM * 800));
    if (!DIAG_IS_LAN) {
      fetch(`/lp-api/nodes/${encodeURIComponent(DIAG_NODE_ID)}/net-diag/report`, {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          bottleneck: latestAnalysis ? latestAnalysis.code : "stepped_test",
          recommended_kbps: recKbps,
          stepped_results: latestSteppedResults,
        }),
      }).catch(() => {});
    }
    return latestSteppedResults;
  }

  async function refreshTraversalDiagData() {
    if (!DIAG_NODE_ID && !DIAG_IS_LAN) return null;
    try {
      const url = DIAG_IS_LAN
        ? `${location.protocol}//${location.hostname}:${(Number(location.port) || 8091) + 1}/lp-api/net-diag`
        : `/lp-api/nodes/${encodeURIComponent(DIAG_NODE_ID)}/net-diag`;
      const ndHdrs = {};
      if (!DIAG_IS_LAN && window.__LP_LOCAL_HELPER_NODE_ID__) {
        ndHdrs["X-LP-Local-Helper"] = String(window.__LP_LOCAL_HELPER_NODE_ID__);
      }
      const r = await fetch(url, DIAG_IS_LAN ? { mode: "cors", cache: "no-store" } : { credentials: "same-origin", cache: "no-store", headers: ndHdrs });
      const d = r && r.ok ? await r.json().catch(() => null) : null;
      if (d && d.ok) {
        if (d.host_netcheck) {
          hostNetCheck = d.host_netcheck;
          if (typeof d.host_netcheck.nat_level === "number") hostNatLevel = d.host_netcheck.nat_level;
          if (d.host_netcheck.nat_label) hostNatLabel = String(d.host_netcheck.nat_label);
        }
        if (d.lan_helper) lanHelperInfo = d.lan_helper;
        if (d.server_relay && typeof d.server_relay === "object") {
          const sw = Number(d.server_relay.server_wss_bytes || 0);
          if (Number.isFinite(sw) && sw > trafficStats.serverConfirmedWssBytes) {
            trafficStats.serverConfirmedWssBytes = sw;
          }
          trafficStats.quotaCounted = Boolean(d.server_relay.quota_counted);
        }
      }
      return d;
    } catch (_e) {
      return null;
    }
  }

  async function runHelperPunchTest() {
    if (!DIAG_NODE_ID || DIAG_IS_LAN) {
      latestHelperPunchTest = { ok: false, error: "lan_session", message: "当前已是局域网直连，无需公网协同 NAT 穿透" };
      return latestHelperPunchTest;
    }
    const hpHdrs = {};
    if (window.__LP_LOCAL_HELPER_NODE_ID__) hpHdrs["X-LP-Local-Helper"] = String(window.__LP_LOCAL_HELPER_NODE_ID__);
    const r = await fetch(`/lp-api/nodes/${encodeURIComponent(DIAG_NODE_ID)}/helper-punch-test`, {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      headers: hpHdrs,
    });
    const d = await r.json().catch(() => ({ ok: false, error: "bad_response" }));
    latestHelperPunchTest = d;
    await refreshTraversalDiagData();
    return d;
  }

  function renderNetDiagModalBody() {
    if (!diagModalEl) return;
    const bodyEl = diagModalEl.querySelector("#lp-nd-live");
    if (!bodyEl) return;
    const m = latestMetrics || {};
    const an = latestAnalysis || { grade: "--", gradeCls: "lp-sub", cause: "采集中…", recMbps: (abrState.baseKbps / 1000).toFixed(1), advice: "" };
    const routeName = m.routeKind === "p2p"
      ? `P2P ${m.routeDetail || "UDP"}`
      : (m.routeKind === "turn" ? `TURN ${m.routeDetail || "UDP"}` : (m.routeKind === "ws" ? "WSS 443" : "--"));
    const resTxt = (m.width && m.height) ? `${m.width}×${m.height} ${m.fps != null ? Math.round(m.fps) + "FPS" : ""}` : "--";
    const tgtM = ((abrState.active ? abrState.currentKbps : abrState.baseKbps) / 1000).toFixed(1);
    const actM = m.mbps != null ? m.mbps.toFixed(1) : "--";
    const rttTxt = m.rttMs != null ? `${Math.round(m.rttMs)} ms` + (baselineRttMs != null ? ` (基线 ${Math.round(baselineRttMs)}ms)` : "") : "--";
    const jitTxt = m.jitterMs != null ? `${m.jitterMs.toFixed(1)} ms` : "--";
    const jbTxt = m.jitterBufMs != null ? `${m.jitterBufMs.toFixed(1)} ms` : "--";
    const lossTxt = m.lossPct != null ? `${m.lossPct.toFixed(2)}%` : "--";
    const decTxt = m.decodeMs != null ? `${m.decodeMs.toFixed(1)} ms` : "--";

    // NAT 0-7 & Traversal Profile Card (synced from Hub / local bridge / p2p-coordinate)
    const coordCache = window.__LP_NET_DIAG_DATA__ || {};
    const nc = hostNetCheck || coordCache.host_netcheck || {};
    const lh = lanHelperInfo || coordCache.lan_helper || {};
    const pm = (nc && nc.port_mapping) || {};
    const addrTypeMap = { public: "公网 IPv4", cgnat: "运营商 CGNAT", private_double_nat: "双层 NAT", private_nat: "私网 NAT", unknown: "--" };
    const mapBhMap = { direct_public: "无 NAT 直通", endpoint_independent: "端点无关 (稳定)", address_or_port_dependent: "目标相关 (变化)", udp_blocked: "UDP 受阻", unknown: "待测" };
    const fltBhMap = { endpoint_independent: "全放行 (EIF)", address_dependent: "地址受限 (ADF)", address_and_port_dependent: "端口受限 (APDF)", blocked: "阻断", unknown: "未知" };
    const allocMap = { preserving: "保端口", stable_mapped: "固定映射", sequential: `顺序步长 (${nc.port_stride >= 0 ? "+" : ""}${nc.port_stride || 0})`, pba_block: `PBA 端口块 (Δ${nc.port_stride || 0})`, random: "随机端口", multi_egress: "多出口 IP", unknown: "--" };
    const recMap = { prefer_ipv6: "IPv6 P2P 直连", direct_ipv4: "公网 IPv4 直连", port_mapped_ipv4: "映射端口 IPv4 直连", standard_ice: "标准 ICE 直连", helper_punch_or_ipv6: "同局域网协同穿透 / IPv6", turn_likely: "TURN / WSS 回退链路" };
    const methodMap = { ipv6_direct: "IPv6 双向穿透", upnp_mapped: "UPnP/PCP 公网映射", lan_direct: "同局域网直连", stun_direct: "STUN 直接命中", stride_predict: "NAT 步长预测命中", pba_window: "PBA 端口块命中", birthday_collision: "多端口概率穿透命中", failed: "未命中" };

    const natLbl = nc.nat_label || hostNatLabel || (hostNatLevel ? `NAT ${hostNatLevel}` : labelNat(hostNatType, hostHasV6));
    const pmProtoTxt = pm.active ? `${String(pm.protocol || "ok").toUpperCase()} (${pm.mapped_count || 0}口 · ${pm.mapping_verified ? "公网验证通过" : "内网/未验"})` : "无映射 (PCP/NAT-PMP/UPnP 不可用)";
    const v6Txt = nc.has_ipv6 || hostHasV6 ? (nc.ipv6_udp_ok !== false ? "可用 (UDP 正常)" : "有地址 (UDP 受限)") : "不可用";
    const lastP = latestHelperPunchTest || lh.last_punch || null;
    const hpLive = window.__LP_HELPER_PUNCH__ || null;
    let helperStatusTxt = "当前局域网无其他同账号在线客户端";
    let helperCls = "lp-sub";
    if (lh.available) {
      helperStatusTxt = `✅ 已发现 ${lh.helper_display_name || lh.helper_node_id} (${lh.helper_nat_label || lh.helper_nat_type || "--"})`;
      helperCls = "lp-good";
    }
    let helperPunchLine = "";
    if (lastP) {
      if (lastP.ok) {
        helperPunchLine = `<div class="nd-row"><span class="nd-k">协同 NAT 穿透实测</span><span class="nd-v lp-good">✅ ${methodMap[lastP.method] || lastP.method} · ${lastP.elapsed_ms}ms · ${lastP.sockets_opened}口</span></div>`;
      } else {
        helperPunchLine = `<div class="nd-row"><span class="nd-k">协同 NAT 穿透实测</span><span class="nd-v lp-warn">⚠ ${lastP.message || lastP.error || "未命中，已保留 TURN/WSS 回退链路"}</span></div>`;
      }
    } else if (hpLive) {
      helperPunchLine = `<div class="nd-row"><span class="nd-k">本次会话协同穿透</span><span class="nd-v lp-good">✅ ${methodMap[hpLive.method] || hpLive.method} (${hpLive.elapsed})</span></div>`;
    }

    const traversalHtml = `
      <div class="nd-box" id="lp-nd-traversal">
        <div class="nd-k" style="margin-bottom:5px;color:#93c5fd;font-weight:700;">🛡️ 被控端 NAT 0~7 精细诊断 & 协同穿透</div>
        <div class="nd-grid">
          <div class="nd-row"><span class="nd-k">UDP NAT 等级</span><span class="nd-v">${natLbl}</span></div>
          <div class="nd-row"><span class="nd-k">IPv4 地址类型</span><span class="nd-v">${addrTypeMap[nc.ipv4_addr_type] || "--"}${nc.multi_egress ? " (多出口)" : ""}</span></div>
          <div class="nd-row"><span class="nd-k">映射 / 过滤行为</span><span class="nd-v">${mapBhMap[nc.mapping_behavior] || "--"} / ${fltBhMap[nc.filtering_behavior] || "未知"}</span></div>
          <div class="nd-row"><span class="nd-k">端口分配特征</span><span class="nd-v">${allocMap[nc.port_allocation] || "--"}</span></div>
          <div class="nd-row"><span class="nd-k">自动端口映射</span><span class="nd-v">${pmProtoTxt}</span></div>
          <div class="nd-row"><span class="nd-k">IPv6 公网状态</span><span class="nd-v">${v6Txt}</span></div>
        </div>
        <div class="nd-row" style="margin-top:4px;"><span class="nd-k">推荐穿透策略</span><span class="nd-v lp-good">${recMap[nc.recommendation] || "--"}</span></div>
        <div class="nd-row"><span class="nd-k">局域网协同助手</span><span class="nd-v ${helperCls}">${helperStatusTxt}</span></div>
        ${helperPunchLine}
      </div>
    `;

    let benchHtml = "";
    if (latestBenchResult) {
      if (latestBenchResult.error) {
        benchHtml = `<div class="nd-box"><div class="nd-k">${latestBenchResult.error}</div></div>`;
      } else {
        benchHtml = `<div class="nd-box">
          <div class="nd-row"><span class="nd-k">HTTPS/TCP 吞吐</span><span class="nd-v">${latestBenchResult.httpsMbps ?? "--"} Mbps</span></div>
          <div class="nd-row"><span class="nd-k">当前 WebRTC 吞吐</span><span class="nd-v">${latestBenchResult.udpMbps ?? "--"} Mbps</span></div>
          <div class="nd-row"><span class="nd-k">空载 / 负载 RTT</span><span class="nd-v">${latestBenchResult.idleRttMs ?? "--"} / ${latestBenchResult.loadedRttMs ?? "--"} ms (+${latestBenchResult.bufferbloatMs ?? "--"}ms)</span></div>
          <div class="nd-row"><span class="nd-k">对比结论</span><span class="nd-v lp-warn">${latestBenchResult.verdict}</span></div>
        </div>`;
      }
    }

    let stepHtml = "";
    if (latestSteppedResults.length > 0) {
      const rows = latestSteppedResults.map((r) =>
        `<tr><td>${r.target_mbps} Mbps</td><td>${r.actual_mbps} Mbps</td><td>${r.loss_pct}%</td><td>${r.rtt_ms} ms</td></tr>`
      ).join("");
      stepHtml = `<div class="nd-box"><div class="nd-k">阶梯码率压测结果</div><table><thead><tr><th>目标</th><th>实际接收</th><th>丢包</th><th>RTT</th></tr></thead><tbody>${rows}</tbody></table></div>`;
    }

    const tf = getTrafficSnapshot();
    const tfSrvPct = tf.grandTotalBytes > 0 ? tf.serverPct.toFixed(1) : "0.0";
    const tfLocPct = tf.grandTotalBytes > 0 ? tf.localPct.toFixed(1) : "0.0";
    let tfVerdict = "等待媒体流量统计…";
    let tfVerdictCls = "lp-sub";
    if (tf.grandTotalBytes > 0) {
      if (tf.serverTotalBytes === 0) {
        tfVerdict = tf.localHelperBytes > 0
          ? "✅ 0 云端中转：全程走本地协同直连 (Helper↔Host)"
          : "✅ 0 云端中转：全程走纯 P2P / 局域网直连";
        tfVerdictCls = "lp-good";
      } else if (tf.serverPct <= 15) {
        tfVerdict = `⚡ 极少量云端中转 (${tfSrvPct}%)：仅初期/切换经服务器，当前主体已直连`;
        tfVerdictCls = "lp-good";
      } else if (tf.serverPct < 85) {
        tfVerdict = `⚠ 部分云端中转 (${tfSrvPct}%)：会话中发生过中转与直连切换`;
        tfVerdictCls = "lp-warn";
      } else {
        tfVerdict = `⚠ 主要经云端服务器中转 (${tfSrvPct}%)：当前消耗服务器带宽`;
        tfVerdictCls = "lp-bad";
      }
    }
    const quotaStatusTxt = tf.quotaCounted ? "占用云端中转配额" : "已豁免云端中转配额";
    const quotaCls = tf.quotaCounted ? "lp-warn" : "lp-good";
    const trafficHtml = `
      <div class="nd-box" id="lp-nd-traffic">
        <div class="nd-k" style="margin-bottom:5px;color:#7dd3fc;font-weight:700;">📊 流量中转明细（服务器中转 vs 本地直连/协同）</div>
        <div class="nd-meter" aria-hidden="true"><i style="width:${tfSrvPct}%"></i><i style="width:${tfLocPct}%"></i></div>
        <div class="nd-row"><span class="nd-k">服务器中转量 (云端 TURN + WSS)</span><span class="nd-v ${tf.serverTotalBytes > 0 ? "lp-warn" : "lp-good"}">${formatBytesCompact(tf.serverTotalBytes)} · ${tf.serverRelayMbps.toFixed(1)} Mbps (${tfSrvPct}%)</span></div>
        <div class="nd-row" style="font-size:11px;opacity:0.88;"><span class="nd-k">↳ 云端 TURN(UDP/TCP) / 云端 WSS</span><span class="nd-v">${formatBytesCompact(tf.serverTurnBytes)} / ${formatBytesCompact(tf.serverWssBytes)}</span></div>
        <div class="nd-row" style="margin-top:4px;"><span class="nd-k">本地直连 / 协同中转量 (P2P + Helper)</span><span class="nd-v ${tf.localTotalBytes > 0 ? "lp-good" : "lp-sub"}">${formatBytesCompact(tf.localTotalBytes)} · ${tf.localTotalMbps.toFixed(1)} Mbps (${tfLocPct}%)</span></div>
        <div class="nd-row" style="font-size:11px;opacity:0.88;"><span class="nd-k">↳ 本地协同(Helper) / 纯 P2P 直连</span><span class="nd-v">${formatBytesCompact(tf.localHelperBytes)} / ${formatBytesCompact(tf.localDirectBytes)}</span></div>
        <div class="nd-row" style="margin-top:4px;"><span class="nd-k">云端配额状态</span><span class="nd-v ${quotaCls}">${quotaStatusTxt}</span></div>
        <div style="margin-top:4px;font-size:11.5px;" class="${tfVerdictCls}">${tfVerdict}</div>
      </div>
    `;

    const curPrefCode = (window.__LP_ICE_STRATEGY__ && window.__LP_ICE_STRATEGY__.getConnPreference)
      ? window.__LP_ICE_STRATEGY__.getConnPreference()
      : "p2p_prefer";
    const prefLabels = { p2p_prefer: "直连优先", quality_first: "体验优先", p2p_only: "仅限直连" };
    const autoUpOn = (window.__LP_P2P_UPGRADER__ && typeof window.__LP_P2P_UPGRADER__.isAutoUpgrade === "function")
      ? window.__LP_P2P_UPGRADER__.isAutoUpgrade()
      : false;
    const abrLabel = abrState.tripped
      ? "ABR 已熔断暂停"
      : (abrState.enabled ? "ABR 开启(实验性)" : "ABR 关闭");
    const policySummaryHtml = `
      <div class="nd-box" id="lp-nd-policy-readonly" style="font-size:11.5px;">
        <div class="nd-row">
          <span class="nd-k">当前生效策略</span>
          <span class="nd-v" style="font-weight:600;color:#cbd5e1;">
            ${abrLabel} · ${prefLabels[curPrefCode] || curPrefCode} · 自动升P2P ${autoUpOn ? "开启" : "关闭"}
            <button type="button" id="lp-nd-toggle-abr" style="margin-left:8px;padding:1px 8px;border-radius:999px;border:1px solid rgba(148,163,184,0.45);background:transparent;color:inherit;font-size:11px;cursor:pointer;">${abrState.enabled ? "关闭 ABR" : "开启 ABR"}</button>
          </span>
        </div>
        ${abrState.tripped && abrState.tripReason ? `<div style="margin-top:4px;font-size:11px;" class="lp-warn">⚠ ${abrState.tripReason}</div>` : ""}
        <div style="margin-top:3px;font-size:11px;color:#94a3b8;">💡 推荐保持 ABR 关闭并在串流前「设置 → 帧速模式 → P2P」直接设定稳定码率，避免动态改码率导致 HEVC 短暂卡顿</div>
      </div>
    `;

    bodyEl.innerHTML = `
      <div class="nd-grid">
        <div class="nd-row"><span class="nd-k">连接方式</span><span class="nd-v">${routeName}</span></div>
        <div class="nd-row"><span class="nd-k">分辨率</span><span class="nd-v">${resTxt}</span></div>
        <div class="nd-row"><span class="nd-k">目标码率</span><span class="nd-v">${tgtM} Mbps</span></div>
        <div class="nd-row"><span class="nd-k">实际码率</span><span class="nd-v">${actM} Mbps</span></div>
        <div class="nd-row"><span class="nd-k">网络 RTT</span><span class="nd-v">${rttTxt}</span></div>
        <div class="nd-row"><span class="nd-k">网络抖动</span><span class="nd-v">${jitTxt}</span></div>
        <div class="nd-row"><span class="nd-k">丢包率</span><span class="nd-v">${lossTxt}</span></div>
        <div class="nd-row"><span class="nd-k">解码耗时</span><span class="nd-v">${decTxt}</span></div>
        <div class="nd-row"><span class="nd-k">抖动缓冲</span><span class="nd-v">${jbTxt}</span></div>
        <div class="nd-row"><span class="nd-k">推荐码率</span><span class="nd-v lp-good">${an.recMbps} Mbps</span></div>
      </div>
      ${trafficHtml}
      <div class="nd-box">
        <div class="nd-row"><span class="nd-k">网络质量</span><span class="nd-v ${an.gradeCls}">${an.grade}</span></div>
        <div class="nd-row"><span class="nd-k">瓶颈分析</span><span class="nd-v">${an.cause}</span></div>
        ${an.advice ? `<div style="margin-top:4px;font-size:11px;color:#94a3b8;">💡 ${an.advice}</div>` : ""}
      </div>
      ${traversalHtml}
      ${benchHtml}
      ${stepHtml}
      ${policySummaryHtml}
    `;
    const abrBtn = bodyEl.querySelector("#lp-nd-toggle-abr");
    if (abrBtn) {
      abrBtn.addEventListener("click", (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        if (window.__LP_ABR__ && typeof window.__LP_ABR__.setEnabled === "function") {
          window.__LP_ABR__.setEnabled(!abrState.enabled);
          renderNetDiagModalBody();
        }
      });
    }
  }

  function openNetDiagModal() {
    if (!diagModalEl) {
      const ov = document.createElement("div");
      ov.id = "lp-net-diag-modal";
      ov.setAttribute("data-lp-popup", "1");
      const curPref = (window.__LP_ICE_STRATEGY__ && window.__LP_ICE_STRATEGY__.getConnPreference)
        ? window.__LP_ICE_STRATEGY__.getConnPreference()
        : "p2p_prefer";
      ov.innerHTML = `
        <div id="lp-net-diag-card">
          <div class="nd-hdr">
            <span class="nd-title">🩺 LumiNoxe · 网络穿透与质量诊断</span>
            <button type="button" class="nd-close" id="lp-nd-close">✕</button>
          </div>
          <div id="lp-nd-live"></div>
          <div id="lp-nd-status" style="font-size:11.5px;color:#7dd3fc;margin-bottom:6px;min-height:16px;"></div>
          <div class="nd-actions">
            <button type="button" class="nd-btn" id="lp-nd-punch">⚡ 实测协同 NAT 穿透 (Helper↔Host)</button>
            <button type="button" class="nd-btn" id="lp-nd-bench">🚀 HTTPS/UDP 对比与缓冲膨胀测试</button>
            <button type="button" class="nd-btn" id="lp-nd-step">📶 阶梯码率压测 (2→20M)</button>
          </div>
        </div>
      `;
      ["keydown", "keyup", "mousedown", "mouseup", "mousemove", "pointerdown", "pointermove", "pointerup", "pointercancel", "touchend", "touchcancel", "click", "contextmenu"].forEach((evName) => {
        ov.addEventListener(evName, (ev) => ev.stopPropagation(), false);
      });
      ["touchstart", "touchmove", "wheel"].forEach((evName) => {
        ov.addEventListener(evName, (ev) => ev.stopPropagation(), { passive: true });
      });
      ov.addEventListener("click", (ev) => {
        if (ev.target === ov) ov.classList.remove("open");
      });
      ov.querySelector("#lp-nd-close").addEventListener("click", () => ov.classList.remove("open"));
      const stEl = ov.querySelector("#lp-nd-status");
      const punchBtn = ov.querySelector("#lp-nd-punch");
      const benchBtn = ov.querySelector("#lp-nd-bench");
      const stepBtn = ov.querySelector("#lp-nd-step");
      punchBtn.addEventListener("click", async () => {
        punchBtn.disabled = true;
        stEl.textContent = "正在通过云端协调同局域网 Helper 与被控端执行 3 阶梯协同穿透 (IPv6/UPnP → 步长/PBA → 多端口概率)…";
        try {
          const res = await runHelperPunchTest();
          if (res && res.ok) {
            const probesPart = res.probes_sent ? `，发包=${res.probes_sent}` : "";
            stEl.textContent = `✅ 协同 NAT 穿透成功！方式=${res.method}，耗时=${res.elapsed_ms}ms，探测端口数=${res.sockets_opened}${probesPart}`;
            if ((detectedStreamTransport === "relay" || detectedStreamTransport === "ws") &&
                window.__LP_ICE_STRATEGY__ && typeof window.__LP_ICE_STRATEGY__.triggerP2PUpgrade === "function") {
              const upBtn = document.createElement("button");
              upBtn.type = "button";
              upBtn.textContent = "🚀 立即重连升级 P2P 协同";
              upBtn.style.cssText =
                "margin-left:8px;border:0;border-radius:999px;padding:3px 10px;background:#10b981;color:#022c22;" +
                "font-weight:700;font-size:11.5px;cursor:pointer !important;";
              upBtn.addEventListener("click", (ev) => {
                ev.preventDefault();
                ev.stopPropagation();
                window.__LP_ICE_STRATEGY__.triggerP2PUpgrade(detectedStreamTransport === "ws");
              });
              stEl.appendChild(upBtn);
            }
          } else {
            stEl.textContent = `⚠ ${(res && (res.message || res.error)) || "协同 NAT 穿透未命中"}`;
          }
        } catch (_e) {
          stEl.textContent = "⚠ 协同 NAT 穿透测试请求失败";
        } finally {
          punchBtn.disabled = false;
          renderNetDiagModalBody();
        }
      });
      benchBtn.addEventListener("click", async () => {
        benchBtn.disabled = true;
        stEl.textContent = "正在测量空载 RTT、2MB HTTPS 吞吐与负载 Bufferbloat…";
        try {
          await runHttpsVsUdpBenchmark();
          stEl.textContent = "✅ HTTPS/UDP 对比与缓冲膨胀测试完成";
        } catch (_e) {
          stEl.textContent = "⚠ 测试失败，请检查网络连接";
        } finally {
          benchBtn.disabled = false;
          renderNetDiagModalBody();
        }
      });
      stepBtn.addEventListener("click", async () => {
        stepBtn.disabled = true;
        stEl.textContent = "正在按 2→5→10→15→20 Mbps 阶梯压测 Sunshine 实时链路…";
        try {
          await runSteppedBitrateTest((msg) => {
            if (msg) stEl.textContent = msg;
            renderNetDiagModalBody();
          });
          stEl.textContent = "✅ 阶梯压测完成，已自动恢复原始目标码率";
        } catch (_e) {
          stEl.textContent = "⚠ 阶梯压测中断";
        } finally {
          stepBtn.disabled = false;
          renderNetDiagModalBody();
        }
      });
      (document.body || document.documentElement).appendChild(ov);
      diagModalEl = ov;
    }
    const hudBottom = document.getElementById("lp-stats-hud")?.getBoundingClientRect().bottom || 0;
    diagModalEl.style.setProperty("--lp-diag-top", Math.max(12, Math.ceil(hudBottom) + 10) + "px");
    diagModalEl.classList.add("open");
    renderNetDiagModalBody();
    refreshTraversalDiagData().then(() => renderNetDiagModalBody());
  }

  window.__LP_ABR__ = {
    isEnabled: () => abrState.enabled,
    setEnabled: (on) => {
      abrState.enabled = Boolean(on);
      if (abrState.enabled) {
        abrState.tripped = false;
        abrState.tripReason = "";
        abrState.badStreak = 0;
      } else {
        // Do NOT call postSunshineRuntimeBitrate when disabling ABR (avoids triggering another HEVC encoder stall!)
        abrState.active = false;
        abrState.badStreak = 0;
      }
      try { localStorage.setItem(ABR_STORAGE_KEY, abrState.enabled ? "1" : "0"); } catch (_e) {}
    },
    getState: () => Object.assign({}, abrState),
  };

  window.__LP_NET_DIAG__ = {
    open: openNetDiagModal,
    close: () => { if (diagModalEl) diagModalEl.classList.remove("open"); },
    classify: classifyNetworkBottleneck,
    runHelperPunchTest,
    refreshTraversalDiagData,
    runBenchmark: runHttpsVsUdpBenchmark,
    runSteppedTest: runSteppedBitrateTest,
    getSnapshot: () => ({
      metrics: latestMetrics,
      analysis: latestAnalysis,
      baselineRttMs,
      bench: latestBenchResult,
      stepped: latestSteppedResults,
      hostNetCheck,
      lanHelperInfo,
      helperPunchTest: latestHelperPunchTest,
      helperPunchLive: window.__LP_HELPER_PUNCH__ || null,
      traffic: getTrafficSnapshot(),
    }),
  };

  if (window.LumiNoxePlugins) {
    window.LumiNoxePlugins.register({
      id: "stats_hud",
      icon: "📊",
      scope: "stream",
      order: 40,
      defaultEnabled: true,
      name: {
        "zh-CN": "实时性能浮窗",
        "zh-TW": "即時效能浮窗",
        en: "Realtime Stats HUD",
        ja: "リアルタイム性能HUD",
      },
      desc: {
        "zh-CN": "顶部显示 FPS、延迟、码率、P2P/TURN 链路与多端会话租约",
        "zh-TW": "頂部顯示 FPS、延遲、碼率、P2P/TURN 鏈路與工作階段租約",
        en: "Top bar HUD for FPS, RTT, bitrate, P2P/TURN path & lease",
        ja: "FPS・遅延・ビットレート・P2P/TURN経路を上部表示",
      },
      setup: function () {
        applyStatsPluginEnabled(true);
        startStatsHud();
      },
      teardown: function () {
        applyStatsPluginEnabled(false);
      },
    });
  } else {
    startStatsHud();
  }
})();
