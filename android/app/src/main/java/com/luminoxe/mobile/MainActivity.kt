package com.luminoxe.mobile

import android.annotation.SuppressLint
import android.app.Activity
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.pm.ActivityInfo
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.net.Uri
import android.net.http.SslError
import android.os.Build
import android.os.Bundle
import android.text.InputType
import android.text.TextUtils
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
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import org.json.JSONObject
import java.util.Locale

class MainActivity : Activity() {

    companion object {
        private const val PREFS_NAME = "luminoxe_mobile_prefs"
        private const val KEY_URL = "server_url"
        private const val KEY_ORIENT_PREF = "orient_pref" // "auto" | "landscape" | "portrait"
    }

    private object Palette {
        val PAPER = Color.parseColor("#F9F8F5")
        val OAT = Color.parseColor("#F0EEE6")
        val CARD = Color.parseColor("#FFFEFA")
        val LINE = Color.parseColor("#E5E3DB")
        val INK = Color.parseColor("#292824")
        val MUTED = Color.parseColor("#706E65")
        val CLAY = Color.parseColor("#D97757")
        val RUST = Color.parseColor("#AD4F32")
        val PEACH = Color.parseColor("#FAECE4")
        val GREEN = Color.parseColor("#34684F")
        val SAGE = Color.parseColor("#E6EFE7")
        val RED = Color.parseColor("#9F3D31")
        val RED_BG = Color.parseColor("#FCECEA")
        val RED_BORDER = Color.parseColor("#E8B9B3")
        val WHITE = Color.parseColor("#FFFEFA")
    }

    private lateinit var rootContainer: FrameLayout
    private lateinit var webView: WebView
    private lateinit var gyroManager: ControllerGyroManager
    private lateinit var p2pHelper: MobileP2PHelper
    private var customFullscreenView: View? = null
    private var customViewCallback: WebChromeClient.CustomViewCallback? = null
    private var streamLandscapeActive = false
    private var orientPref = "auto"
    private var quickOverlay: FrameLayout? = null

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            window.attributes.layoutInDisplayCutoutMode =
                WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
        }

        rootContainer = FrameLayout(this).apply {
            setBackgroundColor(Color.BLACK)
        }

        webView = WebView(this).apply {
            setBackgroundColor(Color.BLACK)
            layoutParams = FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
        }
        rootContainer.addView(webView)

        // Warm rounded corner pill button matching LumiNoxe Direct mobile UI
        val menuPill = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            isClickable = true
            isFocusable = true
            background = GradientDrawable().apply {
                cornerRadius = dp(99).toFloat()
                setColor(Color.argb(218, 255, 254, 250))
                setStroke(dp(1).coerceAtLeast(1), Color.argb(220, 229, 227, 219))
            }
            setPadding(dp(10), dp(6), dp(12), dp(6))
            elevation = dp(3).toFloat()
            val sunMark = ImageView(this@MainActivity).apply {
                setImageResource(R.drawable.ic_sunshine_sun)
                layoutParams = LinearLayout.LayoutParams(dp(16), dp(16)).apply { rightMargin = dp(5) }
            }
            val label = TextView(this@MainActivity).apply {
                text = "菜单"
                textSize = 12f
                setTypeface(Typeface.DEFAULT, Typeface.BOLD)
                setTextColor(Palette.INK)
            }
            addView(sunMark)
            addView(label)
            layoutParams = FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.TOP or Gravity.END
            ).apply {
                topMargin = dp(10)
                rightMargin = dp(10)
            }
            setOnClickListener { showQuickMenu() }
        }
        rootContainer.addView(menuPill)
        setContentView(rootContainer)
        orientPref = getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .getString(KEY_ORIENT_PREF, "auto") ?: "auto"
        applyOrientationPolicy()
        applyImmersiveFullscreen()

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
                }
            }
        }

        configureWebView()

        val savedUrl = getSavedUrl()
        if (savedUrl.isBlank()) {
            showWelcomeAndUrlPrompt(firstRun = true)
        } else {
            webView.loadUrl(savedUrl)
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
                return false // Keep all navigation inside Chromium WebView
            }

            override fun onPageFinished(view: WebView?, url: String?) {
                super.onPageFinished(view, url)
                injectOrientationAndFullscreenShim(view)
                if (!url.isNullOrEmpty()) {
                    val ck = try { CookieManager.getInstance().getCookie(url) ?: "" } catch (_: Throwable) { "" }
                    if (ck.contains("lp_portal_session=")) {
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
                }
            }

            override fun doUpdateVisitedHistory(view: WebView?, url: String?, isReload: Boolean) {
                super.doUpdateVisitedHistory(view, url, isReload)
                val u = (url ?: "").lowercase(Locale.US)
                if (u.contains("/stream") || u.contains("stream.html")) {
                    setStreamLandscape(true)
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
        fun openSettings() {
            runOnUiThread { showQuickMenu() }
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
        getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE).getString(KEY_URL, "") ?: ""

    private fun saveUrl(url: String) {
        getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE).edit().putString(KEY_URL, url).apply()
    }

    private fun dismissQuickOverlay() {
        quickOverlay?.let { v -> (v.parent as? ViewGroup)?.removeView(v) }
        quickOverlay = null
    }

    private fun warmBox(fill: Int, stroke: Int = 0, radiusDp: Int = 14): GradientDrawable {
        return GradientDrawable().apply {
            cornerRadius = dp(radiusDp).toFloat()
            setColor(fill)
            if (stroke != 0) setStroke(dp(1).coerceAtLeast(1), stroke)
        }
    }

    private fun warmButton(
        iconRes: Int,
        title: String,
        sub: String = "",
        primary: Boolean = false,
        danger: Boolean = false,
        active: Boolean = false,
        onClick: () -> Unit
    ): LinearLayout {
        val fill = when {
            primary -> Palette.CLAY
            active -> Palette.SAGE
            danger -> Palette.RED_BG
            else -> Palette.PAPER
        }
        val stroke = when {
            primary -> 0
            active -> Color.parseColor("#91AC99")
            danger -> Palette.RED_BORDER
            else -> Palette.LINE
        }
        val fg = when {
            primary -> Palette.WHITE
            active -> Palette.GREEN
            danger -> Palette.RED
            else -> Palette.INK
        }
        val ripple = RippleDrawable(
            ColorStateList.valueOf(Color.parseColor("#24D97757")),
            warmBox(fill, stroke, 13),
            warmBox(Color.WHITE, 0, 13)
        )
        return LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            isClickable = true
            isFocusable = true
            background = ripple
            elevation = if (primary) dp(2).toFloat() else 0f
            setPadding(dp(14), dp(12), dp(14), dp(12))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(8) }
            setOnClickListener { onClick() }
            val iv = ImageView(this@MainActivity).apply {
                setImageResource(iconRes)
                setColorFilter(fg)
                layoutParams = LinearLayout.LayoutParams(dp(19), dp(19)).apply { rightMargin = dp(10) }
            }
            val col = LinearLayout(this@MainActivity).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
            val tv = TextView(this@MainActivity).apply {
                text = title
                textSize = 14f
                setTypeface(Typeface.DEFAULT, Typeface.BOLD)
                setTextColor(fg)
                maxLines = 1
                ellipsize = TextUtils.TruncateAt.END
            }
            col.addView(tv)
            if (sub.isNotEmpty()) {
                col.addView(TextView(this@MainActivity).apply {
                    text = sub
                    textSize = 11.5f
                    setTextColor(if (primary) Color.argb(220, 255, 254, 250) else Palette.MUTED)
                })
            }
            addView(iv)
            addView(col)
        }
    }

    private fun statusBadge(text: String, ok: Boolean, neutral: Boolean = false): TextView {
        val fill = when {
            ok -> Palette.SAGE
            neutral -> Palette.OAT
            else -> Palette.PEACH
        }
        val fg = when {
            ok -> Palette.GREEN
            neutral -> Palette.MUTED
            else -> Palette.RUST
        }
        return TextView(this).apply {
            this.text = text
            textSize = 11.5f
            setTypeface(Typeface.DEFAULT, Typeface.BOLD)
            setTextColor(fg)
            background = warmBox(fill, 0, 99)
            setPadding(dp(10), dp(4), dp(10), dp(4))
        }
    }

    private fun showWarmSheet(
        titleText: String,
        subText: String,
        cancelable: Boolean = true,
        headerBadge: View? = null,
        buildBody: (LinearLayout) -> Unit
    ) {
        dismissQuickOverlay()
        val scrim = FrameLayout(this).apply {
            setBackgroundColor(Color.argb(145, 41, 40, 36))
            isClickable = true
            isFocusable = true
            layoutParams = FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
            if (cancelable) {
                setOnClickListener { dismissQuickOverlay() }
            }
        }
        val scroll = ScrollView(this).apply {
            layoutParams = FrameLayout.LayoutParams(
                dp(396).coerceAtMost(resources.displayMetrics.widthPixels - dp(28)),
                ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.CENTER
            )
        }
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            isClickable = true
            background = warmBox(Palette.CARD, Palette.LINE, 18)
            setPadding(dp(18), dp(18), dp(18), dp(12))
            elevation = dp(8).toFloat()
        }
        val head = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 0, 0, dp(12))
        }
        head.addView(ImageView(this).apply {
            setImageResource(R.drawable.ic_sunshine_sun)
            layoutParams = LinearLayout.LayoutParams(dp(22), dp(22)).apply { rightMargin = dp(8) }
        })
        val titleCol = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }
        titleCol.addView(TextView(this).apply {
            text = titleText
            textSize = 18f
            typeface = Typeface.create(Typeface.SERIF, Typeface.BOLD)
            setTextColor(Palette.INK)
        })
        if (subText.isNotEmpty()) {
            titleCol.addView(TextView(this).apply {
                text = subText
                textSize = 11.5f
                setTextColor(Palette.MUTED)
            })
        }
        head.addView(titleCol)
        if (headerBadge != null) {
            head.addView(headerBadge)
        }
        card.addView(head)
        buildBody(card)
        scroll.addView(card)
        scrim.addView(scroll)
        quickOverlay = scrim
        rootContainer.addView(scrim)
    }

    private fun copyTextWithToast(label: String, text: String) {
        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
        cm?.setPrimaryClip(ClipData.newPlainText(label, text))
        Toast.makeText(this, "已复制到剪贴板", Toast.LENGTH_SHORT).show()
    }

    private fun showWelcomeAndUrlPrompt(firstRun: Boolean) {
        val current = getSavedUrl()
        val sub = if (firstRun) "首次启动请绑定你的 LumiNoxe Hub 或局域网地址" else "切换远程 HTTPS 或局域网 HTTP 串流入口"
        showWarmSheet("LumiNoxe 串流地址", sub, cancelable = !firstRun) { body ->
            body.addView(TextView(this).apply {
                text = "支持公网 HTTPS 域名或内网 IP:端口（如 192.168.1.100:8091）"
                textSize = 12.5f
                setTextColor(Palette.MUTED)
                setPadding(0, 0, 0, dp(8))
            })
            val input = EditText(this).apply {
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
                hint = "https://example.com 或 192.168.1.100:8091"
                setText(current)
                setSingleLine(true)
                setTextColor(Palette.INK)
                setHintTextColor(Palette.MUTED)
                textSize = 14f
                background = warmBox(Palette.PAPER, Palette.LINE, 12)
                setPadding(dp(12), dp(10), dp(12), dp(10))
                layoutParams = LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT
                ).apply { bottomMargin = dp(8) }
            }
            val errLabel = TextView(this).apply {
                text = ""
                textSize = 12f
                setTextColor(Palette.RED)
                visibility = View.GONE
                setPadding(0, 0, 0, dp(8))
            }
            body.addView(input)
            body.addView(errLabel)

            body.addView(warmButton(R.drawable.ic_p2p_bolt, "连接并进入串流", "自动识别 HTTP / HTTPS 协议", primary = true) {
                val url = normalizeUrl(input.text?.toString() ?: "")
                if (url.isNotEmpty()) {
                    saveUrl(url)
                    dismissQuickOverlay()
                    webView.loadUrl(url)
                } else {
                    errLabel.text = "请输入有效的串流服务器网址"
                    errLabel.visibility = View.VISIBLE
                }
            })
            if (!firstRun) {
                body.addView(warmButton(R.drawable.ic_stop, "取消", "") {
                    dismissQuickOverlay()
                })
            }
        }
    }

    private fun showQuickMenu() {
        val orientSub = when (orientPref) {
            "landscape" -> "当前：始终锁定横屏"
            "portrait" -> "当前：始终锁定竖屏"
            else -> "当前：串流自动横屏（推荐）"
        }
        val p2pOk = p2pHelper.connected
        val p2pBadge = statusBadge(
            if (p2pOk) "● 打洞在线" else "● 待登录",
            ok = p2pOk
        )
        val p2pSub = if (p2pOk) {
            "协同状态：在线 (${p2pHelper.natLabel})"
        } else {
            "协同状态：等待登录会话或点击查看详情"
        }
        val savedUrl = getSavedUrl().ifBlank { "未设置地址" }
        showWarmSheet("LumiNoxe Mobile", "便捷控制与诊断面板", headerBadge = p2pBadge) { body ->
            body.addView(warmButton(R.drawable.ic_p2p_bolt, "本机 P2P 协同打洞助手", p2pSub, primary = true) {
                showP2PHelperDiagnostics()
            })
            body.addView(warmButton(R.drawable.ic_screen, "屏幕方向设置", orientSub) {
                showOrientationPicker()
            })
            body.addView(warmButton(R.drawable.ic_globe, "切换 LumiNoxe 网址", savedUrl) {
                showWelcomeAndUrlPrompt(firstRun = false)
            })
            body.addView(warmButton(R.drawable.ic_refresh, "强制刷新当前页面", "重新载入主机列表或串流画面") {
                dismissQuickOverlay()
                webView.reload()
            })
            body.addView(warmButton(R.drawable.ic_gamepad, "外接手柄陀螺仪诊断", "查看 USB / 蓝牙手柄原生六轴传感器状态") {
                showGyroDiagnostics()
            })
            body.addView(warmButton(R.drawable.ic_exit, "退出 LumiNoxe", "断开助手连接并关闭应用", danger = true) {
                dismissQuickOverlay()
                finish()
            })
            body.addView(warmButton(R.drawable.ic_stop, "返回串流画面", "") {
                dismissQuickOverlay()
            })
        }
    }

    private fun showP2PHelperDiagnostics() {
        val raw = p2pHelper.getStatusJson()
        val pretty = try { JSONObject(raw).toString(2) } catch (_: Throwable) { raw }
        val badge = statusBadge(
            if (p2pHelper.connected) "● 已在线 · ${p2pHelper.natLabel}" else "● 未接通",
            ok = p2pHelper.connected
        )
        showWarmSheet("本机 P2P 协同打洞助手", "Native Kotlin NIO 打洞通道状态", headerBadge = badge) { body ->
            body.addView(TextView(this).apply {
                text = pretty
                textSize = 11.5f
                typeface = Typeface.MONOSPACE
                setTextColor(Palette.INK)
                background = warmBox(Palette.PAPER, Palette.LINE, 12)
                setPadding(dp(12), dp(10), dp(12), dp(10))
                layoutParams = LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT
                ).apply { bottomMargin = dp(10) }
            })
            body.addView(warmButton(R.drawable.ic_p2p_bolt, "重新连接打洞助手", "复用当前登录 Cookie 刷新协同通道", primary = true) {
                val curUrl = webView.url ?: getSavedUrl()
                val ck = try { CookieManager.getInstance().getCookie(curUrl) ?: "" } catch (_: Throwable) { "" }
                if (curUrl.isNotEmpty() && ck.contains("lp_portal_session=")) {
                    p2pHelper.connectOrUpdate(curUrl, ck)
                    Toast.makeText(this, "已触发打洞助手重连", Toast.LENGTH_SHORT).show()
                } else {
                    Toast.makeText(this, "请先在网页端完成登录", Toast.LENGTH_SHORT).show()
                }
                showP2PHelperDiagnostics()
            })
            body.addView(warmButton(R.drawable.ic_copy, "复制诊断 JSON", "") {
                copyTextWithToast("p2p_diag", pretty)
            })
            body.addView(warmButton(R.drawable.ic_stop, "返回菜单", "") {
                showQuickMenu()
            })
        }
    }

    private fun showOrientationPicker() {
        val opts = listOf(
            "auto" to ("串流/全屏自动横屏（推荐）" to "大厅自适应，进入游戏自动横屏"),
            "landscape" to ("始终锁定横屏" to "所有页面保持横向显示"),
            "portrait" to ("始终锁定竖屏" to "所有页面保持纵向显示")
        )
        showWarmSheet("屏幕方向设置", "切换后立即生效") { body ->
            for ((value, descPair) in opts) {
                val (label, desc) = descPair
                val active = orientPref == value
                body.addView(warmButton(
                    R.drawable.ic_screen,
                    label,
                    if (active) "当前已启用 · $desc" else desc,
                    active = active
                ) {
                    orientPref = value
                    getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
                        .edit().putString(KEY_ORIENT_PREF, orientPref).apply()
                    applyOrientationPolicy()
                    applyImmersiveFullscreen()
                    dismissQuickOverlay()
                })
            }
            body.addView(warmButton(R.drawable.ic_stop, "返回菜单", "") {
                showQuickMenu()
            })
        }
    }

    private fun showGyroDiagnostics() {
        val raw = gyroManager.getStatusJson()
        val pretty = try {
            JSONObject(raw).toString(2)
        } catch (_: Throwable) {
            raw
        }
        showWarmSheet("外接手柄传感器诊断", "Android 12+ 原生六轴监听") { body ->
            body.addView(TextView(this).apply {
                text = pretty
                textSize = 11.5f
                typeface = Typeface.MONOSPACE
                setTextColor(Palette.INK)
                background = warmBox(Palette.PAPER, Palette.LINE, 12)
                setPadding(dp(12), dp(10), dp(12), dp(10))
                layoutParams = LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT
                ).apply { bottomMargin = dp(10) }
            })
            body.addView(warmButton(R.drawable.ic_gamepad, "重新扫描外接手柄", "", primary = true) {
                gyroManager.start()
                showGyroDiagnostics()
            })
            body.addView(warmButton(R.drawable.ic_copy, "复制传感器状态", "") {
                copyTextWithToast("gyro_diag", pretty)
            })
            body.addView(warmButton(R.drawable.ic_stop, "返回菜单", "") {
                showQuickMenu()
            })
        }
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
        if (quickOverlay != null) {
            dismissQuickOverlay()
            return
        }
        // Never let an accidental edge swipe drop an active game stream; open quick menu instead
        showQuickMenu()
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
        p2pHelper.destroy()
        gyroManager.stop()
        webView.destroy()
        super.onDestroy()
    }

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density).toInt()
}
