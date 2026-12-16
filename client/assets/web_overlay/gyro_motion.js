// LumiNoxe Gyroscope & Motion Space Passthrough (HTTPS Stream Overlay)
// Inspired by MotionStudio (https://github.com/hotuns/MotionStudio) & GamepadMotionHelpers (MIT)
// Supports:
//   - Motion Spaces: Player Space, World Space, Local Pitch+Yaw, Local Pitch+Roll, Native 6-Axis Raw
//   - Outputs: Virtual PlayStation (DS4/PS5) / Nintendo (Switch Pro) ControllerMotion, or Mouse Relative Aim
//   - Automatic landscape/portrait axis remapping, complementary gravity fusion, 2s stillness calibration
(function () {
  "use strict";
  if (window.__LP_GYRO_MOTION_INIT__) return;
  window.__LP_GYRO_MOTION_INIT__ = true;

  const CFG_KEY_PHONE = "lp_gyro_cfg_phone_v1";
  const CFG_KEY_GAMEPAD = "lp_gyro_cfg_gamepad_v1";
  const CAL_KEY_PHONE = "lp_gyro_cal_phone_v1";
  const CAL_KEY_GAMEPAD = "lp_gyro_cal_gamepad_v1";
  const STATE_KEY = "lp_gyro_active_mode_v1";
  const G_STD = 9.80665;
  const DEG2RAD = Math.PI / 180;
  const RAD2DEG = 180 / Math.PI;

  function detectLang() {
    try {
      const p = new URLSearchParams(location.search).get("lang");
      if (p) {
        const low = p.toLowerCase();
        if (low.startsWith("zh-tw") || low.startsWith("zh-hk") || low.startsWith("zh-hant")) return "zh-TW";
        if (low.startsWith("zh")) return "zh-CN";
        if (low.startsWith("ja")) return "ja";
        if (low.startsWith("en")) return "en";
      }
    } catch (_e) {}
    const nav = (navigator.language || "en").toLowerCase();
    if (nav.startsWith("zh-tw") || nav.startsWith("zh-hk") || nav.startsWith("zh-hant")) return "zh-TW";
    if (nav.startsWith("zh")) return "zh-CN";
    if (nav.startsWith("ja")) return "ja";
    return "en";
  }

  const LANG = detectLang();
  const I18N = {
    "zh-CN": {
      sb_btn: "体感陀螺仪",
      on: "已开",
      off: "已关",
      title: "体感陀螺仪透传",
      enable: "启用陀螺仪",
      start_phone: "启动手机陀螺仪",
      start_gamepad: "启动手柄陀螺仪",
      editing_cfg: "当前独立配置",
      prof_phone: "手机配置",
      prof_gamepad: "手柄配置",
      repick_hid: "换手柄/重连",
      gp_source: "手柄陀螺仪来源",
      src_auto: "⚡ 自动(本地桥优先)",
      src_bridge: "🔌 本地桥(HID/DSU)",
      src_webhid: "🌐 浏览器 WebHID",
      src_apk: "📱 安卓客户端原生接管",
      apk_no_pad: "安卓客户端已就绪，暂未检测到带陀螺仪的外接手柄（请用蓝牙/USB 连接 PS4/PS5/Switch 手柄，并确保系统为 Android 12+）。",
      dsu_port: "DSU 端口",
      bridge_offline: "未检测到本机 LumiNoxeClient (47999/8092)，请启动控制端 LumiNoxeClient，或切到「浏览器 WebHID」。",
      bridge_wait: "本地桥已连接，等待手柄陀螺仪数据（请切至 PS4/PS5/Switch 模式，或开启 DS4Windows / 飞智空间站 DSU 26760）。",
      hid_http_warn: "当前为 HTTP 页面，Chrome 已禁用 WebHID；请启动本机 LumiNoxeClient 走「本地桥」，或改用 HTTPS。",
      hid_no_api: "当前浏览器未开放 WebHID 接口，无法直接读取外设手柄内置陀螺仪（请改用手机陀螺仪，或启动本机 LumiNoxeClient 本地桥）。",
      hid_no_imu: "已连接外设手柄，但暂未收到陀螺仪数据，请确认手柄已开启并尝试重新点击启动。",
      output: "输出目标",
      out_ctrl: "🎮 手柄体感透传",
      out_mouse: "🖱️ 鼠标体感瞄准",
      ctrl_out: "手柄映射方式",
      co_gyro: "🎯 原生陀螺仪",
      co_rstick: "🕹️ 模拟右摇杆",
      co_lstick: "🕹️ 模拟左摇杆",
      hid_empty_pick: "未选择到 WebHID 手柄（提示：安卓浏览器 WebHID 通常仅支持 USB-C 有线连接手柄，蓝牙手柄常被系统屏蔽；PC 端 Chrome/Edge 同时支持有线和蓝牙）。",
      ctrl_type: "虚拟手柄类型",
      ct_ps: "PS4 / PS5 (DS4/DualSense)",
      ct_ns: "Switch Pro (Nintendo)",
      space: "体感空间模式",
      sp_player: "玩家空间",
      sp_world: "世界空间",
      sp_local_yaw: "本地·偏航",
      sp_local_roll: "本地·横滚",
      sp_native: "原生六轴",
      sp_desc_player: "参考 MotionStudio 玩家空间：融合重力方向，无论坐姿/躺姿倾斜握持，左右转向都自然贴合视角。",
      sp_desc_world: "参考 MotionStudio 世界空间：严格锁定重力地平线，手机大幅歪斜时上下俯仰仍保持垂直于地面。",
      sp_desc_local_yaw: "本地空间（俯仰+偏航）：直接使用机身俯仰与水平偏航角速度，经典手柄体感手感。",
      sp_desc_local_roll: "本地空间（俯仰+横滚）：用左右倾斜（横滚）控制水平转向，类似 Switch 掌机体感。",
      sp_desc_native: "原生六轴直通：将校准后的原始三轴陀螺仪与三轴加速度直接发给虚拟手柄，交给游戏/模拟器自行解算。",
      sens: "灵敏度",
      vscale: "垂直比例",
      smooth: "防抖平滑",
      deadzone: "静止死区",
      inv_x: "反转水平",
      inv_y: "反转垂直",
      swap_xy: "交换 X/Y 轴",
      auto_cal: "自动静置校准",
      use_quat: "硬件四元数防漂移",
      hid_btn: "🎮 接管外设手柄陀螺仪 (PS4/PS5/NS)",
      hid_connected: "已接管外设陀螺仪",
      hid_disconnect: "断开外设接管",
      hid_android_note: "检测到外接 PS/NS 手柄，但安卓浏览器未开放 WebHID 接口，无法读取手柄内置陀螺仪（当前继续使用手机陀螺仪；PC 端 Chrome/Edge 支持直接接管外设手柄陀螺仪）。",
      calibrate: "⚖️ 2秒静置校准",
      calibrating: "正在校准，请放平静置…",
      cal_done: "校准完成",
      cal_reset: "重置校准",
      http_warn: "当前为非 HTTPS 页面，浏览器已屏蔽手机陀螺仪。请改用 HTTPS 远程网址串流（同局域网可走帧速模式 P2P 直连）。",
      no_sensor: "当前设备未检测到陀螺仪数据，请确认在手机浏览器中打开并授予运动传感器权限。",
      perm_denied: "运动传感器权限被拒绝，请在浏览器/系统设置中允许访问。",
      waiting_stream: "等待串流控制通道就绪…",
      hint_ctrl: "提示：请确保被控端 Sunshine 手柄类型设为「自动 / DS4 / DS5」以接收原生体感。",
      status_idle: "未开启",
      status_active: "运行中",
    },
    "zh-TW": {
      sb_btn: "體感陀螺儀",
      on: "已開",
      off: "已關",
      title: "體感陀螺儀透傳",
      enable: "啟用陀螺儀",
      start_phone: "啟動手機陀螺儀",
      start_gamepad: "啟動手把陀螺儀",
      editing_cfg: "目前獨立設定",
      prof_phone: "手機設定",
      prof_gamepad: "手把設定",
      repick_hid: "換手把/重連",
      gp_source: "手把陀螺儀來源",
      src_auto: "⚡ 自動(本地橋優先)",
      src_bridge: "🔌 本地橋(HID/DSU)",
      src_webhid: "🌐 瀏覽器 WebHID",
      src_apk: "📱 Android 客戶端原生接管",
      apk_no_pad: "Android 客戶端已就緒，尚未偵測到帶陀螺儀的外接手把（請以藍牙/USB 連接 PS4/PS5/Switch 手把，需 Android 12+）。",
      dsu_port: "DSU 連接埠",
      bridge_offline: "未偵測到本機 LumiNoxeClient (47999/8092)，請啟動控制端 LumiNoxeClient 或切換至 WebHID。",
      bridge_wait: "已連本地橋，等待手把陀螺儀資料（請切至 PS4/PS5/Switch 模式，或開啟 DS4Windows / 飛智 DSU 26760）。",
      hid_http_warn: "目前為 HTTP 頁面，Chrome 已停用 WebHID；請啟動本機 LumiNoxeClient 使用「本地橋」，或改用 HTTPS。",
      hid_no_api: "目前瀏覽器未開放 WebHID 介面，無法讀取外接手把內建陀螺儀。",
      hid_no_imu: "已連線外接手把，但尚未收到陀螺儀資料。",
      output: "輸出目標",
      out_ctrl: "🎮 手把體感透傳",
      out_mouse: "🖱️ 滑鼠體感瞄準",
      ctrl_out: "手把映射方式",
      co_gyro: "🎯 原生陀螺儀",
      co_rstick: "🕹️ 模擬右搖桿",
      co_lstick: "🕹️ 模擬左搖桿",
      hid_empty_pick: "未選擇到 WebHID 手把（提示：Android 瀏覽器 WebHID 通常僅支援 USB-C 有線手把，藍牙手把常被系統封鎖）。",
      ctrl_type: "虛擬手把類型",
      ct_ps: "PS4 / PS5 (DS4/DualSense)",
      ct_ns: "Switch Pro (Nintendo)",
      space: "體感空間模式",
      sp_player: "玩家空間",
      sp_world: "世界空間",
      sp_local_yaw: "本地·偏航",
      sp_local_roll: "本地·橫滾",
      sp_native: "原生六軸",
      sp_desc_player: "參考 MotionStudio 玩家空間：融合重力方向，無論坐姿/躺姿傾斜握持，左右轉向都自然貼合視角。",
      sp_desc_world: "參考 MotionStudio 世界空間：嚴格鎖定重力地平線，手機大幅歪斜時上下俯仰仍保持垂直於地面。",
      sp_desc_local_yaw: "本地空間（俯仰+偏航）：直接使用機身俯仰與水平偏航角速度，經典手把體感手感。",
      sp_desc_local_roll: "本地空間（俯仰+橫滾）：用左右傾斜（橫滾）控制水平轉向，類似 Switch 掌機體感。",
      sp_desc_native: "原生六軸直通：將校準後的原始三軸陀螺儀與三軸加速度直接發給虛擬手把，交給遊戲/模擬器自行解算。",
      sens: "靈敏度",
      vscale: "垂直比例",
      smooth: "防抖平滑",
      deadzone: "靜止死區",
      inv_x: "反轉水平",
      inv_y: "反轉垂直",
      swap_xy: "交換 X/Y 軸",
      auto_cal: "自動靜置校準",
      use_quat: "硬體四元數防漂移",
      hid_btn: "🎮 接管外接手把陀螺儀 (PS4/PS5/NS)",
      hid_connected: "已接管外接陀螺儀",
      hid_disconnect: "中斷外接接管",
      hid_android_note: "偵測到外接 PS/NS 手把，但安卓瀏覽器未開放 WebHID 介面，無法讀取手把內建陀螺儀（目前繼續使用手機陀螺儀；PC 端 Chrome/Edge 支援直接接管）。",
      calibrate: "⚖️ 2秒靜置校準",
      calibrating: "正在校準，請放平靜置…",
      cal_done: "校準完成",
      cal_reset: "重設校準",
      http_warn: "目前為非 HTTPS 頁面，瀏覽器已封鎖手機陀螺儀。請改用 HTTPS 遠端網址串流。",
      no_sensor: "目前裝置未偵測到陀螺儀資料，請確認使用手機瀏覽器並授予感測器權限。",
      perm_denied: "運動感測器權限遭拒，請在瀏覽器/系統設定中允許存取。",
      waiting_stream: "等待串流控制通道就緒…",
      hint_ctrl: "提示：請確保被控端 Sunshine 手把類型設為「自動 / DS4 / DS5」以接收原生體感。",
      status_idle: "未開啟",
      status_active: "執行中",
    },
    en: {
      sb_btn: "Gyro Motion",
      on: "ON",
      off: "OFF",
      title: "Gyroscope Passthrough",
      enable: "Enable Gyro",
      start_phone: "Start Phone Gyro",
      start_gamepad: "Start Gamepad Gyro",
      editing_cfg: "Editing Profile",
      prof_phone: "Phone Profile",
      prof_gamepad: "Gamepad Profile",
      repick_hid: "Switch / Retry",
      gp_source: "Gamepad Gyro Source",
      src_auto: "⚡ Auto (Local Bridge)",
      src_bridge: "🔌 Local Bridge (HID/DSU)",
      src_webhid: "🌐 Browser WebHID",
      src_apk: "📱 Android App Native IMU",
      apk_no_pad: "Android app bridge ready, waiting for external controller IMU (connect PS4/PS5/Switch via BT or USB on Android 12+).",
      dsu_port: "DSU Port",
      bridge_offline: "Local LumiNoxeClient (47999/8092) not detected. Start LumiNoxeClient locally or switch to Browser WebHID.",
      bridge_wait: "Local bridge connected, waiting for IMU (set controller to PS4/PS5/Switch mode, or enable DS4Windows / Flydigi DSU 26760).",
      hid_http_warn: "Plain HTTP disables Chrome WebHID. Start local LumiNoxeClient to use Local Bridge, or open via HTTPS.",
      hid_no_api: "This browser does not expose WebHID, so external controller IMU cannot be read here.",
      hid_no_imu: "External controller connected, but no IMU packets received yet.",
      output: "Output Target",
      out_ctrl: "🎮 Controller Motion",
      out_mouse: "🖱️ Mouse Aim",
      ctrl_out: "Controller Mapping",
      co_gyro: "🎯 Native Gyro",
      co_rstick: "🕹️ Right Stick",
      co_lstick: "🕹️ Left Stick",
      hid_empty_pick: "No WebHID controller selected (Note: Android browser WebHID usually only exposes USB-C wired controllers, not Bluetooth; Desktop Chrome/Edge supports both).",
      ctrl_type: "Virtual Controller",
      ct_ps: "PS4 / PS5 (DS4/DualSense)",
      ct_ns: "Switch Pro (Nintendo)",
      space: "Motion Space",
      sp_player: "Player Space",
      sp_world: "World Space",
      sp_local_yaw: "Local Yaw",
      sp_local_roll: "Local Roll",
      sp_native: "Native 6-Axis",
      sp_desc_player: "MotionStudio Player Space: blends yaw & roll via gravity so turning feels natural at any holding angle.",
      sp_desc_world: "MotionStudio World Space: locks pitch/yaw to gravity horizon even when phone is rolled sideways.",
      sp_desc_local_yaw: "Local Pitch + Yaw: direct device pitch & yaw angular velocity.",
      sp_desc_local_roll: "Local Pitch + Roll: tilt left/right (roll) steers horizontally, like handheld Switch gyro.",
      sp_desc_native: "Native 6-Axis Raw: passes calibrated 3-axis gyro & accel directly to virtual controller for native games/emulators.",
      sens: "Sensitivity",
      vscale: "Vertical Ratio",
      smooth: "Smoothing",
      deadzone: "Deadzone",
      inv_x: "Invert X",
      inv_y: "Invert Y",
      swap_xy: "Swap X/Y",
      auto_cal: "Auto Calibrate",
      use_quat: "HW Quaternion (No Drift)",
      hid_btn: "🎮 Use External Controller Gyro (PS4/PS5/NS)",
      hid_connected: "External Gyro Active",
      hid_disconnect: "Disconnect External Gyro",
      hid_android_note: "External PS/NS controller detected, but Android browsers do not expose WebHID/controller IMU. Using phone gyro instead (Desktop Chrome/Edge supports direct WebHID controller gyro).",
      calibrate: "⚖️ 2s Calibrate",
      calibrating: "Hold still for 2s…",
      cal_done: "Calibrated",
      cal_reset: "Reset Bias",
      http_warn: "Plain HTTP blocks mobile motion sensors. Use the HTTPS remote URL (WebRTC auto-uses LAN P2P on same Wi-Fi).",
      no_sensor: "No gyro samples received yet. Open on a mobile browser and allow motion sensor access.",
      perm_denied: "Motion sensor permission denied.",
      waiting_stream: "Waiting for stream control channel…",
      hint_ctrl: "Tip: Set Sunshine gamepad type to Auto / DS4 / DS5 to receive native motion data.",
      status_idle: "Idle",
      status_active: "Active",
    },
    ja: {
      sb_btn: "ジャイロ体感",
      on: "ON",
      off: "OFF",
      title: "ジャイロパススルー",
      enable: "ジャイロ有効化",
      start_phone: "スマホジャイロ起動",
      start_gamepad: "コントローラージャイロ起動",
      editing_cfg: "個別プロファイル",
      prof_phone: "スマホ設定",
      prof_gamepad: "コントローラー設定",
      repick_hid: "切替/再接続",
      gp_source: "ジャイロ入力ソース",
      src_auto: "⚡ 自動(ローカル橋優先)",
      src_bridge: "🔌 ローカル橋(HID/DSU)",
      src_webhid: "🌐 ブラウザ WebHID",
      src_apk: "📱 Androidアプリネイティブ",
      apk_no_pad: "Androidアプリ準備完了。外付けコントローラーのIMU待機中（Android 12+ で PS4/PS5/Switch を接続してください）。",
      dsu_port: "DSU ポート",
      bridge_offline: "ローカル LumiNoxeClient (47999/8092) が見つかりません。起動するか WebHID に切替えてください。",
      bridge_wait: "ローカル橋接続済み。IMU待機中（PS4/PS5/Switchモードにするか、DS4Windows等のDSU 26760を有効にしてください）。",
      hid_http_warn: "HTTP環境ではChromeのWebHIDが無効です。ローカル橋を使うかHTTPSで開いてください。",
      hid_no_api: "このブラウザはWebHID未対応のため外付けコントローラーのジャイロを読み取れません。",
      hid_no_imu: "コントローラー接続済みですがIMUデータが受信されていません。",
      output: "出力先",
      out_ctrl: "🎮 コントローラー体感",
      out_mouse: "🖱️ マウスエイム",
      ctrl_out: "コントローラー出力",
      co_gyro: "🎯 ネイティブジャイロ",
      co_rstick: "🕹️ 右スティック",
      co_lstick: "🕹️ 左スティック",
      hid_empty_pick: "WebHIDコントローラーが選択されませんでした（AndroidブラウザのWebHIDは通常USB有線のみ対応でBluetoothは制限されます）。",
      ctrl_type: "仮想コントローラー",
      ct_ps: "PS4 / PS5 (DS4/DualSense)",
      ct_ns: "Switch Pro (Nintendo)",
      space: "空間モード",
      sp_player: "プレイヤー空間",
      sp_world: "ワールド空間",
      sp_local_yaw: "ローカル・ヨー",
      sp_local_roll: "ローカル・ロール",
      sp_native: "ネイティブ6軸",
      sp_desc_player: "MotionStudio プレイヤー空間：重力方向を融合し、どの持ち方でも自然に左右旋回できます。",
      sp_desc_world: "MotionStudio ワールド空間：重力水平面に完全固定し、端末を傾けても上下軸がブレません。",
      sp_desc_local_yaw: "ローカル空間（ピッチ＋ヨー）：端末のピッチとヨー角速度をそのまま使用。",
      sp_desc_local_roll: "ローカル空間（ピッチ＋ロール）：左右の傾き（ロール）で水平旋回（携帯機風）。",
      sp_desc_native: "ネイティブ6軸直通：校正済み3軸ジャイロと加速度を仮想コントローラーへ直接送信します。",
      sens: "感度",
      vscale: "垂直比率",
      smooth: "スムージング",
      deadzone: "デッドゾーン",
      inv_x: "水平反転",
      inv_y: "垂直反転",
      swap_xy: "X/Y軸入替",
      auto_cal: "自動静止校正",
      use_quat: "HW四元数(ドリフト防止)",
      hid_btn: "🎮 外付けコントローラーのジャイロを使う (PS4/PS5/NS)",
      hid_connected: "外付けジャイロ稼働中",
      hid_disconnect: "外付けジャイロ切断",
      hid_android_note: "外付けPS/NSコントローラーを検出しましたが、AndroidブラウザはWebHID未対応のため内蔵ジャイロを読み取れません（スマホ本体ジャイロを使用中／PC版Chrome・Edgeで直接対応）。",
      calibrate: "⚖️ 2秒静止校正",
      calibrating: "2秒間静止してください…",
      cal_done: "校正完了",
      cal_reset: "校正リセット",
      http_warn: "HTTP接続ではブラウザがセンサーを遮断します。HTTPS経由でアクセスしてください。",
      no_sensor: "ジャイロ入力が検出されません。スマホブラウザでセンサー権限を許可してください。",
      perm_denied: "センサー権限が拒否されました。",
      waiting_stream: "配信制御チャネル待機中…",
      hint_ctrl: "ヒント：Sunshine側のゲームパッド設定を「自動 / DS4 / DS5」にしてください。",
      status_idle: "停止中",
      status_active: "動作中",
    },
  };
  const T = I18N[LANG] || I18N.en;

  const DEFAULT_PHONE_CFG = {
    output: "controller", // "controller" | "mouse"
    ctrlOutput: "gyro", // "gyro" | "rstick" | "lstick"
    controllerType: "playstation", // "playstation" | "nintendo"
    space: "native", // "player" | "world" | "local_yaw" | "local_roll" | "native"
    sensitivity: 1.0,
    verticalScale: 1.0,
    smoothingMs: 12,
    deadzoneDps: 0.0,
    invertX: false,
    invertY: false,
    swapXY: true,
    autoCalibrate: true,
    useQuat: true,
    yawRelaxFactor: 1.41,
    sideReductionThreshold: 0.125,
  };

  const DEFAULT_GAMEPAD_CFG = {
    output: "controller",
    ctrlOutput: "gyro", // "gyro" | "rstick" | "lstick"
    controllerType: "playstation",
    space: "native",
    sensitivity: 1.0,
    verticalScale: 1.0,
    smoothingMs: 0,
    deadzoneDps: 0.0,
    invertX: false,
    invertY: false,
    swapXY: false,
    autoCalibrate: true,
    useQuat: false,
    sourceMode: "auto", // "auto" | "bridge" | "webhid"
    dsuPort: 26760,
    yawRelaxFactor: 1.41,
    sideReductionThreshold: 0.125,
  };

  function loadProfile(name) {
    const key = name === "gamepad" ? CFG_KEY_GAMEPAD : CFG_KEY_PHONE;
    const def = name === "gamepad" ? DEFAULT_GAMEPAD_CFG : DEFAULT_PHONE_CFG;
    try {
      const raw = localStorage.getItem(key);
      if (raw) return Object.assign({}, def, JSON.parse(raw));
    } catch (_e) {}
    return Object.assign({}, def);
  }
  function saveProfile(name) {
    const key = name === "gamepad" ? CFG_KEY_GAMEPAD : CFG_KEY_PHONE;
    try {
      localStorage.setItem(key, JSON.stringify(profiles[name]));
    } catch (_e) {}
  }

  function loadCalFor(name) {
    const key = name === "gamepad" ? CAL_KEY_GAMEPAD : CAL_KEY_PHONE;
    try {
      const raw = localStorage.getItem(key);
      if (raw) {
        const j = JSON.parse(raw);
        if (typeof j.bx === "number" && typeof j.by === "number" && typeof j.bz === "number") return j;
      }
    } catch (_e) {}
    return { bx: 0, by: 0, bz: 0 };
  }
  function saveCalFor(name) {
    const key = name === "gamepad" ? CAL_KEY_GAMEPAD : CAL_KEY_PHONE;
    try {
      localStorage.setItem(key, JSON.stringify(cals[name]));
    } catch (_e) {}
  }

  const profiles = {
    phone: loadProfile("phone"),
    gamepad: loadProfile("gamepad"),
  };
  const cals = {
    phone: loadCalFor("phone"),
    gamepad: loadCalFor("gamepad"),
  };

  let activeMode = "off"; // "off" | "phone" | "gamepad"
  let viewProfile = "phone"; // "phone" | "gamepad"
  try {
    const savedMode = localStorage.getItem(STATE_KEY);
    if (savedMode === "phone" || savedMode === "gamepad") {
      viewProfile = savedMode;
    }
  } catch (_e) {}

  let cfg = profiles[viewProfile];
  let cal = cals[viewProfile];

  function selectProfile(name) {
    viewProfile = name === "gamepad" ? "gamepad" : "phone";
    cfg = profiles[viewProfile];
    cal = cals[viewProfile];
  }
  function saveCfg() {
    saveProfile(viewProfile);
    try {
      localStorage.setItem(STATE_KEY, activeMode);
    } catch (_e) {}
  }
  function saveCal() {
    saveCalFor(viewProfile);
  }
  function getRunCfg() {
    return activeMode === "gamepad" ? profiles.gamepad : profiles.phone;
  }
  function getRunCal() {
    return activeMode === "gamepad" ? cals.gamepad : cals.phone;
  }

  // Detect iOS WebKit (accelerationIncludingGravity sign is inverted vs Android/W3C)
  const isIOS =
    /iPad|iPhone|iPod/i.test(navigator.userAgent || "") ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);

  // Runtime state
  let listening = false;
  let activeSource = ""; // "BRIDGE-HID-PS5" | "BRIDGE-DSU" | "HID-PS4" | "HID-PS5" | "HID-NS" | "NATIVE" | "Q" | "M"
  let activeDeviceLabel = "";
  let quatSensor = null;
  let quatFallbackTimer = null;
  let prevQuat = null;
  let prevQuatTs = 0;
  let hidDevice = null;
  let hidKind = ""; // "ps4" | "ps5" | "ns"
  let hidLastTs = 0;
  let hidSwitchPktNum = 0;
  let hidValidFrames = 0;
  let hidLastReportInfo = "";
  let hidBtWakeSent = false;
  let hidWatchdogTimer = null;
  // Local LumiNoxeClient Gyro Bridge (Windows shared HID + Cemuhook DSU)
  let localBridgeWs = null;
  let localBridgePort = 0;
  let localBridgeReconnectTimer = null;
  let localBridgeWatchdogTimer = null;
  let localBridgeStatus = null; // last status JSON snapshot from local client
  let localBridgeFrames = 0;
  let controllerAnnouncedKey = ""; // `${csId}:${slot}:${type}`
  let slotUpgradedKey = ""; // `${csId}:${slot}`
  let csCounter = 0;
  const csIds = new WeakMap();
  let lastEventTs = 0;
  let sampleCount = 0;
  let hzWindowStart = 0;
  let currentHz = 0;
  let lastPitchDps = 0;
  let lastYawDps = 0;
  let lastRollDps = 0;
  let lastErrorMsg = "";
  let gotAnySample = false;

  // Gravity unit vector in screen-aligned Moonlight/SDL frame (+X right, +Y up, +Z out of screen)
  // Points in direction of gravity (downward, e.g., (0, -1, 0) when held upright).
  let gravX = 0;
  let gravY = -1;
  let gravZ = 0;
  let gravInit = false;

  // EMA smoothing state for 2D space output
  let smoothPitch = 0;
  let smoothYaw = 0;

  // Mouse sub-pixel accumulator
  let mouseRemX = 0;
  let mouseRemY = 0;

  // Calibration accumulator (manual 2s + continuous auto stillness calibration)
  let calibrating = false;
  let calStartTs = 0;
  let calLastUiTs = 0;
  let calSumX = 0;
  let calSumY = 0;
  let calSumZ = 0;
  let calN = 0;
  let stillRefX = 0;
  let stillRefY = 0;
  let stillRefZ = 0;
  let stillStartTs = 0;
  let stillSumX = 0;
  let stillSumY = 0;
  let stillSumZ = 0;
  let stillN = 0;
  let lastAutoSaveTs = 0;

  function getScreenAngle() {
    try {
      if (screen && screen.orientation && typeof screen.orientation.angle === "number") {
        return ((screen.orientation.angle % 360) + 360) % 360;
      }
    } catch (_e) {}
    if (typeof window.orientation === "number") {
      return ((window.orientation % 360) + 360) % 360;
    }
    return 0;
  }

  // Remap portrait device vector (vx, vy, vz) into current screen frame (+X right, +Y up, +Z out of screen)
  function remapToScreen(vx, vy, vz, angle) {
    if (angle === 90) return [-vy, vx, vz];
    if (angle === 270) return [vy, -vx, vz];
    if (angle === 180) return [-vx, -vy, vz];
    return [vx, vy, vz];
  }

  // Complementary gravity filter (rotates gravity by -gyro*dt, then blends gently with accel)
  function updateGravity(gxDps, gyDps, gzDps, axMs2, ayMs2, azMs2, dt, isWorld) {
    const aMag = Math.hypot(axMs2, ayMs2, azMs2);
    // In Moonlight/SDL frame: proper acceleration points UP (+Y when upright), so gravity vector points DOWN (-accel)
    let measGx = gravX;
    let measGy = gravY;
    let measGz = gravZ;
    let hasValidAccel = aMag > 2.0 && aMag < 25.0;
    if (hasValidAccel) {
      measGx = -axMs2 / aMag;
      measGy = -ayMs2 / aMag;
      measGz = -azMs2 / aMag;
    }

    if (!gravInit && hasValidAccel) {
      gravX = measGx;
      gravY = measGy;
      gravZ = measGz;
      gravInit = true;
      return;
    }

    // Rotate gravity vector in body frame by -omega * dt: d(g)/dt = -omega x g
    const wx = gxDps * DEG2RAD * dt;
    const wy = gyDps * DEG2RAD * dt;
    const wz = gzDps * DEG2RAD * dt;
    const nx = gravX - (wy * gravZ - wz * gravY);
    const ny = gravY - (wz * gravX - wx * gravZ);
    const nz = gravZ - (wx * gravY - wy * gravX);
    gravX = nx;
    gravY = ny;
    gravZ = nz;

    if (hasValidAccel) {
      // MotionStudio note: World Space uses slower gravity smoothing than Player Space
      const tau = isWorld ? 0.35 : 0.14;
      const alpha = 1 - Math.exp(-dt / tau);
      // Downweight accel correction when experiencing linear acceleration away from 1g
      const gErr = Math.abs(aMag - G_STD) / G_STD;
      const trust = Math.max(0.05, 1 - gErr * 2.0);
      const w = alpha * trust;
      gravX += (measGx - gravX) * w;
      gravY += (measGy - gravY) * w;
      gravZ += (measGz - gravZ) * w;
    }

    const len = Math.hypot(gravX, gravY, gravZ);
    if (len > 1e-5) {
      gravX /= len;
      gravY /= len;
      gravZ /= len;
    }
  }

  // Exact MotionStudio / GamepadMotionHelpers Player Space & World Space conversions
  function computeSpacePitchYaw(gx, gy, gz, space) {
    if (space === "local_yaw") {
      return [gx, gy];
    }
    if (space === "local_roll") {
      return [gx, gz];
    }
    if (space === "player") {
      // GamepadMotion::CalculatePlayerSpaceGyro
      const worldYaw = -(gravY * gy + gravZ * gz);
      const sign = worldYaw < 0 ? -1 : 1;
      const yaw = sign * Math.min(Math.abs(worldYaw) * cfg.yawRelaxFactor, Math.hypot(gy, gz));
      return [gx, yaw];
    }
    if (space === "world") {
      // GamepadMotion::CalculateWorldSpaceGyro
      const worldYaw = -(gravX * gx + gravY * gy + gravZ * gz);
      let px = 1 - gravX * gravX;
      let py = -gravY * gravX;
      let pz = -gravZ * gravX;
      const pLen = Math.hypot(px, py, pz);
      let pitch = 0;
      if (pLen > 1e-6) {
        px /= pLen;
        py /= pLen;
        pz /= pLen;
        const flatness = Math.abs(gravY);
        const upness = Math.abs(gravZ);
        const thr = cfg.sideReductionThreshold;
        const sideReduction =
          thr <= 0 ? 1 : Math.max(0, Math.min(1, (Math.max(flatness, upness) - thr) / thr));
        pitch = sideReduction * (px * gx + py * gy + pz * gz);
      }
      return [pitch, worldYaw];
    }
    return [gx, gy];
  }

  function getBridge() {
    const b = window.__LP_STREAM_BRIDGE__;
    if (!b || !b.input || !b.input.controlStream || !b.Ko || !b.Co || !b.Lo) return null;
    return b;
  }

  function sendPacket(cs, pkt, channelHint) {
    try {
      // Always prefer Moonlight's reliable ordered control channel (cs.sendRaw) so gyro/mouse
      // deltas are never dropped by maxRetransmits:0 UDP channels (prevents return-to-origin drift).
      if (typeof cs.sendRaw === "function") {
        cs.sendRaw(pkt);
        return true;
      }
      if (typeof cs.trySendOn === "function") {
        if (channelHint === "controller" && cs.controller && cs.controller.readyState === "open") {
          cs.trySendOn(cs.controller, pkt);
          return true;
        }
        if (channelHint === "mouse" && cs.mouse && cs.mouse.readyState === "open") {
          cs.trySendOn(cs.mouse, pkt);
          return true;
        }
      }
    } catch (_e) {}
    return false;
  }

  function detectAutoControllerType() {
    if (hidKind === "ns") return "nintendo";
    if (hidKind === "ps4" || hidKind === "ps5") return "playstation";
    try {
      const pads = navigator.getGamepads ? navigator.getGamepads() : [];
      for (let i = 0; i < pads.length; i++) {
        const g = pads[i];
        if (!g || !g.connected) continue;
        const id = (g.id || "").toLowerCase();
        if (id.includes("luminoxe virtual controller")) continue;
        if (id.includes("057e") || id.includes("pro controller") || id.includes("joy-con") || id.includes("nintendo")) {
          return "nintendo";
        }
        if (id.includes("054c") || id.includes("dualsense") || id.includes("dualshock") || id.includes("playstation")) {
          return "playstation";
        }
      }
    } catch (_e) {}
    return "playstation";
  }

  function ensureVirtualController(bridge, runCfg) {
    const cs = bridge.input.controlStream;
    let cid = csIds.get(cs);
    if (!cid) {
      cid = ++csCounter;
      csIds.set(cs, cid);
    }
    let slot = 0;
    if (Array.isArray(cs.controllerStates)) {
      const activeIdx = cs.controllerStates.findIndex(Boolean);
      if (activeIdx >= 0) slot = activeIdx;
    }
    const cType = detectAutoControllerType();
    const key = `${cid}:${slot}:${cType}`;
    if (controllerAnnouncedKey === key) return slot;

    const ty = cType === "nintendo" ? bridge.Co.Nintendo : bridge.Co.PlayStation;
    const supportedButtons = {
      a: true,
      b: true,
      x: true,
      y: true,
      up: true,
      down: true,
      left: true,
      right: true,
      lb: true,
      rb: true,
      play: true,
      back: true,
      lsClk: true,
      rsClk: true,
      special: true,
      paddle1: false,
      paddle2: false,
      paddle3: false,
      paddle4: false,
      touchpad: cType !== "nintendo",
      misc: false,
    };
    const capabilities = {
      analogTriggers: true,
      rumble: true,
      triggerRumble: false,
      touchpad: cType !== "nintendo",
      accel: true,
      gyro: true,
      batteryState: false,
      rgbLed: false,
      dualTouchpad: false,
    };

    try {
      // If a real non-Sony/non-Nintendo gamepad (e.g. XInput/generic/DS4Windows pad) was already
      // registered by stream.js as Xbox/Unknown, Sunshine may have created an x360 virtual pad
      // (which silently drops ControllerMotion). Disconnect once before re-announcing as DS4/NS.
      const upgradeKey = `${cid}:${slot}:${cType}`;
      if (slotUpgradedKey !== upgradeKey && Array.isArray(cs.controllerStates) && cs.controllerStates[slot]) {
        let needsUpgrade = false;
        try {
          const pads = navigator.getGamepads ? navigator.getGamepads() : [];
          for (let i = 0; i < pads.length; i++) {
            const g = pads[i];
            if (!g || !g.connected) continue;
            const gid = (g.id || "").toLowerCase();
            if (gid.includes("luminoxe virtual controller")) continue;
            const isAlreadyMotionId =
              gid.includes("054c") || gid.includes("dualsense") || gid.includes("dualshock") ||
              gid.includes("wireless controller") || gid.includes("playstation") ||
              gid.includes("057e") || gid.includes("pro controller") || gid.includes("joy-con") || gid.includes("nintendo");
            if (!isAlreadyMotionId) {
              needsUpgrade = true;
              break;
            }
          }
        } catch (_e) {}
        slotUpgradedKey = upgradeKey;
        if (needsUpgrade && bridge.Mo && typeof bridge.Mo.ControllerDisconnect === "function" && typeof cs.send === "function") {
          try {
            cs.send(new bridge.Mo.ControllerDisconnect({ controllerNumber: slot }));
          } catch (_de) {}
        }
      }
      if (Array.isArray(cs.controllerStates)) cs.controllerStates[slot] = true;
      const arrival = new bridge.Ko.ControllerArrival({
        controllerNumber: slot,
        ty,
        supportedButtons,
        capabilities,
      });
      if (sendPacket(cs, arrival, "reliable")) {
        controllerAnnouncedKey = key;
      }
    } catch (_e) {}
    return slot;
  }

  function onDeviceMotion(ev) {
    if (activeMode !== "phone" || document.hidden) return;
    const runCfg = profiles.phone;
    const runCal = cals.phone;
    const rr = ev.rotationRate;
    if (!rr) return;
    const rAlpha = typeof rr.alpha === "number" ? rr.alpha : 0;
    const rBeta = typeof rr.beta === "number" ? rr.beta : 0;
    const rGamma = typeof rr.gamma === "number" ? rr.gamma : 0;
    if (rAlpha === 0 && rBeta === 0 && rGamma === 0 && !gotAnySample) return;
    gotAnySample = true;

    const now = performance.now();
    let dt = lastEventTs > 0 ? (now - lastEventTs) / 1000 : 1 / 60;
    lastEventTs = now;
    if (typeof ev.interval === "number" && ev.interval >= 1 && ev.interval <= 100) {
      dt = ev.interval / 1000;
    } else if (dt <= 0 || dt > 0.25) {
      dt = 1 / 60;
    }

    // Sample rate meter
    sampleCount++;
    if (!hzWindowStart) hzWindowStart = now;
    if (now - hzWindowStart >= 500) {
      currentHz = Math.round((sampleCount * 1000) / (now - hzWindowStart));
      sampleCount = 0;
      hzWindowStart = now;
      updateLiveReadout();
    }

    // Raw device portrait frame: (beta=X, gamma=Y, alpha=Z) in deg/s
    let rawX = rBeta;
    let rawY = rGamma;
    let rawZ = rAlpha;

    // 2-second stillness zero-bias calibration (with live countdown)
    if (calibrating) {
      calSumX += rawX;
      calSumY += rawY;
      calSumZ += rawZ;
      calN++;
      const elapsed = now - calStartTs;
      if (elapsed >= 2000 && calN >= 10) {
        runCal.bx = calSumX / calN;
        runCal.by = calSumY / calN;
        runCal.bz = calSumZ / calN;
        saveCalFor("phone");
        calibrating = false;
        smoothPitch = 0;
        smoothYaw = 0;
        mouseRemX = 0;
        mouseRemY = 0;
        updateCalButton(`✓ ${T.cal_done} (${runCal.bx.toFixed(1)},${runCal.by.toFixed(1)},${runCal.bz.toFixed(1)})`);
        setTimeout(() => updateCalButton(T.calibrate), 2500);
      } else if (now - calLastUiTs >= 150) {
        calLastUiTs = now;
        const left = Math.max(0.1, (2000 - elapsed) / 1000).toFixed(1);
        updateCalButton(`⚖️ ${left}s…`);
      }
      return;
    }

    // MotionStudio-style continuous stillness auto-calibration (tracks thermal drift silently)
    if (runCfg.autoCalibrate !== false) {
      if (
        stillN === 0 ||
        Math.abs(rawX - stillRefX) > 1.2 ||
        Math.abs(rawY - stillRefY) > 1.2 ||
        Math.abs(rawZ - stillRefZ) > 1.2 ||
        Math.abs(rawX - runCal.bx) > 6.0 ||
        Math.abs(rawY - runCal.by) > 6.0 ||
        Math.abs(rawZ - runCal.bz) > 6.0
      ) {
        stillRefX = rawX;
        stillRefY = rawY;
        stillRefZ = rawZ;
        stillStartTs = now;
        stillSumX = rawX;
        stillSumY = rawY;
        stillSumZ = rawZ;
        stillN = 1;
      } else {
        stillSumX += rawX;
        stillSumY += rawY;
        stillSumZ += rawZ;
        stillN++;
        if (now - stillStartTs >= 600 && stillN >= 15) {
          const avgX = stillSumX / stillN;
          const avgY = stillSumY / stillN;
          const avgZ = stillSumZ / stillN;
          runCal.bx += (avgX - runCal.bx) * 0.35;
          runCal.by += (avgY - runCal.by) * 0.35;
          runCal.bz += (avgZ - runCal.bz) * 0.35;
          if (now - lastAutoSaveTs >= 3000) {
            lastAutoSaveTs = now;
            saveCalFor("phone");
          }
          stillStartTs = now;
          stillSumX = 0;
          stillSumY = 0;
          stillSumZ = 0;
          stillN = 0;
        }
      }
    }

    rawX -= runCal.bx;
    rawY -= runCal.by;
    rawZ -= runCal.bz;

    // Remap gyro & accel to current screen frame (+X right, +Y up, +Z out of screen)
    // Preserve strict right-handedness (det = +1) when swapXY is enabled so gyro & gravity never fight!
    const angle = getScreenAngle();
    const [gx0, gy0, gz0] = remapToScreen(rawX, rawY, rawZ, angle);
    const gx = runCfg.swapXY ? -gy0 : gx0;
    const gy = runCfg.swapXY ? -gx0 : gy0;
    const gz = runCfg.swapXY ? -gz0 : gz0;

    const acc = ev.accelerationIncludingGravity;
    let ax = 0,
      ay = G_STD,
      az = 0;
    if (acc && typeof acc.x === "number" && typeof acc.y === "number" && typeof acc.z === "number") {
      // iOS inverts accelerationIncludingGravity relative to Android/W3C
      const sgn = isIOS ? -1 : 1;
      const [sax0, say0, saz0] = remapToScreen(acc.x * sgn, acc.y * sgn, acc.z * sgn, angle);
      ax = runCfg.swapXY ? -say0 : sax0;
      ay = runCfg.swapXY ? -sax0 : say0;
      az = runCfg.swapXY ? -saz0 : saz0;
    }

    processGyroFrame(gx, gy, gz, ax, ay, az, dt, null, runCfg);
  }

  function onQuatReading() {
    if (activeMode !== "phone" || document.hidden || !quatSensor || !quatSensor.quaternion) return;
    const q = quatSensor.quaternion;
    if (!q || q.length < 4) return;
    const qx = q[0], qy = q[1], qz = q[2], qw = q[3];
    const ts = typeof quatSensor.timestamp === "number" && quatSensor.timestamp > 0 ? quatSensor.timestamp : performance.now();

    if (quatFallbackTimer) {
      clearTimeout(quatFallbackTimer);
      quatFallbackTimer = null;
    }
    gotAnySample = true;
    activeSource = "Q";

    const now = performance.now();
    sampleCount++;
    if (!hzWindowStart) hzWindowStart = now;
    if (now - hzWindowStart >= 500) {
      currentHz = Math.round((sampleCount * 1000) / (now - hzWindowStart));
      sampleCount = 0;
      hzWindowStart = now;
      updateLiveReadout();
    }

    if (!prevQuat) {
      prevQuat = [qx, qy, qz, qw];
      prevQuatTs = ts;
      return;
    }

    let dt = (ts - prevQuatTs) / 1000;
    prevQuatTs = ts;
    if (dt <= 0.0005 || dt > 0.25) {
      prevQuat = [qx, qy, qz, qw];
      return;
    }

    // Exact body-frame incremental rotation: qDelta = conj(prevQuat) * currQuat
    const px = -prevQuat[0], py = -prevQuat[1], pz = -prevQuat[2], pw = prevQuat[3];
    let dx = pw * qx + px * qw + py * qz - pz * qy;
    let dy = pw * qy - px * qz + py * qw + pz * qx;
    let dz = pw * qz + px * qy - py * qx + pz * qw;
    let dw = pw * qw - px * qx - py * qy - pz * qz;
    prevQuat = [qx, qy, qz, qw];

    if (dw < 0) {
      dx = -dx; dy = -dy; dz = -dz; dw = -dw;
    }
    const vLen = Math.hypot(dx, dy, dz);
    let dPitchDeg = 0, dYawDeg = 0, dRollDeg = 0;
    if (vLen > 1e-7) {
      const angDeg = 2 * Math.atan2(vLen, Math.min(1, dw)) * RAD2DEG;
      const scale = angDeg / vLen;
      dPitchDeg = dx * scale;
      dYawDeg = dy * scale;
      dRollDeg = dz * scale;
    }

    // Hardware proper acceleration (world +Z up rotated into screen frame via conj(q) * (0,0,1) * q)
    const ax = 2 * (qx * qz - qw * qy) * G_STD;
    const ay = 2 * (qy * qz + qw * qx) * G_STD;
    const az = (1 - 2 * (qx * qx + qy * qy)) * G_STD;

    if (calibrating) {
      const elapsed = now - calStartTs;
      if (elapsed >= 800) {
        calibrating = false;
        smoothPitch = 0;
        smoothYaw = 0;
        mouseRemX = 0;
        mouseRemY = 0;
        updateCalButton(`✓ ${T.cal_done} (HW)`);
        setTimeout(() => updateCalButton(T.calibrate), 2000);
      } else if (now - calLastUiTs >= 150) {
        calLastUiTs = now;
        const left = Math.max(0.1, (800 - elapsed) / 1000).toFixed(1);
        updateCalButton(`⚖️ ${left}s…`);
      }
      return;
    }

    processGyroFrame(
      dPitchDeg / dt,
      dYawDeg / dt,
      dRollDeg / dt,
      ax,
      ay,
      az,
      dt,
      [dPitchDeg, dYawDeg, dRollDeg],
      profiles.phone
    );
  }

  function processGyroFrame(gx, gy, gz, ax, ay, az, dt, directDeltaDeg, runCfg) {
    const rc = runCfg || getRunCfg();
    if (directDeltaDeg) {
      // Exact gravity directly from hardware quaternion (no integration lag!)
      const aMag = Math.hypot(ax, ay, az);
      if (aMag > 1.0) {
        gravX = -ax / aMag;
        gravY = -ay / aMag;
        gravZ = -az / aMag;
        gravInit = true;
      }
    } else {
      updateGravity(gx, gy, gz, ax, ay, az, dt, rc.space === "world");
    }

    const bridge = getBridge();
    if (!bridge) {
      lastPitchDps = gx;
      lastYawDps = gy;
      return;
    }

    const cs = bridge.input.controlStream;

    if (rc.output === "controller" && (rc.ctrlOutput === "gyro" || !rc.ctrlOutput) && rc.space === "native") {
      // Native 6-Axis Raw Passthrough (calibrated + orientation-mapped)
      window.__LP_GYRO_STICK__ = null;
      let outGx = gx * rc.sensitivity * rc.verticalScale * (rc.invertY ? -1 : 1);
      let outGy = gy * rc.sensitivity * (rc.invertX ? -1 : 1);
      let outGz = gz * rc.sensitivity * (rc.invertX ? -1 : 1);
      const mag = Math.hypot(outGx, outGy, outGz);
      if (rc.deadzoneDps > 0 && mag < rc.deadzoneDps) {
        outGx = 0;
        outGy = 0;
        outGz = 0;
      }
      lastPitchDps = outGx;
      lastYawDps = outGy;
      lastRollDps = outGz;
      const slot = ensureVirtualController(bridge, rc);
      sendPacket(
        cs,
        new bridge.Ko.ControllerMotion({
          controllerNumber: slot,
          motionType: bridge.Lo.Gyroscope,
          reserved1: 0,
          reserved2: 0,
          x: outGx,
          y: outGy,
          z: outGz,
        }),
        "controller"
      );
      sendPacket(
        cs,
        new bridge.Ko.ControllerMotion({
          controllerNumber: slot,
          motionType: bridge.Lo.Acceleration,
          reserved1: 0,
          reserved2: 0,
          x: ax,
          y: ay,
          z: az,
        }),
        "controller"
      );
      return;
    }

    // MotionStudio Space Conversion (Player / World / Local Yaw / Local Roll)
    let [pitch, yaw] = computeSpacePitchYaw(gx, gy, gz, rc.space);

    // Pure stillness noise gate (never subtracts deadzone from moving velocity, preserving integral conservation!)
    const speed = Math.hypot(pitch, yaw);
    if (rc.deadzoneDps > 0 && speed <= rc.deadzoneDps) {
      pitch = 0;
      yaw = 0;
    }

    // EMA smoothing (matching MotionStudio AimSmoothing::Ema)
    if (rc.smoothingMs > 0) {
      const w = 1 - Math.exp(-dt / (rc.smoothingMs / 1000));
      smoothPitch += (pitch - smoothPitch) * w;
      smoothYaw += (yaw - smoothYaw) * w;
      pitch = smoothPitch;
      yaw = smoothYaw;
    } else {
      smoothPitch = pitch;
      smoothYaw = yaw;
    }

    // Apply sensitivity & axis inversion
    pitch = pitch * rc.sensitivity * rc.verticalScale * (rc.invertY ? -1 : 1);
    yaw = yaw * rc.sensitivity * (rc.invertX ? -1 : 1);

    lastPitchDps = pitch;
    lastYawDps = yaw;

    if (rc.output === "mouse") {
      window.__LP_GYRO_STICK__ = null;
      // Mouse relative aim: +yaw (turn left) -> negative mouse deltaX; +pitch (tilt up) -> negative mouse deltaY
      // Base scale: ~8 counts per degree at sens=1.0 (matches comfortable mobile FPS aim)
      const countsPerDeg = 8.0;
      mouseRemX += -yaw * dt * countsPerDeg;
      mouseRemY += -pitch * dt * countsPerDeg;
      const dx = mouseRemX >= 0 ? Math.floor(mouseRemX) : Math.ceil(mouseRemX);
      const dy = mouseRemY >= 0 ? Math.floor(mouseRemY) : Math.ceil(mouseRemY);
      if (dx !== 0 || dy !== 0) {
        mouseRemX -= dx;
        mouseRemY -= dy;
        if (cs && cs.mouseState && "x" in cs.mouseState) {
          cs.mouseState = { moveX: 0, moveY: 0 };
        }
        sendPacket(cs, new bridge.Ko.MouseMoveRelative({ deltaX: dx, deltaY: dy }), "mouse");
      }
    } else if (rc.ctrlOutput === "rstick" || rc.ctrlOutput === "lstick") {
      // Map gyro angular velocity to analog Right/Left Stick deflection (-1..+1), mixed seamlessly in navigator.getGamepads()
      const maxDps = 140.0;
      const sx = Math.max(-1, Math.min(1, -yaw / maxDps));
      const sy = Math.max(-1, Math.min(1, -pitch / maxDps));
      window.__LP_GYRO_STICK__ = {
        target: rc.ctrlOutput,
        x: sx,
        y: sy,
        ts: performance.now(),
      };
    } else {
      window.__LP_GYRO_STICK__ = null;
      // Controller Gyro Passthrough with Space-Converted Gyro + Upright Gravity
      const slot = ensureVirtualController(bridge, rc);
      sendPacket(
        cs,
        new bridge.Ko.ControllerMotion({
          controllerNumber: slot,
          motionType: bridge.Lo.Gyroscope,
          reserved1: 0,
          reserved2: 0,
          x: pitch,
          y: yaw,
          z: 0,
        }),
        "controller"
      );
      sendPacket(
        cs,
        new bridge.Ko.ControllerMotion({
          controllerNumber: slot,
          motionType: bridge.Lo.Acceleration,
          reserved1: 0,
          reserved2: 0,
          x: 0,
          y: G_STD,
          z: 0,
        }),
        "controller"
      );
    }
  }

  async function requestMotionPermissionIfNeeded() {
    if (!window.isSecureContext) {
      lastErrorMsg = T.http_warn;
      return false;
    }
    if (typeof DeviceMotionEvent === "undefined") {
      lastErrorMsg = T.no_sensor;
      return false;
    }
    if (typeof DeviceMotionEvent.requestPermission === "function") {
      try {
        const res = await DeviceMotionEvent.requestPermission();
        if (res !== "granted") {
          lastErrorMsg = T.perm_denied;
          return false;
        }
      } catch (_e) {
        lastErrorMsg = T.perm_denied;
        return false;
      }
    }
    lastErrorMsg = "";
    return true;
  }

  function stopQuatSensor() {
    if (quatFallbackTimer) {
      clearTimeout(quatFallbackTimer);
      quatFallbackTimer = null;
    }
    if (quatSensor) {
      try {
        quatSensor.removeEventListener("reading", onQuatReading);
        quatSensor.stop();
      } catch (_e) {}
      quatSensor = null;
    }
    prevQuat = null;
    prevQuatTs = 0;
  }

  function startDeviceMotionFallback() {
    if (activeMode !== "phone") return;
    stopQuatSensor();
    activeSource = "M";
    window.removeEventListener("devicemotion", onDeviceMotion);
    window.addEventListener("devicemotion", onDeviceMotion, { passive: true });
  }

  function stopPhoneSensors() {
    stopQuatSensor();
    window.removeEventListener("devicemotion", onDeviceMotion);
  }

  function startPhoneSensors() {
    if (activeMode !== "phone") return;
    lastEventTs = 0;
    prevQuat = null;
    prevQuatTs = 0;
    const pCfg = profiles.phone;
    if (pCfg.useQuat !== false && typeof window.RelativeOrientationSensor === "function") {
      try {
        const s = new window.RelativeOrientationSensor({ frequency: 60, referenceFrame: "screen" });
        quatSensor = s;
        s.addEventListener("reading", onQuatReading);
        s.addEventListener("error", () => {
          startDeviceMotionFallback();
        });
        s.start();
        activeSource = "Q";
        quatFallbackTimer = setTimeout(() => {
          if (activeMode === "phone" && !prevQuat) {
            startDeviceMotionFallback();
          }
        }, 1500);
        return;
      } catch (_qe) {
        stopQuatSensor();
      }
    }
    startDeviceMotionFallback();
  }

  // -------------------- External Controller WebHID Gyro (PS4 / PS5 / Switch Pro) --------------------
  const HID_FILTERS = [
    { vendorId: 0x054c }, // All Sony PS4 / PS5 / DualSense Edge / Dongles (USB & BT)
    { vendorId: 0x057e }, // All Nintendo Switch Pro / Joy-Con
    { usagePage: 0x01, usage: 0x05 }, // Standard HID Gamepad (third-party PS4/Switch controllers)
  ];
  const DS_GYRO_SCALE = 2000 / 32768; // deg/s per LSB
  const DS_ACCEL_SCALE = G_STD / 8192; // m/s^2 per LSB
  const NS_GYRO_SCALE = 4588 / 65535; // ~0.070008 deg/s per LSB
  const NS_ACCEL_SCALE = G_STD / 4096; // m/s^2 per LSB

  function crc32Bytes(bytes) {
    let crc = 0xffffffff;
    for (let i = 0; i < bytes.length; i++) {
      crc ^= bytes[i];
      for (let b = 0; b < 8; b++) {
        crc = (crc >>> 1) ^ (crc & 1 ? 0xedb88320 : 0);
      }
    }
    return (crc ^ 0xffffffff) >>> 0;
  }

  function getHidOutputReportLength(dev, reportId, fallbackLen) {
    try {
      if (dev && Array.isArray(dev.collections)) {
        for (let i = 0; i < dev.collections.length; i++) {
          const reps = dev.collections[i] && dev.collections[i].outputReports;
          if (!Array.isArray(reps)) continue;
          for (let j = 0; j < reps.length; j++) {
            const r = reps[j];
            if (r && r.reportId === reportId && Array.isArray(r.items)) {
              let bits = 0;
              for (let k = 0; k < r.items.length; k++) {
                bits += (r.items[k].reportSize || 0) * (r.items[k].reportCount || 0);
              }
              const bytes = Math.ceil(bits / 8);
              if (bytes >= 64 && bytes <= 128) return bytes;
            }
          }
        }
      }
    } catch (_e) {}
    return fallbackLen;
  }

  function hidHasInputReportId(dev, reportId) {
    try {
      if (dev && Array.isArray(dev.collections)) {
        for (let i = 0; i < dev.collections.length; i++) {
          const reps = dev.collections[i] && dev.collections[i].inputReports;
          if (Array.isArray(reps) && reps.some((r) => r && r.reportId === reportId)) return true;
        }
      }
    } catch (_e) {}
    return false;
  }

  function sleepMs(ms) {
    return new Promise((r) => setTimeout(r, ms));
  }

  async function wakeDualShock4BtFullReport(dev) {
    // Reading Feature Report 0x02/0x05 is the standard Windows Bluetooth trigger to switch DS4 from 10B 0x01 to 78B 0x11
    try { await dev.receiveFeatureReport(0x02); } catch (_e) {}
    try { await dev.receiveFeatureReport(0x05); } catch (_e) {}
    // Official Bluetooth DS4 0x11 full-report wake-up packet (dynamic descriptor length, IEEE CRC-32 over [0xA2, 0x11, ...])
    try {
      const len = getHidOutputReportLength(dev, 0x11, 77);
      const payload = new Uint8Array(len);
      payload[0] = 0xc0;
      payload[1] = 0x20;
      if (len >= 77) {
        const crcInput = new Uint8Array(75);
        crcInput[0] = 0xa2;
        crcInput[1] = 0x11;
        crcInput.set(payload.subarray(0, 73), 2);
        const crc = crc32Bytes(crcInput);
        payload[73] = crc & 0xff;
        payload[74] = (crc >>> 8) & 0xff;
        payload[75] = (crc >>> 16) & 0xff;
        payload[76] = (crc >>> 24) & 0xff;
      }
      await dev.sendReport(0x11, payload);
    } catch (_e) {}
  }

  async function wakeDualSenseBtFullReport(dev) {
    // Reading calibration Feature Report 0x05 switches DualSense Bluetooth from 10B 0x01 to 78B 0x31 full IMU mode
    try { await dev.receiveFeatureReport(0x05); } catch (_e) {}
    try { await dev.receiveFeatureReport(0x09); } catch (_e) {}
    // Official Bluetooth DualSense 0x31 wake-up packet (dynamic descriptor length, IEEE CRC-32 over [0xA2, 0x31, ...])
    try {
      const len = getHidOutputReportLength(dev, 0x31, 77);
      const payload = new Uint8Array(len);
      payload[0] = 0x02;
      if (len >= 77) {
        const crcInput = new Uint8Array(75);
        crcInput[0] = 0xa2;
        crcInput[1] = 0x31;
        crcInput.set(payload.subarray(0, 73), 2);
        const crc = crc32Bytes(crcInput);
        payload[73] = crc & 0xff;
        payload[74] = (crc >>> 8) & 0xff;
        payload[75] = (crc >>> 16) & 0xff;
        payload[76] = (crc >>> 24) & 0xff;
      }
      await dev.sendReport(0x31, payload);
    } catch (_e) {}
  }

  async function wakeSwitchController(dev) {
    // USB Switch Pro requires 0x80 handshake ([0x02] baud + [0x04] HID-only) before 0x01 subcommands emit 0x30 IMU
    try {
      await dev.sendReport(0x80, new Uint8Array([0x02]));
      await sleepMs(35);
      await dev.sendReport(0x80, new Uint8Array([0x04]));
      await sleepMs(35);
    } catch (_e) {}
    await sendSwitchSubcmd(dev, 0x03, [0x30]);
    await sleepMs(40);
    await sendSwitchSubcmd(dev, 0x40, [0x01]);
  }

  function isGamepadHidCollection(dev) {
    if (!dev || !Array.isArray(dev.collections)) return true;
    return dev.collections.some((c) => c && c.usagePage === 0x01 && (c.usage === 0x05 || c.usage === 0x04));
  }

  function classifyHidDevice(dev) {
    if (!dev) return "";
    const name = (dev.productName || "").toLowerCase();
    if (dev.vendorId === 0x054c) {
      if (dev.productId === 0x0ce6 || dev.productId === 0x0df2 || name.includes("dualsense")) return "ps5";
      return "ps4";
    }
    if (dev.vendorId === 0x057e) return "ns";
    if (name.includes("dualsense") || name.includes("ps5")) return "ps5";
    if (name.includes("dualshock") || name.includes("ps4") || name.includes("wireless controller")) return "ps4";
    if (name.includes("pro controller") || name.includes("joy-con") || name.includes("switch") || name.includes("nintendo")) return "ns";
    // Third-party controllers using standard PS/Switch report layouts
    if (hidHasInputReportId(dev, 0x30) && isGamepadHidCollection(dev)) return "ns";
    if (hidHasInputReportId(dev, 0x31) && isGamepadHidCollection(dev)) return "ps5";
    if (hidHasInputReportId(dev, 0x11) && isGamepadHidCollection(dev)) return "ps4";
    return "";
  }

  function detectExternalMotionGamepad() {
    try {
      const pads = navigator.getGamepads ? navigator.getGamepads() : [];
      for (let i = 0; i < pads.length; i++) {
        const g = pads[i];
        if (!g || !g.connected) continue;
        const id = (g.id || "").toLowerCase();
        if (
          id.includes("054c") ||
          id.includes("dualsense") ||
          id.includes("dualshock") ||
          id.includes("wireless controller") ||
          id.includes("057e") ||
          id.includes("pro controller") ||
          id.includes("joy-con") ||
          id.includes("nintendo")
        ) {
          return g.id || "PS/NS Controller";
        }
      }
    } catch (_e) {}
    return "";
  }

  async function sendSwitchSubcmd(dev, subcmd, args) {
    const pkt = new Uint8Array(11 + (args ? args.length : 0));
    pkt[0] = hidSwitchPktNum & 0x0f;
    hidSwitchPktNum = (hidSwitchPktNum + 1) & 0x0f;
    // Neutral rumble data
    pkt[1] = 0x00; pkt[2] = 0x01; pkt[3] = 0x40; pkt[4] = 0x40;
    pkt[5] = 0x00; pkt[6] = 0x01; pkt[7] = 0x40; pkt[8] = 0x40;
    pkt[9] = subcmd;
    if (args && args.length) {
      for (let i = 0; i < args.length; i++) pkt[10 + i] = args[i];
    }
    try {
      await dev.sendReport(0x01, pkt);
    } catch (_e) {}
  }

  function onHidInputReport(ev) {
    if (activeMode !== "gamepad" || document.hidden || !hidDevice) return;
    const d = ev.data;
    const rid = ev.reportId;
    if (!d) return;
    hidLastReportInfo = `rid=0x${rid.toString(16)} len=${d.byteLength}`;

    let gx = 0, gy = 0, gz = 0;
    let ax = 0, ay = G_STD, az = 0;
    let valid = false;

    if (hidKind === "ps4") {
      let off = -1;
      if (rid === 0x01 && d.byteLength >= 24) off = 12;
      else if (rid === 0x11 && d.byteLength >= 26) off = 14;
      else if (rid === 0x01 && d.byteLength < 20 && !hidBtWakeSent) {
        hidBtWakeSent = true;
        wakeDualShock4BtFullReport(hidDevice);
      }
      if (off >= 0) {
        gx = d.getInt16(off, true) * DS_GYRO_SCALE;
        gy = d.getInt16(off + 2, true) * DS_GYRO_SCALE;
        gz = d.getInt16(off + 4, true) * DS_GYRO_SCALE;
        ax = d.getInt16(off + 6, true) * DS_ACCEL_SCALE;
        ay = d.getInt16(off + 8, true) * DS_ACCEL_SCALE;
        az = d.getInt16(off + 10, true) * DS_ACCEL_SCALE;
        valid = true;
      }
    } else if (hidKind === "ps5") {
      let off = -1;
      if (rid === 0x01 && d.byteLength >= 27) off = 15;
      else if (rid === 0x31 && d.byteLength >= 28) off = 16;
      else if (rid === 0x01 && d.byteLength < 20 && !hidBtWakeSent) {
        hidBtWakeSent = true;
        wakeDualSenseBtFullReport(hidDevice);
      }
      if (off >= 0) {
        gx = d.getInt16(off, true) * DS_GYRO_SCALE;
        gy = d.getInt16(off + 2, true) * DS_GYRO_SCALE;
        gz = d.getInt16(off + 4, true) * DS_GYRO_SCALE;
        ax = d.getInt16(off + 6, true) * DS_ACCEL_SCALE;
        ay = d.getInt16(off + 8, true) * DS_ACCEL_SCALE;
        az = d.getInt16(off + 10, true) * DS_ACCEL_SCALE;
        valid = true;
      }
    } else if (hidKind === "ns") {
      if (rid === 0x30 && d.byteLength >= 48) {
        // Average all 3 IMU sub-frames in Switch 0x30 report (preserves exact angular integral at 60Hz)
        let sGx = 0, sGy = 0, sGz = 0, sAx = 0, sAy = 0, sAz = 0;
        for (let k = 0; k < 3; k++) {
          const base = 12 + k * 12;
          const rax = d.getInt16(base, true) * NS_ACCEL_SCALE;
          const ray = d.getInt16(base + 2, true) * NS_ACCEL_SCALE;
          const raz = d.getInt16(base + 4, true) * NS_ACCEL_SCALE;
          const rgx = d.getInt16(base + 6, true) * NS_GYRO_SCALE;
          const rgy = d.getInt16(base + 8, true) * NS_GYRO_SCALE;
          const rgz = d.getInt16(base + 10, true) * NS_GYRO_SCALE;
          // Switch Pro frame (+X forward, +Y left, +Z up) -> SDL/Moonlight (+X right, +Y up, +Z toward player)
          sGx += -rgy;
          sGy += rgz;
          sGz += -rgx;
          sAx += -ray;
          sAy += raz;
          sAz += -rax;
        }
        gx = sGx / 3;
        gy = sGy / 3;
        gz = sGz / 3;
        ax = sAx / 3;
        ay = sAy / 3;
        az = sAz / 3;
        valid = true;
      } else if (!hidBtWakeSent) {
        hidBtWakeSent = true;
        sendSwitchSubcmd(hidDevice, 0x03, [0x30]).then(() => sendSwitchSubcmd(hidDevice, 0x40, [0x01]));
      }
    }

    if (!valid) return;
    if (hidWatchdogTimer) {
      clearTimeout(hidWatchdogTimer);
      hidWatchdogTimer = null;
    }
    hidValidFrames++;
    ingestGamepadImu(
      gx,
      gy,
      gz,
      ax,
      ay,
      az,
      hidKind,
      hidKind === "ps5" ? "WebHID-PS5" : hidKind === "ns" ? "WebHID-NS" : "WebHID-PS4",
      (hidDevice && hidDevice.productName) || hidKind.toUpperCase()
    );
  }

  function ingestGamepadImu(gx, gy, gz, ax, ay, az, kind, srcTag, devName) {
    if (activeMode !== "gamepad" || document.hidden) return;
    if (lastErrorMsg) {
      lastErrorMsg = "";
      syncUi();
    }
    gotAnySample = true;
    if (kind && hidKind !== kind) {
      hidKind = kind;
      const targetCt = kind === "ns" ? "nintendo" : "playstation";
      if (profiles.gamepad.controllerType !== targetCt) {
        profiles.gamepad.controllerType = targetCt;
        controllerAnnouncedKey = "";
        saveProfile("gamepad");
      }
    }
    if (srcTag) activeSource = srcTag;
    if (devName) activeDeviceLabel = devName;

    const runCfg = profiles.gamepad;
    const runCal = cals.gamepad;

    const now = performance.now();
    let dt = hidLastTs > 0 ? (now - hidLastTs) / 1000 : (kind === "ns" ? 1 / 60 : 1 / 250);
    hidLastTs = now;
    if (dt <= 0.0005 || dt > 0.25) dt = kind === "ns" ? 1 / 60 : 1 / 250;

    sampleCount++;
    if (!hzWindowStart) hzWindowStart = now;
    if (now - hzWindowStart >= 500) {
      currentHz = Math.round((sampleCount * 1000) / (now - hzWindowStart));
      sampleCount = 0;
      hzWindowStart = now;
      updateLiveReadout();
    }

    if (calibrating) {
      calSumX += gx;
      calSumY += gy;
      calSumZ += gz;
      calN++;
      const elapsed = now - calStartTs;
      if (elapsed >= 1500 && calN >= 15) {
        runCal.bx = calSumX / calN;
        runCal.by = calSumY / calN;
        runCal.bz = calSumZ / calN;
        saveCalFor("gamepad");
        calibrating = false;
        smoothPitch = 0;
        smoothYaw = 0;
        mouseRemX = 0;
        mouseRemY = 0;
        updateCalButton(`✓ ${T.cal_done} (${runCal.bx.toFixed(1)},${runCal.by.toFixed(1)},${runCal.bz.toFixed(1)})`);
        setTimeout(() => updateCalButton(T.calibrate), 2200);
      } else if (now - calLastUiTs >= 150) {
        calLastUiTs = now;
        const left = Math.max(0.1, (1500 - elapsed) / 1000).toFixed(1);
        updateCalButton(`⚖️ ${left}s…`);
      }
      return;
    }

    if (runCfg.autoCalibrate !== false) {
      if (
        stillN === 0 ||
        Math.abs(gx - stillRefX) > 1.0 ||
        Math.abs(gy - stillRefY) > 1.0 ||
        Math.abs(gz - stillRefZ) > 1.0 ||
        Math.abs(gx - runCal.bx) > 6.0 ||
        Math.abs(gy - runCal.by) > 6.0 ||
        Math.abs(gz - runCal.bz) > 6.0
      ) {
        stillRefX = gx; stillRefY = gy; stillRefZ = gz;
        stillStartTs = now;
        stillSumX = gx; stillSumY = gy; stillSumZ = gz;
        stillN = 1;
      } else {
        stillSumX += gx; stillSumY += gy; stillSumZ += gz;
        stillN++;
        if (now - stillStartTs >= 600 && stillN >= 25) {
          runCal.bx += (stillSumX / stillN - runCal.bx) * 0.35;
          runCal.by += (stillSumY / stillN - runCal.by) * 0.35;
          runCal.bz += (stillSumZ / stillN - runCal.bz) * 0.35;
          if (now - lastAutoSaveTs >= 3000) {
            lastAutoSaveTs = now;
            saveCalFor("gamepad");
          }
          stillStartTs = now;
          stillSumX = 0; stillSumY = 0; stillSumZ = 0; stillN = 0;
        }
      }
    }

    gx -= runCal.bx;
    gy -= runCal.by;
    gz -= runCal.bz;
    if (runCfg.swapXY) {
      const tx = gx, ta = ax;
      gx = -gy; gy = -tx; gz = -gz;
      ax = -ay; ay = -ta; az = -az;
    }
    processGyroFrame(gx, gy, gz, ax, ay, az, dt, null, runCfg);
  }

  // Native bridge entrypoint for Android WebView APK & external helpers
  function getAndroidBridge() {
    try {
      if (window.LumiNoxeAndroid && typeof window.LumiNoxeAndroid.startGamepadGyro === "function") {
        return window.LumiNoxeAndroid;
      }
      if (window.parent && window.parent !== window && window.parent.LumiNoxeAndroid && typeof window.parent.LumiNoxeAndroid.startGamepadGyro === "function") {
        return window.parent.LumiNoxeAndroid;
      }
    } catch (_e) {}
    return null;
  }

  function readAndroidBridgeStatus() {
    const ab = getAndroidBridge();
    if (!ab || typeof ab.getStatusJson !== "function") return null;
    try {
      return JSON.parse(String(ab.getStatusJson() || "{}"));
    } catch (_e) {
      return null;
    }
  }

  let androidBridgeWatchdog = null;
  let androidBridgeFrames = 0;

  function stopAndroidBridge() {
    if (androidBridgeWatchdog) {
      clearTimeout(androidBridgeWatchdog);
      androidBridgeWatchdog = null;
    }
    androidBridgeFrames = 0;
    const ab = getAndroidBridge();
    if (ab && typeof ab.stopGamepadGyro === "function") {
      try { ab.stopGamepadGyro(); } catch (_e) {}
    }
  }

  window.__LP_NATIVE_GYRO_PUSH__ = function (gx, gy, gz, ax, ay, az, kind, srcTag, devName) {
    if (activeMode !== "gamepad") return;
    if (androidBridgeWatchdog) {
      clearTimeout(androidBridgeWatchdog);
      androidBridgeWatchdog = null;
    }
    androidBridgeFrames++;
    ingestGamepadImu(
      Number(gx) || 0,
      Number(gy) || 0,
      Number(gz) || 0,
      typeof ax === "number" ? ax : 0,
      typeof ay === "number" ? ay : G_STD,
      typeof az === "number" ? az : 0,
      kind || "ps4",
      srcTag || "APK-IMU",
      devName || "Android Controller"
    );
  };

  // -------------------- Local LumiNoxeClient Gyro Bridge (Windows Shared HID + Cemuhook DSU) --------------------
  const LOCAL_BRIDGE_PORTS = [47999, 8092];

  async function probeLocalGyroBridge(dsuPort) {
    const dp = parseInt(dsuPort || profiles.gamepad.dsuPort || 26760, 10) || 26760;
    for (let i = 0; i < LOCAL_BRIDGE_PORTS.length; i++) {
      const port = LOCAL_BRIDGE_PORTS[i];
      let ctrl = null;
      let timer = null;
      try {
        if (typeof AbortController === "function") {
          ctrl = new AbortController();
          timer = setTimeout(() => ctrl.abort(), 700);
        }
        const resp = await fetch(`http://127.0.0.1:${port}/lp-api/gyro/status?dsu_port=${dp}`, {
          method: "GET",
          mode: "cors",
          cache: "no-store",
          signal: ctrl ? ctrl.signal : undefined,
        });
        if (timer) clearTimeout(timer);
        if (resp && resp.ok) {
          const data = await resp.json();
          if (data && data.ok) {
            localBridgePort = port;
            localBridgeStatus = data;
            return { port, status: data };
          }
        }
      } catch (_e) {
        if (timer) clearTimeout(timer);
      }
    }
    localBridgePort = 0;
    localBridgeStatus = null;
    return null;
  }

  function disconnectLocalBridge() {
    if (localBridgeReconnectTimer) {
      clearTimeout(localBridgeReconnectTimer);
      localBridgeReconnectTimer = null;
    }
    if (localBridgeWatchdogTimer) {
      clearTimeout(localBridgeWatchdogTimer);
      localBridgeWatchdogTimer = null;
    }
    if (localBridgeWs) {
      const ws = localBridgeWs;
      localBridgeWs = null;
      try {
        ws.onopen = ws.onmessage = ws.onerror = ws.onclose = null;
        ws.close();
      } catch (_e) {}
    }
    localBridgeFrames = 0;
  }

  function connectLocalBridge(port, sourcePref, dsuPort) {
    disconnectLocalBridge();
    const dp = parseInt(dsuPort || profiles.gamepad.dsuPort || 26760, 10) || 26760;
    const pref = sourcePref || "auto";
    const url = `ws://127.0.0.1:${port}/lp-api/gyro/ws?source=${encodeURIComponent(pref)}&dsu_port=${dp}`;
    return new Promise((resolve) => {
      let settled = false;
      let ws;
      try {
        ws = new WebSocket(url);
      } catch (err) {
        lastErrorMsg = `LocalBridge WS: ${(err && err.message) || String(err)}`;
        resolve(false);
        return;
      }
      localBridgeWs = ws;
      const openTimeout = setTimeout(() => {
        if (!settled) {
          settled = true;
          try { ws.close(); } catch (_e) {}
          resolve(false);
        }
      }, 1500);

      ws.onopen = () => {
        clearTimeout(openTimeout);
        if (localBridgeWs !== ws) {
          try { ws.close(); } catch (_e) {}
          return;
        }
        localBridgePort = port;
        localBridgeFrames = 0;
        activeSource = "BRIDGE";
        activeDeviceLabel = `127.0.0.1:${port}`;
        if (!settled) {
          settled = true;
          resolve(true);
        }
        localBridgeWatchdogTimer = setTimeout(() => {
          if (activeMode === "gamepad" && localBridgeWs === ws && localBridgeFrames === 0) {
            const devCnt = localBridgeStatus && Array.isArray(localBridgeStatus.hid_devices)
              ? localBridgeStatus.hid_devices.length
              : 0;
            const rep = (localBridgeStatus && localBridgeStatus.hid_last_report) ? ` (${localBridgeStatus.hid_last_report})` : "";
            const err = (localBridgeStatus && localBridgeStatus.last_error) ? ` [${localBridgeStatus.last_error}]` : "";
            lastErrorMsg = `${T.bridge_wait} [HID:${devCnt} DSU:${dp}${rep}]${err}`;
            syncUi();
          }
        }, 2400);
        syncUi();
      };

      ws.onmessage = (ev) => {
        if (localBridgeWs !== ws) return;
        let msg;
        try {
          msg = JSON.parse(ev.data);
        } catch (_e) {
          return;
        }
        if (!msg || typeof msg !== "object") return;
        if (msg.t === "status") {
          localBridgeStatus = msg;
          if (panelEl && panelEl.classList.contains("open")) updateLiveReadout();
          return;
        }
        if (msg.t === "imu") {
          if (localBridgeWatchdogTimer) {
            clearTimeout(localBridgeWatchdogTimer);
            localBridgeWatchdogTimer = null;
          }
          localBridgeFrames++;
          ingestGamepadImu(
            Number(msg.gx) || 0,
            Number(msg.gy) || 0,
            Number(msg.gz) || 0,
            Number(msg.ax) || 0,
            typeof msg.ay === "number" ? msg.ay : G_STD,
            Number(msg.az) || 0,
            msg.kind || "ps4",
            `BRIDGE-${msg.src || "IMU"}`,
            msg.name || "Local Bridge"
          );
        }
      };

      ws.onerror = () => {
        if (!settled) {
          clearTimeout(openTimeout);
          settled = true;
          resolve(false);
        }
      };

      ws.onclose = () => {
        clearTimeout(openTimeout);
        if (!settled) {
          settled = true;
          resolve(false);
        }
        if (localBridgeWs === ws) {
          localBridgeWs = null;
          if (activeMode === "gamepad" && !hidDevice) {
            localBridgeReconnectTimer = setTimeout(() => {
              if (activeMode === "gamepad" && !hidDevice && !localBridgeWs) {
                connectLocalBridge(port, pref, dp);
              }
            }, 1800);
          }
        }
      };
    });
  }

  function clearHidWatchdog() {
    if (hidWatchdogTimer) {
      clearTimeout(hidWatchdogTimer);
      hidWatchdogTimer = null;
    }
  }

  async function detachHidDevice() {
    clearHidWatchdog();
    if (hidDevice) {
      try {
        hidDevice.removeEventListener("inputreport", onHidInputReport);
      } catch (_e) {}
      hidDevice = null;
      hidKind = "";
      hidLastTs = 0;
      hidValidFrames = 0;
      hidLastReportInfo = "";
      hidBtWakeSent = false;
    }
  }

  async function attachHidDevice(dev) {
    const kind = classifyHidDevice(dev);
    if (!kind) {
      lastErrorMsg = `Unsupported HID: ${dev ? dev.productName || ("0x" + (dev.vendorId || 0).toString(16)) : "unknown"}`;
      syncUi();
      return false;
    }
    await detachHidDevice();
    try {
      if (!dev.opened) await dev.open();
      if (kind === "ps4") {
        await wakeDualShock4BtFullReport(dev);
      } else if (kind === "ps5") {
        await wakeDualSenseBtFullReport(dev);
      } else if (kind === "ns") {
        await wakeSwitchController(dev);
      }
      hidDevice = dev;
      hidKind = kind;
      hidLastTs = 0;
      hidValidFrames = 0;
      hidLastReportInfo = "";
      hidBtWakeSent = false;
      activeSource = kind === "ps5" ? "HID-PS5" : kind === "ns" ? "HID-NS" : "HID-PS4";
      const targetCt = kind === "ns" ? "nintendo" : "playstation";
      if (profiles.gamepad.controllerType !== targetCt) {
        profiles.gamepad.controllerType = targetCt;
        controllerAnnouncedKey = "";
        saveProfile("gamepad");
      }
      dev.addEventListener("inputreport", onHidInputReport);
      hidWatchdogTimer = setTimeout(() => {
        if (activeMode === "gamepad" && hidDevice && hidValidFrames === 0) {
          const info = hidLastReportInfo ? ` (${hidLastReportInfo})` : " (0 reports)";
          lastErrorMsg = `${T.hid_no_imu} [${dev.productName || kind.toUpperCase()} VID:${dev.vendorId.toString(16)} PID:${dev.productId.toString(16)}${info}]`;
          syncUi();
        }
      }, 2200);
      syncUi();
      return true;
    } catch (err) {
      lastErrorMsg = `WebHID: ${(err && err.name) || "Error"} - ${(err && err.message) || String(err)}`;
      await detachHidDevice();
      syncUi();
      return false;
    }
  }

  async function findAuthorizedHidDevice() {
    if (!navigator.hid || typeof navigator.hid.getDevices !== "function") return null;
    try {
      const devs = await navigator.hid.getDevices();
      const matched = devs.filter((d) => classifyHidDevice(d));
      if (!matched.length) return null;
      return matched.find((d) => isGamepadHidCollection(d)) || matched[0];
    } catch (_e) {
      return null;
    }
  }

  async function exitFullscreenForPicker() {
    let exited = false;
    try {
      if (document.pointerLockElement && typeof document.exitPointerLock === "function") {
        document.exitPointerLock();
      }
    } catch (_e) {}
    try {
      if (document.fullscreenElement && typeof document.exitFullscreen === "function") {
        await document.exitFullscreen();
        exited = true;
      }
    } catch (_e) {}
    try {
      if (window.parent && window.parent !== window && window.parent.document && window.parent.document.fullscreenElement) {
        await window.parent.document.exitFullscreen();
        exited = true;
      }
    } catch (_e) {}
    if (exited) {
      await sleepMs(140);
    }
  }

  async function pickHidDeviceInteractive() {
    if (!window.isSecureContext) {
      lastErrorMsg = T.hid_http_warn;
      syncUi();
      return null;
    }
    if (!navigator.hid || typeof navigator.hid.requestDevice !== "function") {
      lastErrorMsg = T.hid_no_api;
      syncUi();
      return null;
    }
    // Official Chrome often hides or dismisses the WebHID chooser while fullscreen/pointerlock is active
    await exitFullscreenForPicker();
    try {
      const devs = await navigator.hid.requestDevice({ filters: HID_FILTERS });
      if (!devs || !devs.length) {
        lastErrorMsg = T.hid_empty_pick;
        syncUi();
        return null;
      }
      return devs.find((d) => classifyHidDevice(d) && isGamepadHidCollection(d)) || devs[0];
    } catch (err) {
      lastErrorMsg = `WebHID: ${(err && err.name) || "Error"} - ${(err && err.message) || String(err)}`;
      syncUi();
      return null;
    }
  }

  function hasRealPhysicalGamepad() {
    if (typeof window.__LP_HAS_REAL_GAMEPAD__ === "function") {
      try { return Boolean(window.__LP_HAS_REAL_GAMEPAD__()); } catch (_e) {}
    }
    try {
      const pads = navigator.getGamepads ? navigator.getGamepads() : [];
      for (let i = 0; i < pads.length; i++) {
        const g = pads[i];
        if (g && g.connected && !(g.id && g.id.indexOf("LumiNoxe Virtual Controller") >= 0)) return true;
      }
    } catch (_e) {}
    return false;
  }

  function handleRealGamepadAttached() {
    // When a real physical controller connects, stop phone gyro and auto-takeover via Android APK, local bridge, or authorized WebHID
    if (activeMode === "phone") {
      setActiveMode("off");
    }
    if (getAndroidBridge()) {
      if (activeMode !== "gamepad") {
        setActiveMode("gamepad");
      } else {
        syncUi();
      }
      return;
    }
    const srcMode = profiles.gamepad.sourceMode || "auto";
    if (srcMode === "auto" || srcMode === "bridge") {
      probeLocalGyroBridge(profiles.gamepad.dsuPort).then((probe) => {
        if (probe && activeMode !== "gamepad") {
          const st = probe.status || {};
          if ((Array.isArray(st.hid_devices) && st.hid_devices.length > 0) || st.dsu_live || srcMode === "bridge") {
            setActiveMode("gamepad");
            return;
          }
        }
        findAuthorizedHidDevice().then((dev) => {
          if (dev && activeMode !== "gamepad") {
            setActiveMode("gamepad");
          } else {
            syncUi();
          }
        });
      });
      return;
    }
    findAuthorizedHidDevice().then((dev) => {
      if (dev && activeMode !== "gamepad") {
        setActiveMode("gamepad");
      } else {
        syncUi();
      }
    });
  }

  if (navigator.hid && typeof navigator.hid.addEventListener === "function") {
    navigator.hid.addEventListener("disconnect", (ev) => {
      if (hidDevice && ev.device === hidDevice) {
        detachHidDevice();
        if (activeMode === "gamepad") {
          setActiveMode("off");
        } else {
          syncUi();
        }
      }
    });
    navigator.hid.addEventListener("connect", (ev) => {
      if (classifyHidDevice(ev.device)) {
        handleRealGamepadAttached();
      }
    });
  }
  window.addEventListener("gamepadconnected", (e) => {
    const id = (e && e.gamepad && e.gamepad.id) || "";
    if (id.indexOf("LumiNoxe Virtual Controller") >= 0) return;
    handleRealGamepadAttached();
  });
  window.addEventListener("gamepaddisconnected", (e) => {
    const id = (e && e.gamepad && e.gamepad.id) || "";
    if (id.indexOf("LumiNoxe Virtual Controller") >= 0) return;
    syncUi();
  });

  function sendZeroGyroPacket() {
    window.__LP_GYRO_STICK__ = null;
    const bridge = getBridge();
    if (bridge && controllerAnnouncedKey) {
      try {
        const cs = bridge.input.controlStream;
        let slot = 0;
        if (Array.isArray(cs.controllerStates)) {
          const idx = cs.controllerStates.findIndex(Boolean);
          if (idx >= 0) slot = idx;
        }
        sendPacket(
          cs,
          new bridge.Ko.ControllerMotion({
            controllerNumber: slot,
            motionType: bridge.Lo.Gyroscope,
            reserved1: 0,
            reserved2: 0,
            x: 0,
            y: 0,
            z: 0,
          }),
          "controller"
        );
      } catch (_e) {}
    }
  }

  function resetStreamCounters() {
    lastEventTs = 0;
    sampleCount = 0;
    hzWindowStart = 0;
    currentHz = 0;
    lastPitchDps = 0;
    lastYawDps = 0;
    smoothPitch = 0;
    smoothYaw = 0;
    mouseRemX = 0;
    mouseRemY = 0;
    gravInit = false;
    prevQuat = null;
    prevQuatTs = 0;
    stillN = 0;
    calibrating = false;
    gotAnySample = false;
  }

  function stopListening() {
    stopPhoneSensors();
    detachHidDevice();
    disconnectLocalBridge();
    stopAndroidBridge();
    listening = false;
    activeMode = "off";
    activeSource = "";
    activeDeviceLabel = "";
    window.__LP_GYRO_FORCE_DS4__ = false;
    resetStreamCounters();
    sendZeroGyroPacket();
  }

  async function setActiveMode(nextMode, forceRepickHid) {
    lastErrorMsg = "";
    if (nextMode === "off") {
      stopListening();
      try { localStorage.setItem(STATE_KEY, "off"); } catch (_e) {}
      syncUi();
      return;
    }

    if (nextMode === "phone") {
      selectProfile("phone");
      stopPhoneSensors();
      await detachHidDevice();
      disconnectLocalBridge();
      stopAndroidBridge();
      window.__LP_GYRO_FORCE_DS4__ = false;
      sendZeroGyroPacket();
      const ok = await requestMotionPermissionIfNeeded();
      if (!ok) {
        activeMode = "off";
        listening = false;
        syncUi();
        return;
      }
      resetStreamCounters();
      activeMode = "phone";
      listening = true;
      controllerAnnouncedKey = "";
      try { localStorage.setItem(STATE_KEY, "phone"); } catch (_e) {}
      startPhoneSensors();
      syncUi();
      return;
    }

    if (nextMode === "gamepad") {
      selectProfile("gamepad");
      stopPhoneSensors();
      await detachHidDevice();
      disconnectLocalBridge();
      stopAndroidBridge();
      sendZeroGyroPacket();

      // 0. If running inside LumiNoxe Android WebView APK, use native Android 12+ InputDevice.getSensorManager()
      const androidBridge = getAndroidBridge();
      if (androidBridge) {
        resetStreamCounters();
        activeMode = "gamepad";
        listening = true;
        window.__LP_GYRO_FORCE_DS4__ = true;
        controllerAnnouncedKey = "";
        activeSource = "APK-IMU";
        androidBridgeFrames = 0;
        try {
          androidBridge.startGamepadGyro();
        } catch (err) {
          lastErrorMsg = `AndroidBridge: ${(err && err.message) || String(err)}`;
        }
        androidBridgeWatchdog = setTimeout(() => {
          if (activeMode === "gamepad" && androidBridgeFrames === 0) {
            const st = readAndroidBridgeStatus();
            const info = st ? ` [API:${st.api || "?"} Pads:${(st.controllers || []).length}${st.lastError ? " " + st.lastError : ""}]` : "";
            lastErrorMsg = `${T.apk_no_pad}${info}`;
            syncUi();
          }
        }, 2400);
        try { localStorage.setItem(STATE_KEY, "gamepad"); } catch (_e) {}
        syncUi();
        return;
      }

      const srcMode = profiles.gamepad.sourceMode || "auto";
      const dsuPort = parseInt(profiles.gamepad.dsuPort || 26760, 10) || 26760;
      const hasWebHid = Boolean(window.isSecureContext && navigator.hid && typeof navigator.hid.requestDevice === "function");

      // 1. Try local LumiNoxeClient native HID/DSU bridge first in "auto" or "bridge" mode
      if (!forceRepickHid && (srcMode === "auto" || srcMode === "bridge")) {
        const probe = await probeLocalGyroBridge(dsuPort);
        if (probe) {
          const st = probe.status || {};
          const hasBridgeDev = (Array.isArray(st.hid_devices) && st.hid_devices.length > 0) || Boolean(st.dsu_live);
          if (srcMode === "bridge" || hasBridgeDev || !hasWebHid) {
            resetStreamCounters();
            activeMode = "gamepad";
            listening = true;
            window.__LP_GYRO_FORCE_DS4__ = true;
            controllerAnnouncedKey = "";
            const okWs = await connectLocalBridge(probe.port, "auto", dsuPort);
            if (okWs) {
              try { localStorage.setItem(STATE_KEY, "gamepad"); } catch (_e) {}
              syncUi();
              return;
            }
          }
        } else if (srcMode === "bridge") {
          lastErrorMsg = T.bridge_offline;
          activeMode = "off";
          listening = false;
          window.__LP_GYRO_FORCE_DS4__ = false;
          syncUi();
          return;
        }
      }

      // 2. Fallback or explicit Chrome WebHID mode
      if (!window.isSecureContext) {
        lastErrorMsg = T.hid_http_warn;
        activeMode = "off";
        listening = false;
        window.__LP_GYRO_FORCE_DS4__ = false;
        syncUi();
        return;
      }
      if (!navigator.hid || typeof navigator.hid.requestDevice !== "function") {
        lastErrorMsg = T.hid_no_api;
        activeMode = "off";
        listening = false;
        window.__LP_GYRO_FORCE_DS4__ = false;
        syncUi();
        return;
      }
      let dev = (!forceRepickHid && hidDevice) ? hidDevice : (!forceRepickHid ? await findAuthorizedHidDevice() : null);
      if (!dev) {
        dev = await pickHidDeviceInteractive();
      }
      if (!dev) {
        activeMode = "off";
        listening = false;
        window.__LP_GYRO_FORCE_DS4__ = false;
        syncUi();
        return;
      }
      resetStreamCounters();
      activeMode = "gamepad";
      listening = true;
      window.__LP_GYRO_FORCE_DS4__ = true;
      controllerAnnouncedKey = "";
      const attached = await attachHidDevice(dev);
      if (!attached) {
        activeMode = "off";
        listening = false;
        window.__LP_GYRO_FORCE_DS4__ = false;
        syncUi();
        return;
      }
      try { localStorage.setItem(STATE_KEY, "gamepad"); } catch (_e) {}
      syncUi();
    }
  }

  async function setEnabled(next) {
    return setActiveMode(next ? viewProfile : "off");
  }

  // -------------------- UI Panel & Sidebar Button --------------------
  let panelEl = null;
  let backdropEl = null;

  function ensureStyle() {
    if (document.getElementById("lp-gyro-style")) return;
    const st = document.createElement("style");
    st.id = "lp-gyro-style";
    st.textContent = `
      #lp-gyro-backdrop {
        position: fixed;
        inset: 0;
        z-index: 2147483049;
        background: rgba(2, 6, 23, 0.52);
        display: none;
        pointer-events: auto;
        touch-action: none;
      }
      #lp-gyro-backdrop.open { display: block; }
      #lp-gyro-panel {
        position: fixed;
        top: 50%;
        left: 50%;
        transform: translate(-50%, -50%);
        z-index: 2147483050;
        width: min(390px, 92vw);
        max-height: 86vh;
        overflow-y: auto;
        -webkit-overflow-scrolling: touch;
        touch-action: pan-y;
        pointer-events: auto;
        background: rgba(14, 21, 36, 0.96);
        backdrop-filter: blur(14px);
        -webkit-backdrop-filter: blur(14px);
        border: 1px solid rgba(99, 179, 237, 0.35);
        border-radius: 14px;
        padding: 14px 16px;
        color: #e8f0ff;
        font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
        font-size: 13px;
        box-shadow: 0 18px 48px rgba(0, 0, 0, 0.65);
        display: none;
        user-select: none;
        -webkit-user-select: none;
      }
      #lp-gyro-panel.open { display: block; }
      #lp-gyro-panel .lpg-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        margin-bottom: 10px;
        padding-bottom: 8px;
        border-bottom: 1px solid rgba(255,255,255,0.1);
      }
      #lp-gyro-panel .lpg-head h3 {
        margin: 0;
        font-size: 15px;
        font-weight: 600;
        display: flex;
        align-items: center;
        gap: 6px;
      }
      #lp-gyro-panel .lpg-close {
        background: rgba(255,255,255,0.08);
        border: 1px solid rgba(255,255,255,0.15);
        color: #fff;
        border-radius: 6px;
        padding: 3px 9px;
        cursor: pointer;
        font-size: 13px;
      }
      #lp-gyro-panel .lpg-row {
        margin-bottom: 10px;
      }
      #lp-gyro-panel .lpg-label {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 5px;
        color: #a8c0e4;
        font-size: 12px;
      }
      #lp-gyro-panel .lpg-label b {
        color: #fff;
        font-weight: 600;
      }
      #lp-gyro-panel .lpg-seg {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
      }
      #lp-gyro-panel .lpg-seg button {
        flex: 1 1 auto;
        min-width: 72px;
        padding: 7px 8px;
        border-radius: 8px;
        border: 1px solid rgba(255,255,255,0.14);
        background: rgba(255,255,255,0.06);
        color: #cfe0ff;
        font-size: 12px;
        cursor: pointer;
        transition: background 0.15s, border-color 0.15s;
      }
      #lp-gyro-panel .lpg-seg button.active {
        background: linear-gradient(135deg, #D97757, #AD4F32);
        border-color: #F09B78;
        color: #FFFEFA;
        font-weight: 600;
      }
      #lp-gyro-panel .lpg-dual-toggle {
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 8px;
      }
      #lp-gyro-panel .lpg-dual-toggle .lpg-toggle-btn {
        padding: 9px 10px;
        font-size: 12.5px;
      }
      #lp-gyro-panel .lpg-profile-bar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        margin-bottom: 10px;
        padding: 6px 8px;
        border-radius: 8px;
        background: rgba(255,255,255,0.04);
        border: 1px solid rgba(255,255,255,0.08);
        font-size: 11.5px;
        color: #93b4dc;
      }
      #lp-gyro-panel .lpg-profile-bar .lpg-seg button {
        min-width: 0;
        padding: 4px 8px;
        font-size: 11.5px;
      }
      #lp-gyro-panel .lpg-toggle-btn {
        width: 100%;
        padding: 9px 12px;
        border-radius: 9px;
        border: 1px solid rgba(255,255,255,0.18);
        background: rgba(255,255,255,0.08);
        color: #e2ecff;
        font-size: 13px;
        font-weight: 600;
        cursor: pointer;
        display: flex;
        align-items: center;
        justify-content: space-between;
      }
      #lp-gyro-panel .lpg-toggle-btn.on {
        background: linear-gradient(135deg, #059669, #0d9488);
        border-color: #34d399;
        color: #fff;
      }
      #lp-gyro-panel input[type="range"] {
        width: 100%;
        accent-color: #38bdf8;
      }
      #lp-gyro-panel .lpg-desc {
        font-size: 11.5px;
        line-height: 1.45;
        color: #93b4dc;
        background: rgba(56, 189, 248, 0.08);
        border: 1px solid rgba(56, 189, 248, 0.2);
        border-radius: 8px;
        padding: 7px 9px;
        margin-top: 6px;
      }
      #lp-gyro-panel .lpg-warn {
        font-size: 11.5px;
        line-height: 1.45;
        color: #fecaca;
        background: rgba(220, 38, 38, 0.16);
        border: 1px solid rgba(248, 113, 113, 0.4);
        border-radius: 8px;
        padding: 7px 9px;
        margin-bottom: 10px;
        display: none;
      }
      #lp-gyro-panel .lpg-checks {
        display: flex;
        flex-wrap: wrap;
        gap: 10px 14px;
        align-items: center;
        margin-bottom: 10px;
      }
      #lp-gyro-panel .lpg-checks label {
        display: flex;
        align-items: center;
        gap: 5px;
        font-size: 12px;
        color: #cfe0ff;
        cursor: pointer;
      }
      #lp-gyro-panel .lpg-foot {
        display: flex;
        gap: 8px;
        align-items: center;
        justify-content: space-between;
        padding-top: 8px;
        border-top: 1px solid rgba(255,255,255,0.1);
      }
      #lp-gyro-panel .lpg-cal-btn {
        padding: 6px 10px;
        border-radius: 7px;
        border: 1px solid rgba(255,255,255,0.18);
        background: rgba(255,255,255,0.08);
        color: #e2ecff;
        font-size: 12px;
        cursor: pointer;
      }
      #lp-gyro-panel .lpg-live {
        font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
        font-size: 11px;
        color: #7dd3fc;
      }
    `;
    document.head.appendChild(st);
  }

  function spaceDescText(sp) {
    if (sp === "world") return T.sp_desc_world;
    if (sp === "local_yaw") return T.sp_desc_local_yaw;
    if (sp === "local_roll") return T.sp_desc_local_roll;
    if (sp === "native") return T.sp_desc_native;
    return T.sp_desc_player;
  }

  function buildPanel() {
    if (panelEl) return panelEl;
    ensureStyle();
    const el = document.createElement("div");
    el.id = "lp-gyro-panel";
    el.innerHTML = `
      <div class="lpg-head">
        <h3>🎯 ${T.title}</h3>
        <button type="button" class="lpg-close" id="lpg-x">✕</button>
      </div>
      <div class="lpg-warn" id="lpg-warn"></div>
      <div class="lpg-row lpg-dual-toggle">
        <button type="button" class="lpg-toggle-btn" id="lpg-enable-phone">
          <span>📱 ${T.start_phone}</span>
          <span id="lpg-phone-badge">${T.off}</span>
        </button>
        <button type="button" class="lpg-toggle-btn" id="lpg-enable-gamepad">
          <span>🎮 ${T.start_gamepad}</span>
          <span id="lpg-gamepad-badge">${T.off}</span>
        </button>
      </div>
      <div class="lpg-desc" id="lpg-hid-note" style="display:none;margin-top:0;margin-bottom:10px"></div>
      <div class="lpg-row" id="lpg-gp-src-row" style="display:none">
        <div class="lpg-label">
          <span>${T.gp_source}</span>
          <button type="button" class="lpg-cal-btn" id="lpg-repick" style="padding:2px 8px;font-size:11px">🔄 ${T.repick_hid}</button>
        </div>
        <div class="lpg-seg" id="lpg-gp-src-seg">
          <button type="button" data-src="auto">${T.src_auto}</button>
          <button type="button" data-src="bridge">${T.src_bridge}</button>
          <button type="button" data-src="webhid">${T.src_webhid}</button>
        </div>
        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:6px;font-size:11.5px;color:#93b4dc" id="lpg-dsu-row">
          <span>${T.dsu_port} (DS4Windows / 飞智 / BetterJoy)</span>
          <input type="number" id="lpg-dsu-port" min="1024" max="65535" step="1" style="width:76px;padding:3px 6px;border-radius:6px;border:1px solid rgba(255,255,255,0.2);background:rgba(255,255,255,0.08);color:#fff;font-size:12px;text-align:center" />
        </div>
        <div class="lpg-desc" id="lpg-bridge-diag" style="display:none;margin-top:6px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:11px"></div>
      </div>
      <div class="lpg-row">
        <div class="lpg-label"><span>${T.output}</span></div>
        <div class="lpg-seg" id="lpg-output-seg">
          <button type="button" data-out="controller">${T.out_ctrl}</button>
          <button type="button" data-out="mouse">${T.out_mouse}</button>
        </div>
      </div>
      <div class="lpg-row" id="lpg-co-row">
        <div class="lpg-label"><span>${T.ctrl_out}</span></div>
        <div class="lpg-seg" id="lpg-co-seg">
          <button type="button" data-co="gyro">${T.co_gyro}</button>
          <button type="button" data-co="rstick">${T.co_rstick}</button>
          <button type="button" data-co="lstick">${T.co_lstick}</button>
        </div>
      </div>
      <div class="lpg-row">
        <div class="lpg-label"><span>${T.space}</span></div>
        <div class="lpg-seg" id="lpg-space-seg">
          <button type="button" data-sp="player">${T.sp_player}</button>
          <button type="button" data-sp="world">${T.sp_world}</button>
          <button type="button" data-sp="local_yaw">${T.sp_local_yaw}</button>
          <button type="button" data-sp="local_roll">${T.sp_local_roll}</button>
          <button type="button" data-sp="native">${T.sp_native}</button>
        </div>
        <div class="lpg-desc" id="lpg-sp-desc"></div>
      </div>
      <div class="lpg-row">
        <div class="lpg-label"><span>${T.sens}</span><b id="lpg-sens-val"></b></div>
        <input type="range" id="lpg-sens" min="0.2" max="4.0" step="0.1" />
      </div>
      <div class="lpg-row">
        <div class="lpg-label"><span>${T.vscale}</span><b id="lpg-vs-val"></b></div>
        <input type="range" id="lpg-vs" min="0.3" max="2.0" step="0.05" />
      </div>
      <div class="lpg-row">
        <div class="lpg-label"><span>${T.smooth}</span><b id="lpg-sm-val"></b></div>
        <input type="range" id="lpg-sm" min="0" max="60" step="2" />
      </div>
      <div class="lpg-row">
        <div class="lpg-label"><span>${T.deadzone}</span><b id="lpg-dz-val"></b></div>
        <input type="range" id="lpg-dz" min="0" max="5" step="0.2" />
      </div>
      <div class="lpg-checks">
        <label><input type="checkbox" id="lpg-inv-x" /> ${T.inv_x}</label>
        <label><input type="checkbox" id="lpg-inv-y" /> ${T.inv_y}</label>
        <label><input type="checkbox" id="lpg-swap-xy" /> ${T.swap_xy}</label>
        <label><input type="checkbox" id="lpg-auto-cal" /> ${T.auto_cal}</label>
        <label><input type="checkbox" id="lpg-use-quat" /> ${T.use_quat}</label>
      </div>
      <div class="lpg-desc" id="lpg-ctrl-hint" style="margin-top:0;margin-bottom:10px">${T.hint_ctrl}</div>
      <div class="lpg-foot">
        <div style="display:flex;gap:6px">
          <button type="button" class="lpg-cal-btn" id="lpg-cal">${T.calibrate}</button>
          <button type="button" class="lpg-cal-btn" id="lpg-cal-rst" title="${T.cal_reset}">↺</button>
        </div>
        <span class="lpg-live" id="lpg-live">${T.status_idle}</span>
      </div>
    `;
    if (!backdropEl) {
      const bd = document.createElement("div");
      bd.id = "lp-gyro-backdrop";
      ["pointerdown", "pointermove", "pointerup", "mousedown", "mouseup", "mousemove", "touchstart", "touchmove", "touchend", "wheel", "contextmenu"].forEach((evName) => {
        bd.addEventListener(evName, (e) => e.stopPropagation(), evName.startsWith("touch") || evName === "wheel" ? { passive: true } : false);
      });
      bd.addEventListener("click", (e) => {
        e.stopPropagation();
        toggleGyroMenu(false);
      }, false);
      document.body.appendChild(bd);
      backdropEl = bd;
    }
    document.body.appendChild(el);
    panelEl = el;
    if (window.LumiNoxePlugins && typeof window.LumiNoxePlugins.registerPopup === "function") {
      window.LumiNoxePlugins.registerPopup("gyro", el, () => toggleGyroMenu(false));
    }

    // Full event isolation so stream canvas / Moonlight Web never steals clicks, touches, or range slider drags
    ["keydown", "keyup", "keypress", "click", "dblclick", "mousedown", "mouseup", "mousemove", "contextmenu", "touchend", "touchcancel", "pointerdown", "pointermove", "pointerup", "pointercancel"].forEach((evName) => {
      el.addEventListener(evName, (e) => e.stopPropagation(), false);
    });
    ["touchstart", "touchmove", "wheel"].forEach((evName) => {
      el.addEventListener(evName, (e) => e.stopPropagation(), { passive: true });
    });

    el.querySelector("#lpg-x").addEventListener("click", () => toggleGyroMenu(false));
    el.querySelector("#lpg-enable-phone").addEventListener("click", () => {
      setActiveMode(activeMode === "phone" ? "off" : "phone");
    });
    el.querySelector("#lpg-enable-gamepad").addEventListener("click", () => {
      setActiveMode(activeMode === "gamepad" ? "off" : "gamepad");
    });
    el.querySelector("#lpg-repick").addEventListener("click", () => {
      const sm = profiles.gamepad.sourceMode || "auto";
      setActiveMode("gamepad", sm === "webhid");
    });
    el.querySelectorAll("#lpg-gp-src-seg button").forEach((b) => {
      b.addEventListener("click", () => {
        profiles.gamepad.sourceMode = b.dataset.src || "auto";
        saveProfile("gamepad");
        syncUi();
        if (activeMode === "gamepad") {
          setActiveMode("gamepad", profiles.gamepad.sourceMode === "webhid");
        }
      });
    });
    el.querySelector("#lpg-dsu-port").addEventListener("change", (e) => {
      const p = Math.max(1024, Math.min(65535, parseInt(e.target.value, 10) || 26760));
      profiles.gamepad.dsuPort = p;
      e.target.value = String(p);
      saveProfile("gamepad");
      if (activeMode === "gamepad" && localBridgeWs && localBridgeWs.readyState === WebSocket.OPEN) {
        try {
          localBridgeWs.send(JSON.stringify({ t: "config", dsu_port: p }));
        } catch (_e) {}
      }
    });

    el.querySelectorAll("#lpg-output-seg button").forEach((b) => {
      b.addEventListener("click", () => {
        cfg.output = b.dataset.out;
        if (cfg.output === "mouse" && cfg.space === "native") cfg.space = "player";
        window.__LP_GYRO_STICK__ = null;
        saveCfg();
        syncUi();
      });
    });
    el.querySelectorAll("#lpg-co-seg button").forEach((b) => {
      b.addEventListener("click", () => {
        cfg.ctrlOutput = b.dataset.co;
        if (cfg.ctrlOutput !== "gyro" && cfg.space === "native") cfg.space = "player";
        if (cfg.ctrlOutput === "gyro") window.__LP_GYRO_STICK__ = null;
        saveCfg();
        syncUi();
      });
    });

    el.querySelectorAll("#lpg-space-seg button").forEach((b) => {
      b.addEventListener("click", () => {
        cfg.space = b.dataset.sp;
        if (cfg.space === "native") {
          cfg.output = "controller";
          cfg.ctrlOutput = "gyro";
          window.__LP_GYRO_STICK__ = null;
        }
        saveCfg();
        syncUi();
      });
    });

    const bindRange = (id, key, fmt) => {
      const inp = el.querySelector(id);
      inp.addEventListener("input", () => {
        cfg[key] = parseFloat(inp.value);
        saveCfg();
        syncUi();
      });
    };
    bindRange("#lpg-sens", "sensitivity");
    bindRange("#lpg-vs", "verticalScale");
    bindRange("#lpg-sm", "smoothingMs");
    bindRange("#lpg-dz", "deadzoneDps");

    el.querySelector("#lpg-inv-x").addEventListener("change", (e) => {
      cfg.invertX = !!e.target.checked;
      saveCfg();
    });
    el.querySelector("#lpg-inv-y").addEventListener("change", (e) => {
      cfg.invertY = !!e.target.checked;
      saveCfg();
    });
    el.querySelector("#lpg-swap-xy").addEventListener("change", (e) => {
      cfg.swapXY = !!e.target.checked;
      saveCfg();
    });
    el.querySelector("#lpg-auto-cal").addEventListener("change", (e) => {
      cfg.autoCalibrate = !!e.target.checked;
      stillN = 0;
      saveCfg();
    });
    el.querySelector("#lpg-use-quat").addEventListener("change", (e) => {
      cfg.useQuat = !!e.target.checked;
      saveCfg();
      if (activeMode === "phone" && viewProfile === "phone") {
        stopPhoneSensors();
        startPhoneSensors();
      }
      syncUi();
    });

    el.querySelector("#lpg-cal").addEventListener("click", async () => {
      if (activeMode !== viewProfile) {
        await setActiveMode(viewProfile);
        if (activeMode !== viewProfile) return;
      }
      calibrating = true;
      calStartTs = performance.now();
      calLastUiTs = 0;
      calSumX = 0;
      calSumY = 0;
      calSumZ = 0;
      calN = 0;
      stillN = 0;
      updateCalButton(T.calibrating);
    });

    el.querySelector("#lpg-cal-rst").addEventListener("click", () => {
      cal.bx = 0;
      cal.by = 0;
      cal.bz = 0;
      saveCal();
      updateCalButton(T.cal_done);
      setTimeout(() => updateCalButton(T.calibrate), 1000);
    });

    syncUi();
    return el;
  }

  function updateCalButton(txt) {
    if (!panelEl) return;
    const b = panelEl.querySelector("#lpg-cal");
    if (b) b.textContent = txt;
  }

  function updateBridgeDiag() {
    if (!panelEl) return;
    const diagEl = panelEl.querySelector("#lpg-bridge-diag");
    if (!diagEl) return;
    const parts = [];
    const abSt = readAndroidBridgeStatus();
    if (abSt) {
      const ctrls = Array.isArray(abSt.controllers) ? abSt.controllers : [];
      const names = ctrls.map((c) => `${c.name || c.kind}(${c.hasGyro ? "IMU✓" : "no-IMU"})`).join(", ");
      parts.push(`AndroidAPK(API${abSt.api || "?"}) Pads:${ctrls.length}${names ? " [" + names + "]" : ""}`);
    } else if (localBridgePort) {
      const hidDevs = (localBridgeStatus && Array.isArray(localBridgeStatus.hid_devices)) ? localBridgeStatus.hid_devices : [];
      const devNames = hidDevs.map((d) => `${d.product_name || d.kind}(${d.transport || "usb"})`).join(", ");
      parts.push(`LocalBridge:${localBridgePort} HID:${hidDevs.length}${devNames ? " [" + devNames + "]" : ""}`);
      if (localBridgeStatus && localBridgeStatus.dsu_live) {
        parts.push(`DSU:${localBridgeStatus.dsu_port} (${localBridgeStatus.dsu_hz}Hz)`);
      }
    }
    if (activeDeviceLabel) {
      parts.push(`Active: ${activeDeviceLabel}`);
    } else if (hidLastReportInfo) {
      parts.push(`WebHID: ${hidLastReportInfo}`);
    }
    if (parts.length) {
      diagEl.textContent = parts.join(" · ");
      diagEl.style.display = "block";
    } else {
      diagEl.style.display = "none";
    }
  }

  function updateLiveReadout() {
    if (!panelEl || !panelEl.classList.contains("open")) return;
    updateBridgeDiag();
    const live = panelEl.querySelector("#lpg-live");
    if (!live) return;
    if (activeMode === "off") {
      live.textContent = T.status_idle;
      return;
    }
    if (!getBridge()) {
      live.textContent = T.waiting_stream;
      return;
    }
    if (!gotAnySample) {
      const srcTag = activeSource ? `[${activeSource}] ` : "";
      live.textContent = `${srcTag}${T.status_active} (0 Hz)`;
      return;
    }
    const srcTag = activeSource ? `[${activeSource}] ` : "";
    live.textContent = `${srcTag}P:${lastPitchDps.toFixed(0)} Y:${lastYawDps.toFixed(0)} R:${lastRollDps.toFixed(0)} °/s · ${currentHz}Hz`;
  }

  function syncSidebarButton() {
    const btn = document.querySelector("[data-lp-gyro-btn]");
    if (!btn) return;
    const sep = LANG === "en" ? ": " : "：";
    const lbl = activeMode === "phone"
      ? `📱 ${T.sb_btn}${sep}${T.on}`
      : (activeMode === "gamepad" ? `🎮 ${T.sb_btn}${sep}${T.on}` : `🎯 ${T.sb_btn}`);
    if (btn.firstChild && btn.firstChild.nodeType === 3) {
      if (btn.firstChild.nodeValue !== lbl) btn.firstChild.nodeValue = lbl;
    } else {
      btn.insertBefore(document.createTextNode(lbl), btn.firstChild);
    }
  }

  function syncUi() {
    syncSidebarButton();
    if (!panelEl) return;
    const warn = panelEl.querySelector("#lpg-warn");
    const hasAndroidBridge = Boolean(getAndroidBridge());
    const showHttpWarn = !window.isSecureContext && viewProfile === "phone" && !localBridgePort && !hasAndroidBridge;
    const warnText = showHttpWarn ? T.http_warn : lastErrorMsg;
    if (warnText) {
      warn.textContent = warnText;
      warn.style.display = "block";
    } else {
      warn.style.display = "none";
    }

    const phoneBtn = panelEl.querySelector("#lpg-enable-phone");
    const gpBtn = panelEl.querySelector("#lpg-enable-gamepad");
    phoneBtn.classList.toggle("on", activeMode === "phone");
    gpBtn.classList.toggle("on", activeMode === "gamepad");
    panelEl.querySelector("#lpg-phone-badge").textContent = activeMode === "phone" ? T.on : T.off;
    const hasWebHid = Boolean(window.isSecureContext && navigator.hid && typeof navigator.hid.requestDevice === "function");
    const extPad = detectExternalMotionGamepad();
    const hasBridgeDev = Boolean(
      localBridgePort &&
      localBridgeStatus &&
      ((Array.isArray(localBridgeStatus.hid_devices) && localBridgeStatus.hid_devices.length > 0) || localBridgeStatus.dsu_live)
    );
    panelEl.querySelector("#lpg-gamepad-badge").textContent =
      activeMode === "gamepad" ? (activeSource || T.on) : ((hasAndroidBridge || hasBridgeDev || (hasWebHid && extPad)) ? "✓" : T.off);

    const isMobileUa = /Android|iPhone|iPad|iPod/i.test(navigator.userAgent || "");
    const gpSrcRow = panelEl.querySelector("#lpg-gp-src-row");
    if (gpSrcRow) {
      gpSrcRow.style.display = (!hasAndroidBridge && (!isMobileUa || viewProfile === "gamepad" || activeMode === "gamepad")) ? "block" : (hasAndroidBridge ? "block" : "none");
      const seg = gpSrcRow.querySelector("#lpg-gp-src-seg");
      if (seg) seg.style.display = hasAndroidBridge ? "none" : "flex";
      const curSrc = profiles.gamepad.sourceMode || "auto";
      gpSrcRow.querySelectorAll("#lpg-gp-src-seg button").forEach((b) => {
        b.classList.toggle("active", b.dataset.src === curSrc);
      });
      const dsuRow = gpSrcRow.querySelector("#lpg-dsu-row");
      if (dsuRow) dsuRow.style.display = (hasAndroidBridge || curSrc === "webhid") ? "none" : "flex";
      const dsuInp = gpSrcRow.querySelector("#lpg-dsu-port");
      if (dsuInp && document.activeElement !== dsuInp) {
        dsuInp.value = String(profiles.gamepad.dsuPort || 26760);
      }
    }

    const hidNote = panelEl.querySelector("#lpg-hid-note");
    if (hasAndroidBridge && (viewProfile === "gamepad" || activeMode === "gamepad")) {
      hidNote.textContent = T.src_apk;
      hidNote.style.display = "block";
    } else if (isMobileUa && !hasWebHid && (viewProfile === "gamepad" || extPad)) {
      hidNote.textContent = T.hid_android_note;
      hidNote.style.display = "block";
    } else {
      hidNote.style.display = "none";
    }

    const quatLbl = panelEl.querySelector("#lpg-use-quat")?.parentElement;
    if (quatLbl) quatLbl.style.display = viewProfile === "phone" ? "flex" : "none";

    panelEl.querySelectorAll("#lpg-output-seg button").forEach((b) => {
      b.classList.toggle("active", b.dataset.out === cfg.output);
    });
    const coMode = cfg.ctrlOutput || "gyro";
    panelEl.querySelector("#lpg-co-row").style.display = cfg.output === "controller" ? "block" : "none";
    panelEl.querySelectorAll("#lpg-co-seg button").forEach((b) => {
      b.classList.toggle("active", b.dataset.co === coMode);
    });
    panelEl.querySelector("#lpg-ctrl-hint").style.display = cfg.output === "controller" && coMode === "gyro" ? "block" : "none";
    panelEl.querySelectorAll("#lpg-space-seg button").forEach((b) => {
      b.classList.toggle("active", b.dataset.sp === cfg.space);
      b.disabled = (cfg.output === "mouse" || coMode !== "gyro") && b.dataset.sp === "native";
      b.style.opacity = b.disabled ? "0.45" : "1";
    });
    panelEl.querySelector("#lpg-sp-desc").textContent = spaceDescText(cfg.space);

    panelEl.querySelector("#lpg-sens").value = String(cfg.sensitivity);
    panelEl.querySelector("#lpg-sens-val").textContent = `${cfg.sensitivity.toFixed(1)}×`;
    panelEl.querySelector("#lpg-vs").value = String(cfg.verticalScale);
    panelEl.querySelector("#lpg-vs-val").textContent = `${cfg.verticalScale.toFixed(2)}×`;
    panelEl.querySelector("#lpg-sm").value = String(cfg.smoothingMs);
    panelEl.querySelector("#lpg-sm-val").textContent = `${Math.round(cfg.smoothingMs)} ms`;
    panelEl.querySelector("#lpg-dz").value = String(cfg.deadzoneDps);
    panelEl.querySelector("#lpg-dz-val").textContent = `${cfg.deadzoneDps.toFixed(1)} °/s`;
    panelEl.querySelector("#lpg-inv-x").checked = !!cfg.invertX;
    panelEl.querySelector("#lpg-inv-y").checked = !!cfg.invertY;
    panelEl.querySelector("#lpg-swap-xy").checked = cfg.swapXY !== false;
    panelEl.querySelector("#lpg-auto-cal").checked = cfg.autoCalibrate !== false;
    panelEl.querySelector("#lpg-use-quat").checked = cfg.useQuat !== false;

    updateLiveReadout();
  }

  function toggleGyroMenu(forceOpen) {
    const el = buildPanel();
    const open = typeof forceOpen === "boolean" ? forceOpen : !el.classList.contains("open");
    if (open) {
      try {
        if (document.pointerLockElement && typeof document.exitPointerLock === "function") {
          document.exitPointerLock();
        }
      } catch (_e) {}
    }
    if (backdropEl) backdropEl.classList.toggle("open", open);
    el.classList.toggle("open", open);
    if (open) {
      syncUi();
      if (!/Android|iPhone|iPad|iPod/i.test(navigator.userAgent || "")) {
        probeLocalGyroBridge(profiles.gamepad.dsuPort).then(() => syncUi());
      }
    }
    if (window.LumiNoxePlugins && typeof window.LumiNoxePlugins.syncUiCursor === "function") {
      window.LumiNoxePlugins.syncUiCursor();
    }
  }

  // Expose API so touch_controls.js sidebar button can open it cleanly
  window.__LP_GYRO__ = {
    toggleMenu: toggleGyroMenu,
    isOpen: () => Boolean(panelEl && panelEl.classList.contains("open")),
    setEnabled,
    setActiveMode,
    isEnabled: () => activeMode !== "off",
    getMode: () => activeMode,
    label: () => T.sb_btn,
    onLabel: () => T.on,
    syncSidebarButton,
  };

  // Auto-resume previous mode; prefer Android APK native bridge, then Desktop local bridge or authorized WebHID
  try {
    const prevMode = localStorage.getItem(STATE_KEY);
    const isMobileUa = /Android|iPhone|iPad|iPod/i.test(navigator.userAgent || "");
    if (getAndroidBridge() && (prevMode === "gamepad" || hasRealPhysicalGamepad())) {
      selectProfile("gamepad");
      setActiveMode("gamepad");
    } else if (!isMobileUa && (prevMode === "gamepad" || hasRealPhysicalGamepad())) {
      selectProfile("gamepad");
      const srcMode = profiles.gamepad.sourceMode || "auto";
      const tryResumeGamepad = async () => {
        if (srcMode === "auto" || srcMode === "bridge") {
          const probe = await probeLocalGyroBridge(profiles.gamepad.dsuPort);
          if (probe && activeMode === "off") {
            const st = probe.status || {};
            if (prevMode === "gamepad" || (Array.isArray(st.hid_devices) && st.hid_devices.length > 0) || st.dsu_live) {
              setActiveMode("gamepad");
              return;
            }
          }
        }
        const dev = await findAuthorizedHidDevice();
        if (dev && activeMode === "off") {
          setActiveMode("gamepad");
        }
      };
      tryResumeGamepad();
    } else if (prevMode === "phone" && window.isSecureContext && typeof DeviceMotionEvent !== "undefined" && typeof DeviceMotionEvent.requestPermission !== "function") {
      setActiveMode("phone");
    } else if (prevMode === "gamepad" && navigator.hid && typeof navigator.hid.getDevices === "function") {
      findAuthorizedHidDevice().then((dev) => {
        if (dev && activeMode === "off") {
          setActiveMode("gamepad");
        }
      });
    }
  } catch (_e) {}

  // Periodic live readout refresh while panel is open
  setInterval(updateLiveReadout, 300);

  // Stop sending on pagehide
  window.addEventListener("pagehide", stopListening);

  if (window.LumiNoxePlugins) {
    window.LumiNoxePlugins.register({
      id: "gyro_motion",
      icon: "🎯",
      scope: "stream",
      order: 70,
      defaultEnabled: true,
      name: {
        "zh-CN": "体感陀螺仪透传",
        "zh-TW": "體感陀螺儀透傳",
        en: "Motion & Gyro Passthrough",
        ja: "ジャイロ体感透過",
      },
      desc: {
        "zh-CN": "支持手机陀螺仪与外接 PS4/PS5/NS 手柄陀螺仪透传及鼠标/摇杆映射",
        "zh-TW": "支援手機與外接 PS4/PS5/NS 手把陀螺儀透傳及滑鼠/搖桿映射",
        en: "Phone & WebHID PS4/PS5/Switch gyro passthrough and stick/mouse aim",
        ja: "スマホ・PS4/PS5/Switchジャイロ透過とマウス/スティック変換",
      },
      setup: function (ctx) {
        if (ctx && ctx.sidebar && typeof ctx.sidebar.registerButton === "function") {
          ctx.sidebar.registerButton({
            id: "gyro_motion",
            pluginId: "gyro_motion",
            dataAttr: "data-lp-gyro-btn",
            order: 55,
            render: function (btn) {
              const on = activeMode !== "off";
              const lbl = on ? `🎯 ${T.sb_btn} (${T.on})` : `🎯 ${T.sb_btn}`;
              if (btn.firstChild && btn.firstChild.nodeType === 3) {
                if (btn.firstChild.nodeValue !== lbl) btn.firstChild.nodeValue = lbl;
              } else {
                btn.insertBefore(document.createTextNode(lbl), btn.firstChild);
              }
              btn.style.borderColor = on ? "rgba(52,211,153,0.75)" : "";
              btn.style.background = on ? "rgba(16,185,129,0.22)" : "";
            },
            onClick: function () {
              if (ctx.ui && typeof ctx.ui.closeSidebar === "function") ctx.ui.closeSidebar();
              if (ctx.ui && typeof ctx.ui.closeAllPopups === "function") ctx.ui.closeAllPopups("gyro_motion");
              toggleGyroMenu(true);
            },
          });
        }
        syncSidebarButton();
      },
      teardown: function (ctx) {
        toggleGyroMenu(false);
        setActiveMode("off");
        if (ctx && ctx.sidebar && typeof ctx.sidebar.unregisterButton === "function") {
          ctx.sidebar.unregisterButton("gyro_motion");
        }
      },
    });
  }
})();
