package com.luminoxe.mobile.direct

import android.app.Activity
import android.app.AlertDialog
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.os.Handler
import android.os.Looper
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.text.InputType
import android.text.TextUtils
import android.util.Base64
import android.util.Log
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.webkit.WebView
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import com.google.zxing.integration.android.IntentIntegrator
import com.luminoxe.mobile.R
import com.luminoxe.mobile.security.SecureVault
import com.luminoxe.mobile.ui.WarmPalette
import com.luminoxe.mobile.ui.WarmUiKit
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import java.net.URI
import java.security.KeyStore
import java.text.Normalizer
import java.util.concurrent.Callable
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

class DirectSessionManager(
    private val activity: Activity,
    private val rootContainer: FrameLayout,
    private val web: WebView,
    private val hostHooks: HostHooks? = null
) {
    data class HostHooks(
        val getOrientPref: () -> String,
        val setOrientPref: (String) -> Unit,
        val getScreenFillMode: (() -> String)? = null,
        val setScreenFillMode: ((String) -> Unit)? = null,
        val modeConfig: WarmUiKit.ModeConfig? = null,
        val gyroProvider: WarmUiKit.GyroProvider,
        val onPanelVisibility: (Boolean) -> Unit = {},
        val onExitApp: () -> Unit = {}
    )

    private val Palette = WarmPalette

    private data class PeerProbe(val uri: String, val rttMs: Int?)

    private data class HostCardViews(
        val card: LinearLayout,
        val nameView: TextView,
        val statusPill: TextView,
        val statusLine: TextView,
        val enterBtn: LinearLayout,
        val enterIcon: ImageView,
        val enterLabel: TextView,
        val toggleBtn: LinearLayout,
        val toggleIcon: ImageView,
        val toggleLabel: TextView,
        val codePill: TextView
    )

    private data class HostSlot(
        val hostId: String,
        var label: String,
        var nameTs: Long = 0L,
        var profileJson: String,
        var client: PyObject? = null,
        var generation: Int = 0,
        var attempt: Int = 0,
        var retryRunnable: Runnable? = null,
        var autoRetry: Boolean = false,
        var status: String = "等待扫描节点",
        var origin: String = "",
        var launchUrl: String = "",
        var copyFeedbackUntil: Long = 0L,
        var views: HostCardViews? = null
    )

    private val prefs = activity.getSharedPreferences("direct", Activity.MODE_PRIVATE)
    private val handler = Handler(Looper.getMainLooper())
    private val module by lazy {
        if (!Python.isStarted()) Python.start(AndroidPlatform(activity.applicationContext))
        Python.getInstance().getModule("src.direct.mobile")
    }

    private val hosts = mutableListOf<HostSlot>()
    private var activeHostId: String? = null
    private var netCallback: ConnectivityManager.NetworkCallback? = null

    private var panelRoot: FrameLayout? = null
    private var tabOverview: ScrollView? = null
    private var tabDevices: ScrollView? = null
    private var settingsHandle: WarmUiKit.SettingsPageHandle? = null
    private var paintBottomTabs: ((String) -> Unit)? = null
    private var currentTabKey: String = "overview"
    private var overviewTokensHolder: LinearLayout? = null
    private val overviewCodeViews = mutableMapOf<String, Pair<TextView, TextView>>()
    private var devicesCountTitle: TextView? = null
    private var renameBar: LinearLayout? = null
    private var renameTargetLabel: TextView? = null
    private var renameInput: EditText? = null
    private var renameTargetSlot: HostSlot? = null
    private var approvalOverlay: FrameLayout? = null
    private var serverEditorOverlay: FrameLayout? = null
    private var badgeView: TextView? = null
    private var pcSummaryLabel: TextView? = null
    private var etStatusBadge: TextView? = null
    private var etSummaryText: TextView? = null
    private var etEditBtnLabel: TextView? = null
    private var etRescanBtn: LinearLayout? = null
    private var statusTitleView: TextView? = null
    private var statusSubView: TextView? = null
    private var vpnAlertBox: LinearLayout? = null
    private var hostsSection: LinearLayout? = null
    private var primaryScanBtn: LinearLayout? = null
    private var globalRetryBtn: LinearLayout? = null
    private var globalStopBtn: LinearLayout? = null
    private var globalStopIcon: ImageView? = null
    private var globalStopLabel: TextView? = null

    private val defaultPeers = listOf(
        "tcp://et-cn-02.kivotos.online:11010",
        "tcp://et.sumnight.top:11010",
        "tcp://183.230.36.171:11010",
        "tcp://225284.xyz:11010"
    )
    private var configuredPeers: List<String> = defaultPeers
    private var probeResults: List<PeerProbe> = emptyList()
    private var reachablePeers: List<String> = emptyList()
    private var scanInProgress = false
    private var scanGeneration = 0

    private var codeTicker: Runnable? = null

    private fun dp(v: Int): Int = (v * activity.resources.displayMetrics.density).toInt()

    private fun roundedBg(fill: Int, stroke: Int = 0, radiusDp: Int = 14, strokeDp: Int = 1): GradientDrawable {
        return GradientDrawable().apply {
            cornerRadius = dp(radiusDp).toFloat()
            setColor(fill)
            if (stroke != 0) setStroke(dp(strokeDp).coerceAtLeast(1), stroke)
        }
    }

    private fun pillRipple(
        fill: Int,
        stroke: Int = 0,
        rippleColor: Int = Color.parseColor("#24D97757"),
        radiusDp: Int = 14
    ): RippleDrawable {
        val base = roundedBg(fill, stroke, radiusDp)
        val mask = roundedBg(Color.WHITE, 0, radiusDp)
        return RippleDrawable(ColorStateList.valueOf(rippleColor), base, mask)
    }

    private fun makeActionButton(
        iconRes: Int,
        label: String,
        fill: Int,
        stroke: Int,
        fgColor: Int,
        radiusDp: Int = 14,
        onClick: () -> Unit
    ): Triple<LinearLayout, ImageView, TextView> {
        val btn = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            isClickable = true
            isFocusable = true
            background = pillRipple(fill, stroke, radiusDp = radiusDp)
            setPadding(dp(14), dp(12), dp(14), dp(12))
            elevation = if (stroke == 0) dp(2).toFloat() else 0f
            setOnClickListener { onClick() }
        }
        val icon = ImageView(activity).apply {
            setImageResource(iconRes)
            setColorFilter(fgColor)
            layoutParams = LinearLayout.LayoutParams(dp(18), dp(18)).apply {
                rightMargin = dp(7)
            }
        }
        val tv = TextView(activity).apply {
            text = label
            textSize = 14f
            setTypeface(Typeface.DEFAULT, Typeface.BOLD)
            setTextColor(fgColor)
            maxLines = 1
            ellipsize = TextUtils.TruncateAt.END
        }
        btn.addView(icon)
        btn.addView(tv)
        return Triple(btn, icon, tv)
    }

    private fun encryptString(plain: String): String = SecureVault.encrypt(plain)

    private fun decryptString(encoded: String): String = SecureVault.decrypt(encoded)

    private fun saveHosts() {
        val arr = JSONArray()
        hosts.forEach { slot ->
            arr.put(JSONObject().apply {
                put("hostId", slot.hostId)
                put("label", slot.label)
                put("nameTs", slot.nameTs)
                put("profile", slot.profileJson)
            })
        }
        prefs.edit()
            .putString("hosts_v2", encryptString(arr.toString()))
            .apply()
    }

    private fun loadHosts() {
        hosts.clear()
        val v2 = prefs.getString("hosts_v2", null)
        if (v2 != null) {
            runCatching {
                val arr = JSONArray(decryptString(v2))
                for (i in 0 until arr.length()) {
                    val obj = arr.optJSONObject(i) ?: continue
                    val pJson = obj.optString("profile", "")
                    if (pJson.isEmpty()) continue
                    val pObj = JSONObject(pJson)
                    val hid = obj.optString("hostId").ifEmpty { pObj.optString("host", "host-${i + 1}") }
                    val lbl = obj.optString("label").ifEmpty { pObj.optString("name").ifEmpty { "电脑主机 ${i + 1}" } }
                    val ts = obj.optLong("nameTs", pObj.optLong("name_ts", 0L))
                    hosts.add(HostSlot(hostId = hid, label = lbl, nameTs = ts, profileJson = pJson))
                }
            }
            return
        }
        // Seamless one-time migration from legacy single-host storage
        val legacy = prefs.getString("device", null) ?: return
        runCatching {
            val pJson = decryptString(legacy)
            if (pJson.isNotEmpty()) {
                val pObj = JSONObject(pJson)
                val hid = pObj.optString("host", "host-1")
                val lbl = pObj.optString("name").ifEmpty { "电脑主机 1" }
                hosts.add(HostSlot(hostId = hid, label = lbl, profileJson = pJson))
                saveHosts()
            }
        }
    }

    private fun loadSavedPeers(): List<String> {
        val raw = prefs.getString("peers_raw", null) ?: return defaultPeers
        val parsed = parsePeerLines(raw)
        return if (parsed.isNotEmpty()) parsed else defaultPeers
    }

    private fun savePeers(peers: List<String>) {
        configuredPeers = peers
        prefs.edit().putString("peers_raw", peers.joinToString("\n")).apply()
    }

    private fun parsePeerLines(raw: String): List<String> {
        val out = LinkedHashSet<String>()
        Normalizer.normalize(raw, Normalizer.Form.NFKC)
            .replace('・', '.')
            .replace('。', '.')
            .lines()
            .forEach { line ->
                val cleaned = line.substringBefore('#').trim()
                if (cleaned.isEmpty()) return@forEach
                cleaned.split(Regex("[\\s,;]+")).forEach { tok ->
                    if (tok.isBlank()) return@forEach
                    val candidate = if (tok.contains("://")) tok else "tcp://$tok"
                    runCatching {
                        val u = URI(candidate)
                        val scheme = (u.scheme ?: "").lowercase()
                        val host = u.host ?: return@runCatching
                        val port = u.port
                        if (port in 1..65535 && scheme in listOf("tcp", "udp", "ws", "wss", "tls")) {
                            out.add("$scheme://$host:$port")
                        }
                    }
                }
            }
        return out.toList()
    }

    private fun probeOnePeer(uri: String): PeerProbe {
        return runCatching {
            val u = URI(uri)
            val scheme = (u.scheme ?: "tcp").lowercase()
            val host = u.host ?: return PeerProbe(uri, null)
            val port = u.port
            if (port !in 1..65535) return PeerProbe(uri, null)
            val t0 = System.nanoTime()
            if (scheme == "udp") {
                val addr = InetAddress.getByName(host)
                DatagramSocket().use { sock ->
                    sock.soTimeout = 450
                    sock.connect(InetSocketAddress(addr, port))
                    val pkt = byteArrayOf(0)
                    sock.send(DatagramPacket(pkt, pkt.size))
                    runCatching { sock.receive(DatagramPacket(ByteArray(32), 32)) }
                        .onFailure { ex -> if (ex is java.net.PortUnreachableException) return PeerProbe(uri, null) }
                }
                val ms = ((System.nanoTime() - t0) / 1_000_000L).toInt().coerceAtLeast(1)
                PeerProbe(uri, ms)
            } else {
                Socket().use { s ->
                    s.connect(InetSocketAddress(host, port), 1500)
                }
                val ms = ((System.nanoTime() - t0) / 1_000_000L).toInt().coerceAtLeast(1)
                PeerProbe(uri, ms)
            }
        }.getOrElse { PeerProbe(uri, null) }
    }

    private fun runCoarsePeerScan(autoStartP2pAfter: Boolean) {
        val peers = configuredPeers.ifEmpty { defaultPeers }
        val gen = ++scanGeneration
        scanInProgress = true
        if (hosts.isNotEmpty() && autoStartP2pAfter) {
            hosts.filter { it.client == null && it.origin.isEmpty() }.forEach {
                it.status = "正在探测 ${peers.size} 个 EasyTier 节点连通性..."
            }
        }
        refreshUi()
        Thread {
            val pool = Executors.newFixedThreadPool(peers.size.coerceIn(1, 16))
            val results = try {
                val tasks = peers.map { uri -> Callable { probeOnePeer(uri) } }
                pool.invokeAll(tasks).mapNotNull { fut -> runCatching { fut.get() }.getOrNull() }
            } catch (_: Throwable) {
                peers.map { PeerProbe(it, null) }
            } finally {
                pool.shutdownNow()
            }
            val reachable = results.filter { it.rttMs != null }
                .sortedBy { it.rttMs }
                .map { it.uri }
            Log.i("LumiNoxeDirect", "coarseScan done: ${reachable.size}/${results.size} reachable")
            handler.post {
                if (gen != scanGeneration || activity.isFinishing || activity.isDestroyed) return@post
                scanInProgress = false
                probeResults = results
                reachablePeers = reachable
                refreshUi()
                if (autoStartP2pAfter && hosts.isNotEmpty()) {
                    startAllHosts()
                }
            }
        }.apply { isDaemon = true }.start()
    }

    fun start(initialTab: String = "overview") {
        configuredPeers = loadSavedPeers()
        loadHosts()
        hosts.forEach {
            it.status = "正在探测 EasyTier 节点连通性..."
        }
        showTab(initialTab)
        runCoarsePeerScan(autoStartP2pAfter = hosts.isNotEmpty())
    }

    fun allows(url: String): Boolean = hosts.any { it.origin.isNotEmpty() && url.startsWith(it.origin) }

    fun isPanelVisible(): Boolean = panelRoot?.visibility == View.VISIBLE

    fun hidePanel() {
        if (serverEditorOverlay != null) {
            dismissServerEditor()
            return
        }
        val active = hosts.firstOrNull { it.hostId == activeHostId && it.origin.isNotEmpty() }
        if (active != null) {
            panelRoot?.visibility = View.GONE
            stopCodeTicker()
            hostHooks?.onPanelVisibility?.invoke(false)
        }
    }

    private fun switchTab(key: String) {
        currentTabKey = key
        tabOverview?.visibility = if (key == "overview") View.VISIBLE else View.GONE
        tabDevices?.visibility = if (key == "devices") View.VISIBLE else View.GONE
        settingsHandle?.rootView?.visibility = if (key == "settings") View.VISIBLE else View.GONE
        paintBottomTabs?.invoke(key)
        if (key == "settings") {
            settingsHandle?.refresh()
        }
    }

    fun showTab(key: String) {
        show()
        switchTab(key)
    }

    private fun ensurePanel() {
        if (panelRoot != null) return
        val container = FrameLayout(activity).apply {
            setBackgroundColor(Palette.PAPER)
            isClickable = true
            isFocusable = true
            layoutParams = FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
        }
        val shell = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
        }
        val pageSlot = FrameLayout(activity).apply {
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                0,
                1f
            )
        }

        // ==================== TAB 1: OVERVIEW (Top Token Card + Topology + EasyTier) ====================
        val ovScroll = ScrollView(activity).apply {
            isFillViewport = true
            layoutParams = FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
        }
        val ovOuter = FrameLayout(activity).apply {
            setPadding(dp(16), dp(18), dp(16), dp(22))
        }
        val column = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = FrameLayout.LayoutParams(
                dp(480).coerceAtMost(activity.resources.displayMetrics.widthPixels - dp(24)),
                ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.CENTER_HORIZONTAL or Gravity.TOP
            )
        }

        // 1. Header Row (Original Sunshine mark)
        val header = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(2), 0, dp(2), dp(12))
        }
        val brandIcon = ImageView(activity).apply {
            setImageResource(R.drawable.ic_sunshine_sun)
            layoutParams = LinearLayout.LayoutParams(dp(32), dp(32)).apply {
                rightMargin = dp(10)
            }
        }
        val titleCol = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }
        val titleRow = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.BOTTOM
        }
        titleRow.addView(TextView(activity).apply {
            text = "LumiNoxe Direct"
            textSize = 20f
            typeface = Typeface.create(Typeface.SERIF, Typeface.BOLD)
            setTextColor(Palette.INK)
        })
        titleRow.addView(TextView(activity).apply {
            text = "v2026.12.17"
            textSize = 10f
            setTextColor(Palette.MUTED)
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply {
                leftMargin = dp(6)
                bottomMargin = dp(2)
            }
        })
        titleCol.addView(titleRow)
        titleCol.addView(TextView(activity).apply {
            text = "端到端 P2P 令牌与控制台"
            textSize = 12f
            setTextColor(Palette.MUTED)
        })
        val badge = TextView(activity).apply {
            textSize = 12f
            setTypeface(Typeface.DEFAULT, Typeface.BOLD)
            setPadding(dp(11), dp(5), dp(11), dp(5))
        }
        badgeView = badge
        header.addView(brandIcon)
        header.addView(titleCol)
        header.addView(badge)
        column.addView(header)

        // 1b. TOP OF OVERVIEW: Dynamic Auth Tokens Card (概览顶端显示令牌)
        val tokCard = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            background = roundedBg(Palette.OAT, Palette.LINE, 16)
            setPadding(dp(14), dp(12), dp(14), dp(10))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(12) }
        }
        val tokHead = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 0, 0, dp(6))
        }
        tokHead.addView(ImageView(activity).apply {
            setImageResource(R.drawable.ic_copy)
            setColorFilter(Palette.RUST)
            layoutParams = LinearLayout.LayoutParams(dp(16), dp(16)).apply { rightMargin = dp(7) }
        })
        tokHead.addView(TextView(activity).apply {
            text = "动态授权令牌（P2P 握手核验）"
            textSize = 13.5f
            setTypeface(Typeface.DEFAULT, Typeface.BOLD)
            setTextColor(Palette.INK)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        })
        val tokHolder = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
        }
        overviewTokensHolder = tokHolder
        tokCard.addView(tokHead)
        tokCard.addView(tokHolder)
        column.addView(tokCard)

        // 2. Node Topology Card (Android non-streamable control node <-> Multi PC Hosts)
        val topoCard = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = roundedBg(Palette.CARD, Palette.LINE, 16)
            setPadding(dp(14), dp(13), dp(14), dp(13))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(12) }
        }
        val androidNode = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }
        androidNode.addView(ImageView(activity).apply {
            setImageResource(R.drawable.ic_android_bot)
            contentDescription = "本机安卓节点"
            layoutParams = LinearLayout.LayoutParams(dp(38), dp(38)).apply { bottomMargin = dp(5) }
        })
        androidNode.addView(TextView(activity).apply {
            text = "Android 本机"
            textSize = 13f
            setTypeface(Typeface.DEFAULT, Typeface.BOLD)
            setTextColor(Palette.INK)
        })
        androidNode.addView(TextView(activity).apply {
            text = "不可串流 · 控制端"
            textSize = 10.5f
            setTextColor(Palette.RUST)
            background = roundedBg(Palette.PEACH, 0, 99)
            setPadding(dp(8), dp(3), dp(8), dp(3))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(4) }
        })

        val bridgePill = TextView(activity).apply {
            text = "⇄  P2P  ⇄"
            textSize = 11.5f
            setTypeface(Typeface.DEFAULT, Typeface.BOLD)
            setTextColor(Palette.MUTED)
            background = roundedBg(Palette.OAT, Palette.LINE, 99)
            setPadding(dp(10), dp(5), dp(10), dp(5))
        }

        val pcNode = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }
        pcNode.addView(ImageView(activity).apply {
            setImageResource(R.drawable.ic_pc_host)
            contentDescription = "被控电脑主机"
            layoutParams = LinearLayout.LayoutParams(dp(38), dp(38)).apply { bottomMargin = dp(5) }
        })
        pcNode.addView(TextView(activity).apply {
            text = "被控电脑主机"
            textSize = 13f
            setTypeface(Typeface.DEFAULT, Typeface.BOLD)
            setTextColor(Palette.INK)
        })
        val pcTag = TextView(activity).apply {
            text = "待绑定"
            textSize = 10.5f
            setTextColor(Palette.MUTED)
            background = roundedBg(Palette.OAT, 0, 99)
            setPadding(dp(8), dp(3), dp(8), dp(3))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(4) }
        }
        pcSummaryLabel = pcTag
        pcNode.addView(pcTag)
        topoCard.addView(androidNode)
        topoCard.addView(bridgePill)
        topoCard.addView(pcNode)
        column.addView(topoCard)

        // 3. Prominent EasyTier Server Status & Config Card
        val etCard = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            background = roundedBg(Palette.CARD, Palette.LINE, 16)
            setPadding(dp(14), dp(13), dp(14), dp(13))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(12) }
        }
        val etHead = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        etHead.addView(TextView(activity).apply {
            text = "EasyTier 公网节点"
            textSize = 14f
            setTypeface(Typeface.DEFAULT, Typeface.BOLD)
            setTextColor(Palette.INK)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        })
        val etBadge = TextView(activity).apply {
            text = "待扫描"
            textSize = 11.5f
            setTypeface(Typeface.DEFAULT, Typeface.BOLD)
            setPadding(dp(9), dp(4), dp(9), dp(4))
        }
        etStatusBadge = etBadge
        etHead.addView(etBadge)
        etCard.addView(etHead)

        val etSummary = TextView(activity).apply {
            textSize = 12f
            setTextColor(Palette.MUTED)
            setPadding(0, dp(6), 0, dp(10))
        }
        etSummaryText = etSummary
        etCard.addView(etSummary)

        val etBtnRow = LinearLayout(activity).apply { orientation = LinearLayout.HORIZONTAL }
        val (editPeersBtn, _, editPeersLbl) = makeActionButton(
            R.drawable.ic_screen,
            "服务器列表 (${configuredPeers.size})",
            Palette.OAT,
            Palette.LINE,
            Palette.INK,
            12
        ) { showServerListEditor() }
        editPeersBtn.setPadding(dp(12), dp(10), dp(12), dp(10))
        editPeersBtn.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.3f).apply {
            rightMargin = dp(8)
        }
        etEditBtnLabel = editPeersLbl

        val (rescanBtn, _, _) = makeActionButton(
            R.drawable.ic_refresh,
            "节点探测",
            Palette.PAPER,
            Palette.LINE,
            Palette.INK,
            12
        ) {
            runCoarsePeerScan(autoStartP2pAfter = false)
        }
        rescanBtn.setPadding(dp(10), dp(10), dp(10), dp(10))
        rescanBtn.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        etRescanBtn = rescanBtn

        etBtnRow.addView(editPeersBtn)
        etBtnRow.addView(rescanBtn)
        etCard.addView(etBtnRow)
        column.addView(etCard)

        // 4. Multi-Host Summary + VPN Warning Banner
        val summaryCard = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            background = roundedBg(Palette.CARD, Palette.LINE, 16)
            setPadding(dp(14), dp(12), dp(14), dp(12))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(12) }
        }
        val stTitle = TextView(activity).apply {
            textSize = 14.5f
            setTypeface(Typeface.DEFAULT, Typeface.BOLD)
            setTextColor(Palette.INK)
        }
        val stSub = TextView(activity).apply {
            textSize = 12f
            setTextColor(Palette.MUTED)
            setPadding(0, dp(3), 0, 0)
        }
        statusTitleView = stTitle
        statusSubView = stSub
        summaryCard.addView(stTitle)
        summaryCard.addView(stSub)

        val vpnBox = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            background = roundedBg(Palette.RED_BG, Palette.RED_BORDER, 12)
            setPadding(dp(12), dp(10), dp(12), dp(10))
            visibility = View.GONE
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(10) }
        }
        vpnBox.addView(TextView(activity).apply {
            text = "检测到手机开启了 VPN/代理（屏蔽 IPv6 且劫持 UDP），请在 VPN 分应用列表中绕过本应用或关闭。"
            textSize = 12f
            setTextColor(Palette.RED)
        })
        vpnAlertBox = vpnBox
        summaryCard.addView(vpnBox)
        column.addView(summaryCard)

        // Overview Actions (Scan, Jump to Devices Tab, Reconnect All / Stop All)
        val (addScanBtn, _, _) = makeActionButton(
            R.drawable.ic_qr_scan,
            "扫码添加被控主机",
            Palette.CLAY,
            0,
            Palette.WHITE,
            14
        ) { launchQrScanner() }
        addScanBtn.layoutParams = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(10) }
        primaryScanBtn = addScanBtn
        column.addView(addScanBtn)

        val (goDevBtn, _, _) = makeActionButton(
            R.drawable.ic_pc_host,
            "前往「设备」选择并进入串流",
            Palette.CARD,
            Palette.LINE,
            Palette.INK,
            13
        ) { switchTab("devices") }
        goDevBtn.layoutParams = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(10) }
        column.addView(goDevBtn)

        val globalRow = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            )
        }
        val (retryAllBtn, _, _) = makeActionButton(
            R.drawable.ic_p2p_bolt,
            "全部重连 P2P",
            Palette.CARD,
            Palette.LINE,
            Palette.INK,
            13
        ) { startAllHosts() }
        retryAllBtn.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
            rightMargin = dp(8)
        }
        globalRetryBtn = retryAllBtn

        val (stopAllBtn, gStopIcon, gStopLabel) = makeActionButton(
            R.drawable.ic_stop,
            "停止全部连接",
            Palette.RED_BG,
            Palette.RED_BORDER,
            Palette.RED,
            13
        ) {
            stop()
            show()
        }
        stopAllBtn.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        globalStopBtn = stopAllBtn
        globalStopIcon = gStopIcon
        globalStopLabel = gStopLabel
        globalRow.addView(retryAllBtn)
        globalRow.addView(stopAllBtn)
        column.addView(globalRow)

        ovOuter.addView(column)
        ovScroll.addView(ovOuter)
        tabOverview = ovScroll
        pageSlot.addView(ovScroll)

        // ==================== TAB 2: DEVICES (2-Per-Row Grid + Rename + ID + Compact Buttons) ====================
        val devScroll = ScrollView(activity).apply {
            isFillViewport = true
            visibility = View.GONE
            layoutParams = FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
        }
        val devOuter = FrameLayout(activity).apply {
            setPadding(dp(12), dp(16), dp(12), dp(22))
        }
        val devCol = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = FrameLayout.LayoutParams(
                dp(560).coerceAtMost(activity.resources.displayMetrics.widthPixels - dp(16)),
                ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.CENTER_HORIZONTAL or Gravity.TOP
            )
        }
        val devHead = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(2), 0, dp(2), dp(10))
        }
        val devTitle = TextView(activity).apply {
            text = "已绑定设备"
            textSize = 18.5f
            typeface = Typeface.create(Typeface.SERIF, Typeface.BOLD)
            setTextColor(Palette.INK)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }
        devicesCountTitle = devTitle
        val (devScanBtn, _, _) = WarmUiKit.compactButton(activity, R.drawable.ic_qr_scan, "扫码添加", Palette.CLAY, Palette.WHITE) {
            launchQrScanner()
        }
        devScanBtn.layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            rightMargin = dp(6)
        }
        val (devRetryBtn, _, _) = WarmUiKit.compactButton(activity, R.drawable.ic_refresh, "重连", Palette.OAT, Palette.INK, Palette.LINE) {
            startAllHosts()
        }
        devHead.addView(devTitle)
        devHead.addView(devScanBtn)
        devHead.addView(devRetryBtn)
        devCol.addView(devHead)

        // Inline Rename Bar (revealed on ic_edit tap, ZERO popups)
        val rBar = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            background = roundedBg(Palette.CARD, Palette.CLAY, 14)
            setPadding(dp(12), dp(10), dp(12), dp(10))
            visibility = View.GONE
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(10) }
        }
        val rLbl = TextView(activity).apply {
            textSize = 12f
            setTypeface(Typeface.DEFAULT, Typeface.BOLD)
            setTextColor(Palette.RUST)
            setPadding(0, 0, 0, dp(6))
        }
        renameTargetLabel = rLbl
        val rEdit = EditText(activity).apply {
            hint = "输入新的设备名称"
            setSingleLine(true)
            setTextColor(Palette.INK)
            setHintTextColor(Palette.MUTED)
            textSize = 13.5f
            background = roundedBg(Palette.PAPER, Palette.LINE, 10)
            setPadding(dp(10), dp(8), dp(10), dp(8))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(8) }
        }
        renameInput = rEdit
        val rRow = LinearLayout(activity).apply { orientation = LinearLayout.HORIZONTAL }
        val (rSaveBtn, _, _) = WarmUiKit.compactButton(activity, R.drawable.ic_p2p_bolt, "保存并同步", Palette.CLAY, Palette.WHITE) {
            val target = renameTargetSlot
            val clean = rEdit.text?.toString()?.trim()?.take(40) ?: ""
            if (target != null && clean.isNotEmpty()) {
                applyHostName(target, clean, System.currentTimeMillis(), pushToHost = true)
            }
            rBar.visibility = View.GONE
            renameTargetSlot = null
        }
        rSaveBtn.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { rightMargin = dp(8) }
        val (rCancelBtn, _, _) = WarmUiKit.compactButton(activity, R.drawable.ic_stop, "取消", Palette.OAT, Palette.INK, Palette.LINE) {
            rBar.visibility = View.GONE
            renameTargetSlot = null
        }
        rCancelBtn.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.7f)
        rRow.addView(rSaveBtn)
        rRow.addView(rCancelBtn)
        rBar.addView(rLbl)
        rBar.addView(rEdit)
        rBar.addView(rRow)
        renameBar = rBar
        devCol.addView(rBar)

        val hostsHolder = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            )
        }
        hostsSection = hostsHolder
        devCol.addView(hostsHolder)
        devOuter.addView(devCol)
        devScroll.addView(devOuter)
        tabDevices = devScroll
        pageSlot.addView(devScroll)

        // ==================== TAB 3: SETTINGS (Shared WarmUiKit Inline Page) ====================
        val hooks = hostHooks
        val settingsPage = WarmUiKit.buildUnifiedSettingsPage(
            activity,
            WarmUiKit.SettingsConfig(
                title = "设置与诊断",
                subtitle = "LumiNoxe Direct · 控制台设置 · v2026.12.17",
                modeConfig = hooks?.modeConfig,
                getOrientPref = { hooks?.getOrientPref?.invoke() ?: "auto" },
                onSetOrientPref = { next -> hooks?.setOrientPref?.invoke(next) },
                getScreenFillMode = hooks?.getScreenFillMode,
                onSetScreenFillMode = hooks?.setScreenFillMode,
                buildExtraCards = { col ->
                    val webSetCard = WarmUiKit.sectionCard(activity)
                    webSetCard.addView(TextView(activity).apply {
                        text = "Direct P2P 串流参数（WebUI）"
                        textSize = 14.5f
                        setTypeface(Typeface.DEFAULT, Typeface.BOLD)
                        setTextColor(Palette.INK)
                        setPadding(0, 0, 0, dp(8))
                    })
                    webSetCard.addView(WarmUiKit.actionButton(
                        activity,
                        R.drawable.ic_screen,
                        "调整画质 / 帧率 / 防黑边与编码设置",
                        "打开简洁 WebUI 设置页（最高 40M · 90 帧，已隐藏中继与安全模式）",
                        primary = true
                    ) {
                        val activeTarget = hosts.firstOrNull { it.hostId == activeHostId && it.origin.isNotEmpty() && it.launchUrl.isNotEmpty() }
                            ?: hosts.firstOrNull { it.origin.isNotEmpty() && it.launchUrl.isNotEmpty() }
                        if (activeTarget != null) {
                            openHostWebSettings(activeTarget)
                        } else {
                            Toast.makeText(activity, "请先在「设备」页连接至少一台已绑定电脑", Toast.LENGTH_SHORT).show()
                            switchTab("devices")
                        }
                    }.first)
                    col.addView(webSetCard)

                    val etSetCard = WarmUiKit.sectionCard(activity)
                    etSetCard.addView(TextView(activity).apply {
                        text = "P2P 信令与多主机管理"
                        textSize = 14.5f
                        setTypeface(Typeface.DEFAULT, Typeface.BOLD)
                        setTextColor(Palette.INK)
                        setPadding(0, 0, 0, dp(8))
                    })
                    etSetCard.addView(WarmUiKit.actionButton(
                        activity, R.drawable.ic_screen, "管理 EasyTier 服务器列表", "编辑公网节点并重新测速筛选"
                    ) { showServerListEditor() }.first)
                    etSetCard.addView(WarmUiKit.actionButton(
                        activity, R.drawable.ic_refresh, "重新探测 EasyTier 节点", "剔除不可达中继节点"
                    ) {
                        runCoarsePeerScan(autoStartP2pAfter = false)
                        switchTab("overview")
                    }.first)
                    etSetCard.addView(WarmUiKit.actionButton(
                        activity, R.drawable.ic_p2p_bolt, "全部重连 P2P 直连", "立即重新握手全部已绑定主机"
                    ) { startAllHosts() }.first)
                    etSetCard.addView(WarmUiKit.actionButton(
                        activity, R.drawable.ic_stop, "停止全部连接", "断开所有直连会话与后台重试", danger = true
                    ) {
                        stop()
                        show()
                    }.first)
                    col.addView(etSetCard)
                    val noopRefresh: () -> Unit = {}
                    noopRefresh
                },
                gyroProvider = hooks?.gyroProvider ?: WarmUiKit.GyroProvider(
                    getStatusJson = { "{}" },
                    onRescan = {}
                ),
                onExitApp = {
                    if (hooks != null) hooks.onExitApp()
                    else {
                        stop()
                        activity.finish()
                    }
                }
            )
        )
        settingsPage.rootView.visibility = View.GONE
        settingsHandle = settingsPage
        pageSlot.addView(settingsPage.rootView)

        // Bottom 3-Tab Bar: 概览 | 设备 | 设置
        val (bottomBar, painter) = WarmUiKit.buildBottomTabBar(
            activity,
            listOf(
                WarmUiKit.TabSpec("overview", "概览", R.drawable.ic_sunshine_sun),
                WarmUiKit.TabSpec("devices", "设备", R.drawable.ic_screen),
                WarmUiKit.TabSpec("settings", "设置", R.drawable.ic_settings)
            ),
            initialKey = "overview",
            onSelect = { key -> switchTab(key) }
        )
        paintBottomTabs = painter

        shell.addView(pageSlot)
        shell.addView(bottomBar)
        container.addView(shell)
        panelRoot = container
        rootContainer.addView(container)
        rebuildHostCards()
        switchTab("overview")
    }

    private fun buildCompactDirectCard(slot: HostSlot): LinearLayout {
        val card = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            background = roundedBg(Palette.CARD, Palette.LINE, 14)
            setPadding(dp(10), dp(10), dp(10), dp(10))
        }

        // Top row: Name + Edit Rename button + Unbind
        val top = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        top.addView(ImageView(activity).apply {
            setImageResource(R.drawable.ic_pc_host)
            layoutParams = LinearLayout.LayoutParams(dp(20), dp(20)).apply { rightMargin = dp(6) }
        })
        val nameTv = TextView(activity).apply {
            text = slot.label
            textSize = 13f
            setTypeface(Typeface.DEFAULT, Typeface.BOLD)
            setTextColor(Palette.INK)
            maxLines = 1
            ellipsize = TextUtils.TruncateAt.END
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }
        val renameBtn = ImageView(activity).apply {
            setImageResource(R.drawable.ic_edit)
            setColorFilter(Palette.RUST)
            background = pillRipple(Palette.PEACH, 0, radiusDp = 8)
            setPadding(dp(5), dp(5), dp(5), dp(5))
            isClickable = true
            isFocusable = true
            layoutParams = LinearLayout.LayoutParams(dp(24), dp(24)).apply { rightMargin = dp(4) }
            setOnClickListener { promptRenameHost(slot) }
        }
        val removeBtn = TextView(activity).apply {
            text = "解绑"
            textSize = 10f
            setTypeface(Typeface.DEFAULT, Typeface.BOLD)
            setTextColor(Palette.RED)
            background = pillRipple(Palette.RED_BG, Palette.RED_BORDER, radiusDp = 8)
            setPadding(dp(6), dp(3), dp(6), dp(3))
            isClickable = true
            isFocusable = true
            setOnClickListener { confirmUnbindHost(slot) }
        }
        top.addView(nameTv)
        top.addView(renameBtn)
        top.addView(removeBtn)
        card.addView(top)

        // ID & Status Pill row
        val metaRow = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, dp(5), 0, dp(4))
        }
        metaRow.addView(TextView(activity).apply {
            text = "ID: ${slot.hostId.take(10)}"
            textSize = 10f
            typeface = Typeface.MONOSPACE
            setTextColor(Palette.MUTED)
            maxLines = 1
            ellipsize = TextUtils.TruncateAt.END
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        })
        val pill = TextView(activity).apply {
            textSize = 10f
            setTypeface(Typeface.DEFAULT, Typeface.BOLD)
            setPadding(dp(7), dp(2), dp(7), dp(2))
        }
        metaRow.addView(pill)
        card.addView(metaRow)

        val stLine = TextView(activity).apply {
            textSize = 10.5f
            setTextColor(Palette.MUTED)
            maxLines = 2
            ellipsize = TextUtils.TruncateAt.END
            setPadding(0, 0, 0, dp(7))
        }
        card.addView(stLine)

        // Primary streaming button (Smaller size; CLAY/GREEN with WHITE text, never white/light-gray; NO relay button)
        val (enterBtn, enterIcon, enterLabel) = WarmUiKit.compactButton(
            activity,
            R.drawable.ic_screen,
            "等待接通",
            Palette.UNAVAILABLE_BG,
            Palette.WHITE
        ) { enterHostStream(slot) }
        enterBtn.layoutParams = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(6) }
        card.addView(enterBtn)

        // Compact secondary row: Stop/Reconnect + TOTP chip
        val footRow = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val (toggleBtn, toggleIcon, toggleLabel) = WarmUiKit.compactButton(
            activity,
            R.drawable.ic_stop,
            "停止",
            Palette.RED_BG,
            Palette.RED,
            Palette.RED_BORDER
        ) { toggleHostConnection(slot) }
        toggleBtn.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
            rightMargin = dp(5)
        }
        val codePill = TextView(activity).apply {
            text = "----"
            textSize = 10.5f
            typeface = Typeface.create(Typeface.MONOSPACE, Typeface.BOLD)
            setTextColor(Palette.INK)
            gravity = Gravity.CENTER
            background = pillRipple(Palette.OAT, Palette.LINE, radiusDp = 8)
            setPadding(dp(7), dp(6), dp(7), dp(6))
            isClickable = true
            isFocusable = true
            setOnClickListener { copyDynamicCode(slot) }
        }
        footRow.addView(toggleBtn)
        footRow.addView(codePill)
        card.addView(footRow)

        slot.views = HostCardViews(
            card = card,
            nameView = nameTv,
            statusPill = pill,
            statusLine = stLine,
            enterBtn = enterBtn,
            enterIcon = enterIcon,
            enterLabel = enterLabel,
            toggleBtn = toggleBtn,
            toggleIcon = toggleIcon,
            toggleLabel = toggleLabel,
            codePill = codePill
        )
        return card
    }

    private fun rebuildHostCards() {
        devicesCountTitle?.text = "已绑定设备 (${hosts.size})"

        // 1. Rebuild Top Token Card inside Overview Tab
        overviewTokensHolder?.let { tokHolder ->
            tokHolder.removeAllViews()
            overviewCodeViews.clear()
            if (hosts.isEmpty()) {
                tokHolder.addView(TextView(activity).apply {
                    text = "绑定被控电脑后，此处将实时显示每台主机的 8 位动态配对授权码，点击即可复制。"
                    textSize = 12f
                    setTextColor(Palette.MUTED)
                })
            } else {
                hosts.forEachIndexed { idx, slot ->
                    val row = LinearLayout(activity).apply {
                        orientation = LinearLayout.HORIZONTAL
                        gravity = Gravity.CENTER_VERTICAL
                        isClickable = true
                        isFocusable = true
                        background = pillRipple(Palette.CARD, Palette.LINE, radiusDp = 11)
                        setPadding(dp(11), dp(8), dp(11), dp(8))
                        layoutParams = LinearLayout.LayoutParams(
                            ViewGroup.LayoutParams.MATCH_PARENT,
                            ViewGroup.LayoutParams.WRAP_CONTENT
                        ).apply { if (idx < hosts.size - 1) bottomMargin = dp(6) }
                        setOnClickListener { copyDynamicCode(slot) }
                    }
                    val left = LinearLayout(activity).apply {
                        orientation = LinearLayout.VERTICAL
                        layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                    }
                    val nameHint = TextView(activity).apply {
                        text = "${slot.label} · ID ${slot.hostId.take(8)}"
                        textSize = 12f
                        setTypeface(Typeface.DEFAULT, Typeface.BOLD)
                        setTextColor(Palette.INK)
                        maxLines = 1
                        ellipsize = TextUtils.TruncateAt.END
                    }
                    val subHint = TextView(activity).apply {
                        text = "动态授权码 · 点击复制"
                        textSize = 10.5f
                        setTextColor(Palette.MUTED)
                    }
                    left.addView(nameHint)
                    left.addView(subHint)
                    val digits = TextView(activity).apply {
                        text = "---- · ----"
                        textSize = 13f
                        typeface = Typeface.create(Typeface.MONOSPACE, Typeface.BOLD)
                        setTextColor(Palette.RUST)
                        background = roundedBg(Palette.PEACH, 0, 8)
                        setPadding(dp(9), dp(4), dp(9), dp(4))
                    }
                    row.addView(left)
                    row.addView(digits)
                    tokHolder.addView(row)
                    overviewCodeViews[slot.hostId] = digits to subHint
                }
            }
        }

        // 2. Rebuild 2-Per-Row Compact Device Cards inside Devices Tab
        val holder = hostsSection ?: return
        holder.removeAllViews()
        if (hosts.isEmpty()) {
            val emptyCard = LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                background = roundedBg(Palette.CARD, Palette.LINE, 16)
                setPadding(dp(16), dp(16), dp(16), dp(16))
                layoutParams = LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT
                ).apply { bottomMargin = dp(12) }
            }
            emptyCard.addView(TextView(activity).apply {
                text = "尚未绑定任何被控电脑"
                textSize = 15f
                setTypeface(Typeface.DEFAULT, Typeface.BOLD)
                setTextColor(Palette.INK)
            })
            emptyCard.addView(TextView(activity).apply {
                text = "点击上方“扫码添加”可绑定 1 台或多台电脑；连接就绪后由你手动选择进入哪一台的串流画面。"
                textSize = 12.5f
                setTextColor(Palette.MUTED)
                setPadding(0, dp(4), 0, 0)
            })
            holder.addView(emptyCard)
            return
        }

        hosts.chunked(2).forEach { pair ->
            val row = LinearLayout(activity).apply {
                orientation = LinearLayout.HORIZONTAL
                layoutParams = LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT
                ).apply { bottomMargin = dp(8) }
            }
            val firstCard = buildCompactDirectCard(pair[0])
            firstCard.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
                rightMargin = dp(8)
            }
            row.addView(firstCard)
            if (pair.size > 1) {
                val secondCard = buildCompactDirectCard(pair[1])
                secondCard.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                row.addView(secondCard)
            } else {
                row.addView(View(activity).apply {
                    layoutParams = LinearLayout.LayoutParams(0, 1, 1f)
                })
            }
            holder.addView(row)
        }
    }

    private fun applyHostName(slot: HostSlot, newName: String, ts: Long, pushToHost: Boolean) {
        val clean = newName.trim().take(40)
        if (clean.isEmpty()) return
        slot.label = clean
        slot.nameTs = ts
        runCatching {
            val pObj = JSONObject(slot.profileJson)
            pObj.put("name", clean)
            pObj.put("name_ts", ts)
            slot.profileJson = pObj.toString()
        }
        saveHosts()
        slot.views?.nameView?.text = clean
        refreshUi()
        if (pushToHost) {
            runCatching { slot.client?.callAttr("rename", clean, ts) }
        }
    }

    private fun promptRenameHost(slot: HostSlot) {
        val bar = renameBar ?: return
        renameTargetSlot = slot
        renameTargetLabel?.text = "重命名 ${slot.label}（ID: ${slot.hostId.take(10)} · 保存后同步到电脑）"
        renameInput?.setText(slot.label)
        renameInput?.setSelection(slot.label.length)
        bar.visibility = View.VISIBLE
        tabDevices?.smoothScrollTo(0, 0)
        renameInput?.requestFocus()
    }

    private fun finalizeUnbindHost(slot: HostSlot, notifyOffline: Boolean = false) {
        stopHost(slot, clearRetry = true)
        if (activeHostId == slot.hostId) {
            activeHostId = null
            web.loadUrl("about:blank")
        }
        hosts.remove(slot)
        saveHosts()
        rebuildHostCards()
        refreshUi()
        if (notifyOffline) {
            Toast.makeText(
                activity,
                "已从本机移除 ${slot.label}；由于当前离线，如需释放名额请在电脑端点击「解绑」",
                Toast.LENGTH_LONG
            ).show()
        }
    }

    private fun confirmUnbindHost(slot: HostSlot) {
        val online = slot.origin.isNotEmpty() && slot.client != null
        val msg = if (online) {
            "解绑后将立即通知「${slot.label}」释放本机的 P2P 配对名额（最多 2 台手机），并断开本地连接。"
        } else {
            "当前主机离线，本次仅会从本机列表移除。「${slot.label}」端仍会保留占用名额，如需释放名额，建议在电脑在线时解绑或在电脑端手动点击「解绑」。"
        }
        AlertDialog.Builder(activity)
            .setTitle("解绑 ${slot.label}？")
            .setMessage(msg)
            .setPositiveButton("确认解绑") { _, _ ->
                if (!online) {
                    finalizeUnbindHost(slot, notifyOffline = true)
                    return@setPositiveButton
                }
                val clientRef = slot.client
                Thread {
                    val acked = runCatching {
                        clientRef?.callAttr("unbind_self", 1.5)?.toString()?.equals("True", ignoreCase = true) == true
                    }.getOrDefault(false)
                    activity.runOnUiThread {
                        if (activity.isFinishing || activity.isDestroyed) return@runOnUiThread
                        finalizeUnbindHost(slot, notifyOffline = !acked)
                        if (acked) {
                            Toast.makeText(activity, "已通知 ${slot.label} 释放移动端配对名额", Toast.LENGTH_SHORT).show()
                        }
                    }
                }.start()
            }
            .setNegativeButton("取消", null)
            .show()
    }

    private fun openHostWebSettings(slot: HostSlot) {
        if (slot.origin.isEmpty() || slot.launchUrl.isEmpty()) {
            Toast.makeText(activity, "${slot.label} 尚未建立 P2P 直连，请等待握手完成", Toast.LENGTH_SHORT).show()
            return
        }
        activeHostId = slot.hostId
        panelRoot?.visibility = View.GONE
        stopCodeTicker()
        hostHooks?.onPanelVisibility?.invoke(false)
        web.onResume()
        val current = web.url ?: ""
        val targetBase = slot.launchUrl.substringBefore("#")
        if (current.startsWith(slot.origin)) {
            web.evaluateJavascript(
                "try{sessionStorage.setItem('__lp_open_settings__','1');" +
                    "var b=document.querySelector('.open-settings,button[aria-label*=\"Settings\"],button[title*=\"设置\"]');" +
                    "if(b&&!document.querySelector('.settings'))b.click();" +
                    "else if(!document.querySelector('.settings'))location.href='${targetBase}#settings';" +
                    "}catch(e){location.href='${targetBase}#settings';}",
                null
            )
        } else {
            web.loadUrl("${targetBase}#settings")
        }
    }

    private fun enterHostStream(slot: HostSlot) {
        if (slot.origin.isEmpty() || slot.launchUrl.isEmpty()) {
            Toast.makeText(activity, "${slot.label} 尚未建立 P2P 直连，请等待握手完成", Toast.LENGTH_SHORT).show()
            return
        }
        val switching = activeHostId != slot.hostId
        activeHostId = slot.hostId
        panelRoot?.visibility = View.GONE
        stopCodeTicker()
        hostHooks?.onPanelVisibility?.invoke(false)
        web.onResume()
        val current = web.url ?: ""
        if (switching || !current.startsWith(slot.origin)) {
            web.loadUrl(slot.launchUrl)
        }
    }

    private fun toggleHostConnection(slot: HostSlot) {
        if (slot.origin.isNotEmpty() || slot.client != null || slot.autoRetry) {
            stopHost(slot, clearRetry = true)
            if (activeHostId == slot.hostId) {
                activeHostId = null
                web.loadUrl("about:blank")
            }
            slot.status = "已停止 · 点击“重连”可恢复此主机"
            refreshUi()
        } else {
            slot.autoRetry = true
            slot.attempt = 0
            connectHost(slot)
        }
    }

    private fun launchQrScanner() {
        IntentIntegrator(activity).setDesiredBarcodeFormats(IntentIntegrator.QR_CODE)
            .setPrompt("扫描被控主机的手机绑定码（支持连续绑定多台主机）")
            .setBeepEnabled(false)
            .setOrientationLocked(false)
            .initiateScan()
    }

    private fun copyDynamicCode(slot: HostSlot) {
        val raw = runCatching { module.callAttr("code", slot.profileJson).toString() }.getOrDefault("")
        if (raw.isEmpty()) return
        val cm = activity.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
        cm?.setPrimaryClip(ClipData.newPlainText("LumiNoxeCode", raw))
        slot.copyFeedbackUntil = System.currentTimeMillis() + 2200L
        refreshDynamicCodes()
        Toast.makeText(activity, "已复制 ${slot.label} 的 8 位动态码", Toast.LENGTH_SHORT).show()
    }

    private fun refreshDynamicCodes() {
        val now = System.currentTimeMillis()
        hosts.forEach { slot ->
            val raw = runCatching { module.callAttr("code", slot.profileJson).toString() }.getOrDefault("--------")
            val formatted = if (raw.length == 8) "${raw.substring(0, 4)} · ${raw.substring(4)}" else raw
            val copied = now < slot.copyFeedbackUntil
            slot.views?.let { v ->
                v.codePill.text = if (copied) "✓ 已复制" else (if (raw.length == 8) raw else "----")
                v.codePill.setTextColor(if (copied) Palette.GREEN else Palette.INK)
            }
            overviewCodeViews[slot.hostId]?.let { (digitsTv, hintTv) ->
                digitsTv.text = formatted
                if (copied) {
                    hintTv.text = "✓ 已复制到剪贴板"
                    hintTv.setTextColor(Palette.GREEN)
                } else {
                    hintTv.text = "动态授权码 · 点击复制"
                    hintTv.setTextColor(Palette.MUTED)
                }
            }
        }
    }

    private fun startCodeTicker() {
        stopCodeTicker()
        val r = object : Runnable {
            override fun run() {
                if (!isPanelVisible()) return
                refreshDynamicCodes()
                handler.postDelayed(this, 1000L)
            }
        }
        codeTicker = r
        r.run()
    }

    private fun stopCodeTicker() {
        codeTicker?.let { handler.removeCallbacks(it) }
        codeTicker = null
    }

    private fun refreshUi() {
        if (panelRoot == null) return
        val totalHosts = hosts.size
        val connectedCount = hosts.count { it.origin.isNotEmpty() }
        val connectingCount = hosts.count { it.origin.isEmpty() && (it.client != null || it.autoRetry) }

        // Header badge & topology label
        badgeView?.apply {
            when {
                totalHosts == 0 -> {
                    text = "● 未绑定"
                    setTextColor(Palette.MUTED)
                    background = roundedBg(Palette.OAT, Palette.LINE, 99)
                }
                connectedCount > 0 -> {
                    text = "● 已连 $connectedCount/$totalHosts 台"
                    setTextColor(Palette.GREEN)
                    background = roundedBg(Palette.SAGE, 0, 99)
                }
                connectingCount > 0 -> {
                    text = "● 握手中 ($connectingCount)"
                    setTextColor(Palette.RUST)
                    background = roundedBg(Palette.PEACH, 0, 99)
                }
                else -> {
                    text = "● 已暂停"
                    setTextColor(Palette.MUTED)
                    background = roundedBg(Palette.OAT, Palette.LINE, 99)
                }
            }
        }

        pcSummaryLabel?.apply {
            when {
                totalHosts == 0 -> {
                    text = "待绑定"
                    setTextColor(Palette.MUTED)
                    background = roundedBg(Palette.OAT, 0, 99)
                }
                connectedCount > 0 -> {
                    text = "$connectedCount/$totalHosts 台已就绪"
                    setTextColor(Palette.GREEN)
                    background = roundedBg(Palette.SAGE, 0, 99)
                }
                else -> {
                    text = "已绑 $totalHosts 台"
                    setTextColor(Palette.RUST)
                    background = roundedBg(Palette.PEACH, 0, 99)
                }
            }
        }

        // Summary card text
        statusTitleView?.text = when {
            totalHosts == 0 -> "准备添加被控电脑"
            connectedCount > 0 -> "已就绪 $connectedCount 台主机 · 请在下方选择进入哪一台"
            scanInProgress -> "正在探测 EasyTier 公网节点..."
            connectingCount > 0 -> "正在自动握手全部已绑定主机（$totalHosts 台）"
            else -> "已绑定 $totalHosts 台主机（当前已暂停）"
        }
        statusSubView?.text = when {
            totalHosts == 0 -> "支持绑定多台 Windows PC。全部主机并行 P2P 握手，连接成功后不会强行跳转，由你自主点击进入。"
            connectedCount > 0 -> "所有已连接主机的 P2P 通道保持在线；点击某台主机的“进入串流”即可打开对应桌面或游戏。"
            else -> "开启应用期间将持续并行探测局域网与 P2P 通道，任意主机就绪即可在下方点击进入。"
        }

        // VPN alert
        val showVpn = hasActiveVpn() && totalHosts > 0
        vpnAlertBox?.visibility = if (showVpn) View.VISIBLE else View.GONE

        // EasyTier Card
        val totalPeers = configuredPeers.size
        val okProbes = probeResults.filter { it.rttMs != null }.sortedBy { it.rttMs }
        val deadCount = (probeResults.size - okProbes.size).coerceAtLeast(0)
        etEditBtnLabel?.text = "服务器列表 ($totalPeers)"
        etStatusBadge?.apply {
            when {
                scanInProgress -> {
                    text = "● 节点探测中..."
                    setTextColor(Palette.RUST)
                    background = roundedBg(Palette.PEACH, 0, 99)
                }
                probeResults.isEmpty() -> {
                    text = "共 $totalPeers 个"
                    setTextColor(Palette.MUTED)
                    background = roundedBg(Palette.OAT, 0, 99)
                }
                okProbes.isNotEmpty() -> {
                    text = "● 可用 ${okProbes.size}/$totalPeers · ${okProbes.first().rttMs}ms"
                    setTextColor(Palette.GREEN)
                    background = roundedBg(Palette.SAGE, 0, 99)
                }
                else -> {
                    text = "● 0/$totalPeers 不可达"
                    setTextColor(Palette.RED)
                    background = roundedBg(Palette.RED_BG, 0, 99)
                }
            }
        }
        etSummaryText?.text = when {
            scanInProgress -> "正在并行探测 $totalPeers 个 EasyTier 节点连通性，不通节点将自动排除..."
            probeResults.isEmpty() -> "打开应用会自动测速并排除不通节点；点击左侧按钮可批量输入服务器列表"
            okProbes.isNotEmpty() -> {
                val preview = okProbes.take(2).joinToString("  ") {
                    val host = runCatching { URI(it.uri).host ?: it.uri }.getOrDefault(it.uri)
                    "✓ $host(${it.rttMs}ms)"
                }
                val extra = if (okProbes.size > 2) " 等${okProbes.size}个" else ""
                val excluded = if (deadCount > 0) " · 已排除 $deadCount 个不通节点" else " · 全部畅通"
                "$preview$extra$excluded"
            }
            else -> "配置的所有服务器均无法连通 EasyTier 端口（已全部排除），请点击“服务器列表”编辑节点或检查网络"
        }

        // Per-Host Card state updates
        hosts.forEach { slot ->
            val v = slot.views ?: return@forEach
            val isConnected = slot.origin.isNotEmpty()
            val isActive = isConnected && activeHostId == slot.hostId
            val isBusy = slot.client != null || slot.autoRetry

            v.statusLine.text = slot.status
            when {
                isConnected -> {
                    v.statusPill.text = if (isActive) "● 串流中" else "● 已直连"
                    v.statusPill.setTextColor(Palette.GREEN)
                    v.statusPill.background = roundedBg(Palette.SAGE, 0, 99)

                    v.enterBtn.isEnabled = true
                    v.enterBtn.background = pillRipple(if (isActive) Palette.GREEN else Palette.CLAY, 0, radiusDp = 10)
                    v.enterIcon.setColorFilter(Palette.WHITE)
                    v.enterLabel.setTextColor(Palette.WHITE)
                    v.enterLabel.text = if (isActive) "继续串流" else "进入串流"
                }
                isBusy -> {
                    v.statusPill.text = "● 握手中"
                    v.statusPill.setTextColor(Palette.RUST)
                    v.statusPill.background = roundedBg(Palette.PEACH, 0, 99)

                    v.enterBtn.isEnabled = false
                    v.enterBtn.background = pillRipple(Palette.UNAVAILABLE_BG, 0, radiusDp = 10)
                    v.enterIcon.setColorFilter(Palette.WHITE)
                    v.enterLabel.setTextColor(Palette.WHITE)
                    v.enterLabel.text = "等待接通"
                }
                else -> {
                    v.statusPill.text = "● 已停止"
                    v.statusPill.setTextColor(Palette.MUTED)
                    v.statusPill.background = roundedBg(Palette.OAT, 0, 99)

                    v.enterBtn.isEnabled = false
                    v.enterBtn.background = pillRipple(Palette.UNAVAILABLE_BG, 0, radiusDp = 10)
                    v.enterIcon.setColorFilter(Palette.WHITE)
                    v.enterLabel.setTextColor(Palette.WHITE)
                    v.enterLabel.text = "尚未连接"
                }
            }

            if (isConnected || isBusy) {
                v.toggleBtn.background = pillRipple(Palette.RED_BG, Palette.RED_BORDER, radiusDp = 10)
                v.toggleIcon.setImageResource(R.drawable.ic_stop)
                v.toggleIcon.setColorFilter(Palette.RED)
                v.toggleLabel.setTextColor(Palette.RED)
                v.toggleLabel.text = if (isConnected) "断开" else "停止"
            } else {
                v.toggleBtn.background = pillRipple(Palette.OAT, Palette.LINE, radiusDp = 10)
                v.toggleIcon.setImageResource(R.drawable.ic_refresh)
                v.toggleIcon.setColorFilter(Palette.INK)
                v.toggleLabel.setTextColor(Palette.INK)
                v.toggleLabel.text = "重连"
            }
        }

        // Global buttons styling
        primaryScanBtn?.background = pillRipple(
            if (totalHosts == 0) Palette.CLAY else Palette.CARD,
            if (totalHosts == 0) 0 else Palette.LINE,
            radiusDp = 14
        )
        (primaryScanBtn?.getChildAt(0) as? ImageView)?.setColorFilter(if (totalHosts == 0) Palette.WHITE else Palette.INK)
        (primaryScanBtn?.getChildAt(1) as? TextView)?.setTextColor(if (totalHosts == 0) Palette.WHITE else Palette.INK)

        val anyActiveOrRetrying = hosts.any { it.origin.isNotEmpty() || it.client != null || it.autoRetry }
        globalRetryBtn?.visibility = if (totalHosts > 0) View.VISIBLE else View.GONE
        globalStopBtn?.visibility = if (totalHosts > 0) View.VISIBLE else View.GONE
        if (anyActiveOrRetrying) {
            globalStopBtn?.background = pillRipple(Palette.RED_BG, Palette.RED_BORDER, radiusDp = 13)
            globalStopIcon?.setColorFilter(Palette.RED)
            globalStopLabel?.setTextColor(Palette.RED)
            globalStopLabel?.text = "停止全部连接"
        } else {
            globalStopBtn?.background = pillRipple(Palette.OAT, Palette.LINE, radiusDp = 13)
            globalStopIcon?.setColorFilter(Palette.MUTED)
            globalStopLabel?.setTextColor(Palette.MUTED)
            globalStopLabel?.text = "全部已停止"
        }

        refreshDynamicCodes()
    }

    fun show() {
        ensurePanel()
        panelRoot?.visibility = View.VISIBLE
        panelRoot?.bringToFront()
        hostHooks?.onPanelVisibility?.invoke(true)
        if (currentTabKey == "settings") {
            settingsHandle?.refresh()
        }
        refreshUi()
        startCodeTicker()
    }

    fun result(request: Int, result: Int, data: Intent?): Boolean {
        val scan = IntentIntegrator.parseActivityResult(request, result, data) ?: return false
        var addedOrUpdated: HostSlot? = null
        scan.contents?.let { qr ->
            runCatching {
                val value = module.callAttr("bind", qr).toString()
                val pObj = JSONObject(value)
                val hid = pObj.optString("host")
                if (hid.isEmpty()) error("missing host key")
                val ticketName = pObj.optString("name").trim().take(40)
                val existing = hosts.firstOrNull { it.hostId == hid }
                if (existing != null) {
                    stopHost(existing, clearRetry = true)
                    existing.profileJson = value
                    if (ticketName.isNotEmpty() && existing.nameTs == 0L) existing.label = ticketName
                    existing.status = "已重新扫码绑定，准备连接..."
                    addedOrUpdated = existing
                } else {
                    val slot = HostSlot(
                        hostId = hid,
                        label = ticketName.ifEmpty { "电脑主机 ${hosts.size + 1}" },
                        nameTs = 0L,
                        profileJson = value,
                        status = "新主机已绑定，正在发起 P2P 握手..."
                    )
                    hosts.add(slot)
                    addedOrUpdated = slot
                }
                saveHosts()
                rebuildHostCards()
            }.onFailure { Toast.makeText(activity, "手机绑定码无效", Toast.LENGTH_LONG).show() }
        }
        val target = addedOrUpdated
        if (target != null) {
            target.autoRetry = true
            target.attempt = 0
            registerNetworkWatcher()
            connectHost(target)
        } else {
            show()
        }
        return true
    }

    private fun startAllHosts() {
        if (hosts.isEmpty()) {
            show()
            return
        }
        registerNetworkWatcher()
        hosts.forEach { slot ->
            slot.autoRetry = true
            if (slot.client == null && slot.origin.isEmpty()) {
                slot.attempt = 0
                connectHost(slot)
            }
        }
        show()
    }

    private fun scheduleRetry(slot: HostSlot, delayMs: Long) {
        slot.retryRunnable?.let { handler.removeCallbacks(it) }
        val r = Runnable {
            slot.retryRunnable = null
            if (!hosts.contains(slot)) return@Runnable
            if (slot.autoRetry && slot.client == null && slot.origin.isEmpty() && !activity.isFinishing && !activity.isDestroyed) {
                if (probeResults.isNotEmpty() && reachablePeers.isEmpty()) {
                    runCoarsePeerScan(autoStartP2pAfter = true)
                } else {
                    connectHost(slot)
                }
            }
        }
        slot.retryRunnable = r
        handler.postDelayed(r, delayMs)
    }

    private fun stageOverlayAssetsOnce() {
        val overlay = File(activity.filesDir, "overlay").apply { mkdirs() }
        activity.assets.list("").orEmpty().filter { it.endsWith(".js") || it == "manifest.json" }.forEach { name ->
            activity.assets.open(name).use { input ->
                File(overlay, name).outputStream().use { output -> input.copyTo(output) }
            }
        }
    }

    private fun connectHost(slot: HostSlot) {
        if (!hosts.contains(slot) || slot.client != null || slot.origin.isNotEmpty()) return
        slot.retryRunnable?.let { handler.removeCallbacks(it) }
        slot.retryRunnable = null
        slot.attempt += 1
        slot.status = if (slot.attempt <= 1) "正在自动尝试 P2P 直连..." else "正在自动重试 P2P 直连（第 ${slot.attempt} 次）..."
        stageOverlayAssetsOnce()
        val library = activity.applicationInfo.nativeLibraryDir + "/libeasytier_ffi.so"
        val peersToUse = if (probeResults.isNotEmpty()) reachablePeers else configuredPeers
        val peersJson = JSONArray(peersToUse).toString()
        val gen = ++slot.generation
        val deviceName = (android.os.Build.MODEL ?: "").trim().take(40)
        slot.client = module.callAttr(
            "Client",
            slot.profileJson,
            activity.filesDir.absolutePath + "/web",
            library,
            HostCallbacks(slot.hostId, gen),
            peersJson,
            deviceName
        )
        refreshUi()
    }

    private fun stopHost(slot: HostSlot, clearRetry: Boolean) {
        if (clearRetry) slot.autoRetry = false
        slot.retryRunnable?.let { handler.removeCallbacks(it) }
        slot.retryRunnable = null
        slot.generation++
        runCatching { slot.client?.callAttr("stop") }
        slot.client = null
        slot.origin = ""
        slot.launchUrl = ""
    }

    inner class HostCallbacks(private val hostId: String, private val expectedGen: Int) {
        private fun ui(action: (HostSlot) -> Unit) = activity.runOnUiThread {
            val slot = hosts.firstOrNull { it.hostId == hostId } ?: return@runOnUiThread
            if (expectedGen == slot.generation && !activity.isFinishing && !activity.isDestroyed) {
                action(slot)
            }
        }

        fun status(value: String) = ui { slot ->
            Log.i("LumiNoxeDirect", "[${slot.label}] status=$value")
            slot.status = if (slot.autoRetry && slot.attempt > 1 && slot.origin.isEmpty()) {
                "$value（第 ${slot.attempt} 次）"
            } else {
                value
            }
            refreshUi()
        }

        fun connected(url: String) = ui { slot ->
            Log.i("LumiNoxeDirect", "[${slot.label}] connected=${url.substringBefore("/open/")}")
            slot.retryRunnable?.let { handler.removeCallbacks(it) }
            slot.retryRunnable = null
            slot.attempt = 0
            slot.origin = url.substringBefore("/open/") + "/"
            slot.launchUrl = url
            slot.status = "已建立 P2P 直连 · 点击下方“进入此主机串流”"
            // Never auto-enter WebView streaming screen; stay on Host List so user chooses!
            refreshUi()
        }

        fun failed(value: String) = ui { slot ->
            Log.w("LumiNoxeDirect", "[${slot.label}] failed=$value")
            slot.client = null
            slot.origin = ""
            slot.launchUrl = ""
            if (activeHostId == slot.hostId) {
                activeHostId = null
                web.loadUrl("about:blank")
                show()
            }
            if (slot.autoRetry) {
                val delayMs = if (slot.attempt < 3) 2000L else 3000L
                slot.status = "$value · ${delayMs / 1000} 秒后自动重连（第 ${slot.attempt + 1} 次）"
                refreshUi()
                scheduleRetry(slot, delayMs)
            } else {
                slot.status = value
                refreshUi()
            }
        }

        fun approve(device: String): Boolean {
            val latch = CountDownLatch(1)
            var accepted = false
            ui { slot ->
                showApproveOverlay("${slot.label} (${slot.hostId.take(10)})", device, onResult = { allow ->
                    accepted = allow
                    latch.countDown()
                })
            }
            val settled = latch.await(22, TimeUnit.SECONDS)
            activity.runOnUiThread { dismissApproveOverlay() }
            return settled && accepted
        }

        fun renamed(name: String, ts: Long) = ui { slot ->
            val clean = name.trim().take(40)
            if (clean.isNotEmpty() && (ts >= slot.nameTs || slot.nameTs == 0L)) {
                applyHostName(slot, clean, ts, pushToHost = false)
            }
        }
    }

    private fun showApproveOverlay(hostLabel: String, device: String, onResult: (Boolean) -> Unit) {
        dismissApproveOverlay()
        var done = false
        val finish = { allow: Boolean ->
            if (!done) {
                done = true
                dismissApproveOverlay()
                onResult(allow)
            }
        }
        val scrim = FrameLayout(activity).apply {
            setBackgroundColor(Color.argb(145, 41, 40, 36))
            isClickable = true
            isFocusable = true
            layoutParams = FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
        }
        val card = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            background = roundedBg(Palette.CARD, Palette.LINE, 18)
            setPadding(dp(20), dp(20), dp(20), dp(20))
            elevation = dp(8).toFloat()
            layoutParams = FrameLayout.LayoutParams(
                dp(360).coerceAtMost(activity.resources.displayMetrics.widthPixels - dp(36)),
                ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.CENTER
            )
        }
        val head = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        head.addView(ImageView(activity).apply {
            setImageResource(R.drawable.ic_sunshine_sun)
            layoutParams = LinearLayout.LayoutParams(dp(24), dp(24)).apply { rightMargin = dp(8) }
        })
        head.addView(TextView(activity).apply {
            text = "允许电脑连接 $hostLabel？"
            textSize = 17.5f
            typeface = Typeface.create(Typeface.SERIF, Typeface.BOLD)
            setTextColor(Palette.INK)
        })
        card.addView(head)

        card.addView(TextView(activity).apply {
            text = "设备公钥前缀  $device"
            textSize = 12.5f
            typeface = Typeface.MONOSPACE
            setTextColor(Palette.INK)
            background = roundedBg(Palette.OAT, Palette.LINE, 10)
            setPadding(dp(10), dp(7), dp(10), dp(7))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(12); bottomMargin = dp(8) }
        })
        card.addView(TextView(activity).apply {
            text = "仅在你主动发起此次连接时点击“签名允许”。"
            textSize = 13f
            setTextColor(Palette.MUTED)
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(16) }
        })

        val btnRow = LinearLayout(activity).apply { orientation = LinearLayout.HORIZONTAL }
        val (denyBtn, _, _) = makeActionButton(
            R.drawable.ic_stop, "拒绝", Palette.OAT, Palette.LINE, Palette.INK, 12
        ) { finish(false) }
        denyBtn.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
            rightMargin = dp(8)
        }
        val (allowBtn, _, _) = makeActionButton(
            R.drawable.ic_p2p_bolt, "签名允许", Palette.CLAY, 0, Palette.WHITE, 12
        ) { finish(true) }
        allowBtn.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        btnRow.addView(denyBtn)
        btnRow.addView(allowBtn)
        card.addView(btnRow)

        scrim.addView(card)
        approvalOverlay = scrim
        rootContainer.addView(scrim)
        handler.postDelayed({ finish(false) }, 20000L)
    }

    private fun dismissApproveOverlay() {
        approvalOverlay?.let { v -> (v.parent as? ViewGroup)?.removeView(v) }
        approvalOverlay = null
    }

    private fun showServerListEditor() {
        dismissServerEditor()
        val scrim = FrameLayout(activity).apply {
            setBackgroundColor(Color.argb(145, 41, 40, 36))
            isClickable = true
            isFocusable = true
            layoutParams = FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
            setOnClickListener { dismissServerEditor() }
        }
        val scroll = ScrollView(activity).apply {
            layoutParams = FrameLayout.LayoutParams(
                dp(430).coerceAtMost(activity.resources.displayMetrics.widthPixels - dp(24)),
                ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.CENTER
            )
        }
        val card = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            isClickable = true
            background = roundedBg(Palette.CARD, Palette.LINE, 18)
            setPadding(dp(18), dp(18), dp(18), dp(16))
            elevation = dp(8).toFloat()
        }
        val head = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 0, 0, dp(8))
        }
        head.addView(ImageView(activity).apply {
            setImageResource(R.drawable.ic_sunshine_sun)
            layoutParams = LinearLayout.LayoutParams(dp(22), dp(22)).apply { rightMargin = dp(8) }
        })
        head.addView(TextView(activity).apply {
            text = "EasyTier 服务器列表"
            textSize = 18f
            typeface = Typeface.create(Typeface.SERIF, Typeface.BOLD)
            setTextColor(Palette.INK)
        })
        card.addView(head)

        card.addView(TextView(activity).apply {
            text = "可批量粘贴多个节点地址（每行或空格/逗号分隔，支持 tcp://、udp://、ws://、wss://）。保存后自动执行连通性预检，仅保留可达节点参与 P2P 握手。"
            textSize = 12f
            setTextColor(Palette.MUTED)
            setPadding(0, 0, 0, dp(10))
        })

        if (probeResults.isNotEmpty()) {
            val reportBox = LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                background = roundedBg(Palette.PAPER, Palette.LINE, 12)
                setPadding(dp(10), dp(8), dp(10), dp(8))
                layoutParams = LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT
                ).apply { bottomMargin = dp(10) }
            }
            val okFirst = probeResults.sortedWith(compareBy<PeerProbe> { it.rttMs == null }.thenBy { it.rttMs ?: Int.MAX_VALUE })
            val previewText = okFirst.take(12).joinToString("\n") { p ->
                if (p.rttMs != null) "✓  ${p.uri}  (${p.rttMs}ms)" else "✗  ${p.uri}  (不可达·已排除)"
            } + if (okFirst.size > 12) "\n... 共 ${okFirst.size} 个节点" else ""
            reportBox.addView(TextView(activity).apply {
                text = previewText
                textSize = 11f
                typeface = Typeface.MONOSPACE
                setTextColor(Palette.INK)
            })
            card.addView(reportBox)
        }

        val input = EditText(activity).apply {
            setText(configuredPeers.joinToString("\n"))
            hint = "tcp://et-cn-02.kivotos.online:11010\nudp://example.com:11010"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_VARIATION_URI
            typeface = Typeface.MONOSPACE
            textSize = 12.5f
            setTextColor(Palette.INK)
            setHintTextColor(Palette.MUTED)
            minLines = 6
            maxLines = 10
            gravity = Gravity.TOP or Gravity.START
            isVerticalScrollBarEnabled = true
            background = roundedBg(Palette.PAPER, Palette.LINE, 12)
            setPadding(dp(12), dp(10), dp(12), dp(10))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(12) }
        }
        card.addView(input)

        val (saveBtn, _, _) = makeActionButton(
            R.drawable.ic_p2p_bolt,
            "保存并探测节点",
            Palette.CLAY,
            0,
            Palette.WHITE,
            13
        ) {
            val parsed = parsePeerLines(input.text?.toString() ?: "")
            if (parsed.isEmpty()) {
                Toast.makeText(activity, "请输入至少一个有效的 EasyTier 服务器地址", Toast.LENGTH_SHORT).show()
                return@makeActionButton
            }
            savePeers(parsed)
            dismissServerEditor()
            val shouldRestartAll = hosts.any { it.autoRetry && it.origin.isEmpty() }
            hosts.filter { it.autoRetry && it.origin.isEmpty() }.forEach { slot ->
                stopHost(slot, clearRetry = false)
            }
            runCoarsePeerScan(autoStartP2pAfter = shouldRestartAll)
        }
        saveBtn.layoutParams = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(8) }
        card.addView(saveBtn)

        val bottomRow = LinearLayout(activity).apply { orientation = LinearLayout.HORIZONTAL }
        val (resetBtn, _, _) = makeActionButton(
            R.drawable.ic_refresh, "恢复默认", Palette.OAT, Palette.LINE, Palette.INK, 12
        ) {
            input.setText(defaultPeers.joinToString("\n"))
        }
        resetBtn.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
            rightMargin = dp(8)
        }
        val (cancelBtn, _, _) = makeActionButton(
            R.drawable.ic_stop, "取消", Palette.PAPER, Palette.LINE, Palette.MUTED, 12
        ) { dismissServerEditor() }
        cancelBtn.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        bottomRow.addView(resetBtn)
        bottomRow.addView(cancelBtn)
        card.addView(bottomRow)

        scroll.addView(card)
        scrim.addView(scroll)
        serverEditorOverlay = scrim
        rootContainer.addView(scrim)
    }

    private fun dismissServerEditor() {
        serverEditorOverlay?.let { v -> (v.parent as? ViewGroup)?.removeView(v) }
        serverEditorOverlay = null
    }

    private fun registerNetworkWatcher() {
        if (netCallback != null) return
        runCatching {
            val cm = activity.getSystemService(ConnectivityManager::class.java) ?: return
            val cb = object : ConnectivityManager.NetworkCallback() {
                override fun onAvailable(network: Network) {
                    handler.post {
                        hosts.filter { it.autoRetry && it.client == null && it.retryRunnable != null && it.origin.isEmpty() }
                            .forEach { scheduleRetry(it, 250L) }
                    }
                }
            }
            cm.registerDefaultNetworkCallback(cb)
            netCallback = cb
        }
    }

    private fun unregisterNetworkWatcher() {
        val cb = netCallback ?: return
        runCatching {
            val cm = activity.getSystemService(ConnectivityManager::class.java)
            cm?.unregisterNetworkCallback(cb)
        }
        netCallback = null
    }

    private fun hasActiveVpn(): Boolean {
        return runCatching {
            val cm = activity.getSystemService(ConnectivityManager::class.java) ?: return false
            val active = cm.activeNetwork ?: return false
            val caps = cm.getNetworkCapabilities(active) ?: return false
            caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN)
        }.getOrDefault(false)
    }

    fun detachPanel() {
        panelRoot?.let { (it.parent as? ViewGroup)?.removeView(it) }
        panelRoot = null
        tabOverview = null
        tabDevices = null
        settingsHandle = null
        paintBottomTabs = null
        overviewTokensHolder = null
        overviewCodeViews.clear()
        hostsSection = null
    }

    fun stop() {
        unregisterNetworkWatcher()
        stopCodeTicker()
        dismissApproveOverlay()
        dismissServerEditor()
        hosts.forEach { slot ->
            stopHost(slot, clearRetry = true)
            slot.status = "已停止自动重试"
        }
        activeHostId = null
        web.loadUrl("about:blank")
        refreshUi()
    }
}
