from __future__ import annotations

import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk
import webbrowser

from PIL import Image
import pystray

from . import __version__
from .config_store import ClientConfig, app_base_dir, config_file_path, evaluate_password_strength, load_config, save_config
from .i18n import LANG_META, SUPPORTED_LANGS, active_lang, tr
from .installer import auto_pair, check_bundled_packages, full_connect_and_deploy, resource_path
from .service_manager import (
    ManagedMoonlightWeb,
    ManagedSunshine,
    cleanup_client_caches,
    ensure_web_firewall_rule,
    get_service_statuses,
    get_sunshine_ports,
    install_system_boot_service,
    is_admin,
    is_hkcu_autostart_enabled,
    is_system_boot_service_enabled,
    is_system_daemon_alive,
    kill_other_client_instances,
    read_log_tail,
    register_autostart,
    relaunch_as_admin,
    request_system_daemon_reload,
    run_elevated_action,
    stop_system_boot_service_runtime,
    uninstall_system_boot_service,
    unregister_autostart,
)
from .tunnel import EmbeddedTunnelClient


class LumiNoxeClientApp(tk.Tk):
    def __init__(self, start_in_background: bool = False) -> None:
        super().__init__()
        self._busy = False
        self._adv_open = False
        self._quitting = False
        self._tray_notified = False
        self._cfg = load_config()
        self._lang = active_lang(self._cfg.language)
        self._vars: dict[str, tk.Variable] = {}
        self._lines: list[str] = []
        self._sun_mgr = ManagedSunshine()
        self._web_mgr = ManagedMoonlightWeb()
        self._tunnel: EmbeddedTunnelClient | None = None
        self._tray_icon: pystray.Icon | None = None
        self._hdr: tk.Frame | None = None
        self._nb: ttk.Notebook | None = None
        self._last_status: dict | None = None

        self.geometry("780x740")
        self.minsize(720, 650)
        self.configure(bg="#f3f5f9")
        try:
            ico = resource_path("assets/app.ico")
            if ico.exists():
                self.iconbitmap(default=str(ico))
        except Exception:
            pass

        self._configure_styles()
        self._build_all_ui(self._cfg, active_tab=0)
        self._log_startup()

        self.protocol("WM_DELETE_WINDOW", self._on_close_to_tray)
        self._start_tray()

        if start_in_background:
            self.withdraw()

        self.after(500, self._startup_housekeeping)
        self.after(400, self._schedule_poll)
        self.after(6 * 3600 * 1000, self._periodic_cache_cleanup)

    def _t(self, key: str, **kwargs) -> str:
        return tr(self._lang, key, **kwargs)

    def _configure_styles(self) -> None:
        s = ttk.Style(self)
        try:
            s.theme_use("vista")
        except Exception:
            pass
        self.option_add("*Font", ("Microsoft YaHei UI", 9))
        s.configure("TFrame", background="#f3f5f9")
        s.configure("Card.TLabelframe", background="#ffffff", relief="solid", borderwidth=1)
        s.configure("Card.TLabelframe.Label", background="#ffffff", foreground="#1e3a5f", font=("Microsoft YaHei UI", 10, "bold"))
        s.configure("Inner.TFrame", background="#ffffff")
        s.configure("Card.TLabel", background="#ffffff", foreground="#1f2937")
        s.configure("Hint.TLabel", background="#ffffff", foreground="#6b7280", font=("Microsoft YaHei UI", 8))
        s.configure("Card.TCheckbutton", background="#ffffff", foreground="#1f2937")
        s.map("Card.TCheckbutton", foreground=[("disabled", "#9ca3af")])
        s.configure("TNotebook.Tab", padding=(14, 6), font=("Microsoft YaHei UI", 9, "bold"))

    def _build_all_ui(self, cfg: ClientConfig, active_tab: int = 0) -> None:
        self.title(f"{self._t('app_name')} v{__version__}")
        if self._hdr is not None:
            self._hdr.destroy()
        if self._nb is not None:
            self._nb.destroy()
        self._vars = {}

        self._build_header()
        self._build_tabs()
        self._load_to_ui(cfg)
        if self._adv_open:
            self._adv_btn.configure(text=self._t("adv_open"))
            self._adv_card.pack(fill="x", padx=12, pady=(2, 12))
        self._refresh_assigned_banner()
        self._switch_log()
        if self._last_status:
            self._apply_status(self._last_status)
        if self._nb is not None:
            try:
                self._nb.select(active_tab)
            except Exception:
                pass

    def _open_lang_menu(self) -> None:
        menu = tk.Menu(self, tearoff=0, bg="#142238", fg="#e2eeff", activebackground="#2563eb", activeforeground="#ffffff")
        for code in SUPPORTED_LANGS:
            short_txt, full_name = LANG_META[code]
            prefix = "✓ " if code == self._lang else "   "
            menu.add_command(
                label=f"{prefix}[{short_txt}]  {full_name}",
                command=lambda c=code: self._switch_language(c),
            )
        x = self._lang_btn.winfo_rootx()
        y = self._lang_btn.winfo_rooty() + self._lang_btn.winfo_height() + 2
        menu.tk_popup(x, y)

    def _switch_language(self, code: str) -> None:
        if code == self._lang:
            return
        cur_cfg = self._read_from_ui()
        cur_cfg.language = code
        self._cfg.language = code
        save_config(cur_cfg)
        self._lang = code

        active_tab = 0
        if self._nb is not None:
            try:
                active_tab = self._nb.index(self._nb.select())
            except Exception:
                active_tab = 0
        self._build_all_ui(cur_cfg, active_tab=active_tab)
        self._refresh_tray_menu()

    # -------------------- System Tray --------------------
    def _build_tray_menu(self) -> pystray.Menu:
        return pystray.Menu(
            pystray.MenuItem(self._t("tray_show"), lambda icon, item: self.after(0, self._show_window), default=True),
            pystray.MenuItem(self._t("tray_portal"), lambda icon, item: self.after(0, self._open_portal)),
            pystray.MenuItem(self._t("tray_restart_tun"), lambda icon, item: self.after(0, self._restart_tunnel_btn)),
            pystray.MenuItem(self._t("tray_clean_restart"), lambda icon, item: self.after(0, self._on_clean_and_restart_all)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(self._t("tray_quit"), lambda icon, item: self.after(0, self._quit_app)),
        )

    def _start_tray(self) -> None:
        try:
            ico_path = resource_path("assets/app.ico")
            img = Image.open(ico_path) if ico_path.exists() else Image.new("RGB", (64, 64), "#2563eb")
            self._tray_icon = pystray.Icon("LumiNoxeClient", img, self._t("app_name"), self._build_tray_menu())
            threading.Thread(target=self._tray_icon.run, name="lp-tray", daemon=True).start()
        except Exception as exc:
            self._log(f"[提示] 系统托盘初始化失败: {exc}")

    def _refresh_tray_menu(self) -> None:
        if self._tray_icon is not None:
            try:
                self._tray_icon.title = self._t("app_name")
                self._tray_icon.menu = self._build_tray_menu()
                self._tray_icon.update_menu()
            except Exception:
                pass

    def _show_window(self) -> None:
        self.deiconify()
        self.lift()
        self.focus_force()

    def _on_close_to_tray(self) -> None:
        if self._tray_icon is not None:
            self.withdraw()
            if not self._tray_notified:
                self._tray_notified = True
                try:
                    self._tray_icon.notify(self._t("tray_notify"), self._t("app_name"))
                except Exception:
                    pass
        else:
            self._quit_app()

    def _quit_app(self) -> None:
        if self._quitting:
            return
        cfg = self._read_from_ui()
        if is_system_daemon_alive(cfg):
            ans = messagebox.askyesnocancel(self._t("dlg_quit_sys_t"), self._t("dlg_quit_sys_m"))
            if ans is None:
                return
            if ans is False:
                # User chose to also stop the background SYSTEM service
                if is_admin():
                    stop_system_boot_service_runtime(cfg, lambda _m: None)
                else:
                    run_elevated_action("--stop-system-service", timeout=30)
            self._quitting = True
            try:
                if self._tunnel:
                    self._tunnel.stop()
            except Exception:
                pass
            try:
                if self._tray_icon:
                    self._tray_icon.stop()
            except Exception:
                pass
            self.destroy()
            return

        self._quitting = True
        try:
            if self._tunnel:
                self._tunnel.stop()
        except Exception:
            pass
        try:
            self._web_mgr.stop(cfg, lambda _m: None)
        except Exception:
            pass
        try:
            self._sun_mgr.stop(cfg, lambda _m: None)
        except Exception:
            pass
        try:
            if self._tray_icon:
                self._tray_icon.stop()
        except Exception:
            pass
        self.destroy()

    # -------------------- Header --------------------
    def _build_header(self) -> None:
        hdr = tk.Frame(self, bg="#142238", height=78)
        hdr.pack(fill="x", side="top")
        hdr.pack_propagate(False)
        self._hdr = hdr

        left = tk.Frame(hdr, bg="#142238")
        left.pack(side="left", padx=18, pady=12)
        tk.Label(left, text=self._t("app_name"), bg="#142238", fg="#ffffff", font=("Microsoft YaHei UI", 14, "bold")).pack(anchor="w")
        tk.Label(left, text=self._t("header_sub"), bg="#142238", fg="#9fb4d3", font=("Microsoft YaHei UI", 8)).pack(anchor="w")

        right = tk.Frame(hdr, bg="#142238")
        right.pack(side="right", padx=16, pady=10)

        top_row = tk.Frame(right, bg="#142238")
        top_row.pack(anchor="e")

        # Top-right square boxed text language selector ([简] / [繁] / [EN] / [日])
        short_lang, _ = LANG_META.get(self._lang, ("EN", "English"))
        lang_box = tk.Frame(top_row, bg="#4b6ea8", padx=1, pady=1)
        lang_box.pack(side="right", padx=(8, 0))
        self._lang_btn = tk.Button(
            lang_box,
            text=short_lang,
            command=self._open_lang_menu,
            bg="#1a2f52",
            fg="#ffffff",
            activebackground="#2563eb",
            activeforeground="#ffffff",
            relief="flat",
            width=3,
            pady=1,
            cursor="hand2",
            font=("Microsoft YaHei UI", 9, "bold"),
        )
        self._lang_btn.pack()

        if is_admin():
            tk.Label(top_row, text=self._t("perm_admin"), bg="#1b3c2d", fg="#6ee7b7", padx=8, pady=2, font=("Microsoft YaHei UI", 8, "bold")).pack(side="right")
        else:
            tk.Button(
                top_row, text=self._t("btn_elevate"), command=self._on_elevate,
                bg="#2563eb", fg="#fff", relief="flat", padx=8, pady=1, cursor="hand2", font=("Microsoft YaHei UI", 8),
            ).pack(side="right")
            tk.Label(top_row, text=self._t("perm_user"), bg="#422c17", fg="#fbbf24", padx=8, pady=2, font=("Microsoft YaHei UI", 8, "bold")).pack(side="right", padx=(0, 6))

        self._busy_lbl = tk.Label(top_row, text="", bg="#142238", fg="#93c5fd", font=("Microsoft YaHei UI", 8, "bold"))
        self._busy_lbl.pack(side="right", padx=(0, 8))

        pills = tk.Frame(right, bg="#142238")
        pills.pack(anchor="e", pady=(6, 0))
        self._p_sun = self._pill(pills, f"{self._t('pill_sun')}: ...")
        self._p_web = self._pill(pills, f"{self._t('pill_web')}: ...")
        self._p_tun = self._pill(pills, f"{self._t('pill_tun')}: {self._t('st_not_started')}")

    def _pill(self, parent: tk.Widget, text: str) -> tk.Label:
        l = tk.Label(parent, text=text, bg="#223554", fg="#cbd5e1", padx=7, pady=2, font=("Microsoft YaHei UI", 8))
        l.pack(side="left", padx=(5, 0))
        return l

    # -------------------- Tabs --------------------
    def _build_tabs(self) -> None:
        self._nb = ttk.Notebook(self)
        self._nb.pack(fill="both", expand=True, padx=12, pady=10)

        self._t_main = ttk.Frame(self._nb)
        self._t_svc = ttk.Frame(self._nb)
        self._t_log = ttk.Frame(self._nb)
        self._nb.add(self._t_main, text=self._t("tab_setup"))
        self._nb.add(self._t_svc, text=self._t("tab_svc"))
        self._nb.add(self._t_log, text=self._t("tab_log"))

        self._build_main_tab()
        self._build_service_tab()
        self._build_log_tab()

    # -------------------- Tab 1: Minimal Setup --------------------
    def _build_main_tab(self) -> None:
        bar = tk.Frame(self._t_main, bg="#e8edf5", height=54)
        bar.pack(fill="x", side="bottom")
        bar.pack_propagate(False)

        self._btn_go = tk.Button(
            bar, text=self._t("btn_go"), command=lambda: self._start_deploy(extract=True),
            bg="#2563eb", fg="#fff", activebackground="#1d4ed8", activeforeground="#fff",
            relief="flat", padx=18, pady=7, cursor="hand2", font=("Microsoft YaHei UI", 9, "bold"),
        )
        self._btn_go.pack(side="left", padx=(14, 8), pady=9)

        self._btn_upd = ttk.Button(bar, text=self._t("btn_upd"), command=lambda: self._start_deploy(extract=False))
        self._btn_upd.pack(side="left", padx=4, pady=9)

        ttk.Button(bar, text=self._t("btn_save"), command=self._on_save).pack(side="left", padx=4, pady=9)
        ttk.Button(bar, text="🩺 网络穿透诊断", command=self._open_net_diag_dialog).pack(side="left", padx=4, pady=9)
        ttk.Button(bar, text=self._t("btn_quit"), command=self._quit_app).pack(side="right", padx=(4, 12), pady=9)
        tk.Label(bar, text=self._t("lbl_cfg_file", name=config_file_path().name), bg="#e8edf5", fg="#475569", font=("Microsoft YaHei UI", 8)).pack(side="right", padx=6)

        canvas = tk.Canvas(self._t_main, bg="#f3f5f9", highlightthickness=0)
        vsb = ttk.Scrollbar(self._t_main, orient="vertical", command=canvas.yview)
        body = ttk.Frame(canvas)
        body.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        wid = canvas.create_window((0, 0), window=body, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(wid, width=e.width))
        canvas.configure(yscrollcommand=vsb.set)
        canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))
        canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        c1 = self._card(body, self._t("card_server"))
        self._field(c1, 0, self._t("lbl_server_url"), "server_url", self._t("hint_server_url"))
        self._field(c1, 1, self._t("lbl_token"), "join_token", self._t("hint_token"), is_pw=True)
        self._field(c1, 2, self._t("lbl_disp"), "display_name", self._t("hint_disp"))

        sun_stream, sun_web = get_sunshine_ports(self._cfg)
        c2 = self._card(body, self._t("card_creds"))
        self._field_pair(c2, 0, self._t("lbl_sun_user"), "sunshine_user", self._t("lbl_sun_pass"), "sunshine_pass", self._t("hint_sun", sun_web=sun_web))
        self._build_pw_strength_row(c2, row=3)

        # Prominent Startup & SYSTEM Lock-Screen Control card directly on Home Page
        c3 = self._card(body, self._t("card_boot"))
        boot_box = ttk.Frame(c3, style="Inner.TFrame")
        boot_box.grid(row=0, column=0, columnspan=2, sticky="ew", padx=12, pady=(6, 8))
        boot_box.columnconfigure(0, weight=1)

        r_auto = ttk.Frame(boot_box, style="Inner.TFrame")
        r_auto.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        v_auto = tk.BooleanVar()
        self._vars["register_autostart"] = v_auto
        ttk.Checkbutton(
            r_auto,
            text=self._t("chk_autostart"),
            variable=v_auto,
            command=self._on_toggle_autostart,
            style="Card.TCheckbutton",
        ).pack(side="left", anchor="w")

        r_sys = ttk.Frame(boot_box, style="Inner.TFrame")
        r_sys.grid(row=1, column=0, sticky="ew", pady=(0, 3))
        v_sys = tk.BooleanVar()
        self._vars["system_boot_service"] = v_sys
        self._chk_sys_btn = ttk.Checkbutton(
            r_sys,
            text=self._t("chk_sys_boot"),
            variable=v_sys,
            command=self._on_toggle_system_boot,
            style="Card.TCheckbutton",
            state=("normal" if is_admin() else "disabled"),
        )
        self._chk_sys_btn.pack(side="left", anchor="w")
        self._sys_badge = tk.Label(
            r_sys,
            text=self._t("sys_badge_off"),
            bg="#e5e7eb",
            fg="#475569",
            padx=8,
            pady=1,
            font=("Microsoft YaHei UI", 8, "bold"),
        )
        self._sys_badge.pack(side="right", padx=(8, 0))

        ttk.Label(
            boot_box,
            text=self._t("hint_sys_boot"),
            style="Hint.TLabel",
            wraplength=660,
            justify="left",
        ).grid(row=2, column=0, sticky="w", padx=(22, 0), pady=(0, 2))

        self._banner_frame = tk.Frame(body, bg="#eef6ff", highlightbackground="#bfdbfe", highlightthickness=1)
        self._banner_frame.pack(fill="x", padx=12, pady=(6, 4))
        self._banner_lbl = tk.Label(self._banner_frame, text="", bg="#eef6ff", fg="#1e3a8a", justify="left", anchor="w", padx=12, pady=8, font=("Microsoft YaHei UI", 8))
        self._banner_lbl.pack(side="left", fill="x", expand=True)
        banner_btns = tk.Frame(self._banner_frame, bg="#eef6ff")
        banner_btns.pack(side="right", padx=10, pady=6)
        self._btn_open_remote = ttk.Button(banner_btns, text=self._t("btn_open_portal"), command=self._open_portal)
        self._btn_open_remote.pack(fill="x", pady=(0, 4))
        ttk.Button(banner_btns, text=self._t("btn_copy_sun"), command=self._copy_sunshine_url).pack(fill="x")

        adv_hdr = ttk.Frame(body)
        adv_hdr.pack(fill="x", padx=12, pady=(8, 2))
        self._adv_btn = ttk.Button(adv_hdr, text=self._t("adv_closed"), command=self._toggle_advanced)
        self._adv_btn.pack(side="left")

        self._adv_card = ttk.LabelFrame(body, text=self._t("adv_card"), style="Card.TLabelframe")
        self._adv_card.columnconfigure(1, weight=1)

        r_dir = ttk.Frame(self._adv_card, style="Inner.TFrame")
        r_dir.grid(row=0, column=0, columnspan=3, sticky="ew", padx=10, pady=(8, 4))
        ttk.Label(r_dir, text=self._t("lbl_install_dir"), style="Card.TLabel", width=16, anchor="e").pack(side="left", padx=(0, 6))
        v_dir = tk.StringVar()
        self._vars["install_dir"] = v_dir
        ttk.Entry(r_dir, textvariable=v_dir).pack(side="left", fill="x", expand=True, padx=(0, 6))
        ttk.Button(r_dir, text=self._t("btn_browse"), command=self._browse_dir).pack(side="left")

        r_port = ttk.Frame(self._adv_card, style="Inner.TFrame")
        r_port.grid(row=1, column=0, columnspan=3, sticky="ew", padx=10, pady=4)
        ttk.Label(r_port, text=self._t("lbl_web_port"), style="Card.TLabel", width=16, anchor="e").pack(side="left", padx=(0, 6))
        v_port = tk.StringVar()
        self._vars["web_port"] = v_port
        ttk.Entry(r_port, textvariable=v_port, width=12).pack(side="left")
        ttk.Label(r_port, text=self._t("hint_web_port"), style="Hint.TLabel").pack(side="left", padx=8)

        chks = ttk.Frame(self._adv_card, style="Inner.TFrame")
        chks.grid(row=2, column=0, columnspan=3, sticky="w", padx=14, pady=(4, 10))
        self._chk(chks, self._t("chk_noproxy"), "disable_system_proxy").pack(anchor="w", pady=2)
        self._chk(chks, self._t("chk_autopair"), "auto_pair").pack(anchor="w", pady=2)
        self._chk(chks, self._t("chk_suncreds"), "update_sunshine_creds").pack(anchor="w", pady=2)
        self._chk(chks, self._t("chk_resetmw"), "reset_mw_data").pack(anchor="w", pady=2)
        self._chk(chks, self._t("chk_tls"), "insecure_tls").pack(anchor="w", pady=2)

    def _card(self, parent: tk.Widget, title: str) -> ttk.LabelFrame:
        lf = ttk.LabelFrame(parent, text=f" {title} ", style="Card.TLabelframe")
        lf.pack(fill="x", padx=12, pady=(8, 4))
        lf.columnconfigure(1, weight=1)
        return lf

    def _field(self, parent: ttk.LabelFrame, row: int, label: str, key: str, hint: str, is_pw: bool = False) -> None:
        r = row * 2
        ttk.Label(parent, text=f"{label}:", style="Card.TLabel", width=21, anchor="e").grid(row=r, column=0, sticky="e", padx=(10, 6), pady=(7, 0))
        v = tk.StringVar()
        self._vars[key] = v
        box = ttk.Frame(parent, style="Inner.TFrame")
        box.grid(row=r, column=1, sticky="ew", padx=(0, 12), pady=(7, 0))
        e = ttk.Entry(box, textvariable=v, show="●" if is_pw else "")
        e.pack(side="left", fill="x", expand=True)
        if is_pw:
            sh = tk.BooleanVar(value=False)
            ttk.Button(box, text=self._t("btn_show"), width=3, command=lambda ent=e, fl=sh: (fl.set(not fl.get()), ent.configure(show="" if fl.get() else "●"))).pack(side="left", padx=(4, 0))
        ttk.Label(parent, text=hint, style="Hint.TLabel", wraplength=520, justify="left").grid(row=r + 1, column=1, sticky="w", padx=(0, 12), pady=(0, 4))

    def _field_pair(self, parent: ttk.LabelFrame, row: int, lbl1: str, k1: str, lbl2: str, k2: str, hint: str) -> None:
        r = row * 2 + 1
        wrap = ttk.Frame(parent, style="Inner.TFrame")
        wrap.grid(row=r, column=0, columnspan=2, sticky="ew", padx=10, pady=(7, 0))
        wrap.columnconfigure(1, weight=1)
        wrap.columnconfigure(3, weight=1)

        ttk.Label(wrap, text=f"{lbl1}:", style="Card.TLabel", width=18, anchor="e").grid(row=0, column=0, sticky="e", padx=(0, 6))
        v1 = tk.StringVar()
        self._vars[k1] = v1
        ttk.Entry(wrap, textvariable=v1).grid(row=0, column=1, sticky="ew", padx=(0, 12))

        ttk.Label(wrap, text=f"{lbl2}:", style="Card.TLabel", width=16, anchor="e").grid(row=0, column=2, sticky="e", padx=(0, 6))
        v2 = tk.StringVar()
        self._vars[k2] = v2
        pw_box = ttk.Frame(wrap, style="Inner.TFrame")
        pw_box.grid(row=0, column=3, sticky="ew")
        e2 = ttk.Entry(pw_box, textvariable=v2, show="●")
        e2.pack(side="left", fill="x", expand=True)
        sh = tk.BooleanVar(value=False)
        ttk.Button(pw_box, text=self._t("btn_show"), width=3, command=lambda ent=e2, fl=sh: (fl.set(not fl.get()), ent.configure(show="" if fl.get() else "●"))).pack(side="left", padx=(4, 0))

        ttk.Label(parent, text=hint, style="Hint.TLabel", wraplength=640, justify="left").grid(row=r + 1, column=0, columnspan=2, sticky="w", padx=12, pady=(2, 4))

    def _build_pw_strength_row(self, parent: ttk.LabelFrame, row: int) -> None:
        box = tk.Frame(parent, bg="#f8fafc", highlightbackground="#e2e8f0", highlightthickness=1, padx=10, pady=6)
        box.grid(row=row, column=0, columnspan=2, sticky="ew", padx=12, pady=(2, 6))

        top = tk.Frame(box, bg="#f8fafc")
        top.pack(fill="x")
        tk.Label(top, text=self._t("pw_str_label"), bg="#f8fafc", fg="#475569", font=("Microsoft YaHei UI", 8)).pack(side="left")
        self._pw_lvl_lbl = tk.Label(top, text=self._t("pw_str_empty"), bg="#f8fafc", fg="#64748b", font=("Microsoft YaHei UI", 8, "bold"))
        self._pw_lvl_lbl.pack(side="left")

        bars_wrap = tk.Frame(top, bg="#f8fafc")
        bars_wrap.pack(side="right")
        self._pw_bars: list[tk.Frame] = []
        for _ in range(4):
            seg = tk.Frame(bars_wrap, bg="#cbd5e1", width=34, height=6)
            seg.pack(side="left", padx=2)
            seg.pack_propagate(False)
            self._pw_bars.append(seg)

        rules = tk.Frame(box, bg="#f8fafc")
        rules.pack(fill="x", pady=(4, 0))
        self._pw_r_len = tk.Label(rules, text="", bg="#f8fafc", fg="#64748b", font=("Microsoft YaHei UI", 8))
        self._pw_r_len.pack(side="left", padx=(0, 12))
        self._pw_r_up = tk.Label(rules, text="", bg="#f8fafc", fg="#64748b", font=("Microsoft YaHei UI", 8))
        self._pw_r_up.pack(side="left", padx=(0, 12))
        self._pw_r_lo = tk.Label(rules, text="", bg="#f8fafc", fg="#64748b", font=("Microsoft YaHei UI", 8))
        self._pw_r_lo.pack(side="left")

        warn_box = tk.Frame(parent, bg="#fffbeb", highlightbackground="#fcd34d", highlightthickness=1, padx=10, pady=5)
        warn_box.grid(row=row + 1, column=0, columnspan=2, sticky="ew", padx=12, pady=(0, 8))
        tk.Label(
            warn_box,
            text=self._t("pw_sync_warn"),
            bg="#fffbeb",
            fg="#92400e",
            justify="left",
            anchor="w",
            wraplength=640,
            font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(fill="x")

        pw_var = self._vars.get("sunshine_pass")
        if pw_var is not None:
            pw_var.trace_add("write", lambda *_a: self._update_pw_strength_ui())
        self._update_pw_strength_ui()

    def _update_pw_strength_ui(self) -> None:
        if not hasattr(self, "_pw_lvl_lbl") or not self._pw_lvl_lbl.winfo_exists():
            return
        pw_var = self._vars.get("sunshine_pass")
        pw = pw_var.get() if pw_var is not None else ""
        _ok, score, lvl_key, has_len, has_up, has_lo = evaluate_password_strength(pw)
        colors = {0: "#64748b", 1: "#dc2626", 2: "#d97706", 3: "#16a34a", 4: "#059669"}
        c = colors.get(score, "#64748b")
        self._pw_lvl_lbl.configure(text=self._t(lvl_key), fg=c)
        for idx, bar in enumerate(self._pw_bars):
            bar.configure(bg=c if idx < score else "#e2e8f0")

        typed = len(pw) > 0

        def _set_rule(lbl: tk.Label, passed: bool, key: str) -> None:
            prefix = "✓ " if passed else "○ "
            fg = "#15803d" if passed else ("#dc2626" if typed else "#64748b")
            lbl.configure(text=prefix + self._t(key), fg=fg)

        _set_rule(self._pw_r_len, has_len, "pw_rule_len")
        _set_rule(self._pw_r_up, has_up, "pw_rule_upper")
        _set_rule(self._pw_r_lo, has_lo, "pw_rule_lower")

    def _chk(self, parent: tk.Widget, text: str, key: str) -> ttk.Checkbutton:
        v = tk.BooleanVar()
        self._vars[key] = v
        return ttk.Checkbutton(parent, text=text, variable=v, style="Card.TCheckbutton")

    def _toggle_advanced(self) -> None:
        self._adv_open = not self._adv_open
        if self._adv_open:
            self._adv_btn.configure(text=self._t("adv_open"))
            self._adv_card.pack(fill="x", padx=12, pady=(2, 12))
        else:
            self._adv_btn.configure(text=self._t("adv_closed"))
            self._adv_card.pack_forget()

    # -------------------- Tab 2: Services & Tunnel --------------------
    def _build_service_tab(self) -> None:
        wrap = ttk.Frame(self._t_svc)
        wrap.pack(fill="both", expand=True, padx=12, pady=10)

        sc = ttk.LabelFrame(wrap, text=self._t("svc_card"), style="Card.TLabelframe")
        sc.pack(fill="x", pady=(0, 10))
        self._svc_lbls: dict[str, tk.Label] = {}
        rows = [
            (self._t("svc_sun"), "sunshine",
             lambda: self._run_bg("Start Sunshine", lambda: self._sun_mgr.start(self._read_from_ui(), self._log)),
             lambda: self._run_bg("Stop Sunshine", lambda: self._sun_mgr.stop(self._read_from_ui(), self._log)),
             lambda: self._run_bg("Restart Sunshine", lambda: self._sun_mgr.restart(self._read_from_ui(), self._log))),
            (self._t("svc_web"), "web",
             lambda: self._run_bg("Start moonlight-web", lambda: self._web_mgr.start(self._read_from_ui(), self._log)),
             lambda: self._run_bg("Stop moonlight-web", lambda: self._web_mgr.stop(self._read_from_ui(), self._log)),
             lambda: self._run_bg("Restart moonlight-web", lambda: (self._web_mgr.stop(self._read_from_ui(), self._log), self._web_mgr.start(self._read_from_ui(), self._log)))),
            (self._t("svc_tun"), "tunnel",
             self._start_tunnel_btn,
             self._stop_tunnel_btn,
             self._restart_tunnel_btn),
        ]
        for title, key, fs, fstop, fr in rows:
            r = ttk.Frame(sc, style="Inner.TFrame")
            r.pack(fill="x", padx=12, pady=7)
            ttk.Label(r, text=title, style="Card.TLabel", width=28).pack(side="left")
            st = tk.Label(r, text=self._t("st_checking"), bg="#e5e7eb", fg="#374151", width=28, padx=6, pady=2)
            st.pack(side="left", padx=8)
            self._svc_lbls[key] = st
            ttk.Button(r, text=self._t("btn_start"), width=7, command=fs).pack(side="left", padx=3)
            ttk.Button(r, text=self._t("btn_stop"), width=7, command=fstop).pack(side="left", padx=3)
            ttk.Button(r, text=self._t("btn_restart"), width=7, command=fr).pack(side="left", padx=3)

        sun_stream, sun_web = get_sunshine_ports(self._cfg)
        sun_bar = tk.Frame(sc, bg="#f8fafc", highlightbackground="#dbeafe", highlightthickness=1)
        sun_bar.pack(fill="x", padx=12, pady=(2, 10))
        self._sun_port_lbl = tk.Label(
            sun_bar,
            text=self._t("sun_port_line", sun_web=sun_web, sun_stream=sun_stream),
            bg="#f8fafc",
            fg="#1e3a5f",
            anchor="w",
            padx=10,
            pady=6,
            font=("Consolas", 9),
        )
        self._sun_port_lbl.pack(side="left", fill="x", expand=True)
        ttk.Button(sun_bar, text=self._t("btn_copy_sun"), command=self._copy_sunshine_url).pack(side="right", padx=8, pady=4)

        qa = ttk.LabelFrame(wrap, text=self._t("qa_card"), style="Card.TLabelframe")
        qa.pack(fill="x")
        qr = ttk.Frame(qa, style="Inner.TFrame")
        qr.pack(fill="x", padx=12, pady=12)
        ttk.Button(qr, text=self._t("btn_pair"), command=self._on_pair).pack(side="left", padx=(0, 8))
        ttk.Button(qr, text=self._t("btn_local_web"), command=lambda: webbrowser.open(self._read_from_ui().local_web_url())).pack(side="left", padx=4)
        ttk.Button(qr, text=self._t("btn_sun_ui"), command=lambda: webbrowser.open(f"https://localhost:{get_sunshine_ports(self._read_from_ui())[1]}")).pack(side="left", padx=4)
        ttk.Button(qr, text=self._t("btn_clean_restart"), command=self._on_clean_and_restart_all).pack(side="left", padx=4)
        ttk.Button(qr, text=self._t("btn_rm_autostart"), command=lambda: unregister_autostart(self._log)).pack(side="right")

    # -------------------- Tab 3: Logs --------------------
    def _build_log_tab(self) -> None:
        top = ttk.Frame(self._t_log)
        top.pack(fill="x", padx=12, pady=(8, 4))
        self._log_src = tk.StringVar(value="app")
        ttk.Radiobutton(top, text=self._t("log_app"), variable=self._log_src, value="app", command=self._switch_log).pack(side="left", padx=(0, 12))
        ttk.Radiobutton(top, text=self._t("log_sun"), variable=self._log_src, value="sun", command=self._switch_log).pack(side="left", padx=(0, 12))
        ttk.Radiobutton(top, text=self._t("log_web"), variable=self._log_src, value="web", command=self._switch_log).pack(side="left", padx=(0, 12))
        ttk.Radiobutton(top, text=self._t("log_sys"), variable=self._log_src, value="sys", command=self._switch_log).pack(side="left", padx=(0, 12))
        ttk.Button(top, text=self._t("btn_clear"), command=self._clear_log).pack(side="right", padx=(6, 0))
        ttk.Button(top, text=self._t("btn_copy"), command=self._copy_log).pack(side="right", padx=(6, 0))
        ttk.Button(top, text=self._t("btn_refresh"), command=self._switch_log).pack(side="right")

        self._log_box = scrolledtext.ScrolledText(self._t_log, font=("Consolas", 9), bg="#0b1220", fg="#e5edf7", relief="flat")
        self._log_box.pack(fill="both", expand=True, padx=12, pady=(4, 10))

    # -------------------- Tunnel Lifecycle --------------------
    def _start_tunnel_with_cfg(self, cfg: ClientConfig) -> None:
        if self._tunnel:
            self._tunnel.stop()
        _, sun_web_port = get_sunshine_ports(cfg)
        self._tunnel = EmbeddedTunnelClient(
            server_url=cfg.normalized_server_url(),
            join_token=cfg.join_token.strip(),
            client_id=cfg.client_id,
            display_name=cfg.display_name.strip(),
            local_port=int(cfg.web_port),
            local_sunshine_port=int(sun_web_port),
            sunshine_user=cfg.sunshine_user.strip(),
            sunshine_pass=cfg.sunshine_pass,
            insecure_tls=cfg.insecure_tls,
            disable_system_proxy=cfg.disable_system_proxy,
            node_id=cfg.assigned.node_id,
            log=self._log,
            on_status=lambda ok, detail: self.after(0, self._on_tunnel_status, ok, detail),
        )
        self._tunnel.start()

    def _on_tunnel_status(self, ok: bool, detail: str) -> None:
        if self._quitting:
            return
        self._p_tun.configure(
            text=f"{self._t('pill_tun')}: {self._t('st_online' if ok else 'st_offline')}",
            bg="#164e36" if ok else "#3b232a",
            fg="#86efac" if ok else "#fca5a5",
        )
        self._svc_lbls["tunnel"].configure(text=detail, bg="#dcfce7" if ok else "#fee2e2", fg="#166534" if ok else "#991b1b")

    def _start_tunnel_btn(self) -> None:
        cfg = self._read_from_ui()
        if not cfg.normalized_server_url() or not cfg.join_token:
            messagebox.showwarning(self._t("dlg_missing_t"), self._t("dlg_missing_m"))
            return
        self._start_tunnel_with_cfg(cfg)

    def _stop_tunnel_btn(self) -> None:
        if self._tunnel:
            self._tunnel.stop()
            self._log("内置 WSS 隧道已停止。")

    def _restart_tunnel_btn(self) -> None:
        self._stop_tunnel_btn()
        self._start_tunnel_btn()

    def _update_sys_badge(self, enabled: bool, busy: bool = False) -> None:
        if hasattr(self, "_chk_sys_btn") and self._chk_sys_btn.winfo_exists():
            self._chk_sys_btn.configure(state=("disabled" if (busy or not is_admin()) else "normal"))
        if not hasattr(self, "_sys_badge") or not self._sys_badge.winfo_exists():
            return
        if busy:
            self._sys_badge.configure(text=self._t("sys_badge_busy"), bg="#dbeafe", fg="#1d4ed8")
        elif enabled:
            self._sys_badge.configure(text=self._t("sys_badge_on"), bg="#dcfce7", fg="#166534")
        else:
            self._sys_badge.configure(text=self._t("sys_badge_off"), bg="#e5e7eb", fg="#475569")

    def _on_toggle_autostart(self) -> None:
        want = bool(self._vars["register_autostart"].get())
        self._cfg = self._read_from_ui()
        self._cfg.register_autostart = want
        save_config(self._cfg)
        if want:
            register_autostart(self._log)
        else:
            unregister_autostart(self._log)

    def _on_toggle_system_boot(self) -> None:
        want = bool(self._vars["system_boot_service"].get())
        if self._busy:
            self._vars["system_boot_service"].set(not want)
            messagebox.showwarning(self._t("dlg_busy_t"), self._t("dlg_busy_m"))
            return
        cfg = self._read_from_ui()
        if want:
            svc_bin = cfg.sunshine_dir() / "tools" / "sunshinesvc.exe"
            if not svc_bin.exists():
                self._vars["system_boot_service"].set(False)
                messagebox.showwarning(self._t("dlg_sys_need_pkg_t"), self._t("dlg_sys_need_pkg_m"))
                return

        self._cfg = cfg
        save_config(cfg)
        self._update_sys_badge(want, busy=True)
        if hasattr(self, "_chk_sys_btn") and self._chk_sys_btn.winfo_exists():
            self._chk_sys_btn.configure(state="disabled")

        def _work():
            if want:
                # Stop user-owned tunnel & moonlight-web first so the SYSTEM service takes over cleanly
                if self._tunnel:
                    try:
                        self._tunnel.stop()
                    except Exception:
                        pass
                self._web_mgr.stop(cfg, self._log)
                self._sun_mgr.stop(cfg, lambda _m: None)

                if is_admin():
                    ok = install_system_boot_service(cfg, self._log)
                    err_code = ""
                else:
                    ok, out = run_elevated_action("--install-system-service", timeout=60)
                    err_code = out
                    if out and out not in ("UAC_CANCELED", "TIMEOUT"):
                        for ln in out.splitlines():
                            self._log(ln)
            else:
                if is_admin():
                    ok = uninstall_system_boot_service(cfg, self._log)
                    err_code = ""
                else:
                    ok, out = run_elevated_action("--uninstall-system-service", timeout=60)
                    err_code = out
                    if out and out not in ("UAC_CANCELED", "TIMEOUT"):
                        for ln in out.splitlines():
                            self._log(ln)
                # After turning off SYSTEM service, bring user-mode services back up if configured
                if ok and cfg.server_url and cfg.join_token:
                    self._sun_mgr.start(cfg, self._log)
                    if self._web_mgr.start(cfg, self._log):
                        self._start_tunnel_with_cfg(cfg)

            actual_on = is_system_boot_service_enabled()
            cfg.system_boot_service = actual_on
            self._cfg = cfg
            save_config(cfg)

            def _done():
                if hasattr(self, "_chk_sys_btn") and self._chk_sys_btn.winfo_exists():
                    self._chk_sys_btn.configure(state="normal")
                if "system_boot_service" in self._vars:
                    self._vars["system_boot_service"].set(actual_on)
                self._update_sys_badge(actual_on, busy=False)
                if err_code == "UAC_CANCELED":
                    messagebox.showinfo(self._t("dlg_sys_uac_cancel_t"), self._t("dlg_sys_uac_cancel_m"))
                elif ok and want:
                    messagebox.showinfo(self._t("dlg_sys_ok_on_t"), self._t("dlg_sys_ok_on_m"))
                elif ok and not want:
                    messagebox.showinfo(self._t("dlg_sys_ok_off_t"), self._t("dlg_sys_ok_off_m"))
                else:
                    messagebox.showwarning(self._t("dlg_sys_fail_t"), self._t("dlg_sys_fail_m"))

            if not self._quitting:
                self.after(0, _done)

        self._run_bg("SYSTEM Service", _work)

    def _startup_housekeeping(self) -> None:
        """Fast launch: kill duplicate GUI clients (<5ms), self-clean caches, cooperate with SYSTEM boot daemon if running."""
        cfg = self._cfg

        def _work():
            kill_other_client_instances(self._log, cfg=cfg)
            cleanup_client_caches(cfg, self._log)
            ensure_web_firewall_rule(cfg, self._log, prompt_uac=True)

            # Sync real OS state into the Home Page checkboxes
            sys_enabled = is_system_boot_service_enabled()
            hkcu_enabled = is_hkcu_autostart_enabled()
            if cfg.system_boot_service != sys_enabled:
                cfg.system_boot_service = sys_enabled
                save_config(cfg)
            if not self._quitting:
                def _sync_chk():
                    if "system_boot_service" in self._vars:
                        self._vars["system_boot_service"].set(sys_enabled)
                    if "register_autostart" in self._vars and hkcu_enabled:
                        self._vars["register_autostart"].set(True)
                    self._update_sys_badge(sys_enabled, busy=False)
                self.after(0, _sync_chk)

            if is_system_daemon_alive(cfg):
                self._log("[SYSTEM 服务模式] 检测到后台 SYSTEM 开机服务正在运行（支持锁屏/重启免登录与 UAC 远控），当前界面已自动接管状态监控。")
                return

            if cfg.server_url and cfg.join_token:
                self._log("[快速自启] 正在并行拉起 moonlight-web、内置隧道与便携版 Sunshine...")
                full_connect_and_deploy(
                    cfg,
                    self._sun_mgr,
                    self._web_mgr,
                    self._start_tunnel_with_cfg,
                    self._log,
                    extract=False,
                )

        self._run_bg(self._t("busy_clean_restart"), _work)

    def _periodic_cache_cleanup(self) -> None:
        if self._quitting:
            return
        cfg = self._cfg
        threading.Thread(target=lambda: cleanup_client_caches(cfg, self._log), daemon=True).start()
        self.after(6 * 3600 * 1000, self._periodic_cache_cleanup)

    def _on_clean_and_restart_all(self) -> None:
        cfg = self._read_from_ui()
        self._nb.select(self._t_log)

        def _work():
            self._log("=== 正在执行清理缓存并重启全部服务 ===")
            if is_system_daemon_alive(cfg):
                cleanup_client_caches(cfg, self._log)
                request_system_daemon_reload(cfg)
                self._log("已向后台 SYSTEM 服务发送重载信号，隧道与 moonlight-web 将在 2 秒内完成重启。")
                return
            if self._tunnel:
                self._tunnel.stop()
            self._web_mgr.stop(cfg, self._log)
            self._sun_mgr.stop(cfg, self._log)
            kill_other_client_instances(self._log, cfg=cfg)
            cleanup_client_caches(cfg, self._log)
            if cfg.server_url and cfg.join_token:
                full_connect_and_deploy(
                    cfg,
                    self._sun_mgr,
                    self._web_mgr,
                    self._start_tunnel_with_cfg,
                    self._log,
                    extract=False,
                )
            else:
                self._log("缓存与旧进程已清理完毕（尚未填写服务端地址与接入密钥，请在一键接入页填写后启动）。")

        self._run_bg(self._t("busy_clean_restart"), _work)

    # -------------------- Helpers --------------------
    def _load_to_ui(self, cfg: ClientConfig) -> None:
        for k, val in {
            "server_url": cfg.server_url,
            "join_token": cfg.join_token,
            "display_name": cfg.display_name,
            "mw_user": cfg.mw_user,
            "mw_pass": cfg.mw_pass,
            "sunshine_user": cfg.sunshine_user,
            "sunshine_pass": cfg.sunshine_pass,
            "install_dir": cfg.install_dir,
            "web_port": str(cfg.web_port),
            "register_autostart": cfg.register_autostart,
            "system_boot_service": cfg.system_boot_service,
            "disable_system_proxy": cfg.disable_system_proxy,
            "auto_pair": cfg.auto_pair,
            "update_sunshine_creds": cfg.update_sunshine_creds,
            "reset_mw_data": cfg.reset_mw_data,
            "insecure_tls": cfg.insecure_tls,
        }.items():
            if k in self._vars:
                self._vars[k].set(val)

    def _read_from_ui(self) -> ClientConfig:
        try:
            wp = int(str(self._vars["web_port"].get()).strip())
        except Exception:
            wp = 8090
        return ClientConfig(
            client_id=self._cfg.client_id,
            server_url=str(self._vars["server_url"].get()).strip(),
            join_token=str(self._vars["join_token"].get()).strip(),
            display_name=str(self._vars["display_name"].get()).strip(),
            mw_user=self._cfg.mw_user,
            mw_pass=self._cfg.mw_pass,
            sunshine_user=str(self._vars["sunshine_user"].get()).strip(),
            sunshine_pass=str(self._vars["sunshine_pass"].get()),
            install_dir=str(self._vars["install_dir"].get()).strip() or str(app_base_dir()),
            web_port=wp,
            register_autostart=bool(self._vars["register_autostart"].get()),
            system_boot_service=bool(self._vars.get("system_boot_service").get()) if "system_boot_service" in self._vars else self._cfg.system_boot_service,
            disable_system_proxy=bool(self._vars["disable_system_proxy"].get()),
            auto_pair=bool(self._vars["auto_pair"].get()),
            update_sunshine_creds=bool(self._vars["update_sunshine_creds"].get()),
            reset_mw_data=bool(self._vars["reset_mw_data"].get()),
            insecure_tls=bool(self._vars["insecure_tls"].get()),
            language=self._lang,
            assigned=self._cfg.assigned,
        )

    def _refresh_assigned_banner(self) -> None:
        b = self._cfg.assigned
        sun_stream, sun_web = get_sunshine_ports(self._cfg)
        if b.node_id:
            self._banner_lbl.configure(
                text=self._t(
                    "banner_connected",
                    nid=b.node_id,
                    port=self._cfg.web_port,
                    url=self._cfg.remote_web_url() or "-",
                    sun_web=sun_web,
                    sun_stream=sun_stream,
                )
            )
            self._btn_open_remote.configure(state="normal")
        else:
            self._banner_lbl.configure(
                text=self._t("banner_disconnected", sun_web=sun_web, sun_stream=sun_stream)
            )
            self._btn_open_remote.configure(state="disabled")

    def _copy_sunshine_url(self) -> None:
        _, sun_web = get_sunshine_ports(self._read_from_ui())
        url = f"https://localhost:{sun_web}"
        self.clipboard_clear()
        self.clipboard_append(url)
        messagebox.showinfo(self._t("dlg_copied_t"), self._t("sun_copied_m", url=url))

    def _log(self, msg: str) -> None:
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        self._lines.append(line)
        if not self._quitting:
            self.after(0, lambda: (self._log_box.insert("end", line + "\n"), self._log_box.see("end")) if self._log_src.get() == "app" else None)

    def _switch_log(self) -> None:
        src = self._log_src.get()
        cfg = self._read_from_ui()
        self._log_box.delete("1.0", "end")
        if src == "app":
            self._log_box.insert("1.0", "\n".join(self._lines) + ("\n" if self._lines else ""))
        elif src == "sun":
            sun_log = cfg.sunshine_dir() / "config" / "sunshine.log"
            if not sun_log.exists():
                sun_log = cfg.logs_dir() / "sunshine-stdout.log"
            self._log_box.insert("1.0", read_log_tail(sun_log))
        elif src == "sys":
            self._log_box.insert("1.0", read_log_tail(cfg.logs_dir() / "service-daemon.log"))
        else:
            self._log_box.insert("1.0", read_log_tail(cfg.logs_dir() / "web-server.log"))
        self._log_box.see("end")

    def _clear_log(self) -> None:
        self._lines.clear()
        if self._log_src.get() == "app":
            self._log_box.delete("1.0", "end")

    def _copy_log(self) -> None:
        self.clipboard_clear()
        self.clipboard_append(self._log_box.get("1.0", "end"))
        messagebox.showinfo(self._t("dlg_copied_t"), self._t("dlg_copied_m"))

    def _log_startup(self) -> None:
        pkgs = check_bundled_packages()
        ok = sum(1 for v, _ in pkgs.values() if v)
        self._log(f"{self._t('app_name')} v{__version__} ({self._lang})")
        self._log(f"Config: {config_file_path()}")
        self._log(f"Bundled packages: {ok}/{len(pkgs)} ready.")

    def _schedule_poll(self) -> None:
        if self._quitting:
            return
        cfg = self._read_from_ui()
        t_ok = bool(self._tunnel and self._tunnel.is_connected)
        t_det = self._tunnel.status_detail if self._tunnel else self._t("st_not_started")
        threading.Thread(target=self._poll, args=(cfg, t_ok, t_det), daemon=True).start()

    def _poll(self, cfg: ClientConfig, t_ok: bool, t_det: str) -> None:
        try:
            st = get_service_statuses(cfg, t_ok, t_det)
            if not self._quitting:
                self.after(0, self._apply_status, st)
        except Exception:
            pass
        if not self._quitting:
            self.after(4000, self._schedule_poll)

    def _apply_status(self, st: dict) -> None:
        if self._quitting:
            return
        self._last_status = st

        def _u(p: tk.Label, s: tk.Label, name: str, ok: bool, detail: str):
            p.configure(
                text=f"{name}: {self._t('st_online' if ok else 'st_offline')}",
                bg="#164e36" if ok else "#3b232a",
                fg="#86efac" if ok else "#fca5a5",
            )
            s.configure(text=detail, bg="#dcfce7" if ok else "#fee2e2", fg="#166534" if ok else "#991b1b")

        _u(self._p_sun, self._svc_lbls["sunshine"], self._t("pill_sun"), st["sunshine_running"], st["sunshine_detail"])
        _u(self._p_web, self._svc_lbls["web"], self._t("pill_web"), st["web_running"], st["web_detail"])
        _u(self._p_tun, self._svc_lbls["tunnel"], self._t("pill_tun"), st["tunnel_running"], st["tunnel_detail"])
        if not self._busy and "system_boot_enabled" in st:
            self._update_sys_badge(bool(st["system_boot_enabled"]), busy=False)
        if hasattr(self, "_sun_port_lbl"):
            self._sun_port_lbl.configure(
                text=self._t(
                    "sun_port_line",
                    sun_web=st.get("sunshine_web_port", 47990),
                    sun_stream=st.get("sunshine_stream_port", 47989),
                )
            )

    def _run_bg(self, desc: str, fn) -> None:
        if self._busy:
            messagebox.showwarning(self._t("dlg_busy_t"), self._t("dlg_busy_m"))
            return
        self._busy = True
        self._btn_go.configure(state="disabled")
        self._btn_upd.configure(state="disabled")
        self._busy_lbl.configure(text=f"⏳ {desc}...")

        def _w():
            try:
                fn()
            except Exception as exc:
                self._log(f"[Error] {exc}")
            finally:
                if not self._quitting:
                    self.after(0, self._end_bg)

        threading.Thread(target=_w, daemon=True).start()

    def _end_bg(self) -> None:
        self._busy = False
        self._btn_go.configure(state="normal")
        self._btn_upd.configure(state="normal")
        self._busy_lbl.configure(text="")
        self._refresh_assigned_banner()

    def _on_elevate(self) -> None:
        self._cfg = self._read_from_ui()
        save_config(self._cfg)
        if relaunch_as_admin():
            self._quit_app()

    def _browse_dir(self) -> None:
        d = filedialog.askdirectory(initialdir=self._vars["install_dir"].get() or "C:\\")
        if d:
            self._vars["install_dir"].set(d)

    def _on_save(self) -> None:
        self._cfg = self._read_from_ui()
        p = save_config(self._cfg)
        self._log(f"Saved config -> {p}")
        messagebox.showinfo(self._t("dlg_saved_t"), self._t("dlg_saved_m", path=p))

    def _open_portal(self) -> None:
        u = self._read_from_ui().normalized_server_url()
        if u:
            webbrowser.open(u + "/")

    def _start_deploy(self, extract: bool) -> None:
        cfg = self._read_from_ui()
        err = cfg.validate()
        if err:
            messagebox.showerror(self._t("dlg_val_t"), err)
            return

        self._nb.select(self._t_log)
        self._log_src.set("app")
        self._switch_log()

        alerted = {"flag": False}

        def _on_alert(title: str, msg: str) -> None:
            alerted["flag"] = True
            if not self._quitting:
                self.after(0, lambda: messagebox.showwarning(title, msg))

        def _work():
            ok = full_connect_and_deploy(
                cfg,
                self._sun_mgr,
                self._web_mgr,
                self._start_tunnel_with_cfg,
                self._log,
                extract=extract,
                on_alert=_on_alert,
            )
            if ok:
                self._cfg = cfg
            if not self._quitting:
                if ok:
                    def _apply_success_ui():
                        self._vars["web_port"].set(str(cfg.web_port))
                        self._vars["join_token"].set(cfg.join_token)
                        self._vars["reset_mw_data"].set(False)
                        self._refresh_assigned_banner()
                        messagebox.showinfo(
                            self._t("dlg_ok_t"),
                            self._t("dlg_ok_m", nid=cfg.assigned.node_id, url=cfg.normalized_server_url()),
                        )

                    self.after(0, _apply_success_ui)
                elif not alerted["flag"]:
                    self.after(0, lambda: messagebox.showwarning(self._t("dlg_fail_t"), self._t("dlg_fail_m")))

        self._run_bg(self._t("busy_deploy" if extract else "busy_upd"), _work)

    def _on_pair(self) -> None:
        cfg = self._read_from_ui()
        self._nb.select(self._t_log)
        self._run_bg(self._t("busy_pair"), lambda: auto_pair(cfg, self._log, web_mgr=self._web_mgr))

    def _open_net_diag_dialog(self) -> None:
        """Windows Desktop NAT 0-7 Penetration Diagnostics Panel (clean-room fastp2p-inspired layout)."""
        from .net_traversal import probe_network_profile

        win = tk.Toplevel(self)
        win.title("LumiNoxe · 网络穿透诊断 (NAT 0~7)")
        win.geometry("460x470")
        win.resizable(False, False)
        win.configure(bg="#0f172a")
        win.transient(self)

        hdr = tk.Label(
            win,
            text="🩺 LumiNoxe · 网络穿透诊断",
            bg="#0f172a",
            fg="#e2e8f0",
            font=("Microsoft YaHei UI", 12, "bold"),
            anchor="w",
        )
        hdr.pack(fill="x", padx=16, pady=(14, 6))

        frame = tk.Frame(win, bg="#1e293b", bd=1, relief="solid")
        frame.pack(fill="both", expand=True, padx=16, pady=6)

        row_specs = [
            ("ipv4_addr_type", "IPv4 地址类型"),
            ("ipv6_status", "IPv6 公网地址"),
            ("nat_label", "UDP NAT 等级"),
            ("mapping_behavior", "UDP 映射行为"),
            ("filtering_behavior", "UDP 过滤行为"),
            ("port_alloc", "端口分配 / 步长"),
            ("upnp", "UPnP IGD"),
            ("natpmp", "NAT-PMP"),
            ("pcp", "PCP (RFC 6887)"),
            ("map_verify", "公网映射验证"),
            ("v6_verify", "IPv6 UDP/STUN 验证"),
            ("recommendation", "推荐连接方式"),
        ]
        val_vars: dict[str, tk.StringVar] = {}
        val_lbls: dict[str, tk.Label] = {}
        for idx, (k, label_txt) in enumerate(row_specs):
            row_f = tk.Frame(frame, bg="#1e293b")
            row_f.pack(fill="x", padx=12, pady=3)
            tk.Label(
                row_f,
                text=label_txt,
                bg="#1e293b",
                fg="#94a3b8",
                font=("Microsoft YaHei UI", 9),
                width=18,
                anchor="w",
            ).pack(side="left")
            v = tk.StringVar(value="检测中…")
            lbl = tk.Label(
                row_f,
                textvariable=v,
                bg="#1e293b",
                fg="#f8fafc",
                font=("Microsoft YaHei UI", 9, "bold"),
                anchor="e",
            )
            lbl.pack(side="right", fill="x", expand=True)
            val_vars[k] = v
            val_lbls[k] = lbl

        status_var = tk.StringVar(value="")
        tk.Label(win, textvariable=status_var, bg="#0f172a", fg="#7dd3fc", font=("Microsoft YaHei UI", 8.5)).pack(fill="x", padx=16, pady=(4, 2))

        btn_bar = tk.Frame(win, bg="#0f172a")
        btn_bar.pack(fill="x", padx=16, pady=(4, 12))

        def _render(prof: dict) -> None:
            if not win.winfo_exists():
                return
            addr_map = {"public": "公网 IPv4", "cgnat": "CGNAT (共享公网)", "private_double_nat": "双层 NAT", "private_nat": "私网 NAT", "unknown": "未知"}
            mb_map = {"direct_public": "无 NAT 直通", "endpoint_independent": "端点无关 (稳定)", "address_or_port_dependent": "目标相关 (变化)", "udp_blocked": "UDP 受阻", "unknown": "未知"}
            fb_map = {"endpoint_independent": "全放行 (EIF)", "address_dependent": "地址受限 (ADF)", "address_and_port_dependent": "端口受限 (APDF)", "blocked": "阻断", "unknown": "未知"}
            al_map = {"preserving": "保端口", "stable_mapped": "固定映射", "sequential": f"顺序步长 ({prof.get('port_stride', 0):+d})", "pba_block": f"PBA 端口块 (Δ{prof.get('port_stride', 0)})", "random": "随机端口", "multi_egress": "多出口 IP", "unknown": "--"}
            rec_map = {"prefer_ipv6": "IPv6 P2P 直连", "direct_ipv4": "公网 IPv4 直连", "port_mapped_ipv4": "映射端口 IPv4 直连", "standard_ice": "标准 ICE 直连", "helper_punch_or_ipv6": "同局域网协同暴力打洞 / IPv6", "turn_likely": "TURN / WSS 兜底"}
            pm = prof.get("port_mapping") if isinstance(prof.get("port_mapping"), dict) else {}
            proto = str(pm.get("protocol") or "none").lower()

            val_vars["ipv4_addr_type"].set(addr_map.get(str(prof.get("ipv4_addr_type") or "unknown"), "--") + (" (多出口)" if prof.get("multi_egress") else ""))
            val_vars["ipv6_status"].set("可用" if prof.get("has_ipv6") else "不可用")
            val_vars["nat_label"].set(str(prof.get("nat_label") or prof.get("nat_type") or "未知"))
            val_vars["mapping_behavior"].set(mb_map.get(str(prof.get("mapping_behavior") or "unknown"), "--"))
            val_vars["filtering_behavior"].set(fb_map.get(str(prof.get("filtering_behavior") or "unknown"), "未知"))
            val_vars["port_alloc"].set(al_map.get(str(prof.get("port_allocation") or "unknown"), "--"))
            val_vars["upnp"].set("支持 (已激活)" if (pm.get("upnp_supported") or proto == "upnp") else "不支持 / 未开启")
            val_vars["natpmp"].set("支持 (已激活)" if (pm.get("natpmp_supported") or proto == "nat-pmp") else "不支持")
            val_vars["pcp"].set("支持 (已激活)" if (pm.get("pcp_supported") or proto == "pcp") else "不支持")
            val_vars["map_verify"].set("成功" if pm.get("mapping_verified") else ("内网映射 (双层NAT)" if pm.get("active") else "未映射"))
            val_vars["v6_verify"].set("成功 (STUN 双向验证)" if prof.get("ipv6_stun_ok") else ("路由可达" if prof.get("ipv6_udp_ok") else "失败 / 无 IPv6"))
            val_vars["recommendation"].set(rec_map.get(str(prof.get("recommendation") or ""), "--"))

            val_lbls["ipv6_status"].configure(fg="#4ade80" if prof.get("has_ipv6") else "#f87171")
            val_lbls["map_verify"].configure(fg="#4ade80" if pm.get("mapping_verified") else "#fbbf24")
            val_lbls["v6_verify"].configure(fg="#4ade80" if prof.get("ipv6_udp_ok") else "#f87171")
            val_lbls["recommendation"].configure(fg="#38bdf8")

        def _reprobe() -> None:
            btn_re.configure(state="disabled")
            status_var.set("正在执行多 STUN NAT 0~7 行为检测与端口映射验证…")

            def _bg() -> None:
                try:
                    tun = getattr(self, "_tunnel", None)
                    pm_info = tun._port_mapper.map_ports() if (tun and getattr(tun, "_port_mapper", None)) else None
                    t_host = str((getattr(tun, "last_welcome", None) or {}).get("turn_host") or "")
                    t_port = int((getattr(tun, "last_welcome", None) or {}).get("turn_port") or 43478)
                    prof = probe_network_profile(t_host, t_port, pm_info)
                    if tun is not None:
                        tun.last_net_profile = prof
                    self.after(0, lambda p=prof: (_render(p), status_var.set("✅ 检测完成"), btn_re.configure(state="normal") if win.winfo_exists() else None))
                except Exception as exc:
                    self.after(0, lambda e=str(exc): (status_var.set(f"⚠ 检测失败: {e}"), btn_re.configure(state="normal") if win.winfo_exists() else None))

            threading.Thread(target=_bg, daemon=True).start()

        btn_re = ttk.Button(btn_bar, text="🔄 重新检测", command=_reprobe)
        btn_re.pack(side="left")
        ttk.Button(btn_bar, text="关闭", command=win.destroy).pack(side="right")

        tun_now = getattr(self, "_tunnel", None)
        cached = getattr(tun_now, "last_net_profile", None) if tun_now else None
        if isinstance(cached, dict) and cached.get("nat_label"):
            _render(cached)
            status_var.set("已展示最近一次 NetCheck 诊断结果，可点击「重新检测」刷新")
        else:
            _reprobe()


def launch_gui(start_in_background: bool = False) -> None:
    app = LumiNoxeClientApp(start_in_background=start_in_background)
    app.mainloop()
