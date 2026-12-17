// Non-invasive runtime wrapper around unmodified upstream moonlight-web-stream.
// Loaded BEFORE upstream bundles so WebCodecs recovery, canvas anti-flicker,
// AudioContext resume, 4:4:4 guard, Trickle ICE tuning, gamepad auto-type, and
// __LP_STREAM_BRIDGE__ work cleanly without mutating upstream JS assets.
(() => {
  "use strict";
  if (window.__LP_MW_WRAPPER_INSTALLED__) return;
  window.__LP_MW_WRAPPER_INSTALLED__ = true;

  const YUV444_MASK = 52228; // H264_HIGH8_444 | H265_REXT* | AV1_HIGH*444
  const IS_STREAM_PAGE = /\/stream(?:\.html)?$/i.test(location.pathname || "");

  // ---------------------------------------------------------------------------
  // 1. Canvas anti-flicker (idempotent width/height + suppress full clearRect)
  // ---------------------------------------------------------------------------
  try {
    const proto = typeof HTMLCanvasElement !== "undefined" ? HTMLCanvasElement.prototype : null;
    const wDesc = proto && Object.getOwnPropertyDescriptor(proto, "width");
    const hDesc = proto && Object.getOwnPropertyDescriptor(proto, "height");
    if (wDesc && wDesc.get && wDesc.set) {
      Object.defineProperty(proto, "width", {
        configurable: true,
        enumerable: wDesc.enumerable,
        get: wDesc.get,
        set(val) {
          const next = val | 0;
          if (wDesc.get.call(this) !== next) wDesc.set.call(this, val);
        },
      });
    }
    if (hDesc && hDesc.get && hDesc.set) {
      Object.defineProperty(proto, "height", {
        configurable: true,
        enumerable: hDesc.enumerable,
        get: hDesc.get,
        set(val) {
          const next = val | 0;
          if (hDesc.get.call(this) !== next) hDesc.set.call(this, val);
        },
      });
    }
    const ctx2d = typeof CanvasRenderingContext2D !== "undefined" ? CanvasRenderingContext2D.prototype : null;
    if (ctx2d) {
      const origDrawImage = ctx2d.drawImage;
      const origPutImageData = ctx2d.putImageData;
      const origClearRect = ctx2d.clearRect;
      ctx2d.drawImage = function () {
        if (this.canvas) this.canvas.__lpPainted = true;
        return origDrawImage.apply(this, arguments);
      };
      ctx2d.putImageData = function () {
        if (this.canvas) this.canvas.__lpPainted = true;
        return origPutImageData.apply(this, arguments);
      };
      ctx2d.clearRect = function (x, y, w, h) {
        const c = this.canvas;
        if (c && c.__lpPainted && x === 0 && y === 0 && w >= c.width && h >= c.height) {
          return;
        }
        return origClearRect.apply(this, arguments);
      };
    }
  } catch (_e) {}

  // ---------------------------------------------------------------------------
  // 2. WebCodecs VideoDecoder / AudioDecoder recovery + 4:4:4 profile filter
  // ---------------------------------------------------------------------------
  const is444Codec = codec => {
    const c = String(codec || "").trim().toLowerCase();
    return /^avc1\.f4/.test(c) || /^(?:hev1|hvc1)\.[46]\./.test(c) || /^av01\.2\./.test(c) || c.includes("444");
  };

  if (typeof window.VideoDecoder === "function") {
    const NativeVideoDecoder = window.VideoDecoder;
    const origIsSupported = typeof NativeVideoDecoder.isConfigSupported === "function"
      ? NativeVideoDecoder.isConfigSupported.bind(NativeVideoDecoder)
      : null;

    class LPVideoDecoder {
      constructor(init) {
        this._init = init || {};
        this._cfg = null;
        this._errCount = 0;
        this._lastErrAt = 0;
        this._awaitingKey = false;
        this._native = this._spawnNative();
      }
      _spawnNative() {
        const self = this;
        return new NativeVideoDecoder({
          output(frame) {
            if (typeof self._init.output === "function") return self._init.output(frame);
            if (frame && typeof frame.close === "function") frame.close();
          },
          error(err) {
            const now = Date.now();
            if (!self._lastErrAt || now - self._lastErrAt > 4000) self._errCount = 0;
            self._lastErrAt = now;
            self._errCount += 1;
            if (self._cfg && self._errCount <= 5) {
              try {
                if (self._native.state === "closed") {
                  self._native = self._spawnNative();
                } else if (self._native.state !== "unconfigured") {
                  try { self._native.reset(); } catch (_re) {}
                }
                self._awaitingKey = true;
                self._native.configure(self._cfg);
                console.warn("[LumiNoxe] VideoDecoder recovered:", err);
                return;
              } catch (_recErr) {}
            }
            if (typeof self._init.error === "function") return self._init.error(err);
            console.error(err);
          },
        });
      }
      get state() { return this._native.state; }
      get decodeQueueSize() {
        const q = this._native.decodeQueueSize;
        // Raise upstream >2 IDR queue threshold naturally to >8 without editing stream.js
        return q === 0 ? 0 : (q <= 8 ? 1 : q);
      }
      set ondequeue(fn) { this._native.ondequeue = fn; }
      get ondequeue() { return this._native.ondequeue; }
      configure(cfg) {
        this._cfg = cfg ? Object.assign({}, cfg) : null;
        if (this._native.state === "closed") this._native = this._spawnNative();
        this._awaitingKey = false;
        return this._native.configure(cfg);
      }
      decode(chunk) {
        if (this._native.state !== "configured") return;
        if (this._awaitingKey) {
          if (!chunk || chunk.type !== "key") return;
          this._awaitingKey = false;
        }
        return this._native.decode(chunk);
      }
      flush() { return this._native.flush(); }
      reset() {
        if (this._native.state === "closed") {
          this._native = this._spawnNative();
          return;
        }
        return this._native.reset();
      }
      close() {
        if (this._native.state !== "closed") return this._native.close();
      }
      static isConfigSupported(cfg) {
        if (cfg && is444Codec(cfg.codec)) {
          return Promise.resolve({ supported: false, config: cfg });
        }
        return origIsSupported ? origIsSupported(cfg) : Promise.resolve({ supported: false, config: cfg });
      }
    }
    try {
      window.VideoDecoder = LPVideoDecoder;
    } catch (_e) {}
  }

  if (typeof window.AudioDecoder === "function") {
    const NativeAudioDecoder = window.AudioDecoder;
    const origAudSupported = typeof NativeAudioDecoder.isConfigSupported === "function"
      ? NativeAudioDecoder.isConfigSupported.bind(NativeAudioDecoder)
      : null;

    class LPAudioDecoder {
      constructor(init) {
        this._init = init || {};
        this._cfg = null;
        this._errCount = 0;
        this._lastErrAt = 0;
        this._native = this._spawnNative();
      }
      _spawnNative() {
        const self = this;
        return new NativeAudioDecoder({
          output(data) {
            if (typeof self._init.output === "function") return self._init.output(data);
            if (data && typeof data.close === "function") data.close();
          },
          error(err) {
            const now = Date.now();
            if (!self._lastErrAt || now - self._lastErrAt > 4000) self._errCount = 0;
            self._lastErrAt = now;
            self._errCount += 1;
            if (self._cfg && self._errCount <= 5) {
              try {
                if (self._native.state === "closed") {
                  self._native = self._spawnNative();
                } else if (self._native.state !== "unconfigured") {
                  try { self._native.reset(); } catch (_re) {}
                }
                self._native.configure(self._cfg);
                console.warn("[LumiNoxe] AudioDecoder recovered:", err);
                return;
              } catch (_recErr) {}
            }
            if (typeof self._init.error === "function") return self._init.error(err);
            console.error(err);
          },
        });
      }
      get state() { return this._native.state; }
      get decodeQueueSize() { return this._native.decodeQueueSize; }
      set ondequeue(fn) { this._native.ondequeue = fn; }
      get ondequeue() { return this._native.ondequeue; }
      configure(cfg) {
        this._cfg = cfg ? Object.assign({}, cfg) : null;
        if (this._native.state === "closed") this._native = this._spawnNative();
        return this._native.configure(cfg);
      }
      decode(chunk) {
        if (this._native.state !== "configured") return;
        return this._native.decode(chunk);
      }
      flush() { return this._native.flush(); }
      reset() {
        if (this._native.state === "closed") {
          this._native = this._spawnNative();
          return;
        }
        return this._native.reset();
      }
      close() {
        if (this._native.state !== "closed") return this._native.close();
      }
      static isConfigSupported(cfg) {
        return origAudSupported ? origAudSupported(cfg) : Promise.resolve({ supported: false, config: cfg });
      }
    }
    try {
      window.AudioDecoder = LPAudioDecoder;
    } catch (_e) {}
  }

  // ---------------------------------------------------------------------------
  // 3. AudioContext auto-resume on user interaction
  // ---------------------------------------------------------------------------
  const trackedAudioContexts = new Set();
  for (const name of ["AudioContext", "webkitAudioContext"]) {
    const NativeCtx = window[name];
    if (typeof NativeCtx !== "function") continue;
    try {
      const WrappedCtx = class extends NativeCtx {
        constructor(...args) {
          super(...args);
          trackedAudioContexts.add(this);
        }
      };
      window[name] = WrappedCtx;
    } catch (_e) {}
  }
  const resumeSuspendedAudio = () => {
    for (const ctx of Array.from(trackedAudioContexts)) {
      if (!ctx || ctx.state === "closed") {
        trackedAudioContexts.delete(ctx);
        continue;
      }
      if (ctx.state === "suspended" && typeof ctx.resume === "function") {
        ctx.resume().catch(() => {});
      }
    }
  };
  for (const ev of ["pointerdown", "keydown", "touchstart"]) {
    window.addEventListener(ev, resumeSuspendedAudio, { capture: true, passive: true });
  }

  // ---------------------------------------------------------------------------
  // 4. ControlPacket wire serializer + DataChannel / WebSocket / WebRTC hooks
  // ---------------------------------------------------------------------------
  const Co = { Unknown: 0, Xbox: 1, PlayStation: 2, Nintendo: 3, Steam: 4 };
  const Lo = { Acceleration: 1, Gyroscope: 2 };
  const BTN_FLAGS = {
    a: 4096, b: 8192, x: 16384, y: 32768,
    up: 1, down: 2, left: 4, right: 8,
    lb: 256, rb: 512, play: 16, back: 32,
    lsClk: 64, rsClk: 128, special: 1024,
    paddle1: 65536, paddle2: 131072, paddle3: 262144, paddle4: 524288,
    touchpad: 1048576, misc: 2097152,
  };
  const CAP_FLAGS = {
    analogTriggers: 1, rumble: 2, triggerRumble: 4, touchpad: 8,
    accel: 16, gyro: 32, batteryState: 64, rgbLed: 128, dualTouchpad: 256,
  };

  function encodeFlags(val, map) {
    if (typeof val === "number") return val >>> 0;
    if (!val || typeof val !== "object") return 0;
    let bits = 0;
    for (const k of Object.keys(map)) {
      if (val[k]) bits |= map[k];
    }
    return bits >>> 0;
  }

  function buildPacketBytes(tag, inner) {
    if (tag === "MouseMoveRelative") {
      const buf = new ArrayBuffer(16);
      const dv = new DataView(buf);
      dv.setUint16(0, 0x0206, true);
      dv.setUint16(2, 12, true);
      dv.setUint32(4, 8, false);
      dv.setUint32(8, 0x00000007, true);
      dv.setInt16(12, Math.max(-32768, Math.min(32767, Math.trunc(inner.deltaX || 0))), false);
      dv.setInt16(14, Math.max(-32768, Math.min(32767, Math.trunc(inner.deltaY || 0))), false);
      return new Uint8Array(buf);
    }
    if (tag === "ControllerArrival") {
      const buf = new ArrayBuffer(20);
      const dv = new DataView(buf);
      dv.setUint16(0, 0x0206, true);
      dv.setUint16(2, 16, true);
      dv.setUint32(4, 12, false);
      dv.setUint32(8, 0x55000004, true);
      dv.setUint8(12, Number(inner.controllerNumber || 0) & 0xFF);
      dv.setUint8(13, Number(inner.ty ?? Co.Unknown) & 0xFF);
      dv.setUint16(14, encodeFlags(inner.capabilities, CAP_FLAGS) & 0xFFFF, true);
      dv.setUint32(16, encodeFlags(inner.supportedButtons, BTN_FLAGS), true);
      return new Uint8Array(buf);
    }
    if (tag === "ControllerMotion") {
      const buf = new ArrayBuffer(28);
      const dv = new DataView(buf);
      dv.setUint16(0, 0x0206, true);
      dv.setUint16(2, 24, true);
      dv.setUint32(4, 20, false);
      dv.setUint32(8, 0x55000006, true);
      dv.setUint8(12, Number(inner.controllerNumber || 0) & 0xFF);
      dv.setUint8(13, Number(inner.motionType || Lo.Gyroscope) & 0xFF);
      dv.setUint8(14, Number(inner.reserved1 || 0) & 0xFF);
      dv.setUint8(15, Number(inner.reserved2 || 0) & 0xFF);
      dv.setFloat32(16, Number(inner.x || 0), true);
      dv.setFloat32(20, Number(inner.y || 0), true);
      dv.setFloat32(24, Number(inner.z || 0), true);
      return new Uint8Array(buf);
    }
    if (tag === "ControllerDisconnect") {
      const buf = new ArrayBuffer(38);
      const dv = new DataView(buf);
      const slot = Number(inner.controllerNumber || 0) & 0xFF;
      dv.setUint16(0, 0x0206, true);
      dv.setUint16(2, 34, true);
      dv.setUint32(4, 30, false);
      dv.setUint32(8, 0x0000000C, true);
      dv.setUint16(14, slot, true);
      let mask = 0;
      for (let i = 0; i < 16; i++) {
        if (i !== slot && controlStream.controllerStates[i]) mask |= (1 << i);
      }
      dv.setUint16(16, mask, true);
      return new Uint8Array(buf);
    }
    return null;
  }

  class WirePacket {
    constructor(tag, inner) {
      this.__lpWirePacket = true;
      this.tag = tag;
      this.inner = Object.freeze(inner || {});
      this._bytes = buildPacketBytes(tag, this.inner);
    }
  }
  const Ko = {
    ControllerArrival: class extends WirePacket { constructor(inner) { super("ControllerArrival", inner); } },
    ControllerMotion: class extends WirePacket { constructor(inner) { super("ControllerMotion", inner); } },
    MouseMoveRelative: class extends WirePacket { constructor(inner) { super("MouseMoveRelative", inner); } },
  };
  const Mo = {
    ControllerDisconnect: class extends WirePacket { constructor(inner) { super("ControllerDisconnect", inner); } },
  };

  const trackedChannels = {
    reliable: null,
    controller: null,
    mouse: null,
    mouseAbsolute: null,
    ws: null,
  };
  const activePeers = new Set();
  const activeSockets = new Set();

  const readMlSettings = () => {
    try { return JSON.parse(localStorage.getItem("mlSettings") || "{}") || {}; } catch (_e) { return {}; }
  };
  const writeMlSettings = cfg => {
    try { localStorage.setItem("mlSettings", JSON.stringify(cfg)); } catch (_e) {}
  };

  const sendWireBytes = (bytes, preferredChannel) => {
    if (!bytes) return false;
    if (preferredChannel && preferredChannel.readyState === "open") {
      try { preferredChannel.send(bytes.buffer); return true; } catch (_e) {}
    }
    if (trackedChannels.reliable && trackedChannels.reliable.readyState === "open") {
      try { trackedChannels.reliable.send(bytes.buffer); return true; } catch (_e) {}
    }
    if (trackedChannels.ws && trackedChannels.ws.readyState === 1) {
      try {
        const msg = new Uint8Array(1 + bytes.length);
        msg[0] = 0; // WebSocketChannel::CONTROL
        msg.set(bytes, 1);
        trackedChannels.ws.send(msg.buffer);
        return true;
      } catch (_e) {}
    }
    return false;
  };

  const controlStream = {
    controllerStates: new Array(16).fill(false),
    get mouseAbsolute() { return trackedChannels.mouseAbsolute; },
    get mouse() { return trackedChannels.mouse; },
    get controller() { return trackedChannels.controller; },
    get channel() { return trackedChannels.reliable; },
    trySendOn(ch, pkt) {
      if (!pkt || !pkt._bytes) return false;
      return sendWireBytes(pkt._bytes, ch);
    },
    sendRaw(pkt) {
      if (!pkt) return false;
      if (pkt.tag === "ControllerArrival") {
        const n = Number(pkt.inner?.controllerNumber || 0) % 16;
        controlStream.controllerStates[n] = true;
      } else if (pkt.tag === "ControllerDisconnect") {
        const n = Number(pkt.inner?.controllerNumber || 0) % 16;
        controlStream.controllerStates[n] = false;
      }
      return sendWireBytes(pkt._bytes, trackedChannels.reliable);
    },
    send(pkt) {
      return controlStream.sendRaw(pkt);
    },
  };

  const wrapperBridge = {
    Ko,
    Mo,
    Co,
    Lo,
    Oo: {},
    input: {
      controlStream,
      getConfig() { return readMlSettings(); },
      setConfig(cfg) { writeMlSettings(Object.assign(readMlSettings(), cfg || {})); },
      sendMouseMove(dx, dy) {
        return controlStream.sendRaw(new Ko.MouseMoveRelative({ deltaX: dx, deltaY: dy }));
      },
      sendMouseMoveClientCoordinates(dx, dy, _rect) {
        return controlStream.sendRaw(new Ko.MouseMoveRelative({ deltaX: dx, deltaY: dy }));
      },
    },
    stream: {
      stop() {
        for (const pc of Array.from(activePeers)) {
          try { pc.close(); } catch (_e) {}
        }
        for (const ws of Array.from(activeSockets)) {
          try { ws.close(1000, "bridge_stop"); } catch (_e) {}
        }
      },
    },
  };
  if (!window.__LP_STREAM_BRIDGE__) {
    window.__LP_STREAM_BRIDGE__ = wrapperBridge;
  }

  // Auto-upgrade ControllerArrival on outgoing DataChannel / WebSocket wire bytes
  function detectControllerAutoUpgrade(view, offset) {
    if (view.length < offset + 20) return;
    if (view[offset] !== 0x06 || view[offset + 1] !== 0x02) return;
    const magic = view[offset + 8] | (view[offset + 9] << 8) | (view[offset + 10] << 16) | (view[offset + 11] << 24);
    if ((magic >>> 0) === 0x55000004) {
      const slot = view[offset + 12] % 16;
      controlStream.controllerStates[slot] = true;
      let forceDs4 = false;
      try {
        forceDs4 = Boolean(window.__LP_GYRO_FORCE_DS4__ || localStorage.getItem("lp_gyro_active_mode_v1") === "gamepad");
      } catch (_e) {}
      let ty = view[offset + 13];
      let caps = view[offset + 14] | (view[offset + 15] << 8);
      try {
        const pads = navigator.getGamepads ? navigator.getGamepads() : [];
        let matched = "";
        for (let i = 0; i < pads.length; i++) {
          const g = pads[i];
          if (!g || !g.connected) continue;
          const id = (g.id || "").toLowerCase();
          if (id.includes("luminoxe virtual controller")) continue;
          if (id.includes("057e") || id.includes("pro controller") || id.includes("joy-con") || id.includes("nintendo")) {
            matched = "ns";
            break;
          }
          if (id.includes("054c") || id.includes("dualsense") || id.includes("dualshock") || id.includes("wireless controller") || id.includes("playstation")) {
            matched = "ps";
            break;
          }
          if (id.includes("045e") || id.includes("xbox") || id.includes("xinput")) {
            matched = "xbox";
          }
        }
        if (matched === "ns") {
          ty = Co.Nintendo;
          caps |= (CAP_FLAGS.gyro | CAP_FLAGS.accel);
        } else if (matched === "ps" || forceDs4) {
          ty = Co.PlayStation;
          caps |= (CAP_FLAGS.analogTriggers | CAP_FLAGS.touchpad | CAP_FLAGS.gyro | CAP_FLAGS.accel);
        } else if (matched === "xbox") {
          ty = Co.Xbox;
          caps |= CAP_FLAGS.analogTriggers;
        }
      } catch (_e) {}
      view[offset + 13] = ty & 0xFF;
      view[offset + 14] = caps & 0xFF;
      view[offset + 15] = (caps >> 8) & 0xFF;
    } else if ((magic >>> 0) === 0x0000000C && view.length >= offset + 38) {
      const slot = view[offset + 14] % 16;
      const hb = view[offset + 12] | (view[offset + 13] << 8);
      controlStream.controllerStates[slot] = hb !== 0;
    }
  }

  const toByteView = data => {
    if (!data) return null;
    if (ArrayBuffer.isView(data)) return new Uint8Array(data.buffer, data.byteOffset, data.byteLength);
    if (data instanceof ArrayBuffer || (typeof data.byteLength === "number" && Object.prototype.toString.call(data) === "[object ArrayBuffer]")) {
      return new Uint8Array(data);
    }
    return null;
  };
  let lastAbsHex = "";
  let lastAbsAt = 0;
  if (typeof RTCDataChannel !== "undefined" && RTCDataChannel.prototype) {
    const origDcSend = RTCDataChannel.prototype.send;
    RTCDataChannel.prototype.send = function (data) {
      const view = toByteView(data);
      if (view) {
        if (this.label === "moonlight.control.mouseAbsolute" && view.length === 22) {
          // Suppress identical consecutive MouseMoveAbsolute spam so gyro / pointer movement is never pinned
          let hex = "";
          for (let i = 12; i < 22; i++) hex += (view[i] < 16 ? "0" : "") + view[i].toString(16);
          const now = Date.now();
          if (hex === lastAbsHex && now - lastAbsAt < 500) return;
          lastAbsHex = hex;
          lastAbsAt = now;
        } else if (this.label === "moonlight.control" || this.label === "moonlight.control.controller") {
          detectControllerAutoUpgrade(view, 0);
        }
      }
      return origDcSend.call(this, data);
    };
  }

  const trackDataChannel = dc => {
    if (!dc || !dc.label) return;
    if (dc.label === "moonlight.control") trackedChannels.reliable = dc;
    else if (dc.label === "moonlight.control.controller") trackedChannels.controller = dc;
    else if (dc.label === "moonlight.control.mouse") trackedChannels.mouse = dc;
    else if (dc.label === "moonlight.control.mouseAbsolute") trackedChannels.mouseAbsolute = dc;
  };

  // Strip 4:4:4 codecs from WHEP Offer SDP + report Trickle ICE PATCH diagnostics
  const strip444FromSdpOffer = body => {
    if (typeof body !== "string" || !body.includes("x-moonlight-preferred-codec")) return body;
    const cleanSdp = sdp => sdp.split(/\r?\n/).map(line => {
      if (!/^a=x-moonlight-preferred-codec:/i.test(line)) return line;
      const val = line.slice("a=x-moonlight-preferred-codec:".length).trim();
      if (/^\d+$/.test(val)) return `a=x-moonlight-preferred-codec:${(Number(val) & ~YUV444_MASK) || 1}`;
      const kept = val.split(/[,\s]+/).filter(tok => tok && !/444|rext/i.test(tok));
      return kept.length ? `a=x-moonlight-preferred-codec:${kept.join(",")}` : "a=x-moonlight-preferred-codec:H264";
    }).join("\r\n");
    try {
      const obj = JSON.parse(body);
      if (obj && typeof obj.sdp === "string") {
        obj.sdp = cleanSdp(obj.sdp);
        return JSON.stringify(obj);
      }
    } catch (_e) {}
    return cleanSdp(body);
  };

  const origFetch = window.fetch.bind(window);
  window.fetch = (input, init) => {
    const reqUrl = input instanceof Request ? input.url : String(input || "");
    const method = ((init && init.method) || (input instanceof Request ? input.method : "GET")).toUpperCase();
    if (/\/api\/host\/stream\/webrtc(?:$|\?)/.test(reqUrl)) {
      if (init && typeof init.body === "string") {
        if (method === "POST") {
          const next = strip444FromSdpOffer(init.body);
          if (next !== init.body) init = Object.assign({}, init, { body: next });
        } else if (method === "PATCH") {
          const cnt = (init.body.match(/(?:^|\n)a=candidate:/g) || []).length;
          if (cnt > 0 && window.__LP_ICE_DIAG__ && typeof window.__LP_ICE_DIAG__.onPatchSent === "function") {
            return origFetch(input, init).then(resp => {
              if (resp && resp.ok) {
                try { window.__LP_ICE_DIAG__.onPatchSent(cnt); } catch (_e) {}
              }
              return resp;
            });
          }
        }
      }
    }
    return origFetch(input, init);
  };

  // Strip 4:4:4 codecs & intercept ControlChannel frames on WebSocket transport
  const NativeWebSocket = window.WebSocket;
  const origWsSend = NativeWebSocket.prototype.send;
  NativeWebSocket.prototype.send = function (data) {
    if (typeof data === "string" && (data.includes("supportedCodecs") || data.includes("supported_codecs"))) {
      try {
        const obj = JSON.parse(data);
        for (const mapKey of ["supportedCodecs", "preferredCodecs"]) {
          if (obj[mapKey] && typeof obj[mapKey] === "object") {
            obj[mapKey].h264High8444 = false;
            obj[mapKey].h265Rext8444 = false;
            obj[mapKey].h265Rext10444 = false;
            obj[mapKey].av1High8444 = false;
            obj[mapKey].av1High10444 = false;
          }
        }
        if (obj.Request && typeof obj.Request === "object") {
          if (typeof obj.Request.supported_codecs === "number") obj.Request.supported_codecs &= ~YUV444_MASK;
          if (typeof obj.Request.preferred_codecs === "number") obj.Request.preferred_codecs &= ~YUV444_MASK;
        }
        data = JSON.stringify(obj);
      } catch (_e) {}
    } else {
      const view = toByteView(data);
      if (view && view.length > 20 && view[0] === 0) {
        detectControllerAutoUpgrade(view, 1);
      }
    }
    return origWsSend.call(this, data);
  };

  window.WebSocket = class extends NativeWebSocket {
    constructor(url, protocols) {
      super(url, protocols);
      if (/\/api\/host\/stream\/web_socket(?:$|\?)/i.test(String(url || ""))) {
        trackedChannels.ws = this;
        activeSockets.add(this);
        this.addEventListener("close", () => {
          activeSockets.delete(this);
          if (trackedChannels.ws === this) trackedChannels.ws = null;
        });
      }
    }
  };

  // Trickle ICE fast flush (clamp upstream's 2000ms timer to 30ms during active ICE window)
  let iceWindowUntil = 0;
  let pendingIceTimers = [];
  const origSetTimeout = window.setTimeout.bind(window);
  const origClearTimeout = window.clearTimeout.bind(window);
  window.setTimeout = function (fn, delay, ...args) {
    const numDelay = Number(delay);
    if (IS_STREAM_PAGE && iceWindowUntil > Date.now() && numDelay >= 1800 && numDelay <= 2200 && typeof fn === "function") {
      const entry = { fn, args, fired: false, id: 0 };
      entry.id = origSetTimeout(() => {
        entry.fired = true;
        fn(...args);
      }, 30);
      pendingIceTimers.push(entry);
      if (pendingIceTimers.length > 16) pendingIceTimers.shift();
      return entry.id;
    }
    return origSetTimeout(fn, delay, ...args);
  };

  if (typeof window.RTCPeerConnection === "function") {
    const NativePC = window.RTCPeerConnection;
    window.RTCPeerConnection = class extends NativePC {
      constructor(...args) {
        super(...args);
        activePeers.add(this);
        iceWindowUntil = Date.now() + 8000;
        this.addEventListener("datachannel", ev => trackDataChannel(ev && ev.channel));
        this.addEventListener("icecandidate", ev => {
          iceWindowUntil = Date.now() + 8000;
          const cand = ev && ev.candidate && ev.candidate.toJSON ? ev.candidate.toJSON().candidate : "";
          if (cand && window.__LP_ICE_DIAG__ && typeof window.__LP_ICE_DIAG__.onCandidate === "function") {
            try { window.__LP_ICE_DIAG__.onCandidate(cand); } catch (_e) {}
          }
        });
        this.addEventListener("connectionstatechange", () => {
          if (this.connectionState === "closed") activePeers.delete(this);
        });
      }
      createDataChannel(...args) {
        const dc = super.createDataChannel(...args);
        trackDataChannel(dc);
        return dc;
      }
      setRemoteDescription(desc, ...args) {
        if (desc && desc.type === "answer") {
          iceWindowUntil = Date.now() + 8000;
        }
        const ret = super.setRemoteDescription(desc, ...args);
        if (desc && desc.type === "answer") {
          Promise.resolve(ret).then(() => {
            if (window.__LP_ICE_DIAG__ && typeof window.__LP_ICE_DIAG__.onAnswer === "function") {
              try { window.__LP_ICE_DIAG__.onAnswer(desc); } catch (_e) {}
            }
            const queued = pendingIceTimers.splice(0);
            for (const entry of queued) {
              if (!entry.fired) {
                origClearTimeout(entry.id);
                entry.fired = true;
                try { entry.fn(...entry.args); } catch (_e) {}
              }
            }
          }).catch(() => {});
        }
        return ret;
      }
    };
  }
})();
