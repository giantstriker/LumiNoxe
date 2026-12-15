(function () {
  "use strict";
  if (window.__LP_STATS_HUD__) return;
  window.__LP_STATS_HUD__ = true;

  // 1. Intercept RTCPeerConnection before stream.js runs so we can read real WebRTC telemetry
  //    and detect P2P <-> TURN candidate-pair switches in real time even when HUD is hidden!
  const pcs = new Set();
  window.__LP_RTCPCS__ = pcs;
  let onRtcTransportChanged = null;
  const attachIceTransportWatch = (pc) => {
    try {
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
        if (pc.connectionState === "closed") pcs.delete(pc);
        else if (typeof onRtcTransportChanged === "function") onRtcTransportChanged();
      });
      pc.addEventListener("iceconnectionstatechange", () => {
        attachIceTransportWatch(pc);
        if (typeof onRtcTransportChanged === "function") onRtcTransportChanged();
      });
      pc.addEventListener("track", () => attachIceTransportWatch(pc));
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
          }),
        })
          .then((r) => (r.ok ? r.json() : null))
          .then((d) => {
            if (!d || !d.ok) return;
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
  let hostHasV6 = false;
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
      fetch(`/lp-api/nodes/${encodeURIComponent(decodeURIComponent(m[1]))}/lan-info`, {
        credentials: "same-origin",
        cache: "no-store",
      })
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (d && d.ok) {
            if (d.host_nat) hostNatType = String(d.host_nat);
            if (typeof d.host_ipv6 === "boolean") hostHasV6 = d.host_ipv6;
          }
        })
        .catch(() => {});
    } else if (isLan) {
      hostNatType = "lan";
    }
    // 2. Probe controlling browser's NAT type via multi-STUN srflx comparison (grouped by local socket raddr:rport)
    try {
      const RTC = OrigRTC || window.RTCPeerConnection;
      if (typeof RTC !== "function") return;
      const pc = new RTC({
        iceServers: [
          { urls: "stun:stun.miwifi.com:3478" },
          { urls: "stun:stun.cloudflare.com:3478" },
          { urls: "stun:stun.l.google.com:19302" },
        ],
      });
      pc.createDataChannel("nat");
      const srflxByLocal = new Map();
      let totalSrflx = 0;
      let hostPublicV4 = false;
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
      };
      pc.onicecandidate = (ev) => {
        if (!ev || !ev.candidate || !ev.candidate.candidate) {
          finish();
          return;
        }
        const cand = ev.candidate.candidate;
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
    const baseRouteTxt = m.routeKind === "p2p" ? T.p2p : (m.routeKind === "turn" ? T.turn : (m.routeKind === "ws" ? T.ws : "--"));
    const routeTxt = (m.routeDetail && (m.routeKind === "p2p" || m.routeKind === "turn")) ? `${baseRouteTxt}(${m.routeDetail})` : baseRouteTxt;

    const sep = `<span class="lp-sep">·</span>`;
    const line1Parts = [
      `<span class="lp-v ${rttClass(m.rttMs)}">${rttTxt}</span>`,
      `<span class="lp-v">${fpsTxt}</span>`,
      `<span class="lp-v">${bitTxt}</span>`,
    ];
    if (fmtTxt !== "--") line1Parts.push(`<span class="lp-sub">${fmtTxt}</span>`);
    line1Parts.push(`<span class="lp-v ${routeCls}">${routeTxt}</span>`);

    const bothV6 = localHasV6 && hostHasV6;
    const bothSym = localNatType === "symmetric" && hostNatType === "symmetric" && !bothV6;
    const anyBlocked = (localNatType === "blocked" || hostNatType === "blocked") && !bothV6;
    const natCls = (bothSym || anyBlocked) ? "lp-warn" : ((bothV6 || localNatType === "cone" || localNatType === "open" || hostNatType === "cone" || hostNatType === "open" || hostNatType === "lan") ? "lp-good" : "lp-sub");
    const line2Parts = [
      `<span class="${natCls}">${T.nat} ${T.natLocal}:${labelNat(localNatType, localHasV6)} / ${T.natHost}:${labelNat(hostNatType, hostHasV6)}</span>`,
    ];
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
    }

    el.innerHTML =
      `<div class="lp-line">${line1Parts.join(sep)}</div>` +
      `<div class="lp-line">${line2Parts.join(sep)}</div>`;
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
      routeDetail: "",
    };

    const pc = pickActivePC();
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
          const lAddr = (lc && (lc.address || lc.ip)) || "";
          const rAddr = (rc && (rc.address || rc.ip)) || "";
          const isV6 = (lAddr.indexOf(":") !== -1) || (rAddr.indexOf(":") !== -1);
          if (lType === "relay" || rType === "relay") {
            m.routeKind = "turn";
            m.routeDetail = isV6 ? "v6" : "relay";
          } else if (lc || rc) {
            m.routeKind = "p2p";
            if (isV6) m.routeDetail = "v6";
            else if (lType === "host" && rType === "host") m.routeDetail = "host";
            else m.routeDetail = lType || rType || "";
          }
          const routeSig = `${m.routeKind}:${lType}->${rType}:${isV6 ? "v6" : "v4"}`;
          if (routeSig !== lastLoggedRoute) {
            lastLoggedRoute = routeSig;
            diag.record("ice_route", {
              route: m.routeKind,
              localType: lType,
              remoteType: rType,
              v6: isV6,
              protocol: (lc && lc.protocol) || "",
              authoritative: Boolean(activeTransport && activeTransport.selectedCandidatePairId),
            });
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

  function startStatsHud() {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", watchNativeStats, { once: true });
    } else {
      watchNativeStats();
    }
  }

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
