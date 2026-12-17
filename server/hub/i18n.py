from __future__ import annotations

from typing import Any

SUPPORTED_LANGS = ("zh-CN", "zh-TW", "en", "ja")
LANG_COOKIE = "lp_lang"

# Short label shown inside the square box icon, plus full dropdown name
LANG_META: dict[str, tuple[str, str]] = {
    "zh-CN": ("简", "简体中文"),
    "zh-TW": ("繁", "繁體中文"),
    "en": ("EN", "English"),
    "ja": ("日", "日本語"),
}


def normalize_lang(raw: str | None) -> str | None:
    if not raw:
        return None
    s = raw.strip().replace("_", "-").lower()
    if s in ("zh-cn", "zh-sg", "zh-hans", "zh-hans-cn"):
        return "zh-CN"
    if s in ("zh-tw", "zh-hk", "zh-mo", "zh-hant", "zh-hant-tw", "zh-hant-hk"):
        return "zh-TW"
    if s.startswith("zh-hant") or s.startswith("zh-tw") or s.startswith("zh-hk") or s.startswith("zh-mo"):
        return "zh-TW"
    if s == "zh" or s.startswith("zh-"):
        return "zh-CN"
    if s == "ja" or s.startswith("ja-"):
        return "ja"
    if s == "en" or s.startswith("en-"):
        return "en"
    return None


def detect_lang_from_header(accept_language: str | None) -> str:
    if not accept_language:
        return "en"
    items: list[tuple[float, str]] = []
    for part in accept_language.split(","):
        part = part.strip()
        if not part:
            continue
        q = 1.0
        if ";" in part:
            tag, rest = part.split(";", 1)
            tag = tag.strip()
            for kv in rest.split(";"):
                kv = kv.strip()
                if kv.startswith("q="):
                    try:
                        q = float(kv[2:])
                    except ValueError:
                        q = 0.0
        else:
            tag = part
        norm = normalize_lang(tag)
        if norm:
            items.append((q, norm))
    if not items:
        return "en"
    items.sort(key=lambda x: x[0], reverse=True)
    return items[0][1]


def detect_request_lang(query_lang: str | None, cookie_lang: str | None, accept_language: str | None) -> str:
    for cand in (query_lang, cookie_lang):
        norm = normalize_lang(cand)
        if norm:
            return norm
    return detect_lang_from_header(accept_language)


def format_duration_i18n(secs: int, lang: str) -> str:
    secs = max(0, int(secs))
    h, rem = divmod(secs, 3600)
    m, sec = divmod(rem, 60)
    if lang == "en":
        if h > 0:
            return f"{h}h {m}m"
        if m > 0:
            return f"{m}m {sec}s"
        return f"{sec}s"
    if lang == "ja":
        if h > 0:
            return f"{h}時間{m}分"
        if m > 0:
            return f"{m}分{sec}秒"
        return f"{sec}秒"
    if lang == "zh-TW":
        if h > 0:
            return f"{h}小時{m}分"
        if m > 0:
            return f"{m}分{sec}秒"
        return f"{sec}秒"
    if h > 0:
        return f"{h}小时{m}分"
    if m > 0:
        return f"{m}分{sec}秒"
    return f"{sec}秒"


T: dict[str, dict[str, str]] = {
    "zh-CN": {
        "default_title": "LumiNoxe 私有云串流中心",
        "lang_tooltip": "切换语言",
        # Setup page
        "setup_title": "首次安装初始化",
        "setup_badge": "首次安装向导",
        "setup_heading": "设置管理员账号",
        "setup_sub": "检测到当前服务端尚未初始化，请手动设置首位管理员账号与密码。完成后此初始化页面将永久关闭。",
        "setup_tip": "安全说明：密码采用加盐 <code>scrypt</code> 哈希、接入密钥与邀请码采用 <code>SHA-256</code> 哈希落盘，服务端配置文件与数据库均不保存任何明文凭据。",
        "setup_user_lbl": "管理员用户名（2-24 位英文字母/数字/下划线，不含中文）",
        "setup_user_ph": "请手动输入管理员用户名",
        "setup_pw_lbl": "管理员密码（至少 8 位，须含大写和小写字母）",
        "setup_pw_ph": "例如 MyPass2026（≥8 位，含大小写字母）",
        "setup_pw2_lbl": "确认管理员密码",
        "setup_pw2_ph": "再次输入管理员密码",
        "setup_btn": "创建管理员并完成初始化",
        # Login page
        "login_title": "登录",
        "login_sub": "使用你的个人账号登录，仅展示属于你自己的串流电脑",
        "login_user_lbl": "用户名",
        "login_user_ph": "输入用户名",
        "login_pw_lbl": "密码",
        "login_pw_ph": "输入密码",
        "login_btn": "登录",
        "login_foot_pre": "有邀请码？",
        "login_foot_link": "立即注册并领取专属接入密钥",
        # Register page
        "reg_title": "邀请码注册",
        "reg_heading": "邀请码注册",
        "reg_sub": "每个邀请码仅限注册 1 个账号并生成 1 把独立个人接入密钥（重名达到 5 次将永久作废）。注册完成后将密钥填入客户端 <code>LumiNoxeClient.exe</code> 即可接入。",
        "reg_code_lbl": "一次性邀请码",
        "reg_code_ph": "向管理员获取的 12 位邀请码",
        "reg_user_lbl": "用户名（2-24 位英文字母/数字/下划线）",
        "reg_user_ph": "建议与本机串流登录名一致",
        "reg_pw_lbl": "密码（至少 8 位，须含大写和小写字母）",
        "reg_pw_ph": "例如 MyPass2026（≥8 位，含大小写字母）",
        "reg_pw2_lbl": "确认密码",
        "reg_pw2_ph": "再次输入密码",
        "reg_btn": "完成注册并生成专属接入密钥",
        "reg_foot_pre": "已有账号？",
        "reg_foot_link": "返回登录",
        # Token once page
        "tok_title": "保存个人接入密钥",
        "tok_heading_admin": "🎉 管理员初始化完成（{user}）",
        "tok_heading_user": "🎉 注册成功（{user}）",
        "tok_desc": "服务端数据库仅保存 SHA-256 哈希，<strong>以下个人接入密钥仅展示这一次</strong>。请立即复制并填入你电脑的 <code>LumiNoxeClient.exe</code>（若遗忘，可在门户随时点击「重置密钥」重新生成）。",
        "tok_copy_btn": "复制个人接入密钥",
        "tok_go_admin": "管理后台 (/admin) →",
        "tok_go_portal": "进入我的门户 →",
        "tok_copied": "已复制个人接入密钥！",
        "copy_fallback": "请手动复制：",
        # Portal page
        "portal_stats": "当前账号: <strong>{user}</strong> · 我的设备 {total} 台（在线 {online} 台）",
        "portal_admin_btn": "管理后台 (/admin)",
        "portal_refresh": "刷新状态",
        "portal_logout": "退出登录",
        "portal_tok_lbl": "我的个人接入密钥（服务端仅存 SHA-256 哈希）:",
        "portal_tok_reset_btn": "重置并生成新密钥",
        "portal_online": "在线",
        "portal_offline": "离线",
        "portal_remove": "移除",
        "portal_remove_title": "移除节点",
        "portal_node_meta": "节点 ID: {nid} · 内置 WSS 隧道",
        "portal_last_seen": "最近在线: {seen}",
        "portal_enter": "进入串流",
        "portal_enter_lan": "LAN 串流",
        "portal_enter_relay": "中转串流",
        "portal_rename": "重命名",
        "portal_rename_save": "保存",
        "portal_rename_cancel": "取消",
        "portal_tab_overview": "概览",
        "portal_tab_devices": "设备",
        "portal_tab_settings": "设置",
        "portal_settings_title": "页面与账号设置",
        "portal_settings_sub": "外观、语言与会话操作",
        "portal_ver_legacy": "旧版客户端",
        "portal_self_badge": "当前本机",
        "portal_self_blocked": "🚫 已禁止自串流",
        "portal_self_title": "为防止画面递归捕获导致界面无响应，底层已禁止本机对自己串流（远程与本地均生效）",
        "self_block_heading": "已禁止本机自串流",
        "self_block_desc": "检测到当前浏览器运行在被控端本机上。为防止无限递归截屏导致画面冻结或异常，系统底层已禁止客户端对自己发起远程或本地串流。请使用手机、平板或其他电脑连接本机。",
        "self_block_back": "← 返回控制门户",
        "portal_sunshine": "⚙ Sunshine 设置面板",
        "portal_dev_offline": "设备离线",
        "portal_empty_title": "你的账号下暂无已接入电脑",
        "portal_empty_sub": "在 Windows 被控电脑打开 <code>LumiNoxeClient.exe</code>，填入本服务端地址与你的个人接入密钥即可自动出现在这里（仅你本人可见）。",
        "js_copied": "已复制到剪贴板！",
        "js_reset_confirm": "重置后旧密钥立即失效，在线客户端需更换新密钥重连。新密钥仅展示一次，确定重置吗？",
        "js_reset_fail": "重置失败: HTTP ",
        "js_reset_once_hdr": "新个人接入密钥（仅此一次显示，请立即复制）：",
        "js_copy_new_tok": "复制新密钥",
        "js_del_node_confirm": "确定移除设备 \"{name}\" ({id}) 吗？",
        "js_del_fail": "移除失败: HTTP ",
        # Admin page
        "admin_title": "管理员后台",
        "admin_heading": "管理员后台 (/admin)",
        "admin_sub": "管理员: {admin} · 数据库采用零明文哈希存储（密码 scrypt，密钥与邀请码 SHA-256）",
        "admin_back": "← 返回我的门户",
        "admin_refresh": "刷新数据",
        "admin_inv_title": "一次性邀请码管理（仅显示最新 10 个未使用邀请码；已使用记录归档至下方用户表）",
        "admin_inv_more": "当前共有 {total} 个有效未使用邀请码，此处仅展示最新的 {shown} 个。",
        "admin_inv_note_ph": "可选备注（如：给朋友A）",
        "admin_inv_gen_btn": "+ 生成新邀请码",
        "admin_th_mask": "邀请码掩码",
        "admin_th_note": "备注",
        "admin_th_status": "状态",
        "admin_th_created": "创建时间",
        "admin_th_ops": "操作",
        "admin_inv_empty": "暂无未使用的邀请码",
        "admin_inv_used": "已使用 ({user})",
        "admin_inv_invalid": "已失效 ({reason})",
        "admin_inv_unused": "未使用",
        "admin_inv_dup_warn": " · 重名 {att}/{max_att}",
        "admin_inv_revoke": "作废并删除",
        "admin_users_title": "用户运行统计（隐私保护：不显示用户设备昵称）",
        "admin_users_note": "「隧道流量」统计经 Hub 内置 WSS 隧道转发的流量；WebRTC P2P 直连不经服务器，TURN UDP 中继流量可在 coturn 容器日志查看。",
        "admin_th_user": "用户名",
        "admin_th_role": "角色",
        "admin_th_invite": "注册邀请码",
        "admin_th_dev": "在线 / 设备数",
        "admin_th_ip": "最近公网 IP",
        "admin_th_dur": "累计在线时长",
        "admin_th_traffic": "累计隧道流量",
        "role_admin": "管理员",
        "role_user": "普通用户",
        "st_disabled": "已禁用",
        "st_normal": "正常",
        "act_enable": "启用",
        "act_disable": "禁用",
        "act_delete": "删除",
        "js_inv_gen_fail": "生成失败: HTTP ",
        "js_inv_once_hdr": "已生成一次性邀请码（服务端仅保存哈希，此明文仅展示这一次，请立即复制发送）：",
        "js_inv_code_lbl": "邀请码: ",
        "js_copy_code": "复制邀请码",
        "js_copy_link": "复制注册链接",
        "js_reload_list": "刷新列表",
        "js_revoke_confirm": "确定作废该邀请码？",
        "js_revoke_fail": "作废失败: HTTP ",
        "js_user_del_confirm": "确定删除用户 {u} 及其所有绑定设备吗？",
        "js_user_act_confirm": "确定对用户 {u} 执行 {act} 吗？",
        "js_op_fail": "操作失败: HTTP ",
        # Server API / Form Errors
        "err_pw_mismatch": "两次输入的密码不一致，请重新输入。",
        "cap_lbl": "人机验证码",
        "cap_ph_cn": "输入图片计算结果（数字）",
        "cap_ph_intl": "输入图片中 5 位字符（不区分大小写）",
        "cap_refresh": "点击刷新验证码",
        "err_captcha": "验证码错误或已过期，请重新输入（本次未消耗重名次数）。",
        "err_login_failed": "用户名或密码错误（或账号已被禁用）。",
        "err_setup_already": "服务端已完成首次初始化，管理员账号已存在。",
        "err_admin_only": "仅管理员可访问",
        "err_node_offline": "该被控端当前离线（请确认被控电脑已打开 LumiNoxeClient.exe 并处于“内置隧道在线”状态）。",
        "err_node_not_found": "节点不存在",
        "err_node_forbidden": "无权访问其他用户的设备",
        "err_invalid_json": "请求格式错误",
        "err_inv_required": "请输入邀请码。",
        "err_user_fmt": "用户名格式不正确：须为 2–24 位英文字母、数字、下划线或短横线，且以字母或数字开头（本次未消耗重名次数）。",
        "err_pw_short": "密码须至少 8 位且同时包含大写字母和小写字母（本次未消耗重名次数）。",
        "pw_str_label": "密码强度：",
        "pw_str_empty": "请输入密码",
        "pw_str_weak": "弱（未满足要求）",
        "pw_str_medium": "中（符合要求）",
        "pw_str_strong": "强",
        "pw_str_very_strong": "极强",
        "pw_rule_len": "至少 8 位",
        "pw_rule_upper": "含大写字母 (A-Z)",
        "pw_rule_lower": "含小写字母 (a-z)",
        "pw_rule_match": "两次密码一致",
        "pw_rule_mismatch": "两次密码不一致",
        "err_inv_not_found": "邀请码不存在，请核对是否输入有误。",
        "err_inv_used": "该邀请码已被使用，一个邀请码仅限注册一个账号。",
        "err_inv_invalidated": "该邀请码已永久失效（原因：{reason}），请联系管理员获取新邀请码。",
        "err_inv_exhausted": "用户名「{uname}」重名已达 {max_att}/{max_att} 次上限，该邀请码已永久作废！请联系管理员重新获取邀请码。",
        "err_inv_dup": "重名警告（第 {att}/{max_att} 次）：用户名「{uname}」已被占用，请更换其他用户名！剩余 {rem} 次机会，满 {max_att} 次后邀请码将永久失效。",
        "msg_activate_ok": "邀请码激活成功！账号「{uname}」已创建，专属接入密钥已自动生成。",
    },
    "zh-TW": {
        "default_title": "LumiNoxe 私有雲串流中心",
        "lang_tooltip": "切換語言",
        "setup_title": "首次安裝初始化",
        "setup_badge": "首次安裝精靈",
        "setup_heading": "設定管理員帳號",
        "setup_sub": "偵測到目前伺服器尚未初始化，請手動設定首位管理員帳號與密碼。完成後此初始化頁面將永久關閉。",
        "setup_tip": "安全說明：密碼採用加鹽 <code>scrypt</code> 雜湊、接入金鑰與邀請碼採用 <code>SHA-256</code> 雜湊落盤，伺服器設定檔與資料庫均不儲存任何明文憑證。",
        "setup_user_lbl": "管理員使用者名稱（2-24 位英文字母/數字/底線，不含中文）",
        "setup_user_ph": "請手動輸入管理員使用者名稱",
        "setup_pw_lbl": "管理員密碼（至少 8 位，須含大寫與小寫字母）",
        "setup_pw_ph": "例如 MyPass2026（≥8 位，含大小寫字母）",
        "setup_pw2_lbl": "確認管理員密碼",
        "setup_pw2_ph": "再次輸入管理員密碼",
        "setup_btn": "建立管理員並完成初始化",
        "login_title": "登入",
        "login_sub": "使用您的個人帳號登入，僅顯示屬於您自己的串流電腦",
        "login_user_lbl": "使用者名稱",
        "login_user_ph": "輸入使用者名稱",
        "login_pw_lbl": "密碼",
        "login_pw_ph": "輸入密碼",
        "login_btn": "登入",
        "login_foot_pre": "有邀請碼？",
        "login_foot_link": "立即註冊並領取專屬接入金鑰",
        "reg_title": "邀請碼註冊",
        "reg_heading": "邀請碼註冊",
        "reg_sub": "每個邀請碼僅限註冊 1 個帳號並產生 1 把獨立個人接入金鑰（重名達 5 次將永久作廢）。註冊完成後將金鑰填入用戶端 <code>LumiNoxeClient.exe</code> 即可接入。",
        "reg_code_lbl": "一次性邀請碼",
        "reg_code_ph": "向管理員取得的 12 位邀請碼",
        "reg_user_lbl": "使用者名稱（2-24 位英文字母/數字/底線）",
        "reg_user_ph": "建議與本機串流登入名稱一致",
        "reg_pw_lbl": "密碼（至少 8 位，須含大寫與小寫字母）",
        "reg_pw_ph": "例如 MyPass2026（≥8 位，含大小寫字母）",
        "reg_pw2_lbl": "確認密碼",
        "reg_pw2_ph": "再次輸入密碼",
        "reg_btn": "完成註冊並產生專屬接入金鑰",
        "reg_foot_pre": "已有帳號？",
        "reg_foot_link": "返回登入",
        "tok_title": "儲存個人接入金鑰",
        "tok_heading_admin": "🎉 管理員初始化完成（{user}）",
        "tok_heading_user": "🎉 註冊成功（{user}）",
        "tok_desc": "伺服器資料庫僅儲存 SHA-256 雜湊，<strong>以下個人接入金鑰僅顯示這一次</strong>。請立即複製並填入電腦的 <code>LumiNoxeClient.exe</code>（若遺忘，可在入口頁面隨時點擊「重設金鑰」重新產生）。",
        "tok_copy_btn": "複製個人接入金鑰",
        "tok_go_admin": "管理後台 (/admin) →",
        "tok_go_portal": "進入我的入口 →",
        "tok_copied": "已複製個人接入金鑰！",
        "copy_fallback": "請手動複製：",
        "portal_stats": "目前帳號: <strong>{user}</strong> · 我的裝置 {total} 台（線上 {online} 台）",
        "portal_admin_btn": "管理後台 (/admin)",
        "portal_refresh": "重新整理",
        "portal_logout": "登出",
        "portal_tok_lbl": "我的個人接入金鑰（伺服器僅存 SHA-256 雜湊）:",
        "portal_tok_reset_btn": "重設並產生新金鑰",
        "portal_online": "線上",
        "portal_offline": "離線",
        "portal_remove": "移除",
        "portal_remove_title": "移除節點",
        "portal_node_meta": "節點 ID: {nid} · 內建 WSS 通道",
        "portal_last_seen": "最近上線: {seen}",
        "portal_enter": "進入串流",
        "portal_enter_lan": "LAN 串流",
        "portal_enter_relay": "中轉串流",
        "portal_rename": "重新命名",
        "portal_rename_save": "儲存",
        "portal_rename_cancel": "取消",
        "portal_tab_overview": "概覽",
        "portal_tab_devices": "裝置",
        "portal_tab_settings": "設定",
        "portal_settings_title": "頁面與帳號設定",
        "portal_settings_sub": "外觀、語言與工作階段操作",
        "portal_ver_legacy": "舊版用戶端",
        "portal_self_badge": "目前本機",
        "portal_self_blocked": "🚫 已禁止自串流",
        "portal_self_title": "為防止畫面遞迴擷取導致介面無回應，底層已禁止本機對自己串流（遠端與本機皆生效）",
        "self_block_heading": "已禁止本機自串流",
        "self_block_desc": "偵測到目前瀏覽器執行於被控端本機上。為防止無限遞迴截圖導致畫面凍結或異常，系統底層已禁止用戶端對自己發起遠端或本機串流。請使用手機、平板或其他電腦連線本機。",
        "self_block_back": "← 返回控制門戶",
        "portal_sunshine": "⚙ Sunshine 設定面板",
        "portal_dev_offline": "裝置離線",
        "portal_empty_title": "您的帳號下尚無已接入電腦",
        "portal_empty_sub": "在 Windows 被控電腦開啟 <code>LumiNoxeClient.exe</code>，填入本伺服器位址與您的個人接入金鑰即可自動出現在這裡（僅您本人可見）。",
        "js_copied": "已複製到剪貼簿！",
        "js_reset_confirm": "重設後舊金鑰立即失效，線上用戶端需更換新金鑰重連。新金鑰僅顯示一次，確定重設嗎？",
        "js_reset_fail": "重設失敗: HTTP ",
        "js_reset_once_hdr": "新個人接入金鑰（僅此一次顯示，請立即複製）：",
        "js_copy_new_tok": "複製新金鑰",
        "js_del_node_confirm": "確定移除裝置 \"{name}\" ({id}) 嗎？",
        "js_del_fail": "移除失敗: HTTP ",
        "admin_title": "管理員後台",
        "admin_heading": "管理員後台 (/admin)",
        "admin_sub": "管理員: {admin} · 資料庫採用零明文雜湊儲存（密碼 scrypt，金鑰與邀請碼 SHA-256）",
        "admin_back": "← 返回我的入口",
        "admin_refresh": "重新整理",
        "admin_inv_title": "一次性邀請碼管理（僅顯示最新 10 個未使用邀請碼；已使用紀錄歸檔至下方使用者表）",
        "admin_inv_more": "目前共有 {total} 個有效未使用邀請碼，此處僅顯示最新的 {shown} 個。",
        "admin_inv_note_ph": "可選備註（如：給朋友A）",
        "admin_inv_gen_btn": "+ 產生新邀請碼",
        "admin_th_mask": "邀請碼遮罩",
        "admin_th_note": "備註",
        "admin_th_status": "狀態",
        "admin_th_created": "建立時間",
        "admin_th_ops": "操作",
        "admin_inv_empty": "暫無未使用的邀請碼",
        "admin_inv_used": "已使用 ({user})",
        "admin_inv_invalid": "已失效 ({reason})",
        "admin_inv_unused": "未使用",
        "admin_inv_dup_warn": " · 重名 {att}/{max_att}",
        "admin_inv_revoke": "作廢並刪除",
        "admin_users_title": "使用者運行統計（隱私保護：不顯示使用者裝置暱稱）",
        "admin_users_note": "「通道流量」統計經 Hub 內建 WSS 通道轉發的流量；WebRTC P2P 直連不經伺服器，TURN UDP 中繼流量可在 coturn 容器日誌查看。",
        "admin_th_user": "使用者名稱",
        "admin_th_role": "角色",
        "admin_th_invite": "註冊邀請碼",
        "admin_th_dev": "線上 / 裝置數",
        "admin_th_ip": "最近公網 IP",
        "admin_th_dur": "累計在線時長",
        "admin_th_traffic": "累計通道流量",
        "role_admin": "管理員",
        "role_user": "一般使用者",
        "st_disabled": "已停用",
        "st_normal": "正常",
        "act_enable": "啟用",
        "act_disable": "停用",
        "act_delete": "刪除",
        "js_inv_gen_fail": "產生失敗: HTTP ",
        "js_inv_once_hdr": "已產生一次性邀請碼（伺服器僅儲存雜湊，此明文僅顯示這一次，請立即複製傳送）：",
        "js_inv_code_lbl": "邀請碼: ",
        "js_copy_code": "複製邀請碼",
        "js_copy_link": "複製註冊連結",
        "js_reload_list": "重新整理列表",
        "js_revoke_confirm": "確定作廢該邀請碼？",
        "js_revoke_fail": "作廢失敗: HTTP ",
        "js_user_del_confirm": "確定刪除使用者 {u} 及其所有綁定裝置嗎？",
        "js_user_act_confirm": "確定對使用者 {u} 執行 {act} 嗎？",
        "js_op_fail": "操作失敗: HTTP ",
        "err_pw_mismatch": "兩次輸入的密碼不一致，請重新輸入。",
        "cap_lbl": "人機驗證碼",
        "cap_ph_cn": "輸入圖片計算結果（數字）",
        "cap_ph_intl": "輸入圖片中 5 位字元（不分大小寫）",
        "cap_refresh": "點擊重新整理驗證碼",
        "err_captcha": "驗證碼錯誤或已過期，請重新輸入（本次未消耗重名次數）。",
        "err_login_failed": "使用者名稱或密碼錯誤（或帳號已被停用）。",
        "err_setup_already": "伺服器已完成首次初始化，管理員帳號已存在。",
        "err_admin_only": "僅限管理員存取",
        "err_node_offline": "該被控端目前離線（請確認被控電腦已開啟 LumiNoxeClient.exe 並處於「內建通道線上」狀態）。",
        "err_node_not_found": "節點不存在",
        "err_node_forbidden": "無權存取其他使用者的裝置",
        "err_invalid_json": "請求格式錯誤",
        "err_inv_required": "請輸入邀請碼。",
        "err_user_fmt": "使用者名稱格式不正確：須為 2–24 位英文字母、數字、底線或連字號，且以字母或數字開頭（本次未消耗重名次數）。",
        "err_pw_short": "密碼須至少 8 位且同時包含大寫字母與小寫字母（本次未消耗重名次數）。",
        "pw_str_label": "密碼強度：",
        "pw_str_empty": "請輸入密碼",
        "pw_str_weak": "弱（未符合要求）",
        "pw_str_medium": "中（符合要求）",
        "pw_str_strong": "強",
        "pw_str_very_strong": "極強",
        "pw_rule_len": "至少 8 位",
        "pw_rule_upper": "含大寫字母 (A-Z)",
        "pw_rule_lower": "含小寫字母 (a-z)",
        "pw_rule_match": "兩次密碼一致",
        "pw_rule_mismatch": "兩次密碼不一致",
        "err_inv_not_found": "邀請碼不存在，請核對是否輸入有誤。",
        "err_inv_used": "該邀請碼已被使用，一個邀請碼僅限註冊一個帳號。",
        "err_inv_invalidated": "該邀請碼已永久失效（原因：{reason}），請聯絡管理員取得新邀請碼。",
        "err_inv_exhausted": "使用者名稱「{uname}」重名已達 {max_att}/{max_att} 次上限，該邀請碼已永久作廢！請聯絡管理員重新取得邀請碼。",
        "err_inv_dup": "重名警告（第 {att}/{max_att} 次）：使用者名稱「{uname}」已被佔用，請更換其他名稱！剩餘 {rem} 次機會，滿 {max_att} 次後邀請碼將永久失效。",
        "msg_activate_ok": "邀請碼啟用成功！帳號「{uname}」已建立，專屬接入金鑰已自動產生。",
    },
    "en": {
        "default_title": "LumiNoxe Cloud Streaming Hub",
        "lang_tooltip": "Switch Language",
        "setup_title": "Initial Setup",
        "setup_badge": "First-Time Setup",
        "setup_heading": "Create Administrator Account",
        "setup_sub": "No administrator account exists yet. Please create the initial admin username and password. Once finished, this setup page closes permanently.",
        "setup_tip": "Security: Passwords use salted <code>scrypt</code> hashes; join tokens and invite codes are stored as <code>SHA-256</code> hashes only. Zero plaintext secrets on disk or in .env.",
        "setup_user_lbl": "Admin Username (2–24 chars: letters, digits, _ or -)",
        "setup_user_ph": "Enter administrator username",
        "setup_pw_lbl": "Admin Password (8+ chars, uppercase & lowercase)",
        "setup_pw_ph": "e.g. MyPass2026 (8+ chars, A-Z & a-z)",
        "setup_pw2_lbl": "Confirm Password",
        "setup_pw2_ph": "Re-enter admin password",
        "setup_btn": "Create Admin & Complete Setup",
        "login_title": "Sign In",
        "login_sub": "Sign in with your personal account to access only your own streaming PCs",
        "login_user_lbl": "Username",
        "login_user_ph": "Enter username",
        "login_pw_lbl": "Password",
        "login_pw_ph": "Enter password",
        "login_btn": "Sign In",
        "login_foot_pre": "Have an invite code?",
        "login_foot_link": "Register & get your personal join token",
        "reg_title": "Invite Registration",
        "reg_heading": "Register with Invite Code",
        "reg_sub": "Each invite code creates 1 account and 1 unique personal join token (auto-revoked after 5 duplicate-username attempts). Paste the generated token into <code>LumiNoxeClient.exe</code> to connect.",
        "reg_code_lbl": "One-Time Invite Code",
        "reg_code_ph": "12-char invite code from admin",
        "reg_user_lbl": "Username (2–24 chars: letters, digits, _ or -)",
        "reg_user_ph": "Recommended to match your streaming login",
        "reg_pw_lbl": "Password (8+ chars, uppercase & lowercase)",
        "reg_pw_ph": "e.g. MyPass2026 (8+ chars, A-Z & a-z)",
        "reg_pw2_lbl": "Confirm Password",
        "reg_pw2_ph": "Re-enter password",
        "reg_btn": "Register & Generate Join Token",
        "reg_foot_pre": "Already have an account?",
        "reg_foot_link": "Back to Sign In",
        "tok_title": "Save Your Join Token",
        "tok_heading_admin": "🎉 Admin Setup Complete ({user})",
        "tok_heading_user": "🎉 Registration Complete ({user})",
        "tok_desc": "Only a SHA-256 hash is stored on the server. <strong>This join token is shown ONCE</strong>—copy it now and paste it into <code>LumiNoxeClient.exe</code> (you can reset and generate a new token anytime in the portal).",
        "tok_copy_btn": "Copy Join Token",
        "tok_go_admin": "Admin Panel (/admin) →",
        "tok_go_portal": "Go to My Portal →",
        "tok_copied": "Join token copied!",
        "copy_fallback": "Please copy manually:",
        "portal_stats": "Account: <strong>{user}</strong> · My Devices: {total} ({online} online)",
        "portal_admin_btn": "Admin (/admin)",
        "portal_refresh": "Refresh",
        "portal_logout": "Sign Out",
        "portal_tok_lbl": "My Join Token (SHA-256 hash only on server):",
        "portal_tok_reset_btn": "Reset & Generate New Token",
        "portal_online": "Online",
        "portal_offline": "Offline",
        "portal_remove": "Remove",
        "portal_remove_title": "Remove device",
        "portal_node_meta": "Node ID: {nid} · Built-in WSS Tunnel",
        "portal_last_seen": "Last seen: {seen}",
        "portal_enter": "Stream",
        "portal_enter_lan": "LAN Stream",
        "portal_enter_relay": "Relay",
        "portal_rename": "Rename",
        "portal_rename_save": "Save",
        "portal_rename_cancel": "Cancel",
        "portal_tab_overview": "Overview",
        "portal_tab_devices": "Devices",
        "portal_tab_settings": "Settings",
        "portal_settings_title": "Portal & Account Settings",
        "portal_settings_sub": "Theme, language, and session controls",
        "portal_ver_legacy": "Legacy",
        "portal_self_badge": "This PC",
        "portal_self_blocked": "🚫 Self-Stream Blocked",
        "portal_self_title": "Streaming this PC to itself is blocked at the core level (both remote and local) to prevent recursive capture freeze",
        "self_block_heading": "Self-Streaming Blocked",
        "self_block_desc": "This browser is running on the same host machine. Streaming a host to itself is blocked at the software level (both remote and local) to prevent recursive screen capture freezes. Please connect from a phone, tablet, or another PC.",
        "self_block_back": "← Back to Portal",
        "portal_sunshine": "⚙ Sunshine Settings",
        "portal_dev_offline": "Offline",
        "portal_empty_title": "No PCs connected to your account yet",
        "portal_empty_sub": "Launch <code>LumiNoxeClient.exe</code> on your Windows host PC, enter this server URL and your personal join token, and it will appear here (visible only to you).",
        "js_copied": "Copied to clipboard!",
        "js_reset_confirm": "Resetting invalidates your old token immediately and disconnects active clients. The new token is shown once. Continue?",
        "js_reset_fail": "Reset failed: HTTP ",
        "js_reset_once_hdr": "New Personal Join Token (shown ONCE—copy now):",
        "js_copy_new_tok": "Copy New Token",
        "js_del_node_confirm": "Remove device \"{name}\" ({id})?",
        "js_del_fail": "Remove failed: HTTP ",
        "admin_title": "Admin Panel",
        "admin_heading": "Admin Panel (/admin)",
        "admin_sub": "Admin: {admin} · Zero-plaintext hashed storage (scrypt passwords, SHA-256 tokens & invites)",
        "admin_back": "← My Portal",
        "admin_refresh": "Refresh",
        "admin_inv_title": "One-Time Invite Codes (Showing latest 10 unused codes; used codes are recorded under Users)",
        "admin_inv_more": "{total} active unused invites in total; showing latest {shown}.",
        "admin_inv_note_ph": "Optional note (e.g. for Friend A)",
        "admin_inv_gen_btn": "+ Generate Invite",
        "admin_th_mask": "Masked Code",
        "admin_th_note": "Note",
        "admin_th_status": "Status",
        "admin_th_created": "Created",
        "admin_th_ops": "Actions",
        "admin_inv_empty": "No unused invite codes",
        "admin_inv_used": "Used ({user})",
        "admin_inv_invalid": "Revoked ({reason})",
        "admin_inv_unused": "Available",
        "admin_inv_dup_warn": " · Dup {att}/{max_att}",
        "admin_inv_revoke": "Revoke & Delete",
        "admin_users_title": "User Usage Stats (Privacy: user device nicknames are hidden)",
        "admin_users_note": "Tunnel traffic measures data relayed through the built-in WSS tunnel; direct WebRTC P2P bypasses the hub, and TURN UDP relay traffic is visible in coturn logs.",
        "admin_th_user": "Username",
        "admin_th_role": "Role",
        "admin_th_invite": "Invite Used",
        "admin_th_dev": "Online / Devices",
        "admin_th_ip": "Last Public IP",
        "admin_th_dur": "Online Duration",
        "admin_th_traffic": "Tunnel Traffic",
        "role_admin": "Admin",
        "role_user": "User",
        "st_disabled": "Disabled",
        "st_normal": "Active",
        "act_enable": "Enable",
        "act_disable": "Disable",
        "act_delete": "Delete",
        "js_inv_gen_fail": "Generation failed: HTTP ",
        "js_inv_once_hdr": "One-time invite created (only SHA-256 hash stored—copy this plaintext now):",
        "js_inv_code_lbl": "Invite Code: ",
        "js_copy_code": "Copy Code",
        "js_copy_link": "Copy Invite Link",
        "js_reload_list": "Reload List",
        "js_revoke_confirm": "Revoke this invite code?",
        "js_revoke_fail": "Revoke failed: HTTP ",
        "js_user_del_confirm": "Delete user {u} and all their bound devices?",
        "js_user_act_confirm": "Run action '{act}' on user {u}?",
        "js_op_fail": "Operation failed: HTTP ",
        "err_pw_mismatch": "Passwords do not match. Please try again.",
        "cap_lbl": "Verification Code",
        "cap_ph_cn": "Enter numeric result",
        "cap_ph_intl": "Enter 5 characters (case-insensitive)",
        "cap_refresh": "Click to refresh",
        "err_captcha": "Invalid or expired verification code. Please try again (attempt not counted).",
        "err_login_failed": "Invalid username or password (or account disabled).",
        "err_setup_already": "Server is already initialized; an admin account already exists.",
        "err_admin_only": "Administrators only",
        "err_node_offline": "This host PC is currently offline (make sure LumiNoxeClient.exe is running and connected).",
        "err_node_not_found": "Node not found",
        "err_node_forbidden": "Access denied: this device belongs to another user",
        "err_invalid_json": "Invalid JSON request",
        "err_inv_required": "Please enter an invite code.",
        "err_user_fmt": "Invalid username: must be 2–24 letters, digits, _ or -, starting with a letter/digit (attempt not counted).",
        "err_pw_short": "Password must be at least 8 characters and include both uppercase and lowercase letters (attempt not counted).",
        "pw_str_label": "Strength: ",
        "pw_str_empty": "Enter a password",
        "pw_str_weak": "Weak (requirements not met)",
        "pw_str_medium": "Medium (valid)",
        "pw_str_strong": "Strong",
        "pw_str_very_strong": "Very strong",
        "pw_rule_len": "8+ chars",
        "pw_rule_upper": "Uppercase (A-Z)",
        "pw_rule_lower": "Lowercase (a-z)",
        "pw_rule_match": "Passwords match",
        "pw_rule_mismatch": "Passwords do not match",
        "err_inv_not_found": "Invite code not found. Please check for typos.",
        "err_inv_used": "This invite code has already been used (1 code = 1 account).",
        "err_inv_invalidated": "This invite code is permanently invalidated ({reason}). Please request a new one from the admin.",
        "err_inv_exhausted": "Username '{uname}' reached {max_att}/{max_att} duplicate attempts. This invite code is now permanently invalidated!",
        "err_inv_dup": "Duplicate warning ({att}/{max_att}): username '{uname}' is already taken! {rem} attempt(s) remaining before this invite code is revoked.",
        "msg_activate_ok": "Invite activated! Account '{uname}' created and personal join token generated.",
    },
    "ja": {
        "default_title": "LumiNoxe クラウドストリーミングハブ",
        "lang_tooltip": "言語を切り替え",
        "setup_title": "初期セットアップ",
        "setup_badge": "初回セットアップ",
        "setup_heading": "管理者アカウントを作成",
        "setup_sub": "サーバーは未初期化です。最初の管理者ユーザー名とパスワードを手動で設定してください。完了後、このページは永久に閉じられます。",
        "setup_tip": "セキュリティ：パスワードはソルト付き <code>scrypt</code>、接続トークンと招待コードは <code>SHA-256</code> ハッシュのみで保存され、設定ファイルや DB に平文は残りません。",
        "setup_user_lbl": "管理者ユーザー名（2〜24文字の半角英数字・_・-）",
        "setup_user_ph": "管理者ユーザー名を入力",
        "setup_pw_lbl": "管理者パスワード（8文字以上・大文字と小文字必須）",
        "setup_pw_ph": "例: MyPass2026（8文字以上・大小英字）",
        "setup_pw2_lbl": "パスワード確認",
        "setup_pw2_ph": "もう一度パスワードを入力",
        "setup_btn": "管理者を作成して初期化を完了",
        "login_title": "ログイン",
        "login_sub": "個人アカウントでログインすると、ご自身のストリーミング PC のみ表示されます",
        "login_user_lbl": "ユーザー名",
        "login_user_ph": "ユーザー名を入力",
        "login_pw_lbl": "パスワード",
        "login_pw_ph": "パスワードを入力",
        "login_btn": "ログイン",
        "login_foot_pre": "招待コードをお持ちですか？",
        "login_foot_link": "新規登録して専用接続トークンを取得",
        "reg_title": "招待コード登録",
        "reg_heading": "招待コードで登録",
        "reg_sub": "1つの招待コードで1アカウントと専用接続トークンを発行できます（重複エラー5回で自動失効）。発行されたトークンを <code>LumiNoxeClient.exe</code> に入力して接続してください。",
        "reg_code_lbl": "使い捨て招待コード",
        "reg_code_ph": "管理者から受け取った12桁の招待コード",
        "reg_user_lbl": "ユーザー名（2〜24文字の半角英数字・_・-）",
        "reg_user_ph": "ストリーミング用ユーザー名と統一を推奨",
        "reg_pw_lbl": "パスワード（8文字以上・大文字と小文字必須）",
        "reg_pw_ph": "例: MyPass2026（8文字以上・大小英字）",
        "reg_pw2_lbl": "パスワード確認",
        "reg_pw2_ph": "もう一度パスワードを入力",
        "reg_btn": "登録して専用接続トークンを発行",
        "reg_foot_pre": "すでにアカウントをお持ちですか？",
        "reg_foot_link": "ログインへ戻る",
        "tok_title": "接続トークンを保存",
        "tok_heading_admin": "🎉 管理者セットアップ完了（{user}）",
        "tok_heading_user": "🎉 登録完了（{user}）",
        "tok_desc": "サーバーには SHA-256 ハッシュのみ保存されます。<strong>この接続トークンは一度しか表示されません</strong>。今すぐコピーして <code>LumiNoxeClient.exe</code> に入力してください（忘れた場合はポータルでいつでも再発行できます）。",
        "tok_copy_btn": "接続トークンをコピー",
        "tok_go_admin": "管理パネル (/admin) →",
        "tok_go_portal": "マイポータルへ →",
        "tok_copied": "接続トークンをコピーしました！",
        "copy_fallback": "手動でコピーしてください：",
        "portal_stats": "アカウント: <strong>{user}</strong> · マイデバイス {total} 台（オンライン {online} 台）",
        "portal_admin_btn": "管理パネル (/admin)",
        "portal_refresh": "更新",
        "portal_logout": "ログアウト",
        "portal_tok_lbl": "個人接続トークン（サーバーは SHA-256 ハッシュのみ保存）:",
        "portal_tok_reset_btn": "トークンを再発行",
        "portal_online": "オンライン",
        "portal_offline": "オフライン",
        "portal_remove": "削除",
        "portal_remove_title": "ノードを削除",
        "portal_node_meta": "ノード ID: {nid} · 内蔵 WSS トンネル",
        "portal_last_seen": "最終接続: {seen}",
        "portal_enter": "配信開始",
        "portal_enter_lan": "LAN 配信",
        "portal_enter_relay": "中継配信",
        "portal_rename": "名前変更",
        "portal_rename_save": "保存",
        "portal_rename_cancel": "キャンセル",
        "portal_tab_overview": "概要",
        "portal_tab_devices": "端末",
        "portal_tab_settings": "設定",
        "portal_settings_title": "ポータルとアカウント設定",
        "portal_settings_sub": "外観・言語・セッション操作",
        "portal_ver_legacy": "旧版",
        "portal_self_badge": "このPC",
        "portal_self_blocked": "🚫 自配信禁止",
        "portal_self_title": "再帰キャプチャによる画面フリーズを防ぐため、自分自身への配信はリモート・ローカルともに禁止されています",
        "self_block_heading": "自分自身への配信をブロックしました",
        "self_block_desc": "このブラウザは配信元PC自身で動作しています。無限再帰キャプチャによる画面フリーズを防ぐため、リモート・ローカルを問わず自配信はシステム層で禁止されています。スマホ・タブレット・別のPCから接続してください。",
        "self_block_back": "← ポータルへ戻る",
        "portal_sunshine": "⚙ Sunshine 設定パネル",
        "portal_dev_offline": "オフライン",
        "portal_empty_title": "接続済みの PC がまだありません",
        "portal_empty_sub": "Windows ホスト PC で <code>LumiNoxeClient.exe</code> を起動し、このサーバー URL と個人接続トークンを入力するとここに表示されます（ご本人のみ閲覧可能）。",
        "js_copied": "クリップボードにコピーしました！",
        "js_reset_confirm": "再発行すると旧トークンは直ちに無効となり、接続中のクライアントは再接続が必要です。新トークンは一度のみ表示されます。続行しますか？",
        "js_reset_fail": "再発行に失敗しました: HTTP ",
        "js_reset_once_hdr": "新しい個人接続トークン（一度のみ表示・今すぐコピーしてください）：",
        "js_copy_new_tok": "新トークンをコピー",
        "js_del_node_confirm": "デバイス \"{name}\" ({id}) を削除しますか？",
        "js_del_fail": "削除に失敗しました: HTTP ",
        "admin_title": "管理パネル",
        "admin_heading": "管理パネル (/admin)",
        "admin_sub": "管理者: {admin} · ゼロ平文ハッシュ保存（パスワード scrypt、トークン・招待コード SHA-256）",
        "admin_back": "← マイポータルへ",
        "admin_refresh": "更新",
        "admin_inv_title": "使い捨て招待コード管理（未使用の最新10件のみ表示・使用済みは下のユーザー一覧に記録）",
        "admin_inv_more": "有効な未使用コードは合計 {total} 件です（最新 {shown} 件を表示中）。",
        "admin_inv_note_ph": "メモ（任意・例：友人A用）",
        "admin_inv_gen_btn": "+ 招待コードを発行",
        "admin_th_mask": "コードマスク",
        "admin_th_note": "メモ",
        "admin_th_status": "状態",
        "admin_th_created": "作成日時",
        "admin_th_ops": "操作",
        "admin_inv_empty": "未使用の招待コードはありません",
        "admin_inv_used": "使用済み ({user})",
        "admin_inv_invalid": "失効 ({reason})",
        "admin_inv_unused": "未使用",
        "admin_inv_dup_warn": " · 重複 {att}/{max_att}",
        "admin_inv_revoke": "削除",
        "admin_users_title": "ユーザー稼働統計（プライバシー保護：デバイス名は非表示）",
        "admin_users_note": "「トンネル通信量」は内蔵 WSS トンネル経由の転送量です。WebRTC P2P 直接接続は経由せず、TURN UDP 中継量は coturn ログで確認できます。",
        "admin_th_user": "ユーザー名",
        "admin_th_role": "権限",
        "admin_th_invite": "使用招待コード",
        "admin_th_dev": "オンライン / 台数",
        "admin_th_ip": "最終グローバル IP",
        "admin_th_dur": "累計オンライン時間",
        "admin_th_traffic": "累計トンネル通信量",
        "role_admin": "管理者",
        "role_user": "一般ユーザー",
        "st_disabled": "停止中",
        "st_normal": "正常",
        "act_enable": "有効化",
        "act_disable": "停止",
        "act_delete": "削除",
        "js_inv_gen_fail": "発行に失敗しました: HTTP ",
        "js_inv_once_hdr": "使い捨て招待コードを発行しました（サーバーはハッシュのみ保存・この平文は一度のみ表示）：",
        "js_inv_code_lbl": "招待コード: ",
        "js_copy_code": "コードをコピー",
        "js_copy_link": "登録リンクをコピー",
        "js_reload_list": "一覧を更新",
        "js_revoke_confirm": "この招待コードを無効化しますか？",
        "js_revoke_fail": "無効化に失敗しました: HTTP ",
        "js_user_del_confirm": "ユーザー {u} と紐づく全デバイスを削除しますか？",
        "js_user_act_confirm": "ユーザー {u} に対して {act} を実行しますか？",
        "js_op_fail": "操作に失敗しました: HTTP ",
        "err_pw_mismatch": "パスワードが一致しません。もう一度入力してください。",
        "cap_lbl": "認証コード",
        "cap_ph_cn": "計算結果（数字）を入力",
        "cap_ph_intl": "画像の5文字を入力（大小文字区別なし）",
        "cap_refresh": "クリックして更新",
        "err_captcha": "認証コードが正しくないか有効期限切れです。もう一度入力してください（重複回数は消費されません）。",
        "err_login_failed": "ユーザー名またはパスワードが正しくありません（またはアカウント停止中）。",
        "err_setup_already": "サーバーはすでに初期化済みです。",
        "err_admin_only": "管理者のみアクセス可能です",
        "err_node_offline": "このホスト PC は現在オフラインです（LumiNoxeClient.exe が起動しオンラインになっているか確認してください）。",
        "err_node_not_found": "ノードが見つかりません",
        "err_node_forbidden": "他のユーザーのデバイスにはアクセスできません",
        "err_invalid_json": "リクエスト形式が正しくありません",
        "err_inv_required": "招待コードを入力してください。",
        "err_user_fmt": "ユーザー名形式エラー：半角英数字で始まる 2〜24 文字（_・-可）にしてください（重複回数は消費されません）。",
        "err_pw_short": "パスワードは8文字以上で、大文字と小文字の両方を含める必要があります（重複回数は消費されません）。",
        "pw_str_label": "パスワード強度：",
        "pw_str_empty": "パスワードを入力",
        "pw_str_weak": "弱い（条件未達）",
        "pw_str_medium": "中（条件達成）",
        "pw_str_strong": "強い",
        "pw_str_very_strong": "非常に強い",
        "pw_rule_len": "8文字以上",
        "pw_rule_upper": "大文字 (A-Z)",
        "pw_rule_lower": "小文字 (a-z)",
        "pw_rule_match": "パスワード一致",
        "pw_rule_mismatch": "パスワード不一致",
        "err_inv_not_found": "招待コードが見つかりません。入力内容を確認してください。",
        "err_inv_used": "この招待コードはすでに使用済みです（1コード＝1アカウント）。",
        "err_inv_invalidated": "この招待コードは永久に失効しました（理由：{reason}）。管理者に新しいコードを依頼してください。",
        "err_inv_exhausted": "ユーザー名「{uname}」の重複が上限 {max_att}/{max_att} 回に達したため、この招待コードは永久に失効しました。",
        "err_inv_dup": "重複警告（{att}/{max_att} 回目）：ユーザー名「{uname}」は既に使用されています。別の名前に変更してください（残り {rem} 回）。",
        "msg_activate_ok": "招待コードを有効化しました！アカウント「{uname}」を作成し、専用接続トークンを発行しました。",
    },
}


def tr(lang: str, key: str, **kwargs: Any) -> str:
    table = T.get(lang) or T["en"]
    val = table.get(key) or T["en"].get(key) or key
    return val.format(**kwargs) if kwargs else val


LANG_SWITCHER_CSS = """
  .lang-wrap { position: relative; display: inline-block; }
  .lang-wrap.fixed-tr { position: fixed; top: 16px; right: 16px; z-index: 999; }
  .lang-box-btn {
    width: 34px; height: 34px; padding: 0; border-radius: 7px;
    border: 1.5px solid #4b6ea8; background: #142440; color: #e2eeff;
    font-size: 13px; font-weight: 700; letter-spacing: 0; cursor: pointer;
    display: inline-flex; align-items: center; justify-content: center;
    line-height: 1; transition: border-color .15s, background .15s;
  }
  .lang-box-btn:hover { border-color: #7cc0ff; background: #1b3158; color: #fff; }
  .lang-menu {
    display: none; position: absolute; right: 0; top: 40px; min-width: 146px;
    background: #101d35; border: 1px solid #2f4b7a; border-radius: 10px;
    padding: 5px; box-shadow: 0 12px 32px rgba(0,0,0,.5); z-index: 1000;
  }
  .lang-menu.open { display: block; }
  .lang-opt {
    width: 100%; border: 0; background: transparent; color: #dbeafe;
    padding: 7px 9px; border-radius: 7px; cursor: pointer; font-size: 13px;
    display: flex; align-items: center; gap: 8px; text-align: left;
  }
  .lang-opt:hover { background: #1c3157; color: #fff; }
  .lang-opt.active { background: rgba(37,99,235,.28); color: #93c5fd; font-weight: 600; }
  .lang-tag {
    width: 24px; height: 22px; border: 1px solid #47689e; border-radius: 5px;
    display: inline-flex; align-items: center; justify-content: center;
    font-size: 11px; font-weight: 700; flex-shrink: 0; background: #0c172b;
  }
"""

LANG_SWITCHER_JS = """
<script>
function toggleLangMenu(ev) {
  ev.stopPropagation();
  const m = document.getElementById('lpLangMenu');
  if (m) m.classList.toggle('open');
}
function setLpLang(code) {
  document.cookie = 'lp_lang=' + encodeURIComponent(code) + '; path=/; max-age=31536000; SameSite=Lax';
  const u = new URL(location.href);
  u.searchParams.delete('lang');
  location.href = u.toString();
}
document.addEventListener('click', () => {
  const m = document.getElementById('lpLangMenu');
  if (m) m.classList.remove('open');
});
</script>
"""


def render_lang_switcher(lang: str, fixed: bool = False) -> str:
    short_txt, _ = LANG_META.get(lang, ("EN", "English"))
    tip = tr(lang, "lang_tooltip")
    cls = "lang-wrap fixed-tr" if fixed else "lang-wrap"
    opts = []
    for code in SUPPORTED_LANGS:
        s, full = LANG_META[code]
        act = " active" if code == lang else ""
        opts.append(
            f'<button type="button" class="lang-opt{act}" data-lang="{code}" onclick="setLpLang(this.dataset.lang)">'
            f'<span class="lang-tag">{s}</span><span>{full}</span></button>'
        )
    return (
        f'<div class="{cls}">'
        f'<button type="button" class="lang-box-btn" title="{tip}" aria-label="{tip}" onclick="toggleLangMenu(event)">{short_txt}</button>'
        f'<div id="lpLangMenu" class="lang-menu">{"".join(opts)}</div>'
        f"</div>"
    )
