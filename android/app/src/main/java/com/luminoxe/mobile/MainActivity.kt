package com.luminoxe.mobile

import com.luminoxe.mobile.direct.DirectSessionManager
import com.luminoxe.mobile.security.SecureVault
import com.luminoxe.mobile.ui.WarmPalette
import com.luminoxe.mobile.ui.WarmUiKit
import android.annotation.SuppressLint
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.pm.ActivityInfo
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.net.http.SslError
import android.os.Build
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.view.WindowManager
import android.webkit.CookieManager
import android.webkit.JavascriptInterface
import android.webkit.PermissionRequest
import android.webkit.SslErrorHandler
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import org.json.JSONObject
import java.util.Locale

class MainActivity : Activity() {

    companion object {
        private const val PREFS_NAME = "luminoxe_mobile_prefs"
        private const val KEY_URL = "server_url"
        private const val KEY_ORIENT_PREF = "orient_pref" // "auto" | "landscape" | "portrait"
        private const val KEY_APP_MODE = "app_mode"       // "hub" | "direct"
        private const val KEY_SCREEN_FILL_MODE = "screen_fill_mode" // "fill" | "cover" | "contain"
    }

    private lateinit var rootContainer: FrameLayout
    private lateinit var shell: LinearLayout
    private lateinit var webView: WebView
    private lateinit var gyroManager: ControllerGyroManager
    private lateinit var p2pHelper: MobileP2PHelper
    private lateinit var bottomTabBar: LinearLayout
    private lateinit var paintBottomTabs: (String) -> Unit
    private lateinit var settingsHandle: WarmUiKit.SettingsPageHandle
    private lateinit var streamBackPill: LinearLayout
    private var directSession: DirectSessionManager? = null
    private var appMode: String = BuildConfig.DEFAULT_APP_MODE
    private var inStreamReturnBtn: LinearLayout? = null
    private var currentTabKey = "overview"
    private var pendingPortalTab: String? = null
    private var customFullscreenView: View? = null
    private var customViewCallback: WebChromeClient.CustomViewCallback? = null
    private var streamLandscapeActive = false
    private var orientPref = "auto"
    private var screenFillMode = "fill"

    private fun normalizeScreenFillMode(raw: String?): String {
        return when ((raw ?: "").trim().lowercase(Locale.US)) {
            "cover" -> "cover"
            "contain" -> "contain"
            else -> "fill"
        }
    }

    private fun applyScreenFillModeToWeb(nextRaw: String) {
        val safe = normalizeScreenFillMode(nextRaw)
        screenFillMode = safe
        getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit().putString(KEY_SCREEN_FILL_MODE, safe).apply()
        val js = "try{localStorage.setItem('lp_screen_fill_mode_v1','$safe');" +
            "if(document.body&&/(^|\\/)stream\\.html$/i.test(location.pathname||'')){" +
            "document.body.classList.remove('lp-screen-fill-fill','lp-screen-fill-cover','lp-screen-fill-contain');" +
            "document.body.classList.add('lp-screen-fill-$safe');" +
            "}" +
            "window.dispatchEvent(new Event('resize'));}catch(e){}"
        runOnUiThread { webView.evaluateJavascript(js, null) }
    }

    private fun isDirectMode(): Boolean = BuildConfig.ENABLE_DIRECT && (!BuildConfig.ENABLE_HUB || appMode == "direct")

    private fun modeConfigOrNull(): WarmUiKit.ModeConfig? {
        if (!BuildConfig.ENABLE_HUB || !BuildConfig.ENABLE_DIRECT) return null
        return WarmUiKit.ModeConfig(
            getActiveMode = { appMode },
            onSelectMode = { next -> switchAppMode(next) }
        )
    }

    private fun getOrCreateDirect(): DirectSessionManager {
        directSession?.let { return it }
        return DirectSessionManager(
            activity = this,
            rootContainer = rootContainer,
            web = webView,
            hostHooks = DirectSessionManager.HostHooks(
                getOrientPref = { orientPref },
                setOrientPref = { next ->
                    orientPref = next
                    getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
                        .edit().putString(KEY_ORIENT_PREF, orientPref).apply()
                    applyOrientationPolicy()
                    applyImmersiveFullscreen()
                },
                getScreenFillMode = { screenFillMode },
                setScreenFillMode = { next -> applyScreenFillModeToWeb(next) },
                modeConfig = modeConfigOrNull(),
                gyroProvider = WarmUiKit.GyroProvider(
                    getStatusJson = { gyroManager.getStatusJson() },
                    onRescan = { gyroManager.start() }
                ),
                onPanelVisibility = { visible ->
                    if (isDirectMode()) {
                        streamBackPill.visibility = if (visible) View.GONE else View.VISIBLE
                        if (!visible) streamBackPill.bringToFront()
                    } else {
                        streamBackPill.visibility = View.GONE
                    }
                },
                onExitApp = {
                    directSession?.stop()
                    finish()
                }
            )
        ).also { directSession = it }
    }

    private fun isolateLoopbackWebSession() {
        runCatching {
            webView.stopLoading()
            webView.clearHistory()
            val cm = CookieManager.getInstance()
            for (origin in listOf("http://127.0.0.1", "http://localhost")) {
                val raw = cm.getCookie(origin) ?: continue
                raw.split(";").forEach { part ->
                    val name = part.substringBefore("=").trim()
                    if (name.isNotEmpty()) {
                        cm.setCookie(origin, "$name=; Path=/; Max-Age=0")
                    }
                }
            }
            cm.flush()
        }
    }

    private fun switchAppMode(nextRaw: String) {
        if (!BuildConfig.ENABLE_HUB || !BuildConfig.ENABLE_DIRECT) return
        val next = if (nextRaw == "direct") "direct" else "hub"
        if (next == appMode) return
        val stayTab = if (currentTabKey == "settings" || (directSession?.isPanelVisible() == true && next == "hub")) {
            "settings"
        } else {
            "overview"
        }
        isolateLoopbackWebSession()
        appMode = next
        SecureVault.putString(getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE), KEY_APP_MODE, appMode)
        applyActiveAppMode(initialTab = stayTab)
    }

    private fun applyActiveAppMode(initialTab: String = "overview") {
        setStreamLandscape(false)
        if (isDirectMode()) {
            p2pHelper.destroy()
            settingsHandle.rootView.visibility = View.GONE
            bottomTabBar.visibility = View.GONE
            streamBackPill.visibility = View.GONE
            webView.onPause()
            getOrCreateDirect().start(initialTab)
        } else {
            val wasDirect = directSession != null
            val dm = directSession
            dm?.stop()
            dm?.detachPanel()
            streamBackPill.visibility = View.GONE
            val savedUrl = getSavedUrl()
            bottomTabBar.visibility = View.VISIBLE
            webView.onResume()
            if (savedUrl.isBlank()) {
                switchTab("settings")
            } else {
                val curUrl = webView.url ?: ""
                if (curUrl.isBlank() || curUrl == "about:blank" || (wasDirect && dm?.allows(curUrl) == true)) {
                    webView.loadUrl(savedUrl)
                }
                switchTab(initialTab)
            }
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            window.attributes.layoutInDisplayCutoutMode =
                WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
        }

        val prefs = getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        orientPref = prefs.getString(KEY_ORIENT_PREF, "auto") ?: "auto"
        screenFillMode = normalizeScreenFillMode(prefs.getString(KEY_SCREEN_FILL_MODE, "fill"))
        appMode = if (!BuildConfig.ENABLE_HUB) {
            "direct"
        } else {
            val savedMode = SecureVault.getString(prefs, KEY_APP_MODE, BuildConfig.DEFAULT_APP_MODE)
            if (savedMode == "direct" && BuildConfig.ENABLE_DIRECT) "direct" else "hub"
        }

        rootContainer = FrameLayout(this).apply {
            setBackgroundColor(Color.BLACK)
        }
        shell = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
        }
        val contentSlot = FrameLayout(this).apply {
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                0,
                1f
            )
        }

        webView = WebView(this).apply {
            setBackgroundColor(WarmPalette.PAPER)
            layoutParams = FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
        }
        contentSlot.addView(webView)

        gyroManager = ControllerGyroManager(this) { gx, gy, gz, ax, ay, az, kind, srcTag, devName ->
            val js = buildString(256) {
                append("(function(a,b,c,d,e,f,k,s,n){")
                append("if(window.__LP_NATIVE_GYRO_PUSH__)window.__LP_NATIVE_GYRO_PUSH__(a,b,c,d,e,f,k,s,n);")
                append("var fr=document.getElementById('lp-stream-host-frame');")
                append("try{if(fr&&fr.contentWindow&&fr.contentWindow.__LP_NATIVE_GYRO_PUSH__)fr.contentWindow.__LP_NATIVE_GYRO_PUSH__(a,b,c,d,e,f,k,s,n);}catch(_){}")
                append("})(")
                append(String.format(Locale.US, "%.3f,%.3f,%.3f,%.3f,%.3f,%.3f,", gx, gy, gz, ax, ay, az))
                append(JSONObject.quote(kind)).append(',')
                append(JSONObject.quote(srcTag)).append(',')
                append(JSONObject.quote(devName))
                append(");")
            }
            runOnUiThread {
                if (!isFinishing && !isDestroyed) {
                    webView.evaluateJavascript(js, null)
                }
            }
        }

        p2pHelper = MobileP2PHelper { nid ->
            runOnUiThread {
                if (!isFinishing && !isDestroyed) {
                    val q = JSONObject.quote(nid)
                    val js = "(function(id){window.__LP_LOCAL_HELPER_NODE_ID__=id;var fr=document.getElementById('lp-stream-host-frame');try{if(fr&&fr.contentWindow)fr.contentWindow.__LP_LOCAL_HELPER_NODE_ID__=id;}catch(_){}})($q);"
                    webView.evaluateJavascript(js, null)
                    if (currentTabKey == "settings" && ::settingsHandle.isInitialized) {
                        settingsHandle.refresh()
                    }
                }
            }
        }

        settingsHandle = WarmUiKit.buildUnifiedSettingsPage(
            this,
            WarmUiKit.SettingsConfig(
                title = "设置与诊断",
                subtitle = "LumiNoxe Mobile · 控制端与本地诊断",
                modeConfig = modeConfigOrNull(),
                getOrientPref = { orientPref },
                onSetOrientPref = { next ->
                    orientPref = next
                    getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
                        .edit().putString(KEY_ORIENT_PREF, orientPref).apply()
                    applyOrientationPolicy()
                    applyImmersiveFullscreen()
                },
                getScreenFillMode = { screenFillMode },
                onSetScreenFillMode = { next -> applyScreenFillModeToWeb(next) },
                onReloadPage = {
                    switchTab("overview")
                    webView.reload()
                },
                urlConfig = WarmUiKit.UrlConfig(
                    getSavedUrl = { getSavedUrl() },
                    onSaveAndConnect = { raw ->
                        val url = normalizeUrl(raw)
                        if (url.isNotEmpty()) {
                            saveUrl(url)
                            pendingPortalTab = "overview"
                            switchTab("overview")
                            webView.loadUrl(url)
                            true
                        } else {
                            false
                        }
                    }
                ),
                buildExtraCards = { col ->
                    val backCard = WarmUiKit.sectionCard(this)
                    backCard.addView(TextView(this).apply {
                        text = "当前串流会话"
                        textSize = 14.5f
                        setTypeface(Typeface.DEFAULT, Typeface.BOLD)
                        setTextColor(WarmPalette.INK)
                        setPadding(0, 0, 0, dp(8))
                    })
                    backCard.addView(WarmUiKit.actionButton(
                        this, R.drawable.ic_screen, "返回串流画面", "回到正在游玩的串流界面", primary = true
                    ) {
                        settingsHandle.rootView.visibility = View.GONE
                    }.first)
                    backCard.addView(WarmUiKit.actionButton(
                        this, R.drawable.ic_pc_host, "回到控制大厅", "结束当前画面浏览并返回设备列表"
                    ) {
                        val u = getSavedUrl()
                        setStreamLandscape(false)
                        if (u.isNotEmpty()) webView.loadUrl(u)
                        switchTab("devices")
                    }.first)
                    backCard.visibility = View.GONE
                    inStreamReturnBtn = backCard
                    col.addView(backCard)

                    val webCard = WarmUiKit.sectionCard(this)
                    webCard.addView(TextView(this).apply {
                        text = "门户外观与账号"
                        textSize = 14.5f
                        setTypeface(Typeface.DEFAULT, Typeface.BOLD)
                        setTextColor(WarmPalette.INK)
                        setPadding(0, 0, 0, dp(8))
                    })
                    webCard.addView(WarmUiKit.actionButton(
                        this, R.drawable.ic_refresh, "切换明暗主题", "同步切换门户网页明亮 / 暗色模式"
                    ) {
                        webView.evaluateJavascript("window.__LP_PORTAL_ACTIONS__&&window.__LP_PORTAL_ACTIONS__.toggleTheme()", null)
                    }.first)
                    webCard.addView(WarmUiKit.actionButton(
                        this, R.drawable.ic_exit, "退出登录账号", "注销当前网页登录会话", danger = true
                    ) {
                        switchTab("overview")
                        webView.evaluateJavascript("window.__LP_PORTAL_ACTIONS__&&window.__LP_PORTAL_ACTIONS__.logout()", null)
                    }.first)
                    col.addView(webCard)
                    val refreshExtra: () -> Unit = {
                        inStreamReturnBtn?.visibility = if (streamLandscapeActive) View.VISIBLE else View.GONE
                    }
                    refreshExtra
                },
                p2pProvider = WarmUiKit.P2pProvider(
                    isConnected = { p2pHelper.connected },
                    getNatLabel = { p2pHelper.natLabel },
                    getStatusJson = { p2pHelper.getStatusJson() },
                    onReconnect = {
                        val curUrl = webView.url ?: getSavedUrl()
                        val ck = try { CookieManager.getInstance().getCookie(curUrl) ?: "" } catch (_: Throwable) { "" }
                        if (curUrl.isNotEmpty() && ck.contains("lp_portal_session=")) {
                            p2pHelper.connectOrUpdate(curUrl, ck)
                            Toast.makeText(this, "已触发穿透助手重连", Toast.LENGTH_SHORT).show()
                        } else {
                            Toast.makeText(this, "请先在网页端完成登录", Toast.LENGTH_SHORT).show()
                        }
                    }
                ),
                gyroProvider = WarmUiKit.GyroProvider(
                    getStatusJson = { gyroManager.getStatusJson() },
                    onRescan = { gyroManager.start() }
                ),
                onExitApp = { finish() }
            )
        )
        settingsHandle.rootView.visibility = View.GONE
        contentSlot.addView(settingsHandle.rootView)

        val (bar, painter) = WarmUiKit.buildBottomTabBar(
            this,
            listOf(
                WarmUiKit.TabSpec("overview", "概览", R.drawable.ic_sunshine_sun),
                WarmUiKit.TabSpec("devices", "设备", R.drawable.ic_screen),
                WarmUiKit.TabSpec("settings", "设置", R.drawable.ic_settings)
            ),
            initialKey = "overview",
            onSelect = { key -> switchTab(key) }
        )
        bottomTabBar = bar
        paintBottomTabs = painter

        // Discreet floating pill visible ONLY while streaming inside Direct mode to jump back to Direct 3-tab console
        streamBackPill = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            isClickable = true
            isFocusable = true
            visibility = View.GONE
            background = GradientDrawable().apply {
                cornerRadius = dp(99).toFloat()
                setColor(Color.argb(215, 255, 254, 250))
                setStroke(dp(1).coerceAtLeast(1), Color.argb(220, 229, 227, 219))
            }
            setPadding(dp(10), dp(6), dp(12), dp(6))
            elevation = dp(3).toFloat()
            addView(android.widget.ImageView(this@MainActivity).apply {
                setImageResource(R.drawable.ic_sunshine_sun)
                layoutParams = LinearLayout.LayoutParams(dp(15), dp(15)).apply { rightMargin = dp(5) }
            })
            addView(TextView(this@MainActivity).apply {
                text = "控制台"
                textSize = 11.5f
                setTypeface(Typeface.DEFAULT, Typeface.BOLD)
                setTextColor(WarmPalette.INK)
            })
            layoutParams = FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.TOP or Gravity.END
            ).apply {
                topMargin = dp(10)
                rightMargin = dp(10)
            }
            setOnClickListener { directSession?.show() }
        }

        shell.addView(contentSlot)
        shell.addView(bottomTabBar)
        rootContainer.addView(shell)
        rootContainer.addView(streamBackPill)
        setContentView(rootContainer)

        applyOrientationPolicy()
        applyImmersiveFullscreen()
        configureWebView()

        if (isDirectMode()) {
            applyActiveAppMode()
        } else {
            val savedUrl = getSavedUrl()
            if (savedUrl.isBlank()) {
                switchTab("settings")
            } else {
                switchTab("overview")
                webView.loadUrl(savedUrl)
            }
        }
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (directSession?.result(requestCode, resultCode, data) == true) return
        super.onActivityResult(requestCode, resultCode, data)
    }

    private fun switchTab(key: String) {
        currentTabKey = key
        paintBottomTabs(key)
        if (key == "settings") {
            settingsHandle.refresh()
            settingsHandle.rootView.visibility = View.VISIBLE
            settingsHandle.rootView.bringToFront()
        } else {
            settingsHandle.rootView.visibility = View.GONE
            val js = "window.__LP_SET_PORTAL_TAB__ && window.__LP_SET_PORTAL_TAB__(${JSONObject.quote(key)})"
            webView.evaluateJavascript(js) { res ->
                // If user navigated to /admin or a non-portal page and tapped 概览/设备, return to Portal root
                if (res != "true") {
                    val saved = getSavedUrl()
                    val cur = webView.url ?: ""
                    if (saved.isNotEmpty() && !cur.contains("/lp-auth/login") && !cur.contains("/setup")) {
                        pendingPortalTab = key
                        webView.loadUrl(saved)
                    }
                }
            }
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun configureWebView() {
        val ws = webView.settings
        ws.javaScriptEnabled = true
        ws.domStorageEnabled = true
        ws.databaseEnabled = true
        ws.mediaPlaybackRequiresUserGesture = false
        ws.mixedContentMode = WebSettings.MIXED_CONTENT_ALWAYS_ALLOW
        ws.allowFileAccess = false
        ws.useWideViewPort = true
        ws.loadWithOverviewMode = true
        ws.setSupportZoom(false)
        ws.builtInZoomControls = false
        ws.displayZoomControls = false

        CookieManager.getInstance().setAcceptCookie(true)
        CookieManager.getInstance().setAcceptThirdPartyCookies(webView, true)

        webView.addJavascriptInterface(AndroidJsBridge(), "LumiNoxeAndroid")

        webView.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                if (isDirectMode()) {
                    return !(directSession?.allows(request?.url.toString()) ?: false)
                }
                return false // Keep all Hub navigation inside Chromium WebView
            }

            override fun onPageFinished(view: WebView?, url: String?) {
                super.onPageFinished(view, url)
                injectOrientationAndFullscreenShim(view)
                if (!url.isNullOrEmpty()) {
                    val ck = try { CookieManager.getInstance().getCookie(url) ?: "" } catch (_: Throwable) { "" }
                    if (!isDirectMode() && ck.contains("lp_portal_session=")) {
                        p2pHelper.connectOrUpdate(url, ck)
                    }
                    val curHid = p2pHelper.helperNodeId
                    if (curHid.isNotEmpty()) {
                        val q = JSONObject.quote(curHid)
                        view?.evaluateJavascript("window.__LP_LOCAL_HELPER_NODE_ID__=$q;", null)
                    }
                }
                val u = (url ?: "").lowercase(Locale.US)
                if (u.contains("/stream") || u.contains("stream.html")) {
                    setStreamLandscape(true)
                } else {
                    setStreamLandscape(false)
                    if (!isDirectMode()) {
                        val tabToApply = pendingPortalTab ?: if (currentTabKey != "settings") currentTabKey else null
                        pendingPortalTab = null
                        if (tabToApply != null) {
                            view?.evaluateJavascript("window.__LP_SET_PORTAL_TAB__&&window.__LP_SET_PORTAL_TAB__(${JSONObject.quote(tabToApply)})", null)
                        }
                    }
                }
            }

            override fun doUpdateVisitedHistory(view: WebView?, url: String?, isReload: Boolean) {
                super.doUpdateVisitedHistory(view, url, isReload)
                val u = (url ?: "").lowercase(Locale.US)
                if (u.contains("/stream") || u.contains("stream.html")) {
                    setStreamLandscape(true)
                } else {
                    setStreamLandscape(false)
                    if (!isDirectMode()) {
                        val tabToApply = pendingPortalTab ?: if (currentTabKey != "settings") currentTabKey else null
                        pendingPortalTab = null
                        if (tabToApply != null) {
                            view?.evaluateJavascript("window.__LP_SET_PORTAL_TAB__&&window.__LP_SET_PORTAL_TAB__(${JSONObject.quote(tabToApply)})", null)
                        }
                    }
                }
            }

            @SuppressLint("WebViewClientOnReceivedSslError")
            override fun onReceivedSslError(view: WebView?, handler: SslErrorHandler?, error: SslError?) {
                val host = try {
                    Uri.parse(error?.url ?: "").host ?: ""
                } catch (_: Throwable) {
                    ""
                }
                if (isPrivateLanHost(host)) {
                    handler?.proceed()
                } else {
                    handler?.cancel()
                }
            }
        }

        webView.webChromeClient = object : WebChromeClient() {
            override fun onPermissionRequest(request: PermissionRequest?) {
                runOnUiThread {
                    try {
                        request?.grant(request.resources)
                    } catch (_: Throwable) {
                        request?.deny()
                    }
                }
            }

            override fun onShowCustomView(view: View?, callback: CustomViewCallback?) {
                if (view == null) return
                if (customFullscreenView != null) {
                    callback?.onCustomViewHidden()
                    return
                }
                customFullscreenView = view
                customViewCallback = callback
                rootContainer.addView(
                    view,
                    FrameLayout.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT,
                        ViewGroup.LayoutParams.MATCH_PARENT
                    )
                )
                setStreamLandscape(true)
                applyImmersiveFullscreen()
            }

            override fun onHideCustomView() {
                val v = customFullscreenView ?: return
                rootContainer.removeView(v)
                customFullscreenView = null
                customViewCallback?.onCustomViewHidden()
                customViewCallback = null
                setStreamLandscape(false)
                applyImmersiveFullscreen()
            }
        }
    }

    private fun injectOrientationAndFullscreenShim(view: WebView?) {
        if (view == null) return
        val shim = """
            (function(){
              function hookWin(w){
                if(!w || w.__LP_APK_ORIENT_HOOKED__) return;
                w.__LP_APK_ORIENT_HOOKED__ = true;
                var ab = null;
                try { ab = w.LumiNoxeAndroid || (w.parent && w.parent.LumiNoxeAndroid) || (w.top && w.top.LumiNoxeAndroid); } catch(_){}
                try {
                  var docV = w.document;
                  var headV = docV && (docV.head || docV.documentElement);
                  if (headV) {
                    var vm = docV.querySelector('meta[name="viewport"]');
                    if (!vm) {
                      vm = docV.createElement('meta');
                      vm.name = 'viewport';
                      vm.content = 'width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no, viewport-fit=cover';
                      headV.appendChild(vm);
                    } else {
                      var vc = String(vm.getAttribute('content') || '');
                      if (!/viewport-fit\s*=\s*cover/i.test(vc)) {
                        vm.setAttribute('content', vc ? (vc + ', viewport-fit=cover') : 'width=device-width, initial-scale=1.0, viewport-fit=cover');
                      }
                    }
                  }
                  if (ab && typeof ab.getScreenFillMode === 'function' && w.localStorage && !w.localStorage.getItem('lp_screen_fill_mode_v1')) {
                    w.localStorage.setItem('lp_screen_fill_mode_v1', String(ab.getScreenFillMode() || 'fill'));
                  }
                } catch(_){}
                if(!ab || typeof ab.setLandscape !== 'function') return;
                try {
                  if (w.screen && w.screen.orientation) {
                    var origLock = w.screen.orientation.lock ? w.screen.orientation.lock.bind(w.screen.orientation) : null;
                    w.screen.orientation.lock = function(o) {
                      var s = String(o || '').toLowerCase();
                      try {
                        if (s.indexOf('landscape') >= 0) ab.setLandscape(true);
                        else if (s.indexOf('portrait') >= 0) ab.setPortrait();
                        else ab.setLandscape(false);
                      } catch(_){}
                      if (origLock) {
                        try { return Promise.resolve(origLock(o)).catch(function(){}); } catch(_){}
                      }
                      return Promise.resolve();
                    };
                    var origUnlock = w.screen.orientation.unlock ? w.screen.orientation.unlock.bind(w.screen.orientation) : null;
                    w.screen.orientation.unlock = function() {
                      try { ab.setLandscape(false); } catch(_){}
                      if (origUnlock) { try { origUnlock(); } catch(_){} }
                    };
                  }
                } catch(_){}
                try {
                  var ep = w.Element && w.Element.prototype;
                  if (ep) {
                    var origRf = ep.requestFullscreen;
                    if (typeof origRf === 'function') {
                      ep.requestFullscreen = function() {
                        try { ab.setLandscape(true); } catch(_){}
                        try { return Promise.resolve(origRf.apply(this, arguments)).catch(function(){}); } catch(_){ return Promise.resolve(); }
                      };
                    }
                    var origWrf = ep.webkitRequestFullscreen;
                    if (typeof origWrf === 'function') {
                      ep.webkitRequestFullscreen = function() {
                        try { ab.setLandscape(true); } catch(_){}
                        try { return origWrf.apply(this, arguments); } catch(_){}
                      };
                    }
                  }
                  var origEx = w.document && w.document.exitFullscreen;
                  if (typeof origEx === 'function') {
                    w.document.exitFullscreen = function() {
                      try {
                        var hasFrame = !!(w.top && w.top.document && w.top.document.getElementById('lp-stream-host-frame'));
                        if (!hasFrame) ab.setLandscape(false);
                      } catch(_){}
                      try { return Promise.resolve(origEx.apply(this, arguments)).catch(function(){}); } catch(_){ return Promise.resolve(); }
                    };
                  }
                } catch(_){}
                try {
                  var doc = w.document;
                  var checkStream = function() {
                    var fr = doc.getElementById('lp-stream-host-frame');
                    var isStreamUrl = String(w.location && w.location.pathname || '').toLowerCase().indexOf('stream') >= 0;
                    if (fr) {
                      try { ab.setLandscape(true); } catch(_){}
                      if (!fr.__lpApkLoadBound) {
                        fr.__lpApkLoadBound = true;
                        fr.addEventListener('load', function(){
                          try { if (fr.contentWindow) hookWin(fr.contentWindow); } catch(_){}
                        });
                      }
                      try { if (fr.contentWindow) hookWin(fr.contentWindow); } catch(_){}
                    } else if (isStreamUrl) {
                      try { ab.setLandscape(true); } catch(_){}
                    } else if (w === w.top && !doc.fullscreenElement) {
                      try { ab.setLandscape(false); } catch(_){}
                    }
                  };
                  checkStream();
                  if (w === w.top && typeof w.MutationObserver === 'function' && doc.documentElement) {
                    var mo = new w.MutationObserver(checkStream);
                    mo.observe(doc.documentElement, { childList: true, subtree: true });
                  }
                } catch(_){}
              }
              hookWin(window);
            })();
        """.trimIndent()
        view.evaluateJavascript(shim, null)
    }

    private fun setStreamLandscape(active: Boolean) {
        streamLandscapeActive = active
        if (::bottomTabBar.isInitialized) {
            bottomTabBar.visibility = if (isDirectMode() || active || customFullscreenView != null) View.GONE else View.VISIBLE
        }
        if (::settingsHandle.isInitialized && active) {
            settingsHandle.rootView.visibility = View.GONE
        }
        applyOrientationPolicy()
        applyImmersiveFullscreen()
    }

    private fun applyOrientationPolicy() {
        val target = when {
            orientPref == "landscape" -> ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
            orientPref == "portrait" -> ActivityInfo.SCREEN_ORIENTATION_SENSOR_PORTRAIT
            streamLandscapeActive -> ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
            else -> ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
        }
        if (requestedOrientation != target) {
            requestedOrientation = target
        }
    }

    private inner class AndroidJsBridge {
        @JavascriptInterface
        fun getStatusJson(): String = gyroManager.getStatusJson()

        @JavascriptInterface
        fun startGamepadGyro() {
            runOnUiThread { gyroManager.start() }
        }

        @JavascriptInterface
        fun stopGamepadGyro() {
            runOnUiThread { gyroManager.stop() }
        }

        @JavascriptInterface
        fun setLandscape(landscape: Boolean) {
            runOnUiThread { setStreamLandscape(landscape) }
        }

        @JavascriptInterface
        fun setPortrait() {
            runOnUiThread {
                streamLandscapeActive = false
                if (orientPref == "auto") {
                    requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_SENSOR_PORTRAIT
                } else {
                    applyOrientationPolicy()
                }
            }
        }

        @JavascriptInterface
        fun getLocalHelperNodeId(): String = p2pHelper.helperNodeId

        @JavascriptInterface
        fun getP2PStatusJson(): String = p2pHelper.getStatusJson()

        @JavascriptInterface
        fun getScreenFillMode(): String = screenFillMode

        @JavascriptInterface
        fun setScreenFillMode(mode: String) {
            applyScreenFillModeToWeb(mode)
        }

        @JavascriptInterface
        fun openSettings() {
            runOnUiThread {
                if (isDirectMode()) {
                    directSession?.showTab("settings")
                } else {
                    switchTab("settings")
                }
            }
        }
    }

    private fun isPrivateLanHost(host: String): Boolean {
        val h = host.lowercase(Locale.US)
        if (h == "localhost" || h == "127.0.0.1" || h == "::1") return true
        if (h.startsWith("192.168.") || h.startsWith("10.")) return true
        if (h.startsWith("172.")) {
            val parts = h.split('.')
            val second = parts.getOrNull(1)?.toIntOrNull() ?: -1
            if (second in 16..31) return true
        }
        return false
    }

    private fun normalizeUrl(raw: String): String {
        val s = raw.trim()
        if (s.isEmpty()) return ""
        if (s.startsWith("http://", ignoreCase = true) || s.startsWith("https://", ignoreCase = true)) {
            return s
        }
        val firstHost = s.substringBefore('/').substringBefore(':')
        val scheme = if (isPrivateLanHost(firstHost)) "http://" else "https://"
        return scheme + s
    }

    private fun getSavedUrl(): String =
        SecureVault.getString(getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE), KEY_URL, "")

    private fun saveUrl(url: String) {
        SecureVault.putString(getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE), KEY_URL, url)
    }

    @Suppress("DEPRECATION")
    private fun applyImmersiveFullscreen() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            window.setDecorFitsSystemWindows(false)
            window.insetsController?.let { c ->
                c.hide(WindowInsets.Type.statusBars() or WindowInsets.Type.navigationBars())
                c.systemBarsBehavior = WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            }
        } else {
            window.decorView.systemUiVisibility = (
                View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                    or View.SYSTEM_UI_FLAG_FULLSCREEN
                    or View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                    or View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                    or View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                    or View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                )
        }
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) applyImmersiveFullscreen()
    }

    @Deprecated("Deprecated in Java")
    @Suppress("DEPRECATION")
    override fun onBackPressed() {
        if (isDirectMode()) {
            val dm = directSession
            if (dm != null && dm.isPanelVisible()) {
                dm.hidePanel()
            } else {
                dm?.show()
            }
            return
        }
        if (streamLandscapeActive || customFullscreenView != null) {
            // During active game stream, Back toggles inline Settings/Return panel without dropping the stream
            if (settingsHandle.rootView.visibility == View.VISIBLE) {
                settingsHandle.rootView.visibility = View.GONE
            } else {
                settingsHandle.refresh()
                settingsHandle.rootView.visibility = View.VISIBLE
                settingsHandle.rootView.bringToFront()
            }
            return
        }
        if (currentTabKey == "settings") {
            switchTab("overview")
            return
        }
        if (webView.canGoBack()) {
            webView.goBack()
            return
        }
        switchTab("settings")
    }

    override fun onStart() {
        super.onStart()
        gyroManager.resumeIfRunning()
    }

    override fun onResume() {
        super.onResume()
        webView.onResume()
        applyImmersiveFullscreen()
    }

    override fun onPause() {
        webView.onPause()
        super.onPause()
    }

    override fun onStop() {
        gyroManager.pauseSensors()
        super.onStop()
    }

    override fun onDestroy() {
        directSession?.stop()
        p2pHelper.destroy()
        gyroManager.stop()
        webView.destroy()
        super.onDestroy()
    }

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density).toInt()
}
