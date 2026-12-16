package com.luminoxe.mobile

import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.content.Context
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.net.http.SslError
import android.os.Build
import android.os.Bundle
import android.text.InputType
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
import android.widget.LinearLayout
import android.widget.TextView
import org.json.JSONObject
import java.util.Locale

class MainActivity : Activity() {

    companion object {
        private const val PREFS_NAME = "luminoxe_mobile_prefs"
        private const val KEY_URL = "server_url"
    }

    private lateinit var rootContainer: FrameLayout
    private lateinit var webView: WebView
    private lateinit var gyroManager: ControllerGyroManager
    private var customFullscreenView: View? = null
    private var customViewCallback: WebChromeClient.CustomViewCallback? = null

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

        // Small translucent floating corner button to switch URL / inspect controller gyro anytime
        val menuPill = TextView(this).apply {
            text = "⚙"
            textSize = 15f
            setTextColor(Color.argb(215, 250, 246, 238))
            gravity = Gravity.CENTER
            background = GradientDrawable().apply {
                shape = GradientDrawable.OVAL
                setColor(Color.argb(115, 24, 18, 15))
                setStroke(1, Color.argb(90, 250, 246, 238))
            }
            val sizePx = dp(34)
            layoutParams = FrameLayout.LayoutParams(sizePx, sizePx, Gravity.TOP or Gravity.END).apply {
                topMargin = dp(10)
                rightMargin = dp(10)
            }
            setOnClickListener { showQuickMenu() }
        }
        rootContainer.addView(menuPill)
        setContentView(rootContainer)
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
                applyImmersiveFullscreen()
            }

            override fun onHideCustomView() {
                val v = customFullscreenView ?: return
                rootContainer.removeView(v)
                customFullscreenView = null
                customViewCallback?.onCustomViewHidden()
                customViewCallback = null
                applyImmersiveFullscreen()
            }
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

    private fun showWelcomeAndUrlPrompt(firstRun: Boolean) {
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            val pad = dp(18)
            setPadding(pad, dp(12), pad, dp(4))
        }
        val hint = TextView(this).apply {
            text = "输入你的 LumiNoxe 串流网址（远程 HTTPS 或局域网 HTTP）："
            textSize = 13f
            setPadding(0, 0, 0, dp(8))
        }
        val input = EditText(this).apply {
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            setHint("https://example.com 或 192.168.1.100:8091")
            setText(getSavedUrl())
            setSingleLine(true)
        }
        box.addView(hint)
        box.addView(input)

        val dlg = AlertDialog.Builder(this)
            .setTitle("LumiNoxe 串流地址")
            .setView(box)
            .setCancelable(!firstRun)
            .setPositiveButton("连接") { _, _ ->
                val url = normalizeUrl(input.text?.toString() ?: "")
                if (url.isNotEmpty()) {
                    saveUrl(url)
                    webView.loadUrl(url)
                } else if (firstRun) {
                    showWelcomeAndUrlPrompt(true)
                }
            }
        if (!firstRun) {
            dlg.setNegativeButton("取消", null)
        }
        dlg.show()
    }

    private fun showQuickMenu() {
        val items = arrayOf(
            "🌐 切换 LumiNoxe 网址",
            "🔄 强制刷新页面",
            "🎮 外接手柄陀螺仪诊断",
            "🚪 退出应用"
        )
        AlertDialog.Builder(this)
            .setTitle("LumiNoxe Mobile")
            .setItems(items) { _, which ->
                when (which) {
                    0 -> showWelcomeAndUrlPrompt(firstRun = false)
                    1 -> webView.reload()
                    2 -> showGyroDiagnostics()
                    3 -> finish()
                }
            }
            .setNegativeButton("返回串流", null)
            .show()
    }

    private fun showGyroDiagnostics() {
        val raw = gyroManager.getStatusJson()
        val pretty = try {
            JSONObject(raw).toString(2)
        } catch (_: Throwable) {
            raw
        }
        AlertDialog.Builder(this)
            .setTitle("外接手柄传感器诊断")
            .setMessage(pretty)
            .setPositiveButton("重新扫描手柄") { _, _ ->
                gyroManager.start()
            }
            .setNegativeButton("关闭", null)
            .show()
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
        gyroManager.stop()
        webView.destroy()
        super.onDestroy()
    }

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density).toInt()
}
