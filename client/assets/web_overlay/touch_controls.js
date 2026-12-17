(function () {
  "use strict";
  if (window.__LP_TOUCH_CONTROLS__) return;
  window.__LP_TOUCH_CONTROLS__ = true;

  const STORAGE_KEY = "lp_touch_controls_v4";
  const LEGACY_STORAGE_KEY = "lp_touch_controls_v3";
  const NODE_MATCH = location.pathname.match(/^\/n\/([^/]+)\//);
  const NODE_ID = NODE_MATCH ? decodeURIComponent(NODE_MATCH[1]) : "";
  const BG_GRACE_MS = 10 * 60 * 1000; // 10 minutes background hold & painless auto-reconnect window
  const BG_HIDDEN_KEY = "lp_bg_hidden_at";
  const BG_RESUME_KEY = "lp_auto_resuming";

  // Track active WebSockets (and share stats_hud.js's RTCPeerConnection set) for background reconnect
  const trackedSockets = new Set();
  const OrigWS = window.WebSocket;
  if (typeof OrigWS === "function") {
    try {
      window.WebSocket = new Proxy(OrigWS, {
        construct(target, args, newTarget) {
          const ws = Reflect.construct(target, args, newTarget);
          trackedSockets.add(ws);
          ws.addEventListener("close", () => {
            trackedSockets.delete(ws);
            if (typeof onTransportDrop === "function") onTransportDrop("ws_close");
          });
          ws.addEventListener("open", () => {
            if (typeof onTransportAlive === "function") onTransportAlive("ws_open");
          });
          return ws;
        },
      });
    } catch (_e) {}
  }

  function getTrackedPCs() {
    if (window.__LP_RTCPCS__ instanceof Set) return window.__LP_RTCPCS__;
    return null;
  }

  // If we just reloaded for painless auto-reconnect, immediately hide moonlight-web's connecting modal
  let autoResumeMeta = null;
  try {
    const rawR = JSON.parse(sessionStorage.getItem(BG_RESUME_KEY) || "null");
    if (rawR && rawR.ts && (Date.now() - rawR.ts) < 30000) {
      autoResumeMeta = rawR;
      document.documentElement.classList.add("lp-suppress-modal");
    } else if (rawR) {
      sessionStorage.removeItem(BG_RESUME_KEY);
    }
  } catch (_e) {}

  // ==================== 1. Virtual Standard Gamepad Shim (before stream.js polls) ====================
  // Dynamically pick the first free slot (0 when no physical pad is attached) so moonlight-web's
  // sendControllerAdd(index) and sendControllerRemove(gamepadIndex) match 1-to-1 for live hot-replug!
  let vgpSlot = 0;
  let vgpConnected = false;
  let vgpReplugTimer = null;
  const vgpAxes = [0, 0, 0, 0]; // LX, LY, RX, RY (-1..1)
  const vgpButtons = Array.from({ length: 17 }, () => ({ pressed: false, touched: false, value: 0 }));

  const origGetGamepads = navigator.getGamepads ? navigator.getGamepads.bind(navigator) : null;

  function hasRealPhysicalGamepad() {
    if (!origGetGamepads) return false;
    try {
      const nativePads = origGetGamepads() || [];
      for (let i = 0; i < nativePads.length; i++) {
        const p = nativePads[i];
        if (p && p.connected && !(p.id && p.id.indexOf("LumiNoxe Virtual Controller") >= 0)) {
          return true;
        }
      }
    } catch (_e) {}
    return false;
  }
  window.__LP_HAS_REAL_GAMEPAD__ = hasRealPhysicalGamepad;

  function pickFreeGamepadSlot() {
    if (!origGetGamepads) return 0;
    try {
      const nativePads = origGetGamepads() || [];
      for (let i = 0; i < 4; i++) {
        if (!nativePads[i]) return i;
      }
    } catch (_e) {}
    return 3;
  }

  function buildVirtualGamepadObj(connectedFlag = vgpConnected) {
    return {
      id: "LumiNoxe Virtual Controller (STANDARD GAMEPAD)",
      index: vgpSlot,
      connected: connectedFlag,
      mapping: "standard",
      axes: vgpAxes.slice(),
      buttons: vgpButtons.map((b) => ({ pressed: b.pressed, touched: b.touched, value: b.value })),
      timestamp: performance.now(),
      hapticActuators: [],
      vibrationActuator: null,
    };
  }

  function ensureVirtualGamepadConnected() {
    if (hasRealPhysicalGamepad()) {
      disconnectVirtualGamepad();
      return;
    }
    if (vgpConnected) return;
    vgpSlot = pickFreeGamepadSlot();
    vgpConnected = true;
    try {
      const ev = new Event("gamepadconnected");
      Object.defineProperty(ev, "gamepad", { value: buildVirtualGamepadObj(true), enumerable: true });
      window.dispatchEvent(ev);
    } catch (_e) {}
  }

  function disconnectVirtualGamepad() {
    if (vgpReplugTimer) {
      clearTimeout(vgpReplugTimer);
      vgpReplugTimer = null;
    }
    for (let i = 0; i < vgpButtons.length; i++) {
      vgpButtons[i] = { pressed: false, touched: false, value: 0 };
    }
    vgpAxes[0] = vgpAxes[1] = vgpAxes[2] = vgpAxes[3] = 0;
    if (!vgpConnected) return;
    vgpConnected = false;
    try {
      const ev = new Event("gamepaddisconnected");
      Object.defineProperty(ev, "gamepad", { value: buildVirtualGamepadObj(false), enumerable: true });
      window.dispatchEvent(ev);
    } catch (_e) {}
  }

  function replugVirtualGamepad() {
    if (vgpReplugTimer) {
      clearTimeout(vgpReplugTimer);
      vgpReplugTimer = null;
    }
    if (vgpConnected) {
      vgpConnected = false;
      try {
        const ev = new Event("gamepaddisconnected");
        Object.defineProperty(ev, "gamepad", { value: buildVirtualGamepadObj(false), enumerable: true });
        window.dispatchEvent(ev);
      } catch (_e) {}
      vgpReplugTimer = setTimeout(() => {
        vgpReplugTimer = null;
        ensureVirtualGamepadConnected();
      }, 260);
    } else if (hasGamepadControls() && state.visible) {
      ensureVirtualGamepadConnected();
    }
  }

  if (origGetGamepads) {
    try {
      const wrappedGetGamepads = function () {
        const nativePads = origGetGamepads() || [];
        const arr = [];
        const len = Math.max(nativePads.length, vgpSlot + 1);
        for (let i = 0; i < len; i++) {
          arr[i] = nativePads[i] || null;
        }
        if (vgpConnected && !arr[vgpSlot]) {
          arr[vgpSlot] = buildVirtualGamepadObj(true);
        }
        // Seamlessly mix gyro-to-stick (Left/Right Stick emulation) onto the active gamepad without overriding buttons/physical sticks
        const gs = window.__LP_GYRO_STICK__;
        if (gs && (gs.target === "rstick" || gs.target === "lstick") && (performance.now() - gs.ts) < 150) {
          let targetIdx = -1;
          for (let i = 0; i < arr.length; i++) {
            if (arr[i] && arr[i].connected) {
              targetIdx = i;
              break;
            }
          }
          if (targetIdx < 0) {
            if (!vgpConnected) ensureVirtualGamepadConnected();
            targetIdx = vgpSlot;
            arr[targetIdx] = buildVirtualGamepadObj(true);
          }
          const origPad = arr[targetIdx];
          if (origPad) {
            const axes = Array.from(origPad.axes || [0, 0, 0, 0]);
            while (axes.length < 4) axes.push(0);
            const axIdx = gs.target === "lstick" ? 0 : 2;
            axes[axIdx] = Math.max(-1, Math.min(1, axes[axIdx] + (Number(gs.x) || 0)));
            axes[axIdx + 1] = Math.max(-1, Math.min(1, axes[axIdx + 1] + (Number(gs.y) || 0)));
            arr[targetIdx] = {
              id: origPad.id,
              index: origPad.index,
              connected: origPad.connected,
              mapping: origPad.mapping || "standard",
              axes,
              buttons: origPad.buttons,
              timestamp: performance.now(),
              hapticActuators: origPad.hapticActuators,
              vibrationActuator: origPad.vibrationActuator,
            };
          }
        }
        return arr;
      };
      Object.defineProperty(navigator, "getGamepads", {
        value: wrappedGetGamepads,
        configurable: true,
        writable: true,
      });
    } catch (_e) {}
  }

  // ==================== 2. 4-Language System-Locale I18N ====================
  function detectLang() {
    const m = document.cookie.match(/(?:^|;\s*)lp_lang=([^;]+)/);
    const raw = (m ? decodeURIComponent(m[1]) : (navigator.language || "en")).toLowerCase().replace("_", "-");
    if (raw.startsWith("zh-tw") || raw.startsWith("zh-hk") || raw.startsWith("zh-mo") || raw.includes("hant")) return "zh-TW";
    if (raw.startsWith("zh")) return "zh-CN";
    if (raw.startsWith("ja")) return "ja";
    return "en";
  }

  const LANG = detectLang();

  const I18N = {
    "zh-CN": {
      // 1st-level sidebar (pure Simplified Chinese)
      sb_vkeys: "悬浮按键",
      sb_lock: "锁定鼠标",
      sb_gameMode: "游戏模式",
      gm_on_toast: "🎮 游戏模式已开启：本机与被控端已禁用输入法，全部识别为键盘信号",
      gm_off_toast: "🎮 游戏模式已关闭：已恢复正常输入法",
      sb_hideCursor: "隐藏本地鼠标",
      sb_kbd: "虚拟键盘",
      sb_fs: "全屏",
      sb_stats: "性能浮窗",
      sb_exit: "退出串流",
      sb_mouseMode: "鼠标模式",
      sb_touchMode: "触控模式",
      sb_opt_relative: "相对模式",
      sb_opt_follow: "跟随模式",
      sb_opt_localCursor: "本地光标",
      sb_opt_pointAndDrag: "点按拖拽",
      sb_opt_touch: "直接触控",
      // 2nd-level menu
      title: "悬浮按键设置",
      on: "开",
      off: "关",
      showOverlay: "悬浮按键",
      showBall: "手柄悬浮球",
      editMode: "编辑布局",
      doneEdit: "保存退出",
      imeBtn: "手机输入法",
      p_pad: "虚拟手柄",
      p_fps: "动作射击",
      p_gacha: "手游辅助",
      p_desk: "桌面办公",
      addBtn: "+ 按键",
      addStick: "+ 摇杆",
      snap: "网格吸附",
      reset: "重置",
      exportBtn: "导出",
      importBtn: "导入",
      opacity: "透明度",
      size: "大小",
      shape: "形状",
      sh_circle: "圆形",
      sh_pill: "胶囊",
      sh_square: "圆角方",
      pressMode: "触发方式",
      pm_hold: "按住触发",
      pm_toggle: "点按锁定",
      label: "按键名称",
      cat: "绑定类型",
      cat_key: "键盘按键",
      cat_pad: "手柄按键",
      cat_mouse: "鼠标与滚轮",
      cat_combo: "自定义组合键",
      action: "映射功能",
      comboHint: "点击下方按键拼装组合键（最多 3 个）：",
      comboEmpty: "未选择",
      comboClear: "清空",
      dupBtn: "复制",
      delBtn: "删除",
      save: "应用",
      copyBtn: "复制配置",
      copied: "已复制",
      applyImport: "导入并应用",
      exportTitle: "导出当前布局",
      importTitle: "导入布局配置",
      importPlaceholder: "请在此粘贴导出的布局配置...",
      importBad: "配置格式无效，请检查后重试",
      stickKind: "摇杆类型",
      sk_lstick: "手柄左摇杆",
      sk_rstick: "手柄右摇杆",
      sk_wasd: "方向键 W/A/S/D",
      sk_arrows: "方向键 ↑↓←→",
      tag_ls: "左摇杆",
      tag_rs: "右摇杆",
      tag_wasd: "WASD",
      tag_arrows: "方向",
      // Virtual 104-key PC keyboard
      vk_title: "104 键虚拟键盘",
      vk_full: "完整 104 键",
      vk_compact: "仅主键盘",
      vk_dockTop: "置顶",
      vk_dockBot: "置底",
      vk_close: "关闭",
      // Localized catalog labels
      m_left: "鼠标左键",
      m_right: "鼠标右键",
      m_middle: "鼠标中键",
      m_wup: "滚轮向上",
      m_wdown: "滚轮向下",
      k_space: "空格",
      k_shift: "上档 (Shift)",
      k_ctrl: "控制 (Ctrl)",
      k_alt: "切换 (Alt)",
      k_esc: "退出 (Esc)",
      k_tab: "制表 (Tab)",
      k_enter: "回车",
      k_bksp: "退格",
      k_win: "视窗键",
      k_del: "删除",
      p_back: "返回键",
      p_start: "开始键",
      p_l3: "左摇杆按压",
      p_r3: "右摇杆按压",
      p_guide: "主页键",
      p_du: "十字键 ↑",
      p_dd: "十字键 ↓",
      p_dl: "十字键 ←",
      p_dr: "十字键 →",
      // Preset button labels (pure Simplified Chinese)
      lbl_lmb: "左键",
      lbl_rmb: "右键",
      lbl_jump: "跳跃",
      lbl_sprint: "冲刺",
      lbl_crouch: "蹲下",
      lbl_esc: "菜单",
      lbl_tab: "列表",
      lbl_map: "地图",
      lbl_alt: "光标",
      lbl_atk: "攻击",
      lbl_dodge: "闪避",
      lbl_wup: "滚上",
      lbl_wdown: "滚下",
      lbl_win: "开始",
      lbl_switch: "切窗",
      lbl_copy: "复制",
      lbl_paste: "粘贴",
      lbl_enter: "回车",
      lbl_back: "视图",
      lbl_start: "菜单",
      lbl_share: "分享",
      lbl_options: "选项",
      gp_title: "手柄模式切换",
      gp_xbox: "Xbox One",
      gp_xbox_sub: "下 A · 右 B · 左 X · 上 Y",
      gp_ps4: "PS4",
      gp_ps4_sub: "下 ✕ · 右 ○ · 左 □ · 上 △",
      gp_ns: "NS",
      gp_ns_sub: "右 A · 下 B · 上 X · 左 Y",
      gp_syncing: "正在同步 Sunshine 手柄模式...",
      gp_switching: "正在切换...",
      gp_switched: "已切换为 {name} 模式",
      gp_err_upgrade: "请先更新并重启电脑端 LumiNoxe 客户端",
      gp_err_auth: "Sunshine 凭据校验失败，请在客户端重新接入",
      gp_err_net: "切换失败，请确认电脑端在线",
      bg_reconnecting: "正在平滑重连串流...",
      bg_resuming: "正在恢复画面...",
      bg_timeout_title: "已切后台超过 10 分钟",
      bg_timeout_sub: "连接已自动断开以节省电量与流量，电脑端程序仍保持运行，点击即可随时恢复。",
      bg_failed_title: "连接暂时中断",
      bg_failed_sub: "自动重连未成功，请确认网络与电脑端在线后点击重试。",
      bg_reconnect_btn: "重新连接",
      bg_back_btn: "返回列表",
      afk_btn: "闲置降码",
      afk_idle: "闲置待机",
      afk_off: "关闭",
      afk_min: "{m} 分钟",
      afk_pill_idle: "低带宽待机 · {kbps} Kbps · 任意操作恢复",
      afk_pill_manual: "待机限码中 · {kbps} Kbps · 点击恢复",
      afk_on_toast: "已开启闲置降码率 ({kbps} Kbps)",
      afk_off_toast: "已恢复正常码率 ({kbps} Kbps)",
      afk_ball_sub_on: "当前锁定 {kbps} Kbps · 点击恢复画质",
      afk_ball_sub_off: "一键降至 500 Kbps 节省带宽与功耗",
      sb_afk: "待机模式",
      sb_fill_fill: "画面：铺满无黑边",
      sb_fill_cover: "画面：等比裁切",
      sb_fill_contain: "画面：原始比例",
      sb_mode: "模式切换",
      afk_menu_title: "待机降码模式",
      afk_bg_label: "后台自动降码率",
      afk_hint: "切后台超过 15 秒或闲置达设定时间会自动降码率，切回或操作即刻恢复。",
      mode_menu_title: "传输模式切换",
      mode_safe: "安全模式",
      mode_safe_sub: "WSS 443 回退链路 · 5 Mbps / 60 fps · 抗 UDP 阻断与限速",
      mode_fps: "帧速模式",
      mode_fps_sub: "WebRTC · 自动 P2P",
      mode_switching: "正在切换到 {mode}...",
      mode_already: "当前已是 {mode}",
      mode_hint: "切换传输协议将自动平滑重连（约 2 秒），无需退出游戏。",
    },
    "zh-TW": {
      sb_vkeys: "懸浮按鍵",
      sb_lock: "鎖定滑鼠",
      sb_gameMode: "遊戲模式",
      gm_on_toast: "🎮 遊戲模式已開啟：本機與被控端已停用輸入法，全部識別為鍵盤訊號",
      gm_off_toast: "🎮 遊戲模式已關閉：已恢復正常輸入法",
      sb_hideCursor: "隱藏本地滑鼠",
      sb_kbd: "虛擬鍵盤",
      sb_fs: "全螢幕",
      sb_stats: "效能浮窗",
      sb_exit: "退出串流",
      sb_mouseMode: "滑鼠模式",
      sb_touchMode: "觸控模式",
      sb_opt_relative: "相對模式",
      sb_opt_follow: "跟隨模式",
      sb_opt_localCursor: "本機游標",
      sb_opt_pointAndDrag: "點按拖曳",
      sb_opt_touch: "直接觸控",
      title: "懸浮按鍵設定",
      on: "開",
      off: "關",
      showOverlay: "懸浮按鍵",
      showBall: "手把懸浮球",
      editMode: "編輯佈局",
      doneEdit: "儲存離開",
      imeBtn: "手機輸入法",
      p_pad: "虛擬手把",
      p_fps: "動作射擊",
      p_gacha: "手遊輔助",
      p_desk: "桌面辦公",
      addBtn: "+ 按鍵",
      addStick: "+ 搖桿",
      snap: "網格吸附",
      reset: "重設",
      exportBtn: "匯出",
      importBtn: "匯入",
      opacity: "透明度",
      size: "大小",
      shape: "形狀",
      sh_circle: "圓形",
      sh_pill: "膠囊",
      sh_square: "圓角方",
      pressMode: "觸發方式",
      pm_hold: "按住觸發",
      pm_toggle: "點按鎖定",
      label: "按鍵名稱",
      cat: "綁定類型",
      cat_key: "鍵盤按鍵",
      cat_pad: "手把按鍵",
      cat_mouse: "滑鼠與滾輪",
      cat_combo: "自訂組合鍵",
      action: "對應功能",
      comboHint: "點擊下方按鍵拼裝組合鍵（最多 3 個）：",
      comboEmpty: "未選擇",
      comboClear: "清空",
      dupBtn: "複製",
      delBtn: "刪除",
      save: "套用",
      copyBtn: "複製設定",
      copied: "已複製",
      applyImport: "匯入並套用",
      exportTitle: "匯出目前佈局",
      importTitle: "匯入佈局設定",
      importPlaceholder: "請在此貼上匯出的佈局設定...",
      importBad: "設定格式無效，請檢查後重試",
      stickKind: "搖桿類型",
      sk_lstick: "手把左搖桿",
      sk_rstick: "手把右搖桿",
      sk_wasd: "方向鍵 W/A/S/D",
      sk_arrows: "方向鍵 ↑↓←→",
      tag_ls: "左搖桿",
      tag_rs: "右搖桿",
      tag_wasd: "WASD",
      tag_arrows: "方向",
      vk_title: "104 鍵虛擬鍵盤",
      vk_full: "完整 104 鍵",
      vk_compact: "僅主鍵盤",
      vk_dockTop: "置頂",
      vk_dockBot: "置底",
      vk_close: "關閉",
      m_left: "滑鼠左鍵",
      m_right: "滑鼠右鍵",
      m_middle: "滑鼠中鍵",
      m_wup: "滾輪向上",
      m_wdown: "滾輪向下",
      k_space: "空白鍵",
      k_shift: "上檔 (Shift)",
      k_ctrl: "控制 (Ctrl)",
      k_alt: "切換 (Alt)",
      k_esc: "離開 (Esc)",
      k_tab: "定位 (Tab)",
      k_enter: "確認",
      k_bksp: "退格",
      k_win: "視窗鍵",
      k_del: "刪除",
      p_back: "返回鍵",
      p_start: "開始鍵",
      p_l3: "左搖桿按壓",
      p_r3: "右搖桿按壓",
      p_guide: "主頁鍵",
      p_du: "十字鍵 ↑",
      p_dd: "十字鍵 ↓",
      p_dl: "十字鍵 ←",
      p_dr: "十字鍵 →",
      lbl_lmb: "左鍵",
      lbl_rmb: "右鍵",
      lbl_jump: "跳躍",
      lbl_sprint: "衝刺",
      lbl_crouch: "蹲下",
      lbl_esc: "選單",
      lbl_tab: "列表",
      lbl_map: "地圖",
      lbl_alt: "游標",
      lbl_atk: "攻擊",
      lbl_dodge: "閃避",
      lbl_wup: "滾上",
      lbl_wdown: "滾下",
      lbl_win: "開始",
      lbl_switch: "切窗",
      lbl_copy: "複製",
      lbl_paste: "貼上",
      lbl_enter: "確認",
      lbl_back: "檢視",
      lbl_start: "選單",
      lbl_share: "分享",
      lbl_options: "選項",
      gp_title: "手把模式切換",
      gp_xbox: "Xbox One",
      gp_xbox_sub: "下 A · 右 B · 左 X · 上 Y",
      gp_ps4: "PS4",
      gp_ps4_sub: "下 ✕ · 右 ○ · 左 □ · 上 △",
      gp_ns: "NS",
      gp_ns_sub: "右 A · 下 B · 上 X · 左 Y",
      gp_syncing: "正在同步 Sunshine 手把模式...",
      gp_switching: "正在切換...",
      gp_switched: "已切換為 {name} 模式",
      gp_err_upgrade: "請先更新並重啟電腦端 LumiNoxe 用戶端",
      gp_err_auth: "Sunshine 憑證驗證失敗，請在用戶端重新接入",
      gp_err_net: "切換失敗，請確認電腦端在線",
      bg_reconnecting: "正在無痛重連串流...",
      bg_resuming: "正在恢復畫面...",
      bg_timeout_title: "已切背景超過 10 分鐘",
      bg_timeout_sub: "連線已自動中斷以節省電量與流量，電腦端程式仍保持運作，點擊即可隨時恢復。",
      bg_failed_title: "連線暫時中斷",
      bg_failed_sub: "自動重連未成功，請確認網路與電腦端在線後點擊重試。",
      bg_reconnect_btn: "重新連線",
      bg_back_btn: "返回列表",
      afk_btn: "閒置降碼",
      afk_idle: "閒置待機",
      afk_off: "關閉",
      afk_min: "{m} 分鐘",
      afk_pill_idle: "低頻寬待機 · {kbps} Kbps · 任意操作恢復",
      afk_pill_manual: "待機限碼中 · {kbps} Kbps · 點擊恢復",
      afk_on_toast: "已開啟閒置降碼率 ({kbps} Kbps)",
      afk_off_toast: "已恢復正常碼率 ({kbps} Kbps)",
      afk_ball_sub_on: "目前鎖定 {kbps} Kbps · 點擊恢復畫質",
      afk_ball_sub_off: "一鍵降至 500 Kbps 節省頻寬與功耗",
      sb_afk: "待機模式",
      sb_fill_fill: "畫面：鋪滿無黑邊",
      sb_fill_cover: "畫面：等比裁切",
      sb_fill_contain: "畫面：原始比例",
      sb_mode: "模式切換",
      afk_menu_title: "待機降碼模式",
      afk_bg_label: "背景自動降碼率",
      afk_hint: "切背景超過 15 秒或閒置達設定時間會自動降碼率，切回或操作即刻恢復。",
      mode_menu_title: "傳輸模式切換",
      mode_safe: "安全模式",
      mode_safe_sub: "WSS 443 回退鏈路 · 5 Mbps / 60 fps · 抗 UDP 阻斷與限速",
      mode_fps: "幀速模式",
      mode_fps_sub: "WebRTC · 自動 P2P",
      mode_switching: "正在切換到 {mode}...",
      mode_already: "目前已是 {mode}",
      mode_hint: "切換傳輸協定將自動平滑重連（約 2 秒），無需退出遊戲。",
    },
    en: {
      sb_vkeys: "Virtual Keys",
      sb_lock: "Lock Mouse",
      sb_gameMode: "Game Mode",
      gm_on_toast: "🎮 Game Mode ON: IME disabled on both local & remote PC (raw keyboard)",
      gm_off_toast: "🎮 Game Mode OFF: normal IME restored",
      sb_hideCursor: "Hide Cursor",
      sb_kbd: "Keyboard",
      sb_fs: "Fullscreen",
      sb_stats: "Stats",
      sb_exit: "Exit",
      sb_mouseMode: "Mouse Mode",
      sb_touchMode: "Touch Mode",
      sb_opt_relative: "Relative",
      sb_opt_follow: "Follow",
      sb_opt_localCursor: "Local Cursor",
      sb_opt_pointAndDrag: "Point & Drag",
      sb_opt_touch: "Touch",
      title: "Virtual Keys",
      on: "ON",
      off: "OFF",
      showOverlay: "Overlay",
      showBall: "Gamepad Ball",
      editMode: "Edit Layout",
      doneEdit: "Save & Exit",
      imeBtn: "Phone IME",
      p_pad: "Gamepad",
      p_fps: "Action / FPS",
      p_gacha: "Mobile Assist",
      p_desk: "Desktop",
      addBtn: "+ Button",
      addStick: "+ Stick",
      snap: "Grid Snap",
      reset: "Reset",
      exportBtn: "Export",
      importBtn: "Import",
      opacity: "Opacity",
      size: "Size",
      shape: "Shape",
      sh_circle: "Circle",
      sh_pill: "Pill",
      sh_square: "Square",
      pressMode: "Trigger",
      pm_hold: "Hold",
      pm_toggle: "Toggle Lock",
      label: "Label",
      cat: "Category",
      cat_key: "Keyboard Key",
      cat_pad: "Gamepad Button",
      cat_mouse: "Mouse / Wheel",
      cat_combo: "Key Combo",
      action: "Binding",
      comboHint: "Tap keys below to build a combo (up to 3):",
      comboEmpty: "Empty",
      comboClear: "Clear",
      dupBtn: "Duplicate",
      delBtn: "Delete",
      save: "Apply",
      copyBtn: "Copy JSON",
      copied: "Copied",
      applyImport: "Import & Apply",
      exportTitle: "Export Layout",
      importTitle: "Import Layout",
      importPlaceholder: "Paste exported layout JSON here...",
      importBad: "Invalid layout format",
      stickKind: "Stick Type",
      sk_lstick: "Left Analog Stick",
      sk_rstick: "Right Analog Stick",
      sk_wasd: "Keyboard W/A/S/D",
      sk_arrows: "Arrow Keys ↑↓←→",
      tag_ls: "LS",
      tag_rs: "RS",
      tag_wasd: "WASD",
      tag_arrows: "ARROWS",
      vk_title: "104-Key Virtual Keyboard",
      vk_full: "Full 104",
      vk_compact: "Main Only",
      vk_dockTop: "Top",
      vk_dockBot: "Bottom",
      vk_close: "Close",
      m_left: "Left Click",
      m_right: "Right Click",
      m_middle: "Middle Click",
      m_wup: "Wheel Up",
      m_wdown: "Wheel Down",
      k_space: "Space",
      k_shift: "Shift",
      k_ctrl: "Ctrl",
      k_alt: "Alt",
      k_esc: "Esc",
      k_tab: "Tab",
      k_enter: "Enter",
      k_bksp: "Backspace",
      k_win: "Win",
      k_del: "Delete",
      p_back: "Back / Select",
      p_start: "Start / Menu",
      p_l3: "Left Stick Click (L3)",
      p_r3: "Right Stick Click (R3)",
      p_guide: "Guide / Home",
      p_du: "D-Pad ↑",
      p_dd: "D-Pad ↓",
      p_dl: "D-Pad ←",
      p_dr: "D-Pad →",
      lbl_lmb: "LMB",
      lbl_rmb: "RMB",
      lbl_jump: "Jump",
      lbl_sprint: "Sprint",
      lbl_crouch: "Crouch",
      lbl_esc: "Esc",
      lbl_tab: "Tab",
      lbl_map: "Map",
      lbl_alt: "Cursor",
      lbl_atk: "Attack",
      lbl_dodge: "Dodge",
      lbl_wup: "Scr↑",
      lbl_wdown: "Scr↓",
      lbl_win: "Win",
      lbl_switch: "Switch",
      lbl_copy: "Copy",
      lbl_paste: "Paste",
      lbl_enter: "Enter",
      lbl_back: "View",
      lbl_start: "Menu",
      lbl_share: "Share",
      lbl_options: "Options",
      gp_title: "Controller Mode",
      gp_xbox: "Xbox One",
      gp_xbox_sub: "Bottom A · Right B · Left X · Top Y",
      gp_ps4: "PS4",
      gp_ps4_sub: "Bottom ✕ · Right ○ · Left □ · Top △",
      gp_ns: "NS",
      gp_ns_sub: "Right A · Bottom B · Top X · Left Y",
      gp_syncing: "Syncing Sunshine controller...",
      gp_switching: "Switching...",
      gp_switched: "Switched to {name}",
      gp_err_upgrade: "Please update and restart host LumiNoxe client",
      gp_err_auth: "Sunshine auth failed; reconnect in host client",
      gp_err_net: "Switch failed; check host connection",
      bg_reconnecting: "Reconnecting stream...",
      bg_resuming: "Resuming stream...",
      bg_timeout_title: "Backgrounded Over 10 Minutes",
      bg_timeout_sub: "Disconnected to save battery and data. Your PC session is still running — tap below to resume.",
      bg_failed_title: "Connection Interrupted",
      bg_failed_sub: "Auto-reconnect did not succeed. Check your network and host status, then retry.",
      bg_reconnect_btn: "Reconnect",
      bg_back_btn: "Back to Apps",
      afk_btn: "AFK Saver",
      afk_idle: "Auto AFK",
      afk_off: "Off",
      afk_min: "{m} min",
      afk_pill_idle: "AFK Saver · {kbps} Kbps · Touch to resume",
      afk_pill_manual: "AFK Locked · {kbps} Kbps · Tap to resume",
      afk_on_toast: "AFK Saver enabled ({kbps} Kbps)",
      afk_off_toast: "Normal bitrate restored ({kbps} Kbps)",
      afk_ball_sub_on: "Locked at {kbps} Kbps · Tap to restore",
      afk_ball_sub_off: "Drop to 500 Kbps to save upload & avoid QoS",
      sb_afk: "AFK Mode",
      sb_fill_fill: "Fit: Full Fill",
      sb_fill_cover: "Fit: Crop Cover",
      sb_fill_contain: "Fit: Original",
      sb_mode: "Stream Mode",
      afk_menu_title: "AFK Power Saver",
      afk_bg_label: "Background Saver",
      afk_hint: "Lowers bitrate after 15s in background or idle timeout; restores immediately on return.",
      mode_menu_title: "Stream Mode",
      mode_safe: "Safe Mode",
      mode_safe_sub: "WSS 443 Stealth · 5 Mbps / 60 fps · Stable, anti-QoS",
      mode_fps: "FPS Mode",
      mode_fps_sub: "WebRTC · Auto P2P",
      mode_switching: "Switching to {mode}...",
      mode_already: "Already in {mode}",
      mode_hint: "Switching transport reconnects seamlessly (~2s) without closing your game.",
    },
    ja: {
      sb_vkeys: "仮想キー",
      sb_lock: "マウス固定",
      sb_gameMode: "ゲームモード",
      gm_on_toast: "🎮 ゲームモードON：ローカル・リモート双方のIMEを無効化し生キーボード入力に切替",
      gm_off_toast: "🎮 ゲームモードOFF：通常IMEに復帰しました",
      sb_hideCursor: "カーソル非表示",
      sb_kbd: "仮想キーボード",
      sb_fs: "全画面",
      sb_stats: "性能表示",
      sb_exit: "終了",
      sb_mouseMode: "マウス操作",
      sb_touchMode: "タッチ操作",
      sb_opt_relative: "相対",
      sb_opt_follow: "追従",
      sb_opt_localCursor: "ローカルカーソル",
      sb_opt_pointAndDrag: "タップ＆ドラッグ",
      sb_opt_touch: "直接タッチ",
      title: "仮想キー設定",
      on: "オン",
      off: "オフ",
      showOverlay: "仮想キー",
      showBall: "パッド球",
      editMode: "レイアウト編集",
      doneEdit: "保存して終了",
      imeBtn: "スマホ入力",
      p_pad: "ゲームパッド",
      p_fps: "アクション",
      p_gacha: "スマホ補助",
      p_desk: "デスクトップ",
      addBtn: "+ ボタン",
      addStick: "+ スティック",
      snap: "吸着",
      reset: "初期化",
      exportBtn: "書出",
      importBtn: "読込",
      opacity: "透明度",
      size: "サイズ",
      shape: "形",
      sh_circle: "丸",
      sh_pill: "カプセル",
      sh_square: "角丸",
      pressMode: "動作",
      pm_hold: "長押し",
      pm_toggle: "トグル固定",
      label: "キー名",
      cat: "種類",
      cat_key: "キーボード",
      cat_pad: "ゲームパッド",
      cat_mouse: "マウス・ホイール",
      cat_combo: "組み合わせキー",
      action: "割り当て",
      comboHint: "下のキーをタップして組み合わせ（最大 3 個）：",
      comboEmpty: "未選択",
      comboClear: "クリア",
      dupBtn: "複製",
      delBtn: "削除",
      save: "適用",
      copyBtn: "コピー",
      copied: "コピー済",
      applyImport: "読み込んで適用",
      exportTitle: "レイアウト書出",
      importTitle: "レイアウト読込",
      importPlaceholder: "書き出した設定をここに貼り付け...",
      importBad: "形式が無効です",
      stickKind: "スティック種類",
      sk_lstick: "左スティック",
      sk_rstick: "右スティック",
      sk_wasd: "移動キー W/A/S/D",
      sk_arrows: "方向キー ↑↓←→",
      tag_ls: "左",
      tag_rs: "右",
      tag_wasd: "WASD",
      tag_arrows: "方向",
      vk_title: "104 キー仮想キーボード",
      vk_full: "フル 104",
      vk_compact: "メインのみ",
      vk_dockTop: "上固定",
      vk_dockBot: "下固定",
      vk_close: "閉じる",
      m_left: "左クリック",
      m_right: "右クリック",
      m_middle: "中クリック",
      m_wup: "上スクロール",
      m_wdown: "下スクロール",
      k_space: "スペース",
      k_shift: "シフト (Shift)",
      k_ctrl: "コントロール (Ctrl)",
      k_alt: "オルト (Alt)",
      k_esc: "エスケープ (Esc)",
      k_tab: "タブ (Tab)",
      k_enter: "決定 (Enter)",
      k_bksp: "後退 (BS)",
      k_win: "ウィンドウキー",
      k_del: "削除 (Del)",
      p_back: "戻る",
      p_start: "開始",
      p_l3: "左押込 (L3)",
      p_r3: "右押込 (R3)",
      p_guide: "ホーム",
      p_du: "十字 ↑",
      p_dd: "十字 ↓",
      p_dl: "十字 ←",
      p_dr: "十字 →",
      lbl_lmb: "左",
      lbl_rmb: "右",
      lbl_jump: "跳躍",
      lbl_sprint: "疾走",
      lbl_crouch: "屈む",
      lbl_esc: "終了",
      lbl_tab: "一覧",
      lbl_map: "地図",
      lbl_alt: "指針",
      lbl_atk: "攻撃",
      lbl_dodge: "回避",
      lbl_wup: "上",
      lbl_wdown: "下",
      lbl_win: "開始",
      lbl_switch: "切替",
      lbl_copy: "複写",
      lbl_paste: "貼付",
      lbl_enter: "決定",
      lbl_back: "表示",
      lbl_start: "メニュー",
      lbl_share: "共有",
      lbl_options: "設定",
      gp_title: "コントローラー切替",
      gp_xbox: "Xbox One",
      gp_xbox_sub: "下 A・右 B・左 X・上 Y",
      gp_ps4: "PS4",
      gp_ps4_sub: "下 ✕・右 ○・左 □・上 △",
      gp_ns: "NS",
      gp_ns_sub: "右 A・下 B・上 X・左 Y",
      gp_syncing: "Sunshine と同期中...",
      gp_switching: "切替中...",
      gp_switched: "{name} に切替えました",
      gp_err_upgrade: "PC側 LumiNoxe クライアントを更新・再起動してください",
      gp_err_auth: "Sunshine 認証失敗（PC側で再接続してください）",
      gp_err_net: "切替に失敗しました（PCの接続を確認）",
      bg_reconnecting: "ストリームを再接続中...",
      bg_resuming: "映像を復帰しています...",
      bg_timeout_title: "バックグラウンド経過が10分を超えました",
      bg_timeout_sub: "省電力のため接続を終了しました。PC側のゲームは動作中のため、いつでも再開できます。",
      bg_failed_title: "接続が中断されました",
      bg_failed_sub: "自動再接続に失敗しました。通信状況とPCの状態を確認して再試行してください。",
      bg_reconnect_btn: "再接続",
      bg_back_btn: "アプリ一覧へ",
      afk_btn: "省エネ待機",
      afk_idle: "自動待機",
      afk_off: "オフ",
      afk_min: "{m} 分",
      afk_pill_idle: "省エネ待機中 · {kbps} Kbps · 操作で復帰",
      afk_pill_manual: "待機ロック中 · {kbps} Kbps · タップで復帰",
      afk_on_toast: "省エネ待機をオンにしました ({kbps} Kbps)",
      afk_off_toast: "通常ビットレートに戻しました ({kbps} Kbps)",
      afk_ball_sub_on: "{kbps} Kbps に制限中 · タップで復帰",
      afk_ball_sub_off: "500 Kbps へ下げて通信量を大幅節約",
      sb_afk: "待機モード",
      sb_fill_fill: "表示：全画面",
      sb_fill_cover: "表示：切抜き拡大",
      sb_fill_contain: "表示：元の比率",
      sb_mode: "モード切替",
      afk_menu_title: "省エネ待機モード",
      afk_bg_label: "背面自動省エネ",
      afk_hint: "15秒以上の背面移行または無操作で自動省エネ。操作すると即復帰します。",
      mode_menu_title: "通信モード切替",
      mode_safe: "安全モード",
      mode_safe_sub: "WSS 443 偽装 · 8 Mbps / 60 fps · 安定・帯域制限回避",
      mode_fps: "フレームモード",
      mode_fps_sub: "WebRTC · 自動 P2P",
      mode_switching: "{mode} に切替中...",
      mode_already: "すでに {mode} です",
      mode_hint: "切替時はゲームを終了せず約2秒でシームレス再接続します。",
    },
  };
  const T = I18N[LANG] || I18N.en;

  // ==================== 3. Fully Localized Key / Gamepad / Mouse Catalogs ====================
  const PAD_OPTIONS = [
    ["pad:0", "A", "#22c55e"],
    ["pad:1", "B", "#ef4444"],
    ["pad:2", "X", "#3b82f6"],
    ["pad:3", "Y", "#eab308"],
    ["pad:4", "LB", ""],
    ["pad:5", "RB", ""],
    ["pad:6", "LT", ""],
    ["pad:7", "RT", ""],
    ["pad:8", T.p_back, ""],
    ["pad:9", T.p_start, ""],
    ["pad:10", T.p_l3, ""],
    ["pad:11", T.p_r3, ""],
    ["pad:12", T.p_du, ""],
    ["pad:13", T.p_dd, ""],
    ["pad:14", T.p_dl, ""],
    ["pad:15", T.p_dr, ""],
    ["pad:16", T.p_guide, ""],
  ];

  const MOUSE_OPTIONS = [
    ["mouse:left", T.m_left],
    ["mouse:right", T.m_right],
    ["mouse:middle", T.m_middle],
    ["wheel:up", T.m_wup],
    ["wheel:down", T.m_wdown],
  ];

  const KEY_OPTIONS = [
    ["key:Space", T.k_space], ["key:ShiftLeft", T.k_shift], ["key:ControlLeft", T.k_ctrl],
    ["key:AltLeft", T.k_alt], ["key:Escape", T.k_esc], ["key:Tab", T.k_tab],
    ["key:Enter", T.k_enter], ["key:Backspace", T.k_bksp], ["key:MetaLeft", T.k_win],
    ["key:Delete", T.k_del],
    ["key:ArrowUp", "↑"], ["key:ArrowDown", "↓"], ["key:ArrowLeft", "←"], ["key:ArrowRight", "→"],
    ...Array.from("ABCDEFGHIJKLMNOPQRSTUVWXYZ").map((c) => [`key:Key${c}`, c]),
    ...Array.from("1234567890").map((d) => [`key:Digit${d}`, d]),
    ...Array.from({ length: 12 }, (_, i) => [`key:F${i + 1}`, `F${i + 1}`]),
  ];

  const COMBO_PARTS = [
    ["ControlLeft", "Ctrl"], ["ShiftLeft", "Shift"], ["AltLeft", "Alt"], ["MetaLeft", "Win"],
    ["Tab", "Tab"], ["Escape", "Esc"], ["Enter", "Enter"], ["Space", "Space"], ["Delete", "Del"],
    ["KeyC", "C"], ["KeyV", "V"], ["KeyX", "X"], ["KeyZ", "Z"], ["KeyA", "A"], ["KeyD", "D"],
    ["KeyS", "S"], ["KeyW", "W"], ["KeyF", "F"], ["F4", "F4"], ["F11", "F11"],
  ];

  // ==================== 4. Compact & Localized Mobile Presets ====================
  function makePreset(name) {
    if (name === "pad") {
      return {
        preset: "pad",
        opacity: 0.72,
        sticks: [
          { id: "st_l", kind: "lstick", x: 14, y: 73, size: 96 },
          { id: "st_r", kind: "rstick", x: 75, y: 74, size: 88 },
        ],
        buttons: [
          { id: "p_lt", label: "LT", action: "pad:6", x: 9, y: 18, size: 34, shape: "pill", toggle: false },
          { id: "p_lb", label: "LB", action: "pad:4", x: 9, y: 31, size: 34, shape: "pill", toggle: false },
          { id: "p_rt", label: "RT", action: "pad:7", x: 91, y: 18, size: 34, shape: "pill", toggle: false },
          { id: "p_rb", label: "RB", action: "pad:5", x: 91, y: 31, size: 34, shape: "pill", toggle: false },
          { id: "p_y", label: "Y", action: "pad:3", x: 88, y: 50, size: 38, shape: "circle", color: "#eab308" },
          { id: "p_x", label: "X", action: "pad:2", x: 82, y: 62, size: 38, shape: "circle", color: "#3b82f6" },
          { id: "p_b", label: "B", action: "pad:1", x: 94, y: 62, size: 38, shape: "circle", color: "#ef4444" },
          { id: "p_a", label: "A", action: "pad:0", x: 88, y: 74, size: 38, shape: "circle", color: "#22c55e" },
          { id: "p_du", label: "↑", action: "pad:12", x: 29, y: 57, size: 32, shape: "square" },
          { id: "p_dd", label: "↓", action: "pad:13", x: 29, y: 78, size: 32, shape: "square" },
          { id: "p_dl", label: "←", action: "pad:14", x: 23, y: 67, size: 32, shape: "square" },
          { id: "p_dr", label: "→", action: "pad:15", x: 35, y: 67, size: 32, shape: "square" },
          { id: "p_bk", label: T.lbl_back, action: "pad:8", x: 43, y: 90, size: 32, shape: "pill" },
          { id: "p_st", label: T.lbl_start, action: "pad:9", x: 57, y: 90, size: 32, shape: "pill" },
        ],
      };
    }
    if (name === "gacha") {
      return {
        preset: "gacha",
        opacity: 0.65,
        sticks: [{ id: "st_w", kind: "wasd", x: 13, y: 74, size: 96 }],
        buttons: [
          { id: "g1", label: "Esc", action: "key:Escape", x: 10, y: 14, size: 32, shape: "pill" },
          { id: "g2", label: T.lbl_map, action: "key:KeyM", x: 24, y: 14, size: 32, shape: "pill" },
          { id: "g3", label: "Alt", action: "key:AltLeft", x: 38, y: 14, size: 32, shape: "pill" },
          { id: "g4", label: T.lbl_atk, action: "mouse:left", x: 82, y: 74, size: 48, shape: "circle" },
          { id: "g5", label: T.lbl_dodge, action: "mouse:right", x: 93, y: 56, size: 42, shape: "circle" },
          { id: "g6", label: "E", action: "key:KeyE", x: 74, y: 58, size: 40, shape: "circle" },
          { id: "g7", label: "Q", action: "key:KeyQ", x: 71, y: 83, size: 40, shape: "circle" },
          { id: "g8", label: T.lbl_jump, action: "key:Space", x: 92, y: 84, size: 40, shape: "circle" },
          { id: "g9", label: "F", action: "key:KeyF", x: 63, y: 62, size: 38, shape: "circle" },
          { id: "g10", label: "1", action: "key:Digit1", x: 93, y: 18, size: 32, shape: "square" },
          { id: "g11", label: "2", action: "key:Digit2", x: 93, y: 29, size: 32, shape: "square" },
          { id: "g12", label: "3", action: "key:Digit3", x: 93, y: 40, size: 32, shape: "square" },
        ],
      };
    }
    if (name === "desk") {
      return {
        preset: "desk",
        opacity: 0.72,
        sticks: [],
        buttons: [
          { id: "d1", label: T.lbl_lmb, action: "mouse:left", x: 82, y: 78, size: 46, shape: "circle" },
          { id: "d2", label: T.lbl_rmb, action: "mouse:right", x: 93, y: 64, size: 42, shape: "circle" },
          { id: "d3", label: T.lbl_wup, action: "wheel:up", x: 93, y: 38, size: 36, shape: "square" },
          { id: "d4", label: T.lbl_wdown, action: "wheel:down", x: 93, y: 50, size: 36, shape: "square" },
          { id: "d5", label: "Esc", action: "key:Escape", x: 10, y: 14, size: 34, shape: "pill" },
          { id: "d6", label: "Win", action: "key:MetaLeft", x: 10, y: 86, size: 34, shape: "pill" },
          { id: "d7", label: T.lbl_switch, action: "combo:AltLeft+Tab", x: 24, y: 86, size: 34, shape: "pill" },
          { id: "d8", label: T.lbl_copy, action: "combo:ControlLeft+KeyC", x: 56, y: 86, size: 34, shape: "pill" },
          { id: "d9", label: T.lbl_paste, action: "combo:ControlLeft+KeyV", x: 69, y: 86, size: 34, shape: "pill" },
          { id: "d10", label: T.lbl_enter, action: "key:Enter", x: 82, y: 60, size: 38, shape: "circle" },
        ],
      };
    }
    // default: fps / action
    return {
      preset: "fps",
      opacity: 0.68,
      sticks: [{ id: "st_w", kind: "wasd", x: 13, y: 73, size: 96 }],
      buttons: [
        { id: "f1", label: T.lbl_lmb, action: "mouse:left", x: 82, y: 74, size: 48, shape: "circle" },
        { id: "f2", label: T.lbl_rmb, action: "mouse:right", x: 93, y: 56, size: 42, shape: "circle" },
        { id: "f3", label: T.lbl_jump, action: "key:Space", x: 92, y: 84, size: 42, shape: "circle" },
        { id: "f4", label: T.lbl_sprint, action: "key:ShiftLeft", x: 27, y: 85, size: 34, shape: "pill" },
        { id: "f5", label: "E", action: "key:KeyE", x: 74, y: 55, size: 38, shape: "circle" },
        { id: "f6", label: "F", action: "key:KeyF", x: 83, y: 43, size: 38, shape: "circle" },
        { id: "f7", label: "R", action: "key:KeyR", x: 71, y: 83, size: 38, shape: "circle" },
        { id: "f8", label: T.lbl_crouch, action: "key:ControlLeft", x: 60, y: 83, size: 34, shape: "pill" },
        { id: "f9", label: "Esc", action: "key:Escape", x: 10, y: 14, size: 32, shape: "pill" },
        { id: "f10", label: "Tab", action: "key:Tab", x: 24, y: 14, size: 32, shape: "pill" },
      ],
    };
  }

  function sanitizeLayout(layout) {
    if (!layout || !Array.isArray(layout.buttons)) return makePreset("fps");
    if (!Array.isArray(layout.sticks)) layout.sticks = [];
    for (const b of layout.buttons) {
      b.toggle = false;
    }
    return layout;
  }

  function loadState() {
    const isTouch = (navigator.maxTouchPoints > 0) || window.matchMedia("(pointer: coarse)").matches;
    try {
      const raw = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
      if (raw && raw.layout && Array.isArray(raw.layout.buttons)) {
        raw.layout = sanitizeLayout(raw.layout);
        if (typeof raw.vkFull !== "boolean") raw.vkFull = true;
        if (typeof raw.vkOpacity !== "number") raw.vkOpacity = 0.92;
        if (!raw.vkDock) raw.vkDock = "bottom";
        if (typeof raw.afkIdleSec !== "number") raw.afkIdleSec = 120;
        if (typeof raw.afkBgSaver !== "boolean") raw.afkBgSaver = true;
        if (typeof raw.hideLocalCursor !== "boolean") raw.hideLocalCursor = true;
        if (typeof raw.gameMode !== "boolean") raw.gameMode = false;
        return raw;
      }
      // Migrate preferences from v3 while refreshing fps/gacha/desk presets to remove any stale toggle locks
      const old = JSON.parse(localStorage.getItem(LEGACY_STORAGE_KEY) || "null");
      if (old && old.layout && Array.isArray(old.layout.buttons)) {
        const p = old.layout.preset || "fps";
        const nextLayout = p === "pad" ? sanitizeLayout(old.layout) : makePreset(p);
        return {
          visible: typeof old.visible === "boolean" ? old.visible : isTouch,
          showBall: typeof old.showBall === "boolean" ? old.showBall : isTouch,
          snapGrid: typeof old.snapGrid === "boolean" ? old.snapGrid : true,
          ball: old.ball && typeof old.ball.x === "number" ? old.ball : { x: 94, y: 12 },
          vkFull: typeof old.vkFull === "boolean" ? old.vkFull : true,
          vkOpacity: typeof old.vkOpacity === "number" ? old.vkOpacity : 0.92,
          vkDock: old.vkDock || "bottom",
          gamepadType: old.gamepadType || "xbox",
          layout: nextLayout,
        };
      }
    } catch (_e) {}
    return {
      visible: isTouch,
      showBall: isTouch,
      snapGrid: true,
      ball: { x: 94, y: 12 },
      vkFull: true,
      vkOpacity: 0.92,
      hideLocalCursor: true,
      gameMode: false,
      vkDock: "bottom",
      gamepadType: "xbox",
      afkIdleSec: 120,
      afkBgSaver: true,
      layout: makePreset("pad"),
    };
  }

  function normalizeGamepadMode(raw) {
    const s = String(raw || "").toLowerCase();
    if (s === "ps4" || s === "ds4" || s === "ds5") return "ps4";
    if (s === "ns" || s === "switch") return "ns";
    return "xbox";
  }

  const state = loadState();
  state.gamepadType = normalizeGamepadMode(state.gamepadType);
  let editMode = false;
  let menuOpen = false;
  let gpPopOpen = false;
  let gpBusy = false;
  let gpRequest = 0;
  let vkbdOpen = false;
  let selectedId = null;

  function hasGamepadControls() {
    if (!state.layout) return false;
    if (state.layout.preset === "pad") return true;
    return (
      state.layout.buttons.some((b) => String(b.action || "").startsWith("pad:")) ||
      state.layout.sticks.some((s) => s.kind === "lstick" || s.kind === "rstick")
    );
  }

  function applyGamepadSkin(gp) {
    const mode = normalizeGamepadMode(gp);
    if (!state.layout || !Array.isArray(state.layout.buttons)) return;
    // Physical diamond positions: p_a = Bottom, p_b = Right, p_x = Left, p_y = Top
    // Xbox One & PS4: Bottom=A/✕ (pad:0), Right=B/○ (pad:1), Left=X/□ (pad:2), Top=Y/△ (pad:3)
    // NS (Switch):    Right=A (pad:0), Bottom=B (pad:1), Top=X (pad:2), Left=Y (pad:3)
    let skin;
    if (mode === "ps4") {
      skin = {
        p_a: { label: "✕", color: "#60a5fa", action: "pad:0" },
        p_b: { label: "○", color: "#f87171", action: "pad:1" },
        p_x: { label: "□", color: "#f472b6", action: "pad:2" },
        p_y: { label: "△", color: "#4ade80", action: "pad:3" },
        p_lb: { label: "L1" },
        p_rb: { label: "R1" },
        p_lt: { label: "L2" },
        p_rt: { label: "R2" },
        p_bk: { label: T.lbl_share },
        p_st: { label: T.lbl_options },
      };
    } else if (mode === "ns") {
      skin = {
        p_a: { label: "B", color: "#eab308", action: "pad:1" },
        p_b: { label: "A", color: "#ef4444", action: "pad:0" },
        p_x: { label: "Y", color: "#22c55e", action: "pad:3" },
        p_y: { label: "X", color: "#3b82f6", action: "pad:2" },
        p_lb: { label: "L" },
        p_rb: { label: "R" },
        p_lt: { label: "ZL" },
        p_rt: { label: "ZR" },
        p_bk: { label: "-" },
        p_st: { label: "+" },
      };
    } else {
      skin = {
        p_a: { label: "A", color: "#22c55e", action: "pad:0" },
        p_b: { label: "B", color: "#ef4444", action: "pad:1" },
        p_x: { label: "X", color: "#3b82f6", action: "pad:2" },
        p_y: { label: "Y", color: "#eab308", action: "pad:3" },
        p_lb: { label: "LB" },
        p_rb: { label: "RB" },
        p_lt: { label: "LT" },
        p_rt: { label: "RT" },
        p_bk: { label: T.lbl_back },
        p_st: { label: T.lbl_start },
      };
    }
    for (const btn of state.layout.buttons) {
      const patch = skin[btn.id];
      if (patch && !btn.customBinding) {
        btn.label = patch.label;
        if (patch.color !== undefined) btn.color = patch.color;
        if (patch.action !== undefined) btn.action = patch.action;
      }
    }
  }

  function saveState() {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(state)); } catch (_e) {}
  }

  function exitPointerLockSafe() {
    try {
      if (document.pointerLockElement && document.exitPointerLock) {
        document.exitPointerLock();
      }
    } catch (_e) {}
  }

  // ==================== 5. Input Dispatch Engine (Key / Mouse / Wheel / Virtual Gamepad) ====================
  const activeKeyCounts = new Map();
  const activeMouseCounts = new Map();
  const activePadCounts = new Map();
  const activeWheelTimers = new Map();
  const activeCombos = new Map();
  const activeResetters = new Set();

  // Track last stream pointer/touch coordinate outside overlay UI for accurate mouse clicks in all mouseModes
  let lastStreamPt = null;
  function isOverlayUiTarget(target) {
    if (!target || typeof target.closest !== "function") return false;
    return Boolean(target.closest("#lp-tc-layer, #lp-tc-ball, #lp-gp-pop, #lp-gp-backdrop, #lp-tc-menu, #lp-tc-backdrop, #lp-tc-editbar, #lp-tc-drawer, #lp-vkbd, #lp-bg-card, #lp-confirm-backdrop, #lp-confirm, #sidebar-root, #lp-sidebar-handle, #lp-stream-gate-overlay, #lp-kicked-overlay"));
  }
  function recordStreamPoint(x, y) {
    if (Number.isFinite(x) && Number.isFinite(y)) lastStreamPt = { x, y };
  }
  document.addEventListener("pointerdown", (e) => {
    if (!isOverlayUiTarget(e.target)) recordStreamPoint(e.clientX, e.clientY);
  }, true);
  document.addEventListener("pointermove", (e) => {
    if (!isOverlayUiTarget(e.target)) recordStreamPoint(e.clientX, e.clientY);
  }, true);
  document.addEventListener("touchstart", (e) => {
    if (!isOverlayUiTarget(e.target) && e.touches && e.touches[0]) {
      recordStreamPoint(e.touches[0].clientX, e.touches[0].clientY);
    }
  }, { capture: true, passive: true });

  function getMouseEventPoint() {
    if (lastStreamPt) return lastStreamPt;
    const vid = document.querySelector("video, canvas");
    if (vid) {
      const r = vid.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) {
        return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
      }
    }
    return { x: window.innerWidth / 2, y: window.innerHeight / 2 };
  }

  function keyNameFromCode(code) {
    if (code.startsWith("Key")) return code.slice(3).toLowerCase();
    if (code.startsWith("Digit")) return code.slice(5);
    if (code.startsWith("Numpad") && code.length === 7) return code.slice(6);
    const map = {
      Space: " ", Escape: "Escape", Tab: "Tab", Enter: "Enter", NumpadEnter: "Enter",
      Backspace: "Backspace", Delete: "Delete", Insert: "Insert",
      Home: "Home", End: "End", PageUp: "PageUp", PageDown: "PageDown",
      PrintScreen: "PrintScreen", ScrollLock: "ScrollLock", Pause: "Pause",
      CapsLock: "CapsLock", NumLock: "NumLock", ContextMenu: "ContextMenu",
      ShiftLeft: "Shift", ShiftRight: "Shift",
      ControlLeft: "Control", ControlRight: "Control",
      AltLeft: "Alt", AltRight: "Alt",
      MetaLeft: "Meta", MetaRight: "Meta",
      ArrowUp: "ArrowUp", ArrowDown: "ArrowDown", ArrowLeft: "ArrowLeft", ArrowRight: "ArrowRight",
      Backquote: "`", Minus: "-", Equal: "=", BracketLeft: "[", BracketRight: "]",
      Backslash: "\\", Semicolon: ";", Quote: "'", Comma: ",", Period: ".", Slash: "/",
      NumpadDivide: "/", NumpadMultiply: "*", NumpadSubtract: "-", NumpadAdd: "+", NumpadDecimal: ".",
    };
    return map[code] || code;
  }

  function currentModifiers() {
    return {
      shiftKey: (activeKeyCounts.get("ShiftLeft") || 0) > 0 || (activeKeyCounts.get("ShiftRight") || 0) > 0,
      ctrlKey: (activeKeyCounts.get("ControlLeft") || 0) > 0 || (activeKeyCounts.get("ControlRight") || 0) > 0,
      altKey: (activeKeyCounts.get("AltLeft") || 0) > 0 || (activeKeyCounts.get("AltRight") || 0) > 0,
      metaKey: (activeKeyCounts.get("MetaLeft") || 0) > 0 || (activeKeyCounts.get("MetaRight") || 0) > 0,
    };
  }

  function pressKey(code) {
    const cnt = activeKeyCounts.get(code) || 0;
    activeKeyCounts.set(code, cnt + 1);
    if (cnt === 0) {
      document.dispatchEvent(new KeyboardEvent("keydown", Object.assign({
        code,
        key: keyNameFromCode(code),
        bubbles: true,
        cancelable: true,
      }, currentModifiers())));
    }
  }

  function releaseKey(code) {
    const cnt = activeKeyCounts.get(code) || 0;
    if (cnt <= 1) {
      activeKeyCounts.delete(code);
      if (cnt === 1) {
        document.dispatchEvent(new KeyboardEvent("keyup", Object.assign({
          code,
          key: keyNameFromCode(code),
          bubbles: true,
          cancelable: true,
        }, currentModifiers())));
      }
    } else {
      activeKeyCounts.set(code, cnt - 1);
    }
  }

  function mouseBtnNum(kind) {
    return kind === "right" ? 2 : (kind === "middle" ? 1 : 0);
  }

  function mouseButtonsMask(b) {
    return b === 0 ? 1 : (b === 2 ? 2 : 4);
  }

  function pressMouse(kind) {
    const b = mouseBtnNum(kind);
    const cnt = activeMouseCounts.get(b) || 0;
    activeMouseCounts.set(b, cnt + 1);
    if (cnt === 0) {
      const pt = getMouseEventPoint();
      document.dispatchEvent(new MouseEvent("mousedown", {
        button: b,
        buttons: mouseButtonsMask(b),
        clientX: pt.x,
        clientY: pt.y,
        bubbles: true,
        cancelable: true,
      }));
    }
  }

  function releaseMouse(kind) {
    const b = mouseBtnNum(kind);
    const cnt = activeMouseCounts.get(b) || 0;
    if (cnt <= 1) {
      activeMouseCounts.delete(b);
      if (cnt === 1) {
        const pt = getMouseEventPoint();
        document.dispatchEvent(new MouseEvent("mouseup", {
          button: b,
          buttons: 0,
          clientX: pt.x,
          clientY: pt.y,
          bubbles: true,
          cancelable: true,
        }));
      }
    } else {
      activeMouseCounts.set(b, cnt - 1);
    }
  }

  function mapLogicalPadToStreamSlot(idx) {
    // moonlight-web's stream.js maps W3C indices [0,1,2,3] via Es=["b","a","y","x"]
    // (inverted AB & XY by default unless mlSettings.controllerConfig sets invertAB/invertXY).
    // Translate our logical pad:0(A/Cross), pad:1(B/Circle), pad:2(X/Square), pad:3(Y/Triangle)
    // so the exact right Moonlight button flag (0x1000=A, 0x2000=B, 0x4000=X, 0x8000=Y) is sent!
    if (idx < 0 || idx > 3) return idx;
    let invAB = false;
    let invXY = false;
    try {
      const ml = JSON.parse(localStorage.getItem("mlSettings") || "null");
      if (ml && ml.controllerConfig) {
        invAB = Boolean(ml.controllerConfig.invertAB);
        invXY = Boolean(ml.controllerConfig.invertXY);
      }
    } catch (_e) {}
    if (idx === 0) return invAB ? 0 : 1; // logical A / Cross (0x1000)
    if (idx === 1) return invAB ? 1 : 0; // logical B / Circle (0x2000)
    if (idx === 2) return invXY ? 2 : 3; // logical X / Square (0x4000)
    if (idx === 3) return invXY ? 3 : 2; // logical Y / Triangle (0x8000)
    return idx;
  }

  function pressPad(idx) {
    ensureVirtualGamepadConnected();
    const slot = mapLogicalPadToStreamSlot(idx);
    const cnt = activePadCounts.get(slot) || 0;
    activePadCounts.set(slot, cnt + 1);
    if (slot >= 0 && slot < vgpButtons.length) {
      vgpButtons[slot] = { pressed: true, touched: true, value: 1 };
    }
  }

  function releasePad(idx) {
    const slot = mapLogicalPadToStreamSlot(idx);
    const cnt = activePadCounts.get(slot) || 0;
    if (cnt <= 1) {
      activePadCounts.delete(slot);
      if (slot >= 0 && slot < vgpButtons.length) {
        vgpButtons[slot] = { pressed: false, touched: false, value: 0 };
      }
    } else {
      activePadCounts.set(slot, cnt - 1);
    }
  }

  function sendWheel(dir) {
    const pt = getMouseEventPoint();
    document.dispatchEvent(new WheelEvent("wheel", {
      deltaY: dir === "up" ? -120 : 120,
      deltaMode: 0,
      clientX: pt.x,
      clientY: pt.y,
      bubbles: true,
      cancelable: true,
    }));
  }

  function startWheelHold(action, dir) {
    stopWheelHold(action);
    sendWheel(dir);
    const tid = setInterval(() => sendWheel(dir), 130);
    activeWheelTimers.set(action, tid);
  }

  function stopWheelHold(action) {
    const tid = activeWheelTimers.get(action);
    if (tid) {
      clearInterval(tid);
      activeWheelTimers.delete(action);
    }
  }

  function pressCombo(action, codes) {
    if (!codes.length) return;
    if (codes.length === 1) {
      pressKey(codes[0]);
      return;
    }
    const prev = activeCombos.get(action);
    if (prev) cancelComboNow(action);
    const rec = { codes, pressed: [], timers: [], wantRelease: false, releasing: false };
    activeCombos.set(action, rec);

    // Stagger modifier -> main key by 25ms so Windows/Sunshine reliably sees modifier held before key
    codes.forEach((c, idx) => {
      if (idx === 0) {
        pressKey(c);
        rec.pressed.push(c);
      } else {
        const t = setTimeout(() => {
          if (activeCombos.get(action) !== rec) return;
          pressKey(c);
          rec.pressed.push(c);
          if (idx === codes.length - 1 && rec.wantRelease && !rec.releasing) {
            finishComboRelease(action, rec, 45);
          }
        }, idx * 25);
        rec.timers.push(t);
      }
    });
  }

  function finishComboRelease(action, rec, initialDelayMs) {
    if (rec.releasing) return;
    rec.releasing = true;
    const rev = rec.pressed.slice().reverse();
    rev.forEach((c, idx) => {
      const delay = initialDelayMs + idx * 25;
      if (delay === 0) {
        releaseKey(c);
        const p = rec.pressed.lastIndexOf(c);
        if (p >= 0) rec.pressed.splice(p, 1);
      } else {
        const t = setTimeout(() => {
          if (activeCombos.get(action) !== rec) return;
          releaseKey(c);
          const p = rec.pressed.lastIndexOf(c);
          if (p >= 0) rec.pressed.splice(p, 1);
          if (idx === rev.length - 1) activeCombos.delete(action);
        }, delay);
        rec.timers.push(t);
      }
    });
    if (rev.length === 0 || (initialDelayMs === 0 && rev.length === 1)) {
      activeCombos.delete(action);
    }
  }

  function releaseCombo(action, codes) {
    if (codes.length <= 1) {
      if (codes[0]) releaseKey(codes[0]);
      return;
    }
    const rec = activeCombos.get(action);
    if (!rec) return;
    rec.wantRelease = true;
    if (rec.pressed.length >= codes.length) {
      finishComboRelease(action, rec, 0);
    }
    // Otherwise let the final key press fire at 25ms and auto-release 45ms later for reliable quick taps
  }

  function cancelComboNow(action) {
    const rec = activeCombos.get(action);
    if (!rec) return;
    for (const t of rec.timers) clearTimeout(t);
    rec.timers = [];
    for (const c of rec.pressed.slice().reverse()) releaseKey(c);
    rec.pressed = [];
    activeCombos.delete(action);
  }

  function triggerActionDown(action) {
    if (!action) return;
    if (action.startsWith("key:")) pressKey(action.slice(4));
    else if (action.startsWith("pad:")) pressPad(Number(action.slice(4)));
    else if (action.startsWith("mouse:")) pressMouse(action.slice(6));
    else if (action.startsWith("wheel:")) startWheelHold(action, action.slice(6));
    else if (action.startsWith("combo:")) pressCombo(action, action.slice(6).split("+").filter(Boolean));
  }

  function triggerActionUp(action) {
    if (!action) return;
    if (action.startsWith("key:")) releaseKey(action.slice(4));
    else if (action.startsWith("pad:")) releasePad(Number(action.slice(4)));
    else if (action.startsWith("mouse:")) releaseMouse(action.slice(6));
    else if (action.startsWith("wheel:")) stopWheelHold(action);
    else if (action.startsWith("combo:")) releaseCombo(action, action.slice(6).split("+").filter(Boolean));
  }

  function releaseAllSynthetic() {
    for (const fn of Array.from(activeResetters)) {
      try { fn(); } catch (_e) {}
    }
    if (typeof releaseAllVkbdKeys === "function") releaseAllVkbdKeys();
    for (const act of Array.from(activeWheelTimers.keys())) stopWheelHold(act);
    for (const act of Array.from(activeCombos.keys())) cancelComboNow(act);
    for (const c of Array.from(activeKeyCounts.keys())) { activeKeyCounts.set(c, 1); releaseKey(c); }
    for (const b of Array.from(activeMouseCounts.keys())) {
      const k = b === 2 ? "right" : (b === 1 ? "middle" : "left");
      activeMouseCounts.set(b, 1); releaseMouse(k);
    }
    for (const slot of Array.from(activePadCounts.keys())) {
      activePadCounts.delete(slot);
      if (slot >= 0 && slot < vgpButtons.length) {
        vgpButtons[slot] = { pressed: false, touched: false, value: 0 };
      }
    }
    vgpAxes[0] = vgpAxes[1] = vgpAxes[2] = vgpAxes[3] = 0;
  }

  window.addEventListener("blur", releaseAllSynthetic);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState !== "visible") releaseAllSynthetic();
  });

  function closeMoonlightSidebar() {
    const sb = document.getElementById("sidebar-root");
    const sbBtn = document.getElementById("sidebar-button");
    if (sb && sbBtn && sb.classList.contains("sidebar-show")) {
      sbBtn.click();
    }
  }

  // ==================== 6. Complete Stream Event Isolation ====================
  function stopEvt(e) {
    e.stopPropagation();
  }

  const ISOLATE_ACTIVE_EVENTS = [
    "keydown", "keyup", "keypress", "paste",
    "click", "dblclick",
    "mousedown", "mouseup", "mousemove", "contextmenu",
    "touchend", "touchcancel",
    "pointerdown", "pointermove", "pointerup", "pointercancel",
  ];
  const ISOLATE_PASSIVE_EVENTS = [
    "touchstart", "touchmove", "wheel",
  ];

  function isolateFromStream(el, passiveScroll = true) {
    for (const ev of ISOLATE_ACTIVE_EVENTS) {
      el.addEventListener(ev, stopEvt);
    }
    for (const ev of ISOLATE_PASSIVE_EVENTS) {
      el.addEventListener(ev, stopEvt, passiveScroll ? { passive: true } : false);
    }
  }

  // ==================== 7. Compact, Clean & 104-Key Keyboard Styles ====================
  const css = document.createElement("style");
  css.textContent = `
    /* Keep moonlight-web modal cleanly above live virtual keys (sidebar shell styles live in plugin_core.js) */
    .modal-background { z-index: 6000 !important; }

    #lp-tc-layer {
      position: fixed; inset: 0; z-index: 100;
      pointer-events: none; user-select: none; -webkit-user-select: none; touch-action: none;
    }
    #lp-tc-layer.lp-editing {
      z-index: 90000;
      background: rgba(10, 18, 34, 0.36);
      background-image: radial-gradient(rgba(148,163,184,0.28) 1px, transparent 1px);
      background-size: 20px 20px;
      pointer-events: auto;
    }
    canvas, video, .lp-tc-btn, #lp-tc-ball {touch-action:none;user-select:none;-webkit-touch-callout:none}
    .lp-tc-btn {
      position: fixed; transform: translate(-50%, -50%);
      border: 1.5px solid rgba(226, 232, 240, 0.56);
      background: rgba(15, 23, 42, 0.56);
      color: #f8fafc;
      font: 700 11px/1.1 -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
      display: flex; align-items: center; justify-content: center; text-align: center;
      pointer-events: auto; touch-action: none; cursor: pointer;
      backdrop-filter: blur(4px); -webkit-backdrop-filter: blur(4px);
      box-shadow: 0 2px 8px rgba(0,0,0,0.36);
      transition: transform 0.05s, background 0.05s;
      padding: 2px 6px; box-sizing: border-box; margin: 0; white-space: nowrap;
    }
    .lp-tc-btn.sh-circle { border-radius: 999px; }
    .lp-tc-btn.sh-pill { border-radius: 999px; width: auto !important; min-width: 44px; padding: 0 10px; }
    .lp-tc-btn.sh-square { border-radius: 8px; }
    .lp-tc-btn.lp-active {
      background: rgba(59, 130, 246, 0.85) !important;
      border-color: #93c5fd !important;
      transform: translate(-50%, -50%) scale(0.92);
    }
    .lp-tc-btn.lp-edit-item, .lp-tc-joy.lp-edit-item { border: 2px dashed #60a5fa !important; cursor: move; }
    .lp-tc-selected { box-shadow: 0 0 0 3px #38bdf8, 0 4px 16px rgba(56,189,248,0.5) !important; }
    .lp-tc-joy {
      position: fixed; transform: translate(-50%, -50%);
      border-radius: 999px;
      border: 2px solid rgba(226, 232, 240, 0.45);
      background: radial-gradient(circle, rgba(30,41,59,0.45), rgba(15,23,42,0.28));
      pointer-events: auto; touch-action: none;
      backdrop-filter: blur(3px); -webkit-backdrop-filter: blur(3px);
    }
    .lp-tc-joy-tag {
      position: absolute; bottom: 5px; left: 50%; transform: translateX(-50%);
      font: 700 9px/1 -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
      color: rgba(226,232,240,0.68); pointer-events: none; white-space: nowrap;
    }
    .lp-tc-knob {
      position: absolute; left: 50%; top: 50%; transform: translate(-50%, -50%);
      width: 42%; height: 42%; border-radius: 999px;
      background: rgba(96, 165, 250, 0.82);
      border: 2px solid rgba(255,255,255,0.85);
      box-shadow: 0 2px 8px rgba(0,0,0,0.45);
      pointer-events: none;
    }
    #lp-tc-ball {
      position: fixed; z-index: 150; transform: translate(-50%, -50%);
      width: 36px; height: 36px; border-radius: 999px;
      background: rgba(15, 23, 42, 0.72);
      border: 1.5px solid rgba(96, 165, 250, 0.78);
      color: #e2e8f0; font-size: 16px;
      display: flex; align-items: center; justify-content: center;
      pointer-events: auto; touch-action: none; cursor: pointer;
      box-shadow: 0 2px 10px rgba(0,0,0,0.42);
      opacity: 0.76; transition: opacity 0.15s, border-color 0.15s, background 0.15s;
    }
    #lp-tc-ball.gp-xbox { border-color: #22c55e; }
    #lp-tc-ball.gp-ps4  { border-color: #3b82f6; }
    #lp-tc-ball.gp-ns   { border-color: #ef4444; }
    @media (hover: hover) {
      #lp-tc-ball:hover { opacity: 1; background: rgba(37, 99, 235, 0.92); }
    }
    #lp-tc-ball.lp-open { opacity: 1; background: rgba(37, 99, 235, 0.92); z-index: 95960; }

    #lp-gp-backdrop {
      position: fixed; inset: 0; z-index: 95800;
      background: transparent;
      display: none; pointer-events: auto;
    }
    #lp-gp-backdrop.open { display: block; }

    #lp-gp-pop {
      position: fixed; z-index: 95950;
      width: 224px;
      background: rgba(13, 21, 38, 0.97);
      border: 1px solid #3b5278;
      border-radius: 12px;
      padding: 9px 10px;
      color: #f1f5f9;
      font: 500 12px/1.35 -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
      box-shadow: 0 14px 36px rgba(0, 0, 0, 0.65);
      backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px);
      display: none; pointer-events: auto; box-sizing: border-box;
    }
    #lp-gp-pop.open { display: block; }
    #lp-gp-pop .gp-hdr {
      display: flex; align-items: center; justify-content: space-between;
      font-size: 12px; font-weight: 700; color: #e2e8f0; margin-bottom: 7px;
    }
    #lp-gp-pop .gp-hdr button {
      background: #1e293b; color: #cbd5e1; border: 1px solid #334155; border-radius: 6px;
      padding: 2px 7px; margin: 0; font-size: 11px; cursor: pointer; box-shadow: none; transform: none;
    }
    #lp-gp-pop .gp-list { display: flex; flex-direction: column; gap: 6px; }
    #lp-gp-pop .gp-item {
      display: flex; align-items: center; justify-content: space-between; gap: 8px;
      width: 100%; text-align: left;
      background: #16233a; color: #f8fafc; border: 1px solid #2c4368; border-radius: 9px;
      padding: 7px 9px; margin: 0; cursor: pointer; box-shadow: none; transform: none;
      touch-action: manipulation; box-sizing: border-box;
    }
    #lp-gp-pop .gp-item:hover { background: #1e3150; border-color: #60a5fa; transform: none; box-shadow: none; }
    #lp-gp-pop .gp-item.active { background: rgba(37, 99, 235, 0.25); border-color: #60a5fa; }
    #lp-gp-pop .gp-item.active.t-xbox { background: rgba(22, 163, 74, 0.22); border-color: #22c55e; }
    #lp-gp-pop .gp-item.active.t-ps4  { background: rgba(37, 99, 235, 0.25); border-color: #3b82f6; }
    #lp-gp-pop .gp-item.active.t-ns   { background: rgba(239, 68, 68, 0.22); border-color: #ef4444; }
    #lp-gp-pop .gp-item:disabled { opacity: 0.6; cursor: wait; }
    #lp-gp-pop .gp-name { font-size: 12px; font-weight: 700; display: block; line-height: 1.25; }
    #lp-gp-pop .gp-sub  { font-size: 10px; color: #94a3b8; display: block; margin-top: 1px; }
    #lp-gp-pop .gp-chk  { font-size: 13px; font-weight: 700; color: #4ade80; flex-shrink: 0; }
    #lp-gp-pop .gp-msg  { font-size: 11px; color: #93c5fd; margin-top: 6px; min-height: 14px; line-height: 1.3; }
    #lp-gp-pop .gp-msg.err { color: #f87171; }

    #lp-tc-toast {
      position: fixed; z-index: 98000; top: 14px; left: 50%; transform: translateX(-50%);
      background: rgba(13, 21, 38, 0.94); border: 1px solid #3b82f6; border-radius: 999px;
      padding: 6px 14px; color: #f8fafc; font: 600 12px/1.3 -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
      box-shadow: 0 8px 24px rgba(0,0,0,0.5); pointer-events: none;
      opacity: 0; transition: opacity 0.2s;
    }
    #lp-tc-toast.show { opacity: 1; }

    /* Seamless 10-minute background hold & painless auto-reconnect UI */
    html.lp-suppress-modal #modal-overlay { display: none !important; visibility: hidden !important; }
    #lp-bg-pill {
      position: fixed; z-index: 98500; top: 18px; left: 50%; transform: translateX(-50%);
      background: rgba(13, 21, 38, 0.94); border: 1px solid #3b82f6; border-radius: 999px;
      padding: 8px 16px; color: #f8fafc;
      font: 600 13px/1.3 -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
      box-shadow: 0 10px 28px rgba(0,0,0,0.55); display: none; align-items: center; gap: 8px;
      pointer-events: none;
    }
    #lp-bg-pill.open { display: flex; }
    #lp-afk-pill {
      position: fixed; z-index: 98450; top: 14px; left: 50%; transform: translateX(-50%);
      background: rgba(20, 28, 46, 0.92); border: 1px solid rgba(251, 191, 36, 0.72); border-radius: 999px;
      padding: 6px 14px; color: #fde68a; cursor: pointer; pointer-events: auto;
      font: 600 12px/1.3 -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
      box-shadow: 0 8px 24px rgba(0,0,0,0.45); display: none; align-items: center; gap: 6px;
      user-select: none; touch-action: manipulation;
    }
    #lp-afk-pill.open { display: flex; }
    #lp-afk-pill:hover { background: rgba(30, 41, 59, 0.96); border-color: #fbbf24; }
    #lp-gp-pop .gp-sep {
      height: 1px; background: rgba(148, 163, 184, 0.18); margin: 8px 0 6px;
    }
    #lp-gp-pop .gp-item.t-afk.active {
      border-color: #f59e0b; background: rgba(245, 158, 11, 0.16); color: #fde68a;
    }
    #lp-bg-pill .lp-spin {
      width: 13px; height: 13px; border-radius: 999px;
      border: 2px solid rgba(96, 165, 250, 0.3); border-top-color: #60a5fa;
      animation: lpSpin 0.8s linear infinite;
    }
    @keyframes lpSpin { to { transform: rotate(360deg); } }

    #lp-bg-card {
      position: fixed; z-index: 98600; inset: 0;
      background: rgba(2, 6, 23, 0.72); backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px);
      display: none; align-items: center; justify-content: center; padding: 16px;
      pointer-events: auto;
    }
    #lp-bg-card.open { display: flex; }
    #lp-bg-card .lp-bg-box {
      width: min(340px, 92vw); background: rgba(15, 23, 42, 0.98);
      border: 1px solid #3b5278; border-radius: 14px; padding: 18px 16px;
      color: #f8fafc; text-align: center; box-shadow: 0 20px 50px rgba(0,0,0,0.65);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
    }
    #lp-bg-card h3 { margin: 0 0 8px; font-size: 16px; text-shadow: none; }
    #lp-bg-card p { margin: 0 0 16px; font-size: 12.5px; color: #94a3b8; line-height: 1.55; }
    #lp-bg-card .lp-bg-acts { display: flex; gap: 8px; }
    #lp-bg-card button {
      flex: 1; padding: 9px 12px; margin: 0; border-radius: 9px; font-size: 13px; font-weight: 600;
      border: 1px solid #3b5278; background: #1e293b; color: #f8fafc; cursor: pointer;
      box-shadow: none; transform: none; touch-action: manipulation; text-shadow: none;
    }
    #lp-bg-card button.lp-primary { background: #D97757; border-color: #C86747; color: #FFFEFA; }
    #lp-bg-card button.lp-primary:hover { background: #C86747; transform: none; box-shadow: none; }
    #lp-bg-card button:hover { background: #273751; transform: none; box-shadow: none; }

    #lp-tc-backdrop {
      position: fixed; inset: 0; z-index: 95900;
      background: rgba(2, 6, 23, 0.45);
      display: none; pointer-events: auto;
    }
    #lp-tc-backdrop.open { display: block; }

    #lp-tc-menu, #lp-afk-menu, #lp-mode-menu {
      position: fixed; z-index: 96000; top: 50%; left: 50%; transform: translate(-50%, -50%);
      width: min(320px, 90vw); max-height: 86vh; overflow-y: auto;
      background: rgba(13, 21, 38, 0.97); border: 1px solid #334155; border-radius: 12px;
      padding: 11px 12px; color: #f1f5f9;
      font: 500 12px/1.35 -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
      box-shadow: 0 18px 46px rgba(0,0,0,0.65);
      display: none; pointer-events: auto; box-sizing: border-box;
    }
    #lp-tc-menu.open, #lp-afk-menu.open, #lp-mode-menu.open { display: block; }
    #lp-tc-menu h3, #lp-afk-menu h3, #lp-mode-menu h3 { margin: 0 0 9px; font-size: 13px; display: flex; justify-content: space-between; align-items: center; text-shadow: none; }
    #lp-tc-menu .lp-g2, #lp-afk-menu .lp-g2 { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-bottom: 7px; }
    #lp-afk-menu .lp-hint, #lp-mode-menu .lp-hint { margin: 7px 0 0; font-size: 11px; color: #94a3b8; line-height: 1.45; }
    #lp-mode-menu .lp-mode-list { display: flex; flex-direction: column; gap: 7px; }
    #lp-mode-menu .lp-mode-card {
      width: 100%; display: flex; align-items: center; justify-content: space-between; gap: 10px;
      text-align: left; padding: 10px 11px; border-radius: 9px;
      background: #162238; border: 1px solid #334155; color: #f8fafc; cursor: pointer;
    }
    #lp-mode-menu .lp-mode-card:hover { background: #1e2f4d; border-color: #60a5fa; }
    #lp-mode-menu .lp-mode-card.active { background: rgba(22, 163, 74, 0.16); border-color: #22c55e; }
    #lp-mode-menu .lp-mc-title { display: block; font-size: 13px; font-weight: 700; color: #f8fafc; }
    #lp-mode-menu .lp-mc-sub { display: block; font-size: 11px; font-weight: 400; color: #94a3b8; margin-top: 2px; }
    #lp-mode-menu .lp-mc-chk { font-size: 15px; font-weight: 800; color: #4ade80; flex-shrink: 0; }
    #lp-tc-menu button, #lp-afk-menu button, #lp-mode-menu button, #lp-tc-editbar button, #lp-tc-drawer button, #lp-vkbd-bar button {
      background: #1e293b; color: #f8fafc; border: 1px solid #3b5278; border-radius: 7px;
      padding: 6px 8px; margin: 0; font-size: 12px; font-weight: 600; cursor: pointer;
      box-shadow: none; transform: none; touch-action: manipulation; line-height: 1.2;
      text-shadow: none;
    }
    #lp-tc-menu button:hover, #lp-afk-menu button:hover, #lp-mode-menu button:hover, #lp-tc-editbar button:hover, #lp-tc-drawer button:hover, #lp-vkbd-bar button:hover {
      background: #273751; border-color: #60a5fa; box-shadow: none; transform: none;
    }
    #lp-tc-menu button.lp-primary, #lp-afk-menu button.lp-primary, #lp-mode-menu button.lp-primary, #lp-tc-editbar button.lp-primary, #lp-tc-drawer button.lp-primary, #lp-vkbd-bar button.lp-primary {
      background: #D97757; border-color: #C86747; color: #FFFEFA;
    }
    #lp-tc-menu button.lp-primary:hover, #lp-afk-menu button.lp-primary:hover, #lp-tc-editbar button.lp-primary:hover, #lp-tc-drawer button.lp-primary:hover {
      background: #C86747; border-color: #F09B78;
    }
    #lp-tc-menu button.lp-on, #lp-afk-menu button.lp-on, #lp-tc-editbar button.lp-on, #lp-vkbd-bar button.lp-on {
      background: #16a34a; border-color: #22c55e;
    }
    #lp-tc-menu button.lp-on:hover, #lp-afk-menu button.lp-on:hover, #lp-tc-editbar button.lp-on:hover { background: #15803d; border-color: #4ade80; }
    #lp-tc-menu .lp-sl { display: flex; align-items: center; gap: 8px; margin-top: 5px; font-size: 11px; color: #cbd5e1; }
    #lp-tc-menu input[type=range], #lp-tc-drawer input[type=range], #lp-vkbd-bar input[type=range] {
      flex: 1; width: 100%; max-width: none; height: 22px; margin: 0; accent-color: #3b82f6;
    }

    /* Compact Phone-Friendly Top Edit Bar */
    #lp-tc-editbar {
      position: fixed; z-index: 95500; top: 8px; left: 50%; transform: translateX(-50%);
      display: none; flex-wrap: nowrap; overflow-x: auto; align-items: center; gap: 5px;
      background: rgba(13, 21, 38, 0.96); border: 1px solid #3b82f6; border-radius: 10px;
      padding: 5px 7px; color: #e2e8f0; max-width: 96vw; pointer-events: auto;
      font: 500 11px -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
      box-shadow: 0 8px 24px rgba(0,0,0,0.55); box-sizing: border-box;
    }
    #lp-tc-editbar.open { display: flex; }
    #lp-tc-editbar button { white-space: nowrap; padding: 5px 8px; font-size: 11px; flex-shrink: 0; }

    /* Slide-over Mobile Inspector Drawer */
    #lp-tc-drawer {
      position: fixed; z-index: 97000; top: 48px; right: 8px; bottom: 8px;
      width: min(264px, 86vw); overflow-y: auto;
      background: rgba(13, 21, 38, 0.97); border: 1px solid #3b82f6; border-radius: 12px;
      padding: 10px 11px; color: #f8fafc; display: none; pointer-events: auto;
      font: 500 12px/1.35 -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
      box-shadow: 0 12px 36px rgba(0,0,0,0.65); box-sizing: border-box;
    }
    #lp-tc-drawer.open { display: block; }
    #lp-tc-drawer h4 { margin: 0 0 8px; font-size: 13px; display: flex; justify-content: space-between; align-items: center; text-shadow: none; }
    #lp-tc-drawer label { display: block; margin: 6px 0 3px; font-size: 11px; color: #94a3b8; }
    #lp-tc-drawer input[type=text], #lp-tc-drawer select, #lp-tc-drawer textarea {
      width: 100%; max-width: none; box-sizing: border-box; padding: 5px 8px; margin: 0; border-radius: 7px;
      border: 1px solid #334155; background: #1e293b; color: #fff; font-size: 12px; box-shadow: none;
    }
    #lp-tc-drawer textarea { min-height: 100px; font-family: Consolas, monospace; font-size: 11px; resize: vertical; }
    #lp-tc-drawer .lp-chips { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }
    #lp-tc-drawer .lp-chip {
      padding: 3px 7px; font-size: 11px; border-radius: 6px; background: #1e293b; border: 1px solid #334155; color: #e2e8f0; cursor: pointer;
    }
    #lp-tc-drawer .lp-chip:hover { border-color: #60a5fa; background: #273751; }
    #lp-tc-drawer .lp-dfoot { display: flex; gap: 6px; margin-top: 9px; }
    #lp-tc-drawer button.lp-danger { background: #991b1b; border-color: #ef4444; }
    #lp-tc-drawer button.lp-danger:hover { background: #b91c1c; border-color: #f87171; }
    #lp-tc-drawer .lp-err { color: #f87171; font-size: 11px; margin-top: 6px; min-height: 14px; }

    /* ==================== Full 104-Key Physical Layout Virtual PC Keyboard ==================== */
    #lp-vkbd {
      position: fixed; z-index: 94000; left: 50%; transform: translateX(-50%);
      bottom: 6px; top: auto;
      width: min(99vw, 960px);
      background: rgba(11, 17, 30, 0.94);
      border: 1px solid rgba(96, 165, 250, 0.5);
      border-radius: 10px;
      padding: 6px;
      box-shadow: 0 12px 36px rgba(0, 0, 0, 0.72);
      backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px);
      display: none; flex-direction: column; gap: 5px;
      user-select: none; -webkit-user-select: none;
      box-sizing: border-box; pointer-events: auto;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
    }
    #lp-vkbd.open { display: flex; }
    #lp-vkbd.dock-top { top: 6px; bottom: auto; }

    #lp-vkbd-bar {
      display: flex; align-items: center; justify-content: space-between; gap: 8px;
      padding: 0 2px 2px; font-size: 11px; color: #cbd5e1;
      border-bottom: 1px solid rgba(51, 65, 85, 0.7);
    }
    #lp-vkbd-bar .vk-title { font-weight: 700; color: #e2e8f0; white-space: nowrap; }
    #lp-vkbd-bar .vk-ctrls { display: flex; align-items: center; gap: 6px; flex-wrap: nowrap; }
    #lp-vkbd-bar button { padding: 3px 8px; font-size: 11px; white-space: nowrap; }
    #lp-vkbd-bar .vk-op { display: flex; align-items: center; gap: 4px; width: 92px; }

    #lp-vkbd-scroll {
      width: 100%; overflow-x: auto; overflow-y: hidden;
      -webkit-overflow-scrolling: touch;
    }
    #lp-vkbd-grid {
      display: grid;
      grid-template-columns: 15fr 3fr 4fr;
      gap: 8px;
      min-width: 720px;
      align-items: stretch;
    }
    #lp-vkbd.compact #lp-vkbd-grid {
      grid-template-columns: 1fr;
      min-width: 0;
    }
    #lp-vkbd.compact .vk-zone-nav,
    #lp-vkbd.compact .vk-zone-num {
      display: none;
    }

    .vk-zone-main {
      display: grid;
      grid-template-columns: repeat(60, minmax(0, 1fr));
      grid-auto-rows: clamp(23px, 5.4vh, 36px);
      gap: 3px;
    }
    .vk-zone-nav {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      grid-auto-rows: clamp(23px, 5.4vh, 36px);
      gap: 3px;
    }
    .vk-zone-num {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      grid-auto-rows: clamp(23px, 5.4vh, 36px);
      gap: 3px;
    }

    .vk-leds {
      grid-column: span 4;
      display: flex; align-items: center; justify-content: space-evenly;
      background: rgba(15, 23, 42, 0.65);
      border: 1px solid rgba(51, 65, 85, 0.7);
      border-radius: 5px;
      font-size: 9px; font-weight: 700; color: #64748b; letter-spacing: 0.4px;
    }
    .vk-led { display: inline-flex; align-items: center; gap: 3px; }
    .vk-led i {
      display: inline-block; width: 6px; height: 6px; border-radius: 999px;
      background: #334155; transition: background 0.1s, box-shadow 0.1s;
    }
    .vk-led.on { color: #e2e8f0; }
    .vk-led.on i { background: #22c55e; box-shadow: 0 0 6px #22c55e; }

    .vk-key {
      position: relative;
      display: flex; flex-direction: column; align-items: center; justify-content: center;
      background: linear-gradient(180deg, #243146 0%, #182235 100%);
      border: 1px solid #3c4f6e;
      border-bottom: 2px solid #0f172a;
      border-radius: 5px;
      color: #f1f5f9;
      font-size: clamp(9px, 1.35vw, 12px);
      font-weight: 600;
      line-height: 1;
      padding: 1px 2px;
      cursor: pointer;
      touch-action: none;
      box-sizing: border-box;
      overflow: hidden;
      white-space: nowrap;
      transition: background 0.04s, transform 0.04s;
    }
    .vk-key.vk-fn {
      background: linear-gradient(180deg, #1e293b 0%, #141c2c 100%);
      font-size: clamp(8px, 1.15vw, 10.5px);
      color: #cbd5e1;
    }
    .vk-key.vk-mod {
      background: linear-gradient(180deg, #1d2b44 0%, #141e33 100%);
      color: #93c5fd;
      font-size: clamp(8.5px, 1.2vw, 11px);
    }
    .vk-key .vk-sub {
      font-size: 0.72em; color: #94a3b8; line-height: 1; margin-bottom: 1px;
    }
    .vk-key.vk-pressed {
      background: #D97757 !important;
      border-color: #F09B78 !important;
      color: #FFFEFA !important;
      transform: translateY(1px);
    }
    .vk-gap { pointer-events: none; }
  `;
  (document.head || document.documentElement).appendChild(css);

  // ==================== 8. Authentic 104-Key Virtual PC Keyboard ====================
  const VK_MODIFIER_CODES = new Set([
    "ShiftLeft", "ShiftRight",
    "ControlLeft", "ControlRight",
    "AltLeft", "AltRight",
    "MetaLeft", "MetaRight",
  ]);
  const VK_LOCK_CODES = new Set(["CapsLock", "NumLock", "ScrollLock"]);

  // Main Zone: 60 columns (1u = 4 cols), 74 physical keys
  // Entry: { c: code, l: mainLabel, s?: shiftLabel, u: cols (default 4), fn?: bool, mod?: bool } or { gap: cols }
  const VK_MAIN_KEYS = [
    // Row 0: Esc + gap(4) + F1-F4 + gap(2) + F5-F8 + gap(2) + F9-F12 = 60 cols (13 keys)
    { c: "Escape", l: "Esc", u: 4, fn: true },
    { gap: 4 },
    { c: "F1", l: "F1", u: 4, fn: true }, { c: "F2", l: "F2", u: 4, fn: true },
    { c: "F3", l: "F3", u: 4, fn: true }, { c: "F4", l: "F4", u: 4, fn: true },
    { gap: 2 },
    { c: "F5", l: "F5", u: 4, fn: true }, { c: "F6", l: "F6", u: 4, fn: true },
    { c: "F7", l: "F7", u: 4, fn: true }, { c: "F8", l: "F8", u: 4, fn: true },
    { gap: 2 },
    { c: "F9", l: "F9", u: 4, fn: true }, { c: "F10", l: "F10", u: 4, fn: true },
    { c: "F11", l: "F11", u: 4, fn: true }, { c: "F12", l: "F12", u: 4, fn: true },

    // Row 1: ` 1..0 - = Backspace(8) = 60 cols (14 keys)
    { c: "Backquote", l: "`", s: "~", u: 4 },
    { c: "Digit1", l: "1", s: "!", u: 4 }, { c: "Digit2", l: "2", s: "@", u: 4 },
    { c: "Digit3", l: "3", s: "#", u: 4 }, { c: "Digit4", l: "4", s: "$", u: 4 },
    { c: "Digit5", l: "5", s: "%", u: 4 }, { c: "Digit6", l: "6", s: "^", u: 4 },
    { c: "Digit7", l: "7", s: "&", u: 4 }, { c: "Digit8", l: "8", s: "*", u: 4 },
    { c: "Digit9", l: "9", s: "(", u: 4 }, { c: "Digit0", l: "0", s: ")", u: 4 },
    { c: "Minus", l: "-", s: "_", u: 4 }, { c: "Equal", l: "=", s: "+", u: 4 },
    { c: "Backspace", l: "⌫", u: 8, fn: true },

    // Row 2: Tab(6) Q..P [ ] \(6) = 60 cols (14 keys)
    { c: "Tab", l: "Tab", u: 6, fn: true },
    { c: "KeyQ", l: "Q", u: 4 }, { c: "KeyW", l: "W", u: 4 }, { c: "KeyE", l: "E", u: 4 },
    { c: "KeyR", l: "R", u: 4 }, { c: "KeyT", l: "T", u: 4 }, { c: "KeyY", l: "Y", u: 4 },
    { c: "KeyU", l: "U", u: 4 }, { c: "KeyI", l: "I", u: 4 }, { c: "KeyO", l: "O", u: 4 },
    { c: "KeyP", l: "P", u: 4 },
    { c: "BracketLeft", l: "[", s: "{", u: 4 }, { c: "BracketRight", l: "]", s: "}", u: 4 },
    { c: "Backslash", l: "\\", s: "|", u: 6 },

    // Row 3: Caps(7) A..L ; ' Enter(9) = 60 cols (13 keys)
    { c: "CapsLock", l: "Caps", u: 7, fn: true },
    { c: "KeyA", l: "A", u: 4 }, { c: "KeyS", l: "S", u: 4 }, { c: "KeyD", l: "D", u: 4 },
    { c: "KeyF", l: "F", u: 4 }, { c: "KeyG", l: "G", u: 4 }, { c: "KeyH", l: "H", u: 4 },
    { c: "KeyJ", l: "J", u: 4 }, { c: "KeyK", l: "K", u: 4 }, { c: "KeyL", l: "L", u: 4 },
    { c: "Semicolon", l: ";", s: ":", u: 4 }, { c: "Quote", l: "'", s: "\"", u: 4 },
    { c: "Enter", l: "Enter", u: 9, fn: true },

    // Row 4: LShift(9) Z..M , . / RShift(11) = 60 cols (12 keys)
    { c: "ShiftLeft", l: "Shift", u: 9, mod: true },
    { c: "KeyZ", l: "Z", u: 4 }, { c: "KeyX", l: "X", u: 4 }, { c: "KeyC", l: "C", u: 4 },
    { c: "KeyV", l: "V", u: 4 }, { c: "KeyB", l: "B", u: 4 }, { c: "KeyN", l: "N", u: 4 },
    { c: "KeyM", l: "M", u: 4 },
    { c: "Comma", l: ",", s: "<", u: 4 }, { c: "Period", l: ".", s: ">", u: 4 },
    { c: "Slash", l: "/", s: "?", u: 4 },
    { c: "ShiftRight", l: "Shift", u: 11, mod: true },

    // Row 5: LCtrl(5) LWin(5) LAlt(5) Space(25) RAlt(5) RWin(5) Menu(5) RCtrl(5) = 60 cols (8 keys)
    { c: "ControlLeft", l: "Ctrl", u: 5, mod: true },
    { c: "MetaLeft", l: "Win", u: 5, mod: true },
    { c: "AltLeft", l: "Alt", u: 5, mod: true },
    { c: "Space", l: "Space", u: 25 },
    { c: "AltRight", l: "Alt", u: 5, mod: true },
    { c: "MetaRight", l: "Win", u: 5, mod: true },
    { c: "ContextMenu", l: "Menu", u: 5, fn: true },
    { c: "ControlRight", l: "Ctrl", u: 5, mod: true },
  ];

  // Nav Cluster: 3 columns, 6 rows (13 physical keys)
  const VK_NAV_KEYS = [
    { c: "PrintScreen", l: "PrtSc", fn: true }, { c: "ScrollLock", l: "ScrLk", fn: true }, { c: "Pause", l: "Pause", fn: true },
    { c: "Insert", l: "Ins", fn: true }, { c: "Home", l: "Home", fn: true }, { c: "PageUp", l: "PgUp", fn: true },
    { c: "Delete", l: "Del", fn: true }, { c: "End", l: "End", fn: true }, { c: "PageDown", l: "PgDn", fn: true },
    { gap: 3 },
    { gap: 1 }, { c: "ArrowUp", l: "↑", fn: true }, { gap: 1 },
    { c: "ArrowLeft", l: "←", fn: true }, { c: "ArrowDown", l: "↓", fn: true }, { c: "ArrowRight", l: "→", fn: true },
  ];

  // Numpad Cluster: 4 columns, 5 key rows below LED row (17 physical keys)
  const VK_NUM_KEYS = [
    { c: "NumLock", l: "Num", fn: true }, { c: "NumpadDivide", l: "/", fn: true },
    { c: "NumpadMultiply", l: "*", fn: true }, { c: "NumpadSubtract", l: "-", fn: true },
    { c: "Numpad7", l: "7" }, { c: "Numpad8", l: "8" }, { c: "Numpad9", l: "9" },
    { c: "NumpadAdd", l: "+", fn: true, rspan: 2 },
    { c: "Numpad4", l: "4" }, { c: "Numpad5", l: "5" }, { c: "Numpad6", l: "6" },
    { c: "Numpad1", l: "1" }, { c: "Numpad2", l: "2" }, { c: "Numpad3", l: "3" },
    { c: "NumpadEnter", l: "Ent", fn: true, rspan: 2 },
    { c: "Numpad0", l: "0", cspan: 2 }, { c: "NumpadDecimal", l: "." },
  ];

  const vkLockState = { CapsLock: false, NumLock: true, ScrollLock: false };
  const vkActiveResetters = new Set();
  let vkbd, vkLedNum, vkLedCaps, vkLedScrl;

  function updateVkLeds() {
    if (vkLedNum) vkLedNum.classList.toggle("on", vkLockState.NumLock);
    if (vkLedCaps) vkLedCaps.classList.toggle("on", vkLockState.CapsLock);
    if (vkLedScrl) vkLedScrl.classList.toggle("on", vkLockState.ScrollLock);
  }

  function releaseAllVkbdKeys() {
    for (const fn of Array.from(vkActiveResetters)) {
      try { fn(); } catch (_e) {}
    }
  }

  function makeVkKeyEl(spec, isMain) {
    if (spec.gap) {
      const g = document.createElement("div");
      g.className = "vk-gap";
      g.style.gridColumn = `span ${spec.gap}`;
      return g;
    }
    const el = document.createElement("div");
    el.className = "vk-key" + (spec.fn ? " vk-fn" : "") + (spec.mod ? " vk-mod" : "");
    el.dataset.code = spec.c;
    if (isMain) el.style.gridColumn = `span ${spec.u || 4}`;
    else if (spec.cspan) el.style.gridColumn = `span ${spec.cspan}`;
    if (spec.rspan) el.style.gridRow = `span ${spec.rspan}`;

    if (spec.s) {
      const sub = document.createElement("span");
      sub.className = "vk-sub";
      sub.textContent = spec.s;
      el.appendChild(sub);
    }
    const main = document.createElement("span");
    main.textContent = spec.l;
    el.appendChild(main);

    // Pure momentary press/release ONLY (no sticky latch on any key, including Shift/Ctrl/Alt/Win)
    let activePtr = null;

    const forceRelease = () => {
      if (activePtr === null) return;
      activePtr = null;
      el.classList.remove("vk-pressed");
      releaseKey(spec.c);
    };
    vkActiveResetters.add(forceRelease);

    el.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (activePtr !== null) return;
      activePtr = e.pointerId;
      try { el.setPointerCapture(e.pointerId); } catch (_e) {}
      el.classList.add("vk-pressed");
      pressKey(spec.c);
      if (VK_LOCK_CODES.has(spec.c)) {
        vkLockState[spec.c] = !vkLockState[spec.c];
        updateVkLeds();
      }
    });

    const onEnd = (e) => {
      if (activePtr !== e.pointerId) return;
      e.preventDefault();
      e.stopPropagation();
      forceRelease();
    };

    el.addEventListener("pointerup", onEnd);
    el.addEventListener("pointercancel", onEnd);
    el.addEventListener("lostpointercapture", onEnd);
    return el;
  }

  function buildVkbd() {
    vkbd = document.createElement("div");
    vkbd.id = "lp-vkbd";
    vkbd.style.opacity = String(state.vkOpacity ?? 0.92);
    if (!state.vkFull) vkbd.classList.add("compact");
    if (state.vkDock === "top") vkbd.classList.add("dock-top");

    const bar = document.createElement("div");
    bar.id = "lp-vkbd-bar";
    bar.innerHTML =
      `<span class="vk-title">⌨ ${T.vk_title}</span>` +
      `<div class="vk-ctrls">` +
      `<button type="button" id="lpvk-mode" class="${state.vkFull ? "lp-on" : ""}">${state.vkFull ? T.vk_full : T.vk_compact}</button>` +
      `<button type="button" id="lpvk-dock">${state.vkDock === "top" ? T.vk_dockBot : T.vk_dockTop}</button>` +
      `<span class="vk-op"><input type="range" id="lpvk-op" min="45" max="100" value="${Math.round((state.vkOpacity ?? 0.92) * 100)}" title="${T.opacity}"></span>` +
      `<button type="button" id="lpvk-close">${T.vk_close} ✕</button>` +
      `</div>`;
    vkbd.appendChild(bar);

    const scroll = document.createElement("div");
    scroll.id = "lp-vkbd-scroll";
    const grid = document.createElement("div");
    grid.id = "lp-vkbd-grid";

    // Zone 1: Main 74 keys
    const zMain = document.createElement("div");
    zMain.className = "vk-zone-main";
    for (const k of VK_MAIN_KEYS) zMain.appendChild(makeVkKeyEl(k, true));
    grid.appendChild(zMain);

    // Zone 2: Nav 13 keys
    const zNav = document.createElement("div");
    zNav.className = "vk-zone-nav";
    for (const k of VK_NAV_KEYS) zNav.appendChild(makeVkKeyEl(k, false));
    grid.appendChild(zNav);

    // Zone 3: LEDs + Numpad 17 keys
    const zNum = document.createElement("div");
    zNum.className = "vk-zone-num";
    const leds = document.createElement("div");
    leds.className = "vk-leds";
    leds.innerHTML =
      `<span class="vk-led" id="lpvk-led-num"><i></i>NUM</span>` +
      `<span class="vk-led" id="lpvk-led-caps"><i></i>CAPS</span>` +
      `<span class="vk-led" id="lpvk-led-scrl"><i></i>SCRL</span>`;
    zNum.appendChild(leds);
    for (const k of VK_NUM_KEYS) zNum.appendChild(makeVkKeyEl(k, false));
    grid.appendChild(zNum);

    scroll.appendChild(grid);
    vkbd.appendChild(scroll);

    vkLedNum = leds.querySelector("#lpvk-led-num");
    vkLedCaps = leds.querySelector("#lpvk-led-caps");
    vkLedScrl = leds.querySelector("#lpvk-led-scrl");
    updateVkLeds();

    const modeBtn = bar.querySelector("#lpvk-mode");
    modeBtn.addEventListener("click", () => {
      state.vkFull = !state.vkFull;
      vkbd.classList.toggle("compact", !state.vkFull);
      modeBtn.classList.toggle("lp-on", state.vkFull);
      modeBtn.textContent = state.vkFull ? T.vk_full : T.vk_compact;
      saveState();
    });

    const dockBtn = bar.querySelector("#lpvk-dock");
    dockBtn.addEventListener("click", () => {
      state.vkDock = state.vkDock === "top" ? "bottom" : "top";
      vkbd.classList.toggle("dock-top", state.vkDock === "top");
      dockBtn.textContent = state.vkDock === "top" ? T.vk_dockBot : T.vk_dockTop;
      saveState();
    });

    const opEl = bar.querySelector("#lpvk-op");
    opEl.addEventListener("input", () => {
      state.vkOpacity = Number(opEl.value) / 100;
      vkbd.style.opacity = String(state.vkOpacity);
      saveState();
    });

    bar.querySelector("#lpvk-close").addEventListener("click", () => toggleVkbd(false));

    isolateFromStream(vkbd, true);
    document.body.appendChild(vkbd);
  }

  function toggleVkbd(force) {
    vkbdOpen = typeof force === "boolean" ? force : !vkbdOpen;
    if (vkbdOpen) {
      exitPointerLockSafe();
      toggleMenu(false);
      toggleGpPop(false);
      if (editMode) setEditMode(false);
      vkbd.classList.add("open");
    } else {
      releaseAllVkbdKeys();
      vkbd.classList.remove("open");
    }
    if (window.LumiNoxePlugins) window.LumiNoxePlugins.syncUiCursor();
  }

  // ==================== 9. Floating Overlay Rendering & Interaction ====================
  let layer, ball, backdrop, menu, editBar, drawer, gpBackdrop, gpPop, toastEl;
  let toastTimer = null;

  function showToast(msg) {
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.classList.add("show");
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toastEl.classList.remove("show"); }, 2200);
  }

  function snapVal(v) {
    return state.snapGrid ? Math.round(v / 2) * 2 : Number(v.toFixed(1));
  }

  function renderBall() {
    if (!ball) return;
    const isGp = hasGamepadControls();
    const shouldShow = !editMode && state.visible && state.showBall && isGp;
    ball.style.display = shouldShow ? "flex" : "none";
    if (!shouldShow && gpPopOpen) toggleGpPop(false);
    ball.style.left = (state.ball?.x ?? 94) + "%";
    const ballY = state.ball?.y ?? 12;
    ball.style.top = (ballY === 12) ? "max(12%, calc(26px + env(safe-area-inset-top)))" : (ballY + "%");
    ball.classList.remove("gp-xbox", "gp-ps4", "gp-ns");
    const m = normalizeGamepadMode(state.gamepadType);
    ball.classList.add("gp-" + m);
  }

  // ==================== 9b. Sunshine Gamepad Mode Switcher Popover (Xbox One / PS4 / NS) ====================
  const GP_TYPES = [
    { id: "xbox", name: () => T.gp_xbox, sub: () => T.gp_xbox_sub },
    { id: "ps4",  name: () => T.gp_ps4,  sub: () => T.gp_ps4_sub },
    { id: "ns",   name: () => T.gp_ns,   sub: () => T.gp_ns_sub },
  ];

  function positionGpPop() {
    if (!gpPop || !ball) return;
    const rect = ball.getBoundingClientRect();
    const popW = 224;
    const popH = 216;
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    let left = rect.left - popW - 10;
    if (left < 8) left = rect.right + 10;
    if (left + popW > vw - 8) left = Math.max(8, vw - popW - 8);
    let top = rect.top;
    if (top + popH > vh - 8) top = Math.max(8, vh - popH - 8);
    gpPop.style.left = `${Math.round(left)}px`;
    gpPop.style.top = `${Math.round(top)}px`;
  }

  function renderGpPop(statusMsg = "", isErr = false) {
    if (!gpPop) return;
    const cur = normalizeGamepadMode(state.gamepadType);
    const items = GP_TYPES.map((g) => {
      const act = cur === g.id;
      return (
        `<button type="button" class="gp-item t-${g.id}${act ? " active" : ""}" data-gp="${g.id}" ${gpBusy ? "disabled" : ""}>` +
        `<span><span class="gp-name">${g.name()}</span><span class="gp-sub">${g.sub()}</span></span>` +
        `<span class="gp-chk">${act ? "✓" : ""}</span>` +
        `</button>`
      );
    }).join("");
    const afkOn = Boolean(afkState && afkState.active && afkState.reason === "manual");
    const afkSub = (afkOn ? T.afk_ball_sub_on : T.afk_ball_sub_off).replace("{kbps}", String(AFK_IDLE_KBPS));
    gpPop.innerHTML =
      `<div class="gp-hdr"><span>🎮 ${T.gp_title}</span><button type="button" id="lpgp-x">✕</button></div>` +
      `<div class="gp-list">${items}</div>` +
      `<div class="gp-sep"></div>` +
      `<div class="gp-list">` +
      `<button type="button" class="gp-item t-afk${afkOn ? " active" : ""}" id="lpgp-afk">` +
      `<span><span class="gp-name">🌙 ${T.afk_btn}</span><span class="gp-sub">${afkSub}</span></span>` +
      `<span class="gp-chk">${afkOn ? "✓" : ""}</span>` +
      `</button></div>` +
      `<div class="gp-msg${isErr ? " err" : ""}" id="lpgp-msg">${statusMsg}</div>`;

    gpPop.querySelector("#lpgp-x").addEventListener("click", () => toggleGpPop(false));
    gpPop.querySelectorAll(".gp-item[data-gp]").forEach((btn) => {
      btn.addEventListener("click", () => switchSunshineGamepad(btn.dataset.gp));
    });
    gpPop.querySelector("#lpgp-afk").addEventListener("click", () => {
      toggleManualAfk();
      renderGpPop("", false);
    });
  }

  async function syncSunshineGamepad(showStatus = false) {
    if (!NODE_ID || gpBusy) return;
    const request = ++gpRequest;
    if (showStatus && gpPopOpen) renderGpPop(T.gp_syncing, false);
    try {
      const res = await fetch(`/lp-api/nodes/${encodeURIComponent(NODE_ID)}/gamepad`, {
        method: "GET",
        credentials: "same-origin",
        headers: { Accept: "application/json" },
      });
      const data = await res.json().catch(() => ({}));
      if (request !== gpRequest || !controlsEnabled) return;
      if (res.ok && data && data.ok && data.gamepad) {
        const sunGp = String(data.gamepad).toLowerCase();
        let nextMode = state.gamepadType;
        if (sunGp === "ds4" || sunGp === "ds5") {
          nextMode = "ps4";
        } else if (sunGp === "switch") {
          nextMode = "ns";
        } else if (sunGp === "x360" || sunGp === "xone") {
          // On Windows, both Xbox One and NS run on Sunshine x360 driver; preserve NS if user selected NS
          nextMode = (state.gamepadType === "ns") ? "ns" : "xbox";
        }
        state.gamepadType = normalizeGamepadMode(nextMode);
        applyGamepadSkin(state.gamepadType);
        saveState();
        renderOverlay();
        if (gpPopOpen) renderGpPop("", false);
      } else if (showStatus && gpPopOpen) {
        const msg = data.error === "client_upgrade_required" ? T.gp_err_upgrade
          : (data.error === "sunshine_auth_failed" ? T.gp_err_auth : "");
        renderGpPop(msg, Boolean(msg));
      }
    } catch (_e) {
      if (showStatus && gpPopOpen) renderGpPop("", false);
    }
  }

  async function switchSunshineGamepad(gp) {
    const mode = normalizeGamepadMode(gp);
    if (gpBusy) return;
    ++gpRequest;
    gpBusy = true;
    renderGpPop(T.gp_switching, false);

    if (NODE_ID) {
      try {
        const res = await fetch(`/lp-api/nodes/${encodeURIComponent(NODE_ID)}/gamepad`, {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          body: JSON.stringify({ gamepad: mode }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || !data.ok) {
          gpBusy = false;
          const errMsg = data.error === "client_upgrade_required"
            ? T.gp_err_upgrade
            : (data.error === "sunshine_auth_failed" ? T.gp_err_auth : T.gp_err_net);
          renderGpPop(errMsg, true);
          return;
        }
      } catch (_e) {
        gpBusy = false;
        renderGpPop(T.gp_err_net, true);
        return;
      }
    }

    gpBusy = false;
    releaseAllSynthetic();
    state.gamepadType = mode;
    applyGamepadSkin(mode);
    saveState();
    renderOverlay();
    replugVirtualGamepad();

    const meta = GP_TYPES.find((g) => g.id === mode);
    const label = meta ? meta.name() : mode;
    toggleGpPop(false);
    showToast(T.gp_switched.replace("{name}", label));
  }

  let gpPopOpenedAt = 0;

  function toggleGpPop(force) {
    gpPopOpen = typeof force === "boolean" ? force : !gpPopOpen;
    if (gpPopOpen) {
      gpPopOpenedAt = performance.now();
      exitPointerLockSafe();
      toggleMenu(false);
      renderGpPop("", false);
      positionGpPop();
      gpBackdrop.classList.add("open");
      gpPop.classList.add("open");
      ball.classList.add("lp-open");
      syncSunshineGamepad(true);
    } else {
      gpBackdrop.classList.remove("open");
      gpPop.classList.remove("open");
      ball.classList.remove("lp-open");
    }
    if (window.LumiNoxePlugins) window.LumiNoxePlugins.syncUiCursor();
  }

  // Anchor factory controls to safe edges. Preserve saved and dragged positions.
  function positionControl(el, item) {
    el.style.left = item.x + "%";
    el.style.top = item.y + "%";
    if (state.layout.preset !== "pad" || item.moved) return;
    const original = makePreset("pad");
    const base = [...original.buttons, ...original.sticks].find(b => b.id === item.id);
    if (!base || base.x !== item.x || base.y !== item.y) return;
    const ps = state.gamepadType === "ps4", ns = state.gamepadType === "ns";
    const compact = innerWidth < 640;
    const outer = 100, inner = compact ? outer : (ns ? 268 : 252);
    const high = compact ? 276 : Math.min(140, Math.max(100, innerHeight - 172)), low = 100;
    const [dx,dy] = ({
      p_a:[0,-60],p_b:[-60,0],p_x:[60,0],p_y:[0,60],
      p_du:[0,60],p_dd:[0,-60],p_dl:[-60,0],p_dr:[60,0]
    })[item.id] || [0,0];
    const right = /^(p_[abyx]|p_rt|p_rb|p_st|st_r)$/.test(item.id);
    const edge = right ? "right" : "left";
    const aux = /^(p_[lr][tb]|p_bk|p_st)$/.test(item.id);
    const outside = right ? item.id !== "st_r" : (item.id === "st_l") !== ps;
    let x = (outside ? outer : inner) + dx;
    let y = (outside ? (compact ? low : high) : (compact ? high : low)) + dy;
    if (aux) {
      x = /[lr]t$/.test(item.id) ? 44 : /[lr]b$/.test(item.id) ? 116 : (compact ? 96 : 196);
      y = compact && x === 96 ? 112 : 44;
    }
    el.style.left = "auto";
    el.style.top = "auto";
    el.style[edge] = "calc(" + x + "px + env(safe-area-inset-" + edge + "))";
    const vertical = aux ? "top" : "bottom";
    el.style[vertical] = "calc(" + y + "px + env(safe-area-inset-" + vertical + "))";
    el.style.translate = (right ? "100%" : "0") + (aux ? " 0" : " 100%");
  }

  function renderOverlay() {
    if (!layer) return;
    // Clear old live DOM elements cleanly (callers switching layout already call releaseAllSynthetic())
    if (activeResetters.size) releaseAllSynthetic();
    activeResetters.clear();
    layer.innerHTML = "";
    layer.className = editMode ? "lp-editing" : "";
    layer.style.display = (state.visible || editMode) ? "block" : "none";
    renderBall();

    const hasPad = hasGamepadControls();
    const realPad = hasRealPhysicalGamepad();
    if (realPad) {
      disconnectVirtualGamepad();
      if (!editMode && hasPad) {
        layer.style.display = "none";
        return;
      }
    } else if (!editMode && state.visible && hasPad) {
      ensureVirtualGamepadConnected();
    } else if (!hasPad || !state.visible) {
      disconnectVirtualGamepad();
    }

    if (!state.visible && !editMode) return;

    const op = state.layout.opacity ?? 0.68;

    // 1. Sticks
    for (const st of state.layout.sticks) {
      const jEl = document.createElement("div");
      jEl.className = "lp-tc-joy" + (editMode ? " lp-edit-item" : "") + (editMode && selectedId === st.id ? " lp-tc-selected" : "");
      positionControl(jEl, st);
      jEl.style.width = st.size + "px";
      jEl.style.height = st.size + "px";
      jEl.style.opacity = String(op);

      const knob = document.createElement("div");
      knob.className = "lp-tc-knob";
      jEl.appendChild(knob);

      const tag = document.createElement("div");
      tag.className = "lp-tc-joy-tag";
      tag.textContent = st.kind === "lstick" ? T.tag_ls : (st.kind === "rstick" ? T.tag_rs : (st.kind === "arrows" ? T.tag_arrows : T.tag_wasd));
      jEl.appendChild(tag);

      if (editMode) bindEditDrag(jEl, st, () => openStickDrawer(st));
      else bindLiveStick(jEl, knob, st);
      layer.appendChild(jEl);
    }

    // 2. Buttons
    for (const btn of state.layout.buttons) {
      const bEl = document.createElement("div");
      const sh = btn.shape || "circle";
      bEl.className = `lp-tc-btn sh-${sh}` + (editMode ? " lp-edit-item" : "") + (editMode && selectedId === btn.id ? " lp-tc-selected" : "");
      bEl.textContent = btn.label;
      positionControl(bEl, btn);
      bEl.style.height = btn.size + "px";
      if (sh !== "pill") bEl.style.width = btn.size + "px";
      else bEl.style.minWidth = Math.max(42, Math.round(btn.size * 1.3)) + "px";
      bEl.style.opacity = String(op);
      if (btn.color) {
        bEl.style.borderColor = btn.color;
        bEl.style.color = btn.color;
      }
      if (String(btn.label || "").length >= 4) bEl.style.fontSize = "10px";

      if (editMode) bindEditDrag(bEl, btn, () => openButtonDrawer(btn));
      else bindLiveButton(bEl, btn);
      layer.appendChild(bEl);
    }
  }

  function bindLiveButton(el, btn) {
    // Pure momentary press/release ONLY — never toggle-lock on any layout
    let activePtr = null;

    const forceRelease = () => {
      if (activePtr === null) return;
      activePtr = null;
      el.classList.remove("lp-active");
      triggerActionUp(btn.action);
    };
    activeResetters.add(forceRelease);

    el.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (activePtr !== null) return;
      activePtr = e.pointerId;
      try { el.setPointerCapture(e.pointerId); } catch (_e) {}
      el.classList.add("lp-active");
      triggerActionDown(btn.action);
    });
    const end = (e) => {
      if (activePtr !== e.pointerId) return;
      e.preventDefault();
      e.stopPropagation();
      forceRelease();
    };
    el.addEventListener("pointerup", end);
    el.addEventListener("pointercancel", end);
    el.addEventListener("lostpointercapture", end);
  }

  function bindLiveStick(el, knob, st) {
    let activePtr = null;
    let heldDirs = new Set();
    const isAnalog = st.kind === "lstick" || st.kind === "rstick";
    const axisX = st.kind === "rstick" ? 2 : 0;
    const axisY = st.kind === "rstick" ? 3 : 1;
    const keyMap = st.kind === "arrows"
      ? { up: "ArrowUp", down: "ArrowDown", left: "ArrowLeft", right: "ArrowRight" }
      : { up: "KeyW", down: "KeyS", left: "KeyA", right: "KeyD" };

    function setDirs(nextDirs) {
      for (const d of heldDirs) if (!nextDirs.has(d)) releaseKey(keyMap[d]);
      for (const d of nextDirs) if (!heldDirs.has(d)) pressKey(keyMap[d]);
      heldDirs = nextDirs;
    }

    const forceRelease = () => {
      if (activePtr === null && heldDirs.size === 0) return;
      activePtr = null;
      knob.style.transform = "translate(-50%, -50%)";
      if (isAnalog) {
        vgpAxes[axisX] = 0;
        vgpAxes[axisY] = 0;
      } else {
        setDirs(new Set());
      }
    };
    activeResetters.add(forceRelease);

    function updateFromPoint(clientX, clientY) {
      const rect = el.getBoundingClientRect();
      const cx = rect.left + rect.width / 2;
      const cy = rect.top + rect.height / 2;
      const maxR = rect.width * 0.38;
      let dx = clientX - cx;
      let dy = clientY - cy;
      const dist = Math.hypot(dx, dy);
      if (dist > maxR) {
        dx = (dx / dist) * maxR;
        dy = (dy / dist) * maxR;
      }
      knob.style.transform = `translate(calc(-50% + ${dx}px), calc(-50% + ${dy}px))`;

      if (isAnalog) {
        ensureVirtualGamepadConnected();
        const dead = rect.width * 0.08;
        if (dist < dead) {
          vgpAxes[axisX] = 0;
          vgpAxes[axisY] = 0;
        } else {
          vgpAxes[axisX] = Math.max(-1, Math.min(1, dx / maxR));
          vgpAxes[axisY] = Math.max(-1, Math.min(1, dy / maxR));
        }
      } else {
        const dirs = new Set();
        const dead = rect.width * 0.14;
        if (dist >= dead) {
          const ang = Math.atan2(dy, dx) * (180 / Math.PI);
          if (ang >= -157.5 && ang <= -22.5) dirs.add("up");
          if (ang >= 22.5 && ang <= 157.5) dirs.add("down");
          if (ang >= -67.5 && ang <= 67.5) dirs.add("right");
          if (ang <= -112.5 || ang >= 112.5) dirs.add("left");
        }
        setDirs(dirs);
      }
    }

    el.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (activePtr !== null) return;
      activePtr = e.pointerId;
      try { el.setPointerCapture(e.pointerId); } catch (_e) {}
      updateFromPoint(e.clientX, e.clientY);
    });
    el.addEventListener("pointermove", (e) => {
      if (activePtr !== e.pointerId) return;
      e.preventDefault();
      e.stopPropagation();
      updateFromPoint(e.clientX, e.clientY);
    });
    const end = (e) => {
      if (activePtr !== e.pointerId) return;
      e.preventDefault();
      e.stopPropagation();
      forceRelease();
    };
    el.addEventListener("pointerup", end);
    el.addEventListener("pointercancel", end);
    el.addEventListener("lostpointercapture", end);
  }

  function bindEditDrag(el, item, onTap, isBall = false) {
    let ptr = null, sx = 0, sy = 0, moved = false;
    el.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      e.stopPropagation();
      ptr = e.pointerId;
      sx = e.clientX;
      sy = e.clientY;
      moved = false;
      try { el.setPointerCapture(e.pointerId); } catch (_e) {}
    });
    el.addEventListener("pointermove", (e) => {
      if (ptr !== e.pointerId) return;
      e.preventDefault();
      e.stopPropagation();
      if (Math.hypot(e.clientX - sx, e.clientY - sy) > 10) moved = true;
      if (!moved) return;
      const nx = Math.max(4, Math.min(96, (e.clientX / window.innerWidth) * 100));
      const ny = Math.max(7, Math.min(94, (e.clientY / window.innerHeight) * 100));
      if (!isBall) { item.moved = true; el.style.translate = el.style.right = el.style.bottom = ""; }
      item.x = isBall ? Number(nx.toFixed(1)) : snapVal(nx);
      item.y = isBall ? Number(ny.toFixed(1)) : snapVal(ny);
      el.style.left = item.x + "%";
      el.style.top = item.y + "%";
    });
    el.addEventListener("pointerup", (e) => {
      if (ptr !== e.pointerId) return;
      e.preventDefault();
      e.stopPropagation();
      ptr = null;
      if (moved) saveState();
      else if (onTap) onTap();
    });
    el.addEventListener("pointercancel", (e) => {
      if (ptr !== e.pointerId) return;
      ptr = null;
      if (moved) saveState();
    });
  }

  // ==================== 10. Mobile-Friendly Inspector Drawer ====================
  function actionCategory(act) {
    if (!act) return "key";
    if (act.startsWith("pad:")) return "pad";
    if (act.startsWith("mouse:") || act.startsWith("wheel:")) return "mouse";
    if (act.startsWith("combo:")) return "combo";
    return "key";
  }

  function closeDrawer() {
    selectedId = null;
    if (drawer) drawer.classList.remove("open");
    if (editMode) renderOverlay();
  }

  function openButtonDrawer(original) {
    const btn = {...original};
    selectedId = btn.id;
    renderOverlay();

    let curCat = actionCategory(btn.action);
    let comboList = curCat === "combo" ? btn.action.slice(6).split("+").filter(Boolean) : [];

    function renderDrawerInner() {
      const optList = curCat === "pad" ? PAD_OPTIONS : (curCat === "mouse" ? MOUSE_OPTIONS : KEY_OPTIONS);
      let bindHtml = "";
      if (curCat === "combo") {
        const preview = comboList.map((c) => keyNameFromCode(c).toUpperCase()).join(" + ") || `(${T.comboEmpty})`;
        const chips = COMBO_PARTS.map(([c, lbl]) => `<span class="lp-chip" data-c="${c}">${lbl}</span>`).join("");
        bindHtml =
          `<label>${T.comboHint}</label>` +
          `<div style="display:flex;gap:6px;align-items:center;margin-bottom:4px">` +
          `<div style="flex:1;padding:5px 8px;border-radius:6px;background:#0a1324;border:1px solid #334155;font-family:Consolas,monospace;font-size:11px">${preview}</div>` +
          `<button type="button" id="lpd-cclr" style="padding:4px 8px;font-size:11px">${T.comboClear}</button></div>` +
          `<div class="lp-chips">${chips}</div>`;
      } else {
        const opts = optList.map(([v, lbl]) => `<option value="${v}" ${btn.action === v ? "selected" : ""}>${lbl}</option>`).join("");
        bindHtml = `<label>${T.action}</label><select id="lpd-act">${opts}</select>`;
      }

      drawer.innerHTML =
        `<h4><span>${btn.label}</span><button type="button" id="lpd-x" style="padding:2px 7px">✕</button></h4>` +
        `<label>${T.label}</label><input type="text" id="lpd-lbl" value="${String(btn.label || "").replace(/"/g, "&quot;")}">` +
        `<label>${T.cat}</label>` +
        `<select id="lpd-cat">` +
        `<option value="key" ${curCat === "key" ? "selected" : ""}>${T.cat_key}</option>` +
        `<option value="pad" ${curCat === "pad" ? "selected" : ""}>${T.cat_pad}</option>` +
        `<option value="mouse" ${curCat === "mouse" ? "selected" : ""}>${T.cat_mouse}</option>` +
        `<option value="combo" ${curCat === "combo" ? "selected" : ""}>${T.cat_combo}</option>` +
        `</select>` +
        bindHtml +
        `<label>${T.shape}</label>` +
        `<select id="lpd-sh">` +
        `<option value="circle" ${(btn.shape || "circle") === "circle" ? "selected" : ""}>${T.sh_circle}</option>` +
        `<option value="pill" ${btn.shape === "pill" ? "selected" : ""}>${T.sh_pill}</option>` +
        `<option value="square" ${btn.shape === "square" ? "selected" : ""}>${T.sh_square}</option>` +
        `</select>` +
        `<label>${T.size}: <span id="lpd-szv">${btn.size}</span>px</label>` +
        `<input id="lpd-sz" type="range" min="48" max="84" value="${btn.size}">` +
        `<div class="lp-dfoot">` +
        `<button type="button" class="lp-danger" id="lpd-del">${T.delBtn}</button>` +
        `<button type="button" id="lpd-dup">${T.dupBtn}</button>` +
        `<button type="button" class="lp-primary" id="lpd-ok" style="flex:1">${T.save}</button>` +
        `</div>`;

      drawer.querySelector("#lpd-x").addEventListener("click", closeDrawer);
      drawer.querySelector("#lpd-cat").addEventListener("change", (ev) => {
        curCat = ev.target.value;
        if (curCat === "pad") btn.action = "pad:0";
        else if (curCat === "mouse") btn.action = "mouse:left";
        else if (curCat === "key") btn.action = "key:KeyE";
        else if (curCat === "combo") { comboList = ["ControlLeft", "KeyC"]; btn.action = "combo:ControlLeft+KeyC"; }
        renderDrawerInner();
      });
      if (curCat === "combo") {
        drawer.querySelector("#lpd-cclr").addEventListener("click", () => { comboList = []; renderDrawerInner(); });
        drawer.querySelectorAll(".lp-chip").forEach((ch) => {
          ch.addEventListener("click", () => {
            const c = ch.dataset.c;
            if (comboList.length < 3 && !comboList.includes(c)) {
              comboList.push(c);
              renderDrawerInner();
            }
          });
        });
      }
      const szEl = drawer.querySelector("#lpd-sz");
      szEl.addEventListener("input", () => {
        btn.size = Number(szEl.value);
        drawer.querySelector("#lpd-szv").textContent = szEl.value;
        renderOverlay();
      });
      drawer.querySelector("#lpd-sh").addEventListener("change", (ev) => {
        btn.shape = ev.target.value;
        renderOverlay();
      });
      drawer.querySelector("#lpd-del").addEventListener("click", async event => {
      if (!await confirmChange(event.currentTarget.textContent)) return;
        state.layout.buttons = state.layout.buttons.filter((b) => b.id !== btn.id);
        saveState();
        closeDrawer();
      });
      drawer.querySelector("#lpd-dup").addEventListener("click", () => {
        const clone = Object.assign({}, btn, {
          id: "k" + Date.now(),
          x: Math.min(92, btn.x + 6),
          y: Math.min(90, btn.y + 6),
        });
        state.layout.buttons.push(clone);
        saveState();
        openButtonDrawer(clone);
      });
      drawer.querySelector("#lpd-ok").addEventListener("click", () => {
        btn.label = drawer.querySelector("#lpd-lbl").value.trim() || btn.label || "E";
        if (curCat === "combo") {
          if (comboList.length) btn.action = "combo:" + comboList.join("+");
        } else {
          const actEl = drawer.querySelector("#lpd-act");
          if (actEl) btn.action = actEl.value;
        }
        btn.shape = drawer.querySelector("#lpd-sh").value;
        btn.toggle = false;
        btn.size = Number(szEl.value) || 40;
        if (btn.action.startsWith("pad:")) {
          const hit = PAD_OPTIONS.find((x) => x[0] === btn.action);
          btn.color = hit ? hit[2] : "";
        } else {
          btn.color = "";
        }
        if (btn.action !== original.action || btn.label !== original.label) btn.customBinding = true;
        else btn.color = original.color;
        Object.assign(original,btn);
        saveState();
        closeDrawer();
      });
    }

    renderDrawerInner();
    drawer.classList.add("open");
  }

  function openStickDrawer(original) {
    const st = {...original};
    selectedId = st.id;
    renderOverlay();
    drawer.innerHTML =
      `<h4><span>${T.stickKind}</span><button type="button" id="lpd-x" style="padding:2px 7px">✕</button></h4>` +
      `<label>${T.stickKind}</label>` +
      `<select id="lpd-sk">` +
      `<option value="lstick" ${st.kind === "lstick" ? "selected" : ""}>${T.sk_lstick}</option>` +
      `<option value="rstick" ${st.kind === "rstick" ? "selected" : ""}>${T.sk_rstick}</option>` +
      `<option value="wasd" ${st.kind === "wasd" ? "selected" : ""}>${T.sk_wasd}</option>` +
      `<option value="arrows" ${st.kind === "arrows" ? "selected" : ""}>${T.sk_arrows}</option>` +
      `</select>` +
      `<label>${T.size}: <span id="lpd-jsv">${st.size}</span>px</label>` +
      `<input id="lpd-js" type="range" min="72" max="150" value="${st.size}">` +
      `<div class="lp-dfoot">` +
      `<button type="button" class="lp-danger" id="lpd-jdel">${T.delBtn}</button>` +
      `<button type="button" class="lp-primary" id="lpd-jok" style="flex:1">${T.save}</button>` +
      `</div>`;
    drawer.classList.add("open");
    drawer.querySelector("#lpd-x").addEventListener("click", closeDrawer);
    const jsEl = drawer.querySelector("#lpd-js");
    jsEl.addEventListener("input", () => {
      st.size = Number(jsEl.value);
      drawer.querySelector("#lpd-jsv").textContent = jsEl.value;
      renderOverlay();
    });
    drawer.querySelector("#lpd-sk").addEventListener("change", (ev) => {
      st.kind = ev.target.value;
      renderOverlay();
    });
    drawer.querySelector("#lpd-jdel").addEventListener("click", async event => {
      if (!await confirmChange(event.currentTarget.textContent)) return;
      state.layout.sticks = state.layout.sticks.filter((s) => s.id !== st.id);
      saveState();
      closeDrawer();
    });
    drawer.querySelector("#lpd-jok").addEventListener("click", () => {
      st.kind = drawer.querySelector("#lpd-sk").value;
      st.size = Number(jsEl.value) || 96;
      Object.assign(original,st);
      saveState();
      closeDrawer();
    });
  }

  function openJsonDrawer(mode) {
    selectedId = null;
    renderOverlay();
    if (mode === "export") {
      const txt = JSON.stringify(state.layout);
      drawer.innerHTML =
        `<h4><span>${T.exportTitle}</span><button type="button" id="lpd-x" style="padding:2px 7px">✕</button></h4>` +
        `<textarea id="lpd-json" readonly></textarea>` +
        `<div class="lp-dfoot"><button type="button" class="lp-primary" id="lpd-copy" style="flex:1">${T.copyBtn}</button></div>`;
      const ta = drawer.querySelector("#lpd-json");
      ta.value = txt;
      drawer.querySelector("#lpd-x").addEventListener("click", closeDrawer);
      const cpBtn = drawer.querySelector("#lpd-copy");
      cpBtn.addEventListener("click", async () => {
        ta.focus();
        ta.select();
        try { await navigator.clipboard.writeText(txt); } catch (_e) {
          try { document.execCommand("copy"); } catch (_e2) {}
        }
        cpBtn.textContent = T.copied;
      });
    } else {
      drawer.innerHTML =
        `<h4><span>${T.importTitle}</span><button type="button" id="lpd-x" style="padding:2px 7px">✕</button></h4>` +
        `<textarea id="lpd-json" placeholder="${T.importPlaceholder}"></textarea>` +
        `<div class="lp-err" id="lpd-err"></div>` +
        `<div class="lp-dfoot"><button type="button" class="lp-primary" id="lpd-impok" style="flex:1">${T.applyImport}</button></div>`;
      drawer.querySelector("#lpd-x").addEventListener("click", closeDrawer);
      drawer.querySelector("#lpd-impok").addEventListener("click", async event => {
      if (!await confirmChange(event.currentTarget.textContent)) return;
        const raw = drawer.querySelector("#lpd-json").value.trim();
        try {
          const parsed = JSON.parse(raw);
          if (!parsed || !Array.isArray(parsed.buttons)) throw new Error("bad");
          if (!Array.isArray(parsed.sticks)) parsed.sticks = [];
          for (const item of [...parsed.buttons, ...parsed.sticks]) {
            if (!item || typeof item.id !== "string" || ![item.x,item.y,item.size].every(Number.isFinite)) throw new Error("bad");
          }
          releaseAllSynthetic();
          state.layout = sanitizeLayout(parsed);
          applyGamepadSkin(state.gamepadType);
          saveState();
          closeDrawer();
        } catch (_e) {
          drawer.querySelector("#lpd-err").textContent = T.importBad;
        }
      });
    }
    drawer.classList.add("open");
  }

  // ==================== 11. Center 2nd-Level Menu & Edit Bar ====================
  let nativeImeBtn = null;

  function openPhoneIme() {
    releaseAllSynthetic();
    toggleMenu(false);
    toggleGpPop(false);
    toggleVkbd(false);
    if (editMode) setEditMode(false);
    const btn = nativeImeBtn || document.querySelector("[data-lp-native-ime='1']");
    if (btn) {
      btn.click();
    }
    // Synchronously focus moonlight-web's native mobile IME textarea inside the user tap gesture
    const ta = document.querySelector(".stream-keyboard-native textarea.hiddeninput");
    if (ta) {
      try { ta.focus(); } catch (_e) {}
    }
  }

  function confirmChange(label) {
    const local = LANG.startsWith("zh");
    const msg = label + (local ? "？当前布局将被修改。" : "? This changes your layout.");
    if (typeof window.__LP_SHOW_CONFIRM__ === "function") {
      return window.__LP_SHOW_CONFIRM__({
        message: msg,
        cancelText: local ? "取消" : "Cancel",
        okText: local ? "确认" : "Confirm",
      });
    }
    return Promise.resolve(window.confirm(msg));
  }

  function renderMenu() {
    const p = state.layout.preset;
    const sep = (LANG === "zh-CN" || LANG === "zh-TW" || LANG === "ja") ? "：" : ": ";
    menu.innerHTML =
      `<h3><span>${T.title}</span><button type="button" id="lpm-x" style="padding:2px 8px">✕</button></h3>` +
      `<div class="lp-g2">` +
      `<button type="button" id="lpm-vis" class="${state.visible ? "lp-on" : ""}">${T.showOverlay}${sep}${state.visible ? T.on : T.off}</button>` +
      `<button type="button" id="lpm-edit" class="lp-primary">${T.editMode}</button>` +
      `<button type="button" id="lpm-ball" class="${state.showBall ? "lp-on" : ""}">${T.showBall}${sep}${state.showBall ? T.on : T.off}</button>` +
      `<button type="button" id="lpm-kbd">${T.imeBtn}</button>` +
      `</div>` +
      `<div class="lp-g2">` +
      `<button type="button" id="lpm-pad" class="${p === "pad" ? "lp-on" : ""}">${T.p_pad}</button>` +
      `<button type="button" id="lpm-fps" class="${p === "fps" ? "lp-on" : ""}">${T.p_fps}</button>` +
      `<button type="button" id="lpm-gacha" class="${p === "gacha" ? "lp-on" : ""}">${T.p_gacha}</button>` +
      `<button type="button" id="lpm-desk" class="${p === "desk" ? "lp-on" : ""}">${T.p_desk}</button>` +
      `</div>` +
      `<div class="lp-sl"><span>${T.opacity}</span><input id="lpm-op" type="range" min="25" max="100" value="${Math.round((state.layout.opacity ?? 0.68) * 100)}"><span id="lpm-opv">${Math.round((state.layout.opacity ?? 0.68) * 100)}%</span></div>`;

    menu.querySelector("#lpm-x").addEventListener("click", () => toggleMenu(false));
    menu.querySelector("#lpm-vis").addEventListener("click", () => {
      releaseAllSynthetic();
      state.visible = !state.visible;
      saveState();
      renderOverlay();
      renderMenu();
    });
    menu.querySelector("#lpm-ball").addEventListener("click", () => {
      state.showBall = !state.showBall;
      saveState();
      renderBall();
      renderMenu();
    });
    menu.querySelector("#lpm-edit").addEventListener("click", () => {
      toggleMenu(false);
      state.visible = true;
      setEditMode(true);
    });
    menu.querySelector("#lpm-kbd").addEventListener("click", () => {
      openPhoneIme();
    });
    for (const [id, pname] of [["#lpm-pad", "pad"], ["#lpm-fps", "fps"], ["#lpm-gacha", "gacha"], ["#lpm-desk", "desk"]]) {
      menu.querySelector(id).addEventListener("click", async event => {
        if (!await confirmChange(event.currentTarget.textContent)) return;
        // Release ALL pressed keys/mouse/sticks/gamepad BEFORE switching layouts so nothing ever sticks
        releaseAllSynthetic();
        state.layout = makePreset(pname);
        if (pname === "pad") applyGamepadSkin(state.gamepadType);
        state.visible = true;
        saveState();
        renderOverlay();
        renderMenu();
      });
    }
    const opEl = menu.querySelector("#lpm-op");
    opEl.addEventListener("input", () => {
      state.layout.opacity = Number(opEl.value) / 100;
      menu.querySelector("#lpm-opv").textContent = opEl.value + "%";
      saveState();
      renderOverlay();
    });
  }

  let afkMenu = null;
  let afkMenuOpen = false;
  let modeMenu = null;
  let modeMenuOpen = false;
  const PERF_PREF_KEY = "lp_fps_mode_pref";

  function closeAllCenterMenus() {
    menuOpen = false;
    afkMenuOpen = false;
    modeMenuOpen = false;
    if (menu) menu.classList.remove("open");
    if (afkMenu) afkMenu.classList.remove("open");
    if (modeMenu) modeMenu.classList.remove("open");
    if (backdrop) backdrop.classList.remove("open");
    if (window.__LP_GYRO__ && typeof window.__LP_GYRO__.toggleMenu === "function") {
      window.__LP_GYRO__.toggleMenu(false);
    }
    if (window.LumiNoxePlugins && typeof window.LumiNoxePlugins.syncUiCursor === "function") {
      window.LumiNoxePlugins.syncUiCursor();
    }
  }

  function toggleMenu(force) {
    const next = typeof force === "boolean" ? force : !menuOpen;
    closeAllCenterMenus();
    menuOpen = next;
    if (menuOpen) {
      releaseAllSynthetic();
      exitPointerLockSafe();
      toggleGpPop(false);
      renderMenu();
      backdrop.classList.add("open");
      menu.classList.add("open");
      menu.querySelector("button")?.focus();
    }
    if (window.LumiNoxePlugins && typeof window.LumiNoxePlugins.syncUiCursor === "function") {
      window.LumiNoxePlugins.syncUiCursor();
    }
  }

  function renderAfkMenu() {
    if (!afkMenu) return;
    const sep = (LANG === "zh-CN" || LANG === "zh-TW" || LANG === "ja") ? "：" : ": ";
    const afkManualOn = Boolean(afkState && afkState.active && afkState.reason === "manual");
    const idleSec = Number(state.afkIdleSec || 0);
    const idleTxt = idleSec > 0 ? T.afk_min.replace("{m}", String(Math.round(idleSec / 60))) : T.afk_off;
    const bgOn = state.afkBgSaver !== false;
    afkMenu.innerHTML =
      `<h3><span>🌙 ${T.afk_menu_title}</span><button type="button" id="lpa-x" style="padding:2px 8px">✕</button></h3>` +
      `<div class="lp-g2">` +
      `<button type="button" id="lpa-manual" class="${afkManualOn ? "lp-on" : ""}">🌙 ${T.afk_btn}${sep}${afkManualOn ? T.on : T.off}</button>` +
      `<button type="button" id="lpa-idle" class="${idleSec > 0 ? "lp-on" : ""}">⏱ ${T.afk_idle}${sep}${idleTxt}</button>` +
      `</div>` +
      `<button type="button" id="lpa-bg" class="${bgOn ? "lp-on" : ""}" style="width:100%">📱 ${T.afk_bg_label}${sep}${bgOn ? T.on : T.off}</button>` +
      `<p class="lp-hint">${T.afk_hint}</p>`;

    afkMenu.querySelector("#lpa-x").addEventListener("click", () => toggleAfkMenu(false));
    afkMenu.querySelector("#lpa-manual").addEventListener("click", () => {
      toggleManualAfk();
      renderAfkMenu();
    });
    afkMenu.querySelector("#lpa-idle").addEventListener("click", () => {
      const cycle = [60, 120, 300, 0];
      const idx = cycle.indexOf(Number(state.afkIdleSec || 0));
      state.afkIdleSec = cycle[(idx + 1) % cycle.length];
      saveState();
      if (state.afkIdleSec === 0 && afkState.active && afkState.reason === "idle") {
        exitAfk("config");
      }
      renderAfkMenu();
    });
    afkMenu.querySelector("#lpa-bg").addEventListener("click", () => {
      state.afkBgSaver = !(state.afkBgSaver !== false);
      saveState();
      renderAfkMenu();
    });
  }

  function toggleAfkMenu(force) {
    const next = typeof force === "boolean" ? force : !afkMenuOpen;
    closeAllCenterMenus();
    afkMenuOpen = next;
    if (afkMenuOpen) {
      releaseAllSynthetic();
      exitPointerLockSafe();
      toggleGpPop(false);
      renderAfkMenu();
      backdrop.classList.add("open");
      afkMenu.classList.add("open");
      afkMenu.querySelector("button")?.focus();
    }
    if (window.LumiNoxePlugins) window.LumiNoxePlugins.syncUiCursor();
  }

  function getCurrentStreamMode() {
    try {
      if (window.__LP_MODE_PROFILES__ && typeof window.__LP_MODE_PROFILES__.getMode === "function") {
        return window.__LP_MODE_PROFILES__.getMode();
      }
      const ms = JSON.parse(localStorage.getItem("mlSettings") || "null");
      if (ms && ms.dataTransport && ms.dataTransport !== "websocket") return "fps";
    } catch (_e) {}
    return "safe";
  }

  function switchStreamMode(targetMode) {
    const cur = getCurrentStreamMode();
    const label = targetMode === "safe" ? T.mode_safe : T.mode_fps;
    if (cur === targetMode) {
      showToast(T.mode_already.replace("{mode}", label));
      toggleModeMenu(false);
      return;
    }
    try {
      const mpApi = window.__LP_MODE_PROFILES__;
      if (mpApi) {
        // Each mode's video profile is strictly isolated in lp_mode_video_profiles_v1;
        // switch directly to targetMode without copying mlSettings back into the previous mode.
        mpApi.applyModeToMlSettings(targetMode);
      } else {
        let ms = {};
        try {
          const parsed = JSON.parse(localStorage.getItem("mlSettings") || "null");
          if (parsed && typeof parsed === "object") ms = parsed;
        } catch (_e) {}
        if (targetMode === "safe") {
          if (ms.bitrate && Number(ms.bitrate) > 5000) {
            localStorage.setItem(PERF_PREF_KEY, JSON.stringify({ bitrate: Number(ms.bitrate), fps: Number(ms.fps || 60) }));
          }
          ms.dataTransport = "websocket";
          ms.bitrate = 5000;
          ms.fps = 60;
          ms.canvasVsync = true;
        } else {
          ms.dataTransport = "auto";
          let pref = null;
          try { pref = JSON.parse(localStorage.getItem(PERF_PREF_KEY) || "null"); } catch (_e) {}
          if (pref && pref.bitrate >= 10000) {
            ms.bitrate = pref.bitrate;
            if (pref.fps >= 60) ms.fps = pref.fps;
          } else if (!ms.bitrate || Number(ms.bitrate) <= 5000) {
            ms.bitrate = 15000;
          }
        }
        localStorage.setItem("mlSettings", JSON.stringify(ms));
        localStorage.setItem("lp_qos_defaults_v1", "1");
      }
    } catch (_e) {}

    const wasFullscreen = Boolean(document.fullscreenElement || document.webkitFullscreenElement);
    toggleModeMenu(false);
    document.documentElement.classList.add("lp-suppress-modal");
    showBgPill(T.mode_switching.replace("{mode}", label));
    try {
      window.__LP_MODE_SWITCHING__ = true;
      sessionStorage.removeItem(BG_HIDDEN_KEY);
      sessionStorage.setItem(BG_RESUME_KEY, JSON.stringify({ ts: Date.now(), tries: 0, modeSwitch: true, wasFullscreen }));
    } catch (_e) {}
    setTimeout(() => location.reload(), 250);
  }

  function renderModeMenu() {
    if (!modeMenu) return;
    const cur = getCurrentStreamMode();
    let safeSub = T.mode_safe_sub;
    let fpsSub = T.mode_fps_sub;
    try {
      const mpApi = window.__LP_MODE_PROFILES__;
      if (mpApi) {
        const profs = mpApi.loadProfiles();
        safeSub = `WSS 443 回退链路 (1~12M) · ${mpApi.formatSummary(profs.safe, "safe")}`;
        fpsSub = `中继 ${mpApi.formatSummary(profs.fps, "fps")} · P2P ${mpApi.formatSummary(profs.p2p, "p2p")}`;
      }
    } catch (_e) {}
    modeMenu.innerHTML =
      `<h3><span>⇄ ${T.mode_menu_title}</span><button type="button" id="lpmode-x" style="padding:2px 8px">✕</button></h3>` +
      `<div class="lp-mode-list">` +
      `<button type="button" id="lpmode-safe" class="lp-mode-card${cur === "safe" ? " active" : ""}">` +
      `<span><span class="lp-mc-title">🛡️ ${T.mode_safe}</span><span class="lp-mc-sub">${safeSub}</span></span>` +
      `<span class="lp-mc-chk">${cur === "safe" ? "✓" : ""}</span>` +
      `</button>` +
      `<button type="button" id="lpmode-fps" class="lp-mode-card${cur === "fps" ? " active" : ""}">` +
      `<span><span class="lp-mc-title">⚡ ${T.mode_fps}</span><span class="lp-mc-sub">${fpsSub}</span></span>` +
      `<span class="lp-mc-chk">${cur === "fps" ? "✓" : ""}</span>` +
      `</button>` +
      `</div>` +
      `<p class="lp-hint">${T.mode_hint}</p>`;

    modeMenu.querySelector("#lpmode-x").addEventListener("click", () => toggleModeMenu(false));
    modeMenu.querySelector("#lpmode-safe").addEventListener("click", () => switchStreamMode("safe"));
    modeMenu.querySelector("#lpmode-fps").addEventListener("click", () => switchStreamMode("fps"));
  }

  function toggleModeMenu(force) {
    const next = typeof force === "boolean" ? force : !modeMenuOpen;
    closeAllCenterMenus();
    modeMenuOpen = next;
    if (modeMenuOpen) {
      releaseAllSynthetic();
      exitPointerLockSafe();
      toggleGpPop(false);
      renderModeMenu();
      backdrop.classList.add("open");
      modeMenu.classList.add("open");
      modeMenu.querySelector("button")?.focus();
    }
    if (window.LumiNoxePlugins) window.LumiNoxePlugins.syncUiCursor();
  }

  function setEditMode(on) {
    editMode = on;
    if (document.body) document.body.classList.toggle("lp-edit-mode", Boolean(on));
    if (window.LumiNoxePlugins) window.LumiNoxePlugins.syncUiCursor();
    selectedId = null;
    releaseAllSynthetic();
    if (on) {
      exitPointerLockSafe();
      toggleMenu(false);
      toggleGpPop(false);
      toggleVkbd(false);
      renderEditBar();
      editBar.classList.add("open");
    } else {
      editBar.classList.remove("open");
      drawer.classList.remove("open");
      saveState();
    }
    renderOverlay();
  }

  function renderEditBar() {
    editBar.innerHTML =
      `<button type="button" id="lpe-add">${T.addBtn}</button>` +
      `<button type="button" id="lpe-stick">${T.addStick}</button>` +
      `<button type="button" id="lpe-snap" class="${state.snapGrid ? "lp-on" : ""}">${T.snap}</button>` +
      `<details><summary>⋯</summary><button type="button" id="lpe-exp">${T.exportBtn}</button>` +
      `<button type="button" id="lpe-imp">${T.importBtn}</button>` +
      `<button type="button" id="lpe-rst">${T.reset}</button></details>` +
      `<button type="button" id="lpe-done" class="lp-primary">${T.doneEdit}</button>`;

    editBar.querySelector("#lpe-add").addEventListener("click", () => {
      const nb = { id: "k" + Date.now(), label: "E", action: "key:KeyE", x: 50, y: 50, size: 40, shape: "circle", toggle: false };
      state.layout.buttons.push(nb);
      saveState();
      openButtonDrawer(nb);
    });
    editBar.querySelector("#lpe-stick").addEventListener("click", () => {
      const hasL = state.layout.sticks.some((s) => s.kind === "lstick" || s.kind === "wasd");
      const ns = { id: "st" + Date.now(), kind: hasL ? "rstick" : "lstick", x: hasL ? 72 : 16, y: 72, size: 96 };
      state.layout.sticks.push(ns);
      saveState();
      openStickDrawer(ns);
    });
    editBar.querySelector("#lpe-snap").addEventListener("click", () => {
      state.snapGrid = !state.snapGrid;
      saveState();
      renderEditBar();
    });
    editBar.querySelector("#lpe-exp").addEventListener("click", () => openJsonDrawer("export"));
    editBar.querySelector("#lpe-imp").addEventListener("click", () => openJsonDrawer("import"));
    editBar.querySelector("#lpe-rst").addEventListener("click", async event => {
      if (!await confirmChange(event.currentTarget.textContent)) return;
      releaseAllSynthetic();
      state.layout = makePreset(state.layout.preset || "fps");
      if (state.layout.preset === "pad") applyGamepadSkin(state.gamepadType);
      saveState();
      closeDrawer();
    });
    editBar.querySelector("#lpe-done").addEventListener("click", () => setEditMode(false));
  }

  // ==================== 12. 1st-Level Sidebar Localization & Keyboard/Keycode Replacement ====================
  const SIDEBAR_OPT_LABELS = {
    relative: T.sb_opt_relative,
    mouseRelative: T.sb_opt_relative,
    follow: T.sb_opt_follow,
    localCursor: T.sb_opt_localCursor,
    pointAndDrag: T.sb_opt_pointAndDrag,
    touch: T.sb_opt_touch,
  };

  function enhanceSidebar() {
    // Core sidebar styling, legacy button hiding (Send Keycode / native Keyboard / Lock Mouse),
    // dropdown localization, and version header are now owned by plugin_core.js.
    // touch_controls only binds the hidden native IME button, exit cleanup hook, and its own 4 buttons.
    const sb = document.getElementById("sidebar-parent");
    if (!sb) return;
    if (!nativeImeBtn) {
      nativeImeBtn = sb.querySelector("[data-lp-native-ime='1']");
    }
    const exitBtn = sb.querySelector("[data-lp-native-exit='1']");
    if (exitBtn && !exitBtn.dataset.lpTcExitBound) {
      exitBtn.dataset.lpTcExitBound = "1";
      exitBtn.addEventListener("click", () => {
        userExited = true;
        try {
          sessionStorage.removeItem(BG_HIDDEN_KEY);
          sessionStorage.removeItem(BG_RESUME_KEY);
        } catch (_e) {}
      }, true);
    }
  }

  const SCREEN_FILL_KEY = "lp_screen_fill_mode_v1";
  const IS_DIRECT_GATEWAY = Boolean(window.__LNX_DIRECT_PORTS__);

  function detectDefaultScreenFillMode() {
    let isMobileOrApk = false;
    try {
      isMobileOrApk = Boolean(
        window.LumiNoxeAndroid ||
        (window.parent && window.parent !== window && window.parent.LumiNoxeAndroid) ||
        /Android|iPhone|iPad|iPod/i.test(navigator.userAgent || "") ||
        (window.matchMedia && window.matchMedia("(pointer: coarse)").matches)
      );
    } catch (_e) {}
    return isMobileOrApk ? "fill" : "contain";
  }

  function getScreenFillMode() {
    try {
      const v = String(localStorage.getItem(SCREEN_FILL_KEY) || "").trim().toLowerCase();
      if (v === "fill" || v === "cover" || v === "contain") return v;
    } catch (_e) {}
    try {
      if (window.LumiNoxeAndroid && typeof window.LumiNoxeAndroid.getScreenFillMode === "function") {
        const av = String(window.LumiNoxeAndroid.getScreenFillMode() || "").trim().toLowerCase();
        if (av === "fill" || av === "cover" || av === "contain") return av;
      }
    } catch (_e2) {}
    return detectDefaultScreenFillMode();
  }

  function ensureScreenFillStyle() {
    if (document.getElementById("lp-screen-fill-style")) return;
    const st = document.createElement("style");
    st.id = "lp-screen-fill-style";
    st.textContent =
      "body.lp-screen-fill-fill,body.lp-screen-fill-cover{" +
        "margin:0!important;padding:0!important;width:100%!important;height:100%!important;" +
        "overflow:hidden!important;background:#000!important;" +
      "}" +
      "body.lp-screen-fill-fill :is(#stream-parent,.video-stream-container,#video-container,main)," +
      "body.lp-screen-fill-cover :is(#stream-parent,.video-stream-container,#video-container,main){" +
        "width:100vw!important;width:100dvw!important;height:100vh!important;height:100dvh!important;" +
        "max-width:none!important;max-height:none!important;margin:0!important;padding:0!important;" +
      "}" +
      "body.lp-screen-fill-fill :is(video.video-stream,canvas.video-stream,.video-stream)," +
      "body.lp-screen-fill-cover :is(video.video-stream,canvas.video-stream,.video-stream){" +
        "position:fixed!important;top:50%!important;left:50%!important;transform:translate(-50%,-50%);" +
        "width:100vw!important;width:100dvw!important;height:100vh!important;height:100dvh!important;" +
        "max-width:none!important;max-height:none!important;margin:0!important;" +
      "}" +
      "body.lp-screen-fill-fill :is(video.video-stream,canvas.video-stream,.video-stream){object-fit:fill!important;}" +
      "body.lp-screen-fill-cover :is(video.video-stream,canvas.video-stream,.video-stream){object-fit:cover!important;}";
    (document.head || document.documentElement).appendChild(st);
  }

  function applyScreenFillMode(nextMode, persistFlag) {
    const mode = (nextMode === "fill" || nextMode === "cover" || nextMode === "contain")
      ? nextMode
      : getScreenFillMode();
    ensureScreenFillStyle();
    if (document.body) {
      document.body.classList.remove("lp-screen-fill-fill", "lp-screen-fill-cover", "lp-screen-fill-contain");
      document.body.classList.add("lp-screen-fill-" + mode);
    }
    if (persistFlag) {
      try { localStorage.setItem(SCREEN_FILL_KEY, mode); } catch (_e) {}
      try {
        if (window.LumiNoxeAndroid && typeof window.LumiNoxeAndroid.setScreenFillMode === "function") {
          window.LumiNoxeAndroid.setScreenFillMode(mode);
        }
      } catch (_e2) {}
    }
    try { window.dispatchEvent(new Event("resize")); } catch (_re) {}
    return mode;
  }

  function screenFillLabel(mode) {
    if (mode === "fill") return `🖼️ ${T.sb_fill_fill}`;
    if (mode === "cover") return `🖼️ ${T.sb_fill_cover}`;
    return `🖼️ ${T.sb_fill_contain}`;
  }

  function registerTouchSidebarButtons() {
    if (!window.LumiNoxePlugins || typeof window.LumiNoxePlugins.registerSidebarButton !== "function") return;
    const isLocalLan = /^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.|127\.|localhost$)/i.test(location.hostname || "");
    const lanLabels = {
      "zh-CN": "本地串流",
      "zh-TW": "本地串流",
      en: "Local Stream",
      ja: "ローカル配信",
    };
    window.LumiNoxePlugins.registerSidebarButton({
      id: "tc_vkeys",
      pluginId: "touch_controls",
      dataAttr: "data-lp-open-btn",
      order: 10,
      label: T.sb_vkeys,
      onClick: () => {
        closeMoonlightSidebar();
        toggleMenu(true);
      },
    });
    window.LumiNoxePlugins.registerSidebarButton({
      id: "tc_vkbd",
      pluginId: "touch_controls",
      dataAttr: "data-lp-vkbd-btn",
      order: 15,
      label: T.sb_kbd,
      onClick: () => {
        closeMoonlightSidebar();
        toggleVkbd();
      },
    });
    window.LumiNoxePlugins.registerSidebarButton({
      id: "tc_afk",
      pluginId: "touch_controls",
      dataAttr: "data-lp-afk-btn",
      order: 40,
      render: (btn) => {
        const lbl = afkState.active ? `🌙 ${T.sb_afk} ✓` : `🌙 ${T.sb_afk}`;
        if (btn.firstChild && btn.firstChild.nodeType === 3) {
          if (btn.firstChild.nodeValue !== lbl) btn.firstChild.nodeValue = lbl;
        } else {
          btn.insertBefore(document.createTextNode(lbl), btn.firstChild);
        }
        btn.style.borderColor = afkState.active ? "rgba(251,191,36,0.75)" : "";
        btn.style.background = afkState.active ? "rgba(245,158,11,0.22)" : "";
      },
      onClick: () => {
        closeMoonlightSidebar();
        toggleAfkMenu(true);
      },
    });
    window.LumiNoxePlugins.registerSidebarButton({
      id: "tc_fill",
      pluginId: "touch_controls",
      dataAttr: "data-lp-fill-btn",
      order: 42,
      render: (btn) => {
        const cur = getScreenFillMode();
        const lbl = screenFillLabel(cur);
        if (btn.firstChild && btn.firstChild.nodeType === 3) {
          if (btn.firstChild.nodeValue !== lbl) btn.firstChild.nodeValue = lbl;
        } else {
          btn.insertBefore(document.createTextNode(lbl), btn.firstChild);
        }
        const active = cur !== "contain";
        btn.style.borderColor = active ? "rgba(56,189,248,0.68)" : "";
        btn.style.background = active ? "rgba(56,189,248,0.16)" : "";
      },
      onClick: () => {
        const order = ["fill", "cover", "contain"];
        const cur = getScreenFillMode();
        const next = order[(order.indexOf(cur) + 1) % order.length];
        applyScreenFillMode(next, true);
        if (window.LumiNoxePlugins && typeof window.LumiNoxePlugins.refreshSidebar === "function") {
          window.LumiNoxePlugins.refreshSidebar();
        }
        showToast(screenFillLabel(next));
      },
    });
    if (!IS_DIRECT_GATEWAY) {
      window.LumiNoxePlugins.registerSidebarButton({
        id: "tc_mode",
        pluginId: "touch_controls",
        dataAttr: "data-lp-mode-btn",
        order: 45,
        render: (btn) => {
          const lbl = isLocalLan ? `🏠 ${lanLabels[LANG] || lanLabels.en}` : `⇄ ${T.sb_mode}`;
          if (btn.firstChild && btn.firstChild.nodeType === 3) {
            if (btn.firstChild.nodeValue !== lbl) btn.firstChild.nodeValue = lbl;
          } else {
            btn.insertBefore(document.createTextNode(lbl), btn.firstChild);
          }
          if (isLocalLan) {
            btn.disabled = true;
            btn.style.opacity = "0.78";
            btn.style.cursor = "default";
          }
        },
        onClick: () => {
          if (isLocalLan) return;
          closeMoonlightSidebar();
          toggleModeMenu(true);
        },
      });
    }
  }

  function unregisterTouchSidebarButtons() {
    if (!window.LumiNoxePlugins || typeof window.LumiNoxePlugins.unregisterSidebarButton !== "function") return;
    ["tc_vkeys", "tc_vkbd", "tc_afk", "tc_fill", "tc_mode"].forEach((id) => {
      window.LumiNoxePlugins.unregisterSidebarButton(id);
    });
  }

  // ==================== 13. 10-Minute Background Grace & Painless Auto-Reconnect ====================
  let bgPill, bgCard;
  let userExited = false;
  let everConnected = false;
  let bgHiddenAt = 0;
  let bgReturnedAt = 0;
  let bgTimeoutTimer = null;
  let bgTimedOut = false;
  let droppedWhileBg = false;
  let reconnectingNow = false;
  let wakeLockObj = null;

  function acquireWakeLock() {
    try {
      if (document.visibilityState === "visible" && navigator.wakeLock && !wakeLockObj) {
        navigator.wakeLock.request("screen").then((wl) => {
          wakeLockObj = wl;
          wl.addEventListener("release", () => { wakeLockObj = null; });
        }).catch(() => {});
      }
    } catch (_e) {}
  }

  function isTransportAlive() {
    const pcs = getTrackedPCs();
    if (pcs) {
      for (const pc of pcs) {
        if (pc.connectionState === "connected" || pc.connectionState === "connecting" || pc.connectionState === "new") {
          return true;
        }
      }
    }
    for (const ws of trackedSockets) {
      if (ws.readyState === 0 || ws.readyState === 1) return true;
    }
    return false;
  }

  function closeAllTransports() {
    const pcs = getTrackedPCs();
    if (pcs) {
      for (const pc of Array.from(pcs)) {
        try { pc.close(); } catch (_e) {}
      }
    }
    for (const ws of Array.from(trackedSockets)) {
      try { ws.close(); } catch (_e) {}
    }
  }

  function showBgPill(msg) {
    if (!bgPill) return;
    bgPill.querySelector(".lp-bg-txt").textContent = msg;
    bgPill.classList.add("open");
  }

  function hideBgPill() {
    if (bgPill) bgPill.classList.remove("open");
  }

  function showBgCard(mode) {
    if (!bgCard) return;
    hideBgPill();
    document.documentElement.classList.add("lp-suppress-modal");
    const isKicked = mode === "kicked";
    const isTimeout = mode === true;
    const isRelayKick = isKicked && window.__LP_KICK_REASON__ === "relay_limit";
    const kickedTitles = isRelayKick ? {
      "zh-CN": "云端中转名额已被新连接接管",
      "zh-TW": "雲端中繼名額已被新連線接管",
      en: "Cloud Relay Slot Taken Over",
      ja: "クラウド中継枠が引き継がれました",
    } : {
      "zh-CN": "当前电脑已被新的串流申请接管",
      "zh-TW": "目前電腦已被新的串流申請接管",
      en: "Host Stream Taken Over",
      ja: "このPCの配信が引き継がれました",
    };
    const kickedSubs = isRelayKick ? {
      "zh-CN": "另一台设备已发起新的云端中转（TURN/WSS）串流，账号同时仅保留 1 路云端中转（P2P 直连不受限制）。",
      "zh-TW": "另一台裝置已發起新的雲端中繼（TURN/WSS）串流，帳號同時僅保留 1 路雲端中繼（P2P 直連不受限制）。",
      en: "Another device started a cloud-relayed (TURN/WSS) stream. Only 1 cloud relay stream is allowed per account (direct P2P is unlimited).",
      ja: "別の端末で新しいクラウド中継（TURN/WSS）配信が開始されました（P2P直結は台数無制限です）。",
    } : {
      "zh-CN": "当前电脑已在其他设备或窗口发起了新的串流申请，本连接已自动断开。如需切回本窗口，请点击下方按钮重新申请串流。",
      "zh-TW": "目前電腦已在其他裝置或視窗發起新的串流申請，本連線已自動中斷。如需切回本視窗，請點擊下方按鈕重新申請串流。",
      en: "A newer stream request was started for this host on another tab or device, so this older session was closed. Click below to request and take over the stream.",
      ja: "このPCに対して別の端末またはウィンドウで新しい配信申請が開始されたため、この接続は自動終了しました。戻るには下のボタンから再申請してください。",
    };
    const reclaimLabels = {
      "zh-CN": "▶ 重新申请并接管串流",
      "zh-TW": "▶ 重新申請並接管串流",
      en: "▶ Request & Take Over Stream",
      ja: "▶ 再申請して引き継ぐ",
    };
    const titleTxt = isKicked ? ("⚠ " + (kickedTitles[LANG] || kickedTitles.en)) : (isTimeout ? "⏱ " + T.bg_timeout_title : "⚠ " + T.bg_failed_title);
    const subTxt = isKicked ? (kickedSubs[LANG] || kickedSubs.en) : (isTimeout ? T.bg_timeout_sub : T.bg_failed_sub);
    const goTxt = isKicked ? (reclaimLabels[LANG] || reclaimLabels.en) : ("▶ " + T.bg_reconnect_btn);
    bgCard.innerHTML =
      `<div class="lp-bg-box">` +
      `<h3>${titleTxt}</h3>` +
      `<p>${subTxt}</p>` +
      `<div class="lp-bg-acts">` +
      `<button type="button" id="lpbg-back">${T.bg_back_btn}</button>` +
      `<button type="button" id="lpbg-go" class="lp-primary">${goTxt}</button>` +
      `</div></div>`;
    bgCard.querySelector("#lpbg-back").addEventListener("click", () => {
      userExited = true;
      try {
        sessionStorage.removeItem(BG_HIDDEN_KEY);
        sessionStorage.removeItem(BG_RESUME_KEY);
        if (window.top && window.top !== window && window.top.location.origin === location.origin) {
          window.parent.postMessage({ type: "lp-close-stream-frame" }, location.origin);
          return;
        }
      } catch (_e) {}
      location.replace("./");
    });
    bgCard.querySelector("#lpbg-go").addEventListener("click", () => {
      bgCard.classList.remove("open");
      bgTimedOut = false;
      droppedWhileBg = false;
      try {
        sessionStorage.removeItem(BG_HIDDEN_KEY);
        sessionStorage.removeItem(BG_RESUME_KEY);
        const nm = location.pathname.match(/^\/n\/([^/]+)\//);
        const nid = nm ? decodeURIComponent(nm[1]) : "";
        if (typeof window.__LP_GRANT_STREAM_CLICK__ === "function") {
          window.__LP_GRANT_STREAM_CLICK__("reclaim_btn", nid);
        }
        if (typeof window.__LP_ENTER_ONESHOT_FS__ === "function") {
          window.__LP_ENTER_ONESHOT_FS__();
        }
      } catch (_e) {}
      showBgPill(T.bg_reconnecting);
      location.reload();
    });
    bgCard.classList.add("open");
  }

  function onTransportAlive() {
    everConnected = true;
    droppedWhileBg = false;
    if (autoResumeMeta) {
      autoResumeMeta = null;
      try { sessionStorage.removeItem(BG_RESUME_KEY); } catch (_e) {}
      document.documentElement.classList.remove("lp-suppress-modal");
      hideBgPill();
    }
  }

  let fgDropCheckTimer = null;

  function onTransportDrop() {
    if (userExited || bgTimedOut || window.__LP_KICKED__ || window.__LP_IDLE_DISCONNECTED__ || window.__LP_USER_EXITED__) return;
    const isHidden = document.visibilityState === "hidden";
    const justReturned = bgReturnedAt > 0 && (Date.now() - bgReturnedAt) < 4000;
    if (isHidden) {
      droppedWhileBg = true;
      document.documentElement.classList.add("lp-suppress-modal");
    } else if (justReturned && everConnected && !isTransportAlive()) {
      triggerPainlessReconnect("bg_return_drop");
    } else if (everConnected && !reconnectingNow) {
      // Wait 3.5s before foreground auto-heal so WebRTC->WebSocket fallback or ICE restart is NEVER interrupted
      if (fgDropCheckTimer) clearTimeout(fgDropCheckTimer);
      fgDropCheckTimer = setTimeout(() => {
        fgDropCheckTimer = null;
        if (
          !userExited && !bgTimedOut && !reconnectingNow &&
          document.visibilityState === "visible" &&
          everConnected && !isTransportAlive() && !isFallbackNoticeOpen()
        ) {
          triggerPainlessReconnect("fg_drop_3500ms");
        }
      }, 3500);
    }
  }

  function recordDiag(type, data) {
    try {
      if (window.__LP_DIAG__ && typeof window.__LP_DIAG__.record === "function") {
        window.__LP_DIAG__.record(type, data);
      }
    } catch (_e) {}
  }

  function triggerPainlessReconnect(reason) {
    if (reconnectingNow || userExited || bgTimedOut || window.__LP_KICKED__ || window.__LP_IDLE_DISCONNECTED__ || window.__LP_USER_EXITED__) return;
    // Never auto-reload stream.html without explicit button click (prevents silent hijack / kick-back loops!)
    recordDiag("reconnect_prompt", { reason: reason || "unknown" });
    reconnectingNow = true;
    showBgCard(false);
  }

  function isFallbackNoticeOpen() {
    const mo = document.getElementById("modal-overlay");
    if (!mo || mo.classList.contains("modal-disabled")) return false;
    const txt = (mo.innerText || mo.textContent || "").toLowerCase();
    return txt.includes("falling back") || txt.includes("trying web socket");
  }

  function isNativeFatalModalOpen() {
    const mo = document.getElementById("modal-overlay");
    if (!mo || mo.classList.contains("modal-disabled")) return false;
    const txt = (mo.innerText || mo.textContent || "").toLowerCase();
    // NEVER treat WebRTC -> WebSocket fallback notices as fatal errors!
    if (txt.includes("falling back") || txt.includes("trying web socket")) return false;
    return txt.includes("connection was lost") || txt.includes("ungracefully") || txt.includes("no connection was possible");
  }

  function bindPcWatchers() {
    const pcs = getTrackedPCs();
    if (!pcs) return;
    for (const pc of pcs) {
      if (pc.__lpBgWatched) continue;
      pc.__lpBgWatched = true;
      pc.addEventListener("connectionstatechange", () => {
        if (pc.connectionState === "connected") {
          onTransportAlive();
        } else if (pc.connectionState === "failed" || pc.connectionState === "closed") {
          onTransportDrop();
        }
      });
      if (pc.connectionState === "connected") onTransportAlive();
    }
  }

  function initBackgroundKeepAlive() {
    bgPill = document.createElement("div");
    bgPill.id = "lp-bg-pill";
    bgPill.innerHTML = `<span class="lp-spin"></span><span class="lp-bg-txt"></span>`;
    bgCard = document.createElement("div");
    bgCard.id = "lp-bg-card";
    isolateFromStream(bgCard, true);
    document.body.appendChild(bgPill);
    document.body.appendChild(bgCard);

    window.__LP_ON_KICKED__ = () => {
      userExited = true;
      closeAllTransports();
      showBgCard("kicked");
    };
    if (window.__LP_KICKED__) {
      window.__LP_ON_KICKED__();
    }

    // Handle mobile OS tab-discard reload: if BG_HIDDEN_KEY persisted across a background kill
    try {
      const prevHidden = Number(sessionStorage.getItem(BG_HIDDEN_KEY) || "0");
      if (prevHidden > 0) {
        sessionStorage.removeItem(BG_HIDDEN_KEY);
        const away = Math.max(0, Date.now() - prevHidden);
        if (away > BG_GRACE_MS) {
          bgTimedOut = true;
          closeAllTransports();
          showBgCard(true);
        } else if (!autoResumeMeta) {
          autoResumeMeta = { ts: Date.now(), tries: 1 };
          document.documentElement.classList.add("lp-suppress-modal");
        }
      }
    } catch (_e) {}

    // If this load is a painless auto-resume / mode switch, display subtle resuming pill (no forced fullscreen loop)
    if (autoResumeMeta) {
      showBgPill(T.bg_resuming);
      setTimeout(() => {
        if (autoResumeMeta) {
          // Timed out waiting for auto-resume -> give user clean Retry card
          autoResumeMeta = null;
          try { sessionStorage.removeItem(BG_RESUME_KEY); } catch (_e) {}
          if (!isTransportAlive()) showBgCard(false);
          else {
            document.documentElement.classList.remove("lp-suppress-modal");
            hideBgPill();
          }
        }
      }, 15000);
    }

    // Attach watchers to RTCPeerConnections as stream.js creates them
    setInterval(() => {
      bindPcWatchers();
      if (autoResumeMeta) {
        const v = document.querySelector("video");
        if (v && v.videoWidth > 0 && !v.paused) {
          onTransportAlive();
        }
      }
    }, 500);

    // Also watch #modal-overlay so a background fatal dialog triggers painless auto-reconnect on return
    const mo = document.getElementById("modal-overlay");
    if (mo) {
      new MutationObserver(() => {
        if (userExited || bgTimedOut || window.__LP_KICKED__ || window.__LP_IDLE_DISCONNECTED__ || window.__LP_USER_EXITED__) return;
        if (isNativeFatalModalOpen()) {
          if (document.visibilityState === "hidden") {
            droppedWhileBg = true;
            document.documentElement.classList.add("lp-suppress-modal");
          } else if (bgReturnedAt > 0 && (Date.now() - bgReturnedAt) < 4000) {
            triggerPainlessReconnect("bg_return_modal");
          } else if (everConnected || (autoResumeMeta && !autoResumeMeta.modeSwitch)) {
            // Unexpected disconnect after stream connected -> seamless auto-reconnect (never loop on initial mode-switch!)
            triggerPainlessReconnect("fatal_modal");
          } else if (autoResumeMeta && autoResumeMeta.modeSwitch) {
            // Mode switch could not connect -> clear modal suppression so user sees the clean error instead of looping
            autoResumeMeta = null;
            try { sessionStorage.removeItem(BG_RESUME_KEY); } catch (_e) {}
            document.documentElement.classList.remove("lp-suppress-modal");
            hideBgPill();
          }
        }
      }).observe(mo, { attributes: true, childList: true, subtree: true });
    }

    // Active WebSocket application-level keepalive every 12s so opening sidebar or losing window focus
    // never triggers idle disconnect in Nginx / Hub / moonlight-web delay_controller.
    setInterval(() => {
      if (userExited || bgTimedOut) return;
      for (const ws of trackedSockets) {
        try {
          if (ws.readyState === 1 && ws.url && ws.url.includes("web_socket")) {
            ws.send(JSON.stringify({ Stats: { Ping: Math.floor(Math.random() * 100000) } }));
          }
        } catch (_e) {}
      }
    }, 12000);

    let bgAfkTimer = null;

    function handleHidden() {
      if (userExited || bgTimedOut) return;
      // Wait 15s before lowering bitrate on background hide so brief focus/tab glances never perturb the encoder
      if (bgAfkTimer) clearTimeout(bgAfkTimer);
      if (state.afkBgSaver !== false) {
        bgAfkTimer = setTimeout(() => {
          bgAfkTimer = null;
          if (document.visibilityState === "hidden" && !userExited && !bgTimedOut) {
            enterAfk("bg");
          }
        }, 15000);
      }
      if (!bgHiddenAt) {
        bgHiddenAt = Date.now();
        try { sessionStorage.setItem(BG_HIDDEN_KEY, String(bgHiddenAt)); } catch (_e) {}
      }
      if (bgTimeoutTimer) clearTimeout(bgTimeoutTimer);
      bgTimeoutTimer = setTimeout(() => {
        bgTimeoutTimer = null;
        if (document.visibilityState === "hidden" && !userExited) {
          bgTimedOut = true;
          closeAllTransports();
          document.documentElement.classList.add("lp-suppress-modal");
        }
      }, BG_GRACE_MS);
    }

    function handleVisible() {
      acquireWakeLock();
      if (bgAfkTimer) {
        clearTimeout(bgAfkTimer);
        bgAfkTimer = null;
      }
      if (afkState.active && afkState.reason === "bg") {
        if (afkManualLocked) {
          enterAfk("manual");
        } else {
          exitAfk("visible");
        }
      }
      if (bgTimeoutTimer) {
        clearTimeout(bgTimeoutTimer);
        bgTimeoutTimer = null;
      }
      let started = bgHiddenAt;
      if (!started) {
        try { started = Number(sessionStorage.getItem(BG_HIDDEN_KEY) || "0"); } catch (_e) { started = 0; }
      }
      bgHiddenAt = 0;
      try { sessionStorage.removeItem(BG_HIDDEN_KEY); } catch (_e) {}

      if (userExited) return;
      const awayMs = started > 0 ? Math.max(0, Date.now() - started) : 0;

      // Exceeded 10-minute background grace window -> cleanly disconnect & show 1-tap Reconnect card
      if (bgTimedOut || awayMs > BG_GRACE_MS) {
        bgTimedOut = true;
        closeAllTransports();
        showBgCard(true);
        return;
      }

      if (started > 0) {
        bgReturnedAt = Date.now();
        // Within 10 minutes: if connection died while backgrounded -> painless instant auto-reconnect!
        if (droppedWhileBg || isNativeFatalModalOpen() || (everConnected && !isTransportAlive())) {
          triggerPainlessReconnect("bg_return_check");
          return;
        }
        // Still alive! Ensure mobile browser resumes paused <video>/<audio> immediately
        document.querySelectorAll("video, audio").forEach((m) => {
          try { if (m.paused) m.play().catch(() => {}); } catch (_e) {}
        });
        // Re-check 1.2s later in case mobile ICE transitions to "failed" right after tab wake
        setTimeout(() => {
          if (document.visibilityState === "visible" && !userExited && !bgTimedOut && !reconnectingNow) {
            if (droppedWhileBg || isNativeFatalModalOpen() || (everConnected && !isTransportAlive())) {
              triggerPainlessReconnect("bg_return_delayed");
            }
          }
        }, 1200);
      }
    }

    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "hidden") handleHidden();
      else handleVisible();
    });
    window.addEventListener("pageshow", (e) => {
      if (e.persisted) handleVisible();
    });
    acquireWakeLock();

    // Test hook (safe no-op in production) allowing automated browser verification of grace timeout
    window.__LP_BG_DEBUG__ = {
      graceMs: BG_GRACE_MS,
      simulateBackgroundReturn: (awayMs, dropped) => {
        bgHiddenAt = Date.now() - awayMs;
        if (dropped) droppedWhileBg = true;
        handleVisible();
      },
      getState: () => ({ everConnected, bgTimedOut, droppedWhileBg, reconnectingNow, userExited }),
    };
  }

  // ==================== 14. Smart AFK / Background / Idle Bitrate Saver ====================
  // Dynamically lowers Foundation Sunshine's live encoder bitrate via Hub -> /api/runtime/bitrate
  // (zero reconnect!) when backgrounded (300 Kbps), idle (500 Kbps), or manually locked (500 Kbps),
  // and immediately restores the user's configured bitrate upon activity or foreground return.
  const AFK_BG_KBPS = 300;
  const AFK_IDLE_KBPS = 500;
  let afkPill = null;
  let afkManualLocked = false;
  let lastActivityAt = Date.now();
  let lastSentBitrateKbps = 0;
  let afkRestoreKbps = 0;
  const afkState = { active: false, reason: "", kbps: 0, restoreKbps: 0 };
  window.__LP_AFK_STATE__ = afkState;

  function readConfiguredBitrateKbps() {
    try {
      const ms = JSON.parse(localStorage.getItem("mlSettings") || "null");
      const b = ms && Number(ms.bitrate);
      if (Number.isFinite(b) && b >= 1000) return Math.round(b);
    } catch (_e) {}
    return 8000;
  }

  function computeTargetBitrateKbps(opts) {
    const o = opts || {};
    let target = Math.max(200, Math.min(800000, Math.round(Number(o.userLimitKbps) || readConfiguredBitrateKbps())));
    const afkLimit = Number(o.afkLimitKbps || 0);
    if (Number.isFinite(afkLimit) && afkLimit >= 200) {
      target = Math.min(target, Math.round(afkLimit));
    }
    return target;
  }

  function syncAfkSidebarBtn() {
    document.querySelectorAll("[data-lp-afk-btn='1']").forEach((btn) => {
      const lbl = (afkManualLocked || afkState.active) ? `🌙 ${T.sb_afk} ✓` : `🌙 ${T.sb_afk}`;
      if (btn.firstChild && btn.firstChild.nodeType === 3) {
        if (btn.firstChild.nodeValue !== lbl) btn.firstChild.nodeValue = lbl;
      } else {
        btn.insertBefore(document.createTextNode(lbl), btn.firstChild);
      }
      btn.style.borderColor = afkState.active ? "rgba(251,191,36,0.75)" : "";
      btn.style.background = afkState.active ? "rgba(245,158,11,0.22)" : "";
    });
  }

  function renderAfkPill() {
    if (!afkPill) return;
    if (afkState.active && (afkState.reason === "idle" || afkState.reason === "manual")) {
      const tpl = afkState.reason === "manual" ? T.afk_pill_manual : T.afk_pill_idle;
      afkPill.textContent = "🌙 " + tpl.replace("{kbps}", String(afkState.kbps || AFK_IDLE_KBPS));
      afkPill.classList.add("open");
    } else {
      afkPill.classList.remove("open");
    }
    syncAfkSidebarBtn();
  }

  function postRuntimeBitrate(kbps, keepalive = false) {
    const val = Math.max(200, Math.min(800000, Math.round(Number(kbps) || 8000)));
    lastSentBitrateKbps = val;
    if (!NODE_ID) return Promise.resolve({ ok: true, localOnly: true, bitrate_kbps: val });
    return fetch(`/lp-api/nodes/${encodeURIComponent(NODE_ID)}/bitrate`, {
      method: "POST",
      credentials: "same-origin",
      keepalive: Boolean(keepalive),
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ bitrate_kbps: val }),
    })
      .then((r) => r.json().catch(() => ({})))
      .then((data) => {
        if (data && data.ok && data.previous_bitrate_kbps && Number(data.previous_bitrate_kbps) > AFK_IDLE_KBPS) {
          if (!afkRestoreKbps) {
            afkRestoreKbps = Math.round(Number(data.previous_bitrate_kbps));
            afkState.restoreKbps = afkRestoreKbps;
          }
        }
        return data;
      })
      .catch(() => ({ ok: false }));
  }

  function enterAfk(reason) {
    if (userExited || bgTimedOut) return;
    if (!afkRestoreKbps) {
      afkRestoreKbps = readConfiguredBitrateKbps();
    }
    const rawAfkCap = reason === "bg" ? AFK_BG_KBPS : AFK_IDLE_KBPS;
    const targetKbps = computeTargetBitrateKbps({
      userLimitKbps: afkRestoreKbps,
      afkLimitKbps: rawAfkCap,
    });
    if (reason === "manual") afkManualLocked = true;
    const changed = !afkState.active || afkState.reason !== reason || afkState.kbps !== targetKbps;
    afkState.active = true;
    afkState.reason = reason;
    afkState.kbps = targetKbps;
    afkState.restoreKbps = afkRestoreKbps;
    renderAfkPill();
    if (changed || lastSentBitrateKbps !== targetKbps) {
      recordDiag("bitrate_afk_on", { reason, kbps: targetKbps });
      postRuntimeBitrate(targetKbps, reason === "bg");
    }
  }

  function exitAfk(trigger) {
    if (trigger === "manual_off" || trigger === "pill_tap") {
      afkManualLocked = false;
    }
    if (afkManualLocked && trigger !== "manual_off" && trigger !== "pill_tap") {
      return;
    }
    const wasActive = afkState.active;
    const restore = computeTargetBitrateKbps({
      userLimitKbps: afkRestoreKbps || readConfiguredBitrateKbps(),
      afkLimitKbps: 0,
    });
    afkState.active = false;
    afkState.reason = "";
    afkState.kbps = 0;
    afkState.restoreKbps = restore;
    lastActivityAt = Date.now();
    renderAfkPill();
    if (wasActive || (lastSentBitrateKbps > 0 && lastSentBitrateKbps <= AFK_IDLE_KBPS)) {
      recordDiag("bitrate_afk_off", { trigger, kbps: restore });
      postRuntimeBitrate(restore, false);
    }
  }

  function toggleManualAfk() {
    if (afkManualLocked || (afkState.active && afkState.reason === "manual")) {
      const restore = afkRestoreKbps || readConfiguredBitrateKbps();
      exitAfk("manual_off");
      showToast(T.afk_off_toast.replace("{kbps}", String(restore)));
    } else {
      enterAfk("manual");
      showToast(T.afk_on_toast.replace("{kbps}", String(AFK_IDLE_KBPS)));
    }
  }

  function initAfkPowerSaver() {
    afkPill = document.createElement("button");
    afkPill.type = "button";
    afkPill.id = "lp-afk-pill";
    isolateFromStream(afkPill, true);
    afkPill.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      const restore = afkRestoreKbps || readConfiguredBitrateKbps();
      exitAfk("pill_tap");
      showToast(T.afk_off_toast.replace("{kbps}", String(restore)));
    });
    document.body.appendChild(afkPill);

    let lastMoveTrack = 0;
    const markActivity = (e) => {
      if (e && e.target && afkPill && (e.target === afkPill || afkPill.contains(e.target))) return;
      if (e && e.target && typeof e.target.closest === "function" && e.target.closest("#sidebar-root, #lp-sidebar-handle")) return;
      lastActivityAt = Date.now();
      if (afkState.active && afkState.reason === "idle" && !afkManualLocked) {
        exitAfk("activity");
      }
    };
    const markMove = () => {
      const now = Date.now();
      if (now - lastMoveTrack < 400) return;
      lastMoveTrack = now;
      lastActivityAt = now;
      if (afkState.active && afkState.reason === "idle" && !afkManualLocked) {
        exitAfk("activity");
      }
    };

    window.addEventListener("pointerdown", markActivity, true);
    window.addEventListener("touchstart", markActivity, { capture: true, passive: true });
    window.addEventListener("keydown", markActivity, true);
    window.addEventListener("wheel", markActivity, { capture: true, passive: true });
    window.addEventListener("pointermove", markMove, { capture: true, passive: true });

    // 1s idle check (also checks physical & virtual gamepad activity so controller players never trigger false AFK)
    setInterval(() => {
      if (userExited || bgTimedOut || document.visibilityState === "hidden") return;
      // Check active gamepad input
      try {
        const pads = navigator.getGamepads ? (navigator.getGamepads() || []) : [];
        let padActive = false;
        for (const p of pads) {
          if (!p) continue;
          if (p.buttons && p.buttons.some((b) => b && b.pressed)) { padActive = true; break; }
          if (p.axes && p.axes.some((a) => Math.abs(a) > 0.25)) { padActive = true; break; }
        }
        if (padActive) {
          lastActivityAt = Date.now();
          if (afkState.active && afkState.reason === "idle" && !afkManualLocked) {
            exitAfk("gamepad");
          }
          return;
        }
      } catch (_e) {}

      const idleLimitSec = Number(state.afkIdleSec || 0);
      if (idleLimitSec <= 0 || afkManualLocked) return;
      if (!afkState.active && (Date.now() - lastActivityAt) >= idleLimitSec * 1000) {
        enterAfk("idle");
      }
    }, 1000);

    // Test / inspection hook
    window.__LP_AFK_DEBUG__ = {
      getState: () => ({ ...afkState, manualLocked: afkManualLocked, idleSec: state.afkIdleSec, lastSentBitrateKbps }),
      triggerIdle: () => { lastActivityAt = Date.now() - (Math.max(60, Number(state.afkIdleSec || 120)) + 5) * 1000; enterAfk("idle"); },
      triggerBg: () => enterAfk("bg"),
      triggerVisible: () => { if (afkState.active && afkState.reason === "bg") { if (afkManualLocked) enterAfk("manual"); else exitAfk("visible"); } },
      toggleManual: () => toggleManualAfk(),
      computeTargetBitrateKbps,
    };
  }

  function init() {
    layer = document.createElement("div");
    layer.id = "lp-tc-layer";
    isolateFromStream(layer, false);
    layer.addEventListener("click", (e) => {
      if (editMode && e.target === layer) {
        closeDrawer();
      }
    });

    ball = document.createElement("div");
    ball.id = "lp-tc-ball";
    ball.textContent = "🎮";
    ball.title = T.title;
    ball.tabIndex = 0;
    ball.setAttribute("role","button");
    ball.setAttribute("aria-label",T.title);
    ball.addEventListener("keydown",e=>{
      if (e.key==="Enter" || e.key===" ") {
        e.preventDefault();
        if (!e.repeat) toggleGpPop();
      }
    });
    isolateFromStream(ball, false);
    bindEditDrag(ball, state.ball, () => {
      if (editMode) setEditMode(false);
      else toggleGpPop();
    }, true);

    gpBackdrop = document.createElement("div");
    gpBackdrop.id = "lp-gp-backdrop";
    isolateFromStream(gpBackdrop, true);
    // Use pointerdown (never fired by delayed mobile ghost-click after pointerup) + 250ms open guard
    gpBackdrop.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (performance.now() - gpPopOpenedAt < 250) return;
      toggleGpPop(false);
    });

    gpPop = document.createElement("div");
    gpPop.id = "lp-gp-pop";
    isolateFromStream(gpPop, true);

    toastEl = document.createElement("div");
    toastEl.id = "lp-tc-toast";

    backdrop = document.createElement("div");
    backdrop.id = "lp-tc-backdrop";
    isolateFromStream(backdrop, true);
    backdrop.addEventListener("click", () => closeAllCenterMenus());

    menu = document.createElement("div");
    menu.id = "lp-tc-menu";
    isolateFromStream(menu, true);

    afkMenu = document.createElement("div");
    afkMenu.id = "lp-afk-menu";
    isolateFromStream(afkMenu, true);

    modeMenu = document.createElement("div");
    modeMenu.id = "lp-mode-menu";
    isolateFromStream(modeMenu, true);

    editBar = document.createElement("div");
    editBar.id = "lp-tc-editbar";
    isolateFromStream(editBar, true);

    drawer = document.createElement("div");
    drawer.id = "lp-tc-drawer";
    drawer.addEventListener("keydown",e=>{
      if (e.key==="Enter" && !e.isComposing && e.target.id==="lpd-lbl") {
        e.preventDefault();
        drawer.querySelector("#lpd-ok")?.click();
      }
    });
    isolateFromStream(drawer, true);

    document.addEventListener("contextmenu",e=>{
      if (controlsEnabled && e.target.closest?.("canvas,video,#lp-tc-layer,#lp-tc-ball")) e.preventDefault();
    },true);
    document.body.appendChild(layer);
    document.body.appendChild(ball);
    document.body.appendChild(gpBackdrop);
    document.body.appendChild(gpPop);
    document.body.appendChild(toastEl);
    document.body.appendChild(backdrop);
    document.body.appendChild(menu);
    document.body.appendChild(afkMenu);
    document.body.appendChild(modeMenu);
    document.body.appendChild(editBar);
    document.body.appendChild(drawer);

    buildVkbd();

    // Allow Escape key to close menu / popover / drawer cleanly
    window.addEventListener("keydown", (e) => {
      if (document.getElementById("lp-confirm-backdrop") || document.getElementById("lp-confirm") || e.key !== "Escape") return;
      if (gpPopOpen) {
        e.preventDefault();
        e.stopPropagation();
        toggleGpPop(false);
      } else if (menuOpen || afkMenuOpen || modeMenuOpen) {
        e.preventDefault();
        e.stopPropagation();
        closeAllCenterMenus();
      } else if (drawer && drawer.classList.contains("open")) {
        e.preventDefault();
        e.stopPropagation();
        closeDrawer();
      } else if (vkbdOpen && !e.isTrusted) {
        // Synthetic Esc from the 104-key virtual keyboard itself should go to the remote PC, not close the keyboard!
      }
    }, true);

    enhanceSidebar();
    if (window.LumiNoxePlugins && typeof window.LumiNoxePlugins.refreshSidebar === "function") {
      window.LumiNoxePlugins.refreshSidebar();
      window.LumiNoxePlugins.registerPopup("tc_menu", menu, () => toggleMenu(false));
      window.LumiNoxePlugins.registerPopup("afk_menu", afkMenu, () => toggleAfkMenu(false));
      window.LumiNoxePlugins.registerPopup("mode_menu", modeMenu, () => toggleModeMenu(false));
      window.LumiNoxePlugins.registerPopup("vkbd", vkbd, () => toggleVkbd(false));
      window.LumiNoxePlugins.registerPopup("editbar", editBar, () => setEditMode(false));
      window.LumiNoxePlugins.registerPopup("drawer", drawer, () => closeDrawer());
      window.LumiNoxePlugins.registerPopup("gp_pop", gpPop, () => toggleGpPop(false));
      window.LumiNoxePlugins.syncUiCursor();
    }
    const sbRoot = document.getElementById("sidebar-root") || document.body;
    const sbObs = new MutationObserver(() => {
      enhanceSidebar();
      if (window.LumiNoxePlugins && typeof window.LumiNoxePlugins.refreshSidebar === "function") {
        window.LumiNoxePlugins.refreshSidebar();
      }
      // Discard mutations caused by enhanceSidebar() itself so it can never spin in a microtask loop
      sbObs.takeRecords();
    });
    sbObs.observe(sbRoot, { childList: true, subtree: true });

    // Suppress moonlight-web's redundant "Hold ESC to exit fullscreen" notification toast
    const suppressEscToast = () => {
      const nl = document.getElementById("notification-list");
      if (!nl) return;
      for (const child of Array.from(nl.children)) {
        const txt = (child.innerText || child.textContent || "").toLowerCase();
        if (
          txt.includes("hold esc") ||
          txt.includes("按住 esc") ||
          txt.includes("按住esc") ||
          txt.includes("segure esc") ||
          txt.includes("maintenir la touche echap") ||
          txt.includes("esc 키를")
        ) {
          child.style.display = "none";
          try { child.remove(); } catch (_e) {}
        }
      }
    };
    const notifList = document.getElementById("notification-list");
    if (notifList) {
      suppressEscToast();
      new MutationObserver(suppressEscToast).observe(notifList, { childList: true, subtree: true });
    }

  // ==================== 15. Mobile 2-Finger Pinch-Zoom & 3-Finger Pan ====================
  // Transforms `.video-stream` while preserving native translate(-50%, -50%) centering so
  // moonlight-web's getBoundingClientRect() keeps single-finger direct touch 100% pixel-accurate.
  function initTouchZoomPan() {
    let zoom = 1.0;
    let panX = 0;
    let panY = 0;
    let gestureMode = ""; // "" | "pinch" | "pan" | "cooldown"
    let startDist = 0;
    let startZoom = 1.0;
    let startMidX = 0;
    let startMidY = 0;
    let startPanX = 0;
    let startPanY = 0;

    const resetLabels = {
      "zh-CN": "重置",
      "zh-TW": "重設",
      en: "Reset",
      ja: "リセット",
    };
    const resetTxt = resetLabels[LANG] || resetLabels.en;

    const zoomPill = document.createElement("button");
    zoomPill.type = "button";
    zoomPill.id = "lp-zoom-pill";
    zoomPill.style.cssText =
      "position:fixed;bottom:16px;left:50%;transform:translateX(-50%);z-index:99997;" +
      "background:rgba(15,23,42,0.82);color:#e2e8f0;border:1px solid rgba(96,165,250,0.45);" +
      "border-radius:999px;padding:4px 12px;font:600 12px/1.3 -apple-system,BlinkMacSystemFont,'Segoe UI','Microsoft YaHei',sans-serif;" +
      "backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px);box-shadow:0 4px 14px rgba(0,0,0,0.35);" +
      "display:none;cursor:pointer;touch-action:manipulation;";
    isolateFromStream(zoomPill, true);
    document.body.appendChild(zoomPill);

    function getStreamEl() {
      return document.querySelector("video.video-stream, canvas.video-stream, .video-stream");
    }

    function clampPan(el) {
      const vw = window.innerWidth || 1;
      const vh = window.innerHeight || 1;
      const bw = (el && el.offsetWidth) || vw;
      const bh = (el && el.offsetHeight) || vh;
      const maxX = Math.max(Math.round(vw * 0.25), Math.round((bw * (zoom - 1)) / 2 + 40));
      const maxY = Math.max(Math.round(vh * 0.25), Math.round((bh * (zoom - 1)) / 2 + 40));
      if (panX > maxX) panX = maxX;
      if (panX < -maxX) panX = -maxX;
      if (panY > maxY) panY = maxY;
      if (panY < -maxY) panY = -maxY;
    }

    function applyTransform() {
      const el = getStreamEl();
      if (!el) return;
      if (zoom <= 1.02 && Math.abs(panX) < 3 && Math.abs(panY) < 3) {
        zoom = 1.0;
        panX = 0;
        panY = 0;
        el.style.transformOrigin = "";
        el.style.transform = "";
        zoomPill.style.display = "none";
        return;
      }
      clampPan(el);
      el.style.transformOrigin = "center center";
      el.style.transform = `translate(calc(-50% + ${panX.toFixed(1)}px), calc(-50% + ${panY.toFixed(1)}px)) scale(${zoom.toFixed(4)})`;
      zoomPill.textContent = `🔍 ${zoom.toFixed(1)}× · ${resetTxt}`;
      zoomPill.style.display = "block";
    }

    function resetView() {
      zoom = 1.0;
      panX = 0;
      panY = 0;
      applyTransform();
    }

    zoomPill.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      resetView();
    });

    function isUiTouch(target) {
      if (!target || typeof target.closest !== "function") return false;
      return Boolean(
        target.closest(
          "#lp-tc-layer, #lp-tc-ball, #lp-vkbd, #lp-tc-menu, #lp-afk-menu, #lp-mode-menu, " +
          "#lp-tc-editbar, #lp-tc-drawer, #lp-gp-pop, #lp-gp-backdrop, #lp-afk-pill, #lp-zoom-pill, " +
          "#lp-bg-card, #sidebar-root, .sidebar, #modal-overlay"
        )
      );
    }

    function allNonUi(touchList) {
      for (let i = 0; i < touchList.length; i++) {
        if (isUiTouch(touchList[i].target)) return false;
      }
      return true;
    }

    function beginPinch(touches) {
      const t0 = touches[0], t1 = touches[1];
      gestureMode = "pinch";
      startDist = Math.max(10, Math.hypot(t1.clientX - t0.clientX, t1.clientY - t0.clientY));
      startZoom = zoom;
      startMidX = (t0.clientX + t1.clientX) / 2;
      startMidY = (t0.clientY + t1.clientY) / 2;
      startPanX = panX;
      startPanY = panY;
    }

    function beginPan(touches) {
      gestureMode = "pan";
      startMidX = (touches[0].clientX + touches[1].clientX + touches[2].clientX) / 3;
      startMidY = (touches[0].clientY + touches[1].clientY + touches[2].clientY) / 3;
      startPanX = panX;
      startPanY = panY;
    }

    window.addEventListener("touchstart", (e) => {
      if (editMode || menuOpen || afkMenuOpen || modeMenuOpen || gpPopOpen || document.getElementById("lp-confirm-backdrop") || document.getElementById("lp-confirm")) return;
      const n = e.touches.length;
      if (n === 2 && allNonUi(e.touches)) {
        beginPinch(e.touches);
        e.preventDefault();
        e.stopPropagation();
      } else if (n === 3 && allNonUi(e.touches)) {
        beginPan(e.touches);
        e.preventDefault();
        e.stopPropagation();
      } else if (gestureMode && n > 0) {
        e.preventDefault();
        e.stopPropagation();
      }
    }, { capture: true, passive: false });

    window.addEventListener("touchmove", (e) => {
      if (!gestureMode) return;
      const n = e.touches.length;
      if (gestureMode === "pinch" && n === 2) {
        e.preventDefault();
        e.stopPropagation();
        const t0 = e.touches[0], t1 = e.touches[1];
        const dist = Math.max(10, Math.hypot(t1.clientX - t0.clientX, t1.clientY - t0.clientY));
        const nextZoom = Math.max(1.0, Math.min(4.0, startZoom * (dist / startDist)));
        const midX = (t0.clientX + t1.clientX) / 2;
        const midY = (t0.clientY + t1.clientY) / 2;
        const cx = (window.innerWidth || 1) / 2;
        const cy = (window.innerHeight || 1) / 2;
        const ratio = nextZoom / startZoom;
        // Keep pinch focal point anchored smoothly under the user's two fingers
        zoom = nextZoom;
        if (zoom <= 1.02) {
          zoom = 1.0;
          panX = 0;
          panY = 0;
        } else {
          panX = (midX - cx) - ((startMidX - cx) - startPanX) * ratio;
          panY = (midY - cy) - ((startMidY - cy) - startPanY) * ratio;
        }
        applyTransform();
      } else if (gestureMode === "pan" && n === 3) {
        e.preventDefault();
        e.stopPropagation();
        const midX = (e.touches[0].clientX + e.touches[1].clientX + e.touches[2].clientX) / 3;
        const midY = (e.touches[0].clientY + e.touches[1].clientY + e.touches[2].clientY) / 3;
        panX = startPanX + (midX - startMidX);
        panY = startPanY + (midY - startMidY);
        applyTransform();
      } else {
        e.preventDefault();
        e.stopPropagation();
      }
    }, { capture: true, passive: false });

    const onTouchFinish = (e) => {
      if (!gestureMode) return;
      const n = e.touches.length;
      if (n === 0) {
        gestureMode = "";
      } else if (n === 2 && gestureMode === "pan") {
        beginPinch(e.touches);
      } else {
        // Hold cooldown until all fingers lift so releasing 2/3 fingers doesn't cause a stray click
        gestureMode = "cooldown";
      }
      e.preventDefault();
      e.stopPropagation();
    };
    window.addEventListener("touchend", onTouchFinish, { capture: true, passive: false });
    window.addEventListener("touchcancel", onTouchFinish, { capture: true, passive: false });

    window.addEventListener("resize", () => {
      if (zoom > 1.0 || panX !== 0 || panY !== 0) applyTransform();
    });

    window.__LP_ZOOM_DEBUG__ = {
      getState: () => ({ zoom, panX, panY }),
      setView: (z, x, y) => { zoom = Math.max(1, Math.min(4, Number(z) || 1)); panX = Number(x) || 0; panY = Number(y) || 0; applyTransform(); },
      reset: resetView,
    };
  }

    applyGamepadSkin(state.gamepadType);
    renderOverlay();
    syncSunshineGamepad(false);
    initBackgroundKeepAlive();
    initAfkPowerSaver();
    initTouchZoomPan();

    // Auto-disable virtual gamepad & hide virtual gamepad overlay whenever a real physical gamepad connects
    window.addEventListener("gamepadconnected", (e) => {
      const id = (e && e.gamepad && e.gamepad.id) || "";
      if (id.indexOf("LumiNoxe Virtual Controller") >= 0) return;
      disconnectVirtualGamepad();
      toggleGpPop(false);
      renderOverlay();
    });
    window.addEventListener("gamepaddisconnected", (e) => {
      const id = (e && e.gamepad && e.gamepad.id) || "";
      if (id.indexOf("LumiNoxe Virtual Controller") >= 0) return;
      setTimeout(() => renderOverlay(), 120);
    });
    setInterval(() => {
      if (hasRealPhysicalGamepad() && (vgpConnected || (layer && layer.style.display !== "none" && hasGamepadControls() && !editMode))) {
        disconnectVirtualGamepad();
        renderOverlay();
      }
    }, 1500);
  }

  let tcInitialized = false;
  let controlsEnabled = false;
  window.addEventListener("lp-page", event => {
    if (!controlsEnabled) return;
    const open = {"lp-tc-menu":toggleMenu,"lp-mode-menu":toggleModeMenu,"lp-afk-menu":toggleAfkMenu}[event.detail];
    if (open) open(true);
  });
  let _tcResizeTimer = 0;
  let _tcLastW = window.innerWidth, _tcLastH = window.innerHeight;
  window.addEventListener("resize", () => {
    if (!controlsEnabled || state.layout.preset !== "pad") return;
    if (Math.abs(window.innerWidth - _tcLastW) < 24 && Math.abs(window.innerHeight - _tcLastH) < 24) return;
    clearTimeout(_tcResizeTimer);
    _tcResizeTimer = setTimeout(() => {
      if (!controlsEnabled || state.layout.preset !== "pad" || activeResetters.size) return;
      _tcLastW = window.innerWidth;
      _tcLastH = window.innerHeight;
      renderOverlay();
    }, 180);
  });
  function startTouchControls() {
    controlsEnabled = true;
    applyScreenFillMode(getScreenFillMode(), false);
    registerTouchSidebarButtons();
    if (tcInitialized) {
      renderOverlay();
      if (ball) renderBall();
      return;
    }
    tcInitialized = true;
    init();
  }

  function teardownTouchControls() {
    controlsEnabled = false;
    unregisterTouchSidebarButtons();
    closeAllCenterMenus();
    toggleVkbd(false);
    toggleGpPop(false);
    setEditMode(false);
    disconnectVirtualGamepad();
    if (layer) layer.style.display = "none";
    if (ball) ball.style.display = "none";
  }

  if (window.LumiNoxePlugins) {
    window.LumiNoxePlugins.register({
      id: "touch_controls",
      icon: "🕹️",
      scope: "stream",
      order: 80,
      defaultEnabled: true,
      name: {
        "zh-CN": "触控虚拟按键 / 键盘 / 挂机",
        "zh-TW": "觸控虛擬按鍵 / 鍵盤 / 掛機",
        en: "Touch Controls, Keyboard & AFK",
        ja: "仮想パッド・キーボード・省電力",
      },
      desc: {
        "zh-CN": "虚拟按键与手柄、104 键虚拟键盘、挂机降码率、模式切换与手势缩放",
        "zh-TW": "虛擬按鍵與手把、104 鍵虛擬鍵盤、掛機降碼率、模式切換與手勢縮放",
        en: "Virtual touch/gamepad overlay, 104-key keyboard, AFK saver & pinch zoom",
        ja: "仮想キー/パッド、104キーキーボード、省電力・ピンチ拡大",
      },
      setup: startTouchControls,
      teardown: teardownTouchControls,
    });
  } else if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", startTouchControls);
  } else {
    startTouchControls();
  }
})();
