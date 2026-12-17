// Loaded before the upstream modules. Only enabled by the authenticated local gateway.
(() => {
  "use strict";
  const ports = window.__LNX_DIRECT_PORTS__;
  const host = (location.hostname || "").toLowerCase();
  if (!ports || (host !== "127.0.0.1" && host !== "localhost" && host !== "direct.luminoxe.localhost")) return;
  const profileKey = "lp_mode_video_profiles_v1";
  let profiles = {};
  try { profiles = JSON.parse(localStorage.getItem(profileKey) || "{}") || {}; } catch (_e) { profiles = {}; }
  if (!profiles.p2p) profiles.p2p = {bitrate: 40000, fps: 90};
  if (!profiles.fps) profiles.fps = {bitrate: 15000, fps: 60};
  if (!profiles.safe) profiles.safe = {bitrate: 5000, fps: 60};
  localStorage.setItem(profileKey, JSON.stringify(profiles));
  // Direct mode always operates in standalone P2P profile (no Hub relay / Safe Mode WSS).
  localStorage.setItem("lp_selected_stream_mode_v1", "p2p");
  localStorage.setItem("lp_conn_preference", "p2p_only");
  let settings = {};
  try { settings = JSON.parse(localStorage.getItem("mlSettings") || "{}") || {}; } catch (_e) { settings = {}; }
  settings.dataTransport = "webrtc";
  localStorage.setItem("mlSettings", JSON.stringify(settings));
  const local = (input, socket = false) => {
    const url = new URL(input, location.href);
    if (url.pathname.startsWith("/lp-api/")) {
      url.host = location.host;
      url.protocol = socket ? "ws:" : "http:";
      url.pathname = url.pathname.replace(/^\/lp-api\/nodes\/[^/]+\//, "/lp-api/");
    }
    return url;
  };
  const strip444Offer = body => {
    if (typeof body !== "string" || !body.includes("x-moonlight-preferred-codec")) return body;
    const cleanSdp = sdp => sdp.split(/\r?\n/).map(line => {
      if (!/^a=x-moonlight-preferred-codec:/i.test(line)) return line;
      const val = line.slice("a=x-moonlight-preferred-codec:".length).trim();
      if (/^\d+$/.test(val)) return `a=x-moonlight-preferred-codec:${(Number(val) & ~52228) || 1}`;
      const kept = val.split(/[,\s]+/).filter(tok => tok && !/444/i.test(tok));
      return kept.length ? `a=x-moonlight-preferred-codec:${kept.join(",")}` : "a=x-moonlight-preferred-codec:H264";
    }).join("\r\n");
    try {
      const obj = JSON.parse(body);
      if (obj && typeof obj.sdp === "string") {
        obj.sdp = cleanSdp(obj.sdp);
        return JSON.stringify(obj);
      }
    } catch (_) {}
    return cleanSdp(body);
  };
  const fetchNative = window.fetch.bind(window);
  window.fetch = (input, init) => {
    const request = input instanceof Request;
    const url = local(request ? input.url : input);
    if (url.pathname === "/api/host/stream/webrtc" && init && typeof init.body === "string") {
      const nextBody = strip444Offer(init.body);
      if (nextBody !== init.body) {
        init = {...init, body: nextBody};
        console.debug("[LNX-Direct] stripped 4:4:4 preferred codec from WHEP offer");
      }
    }
    if (!url.pathname.startsWith("/lp-api/")) return fetchNative(input, init);
    if (/^\/lp-api\/(self-identity|self-guard\/bind|stream-(claim|release|lease(?:\/release)?)|health|p2p-coordinate)$/.test(url.pathname)) {
      return Promise.resolve(new Response(JSON.stringify({
        ok: true, direct: true, same_host: false, is_self: false,
        node_id: "", mode: "p2p", relay: false
      }), {headers: {"Content-Type": "application/json"}}));
    }
    return fetchNative(request ? new Request(url, input) : url, init);
  };
  window.WebSocket = class extends WebSocket {
    constructor(input, ...args) {
      const url = local(input, true);
      if (url.host !== location.host) throw new Error("Direct requires local signaling");
      url.protocol = "ws:";
      super(url, ...args);
    }
  };
  const candidate = line => {
    const fields = line.trim().split(/\s+/);
    const port = ports[fields[5]];
    if (!port || fields[2]?.toLowerCase() !== "udp" || fields[7] === "relay") return "";
    return [...fields.slice(0, 4), "127.0.0.1", port, "typ", "host"].join(" ");
  };
  const config = cfg => ({...cfg, iceServers: [], iceTransportPolicy: "all"});
  window.RTCPeerConnection = class extends RTCPeerConnection {
    constructor(cfg, ...args) { super(config(cfg), ...args); }
    setConfiguration(cfg) { return super.setConfiguration(config(cfg)); }
    setRemoteDescription(desc, ...args) {
      const sdp = desc.sdp.split(/\r?\n/).map(line =>
        line.startsWith("a=candidate:") ? candidate(line) : line
      ).filter(Boolean).join("\r\n") + "\r\n";
      return super.setRemoteDescription({type: desc.type, sdp}, ...args);
    }
    addIceCandidate(item, ...args) {
      if (!item?.candidate) return super.addIceCandidate(item, ...args);
      const mapped = candidate(item.candidate);
      if (!mapped) return Promise.resolve();
      return super.addIceCandidate({candidate: mapped, sdpMid: item.sdpMid,
        sdpMLineIndex: item.sdpMLineIndex, usernameFragment: item.usernameFragment}, ...args);
    }
  };

  if (window.LumiNoxeAndroid && !/\/stream\.html$/i.test(location.pathname || "")) {
    const BOT_SVG = "data:image/svg+xml;utf8," + encodeURIComponent(
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">' +
      '<line x1="22" y1="18" x2="17" y2="10" stroke="#34684F" stroke-width="3.2" stroke-linecap="round"/>' +
      '<line x1="42" y1="18" x2="47" y2="10" stroke="#34684F" stroke-width="3.2" stroke-linecap="round"/>' +
      '<path d="M18 29C18 20.5 24 15.5 32 15.5C40 15.5 46 20.5 46 29Z" fill="#34684F"/>' +
      '<circle cx="25.5" cy="23.5" r="2.2" fill="#FFFEFA"/>' +
      '<circle cx="38.5" cy="23.5" r="2.2" fill="#FFFEFA"/>' +
      '<rect x="18" y="31.5" width="28" height="17" rx="4.5" fill="#34684F"/>' +
      '<rect x="11" y="32" width="5" height="13" rx="2.5" fill="#D97757"/>' +
      '<rect x="48" y="32" width="5" height="13" rx="2.5" fill="#D97757"/>' +
      '<rect x="23" y="49.5" width="5" height="7" rx="2.5" fill="#34684F"/>' +
      '<rect x="36" y="49.5" width="5" height="7" rx="2.5" fill="#34684F"/>' +
      '</svg>'
    );
    const mountAndroidNode = () => {
      const list = document.querySelector(".host-list");
      if (!list || list.querySelector(".lp-android-host-card")) return;
      if (!document.getElementById("lp-android-node-style")) {
        const st = document.createElement("style");
        st.id = "lp-android-node-style";
        st.textContent =
          ".lp-android-host-card{cursor:not-allowed!important;opacity:.92}" +
          ".lp-android-host-card .host-image{background:linear-gradient(145deg,#e6efe7 0%,#d5e7d8 100%)!important;border-color:#91ac99!important;padding:14px!important}" +
          ".lp-android-host-card:hover .host-image{background:linear-gradient(145deg,#e6efe7 0%,#d5e7d8 100%)!important;border-color:#d97757!important}" +
          ".lp-android-node-badge{display:inline-block;margin-top:2px;padding:3px 9px;border-radius:999px;font-size:11px;font-weight:700;background:#faece4;color:#ad4f32;border:1px solid #ead8cd;text-align:center}";
        (document.head || document.documentElement).appendChild(st);
      }
      const li = document.createElement("li");
      li.className = "host-element list-show lp-android-host-card";
      const wrap = document.createElement("div");
      const img = document.createElement("img");
      img.className = "host-image lp-android-bot-img";
      img.src = BOT_SVG;
      img.alt = "Android 节点";
      const name = document.createElement("p");
      name.className = "host-name";
      name.textContent = "Android 本机节点";
      const badge = document.createElement("span");
      badge.className = "lp-android-node-badge";
      badge.textContent = "不可串流 · 控制端";
      wrap.appendChild(img);
      wrap.appendChild(name);
      wrap.appendChild(badge);
      li.appendChild(wrap);
      li.addEventListener("click", ev => {
        ev.preventDefault();
        ev.stopPropagation();
        let tip = document.getElementById("lp-android-node-tip");
        if (!tip) {
          tip = document.createElement("div");
          tip.id = "lp-android-node-tip";
          tip.style.cssText =
            "position:fixed;bottom:18px;left:50%;transform:translateX(-50%);z-index:10060;" +
            "max-width:min(90vw,520px);padding:10px 16px;border-radius:999px;" +
            "background:#fffefa;border:1px solid #d97757;color:#292824;font-size:12.5px;" +
            "font-weight:600;box-shadow:0 8px 24px rgba(41,40,36,.14);text-align:center;";
          document.body.appendChild(tip);
        }
        tip.textContent = "Android 本机节点仅用于控制与 P2P 协助，不可作为被控串流主机";
        tip.style.display = "block";
        clearTimeout(tip._tid);
        tip._tid = setTimeout(() => { tip.style.display = "none"; }, 2600);
      }, true);
      list.appendChild(li);
    };
    const autoOpenSettingsIfRequested = () => {
      try {
        const wantByHash = location.hash === "#settings";
        const wantByQuery = /[?&]open_settings=1(?:&|$)/.test(location.search || "");
        const wantBySession = sessionStorage.getItem("__lp_open_settings__") === "1";
        if (!wantByHash && !wantByQuery && !wantBySession) return;
        if (document.querySelector(".settings")) {
          if (wantBySession) sessionStorage.removeItem("__lp_open_settings__");
          if (wantByHash) history.replaceState(null, "", location.pathname + location.search);
          return;
        }
        const btn = document.querySelector(".open-settings, button[aria-label*='Settings'], button[title*='Settings'], button[title*='设置']");
        if (btn) {
          if (wantBySession) sessionStorage.removeItem("__lp_open_settings__");
          if (wantByHash) history.replaceState(null, "", location.pathname + location.search);
          btn.click();
        }
      } catch (_e) {}
    };
    const obs = new MutationObserver(() => {
      mountAndroidNode();
      autoOpenSettingsIfRequested();
    });
    const startObs = () => {
      mountAndroidNode();
      autoOpenSettingsIfRequested();
      if (document.body) obs.observe(document.body, {childList: true, subtree: true});
    };
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", startObs, {once: true});
    else startObs();
  }
})();
