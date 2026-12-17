/* LumiNoxe Unified Pre-Stream Moonlight Web + Foundation Sunshine Settings (v33)
 * - Works identically on BOTH remote Hub (/n/<node_id>/) AND direct local LAN (http://192.168.x.x:8091/n/<node_id>/).
 * - Deeply merges & deduplicates Sunshine host options directly into Moonlight Web's native `.settings` sections
 *   using native `.input-div` markup so there is zero visual discrepancy and one control updates both Web & Sunshine.
 */
(function () {
  if (window.__LP_SUNSHINE_SYNC_LOADED__) return;
  window.__LP_SUNSHINE_SYNC_LOADED__ = true;

  if (/\/stream\.html$/i.test(location.pathname || "")) return;

  if (window.LumiNoxePlugins) {
    var _ssEnabled = window.LumiNoxePlugins.register({
      id: "sunshine_sync",
      icon: "⚡",
      scope: "index",
      order: 30,
      defaultEnabled: true,
      name: {
        "zh-CN": "Sunshine 设置一体化联动",
        "zh-TW": "Sunshine 設定一體化聯動",
        en: "Sunshine Unified Settings",
        ja: "Sunshine 設定連動",
      },
      desc: {
        "zh-CN": "在串流前选单双向同步编码器、码率、音频、麦克风与手柄设置",
        "zh-TW": "在串流前選單雙向同步編碼器、碼率、音訊、麥克風與手把設定",
        en: "Two-way Sunshine encoder, bitrate, audio, mic & gamepad sync",
        ja: "配信前画面でSunshineのエンコーダや音声設定を双方向同期",
      },
    });
    if (!_ssEnabled) return;
  }

  const IS_DIRECT_GATEWAY = Boolean(window.__LNX_DIRECT_PORTS__);
  const nodeMatch = (location.pathname || "").match(/^\/n\/([^/]+)(?:\/|$)/);
  const NODE_ID = nodeMatch ? decodeURIComponent(nodeMatch[1]) : "";
  const IS_LAN_HOST = !IS_DIRECT_GATEWAY && /^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.|127\.|localhost$)/i.test(location.hostname || "");
  if (!IS_DIRECT_GATEWAY && !IS_LAN_HOST && !NODE_ID) return;

  function resolveApiConfig() {
    if (IS_DIRECT_GATEWAY) {
      return {
        base: `/lp-api/sunshine`,
        fetchOpts: { credentials: "same-origin", cache: "no-store" },
      };
    }
    if (IS_LAN_HOST) {
      const lanPort = (Number(location.port) || 8091) + 1;
      return {
        base: `${location.protocol}//${location.hostname}:${lanPort}/lp-api/sunshine`,
        fetchOpts: { mode: "cors", cache: "no-store" },
      };
    }
    return {
      base: `/lp-api/nodes/${encodeURIComponent(NODE_ID)}/sunshine`,
      fetchOpts: { credentials: "same-origin", cache: "no-store" },
    };
  }

  function detectLang() {
    try {
      const ms = JSON.parse(localStorage.getItem("mlSettings") || "{}");
      if (ms && ms.language) {
        const l = String(ms.language).toLowerCase();
        if (l.startsWith("zh-tw") || l.startsWith("zh-hk") || l.includes("hant")) return "zh-TW";
        if (l.startsWith("zh")) return "zh-CN";
        if (l.startsWith("ja")) return "ja";
        if (l.startsWith("en")) return "en";
      }
    } catch (_e) {}
    const cm = document.cookie.match(/(?:^|;\s*)lp_lang=([^;]+)/);
    const raw = (cm ? decodeURIComponent(cm[1]) : (navigator.language || "en")).toLowerCase();
    if (raw.startsWith("zh-tw") || raw.startsWith("zh-hk") || raw.startsWith("zh-mo") || raw.includes("hant")) return "zh-TW";
    if (raw.startsWith("zh")) return "zh-CN";
    if (raw.startsWith("ja")) return "ja";
    return "en";
  }

  const I18N = {
    "zh-CN": {
      connecting: "正在联动被控端 Sunshine…",
      offline: "未连接被控端 Sunshine 联动",
      needUpgrade: "请升级被控端客户端以启用 Sunshine 联动",
      synced: "✓ 已与 Sunshine 联动同步",
      saving: "同步中…",
      savedCfg: "✓ 已同步至 Web 与 Sunshine",
      savedGp: "✓ 手柄设置已即时生效",
      saveErr: "同步失败",
      alignBtn: "一键对齐",
      aligned: "✓ 已对齐冲突项",
      stopSess: "结束被控端会话",
      stopping: "结束中…",
      stopped: "✓ 已结束被控端会话",
      vddRunning: "VDD 运行中",
      vddInstalled: "VDD 待命",
      vddNone: "无 VDD",
      conflictBitrate: (w, s) => `Sunshine 码率上限 ${s}K 低于网页 ${w}K`,
      conflictCodec: (c) => `Sunshine 未开启 ${c.toUpperCase()}`,
      conflictHdr: "Sunshine 未开启 HDR(3)",
      conflictMic: "Sunshine 未开启麦克风透传",
      fpsChange: "被控端刷新率匹配",
      resChange: "被控端分辨率匹配",
      dispPrep: "被控端显示器策略",
      rcMode: "NVENC 码控模式",
      fecPct: "FEC 纠错比例 (%)",
      streamAudio: "启用被控端音频串流",
      audioSink: "被控端音频输出设备",
      micBackend: "麦克风透传后端",
      gamepadType: "模拟手柄类型",
      motionDs4: "陀螺仪模拟为 DS4",
      touchpadDs4: "触控板模拟为 DS4",
      optAuto: "自动跟随网页端",
      optNoop: "保持被控端不变",
      optManual: "手动固定",
      prepNoop: "保持原样（不动屏幕）",
      prepActive: "自动唤醒目标屏",
      prepPrimary: "临时设为主屏",
      prepOnly: "仅开目标屏（关其他屏）",
      prepSecondary: "启用为扩展副屏",
      rcVbr: "VBR 可变码率（动态带宽推荐）",
      rcCbr: "CBR 恒定码率",
      audioDefault: "跟随系统默认播放设备",
      micAuto: "自动选择 (auto)",
      micVb: "虚拟声卡 (vb_cable)",
      micUsbip: "USBIP (usbip_experimental)",
      micDisabled: "禁用 (disabled)",
      micOnline: "已就绪",
      micAbsent: "待机",
      gpAuto: "自动 (Auto)",
      gpX360: "Xbox 360",
      gpDs4: "PS4 DualShock 4",
      gpDs5: "PS5 DualSense",
      gpXone: "Xbox One",
      gpSwitch: "Nintendo Switch Pro",
      modeProfFpsTitle: "⚡ 帧速模式",
      modeProfFpsTag: "WebRTC · 自动 P2P",
      modeProfSafeTitle: "🛡️ 安全模式",
      modeProfSafeTag: "WSS回退 · 1~12M",
      fpsSubRelayTitle: "☁️ 中继",
      fpsSubRelayTag: "TURN · 1~25M",
      fpsSubP2pTitle: "🔗 P2P",
      fpsSubP2pTag: "直连/协同 · ≤40M · ≤90帧",
      fpsSubRelayBanner: "正在配置：⚡ 帧速模式 · ☁️ 中继（经 TURN 中转时生效，独立参数）",
      fpsSubP2pBanner: "正在配置：⚡ 帧速模式 · 🔗 P2P（直连/协同生效，最高 40000 Kbps / 90 帧）",
      fpsRangePill: (minF, maxF) => `最高 ${maxF} 帧 (${minF}–${maxF})`,
      modeProfActive: "当前使用",
      modeProfHint: "帧速模式内置「中继」与「P2P」两套独立视频参数，P2P 最高支持 40000 Kbps / 90 帧；安全模式使用 WSS。",
      modeProfEditing: (title) => `正在配置：${title}（独立参数，切换不影响其他模式）`,
      lblBitrate: "码率 (Kbps)",
      lblFps: "帧率",
      lblRes: "视频分辨率",
      lblWidth: "视频宽度",
      lblHeight: "视频高度",
      resNative: "原生",
      resCustom: "自定义",
      rangePill: (minK, maxK) => `允许范围 ${minK}–${maxK} Kbps`,
      directModeTitle: "🔗 Direct P2P 直连参数",
      directModeTag: "独立 P2P · 无中继/安全模式 · ≤40M · ≤90帧",
      directModeBanner: "正在配置：🔗 Direct P2P 直连画质参数（最高 40000 Kbps / 90 帧，修改后下次启动串流生效）",
      matchDeviceRes: "📱 填入本机屏幕比例",
      screenFillLbl: "画面显示比例（防黑边）",
      screenFillFill: "铺满屏幕（无黑边 · 推荐）",
      screenFillCover: "等比裁切（无黑边 · 略裁边缘）",
      screenFillContain: "原始比例（保留黑边）",
    },
    "zh-TW": {
      connecting: "正在聯動被控端 Sunshine…",
      offline: "未連線被控端 Sunshine 聯動",
      needUpgrade: "請升級被控端用戶端以啟用 Sunshine 聯動",
      synced: "✓ 已與 Sunshine 聯動同步",
      saving: "同步中…",
      savedCfg: "✓ 已同步至 Web 與 Sunshine",
      savedGp: "✓ 手把設定已即時生效",
      saveErr: "同步失敗",
      alignBtn: "一鍵對齊",
      aligned: "✓ 已對齊衝突項",
      stopSess: "結束被控端串流",
      stopping: "結束中…",
      stopped: "✓ 已結束被控端串流",
      vddRunning: "VDD 執行中",
      vddInstalled: "VDD 待命",
      vddNone: "無 VDD",
      conflictBitrate: (w, s) => `Sunshine 碼率上限 ${s}K 低於網頁 ${w}K`,
      conflictCodec: (c) => `Sunshine 未開啟 ${c.toUpperCase()}`,
      conflictHdr: "Sunshine 未開啟 HDR(3)",
      conflictMic: "Sunshine 未開啟麥克風透傳",
      fpsChange: "被控端更新率匹配",
      resChange: "被控端解析度匹配",
      dispPrep: "被控端顯示器策略",
      rcMode: "NVENC 碼控模式",
      fecPct: "FEC 糾錯比例 (%)",
      streamAudio: "啟用被控端音訊串流",
      audioSink: "被控端音訊輸出裝置",
      micBackend: "麥克風透傳後端",
      gamepadType: "模擬手把類型",
      motionDs4: "陀螺儀模擬為 DS4",
      touchpadDs4: "觸控板模擬為 DS4",
      optAuto: "自動跟隨網頁端",
      optNoop: "保持被控端不變",
      optManual: "手動固定",
      prepNoop: "不改變顯示器設定",
      prepActive: "確保目標螢幕啟用",
      prepPrimary: "設為主顯示器",
      prepOnly: "僅啟用目標螢幕",
      prepSecondary: "啟用為延伸副螢幕",
      rcVbr: "VBR 可變碼率（動態頻寬推薦）",
      rcCbr: "CBR 恆定碼率",
      audioDefault: "跟隨系統預設播放裝置",
      micAuto: "自動選擇 (auto)",
      micVb: "虛擬音效卡 (vb_cable)",
      micUsbip: "USBIP (usbip_experimental)",
      micDisabled: "停用 (disabled)",
      micOnline: "已就緒",
      micAbsent: "待機",
      gpAuto: "自動 (Auto)",
      gpX360: "Xbox 360",
      gpDs4: "PS4 DualShock 4",
      gpDs5: "PS5 DualSense",
      gpXone: "Xbox One",
      gpSwitch: "Nintendo Switch Pro",
      modeProfFpsTitle: "⚡ 幀速模式",
      modeProfFpsTag: "WebRTC · 自動 P2P",
      modeProfSafeTitle: "🛡️ 安全模式",
      modeProfSafeTag: "WSS回退 · 1~12M",
      fpsSubRelayTitle: "☁️ 中繼",
      fpsSubRelayTag: "TURN · 1~25M",
      fpsSubP2pTitle: "🔗 P2P",
      fpsSubP2pTag: "直連/協同 · ≤40M · ≤90幀",
      fpsSubRelayBanner: "正在設定：⚡ 幀速模式 · ☁️ 中繼（經 TURN 中轉時生效，獨立參數）",
      fpsSubP2pBanner: "正在設定：⚡ 幀速模式 · 🔗 P2P（直連/協同生效，最高 40000 Kbps / 90 幀）",
      fpsRangePill: (minF, maxF) => `最高 ${maxF} 幀 (${minF}–${maxF})`,
      modeProfActive: "目前使用",
      modeProfHint: "幀速模式內建「中繼」與「P2P」兩套獨立視訊參數，P2P 最高支援 40000 Kbps / 90 幀；安全模式使用 WSS。",
      modeProfEditing: (title) => `正在設定：${title}（獨立參數，切換不影響其他模式）`,
      lblBitrate: "碼率 (Kbps)",
      lblFps: "幀率",
      lblRes: "視訊解析度",
      lblWidth: "視訊寬度",
      lblHeight: "視訊高度",
      resNative: "原生",
      resCustom: "自訂",
      rangePill: (minK, maxK) => `允許範圍 ${minK}–${maxK} Kbps`,
      directModeTitle: "🔗 Direct P2P 直連參數",
      directModeTag: "獨立 P2P · 無中繼/安全模式 · ≤40M · ≤90幀",
      directModeBanner: "正在設定：🔗 Direct P2P 直連畫質參數（最高 40000 Kbps / 90 幀，修改後下次啟動串流生效）",
      matchDeviceRes: "📱 套用本機螢幕比例",
      screenFillLbl: "畫面顯示比例（防黑邊）",
      screenFillFill: "鋪滿螢幕（無黑邊 · 推薦）",
      screenFillCover: "等比裁切（無黑邊 · 略裁邊緣）",
      screenFillContain: "原始比例（保留黑邊）",
    },
    en: {
      connecting: "Syncing with host Sunshine…",
      offline: "Host Sunshine sync unavailable",
      needUpgrade: "Update host LumiNoxe client to enable Sunshine sync",
      synced: "✓ Synced with host Sunshine",
      saving: "Syncing…",
      savedCfg: "✓ Synced to Web & Sunshine",
      savedGp: "✓ Gamepad applied live",
      saveErr: "Sync failed",
      alignBtn: "Auto-Align",
      aligned: "✓ Aligned settings",
      stopSess: "Stop Host Session",
      stopping: "Stopping…",
      stopped: "✓ Host session stopped",
      vddRunning: "VDD Active",
      vddInstalled: "VDD Ready",
      vddNone: "No VDD",
      conflictBitrate: (w, s) => `Sunshine cap ${s}K < Web ${w}K`,
      conflictCodec: (c) => `Sunshine disabled ${c.toUpperCase()}`,
      conflictHdr: "Sunshine HDR(3) not enabled",
      conflictMic: "Sunshine mic streaming disabled",
      fpsChange: "Host Refresh Rate Match",
      resChange: "Host Resolution Match",
      dispPrep: "Host Display Preparation",
      rcMode: "NVENC Rate Control",
      fecPct: "FEC Redundancy (%)",
      streamAudio: "Stream Host Audio",
      audioSink: "Host Audio Output Device",
      micBackend: "Microphone Backend",
      gamepadType: "Emulated Controller",
      motionDs4: "Motion as DS4",
      touchpadDs4: "Touchpad as DS4",
      optAuto: "Follow Web",
      optNoop: "Keep Host Unchanged",
      optManual: "Manual",
      prepNoop: "Do not change topology",
      prepActive: "Ensure target display active",
      prepPrimary: "Set as primary display",
      prepOnly: "Use target display only",
      prepSecondary: "Enable as secondary display",
      rcVbr: "VBR (Recommended)",
      rcCbr: "CBR (Constant)",
      audioDefault: "System Default Playback Device",
      micAuto: "Auto",
      micVb: "Virtual Cable (vb_cable)",
      micUsbip: "USBIP (usbip_experimental)",
      micDisabled: "Disabled",
      micOnline: "Ready",
      micAbsent: "Idle",
      gpAuto: "Auto",
      gpX360: "Xbox 360",
      gpDs4: "PS4 DualShock 4",
      gpDs5: "PS5 DualSense",
      gpXone: "Xbox One",
      gpSwitch: "Nintendo Switch Pro",
      modeProfFpsTitle: "⚡ FPS Mode",
      modeProfFpsTag: "WebRTC · Auto P2P",
      modeProfSafeTitle: "🛡️ Safe Mode",
      modeProfSafeTag: "WSS · 1–12M",
      fpsSubRelayTitle: "☁️ Relay",
      fpsSubRelayTag: "TURN · 1–25M",
      fpsSubP2pTitle: "🔗 P2P",
      fpsSubP2pTag: "Direct/Helper · ≤40M · ≤90fps",
      fpsSubRelayBanner: "Editing: ⚡ FPS Mode · ☁️ Relay (independent profile used over TURN relay)",
      fpsSubP2pBanner: "Editing: ⚡ FPS Mode · 🔗 P2P (direct/helper profile, max 40000 Kbps / 90 FPS)",
      fpsRangePill: (minF, maxF) => `Max ${maxF} FPS (${minF}–${maxF})`,
      modeProfActive: "Active",
      modeProfHint: "FPS mode has two independent sub-profiles (Relay & P2P, up to 40000 Kbps / 90 FPS on P2P). Safe mode uses WSS.",
      modeProfEditing: (title) => `Editing: ${title} (independent profile — never affects other modes)`,
      lblBitrate: "Bitrate (Kbps)",
      lblFps: "FPS",
      lblRes: "Video Size",
      lblWidth: "Video Width",
      lblHeight: "Video Height",
      resNative: "Native",
      resCustom: "Custom",
      rangePill: (minK, maxK) => `Range ${minK}–${maxK} Kbps`,
      directModeTitle: "🔗 Direct P2P Settings",
      directModeTag: "Standalone P2P · No Relay/Safe · ≤40M · ≤90fps",
      directModeBanner: "Editing: 🔗 Direct P2P Profile (max 40000 Kbps / 90 FPS — no relay or Safe Mode)",
      matchDeviceRes: "📱 Match Screen Aspect",
      screenFillLbl: "Screen Fit (Anti-Black-Bar)",
      screenFillFill: "Stretch Fill (Full Screen · Recommended)",
      screenFillCover: "Aspect Cover (Crop Edges)",
      screenFillContain: "Original Aspect (Letterbox)",
    },
    ja: {
      connecting: "ホスト Sunshine と連動中…",
      offline: "Sunshine 連動を利用できません",
      needUpgrade: "ホスト側クライアントを更新してください",
      synced: "✓ Sunshine と連動同期済",
      saving: "同期中…",
      savedCfg: "✓ Web と Sunshine に同期済",
      savedGp: "✓ コントローラー即時反映",
      saveErr: "同期失敗",
      alignBtn: "一括同期",
      aligned: "✓ 競合を同期しました",
      stopSess: "ホスト配信を終了",
      stopping: "終了中…",
      stopped: "✓ セッションを終了しました",
      vddRunning: "VDD 稼働中",
      vddInstalled: "VDD 待機中",
      vddNone: "VDD なし",
      conflictBitrate: (w, s) => `Sunshine 上限 ${s}K < Web ${w}K`,
      conflictCodec: (c) => `Sunshine で ${c.toUpperCase()} が無効`,
      conflictHdr: "Sunshine で HDR(3) が無効",
      conflictMic: "Sunshine でマイク転送が無効",
      fpsChange: "ホストリフレッシュレート一致",
      resChange: "ホスト解像度一致",
      dispPrep: "ホストディスプレイ準備",
      rcMode: "NVENC レート制御",
      fecPct: "FEC 冗長率 (%)",
      streamAudio: "ホスト音声ストリーミング",
      audioSink: "ホスト音声出力デバイス",
      micBackend: "マイク転送バックエンド",
      gamepadType: "仮想コントローラー種別",
      motionDs4: "ジャイロを DS4 として送信",
      touchpadDs4: "タッチパッドを DS4 として送信",
      optAuto: "Web に合わせる",
      optNoop: "ホストを変更しない",
      optManual: "手動",
      prepNoop: "構成を変更しない",
      prepActive: "対象画面を有効化",
      prepPrimary: "メイン画面に設定",
      prepOnly: "対象画面のみ有効化",
      prepSecondary: "サブ画面として有効化",
      rcVbr: "VBR 可変（推奨）",
      rcCbr: "CBR 固定",
      audioDefault: "システム既定の再生デバイス",
      micAuto: "自動 (auto)",
      micVb: "仮想ケーブル (vb_cable)",
      micUsbip: "USBIP (usbip_experimental)",
      micDisabled: "無効 (disabled)",
      micOnline: "準備完了",
      micAbsent: "待機",
      gpAuto: "自動 (Auto)",
      gpX360: "Xbox 360",
      gpDs4: "PS4 DualShock 4",
      gpDs5: "PS5 DualSense",
      gpXone: "Xbox One",
      gpSwitch: "Nintendo Switch Pro",
      modeProfFpsTitle: "⚡ フレーム優先",
      modeProfFpsTag: "WebRTC · 自動 P2P",
      modeProfSafeTitle: "🛡️ セーフモード",
      modeProfSafeTag: "WSS · 1~12M",
      fpsSubRelayTitle: "☁️ 中継",
      fpsSubRelayTag: "TURN · 1~25M",
      fpsSubP2pTitle: "🔗 P2P",
      fpsSubP2pTag: "直結/協調 · ≤40M · ≤90fps",
      fpsSubRelayBanner: "設定中：⚡ フレーム優先 · ☁️ 中継（TURN 中継時に適用される独立設定）",
      fpsSubP2pBanner: "設定中：⚡ フレーム優先 · 🔗 P2P（直結・協調時に適用、最大 40000 Kbps / 90 FPS）",
      fpsRangePill: (minF, maxF) => `最大 ${maxF} FPS (${minF}–${maxF})`,
      modeProfActive: "使用中",
      modeProfHint: "フレーム優先には「中継」と「P2P（最大 40000 Kbps / 90 FPS）」の2つの独立サブ設定があります。セーフモードは WSS を使用します。",
      modeProfEditing: (title) => `設定中：${title}（独立設定・他モードに影響しません）`,
      lblBitrate: "ビットレート (Kbps)",
      lblFps: "FPS",
      lblRes: "解像度",
      lblWidth: "幅",
      lblHeight: "高さ",
      resNative: "ネイティブ",
      resCustom: "カスタム",
      rangePill: (minK, maxK) => `範囲 ${minK}–${maxK} Kbps`,
      directModeTitle: "🔗 Direct P2P 直結設定",
      directModeTag: "独立 P2P · 中継/セーフなし · ≤40M · ≤90fps",
      directModeBanner: "設定中：🔗 Direct P2P 直結プロファイル（最大 40000 Kbps / 90 FPS）",
      matchDeviceRes: "📱 画面比率に合わせる",
      screenFillLbl: "画面表示（黒帯対策）",
      screenFillFill: "全画面引き伸ばし（黒帯なし・推奨）",
      screenFillCover: "アスペクト比維持（余白なし）",
      screenFillContain: "元の比率（黒帯あり）",
    },
  };

  function getT() {
    return I18N[detectLang()] || I18N.en;
  }

  function injectStyles() {
    if (document.getElementById("lp-sun-unified-style")) return;
    const s = document.createElement("style");
    s.id = "lp-sun-unified-style";
    s.textContent = `
      .lp-sun-topbar {
        grid-column: 1 / -1;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        flex-wrap: wrap;
        margin: 0 0 6px;
        padding: 9px 14px;
        border-radius: 8px;
        background: rgba(255, 255, 255, 0.06);
        border: 1px solid rgba(148, 163, 184, 0.18);
        font-size: 13px;
        color: rgba(255, 255, 255, 0.9);
      }
      .lp-sun-topbar-left, .lp-sun-topbar-right {
        display: inline-flex;
        align-items: center;
        gap: 8px;
        flex-wrap: wrap;
      }
      .lp-sun-meta {
        color: rgba(255, 255, 255, 0.78);
        font-size: 12.5px;
      }
      .lp-sun-badge {
        font-size: 12px;
        font-weight: 600;
        color: rgba(255, 255, 255, 0.8);
      }
      .lp-sun-badge.ok { color: #4ade80; }
      .lp-sun-badge.warn { color: #fbbf24; }
      .lp-sun-badge.err { color: #f87171; }
      .lp-sun-mini-btn {
        background: rgba(255, 255, 255, 0.12);
        color: #fff;
        border: 1px solid rgba(255, 255, 255, 0.22);
        border-radius: 6px;
        padding: 3px 10px;
        font-size: 12px;
        cursor: pointer;
      }
      .lp-sun-mini-btn:hover { background: rgba(59, 130, 246, 0.45); }
      .lp-sun-mini-btn.danger {
        background: rgba(185, 28, 28, 0.35);
        border-color: rgba(248, 113, 113, 0.45);
      }
      .lp-sun-mini-btn:disabled { opacity: 0.55; cursor: not-allowed; }

      /* Per-mode independent video profile selector bar */
      .lp-mode-prof-bar {
        grid-column: 1 / -1 !important;
        display: flex !important;
        flex-direction: column !important;
        gap: 8px !important;
        padding: 10px 12px !important;
        border-radius: 10px !important;
        background: rgba(15, 23, 42, 0.58) !important;
        border: 1px solid rgba(56, 189, 248, 0.28) !important;
        box-sizing: border-box !important;
      }
      .lp-mode-prof-tabs {
        display: grid !important;
        grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
        gap: 10px !important;
      }
      .lp-mode-prof-btn {
        display: flex !important;
        align-items: center !important;
        justify-content: space-between !important;
        gap: 8px !important;
        padding: 10px 14px !important;
        border-radius: 8px !important;
        border: 1px solid rgba(148, 163, 184, 0.24) !important;
        background: rgba(30, 41, 59, 0.55) !important;
        color: #e2e8f0 !important;
        text-align: left !important;
        cursor: pointer !important;
        transition: all 0.15s ease !important;
      }
      .lp-mode-prof-btn:hover {
        border-color: rgba(56, 189, 248, 0.55) !important;
        background: rgba(30, 58, 138, 0.32) !important;
      }
      .lp-mode-prof-btn.active {
        border-color: rgba(34, 211, 238, 0.85) !important;
        background: linear-gradient(135deg, rgba(14, 116, 144, 0.42), rgba(30, 64, 175, 0.34)) !important;
        box-shadow: 0 0 0 1px rgba(34, 211, 238, 0.32) inset !important;
      }
      .lp-mode-prof-btn.active.safe {
        border-color: rgba(74, 222, 128, 0.8) !important;
        background: linear-gradient(135deg, rgba(21, 128, 61, 0.36), rgba(15, 118, 110, 0.3)) !important;
        box-shadow: 0 0 0 1px rgba(74, 222, 128, 0.28) inset !important;
      }
      .lp-bitrate-range-pill {
        display: inline-flex !important;
        align-items: center !important;
        padding: 2px 8px !important;
        border-radius: 999px !important;
        font-size: 11px !important;
        font-weight: 600 !important;
        font-family: ui-monospace, Consolas, monospace !important;
        background: rgba(56, 189, 248, 0.14) !important;
        border: 1px solid rgba(56, 189, 248, 0.36) !important;
        color: #7dd3fc !important;
        white-space: nowrap !important;
      }
      .lp-mp-main {
        display: flex !important;
        flex-direction: column !important;
        gap: 3px !important;
        min-width: 0 !important;
      }
      .lp-mp-head {
        display: flex !important;
        align-items: center !important;
        gap: 6px !important;
        flex-wrap: wrap !important;
      }
      .lp-mp-title {
        font-size: 13.5px !important;
        font-weight: 700 !important;
        color: #f8fafc !important;
      }
      .lp-mp-tag {
        font-size: 11px !important;
        color: #94a3b8 !important;
        padding: 1px 6px !important;
        border-radius: 999px !important;
        background: rgba(15, 23, 42, 0.65) !important;
      }
      .lp-mp-summary {
        font-size: 12px !important;
        font-family: ui-monospace, Consolas, monospace !important;
        color: #7dd3fc !important;
      }
      .lp-mode-prof-btn.safe .lp-mp-summary {
        color: #86efac !important;
      }
      .lp-mp-badge {
        flex: 0 0 auto !important;
        font-size: 11px !important;
        font-weight: 700 !important;
        padding: 3px 8px !important;
        border-radius: 999px !important;
        background: rgba(34, 211, 238, 0.22) !important;
        color: #67e8f9 !important;
        border: 1px solid rgba(34, 211, 238, 0.45) !important;
      }
      .lp-mode-prof-btn.safe .lp-mp-badge {
        background: rgba(74, 222, 128, 0.2) !important;
        color: #86efac !important;
        border-color: rgba(74, 222, 128, 0.45) !important;
      }
      .lp-mode-prof-hint {
        font-size: 11.5px !important;
        color: rgba(203, 213, 225, 0.78) !important;
        line-height: 1.4 !important;
      }
      .lp-native-video-hidden {
        display: none !important;
      }
      .lp-mode-prof-panel {
        display: none !important;
        grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
        gap: 10px 14px !important;
        margin-top: 4px !important;
        padding: 12px !important;
        border-radius: 9px !important;
        background: rgba(15, 23, 42, 0.48) !important;
        border: 1px solid rgba(56, 189, 248, 0.28) !important;
        box-sizing: border-box !important;
      }
      .lp-mode-prof-panel.active {
        display: grid !important;
      }
      .lp-mode-prof-panel.mode-fps {
        border-color: rgba(34, 211, 238, 0.42) !important;
      }
      .lp-mode-prof-panel.mode-safe {
        border-color: rgba(74, 222, 128, 0.42) !important;
      }
      .lp-mp-panel-banner {
        grid-column: 1 / -1 !important;
        font-size: 12px !important;
        font-weight: 600 !important;
        color: #7dd3fc !important;
        padding: 0 2px 2px !important;
      }
      .lp-mode-prof-panel.mode-safe .lp-mp-panel-banner {
        color: #86efac !important;
      }
      .lp-mode-prof-panel > .input-div {
        display: flex !important;
        align-items: center !important;
        justify-content: space-between !important;
        gap: 12px !important;
        padding: 10px 14px !important;
        margin: 0 !important;
        border-radius: 9px !important;
        background: rgba(255, 255, 255, 0.045) !important;
        border: 1px solid rgba(148, 163, 184, 0.16) !important;
        min-height: 46px !important;
        box-sizing: border-box !important;
      }
      .lp-mode-prof-panel > .input-div.lp-full-row {
        grid-column: 1 / -1 !important;
        flex-wrap: wrap !important;
      }
      .lp-mode-prof-panel > .input-div > label {
        display: inline-flex !important;
        align-items: center !important;
        gap: 6px !important;
        flex: 1 1 auto !important;
        min-width: 0 !important;
        margin: 0 !important;
        font-size: 13.5px !important;
        line-height: 1.35 !important;
      }
      .lp-mode-prof-panel > .input-div > input[type="number"],
      .lp-mode-prof-panel > .input-div > select {
        flex: 0 0 auto !important;
        max-width: 52% !important;
        margin: 0 !important;
      }
      .lp-mode-prof-panel > .input-div.lp-full-row > input[type="range"],
      .lp-fps-subpanel > .input-div.lp-full-row > input[type="range"] {
        flex: 1 1 100% !important;
        width: 100% !important;
        margin: 4px 0 0 !important;
      }
      /* FPS Mode internal Relay / P2P sub-mode segmented tabs & isolated sub-panels */
      .lp-fps-subtabs {
        grid-column: 1 / -1 !important;
        display: grid !important;
        grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
        gap: 8px !important;
        margin-bottom: 2px !important;
      }
      .lp-fps-subtab {
        display: flex !important;
        flex-direction: column !important;
        align-items: flex-start !important;
        gap: 3px !important;
        padding: 9px 12px !important;
        border-radius: 9px !important;
        border: 1px solid rgba(148, 163, 184, 0.24) !important;
        background: rgba(30, 41, 59, 0.45) !important;
        color: #cbd5e1 !important;
        cursor: pointer !important;
        text-align: left !important;
        transition: all 0.15s ease !important;
      }
      .lp-fps-subtab:hover {
        border-color: rgba(56, 189, 248, 0.55) !important;
      }
      .lp-fps-subtab.active {
        border-color: rgba(34, 211, 238, 0.85) !important;
        background: rgba(14, 116, 144, 0.34) !important;
      }
      .lp-fps-subtab.active.sub-p2p {
        border-color: rgba(74, 222, 128, 0.85) !important;
        background: rgba(21, 128, 61, 0.28) !important;
      }
      .lp-fps-subhead {
        display: flex !important;
        align-items: center !important;
        gap: 6px !important;
        flex-wrap: wrap !important;
      }
      .lp-fps-subtitle {
        font-size: 13px !important;
        font-weight: 700 !important;
      }
      .lp-fps-subsum {
        font-size: 11.5px !important;
        font-family: ui-monospace, Consolas, monospace !important;
        color: #7dd3fc !important;
      }
      .lp-fps-subtab.sub-p2p .lp-fps-subsum {
        color: #86efac !important;
      }
      .lp-fps-subpanel {
        grid-column: 1 / -1 !important;
        display: none !important;
        grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
        gap: 10px 14px !important;
      }
      .lp-fps-subpanel.active {
        display: grid !important;
      }
      .lp-fps-subpanel > .input-div {
        display: flex !important;
        align-items: center !important;
        justify-content: space-between !important;
        gap: 12px !important;
        padding: 10px 14px !important;
        margin: 0 !important;
        border-radius: 9px !important;
        background: rgba(255, 255, 255, 0.045) !important;
        border: 1px solid rgba(148, 163, 184, 0.16) !important;
        min-height: 46px !important;
        box-sizing: border-box !important;
      }
      .lp-fps-subpanel > .input-div.lp-full-row {
        grid-column: 1 / -1 !important;
        flex-wrap: wrap !important;
      }
      .lp-fps-subpanel > .input-div > label {
        display: inline-flex !important;
        align-items: center !important;
        gap: 6px !important;
        flex: 1 1 auto !important;
        min-width: 0 !important;
        margin: 0 !important;
        font-size: 13.5px !important;
        line-height: 1.35 !important;
      }
      .lp-fps-subpanel > .input-div > input[type="number"],
      .lp-fps-subpanel > .input-div > select {
        flex: 0 0 auto !important;
        max-width: 52% !important;
        margin: 0 !important;
      }
      @media (max-width: 680px) {
        .lp-mode-prof-tabs,
        .lp-fps-subtabs {
          grid-template-columns: 1fr !important;
        }
        .lp-mode-prof-panel,
        .lp-fps-subpanel {
          grid-template-columns: 1fr !important;
        }
      }

      /* Full-width balanced 2-column grid for pre-stream .settings */
      .settings {
        display: grid !important;
        grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
        gap: 10px 18px !important;
        width: min(1220px, calc(100% - 32px)) !important;
        margin: 10px auto 36px !important;
        padding: 16px 20px 24px !important;
        box-sizing: border-box !important;
        align-items: stretch !important;
      }
      .settings > h3 {
        grid-column: 1 / -1 !important;
        margin: 14px 0 2px !important;
        padding-bottom: 6px !important;
        border-bottom: 1px solid rgba(148, 163, 184, 0.22) !important;
        font-size: 15px !important;
        font-weight: 700 !important;
        color: #93c5fd !important;
      }
      .settings > .input-div {
        display: flex !important;
        align-items: center !important;
        justify-content: space-between !important;
        gap: 12px !important;
        padding: 10px 14px !important;
        margin: 0 !important;
        border-radius: 9px !important;
        background: rgba(255, 255, 255, 0.045) !important;
        border: 1px solid rgba(148, 163, 184, 0.16) !important;
        min-height: 46px !important;
        box-sizing: border-box !important;
        transition: background 0.15s, border-color 0.15s !important;
      }
      .settings > .lp-native-video-hidden,
      .settings > .input-div.lp-native-video-hidden,
      .lp-native-video-hidden {
        display: none !important;
      }
      .settings > .input-div:hover {
        background: rgba(59, 130, 246, 0.09) !important;
        border-color: rgba(96, 165, 250, 0.36) !important;
      }
      .settings > .input-div > label {
        display: inline-flex !important;
        align-items: center !important;
        gap: 6px !important;
        flex: 1 1 auto !important;
        min-width: 0 !important;
        margin: 0 !important;
        font-size: 13.5px !important;
        line-height: 1.35 !important;
      }
      .settings > .input-div > select,
      .settings > .input-div > input[type="number"],
      .settings > .input-div > input[type="text"],
      .settings > .input-div > .select-polyfill-wrapper {
        flex: 0 0 auto !important;
        max-width: 52% !important;
        margin: 0 !important;
      }
      .settings > .input-div > input[type="checkbox"] {
        flex: 0 0 auto !important;
        margin: 0 !important;
      }
      .settings > .input-div.lp-full-row {
        grid-column: 1 / -1 !important;
        flex-wrap: wrap !important;
      }
      .settings > .input-div.lp-full-row > input[type="range"] {
        flex: 1 1 200px !important;
        margin: 0 6px !important;
      }
      @media (max-width: 820px) {
        .settings {
          grid-template-columns: 1fr !important;
          width: calc(100% - 16px) !important;
          padding: 12px 10px 28px !important;
          gap: 8px !important;
        }
      }

      /* Small '?' help icon + floating tooltip (hover & touch long-press) */
      .lp-help-q {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        width: 17px;
        height: 17px;
        min-width: 17px;
        border-radius: 50%;
        background: rgba(148, 163, 184, 0.2);
        border: 1px solid rgba(148, 163, 184, 0.42);
        color: #cbd5e1;
        font-size: 11px;
        font-weight: 700;
        line-height: 1;
        cursor: help;
        user-select: none;
        -webkit-user-select: none;
        -webkit-touch-callout: none;
        vertical-align: middle;
        flex-shrink: 0;
        transition: background 0.15s, color 0.15s, border-color 0.15s;
      }
      .lp-help-q:hover, .lp-help-q.active {
        background: rgba(59, 130, 246, 0.45);
        border-color: rgba(147, 197, 253, 0.8);
        color: #ffffff;
      }
      #lp-help-tooltip {
        position: fixed;
        z-index: 100050;
        max-width: min(320px, calc(100vw - 24px));
        padding: 9px 12px;
        border-radius: 9px;
        background: rgba(10, 18, 34, 0.96);
        border: 1px solid rgba(96, 165, 250, 0.45);
        color: #f1f5f9;
        font-size: 12.5px;
        line-height: 1.5;
        box-shadow: 0 8px 26px rgba(0, 0, 0, 0.5);
        pointer-events: none;
        opacity: 0;
        transform: translateY(4px);
        transition: opacity 0.14s ease, transform 0.14s ease;
      }
      #lp-help-tooltip.show {
        opacity: 1;
        transform: translateY(0);
      }
    `;
    (document.head || document.documentElement).appendChild(s);
  }

  const HELP_TIPS = {
    zh: {
      sidebarEdge: "串流时侧边栏悬浮按钮停靠在屏幕的哪一侧（左 / 右 / 上 / 下）。",
      hideSidebarButton: "开启后隐藏画面边缘的侧边栏图标，鼠标悬停或滑到边缘时才显示。",
      bitrate: "目标视频码率（Kbps）。数值越高画质越清晰，但越吃上行带宽；调高时会自动放宽被控端 Sunshine 码率上限。",
      fps: "目标串流帧率（如 60 / 120 FPS）。帧率越高越流畅，同时更考验网络与解码性能。",
      "lp-sun-fps-change": "开始串流时，是否让被控端显示器自动切换到与网页端一致的刷新率。",
      videoSize: "串流画面分辨率预设；选「原生」会尽量匹配当前设备屏幕分辨率与比例。",
      videoSizeWidth: "自定义串流画面的宽度（像素），仅在分辨率选「自定义」时生效。",
      videoSizeHeight: "自定义串流画面的高度（像素），仅在分辨率选「自定义」时生效。",
      "lp-sun-res-change": "开始串流时，是否让被控端电脑自动切换分辨率以匹配网页端，减少黑边。",
      "lp-sun-disp-prep": "开始串流时对被控端多屏/虚拟屏的处理方式：保持原样、自动唤醒、临时设为主屏，或仅开目标屏并关闭其他实体屏。",
      videoCodec: "视频编码格式。H.264 兼容性最好；H.265 / AV1 同画质下所需带宽更低；切换时会自动同步开启被控端 Sunshine 对应编码。",
      forceVideoElementRenderer: "强制使用浏览器原生 video 标签渲染，部分设备可降低功耗或改善兼容性。",
      canvasRenderer: "改用 Canvas 2D 绘制视频帧，适合旧浏览器或特定缩放兼容场景。",
      canvasVsync: "按屏幕刷新率同步绘制画面，可减少撕裂及 WebSocket 模式下的闪黑。",
      hdr: "开启 10-bit HDR 高动态范围画面（需双端屏幕与系统支持）；开启时自动同步打开 Sunshine HDR 切换与 10-bit 编码。",
      "lp-sun-rc-mode": "NVENC 编码码控模式。推荐 VBR（可变码率），静止画面自动降低传输带宽，配合安全模式与闲置降码率效果最佳。",
      "lp-sun-fec": "前向纠错冗余包比例。WebRTC 帧速模式（UDP）建议保持 20% 抗丢包；纯 WSS 安全模式走 TCP 可适当调低。",
      playAudioLocal: "开启后被控端电脑本机扬声器也会同时出声；关闭时仅在控制端播放声音。",
      "lp-sun-audio-sink": "指定 Sunshine 捕获哪个播放设备的声音；默认跟随 Windows 系统默认输出设备。",
      "lp-sun-stream-audio": "控制被控端 Sunshine 是否向网页端传输声音。",
      microphone: "将控制端设备的麦克风语音实时传回被控端电脑；开启时自动同步启用 Sunshine 麦克风透传。",
      "lp-sun-mic-backend": "被控端接收麦克风语音所用的虚拟声卡/驱动后端（推荐自动选择；括号内为当前驱动状态）。",
      mouseScrollMode: "鼠标滚轮模式。高分辨率适合触控板平滑滚动；普通模式适合传统滚轮。",
      mouseMode: "进入串流时的默认鼠标操作模式（跟随光标 / 相对位移锁鼠标 / 本地光标 / 点按拖动）。",
      touchMode: "触屏设备进入串流时的默认操作方式（推荐直接触控；也可切换为模拟触控板）。",
      localCursorSensitivity: "本地光标与相对触控板移动的灵敏度倍率。",
      controllerInvertAB: "互换手柄 A / B 按键（Switch 与 Xbox 布局切换常用）。",
      controllerInvertXY: "互换手柄 X / Y 按键（Switch 与 Xbox 布局切换常用）。",
      controllerSendIntervalOverride: "自定义手柄状态上报间隔（毫秒），留空则使用默认刷新频率。",
      "lp-sun-gp-type": "被控端模拟给游戏的虚拟手柄类型（Xbox 360 / PS4 / PS5 / Switch Pro），修改后即时生效。",
      "lp-sun-gp-motion": "将手柄陀螺仪体感数据模拟为 PS4 DS4 传给游戏（即时生效）。",
      "lp-sun-gp-touchpad": "将手柄触控板输入模拟为 PS4 DS4 触控板传给游戏（即时生效）。",
      dataTransport: "串流传输协议。WebSocket (WSS) 走 443 端口最稳且防 QoS；自动/WebRTC 优先 UDP 低延迟。",
      transport: "串流传输协议。WebSocket (WSS) 走 443 端口最稳且防 QoS；自动/WebRTC 优先 UDP 低延迟。",
      "lp-set-conn-pref": "WebRTC 帧速模式下的网络路径偏好：直连优先（弱网优先降码保 P2P，不消耗云端中转）、体验优先（P2P 严重受限时提示切 TURN）、仅限直连（严禁走任何云端中继）。",
      "lp-set-abr": "开启后，串流中检测到持续丢包或缓冲膨胀（Bufferbloat）时自动微调 Sunshine 实时码率，网络恢复后再平滑抬回目标码率。",
      "lp-set-p2p-auto": "当帧速模式当前经 TURN/WSS 中转且后台探测到 P2P 直连已恢复时，自动触发升级重连（关闭时仅顶部弹窗提示，由您手动点击确认）。",
      "lp-set-screen-fill": "消除手机/宽屏串流两侧黑边：「铺满屏幕」直接适配全面屏无黑边且触控坐标1:1精准；「等比裁切」保持比例填满屏幕（会略裁上下/左右边缘）；「原始比例」保留传统黑边。",
      language: "设置 Moonlight Web 网页界面的显示语言。",
      enterFullscreenOnStreamStart: "启动串流时一次性自动全屏（由 LumiNoxe 在点击启动时直接全屏，退出后不再强制拉回）。",
      toggleFullscreenWithKeybind: "已内置 F11 快捷键随时切换全屏；勾选此项仅额外保留原版 Ctrl + Shift + I 组合键。",
      pageStyle: "切换网页界面主题样式（Standard 深蓝风格 / Moonlight 经典紧凑风格）。",
      useSelectElementPolyfill: "用自定义下拉框替代浏览器原生下拉框，可修复部分移动浏览器下拉显示异常。",
    },
    en: {
      sidebarEdge: "Which screen edge the in-stream sidebar docks to.",
      hideSidebarButton: "Hide the sidebar handle until hovered or touched at the edge.",
      bitrate: "Target video bitrate in Kbps. Higher means sharper image; raising it automatically lifts Sunshine's max bitrate cap.",
      fps: "Target streaming frame rate (e.g. 60 / 120 FPS).",
      "lp-sun-fps-change": "Automatically switch the host display refresh rate to match the web FPS.",
      videoSize: "Stream resolution preset; Native matches your current screen aspect ratio.",
      videoSizeWidth: "Custom stream width in pixels (used when Resolution is set to Custom).",
      videoSizeHeight: "Custom stream height in pixels (used when Resolution is set to Custom).",
      "lp-sun-res-change": "Automatically change the host display resolution to match the web stream.",
      "lp-sun-disp-prep": "How Sunshine prepares host displays on stream start (keep unchanged, wake display, set primary, or use target display only).",
      videoCodec: "Video codec (H.264 / H.265 / AV1). Switching automatically enables the matching codec on Sunshine.",
      forceVideoElementRenderer: "Force native browser <video> rendering for lower power or compatibility.",
      canvasRenderer: "Render video frames using HTML5 Canvas 2D.",
      canvasVsync: "Sync frame drawing with display refresh rate to reduce tearing and flicker.",
      hdr: "Enable 10-bit HDR streaming; automatically enables Sunshine HDR prep and 10-bit codec.",
      "lp-sun-rc-mode": "NVENC rate control. VBR is recommended to save 70–80% bandwidth on static screens.",
      "lp-sun-fec": "Forward Error Correction redundancy (%). 20% recommended for WebRTC UDP; lower works fine for WSS TCP.",
      playAudioLocal: "Also play audio on the host PC speakers during streaming.",
      "lp-sun-audio-sink": "Select which host playback audio device Sunshine captures.",
      "lp-sun-stream-audio": "Enable or disable audio streaming from Sunshine.",
      microphone: "Send your local microphone audio to the host PC (automatically enables Sunshine mic redirect).",
      "lp-sun-mic-backend": "Virtual microphone driver backend used on the host PC.",
      mouseScrollMode: "High-res smooth scrolling for trackpads vs standard notched mouse wheel.",
      mouseMode: "Default mouse input mode when starting a stream.",
      touchMode: "Default touchscreen mode (Direct Touch recommended, or virtual trackpad).",
      localCursorSensitivity: "Pointer speed multiplier for local cursor / trackpad modes.",
      controllerInvertAB: "Swap A and B gamepad buttons.",
      controllerInvertXY: "Swap X and Y gamepad buttons.",
      controllerSendIntervalOverride: "Override controller polling interval in milliseconds.",
      "lp-sun-gp-type": "Virtual controller type emulated on the host PC (applies immediately).",
      "lp-sun-gp-motion": "Forward controller gyro/motion as PS4 DualShock 4 (applies immediately).",
      "lp-sun-gp-touchpad": "Forward controller touchpad input as PS4 DualShock 4 (applies immediately).",
      dataTransport: "Transport protocol: WebSocket (WSS 443) is most stable; Auto/WebRTC prefers low-latency UDP.",
      transport: "Transport protocol: WebSocket (WSS 443) is most stable; Auto/WebRTC prefers low-latency UDP.",
      "lp-set-conn-pref": "WebRTC route preference: P2P First (preserve direct P2P), Quality First (allow TURN fallback on severe throttling), or P2P Only (forbid relay).",
      "lp-set-abr": "Automatically adjust Sunshine runtime bitrate when packet loss or bufferbloat is detected, and smoothly recover when clear.",
      "lp-set-p2p-auto": "Automatically upgrade from TURN/WSS back to direct P2P when background probing detects a direct path (otherwise shows a confirmation pill).",
      "lp-set-screen-fill": "Eliminate mobile/ultrawide black borders: Stretch Fill fills the full viewport cleanly with accurate 1:1 touch mapping; Aspect Cover crops edges cleanly; Original preserves letterbox borders.",
      language: "Web UI display language.",
      enterFullscreenOnStreamStart: "Automatically enter fullscreen when streaming starts.",
      toggleFullscreenWithKeybind: "F11 toggles fullscreen by default (built-in); enabling this also keeps legacy Ctrl + Shift + I.",
      pageStyle: "Switch between Standard and Moonlight compact UI themes.",
      useSelectElementPolyfill: "Use custom dropdown component instead of browser native select.",
    },
  };

  let tipEl = null;
  let activeQ = null;
  function ensureTooltip() {
    if (tipEl) return tipEl;
    tipEl = document.createElement("div");
    tipEl.id = "lp-help-tooltip";
    document.body.appendChild(tipEl);
    return tipEl;
  }
  function hideTooltip() {
    if (tipEl) tipEl.classList.remove("show");
    if (activeQ) {
      activeQ.classList.remove("active");
      activeQ = null;
    }
  }
  function showTooltip(anchor, text) {
    if (!anchor || !text) return;
    const el = ensureTooltip();
    if (activeQ && activeQ !== anchor) activeQ.classList.remove("active");
    activeQ = anchor;
    anchor.classList.add("active");
    el.textContent = text;
    el.classList.add("show");
    const rect = anchor.getBoundingClientRect();
    const tw = el.offsetWidth || 260;
    const th = el.offsetHeight || 48;
    let left = rect.left + rect.width / 2 - tw / 2;
    left = Math.max(12, Math.min(window.innerWidth - tw - 12, left));
    let top = rect.top - th - 8;
    if (top < 10) top = rect.bottom + 8;
    if (top + th > window.innerHeight - 10) top = Math.max(10, window.innerHeight - th - 10);
    el.style.left = `${Math.round(left)}px`;
    el.style.top = `${Math.round(top)}px`;
  }
  document.addEventListener("pointerdown", (ev) => {
    if (activeQ && ev.target !== activeQ) hideTooltip();
  }, true);
  window.addEventListener("scroll", hideTooltip, true);

  function enhanceSettingsLayoutAndHelp(settingsEl) {
    const lang = detectLang();
    const dict = lang.startsWith("zh") ? HELP_TIPS.zh : HELP_TIPS.en;
    const rows = Array.from(settingsEl.querySelectorAll(":scope > .input-div, .lp-mode-prof-panel > .input-div, .lp-fps-subpanel > .input-div"));
    rows.forEach((row) => {
      if (row.querySelector('input[type="range"]')) {
        row.classList.add("lp-full-row");
      }
      const lbl = row.querySelector(":scope > label");
      if (!lbl || lbl.querySelector(".lp-help-q")) return;
      const ctrl = row.querySelector("input[id], select[id]");
      let key = (lbl.getAttribute("for") || (ctrl && ctrl.id) || "").trim();
      if (key.startsWith("lp-mp-")) {
        if (key.endsWith("-bitrate")) key = "bitrate";
        else if (key.endsWith("-fps")) key = "fps";
        else if (key.endsWith("-videoSize")) key = "videoSize";
        else if (key.endsWith("-width")) key = "videoSizeWidth";
        else if (key.endsWith("-height")) key = "videoSizeHeight";
      }
      const tip = dict[key];
      if (!tip) return;

      const q = document.createElement("span");
      q.className = "lp-help-q";
      q.textContent = "?";
      q.tabIndex = 0;
      q.setAttribute("role", "button");
      q.setAttribute("aria-label", tip);

      // Desktop hover & keyboard focus
      q.addEventListener("mouseenter", () => showTooltip(q, tip));
      q.addEventListener("mouseleave", hideTooltip);
      q.addEventListener("focus", () => showTooltip(q, tip));
      q.addEventListener("blur", hideTooltip);

      // Touch long-press (320ms) AND tap on '?' directly
      let lpTimer = null;
      let longPressed = false;
      q.addEventListener("touchstart", (ev) => {
        longPressed = false;
        if (lpTimer) clearTimeout(lpTimer);
        lpTimer = setTimeout(() => {
          longPressed = true;
          showTooltip(q, tip);
          if (navigator.vibrate) {
            try { navigator.vibrate(12); } catch (_v) {}
          }
        }, 320);
      }, { passive: true });
      const cancelTouch = () => {
        if (lpTimer) {
          clearTimeout(lpTimer);
          lpTimer = null;
        }
      };
      q.addEventListener("touchmove", cancelTouch, { passive: true });
      q.addEventListener("touchcancel", cancelTouch, { passive: true });
      q.addEventListener("touchend", (ev) => {
        cancelTouch();
        ev.preventDefault();
        ev.stopPropagation();
        if (!longPressed) {
          if (activeQ === q && tipEl && tipEl.classList.contains("show")) hideTooltip();
          else showTooltip(q, tip);
        }
      });
      q.addEventListener("click", (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        if (activeQ === q && tipEl && tipEl.classList.contains("show")) hideTooltip();
        else showTooltip(q, tip);
      });
      q.addEventListener("contextmenu", (ev) => {
        ev.preventDefault();
        showTooltip(q, tip);
      });

      // Also allow long-pressing the label text itself on touchscreens to show the tooltip
      let lblTimer = null;
      lbl.addEventListener("touchstart", (ev) => {
        if (ev.target === q) return;
        if (lblTimer) clearTimeout(lblTimer);
        lblTimer = setTimeout(() => {
          showTooltip(q, tip);
          if (navigator.vibrate) {
            try { navigator.vibrate(12); } catch (_v) {}
          }
        }, 420);
      }, { passive: true });
      const cancelLbl = () => { if (lblTimer) { clearTimeout(lblTimer); lblTimer = null; } };
      lbl.addEventListener("touchmove", cancelLbl, { passive: true });
      lbl.addEventListener("touchend", cancelLbl, { passive: true });
      lbl.addEventListener("touchcancel", cancelLbl, { passive: true });

      lbl.appendChild(q);
    });
  }

  function escapeHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function readWebSettings(settingsEl) {
    let ms = {};
    try {
      ms = JSON.parse(localStorage.getItem("mlSettings") || "{}") || {};
    } catch (_e) {}
    if (settingsEl) {
      if (window.__LP_MODE_PANEL_ACTIVE__ && window.__LP_MODE_PROFILES__) {
        const curM = window.__LP_MODE_PROFILES__.getMode();
        const curP = window.__LP_MODE_PROFILES__.getProfile(curM);
        if (curP && Number.isFinite(curP.bitrate)) ms.bitrate = curP.bitrate;
        if (curM === "fps") {
          const p2pP = window.__LP_MODE_PROFILES__.getProfile("p2p");
          if (p2pP && Number.isFinite(p2pP.bitrate) && p2pP.bitrate > Number(ms.bitrate || 0)) {
            ms.bitrate = p2pP.bitrate;
          }
        }
      } else {
        const bitEl = settingsEl.querySelector("#bitrate");
        if (bitEl && bitEl.value) {
          const v = Number(bitEl.value);
          if (Number.isFinite(v) && v > 0) ms.bitrate = v;
        }
      }
      const codecEl = settingsEl.querySelector("#videoCodec");
      if (codecEl && codecEl.value) ms.videoCodec = codecEl.value;
      const hdrEl = settingsEl.querySelector("#hdr");
      if (hdrEl && hdrEl.type === "checkbox") ms.hdr = !!hdrEl.checked;
      const micEl = settingsEl.querySelector("#microphone");
      if (micEl && micEl.type === "checkbox") ms.microphone = !!micEl.checked;
    }
    return ms;
  }

  function computeConflicts(webMs, sunData, T) {
    const conflicts = [];
    if (!sunData || !sunData.config) return conflicts;
    const c = sunData.config;
    const wBit = Number(webMs.bitrate || 0);
    const sMax = Number(c.max_bitrate || 0);
    if (sMax > 0 && wBit > sMax) {
      conflicts.push({ text: T.conflictBitrate(wBit, sMax), patch: { max_bitrate: 0 } });
    }
    const codec = String(webMs.videoCodec || "").toLowerCase();
    const hdr = !!webMs.hdr;
    if (codec === "h265" && Number(c.hevc_mode) === 1) {
      conflicts.push({ text: T.conflictCodec("H265"), patch: { hevc_mode: hdr ? 3 : 2 } });
    }
    if (codec === "av1" && Number(c.av1_mode) === 1) {
      conflicts.push({ text: T.conflictCodec("AV1"), patch: { av1_mode: hdr ? 3 : 2 } });
    }
    if (hdr) {
      const needHevcHdr = codec !== "av1" && Number(c.hevc_mode) !== 3 && Number(c.hevc_mode) !== 0;
      const needAv1Hdr = codec === "av1" && Number(c.av1_mode) !== 3 && Number(c.av1_mode) !== 0;
      if (needHevcHdr || needAv1Hdr) {
        const p = { hdr_prep: "automatic" };
        if (codec === "av1") p.av1_mode = 3;
        else p.hevc_mode = 3;
        conflicts.push({ text: T.conflictHdr, patch: p });
      }
    }
    if (webMs.microphone && (!c.stream_mic || c.microphone_redirect_backend === "disabled")) {
      conflicts.push({
        text: T.conflictMic,
        patch: {
          stream_mic: true,
          microphone_redirect_backend: c.microphone_redirect_backend === "disabled" ? "auto" : c.microphone_redirect_backend,
        },
      });
    }
    return conflicts;
  }

  // Native Moonlight Web `.input-div` builders so every coupled option matches 100% natively
  function makeSelectDiv(id, labelText, options, selectedValue, onChange) {
    const div = document.createElement("div");
    div.className = "input-div";
    div.dataset.lpSunInline = "1";
    const lbl = document.createElement("label");
    lbl.htmlFor = id;
    lbl.textContent = labelText;
    const sel = document.createElement("select");
    sel.id = id;
    options.forEach(([val, text]) => {
      const opt = document.createElement("option");
      opt.value = String(val);
      opt.textContent = text;
      sel.appendChild(opt);
    });
    sel.value = String(selectedValue == null ? "" : selectedValue);
    sel.addEventListener("change", () => onChange(sel.value));
    div.appendChild(lbl);
    div.appendChild(sel);
    return div;
  }

  function makeCheckboxDiv(id, labelText, checked, onChange) {
    const div = document.createElement("div");
    div.className = "input-div";
    div.dataset.lpSunInline = "1";
    const lbl = document.createElement("label");
    lbl.htmlFor = id;
    lbl.textContent = labelText;
    const inp = document.createElement("input");
    inp.id = id;
    inp.type = "checkbox";
    inp.checked = !!checked;
    inp.addEventListener("change", () => onChange(!!inp.checked));
    div.appendChild(lbl);
    div.appendChild(inp);
    return div;
  }

  function makeNumberDiv(id, labelText, value, min, max, step, onChange) {
    const div = document.createElement("div");
    div.className = "input-div";
    div.dataset.lpSunInline = "1";
    const lbl = document.createElement("label");
    lbl.htmlFor = id;
    lbl.textContent = labelText;
    const inp = document.createElement("input");
    inp.id = id;
    inp.type = "number";
    inp.min = String(min);
    inp.max = String(max);
    inp.step = String(step);
    inp.value = String(value == null ? "" : value);
    inp.addEventListener("change", () => onChange(inp.value));
    div.appendChild(lbl);
    div.appendChild(inp);
    return div;
  }

  function insertAfterAnchor(settingsEl, anchorSelector, nodes) {
    let el = settingsEl.querySelector(anchorSelector);
    if (!el && anchorSelector.startsWith("#")) {
      el = settingsEl.querySelector(`label[for="${anchorSelector.slice(1)}"]`);
    }
    const row = el ? (el.closest(".input-div") || el.parentElement) : null;
    if (row && row.parentElement === settingsEl) {
      let ref = row.nextSibling;
      nodes.forEach((n) => {
        settingsEl.insertBefore(n, ref);
      });
      return true;
    }
    return false;
  }

  function mountUnifiedSettings(settingsEl) {
    if (!settingsEl || settingsEl.dataset.lpSunshineMounted === "1") return;
    settingsEl.dataset.lpSunshineMounted = "1";
    injectStyles();

    const api = resolveApiConfig();
    const topBar = document.createElement("div");
    topBar.className = "lp-sun-topbar";
    topBar.innerHTML = `<span class="lp-sun-meta">${escapeHtml(getT().connecting)}</span>`;
    settingsEl.insertBefore(topBar, settingsEl.firstChild);

    let sunData = null;
    let saveTimer = null;
    let webSyncTimer = null;
    let pendingCfg = {};
    let pendingGp = {};
    let statusMsg = "";
    let statusCls = "";
    let syncingTransportDom = false;
    let modeProfBar = null;
    const modePanels = {};
    let activeFpsSubTab = "fps"; // "fps" (Relay) | "p2p" (P2P Direct/Helper)

    function getModeProfilesApi() {
      return window.__LP_MODE_PROFILES__ || null;
    }

    function findSettingRowById(id) {
      let el = settingsEl.querySelector(`#${id}`);
      if (!el) el = settingsEl.querySelector(`label[for="${id}"]`);
      if (!el) return null;
      let row = el;
      while (row && row.parentElement && row.parentElement !== settingsEl) {
        row = row.parentElement;
      }
      return (row && row.parentElement === settingsEl) ? row : null;
    }

    function hideNativeSingleModeVideoRows() {
      const hideIds = ["bitrate", "fps", "videoSize", "videoSizeWidth", "videoSizeHeight"];
      if (IS_DIRECT_GATEWAY) hideIds.push("transport", "dataTransport");
      hideIds.forEach((id) => {
        const row = findSettingRowById(id);
        if (row) {
          row.classList.add("lp-native-video-hidden");
          row.style.setProperty("display", "none", "important");
        }
      });
    }

    function syncTransportControlSilently(mode, dtVal) {
      const targetDt = (IS_DIRECT_GATEWAY || mode === "p2p") ? "webrtc" : (mode === "safe" ? "websocket" : (dtVal === "webrtc" ? "webrtc" : "auto"));
      const dtEl = settingsEl.querySelector("#transport") || settingsEl.querySelector("#dataTransport");
      if (!dtEl || String(dtEl.value) === targetDt) return;
      syncingTransportDom = true;
      try {
        dtEl.value = targetDt;
      } finally {
        setTimeout(() => { syncingTransportDom = false; }, 30);
      }
    }

    function formatCompactModeBrief(prof) {
      const bitM = prof.bitrate >= 1000
        ? (prof.bitrate % 1000 === 0 ? `${prof.bitrate / 1000}M` : `${(prof.bitrate / 1000).toFixed(1)}M`)
        : `${prof.bitrate}K`;
      return `${bitM}·${prof.fps}fps`;
    }

    function updateModeTabSummary(mode) {
      if (!modeProfBar) return;
      const apiP = getModeProfilesApi();
      if (!apiP) return;
      const T = getT();
      if (IS_DIRECT_GATEWAY) {
        const p2pProf = apiP.getProfile("p2p");
        const directSumEl = modeProfBar.querySelector('[data-lp-direct-summary="1"]');
        if (directSumEl) directSumEl.textContent = apiP.formatSummary(p2pProf, "p2p");
        return;
      }
      if (mode === "fps" || mode === "p2p") {
        const relayProf = apiP.getProfile("fps");
        const p2pProf = apiP.getProfile("p2p");
        const sumEl = modeProfBar.querySelector('[data-lp-summary="fps"]');
        if (sumEl) {
          const rLbl = T.fpsSubRelayTitle.replace(/^[^\s]+\s*/, "");
          const pLbl = T.fpsSubP2pTitle.replace(/^[^\s]+\s*/, "");
          sumEl.textContent = `${rLbl} ${formatCompactModeBrief(relayProf)} / ${pLbl} ${formatCompactModeBrief(p2pProf)}`;
        }
        const rSubEl = modeProfBar.querySelector('[data-lp-sub-summary="fps"]');
        if (rSubEl) rSubEl.textContent = apiP.formatSummary(relayProf, "fps");
        const pSubEl = modeProfBar.querySelector('[data-lp-sub-summary="p2p"]');
        if (pSubEl) pSubEl.textContent = apiP.formatSummary(p2pProf, "p2p");
        return;
      }
      const prof = apiP.getProfile(mode);
      const sumEl = modeProfBar.querySelector(`[data-lp-summary="${mode}"]`);
      if (sumEl) sumEl.textContent = apiP.formatSummary(prof, mode);
    }

    function updateFpsSubVisuals(subKey) {
      if (!modeProfBar) return;
      activeFpsSubTab = subKey === "p2p" ? "p2p" : "fps";
      ["fps", "p2p"].forEach((sk) => {
        const btn = modeProfBar.querySelector(`[data-lp-fps-sub="${sk}"]`);
        const subPanel = modePanels[sk] && modePanels[sk].root;
        const isAct = sk === activeFpsSubTab;
        if (btn) btn.classList.toggle("active", isAct);
        if (subPanel) subPanel.classList.toggle("active", isAct);
      });
    }

    function updateModeActiveVisuals(activeMode) {
      if (!modeProfBar) return;
      if (IS_DIRECT_GATEWAY) {
        const pPanel = modePanels.p2p && modePanels.p2p.root;
        if (pPanel) pPanel.classList.add("active");
        return;
      }
      const T = getT();
      ["fps", "safe"].forEach((m) => {
        const btn = modeProfBar.querySelector(`[data-lp-mode-tab="${m}"]`);
        const badge = modeProfBar.querySelector(`[data-lp-badge="${m}"]`);
        const panel = m === "fps" ? modeProfBar.querySelector('[data-lp-mode-panel="fps"]') : (modePanels[m] && modePanels[m].root);
        const isAct = m === activeMode;
        if (btn) btn.classList.toggle("active", isAct);
        if (badge) {
          badge.style.display = isAct ? "" : "none";
          badge.textContent = `✓ ${T.modeProfActive}`;
        }
        if (panel) panel.classList.toggle("active", isAct);
      });
      updateFpsSubVisuals(activeFpsSubTab);
    }

    function refreshPanelBoundsAndValues(profileKey) {
      const apiP = getModeProfilesApi();
      const refs = modePanels[profileKey];
      if (!apiP || !refs) return;
      const T = getT();
      const b = apiP.getBitrateBounds(profileKey);
      const fb = typeof apiP.getFpsBounds === "function"
        ? apiP.getFpsBounds(profileKey)
        : (profileKey === "p2p" ? { min: 10, max: 90 } : { min: 10, max: 480 });
      const prof = apiP.getProfile(profileKey);
      refs.bitInput.min = String(b.min);
      refs.bitInput.max = String(b.max);
      refs.bitInput.step = "100";
      refs.bitRange.min = String(b.min);
      refs.bitRange.max = String(b.max);
      refs.bitRange.step = "100";
      refs.rangePill.textContent = typeof T.rangePill === "function"
        ? T.rangePill(b.min, b.max, b.isP2P, b.sunshineMax)
        : `${b.min}–${b.max} Kbps`;
      refs.bitInput.value = String(prof.bitrate);
      refs.bitRange.value = String(prof.bitrate);
      refs.fpsInput.min = String(fb.min);
      refs.fpsInput.max = String(fb.max);
      refs.fpsInput.value = String(prof.fps);
      if (refs.fpsRangePill) {
        refs.fpsRangePill.textContent = typeof T.fpsRangePill === "function"
          ? T.fpsRangePill(fb.min, fb.max)
          : `${fb.min}–${fb.max} FPS`;
      }
      refs.resSelect.value = String(prof.videoSize);
      refs.wInput.value = String(prof.videoSizeCustom.width);
      refs.hInput.value = String(prof.videoSizeCustom.height);
      const isCustom = prof.videoSize === "custom";
      refs.wInput.disabled = !isCustom;
      refs.hInput.disabled = !isCustom;
      updateModeTabSummary(profileKey);
    }

    function buildIsolatedProfileFields(profileKey, bannerText, containerClass) {
      const apiP = getModeProfilesApi();
      const T = getT();
      const prof = apiP.getProfile(profileKey);
      const b = apiP.getBitrateBounds(profileKey);
      const fb = typeof apiP.getFpsBounds === "function"
        ? apiP.getFpsBounds(profileKey)
        : (profileKey === "p2p" ? { min: 10, max: 90 } : { min: 10, max: 480 });

      const panel = document.createElement("div");
      panel.className = containerClass;
      panel.dataset.lpProfileKey = profileKey;

      const banner = document.createElement("div");
      banner.className = "lp-mp-panel-banner";
      banner.textContent = bannerText;
      panel.appendChild(banner);

      // 1. Dedicated Bitrate Row (number input + range slider + range pill)
      const bitRow = document.createElement("div");
      bitRow.className = "input-div lp-full-row";
      const bitLbl = document.createElement("label");
      bitLbl.htmlFor = `lp-mp-${profileKey}-bitrate`;
      bitLbl.appendChild(document.createTextNode(T.lblBitrate));
      const rangePill = document.createElement("span");
      rangePill.className = "lp-bitrate-range-pill";
      rangePill.textContent = typeof T.rangePill === "function"
        ? T.rangePill(b.min, b.max, b.isP2P, b.sunshineMax)
        : `${b.min}–${b.max} Kbps`;
      bitLbl.appendChild(rangePill);

      const bitInput = document.createElement("input");
      bitInput.id = `lp-mp-${profileKey}-bitrate`;
      bitInput.type = "number";
      bitInput.min = String(b.min);
      bitInput.max = String(b.max);
      bitInput.step = "100";
      bitInput.value = String(prof.bitrate);

      const bitRange = document.createElement("input");
      bitRange.id = `lp-mp-${profileKey}-bitrate-range`;
      bitRange.type = "range";
      bitRange.min = String(b.min);
      bitRange.max = String(b.max);
      bitRange.step = "100";
      bitRange.value = String(prof.bitrate);

      bitRow.appendChild(bitLbl);
      bitRow.appendChild(bitInput);
      bitRow.appendChild(bitRange);
      panel.appendChild(bitRow);

      // 2. Dedicated FPS Row (with explicit max-90 pill on P2P sub-mode)
      const fpsRow = document.createElement("div");
      fpsRow.className = "input-div";
      const fpsLbl = document.createElement("label");
      fpsLbl.htmlFor = `lp-mp-${profileKey}-fps`;
      fpsLbl.appendChild(document.createTextNode(T.lblFps));
      let fpsRangePill = null;
      if (profileKey === "p2p") {
        fpsRangePill = document.createElement("span");
        fpsRangePill.className = "lp-bitrate-range-pill";
        fpsRangePill.textContent = typeof T.fpsRangePill === "function"
          ? T.fpsRangePill(fb.min, fb.max)
          : `${fb.min}–${fb.max} FPS`;
        fpsLbl.appendChild(fpsRangePill);
      }
      const fpsInput = document.createElement("input");
      fpsInput.id = `lp-mp-${profileKey}-fps`;
      fpsInput.type = "number";
      fpsInput.min = String(fb.min);
      fpsInput.max = String(fb.max);
      fpsInput.step = "1";
      fpsInput.value = String(prof.fps);
      fpsRow.appendChild(fpsLbl);
      fpsRow.appendChild(fpsInput);
      panel.appendChild(fpsRow);

      // 3. Dedicated Resolution Row
      const resRow = document.createElement("div");
      resRow.className = "input-div";
      const resLbl = document.createElement("label");
      resLbl.htmlFor = `lp-mp-${profileKey}-videoSize`;
      resLbl.textContent = T.lblRes;
      const resSelect = document.createElement("select");
      resSelect.id = `lp-mp-${profileKey}-videoSize`;
      [
        ["720p", "720p"],
        ["1080p", "1080p"],
        ["1440p", "1440p"],
        ["4k", "4k"],
        ["native", T.resNative],
        ["custom", T.resCustom],
      ].forEach(([v, txt]) => {
        const opt = document.createElement("option");
        opt.value = v;
        opt.textContent = txt;
        resSelect.appendChild(opt);
      });
      resSelect.value = String(prof.videoSize);
      resRow.appendChild(resLbl);
      resRow.appendChild(resSelect);
      panel.appendChild(resRow);

      // 4. Dedicated Custom Width Row
      const wRow = document.createElement("div");
      wRow.className = "input-div";
      const wLbl = document.createElement("label");
      wLbl.htmlFor = `lp-mp-${profileKey}-width`;
      wLbl.textContent = T.lblWidth;
      const wInput = document.createElement("input");
      wInput.id = `lp-mp-${profileKey}-width`;
      wInput.type = "number";
      wInput.min = "320";
      wInput.max = "7680";
      wInput.step = "1";
      wInput.value = String(prof.videoSizeCustom.width);
      wInput.disabled = prof.videoSize !== "custom";
      wRow.appendChild(wLbl);
      wRow.appendChild(wInput);
      panel.appendChild(wRow);

      // 5. Dedicated Custom Height Row + 1-click Match Screen Aspect button
      const hRow = document.createElement("div");
      hRow.className = "input-div";
      const hLbl = document.createElement("label");
      hLbl.htmlFor = `lp-mp-${profileKey}-height`;
      hLbl.textContent = T.lblHeight;
      const hRight = document.createElement("div");
      hRight.style.cssText = "display:flex;align-items:center;gap:6px;flex-wrap:wrap;justify-content:flex-end;";
      const hInput = document.createElement("input");
      hInput.id = `lp-mp-${profileKey}-height`;
      hInput.type = "number";
      hInput.min = "240";
      hInput.max = "4320";
      hInput.step = "1";
      hInput.value = String(prof.videoSizeCustom.height);
      hInput.disabled = prof.videoSize !== "custom";
      const matchBtn = document.createElement("button");
      matchBtn.type = "button";
      matchBtn.className = "lp-sun-mini-btn";
      matchBtn.textContent = T.matchDeviceRes;
      matchBtn.style.cssText = "font-size:11.5px;padding:5px 9px;white-space:nowrap;";
      matchBtn.addEventListener("click", (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        const sw = Math.max(Number(window.screen && window.screen.width) || 1920, Number(window.screen && window.screen.height) || 1080);
        const sh = Math.min(Number(window.screen && window.screen.width) || 1920, Number(window.screen && window.screen.height) || 1080);
        const dpr = Math.min(Math.max(Number(window.devicePixelRatio) || 1, 1), 3);
        let pw = Math.round(sw * dpr);
        let ph = Math.round(sh * dpr);
        if (pw > 2560) {
          const scale = 2560 / pw;
          pw = Math.round(pw * scale);
          ph = Math.round(ph * scale);
        }
        pw = Math.max(320, pw - (pw % 2));
        ph = Math.max(240, ph - (ph % 2));
        resSelect.value = "custom";
        wInput.disabled = false;
        hInput.disabled = false;
        wInput.value = String(pw);
        hInput.value = String(ph);
        commitThisProfile({ videoSize: "custom", videoSizeCustom: { width: pw, height: ph } });
      });
      hRight.appendChild(hInput);
      hRight.appendChild(matchBtn);
      hRow.appendChild(hLbl);
      hRow.appendChild(hRight);
      panel.appendChild(hRow);

      function commitThisProfile(fields) {
        const saved = apiP.saveModeProfile(profileKey, fields);
        if (IS_DIRECT_GATEWAY) {
          if (profileKey === "p2p") {
            apiP.applyModeToMlSettings("p2p");
          }
        } else {
          const ownerMode = profileKey === "safe" ? "safe" : "fps";
          if (apiP.getMode() === ownerMode && profileKey !== "p2p") {
            apiP.applyModeToMlSettings(ownerMode);
          }
        }
        updateModeTabSummary(profileKey);
        renderTopBar();
        return saved;
      }

      bitRange.addEventListener("input", () => {
        const clamped = apiP.clampBitrate(profileKey, Number(bitRange.value));
        bitRange.value = String(clamped);
        bitInput.value = String(clamped);
        commitThisProfile({ bitrate: clamped });
      });
      bitRange.addEventListener("change", () => {
        const clamped = apiP.clampBitrate(profileKey, Number(bitRange.value));
        bitRange.value = String(clamped);
        bitInput.value = String(clamped);
        commitThisProfile({ bitrate: clamped });
      });

      function commitBitrateText(forceClamp) {
        const bounds = apiP.getBitrateBounds(profileKey);
        const rawStr = String(bitInput.value || "").trim();
        const rawNum = Number(rawStr);
        if (!forceClamp) {
          if (!rawStr || !Number.isFinite(rawNum)) return;
          if (rawNum > bounds.max) {
            const c = bounds.max;
            bitInput.value = String(c);
            bitRange.value = String(c);
            commitThisProfile({ bitrate: c });
            return;
          }
          if (rawNum >= bounds.min) {
            const r = Math.round(rawNum);
            bitRange.value = String(r);
            commitThisProfile({ bitrate: r });
          }
          return;
        }
        const clamped = apiP.clampBitrate(profileKey, Number.isFinite(rawNum) ? rawNum : bounds.min);
        bitInput.value = String(clamped);
        bitRange.value = String(clamped);
        commitThisProfile({ bitrate: clamped });
      }
      bitInput.addEventListener("input", () => commitBitrateText(false));
      bitInput.addEventListener("change", () => commitBitrateText(true));
      bitInput.addEventListener("blur", () => commitBitrateText(true));
      bitInput.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") commitBitrateText(true);
      });

      function commitFps(forceClamp) {
        const curFb = typeof apiP.getFpsBounds === "function"
          ? apiP.getFpsBounds(profileKey)
          : (profileKey === "p2p" ? { min: 10, max: 90 } : { min: 10, max: 480 });
        const raw = Number(fpsInput.value);
        if (!forceClamp) {
          if (!Number.isFinite(raw) || raw < curFb.min) return;
          if (raw > curFb.max) {
            fpsInput.value = String(curFb.max);
            commitThisProfile({ fps: curFb.max });
            return;
          }
          commitThisProfile({ fps: Math.round(raw) });
          return;
        }
        const clamped = Number.isFinite(raw) ? Math.max(curFb.min, Math.min(curFb.max, Math.round(raw))) : 60;
        fpsInput.value = String(clamped);
        commitThisProfile({ fps: clamped });
      }
      fpsInput.addEventListener("input", () => commitFps(false));
      fpsInput.addEventListener("change", () => commitFps(true));
      fpsInput.addEventListener("blur", () => commitFps(true));
      fpsInput.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") commitFps(true);
      });

      resSelect.addEventListener("change", () => {
        const vs = String(resSelect.value || "1080p");
        const isC = vs === "custom";
        wInput.disabled = !isC;
        hInput.disabled = !isC;
        commitThisProfile({ videoSize: vs });
      });

      function commitCustomSize(forceClamp) {
        const rw = Number(wInput.value);
        const rh = Number(hInput.value);
        if (!forceClamp && (!Number.isFinite(rw) || rw < 320 || !Number.isFinite(rh) || rh < 240)) return;
        const w = Number.isFinite(rw) ? Math.max(320, Math.min(7680, Math.round(rw))) : 1920;
        const h = Number.isFinite(rh) ? Math.max(240, Math.min(4320, Math.round(rh))) : 1080;
        if (forceClamp) {
          wInput.value = String(w);
          hInput.value = String(h);
        }
        commitThisProfile({ videoSizeCustom: { width: w, height: h } });
      }
      wInput.addEventListener("input", () => commitCustomSize(false));
      wInput.addEventListener("change", () => commitCustomSize(true));
      wInput.addEventListener("blur", () => commitCustomSize(true));
      hInput.addEventListener("input", () => commitCustomSize(false));
      hInput.addEventListener("change", () => commitCustomSize(true));
      hInput.addEventListener("blur", () => commitCustomSize(true));

      modePanels[profileKey] = {
        root: panel,
        rangePill,
        fpsRangePill,
        bitInput,
        bitRange,
        fpsInput,
        resSelect,
        wInput,
        hInput,
      };
      return panel;
    }

    function buildFpsContainerPanel() {
      const apiP = getModeProfilesApi();
      const T = getT();
      const profiles = apiP.loadProfiles();

      const wrap = document.createElement("div");
      wrap.className = "lp-mode-prof-panel mode-fps";
      wrap.dataset.lpModePanel = "fps";

      // Sub-mode switcher: Relay (TURN 1~25M) vs P2P (Direct/Helper <=40M, <=90fps)
      const subTabs = document.createElement("div");
      subTabs.className = "lp-fps-subtabs";
      const subSpecs = [
        { k: "fps", cls: "sub-relay", title: T.fpsSubRelayTitle, tag: T.fpsSubRelayTag, sum: apiP.formatSummary(profiles.fps, "fps") },
        { k: "p2p", cls: "sub-p2p", title: T.fpsSubP2pTitle, tag: T.fpsSubP2pTag, sum: apiP.formatSummary(profiles.p2p, "p2p") },
      ];
      subSpecs.forEach((sp) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `lp-fps-subtab ${sp.cls}`;
        btn.dataset.lpFpsSub = sp.k;
        btn.innerHTML =
          `<span class="lp-fps-subhead"><span class="lp-fps-subtitle">${escapeHtml(sp.title)}</span><span class="lp-mp-tag">${escapeHtml(sp.tag)}</span></span>` +
          `<span class="lp-fps-subsum" data-lp-sub-summary="${sp.k}">${escapeHtml(sp.sum)}</span>`;
        btn.addEventListener("click", (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
          updateFpsSubVisuals(sp.k);
        });
        subTabs.appendChild(btn);
      });
      wrap.appendChild(subTabs);

      wrap.appendChild(buildIsolatedProfileFields("fps", T.fpsSubRelayBanner, "lp-fps-subpanel sub-relay"));
      wrap.appendChild(buildIsolatedProfileFields("p2p", T.fpsSubP2pBanner, "lp-fps-subpanel sub-p2p"));
      return wrap;
    }

    function buildSafePanel() {
      const T = getT();
      const banner = typeof T.modeProfEditing === "function" ? T.modeProfEditing(T.modeProfSafeTitle) : T.modeProfSafeTitle;
      const panel = buildIsolatedProfileFields("safe", banner, "lp-mode-prof-panel mode-safe");
      panel.dataset.lpModePanel = "safe";
      return panel;
    }

    function activateMode(nextMode, opts) {
      const apiP = getModeProfilesApi();
      if (!apiP) return;
      const m = nextMode === "safe" ? "safe" : "fps";
      const applied = apiP.applyModeToMlSettings(m, null, opts);
      updateModeActiveVisuals(m);
      updateModeTabSummary(m);
      syncTransportControlSilently(m, applied.mlSettings && applied.mlSettings.dataTransport);
      renderTopBar();
    }

    function mountModeProfileBar() {
      const apiP = getModeProfilesApi();
      if (!apiP) return;
      hideNativeSingleModeVideoRows();
      window.__LP_MODE_PANEL_ACTIVE__ = true;

      if (!modeProfBar) {
        const T = getT();
        const profiles = apiP.loadProfiles();

        modeProfBar = document.createElement("div");
        modeProfBar.className = "lp-mode-prof-bar";
        modeProfBar.dataset.lpModeProfBar = "1";

        if (IS_DIRECT_GATEWAY) {
          const p2pSum = apiP.formatSummary(profiles.p2p, "p2p");
          const dHead = document.createElement("div");
          dHead.className = "lp-fps-subtab active sub-p2p";
          dHead.style.cssText = "cursor:default;pointer-events:none;";
          dHead.innerHTML =
            `<span class="lp-fps-subhead"><span class="lp-fps-subtitle">${escapeHtml(T.directModeTitle)}</span><span class="lp-mp-tag">${escapeHtml(T.directModeTag)}</span></span>` +
            `<span class="lp-fps-subsum" data-lp-direct-summary="1">${escapeHtml(p2pSum)}</span>`;
          modeProfBar.appendChild(dHead);
          modeProfBar.appendChild(buildIsolatedProfileFields("p2p", T.directModeBanner, "lp-fps-subpanel sub-p2p active"));
        } else {
          const tabsDiv = document.createElement("div");
          tabsDiv.className = "lp-mode-prof-tabs";

          const tabSpecs = [
            { m: "fps", title: T.modeProfFpsTitle, tag: T.modeProfFpsTag, sum: "" },
            { m: "safe", title: T.modeProfSafeTitle, tag: T.modeProfSafeTag, sum: apiP.formatSummary(profiles.safe, "safe") },
          ];
          tabSpecs.forEach((sp) => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = `lp-mode-prof-btn ${sp.m}`;
            btn.dataset.lpModeTab = sp.m;
            btn.innerHTML =
              `<span class="lp-mp-main">` +
                `<span class="lp-mp-head"><span class="lp-mp-title">${escapeHtml(sp.title)}</span><span class="lp-mp-tag">${escapeHtml(sp.tag)}</span></span>` +
                `<span class="lp-mp-summary" data-lp-summary="${sp.m}">${escapeHtml(sp.sum)}</span>` +
              `</span>` +
              `<span class="lp-mp-badge" data-lp-badge="${sp.m}" style="display:none">✓ ${escapeHtml(T.modeProfActive)}</span>`;
            btn.addEventListener("click", (ev) => {
              ev.preventDefault();
              ev.stopPropagation();
              activateMode(sp.m);
            });
            tabsDiv.appendChild(btn);
          });
          modeProfBar.appendChild(tabsDiv);

          const hintDiv = document.createElement("div");
          hintDiv.className = "lp-mode-prof-hint";
          hintDiv.textContent = T.modeProfHint;
          modeProfBar.appendChild(hintDiv);

          // Mount isolated FPS (with Relay + P2P sub-mode panels) and Safe panels
          modeProfBar.appendChild(buildFpsContainerPanel());
          modeProfBar.appendChild(buildSafePanel());
        }
      }

      const bitRow = findSettingRowById("bitrate");
      if (bitRow && bitRow.parentElement === settingsEl && modeProfBar.nextSibling !== bitRow) {
        settingsEl.insertBefore(modeProfBar, bitRow);
      }

      const activeMode = apiP.getMode();
      (IS_DIRECT_GATEWAY ? ["p2p"] : ["fps", "p2p", "safe"]).forEach((m) => refreshPanelBoundsAndValues(m));
      const applied = apiP.applyModeToMlSettings(activeMode);
      updateModeActiveVisuals(activeMode);
      syncTransportControlSilently(activeMode, applied.mlSettings && applied.mlSettings.dataTransport);
    }

    function clearInlineNodes() {
      settingsEl.querySelectorAll('[data-lp-sun-inline="1"]').forEach((n) => n.remove());
    }

    function renderTopBar() {
      const T = getT();
      if (!sunData) return;
      const webMs = readWebSettings(settingsEl);
      const conflicts = computeConflicts(webMs, sunData, T);
      const vdd = sunData.vdd_status || {};
      const vddTxt = vdd.running ? T.vddRunning : (vdd.installed ? T.vddInstalled : T.vddNone);

      const hwParts = [];
      if (sunData.gpu_name) hwParts.push(sunData.gpu_name);
      if (sunData.active_encoder) hwParts.push(String(sunData.active_encoder).toUpperCase());
      hwParts.push(vddTxt);

      let leftHtml = `<span class="lp-sun-meta">${escapeHtml(hwParts.join(" · "))}</span>`;
      if (conflicts.length > 0) {
        const summary = conflicts.map((c) => c.text).join("；");
        leftHtml += `<span class="lp-sun-badge warn">⚠️ ${escapeHtml(summary)}</span>`;
      } else if (statusMsg) {
        leftHtml += `<span class="lp-sun-badge ${statusCls}">${escapeHtml(statusMsg)}</span>`;
      } else {
        leftHtml += `<span class="lp-sun-badge ok">${escapeHtml(T.synced)}</span>`;
      }

      let rightHtml = "";
      if (conflicts.length > 0) {
        rightHtml += `<button type="button" class="lp-sun-mini-btn" id="lp-sun-align">${escapeHtml(T.alignBtn)}</button>`;
      }
      if ((sunData.active_sessions || []).length > 0) {
        rightHtml += `<button type="button" class="lp-sun-mini-btn danger" id="lp-sun-stop-sess">${escapeHtml(T.stopSess)}</button>`;
      }

      topBar.innerHTML = `<div class="lp-sun-topbar-left">${leftHtml}</div><div class="lp-sun-topbar-right">${rightHtml}</div>`;

      const alignBtn = topBar.querySelector("#lp-sun-align");
      if (alignBtn) {
        alignBtn.addEventListener("click", () => {
          const merged = {};
          conflicts.forEach((cf) => Object.assign(merged, cf.patch));
          queueSave(merged, null, T.aligned, 0);
        });
      }
      const stopBtn = topBar.querySelector("#lp-sun-stop-sess");
      if (stopBtn) {
        stopBtn.addEventListener("click", async () => {
          stopBtn.disabled = true;
          stopBtn.textContent = T.stopping;
          try {
            const r = await fetch(`${api.base}/stop-session`, Object.assign({ method: "POST" }, api.fetchOpts));
            const j = await r.json().catch(() => ({}));
            if (!r.ok || !j.ok) throw new Error(j.error || `HTTP ${r.status}`);
            statusMsg = T.stopped;
            statusCls = "ok";
            await loadData();
          } catch (err) {
            stopBtn.disabled = false;
            stopBtn.textContent = T.stopSess;
            statusMsg = `${T.saveErr}: ${err && err.message ? err.message : err}`;
            statusCls = "err";
            renderTopBar();
          }
        });
      }
    }

    async function flushSave(customMsg) {
      const T = getT();
      const cfg = pendingCfg;
      const gp = pendingGp;
      pendingCfg = {};
      pendingGp = {};
      const hasCfg = Object.keys(cfg).length > 0;
      const hasGp = Object.keys(gp).length > 0;
      if (!hasCfg && !hasGp) return;

      statusMsg = T.saving;
      statusCls = "";
      renderTopBar();

      try {
        const resp = await fetch(
          `${api.base}/coupled`,
          Object.assign(
            {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                config: hasCfg ? cfg : undefined,
                gamepad: hasGp ? gp : undefined,
              }),
            },
            api.fetchOpts
          )
        );
        const j = await resp.json().catch(() => ({}));
        if (!resp.ok || !j.ok) throw new Error(j.error || `HTTP ${resp.status}`);
        if (sunData) {
          if (hasCfg && sunData.config) Object.assign(sunData.config, cfg);
          if (hasGp && sunData.gamepad) Object.assign(sunData.gamepad, gp);
        }
        statusMsg = customMsg || (hasCfg ? T.savedCfg : T.savedGp);
        statusCls = "ok";
        renderTopBar();
      } catch (err) {
        statusMsg = `${T.saveErr}: ${err && err.message ? err.message : err}`;
        statusCls = "err";
        renderTopBar();
      }
    }

    function queueSave(cfgPatch, gpPatch, customMsg, delayMs) {
      if (cfgPatch) Object.assign(pendingCfg, cfgPatch);
      if (gpPatch) Object.assign(pendingGp, gpPatch);
      if (saveTimer) clearTimeout(saveTimer);
      saveTimer = setTimeout(() => {
        saveTimer = null;
        flushSave(customMsg);
      }, delayMs || 0);
    }

    function mountInlineControls() {
      clearInlineNodes();
      if (!sunData || !sunData.config) return;
      const T = getT();
      const c = sunData.config;
      const g = sunData.gamepad || {};
      const vdd = sunData.vdd_status || {};
      const mic = sunData.mic_status || {};
      const isNvenc = String(sunData.active_encoder || "").toLowerCase().includes("nvenc");

      // 1. Video section: host refresh-rate / resolution / display-prep controls cleanly right after .lp-mode-prof-bar
      const prepOpts = [
        ["no_operation", T.prepNoop],
        ["ensure_active", T.prepActive],
        ["ensure_primary", T.prepPrimary],
        ["ensure_only_display", T.prepOnly],
      ];
      if (vdd.installed || c.display_device_prep === "ensure_secondary") {
        prepOpts.push(["ensure_secondary", T.prepSecondary]);
      }
      const dispNodes = [
        makeSelectDiv(
          "lp-sun-fps-change",
          T.fpsChange,
          [
            ["automatic", T.optAuto],
            ["no_operation", T.optNoop],
            ["manual", T.optManual],
          ],
          c.refresh_rate_change || "automatic",
          (v) => queueSave({ refresh_rate_change: v }, null, null, 0)
        ),
        makeSelectDiv(
          "lp-sun-res-change",
          T.resChange,
          [
            ["automatic", T.optAuto],
            ["no_operation", T.optNoop],
            ["manual", T.optManual],
          ],
          c.resolution_change || "automatic",
          (v) => queueSave({ resolution_change: v }, null, null, 0)
        ),
        makeSelectDiv(
          "lp-sun-disp-prep",
          T.dispPrep,
          prepOpts,
          c.display_device_prep || "no_operation",
          (v) => queueSave({ display_device_prep: v }, null, null, 0)
        ),
      ];
      if (modeProfBar && modeProfBar.parentElement === settingsEl) {
        let ref = modeProfBar.nextSibling;
        dispNodes.forEach((n) => settingsEl.insertBefore(n, ref));
      } else if (!insertAfterAnchor(settingsEl, "#videoSizeHeight", dispNodes)) {
        insertAfterAnchor(settingsEl, "#videoSize", dispNodes);
      }

      // 3. Video section: unique Sunshine encoder controls (NVENC VBR/CBR + FEC) right after #hdr
      const encNodes = [];
      if (isNvenc) {
        encNodes.push(
          makeSelectDiv(
            "lp-sun-rc-mode",
            T.rcMode,
            [
              ["vbr", T.rcVbr],
              ["cbr", T.rcCbr],
            ],
            c.nvenc_rate_control || "vbr",
            (v) => queueSave({ nvenc_rate_control: v }, null, null, 0)
          )
        );
      }
      encNodes.push(
        makeNumberDiv(
          "lp-sun-fec",
          T.fecPct,
          Number(c.fec_percentage ?? 20),
          0,
          80,
          5,
          (v) => queueSave({ fec_percentage: Math.max(0, Math.min(80, parseInt(v || "20", 10) || 0)) }, null, null, 200)
        )
      );
      insertAfterAnchor(settingsEl, "#hdr", encNodes);

      // 4. Audio section: audio_sink + stream_audio right after #playAudioLocal
      const audioOpts = [["", T.audioDefault]];
      const seenAud = new Set([""]);
      (sunData.audio_devices || []).forEach((dev) => {
        const val = dev.name || dev.id || "";
        if (!val || seenAud.has(val)) return;
        seenAud.add(val);
        audioOpts.push([val, dev.default ? `${val} ★` : val]);
      });
      if (c.audio_sink && !seenAud.has(c.audio_sink)) {
        audioOpts.push([c.audio_sink, c.audio_sink]);
      }
      insertAfterAnchor(settingsEl, "#playAudioLocal", [
        makeSelectDiv("lp-sun-audio-sink", T.audioSink, audioOpts, c.audio_sink || "", (v) =>
          queueSave({ audio_sink: v }, null, null, 0)
        ),
        makeCheckboxDiv("lp-sun-stream-audio", T.streamAudio, c.stream_audio !== false, (v) =>
          queueSave({ stream_audio: v }, null, null, 0)
        ),
      ]);

      // 5. Microphone section: mic backend right after native #microphone (native #microphone directly toggles stream_mic!)
      const micTag = mic.online ? T.micOnline : (mic.error_code || T.micAbsent);
      insertAfterAnchor(settingsEl, "#microphone", [
        makeSelectDiv(
          "lp-sun-mic-backend",
          `${T.micBackend} (${micTag})`,
          [
            ["auto", T.micAuto],
            ["vb_cable", T.micVb],
            ["usbip_experimental", T.micUsbip],
            ["disabled", T.micDisabled],
          ],
          c.microphone_redirect_backend || "auto",
          (v) => queueSave({ microphone_redirect_backend: v }, null, null, 0)
        ),
      ]);

      // 6. Controller section: emulated gamepad + motion/touchpad right after native controller options
      const gpNodes = [
        makeSelectDiv(
          "lp-sun-gp-type",
          T.gamepadType,
          [
            ["auto", T.gpAuto],
            ["x360", T.gpX360],
            ["ds4", T.gpDs4],
            ["ds5", T.gpDs5],
            ["xone", T.gpXone],
            ["switch", T.gpSwitch],
          ],
          g.gamepad || "auto",
          (v) => queueSave(null, { gamepad: v }, T.savedGp, 0)
        ),
        makeCheckboxDiv("lp-sun-gp-motion", T.motionDs4, g.motion_as_ds4 !== false, (v) =>
          queueSave(null, { motion_as_ds4: v }, T.savedGp, 0)
        ),
        makeCheckboxDiv("lp-sun-gp-touchpad", T.touchpadDs4, g.touchpad_as_ds4 !== false, (v) =>
          queueSave(null, { touchpad_as_ds4: v }, T.savedGp, 0)
        ),
      ];
      if (!insertAfterAnchor(settingsEl, "#controllerSendIntervalOverride", gpNodes)) {
        insertAfterAnchor(settingsEl, "#controllerInvertXY", gpNodes);
      }
      enhanceSettingsLayoutAndHelp(settingsEl);
    }

    function mountAdvancedNetControls() {
      if (settingsEl.querySelector('[data-lp-net-adv="1"]')) return;
      const dl = detectLang();
      const isTw = dl === "zh-TW";
      const isZh = dl === "zh-CN" || isTw;
      const isJa = dl === "ja";
      const L = isTw ? {
        secTitle: "網路穿透與傳輸進階策略",
        prefLbl: "🔀 連線品質偏好",
        prefP2p: "直連優先（降碼保 P2P）",
        prefQual: "體驗優先（劣化可切 TURN）",
        prefOnly: "僅限直連（禁雲端中繼）",
        abrLbl: "⚡ 智慧動態碼率（ABR，弱網即時調優 Sunshine）",
        autoUpLbl: "🚀 偵測到 P2P 直連後自動升級",
      } : isJa ? {
        secTitle: "ネットワーク貫通・転送詳細設定",
        prefLbl: "🔀 接続品質の優先度",
        prefP2p: "P2P 優先（直結維持）",
        prefQual: "品質優先（劣化時 TURN 許可）",
        prefOnly: "P2P 専用（中継禁止）",
        abrLbl: "⚡ スマート動的ビットレート (ABR)",
        autoUpLbl: "🚀 P2P 直結検出時に自動アップグレード",
      } : isZh ? {
        secTitle: "网络穿透与传输高级策略",
        prefLbl: "🔀 连接质量偏好",
        prefP2p: "直连优先（降码保 P2P）",
        prefQual: "体验优先（劣化可切 TURN）",
        prefOnly: "仅限直连（禁云端中继）",
        abrLbl: "⚡ 智能动态码率（ABR · 实验性，HEVC 改码率可能短暂卡顿）",
        autoUpLbl: "🚀 探测到 P2P 直连后自动升级",
      } : {
        secTitle: "Network Traversal & Transport Policy",
        prefLbl: "🔀 Connection Quality Preference",
        prefP2p: "P2P First (prefer direct)",
        prefQual: "Quality First (allow TURN on throttle)",
        prefOnly: "P2P Only (forbid relay)",
        abrLbl: "⚡ Smart Adaptive Bitrate (ABR · Experimental, may stutter on HEVC)",
        autoUpLbl: "🚀 Auto-upgrade to P2P when direct path detected",
      };

      let curPref = "p2p_prefer";
      try {
        const rawP = String(localStorage.getItem("lp_conn_preference") || "p2p_prefer").trim().toLowerCase();
        if (rawP === "p2p_prefer" || rawP === "quality_first" || rawP === "p2p_only") curPref = rawP;
      } catch (_e) {}
      let curAbr = false;
      try {
        localStorage.removeItem("lp_abr_enabled");
        curAbr = localStorage.getItem("lp_abr_enabled_v2") === "1";
      } catch (_e) {}
      let curAutoUp = false;
      try { curAutoUp = localStorage.getItem("lp_p2p_auto_upgrade") === "1"; } catch (_e) {}

      const T = getT();
      let isTouchDev = false;
      try {
        isTouchDev = Boolean(
          window.LumiNoxeAndroid ||
          (window.parent && window.parent !== window && window.parent.LumiNoxeAndroid) ||
          /Android|iPhone|iPad|iPod/i.test(navigator.userAgent || "") ||
          (window.matchMedia && window.matchMedia("(pointer: coarse)").matches)
        );
      } catch (_fe) {}
      let curFill = isTouchDev ? "fill" : "contain";
      try {
        const storedFill = String(localStorage.getItem("lp_screen_fill_mode_v1") || "").trim().toLowerCase();
        if (storedFill === "fill" || storedFill === "cover" || storedFill === "contain") {
          curFill = storedFill;
        }
      } catch (_fe2) {}
      const fillNode = makeSelectDiv(
        "lp-set-screen-fill",
        `🖼️ ${T.screenFillLbl}`,
        [
          ["fill", T.screenFillFill],
          ["cover", T.screenFillCover],
          ["contain", T.screenFillContain],
        ],
        curFill,
        (v) => {
          const val = (v === "fill" || v === "cover" || v === "contain") ? v : "contain";
          try { localStorage.setItem("lp_screen_fill_mode_v1", val); } catch (_e) {}
          try {
            if (window.LumiNoxeAndroid && typeof window.LumiNoxeAndroid.setScreenFillMode === "function") {
              window.LumiNoxeAndroid.setScreenFillMode(val);
            }
          } catch (_e2) {}
        }
      );
      delete fillNode.dataset.lpSunInline;
      fillNode.dataset.lpNetAdv = "1";
      if (!insertAfterAnchor(settingsEl, "#videoSizeHeight", [fillNode])) {
        if (modeProfBar && modeProfBar.parentElement === settingsEl) {
          modeProfBar.insertAdjacentElement("afterend", fillNode);
        } else {
          settingsEl.appendChild(fillNode);
        }
      }

      const abrNode = makeCheckboxDiv("lp-set-abr", L.abrLbl, curAbr, (on) => {
        try { localStorage.setItem("lp_abr_enabled_v2", on ? "1" : "0"); } catch (_e) {}
        if (window.__LP_ABR__ && typeof window.__LP_ABR__.setEnabled === "function") {
          try { window.__LP_ABR__.setEnabled(on); } catch (_e2) {}
        }
      });

      if (IS_DIRECT_GATEWAY) {
        delete abrNode.dataset.lpSunInline;
        abrNode.dataset.lpNetAdv = "1";
        const placedDirect =
          insertAfterAnchor(settingsEl, "#transport", [abrNode]) ||
          insertAfterAnchor(settingsEl, "#dataTransport", [abrNode]);
        if (!placedDirect) {
          settingsEl.appendChild(abrNode);
        }
        return;
      }

      const prefNode = makeSelectDiv(
        "lp-set-conn-pref",
        L.prefLbl,
        [
          ["p2p_prefer", L.prefP2p],
          ["quality_first", L.prefQual],
          ["p2p_only", L.prefOnly],
        ],
        curPref,
        (v) => {
          const val = (v === "quality_first" || v === "p2p_only") ? v : "p2p_prefer";
          try { localStorage.setItem("lp_conn_preference", val); } catch (_e) {}
          if (window.__LP_ICE_STRATEGY__ && typeof window.__LP_ICE_STRATEGY__.setConnPreference === "function") {
            try { window.__LP_ICE_STRATEGY__.setConnPreference(val); } catch (_e2) {}
          }
        }
      );
      const autoUpNode = makeCheckboxDiv("lp-set-p2p-auto", L.autoUpLbl, curAutoUp, (on) => {
        try { localStorage.setItem("lp_p2p_auto_upgrade", on ? "1" : "0"); } catch (_e) {}
        if (window.__LP_P2P_UPGRADER__ && typeof window.__LP_P2P_UPGRADER__.setAutoUpgrade === "function") {
          try { window.__LP_P2P_UPGRADER__.setAutoUpgrade(on); } catch (_e2) {}
        }
      });
      [prefNode, abrNode, autoUpNode].forEach((n) => {
        delete n.dataset.lpSunInline;
        n.dataset.lpNetAdv = "1";
      });

      const placed =
        insertAfterAnchor(settingsEl, "#transport", [prefNode, abrNode, autoUpNode]) ||
        insertAfterAnchor(settingsEl, "#dataTransport", [prefNode, abrNode, autoUpNode]);
      if (!placed) {
        const hdr = document.createElement("h3");
        hdr.textContent = L.secTitle;
        hdr.dataset.lpNetAdv = "1";
        settingsEl.appendChild(hdr);
        settingsEl.appendChild(prefNode);
        settingsEl.appendChild(abrNode);
        settingsEl.appendChild(autoUpNode);
      }
    }

    async function loadData() {
      const T = getT();
      mountModeProfileBar();
      mountAdvancedNetControls();
      enhanceSettingsLayoutAndHelp(settingsEl);
      try {
        const r = await fetch(`${api.base}/coupled`, api.fetchOpts);
        const j = await r.json().catch(() => ({}));
        if (!r.ok || !j.ok) throw new Error(j.error || `HTTP ${r.status}`);
        sunData = j;
        const apiP = getModeProfilesApi();
        if (apiP && j.bitrate_limits) {
          apiP.setBackendLimits(j.bitrate_limits);
          // Re-clamp each mode & FPS sub-mode strictly against its OWN bounds without crossing data
          ["fps", "p2p", "safe"].forEach((m) => refreshPanelBoundsAndValues(m));
          const curM = apiP.getMode();
          const applied = apiP.applyModeToMlSettings(curM);
          updateModeActiveVisuals(curM);
          syncTransportControlSilently(curM, applied.mlSettings && applied.mlSettings.dataTransport);
        }
        renderTopBar();
        mountInlineControls();
      } catch (err) {
        const rawErr = err && err.message ? err.message : String(err);
        const msg = rawErr === "client_upgrade_required" ? T.needUpgrade : `${T.offline} (${rawErr})`;
        topBar.innerHTML = `<span class="lp-sun-badge err">⚠️ ${escapeHtml(msg)}</span>`;
        enhanceSettingsLayoutAndHelp(settingsEl);
      }
    }

    // Unified bidirectional coupling: changing native #videoCodec, #hdr, #microphone updates Sunshine simultaneously,
    // while changing native #transport cleanly switches active mode WITHOUT copying values across modes!
    let prevWebMs = readWebSettings(settingsEl);

    function handleTransportSelectChange(ev) {
      if (syncingTransportDom) return;
      const apiP = getModeProfilesApi();
      if (!apiP) return;
      const target = ev && ev.target;
      if (!target || (modeProfBar && modeProfBar.contains(target))) return;
      const tid = target.id || "";
      if (tid === "transport" || tid === "dataTransport") {
        const val = String(target.value || "auto");
        if (val === "websocket") {
          activateMode("safe");
        } else {
          activateMode("fps", { transport: val === "webrtc" ? "webrtc" : "auto", forceAuto: val === "auto" });
        }
      }
    }

    function handleNativeWebChange(ev) {
      handleTransportSelectChange(ev);
      if (!sunData || !sunData.config) return;
      const target = ev && ev.target;
      if (target && (target.closest('[data-lp-sun-inline="1"]') || target.closest('[data-lp-net-adv="1"]') || topBar.contains(target) || (modeProfBar && modeProfBar.contains(target)))) return;

      if (webSyncTimer) clearTimeout(webSyncTimer);
      webSyncTimer = setTimeout(() => {
        webSyncTimer = null;
        const T = getT();
        const webMs = readWebSettings(settingsEl);
        const patch = {};
        const tid = (target && target.id) || "";

        const codecChanged = tid === "videoCodec" || webMs.videoCodec !== prevWebMs.videoCodec;
        const hdrChanged = tid === "hdr" || !!webMs.hdr !== !!prevWebMs.hdr;
        const micChanged = tid === "microphone" || !!webMs.microphone !== !!prevWebMs.microphone;
        prevWebMs = Object.assign({}, webMs);

        if (codecChanged) {
          const codec = String(webMs.videoCodec || "").toLowerCase();
          const hdr = !!webMs.hdr;
          if (codec === "h265") patch.hevc_mode = hdr ? 3 : 2;
          else if (codec === "av1") patch.av1_mode = hdr ? 3 : 2;
          else if (codec === "auto") {
            patch.hevc_mode = 0;
            patch.av1_mode = 0;
          }
        }
        if (hdrChanged) {
          const hdr = !!webMs.hdr;
          const codec = String(webMs.videoCodec || "").toLowerCase();
          if (hdr) {
            patch.hdr_prep = "automatic";
            if (codec === "av1") patch.av1_mode = 3;
            else patch.hevc_mode = 3;
          } else {
            patch.hdr_prep = "no_operation";
          }
        }
        if (micChanged) {
          const micOn = !!webMs.microphone;
          patch.stream_mic = micOn;
          if (micOn && sunData.config.microphone_redirect_backend === "disabled") {
            patch.microphone_redirect_backend = "auto";
          }
        }

        renderTopBar();
        if (Object.keys(patch).length > 0) {
          queueSave(patch, null, T.savedCfg, 180);
        }
      }, 90);
    }

    settingsEl.addEventListener("change", handleNativeWebChange);
    settingsEl.addEventListener("click", (ev) => {
      if (ev.target && ev.target.closest && ev.target.closest(".select-polyfill-wrapper, .select-polyfill-list")) {
        const polyRow = ev.target.closest(".input-div");
        const polyLbl = polyRow ? polyRow.querySelector("label") : null;
        if (polyLbl && polyLbl.getAttribute("for") === "transport") {
          const p = ev.target.closest(".select-polyfill-list p");
          if (p && typeof p.value === "string") {
            const val = p.value;
            const apiP = getModeProfilesApi();
            if (apiP) {
              if (val === "websocket") activateMode("safe");
              else {
                activateMode("fps", { transport: val === "webrtc" ? "webrtc" : "auto", forceAuto: val === "auto" });
              }
            }
          }
        }
        handleNativeWebChange(ev);
      }
    });

    loadData();
  }

  function scan() {
    document.querySelectorAll(".settings").forEach((el) => {
      if (el.dataset.lpSunshineMounted !== "1") {
        mountUnifiedSettings(el);
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", scan, { once: true });
  } else {
    scan();
  }

  const mo = new MutationObserver(() => scan());
  mo.observe(document.documentElement, { childList: true, subtree: true });
})();
