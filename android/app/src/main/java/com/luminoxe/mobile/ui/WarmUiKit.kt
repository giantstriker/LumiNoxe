package com.luminoxe.mobile.ui

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.text.InputType
import android.text.TextUtils
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import com.luminoxe.mobile.R
import org.json.JSONObject

object WarmPalette {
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
    val RELAY_BG = Color.parseColor("#8F6450") // Secondary muted warm sienna (for relay stream buttons)
    val UNAVAILABLE_BG = Color.parseColor("#8E8981") // Muted warm charcoal (never white or light-gray)
    val WHITE = Color.parseColor("#FFFEFA")
}

object WarmUiKit {

    fun dp(ctx: Context, v: Int): Int = (v * ctx.resources.displayMetrics.density).toInt()

    fun roundedBg(
        ctx: Context,
        fill: Int,
        stroke: Int = 0,
        radiusDp: Int = 14,
        strokeDp: Int = 1
    ): GradientDrawable {
        return GradientDrawable().apply {
            cornerRadius = dp(ctx, radiusDp).toFloat()
            setColor(fill)
            if (stroke != 0) setStroke(dp(ctx, strokeDp).coerceAtLeast(1), stroke)
        }
    }

    fun pillRipple(
        ctx: Context,
        fill: Int,
        stroke: Int = 0,
        rippleColor: Int = Color.parseColor("#24D97757"),
        radiusDp: Int = 13
    ): RippleDrawable {
        return RippleDrawable(
            ColorStateList.valueOf(rippleColor),
            roundedBg(ctx, fill, stroke, radiusDp),
            roundedBg(ctx, Color.WHITE, 0, radiusDp)
        )
    }

    fun statusBadge(
        ctx: Context,
        text: String,
        fill: Int = WarmPalette.OAT,
        fg: Int = WarmPalette.MUTED,
        stroke: Int = 0
    ): TextView {
        return TextView(ctx).apply {
            this.text = text
            textSize = 11f
            setTypeface(Typeface.DEFAULT, Typeface.BOLD)
            setTextColor(fg)
            background = roundedBg(ctx, fill, stroke, 99)
            setPadding(dp(ctx, 9), dp(ctx, 4), dp(ctx, 9), dp(ctx, 4))
        }
    }

    fun actionButton(
        ctx: Context,
        iconRes: Int,
        title: String,
        sub: String = "",
        primary: Boolean = false,
        secondaryWarm: Boolean = false,
        danger: Boolean = false,
        active: Boolean = false,
        radiusDp: Int = 13,
        onClick: () -> Unit
    ): Triple<LinearLayout, ImageView, TextView> {
        val fill = when {
            primary -> WarmPalette.CLAY
            secondaryWarm -> WarmPalette.RELAY_BG
            active -> WarmPalette.SAGE
            danger -> WarmPalette.RED_BG
            else -> WarmPalette.PAPER
        }
        val stroke = when {
            primary || secondaryWarm -> 0
            active -> Color.parseColor("#91AC99")
            danger -> WarmPalette.RED_BORDER
            else -> WarmPalette.LINE
        }
        val fg = when {
            primary || secondaryWarm -> WarmPalette.WHITE
            active -> WarmPalette.GREEN
            danger -> WarmPalette.RED
            else -> WarmPalette.INK
        }
        val btn = LinearLayout(ctx).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            isClickable = true
            isFocusable = true
            background = pillRipple(ctx, fill, stroke, radiusDp = radiusDp)
            elevation = if (primary) dp(ctx, 2).toFloat() else 0f
            setPadding(dp(ctx, 13), dp(ctx, 11), dp(ctx, 13), dp(ctx, 11))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(ctx, 8) }
            setOnClickListener { onClick() }
        }
        val iv = ImageView(ctx).apply {
            setImageResource(iconRes)
            setColorFilter(fg)
            layoutParams = LinearLayout.LayoutParams(dp(ctx, 18), dp(ctx, 18)).apply {
                rightMargin = dp(ctx, 10)
            }
        }
        val col = LinearLayout(ctx).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }
        val tv = TextView(ctx).apply {
            text = title
            textSize = 13.5f
            setTypeface(Typeface.DEFAULT, Typeface.BOLD)
            setTextColor(fg)
            maxLines = 1
            ellipsize = TextUtils.TruncateAt.END
        }
        col.addView(tv)
        if (sub.isNotEmpty()) {
            col.addView(TextView(ctx).apply {
                text = sub
                textSize = 11f
                setTextColor(if (primary || secondaryWarm) Color.argb(225, 255, 254, 250) else WarmPalette.MUTED)
                maxLines = 2
                ellipsize = TextUtils.TruncateAt.END
            })
        }
        btn.addView(iv)
        btn.addView(col)
        return Triple(btn, iv, tv)
    }

    /** Smaller button tailored for 2-column compact device cards. */
    fun compactButton(
        ctx: Context,
        iconRes: Int,
        label: String,
        fill: Int,
        fg: Int,
        stroke: Int = 0,
        onClick: () -> Unit
    ): Triple<LinearLayout, ImageView, TextView> {
        val btn = LinearLayout(ctx).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            isClickable = true
            isFocusable = true
            background = pillRipple(ctx, fill, stroke, radiusDp = 10)
            setPadding(dp(ctx, 8), dp(ctx, 7), dp(ctx, 8), dp(ctx, 7))
            setOnClickListener { onClick() }
        }
        val iv = ImageView(ctx).apply {
            setImageResource(iconRes)
            setColorFilter(fg)
            layoutParams = LinearLayout.LayoutParams(dp(ctx, 13), dp(ctx, 13)).apply {
                rightMargin = dp(ctx, 5)
            }
        }
        val tv = TextView(ctx).apply {
            text = label
            textSize = 11.5f
            setTypeface(Typeface.DEFAULT, Typeface.BOLD)
            setTextColor(fg)
            maxLines = 1
            ellipsize = TextUtils.TruncateAt.END
        }
        btn.addView(iv)
        btn.addView(tv)
        return Triple(btn, iv, tv)
    }

    fun sectionCard(ctx: Context, bottomMarginDp: Int = 12): LinearLayout {
        return LinearLayout(ctx).apply {
            orientation = LinearLayout.VERTICAL
            background = roundedBg(ctx, WarmPalette.CARD, WarmPalette.LINE, 16)
            setPadding(dp(ctx, 14), dp(ctx, 13), dp(ctx, 14), dp(ctx, 12))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(ctx, bottomMarginDp) }
        }
    }

    fun copyToClipboard(ctx: Context, label: String, text: String) {
        val cm = ctx.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
        cm?.setPrimaryClip(ClipData.newPlainText(label, text))
        Toast.makeText(ctx, "已复制到剪贴板", Toast.LENGTH_SHORT).show()
    }

    data class TabSpec(val key: String, val label: String, val iconRes: Int)

    /** Shared 3-tab bottom bar (概览 | 设备 | 设置) switching real pages across both APKs. */
    fun buildBottomTabBar(
        ctx: Context,
        tabs: List<TabSpec>,
        initialKey: String,
        onSelect: (String) -> Unit
    ): Pair<LinearLayout, (String) -> Unit> {
        val wrapper = LinearLayout(ctx).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(WarmPalette.CARD)
            elevation = dp(ctx, 6).toFloat()
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            )
        }
        wrapper.addView(View(ctx).apply {
            setBackgroundColor(WarmPalette.LINE)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(ctx, 1).coerceAtLeast(1))
        })
        val row = LinearLayout(ctx).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(ctx, 10), dp(ctx, 7), dp(ctx, 10), dp(ctx, 9))
        }
        val holders = mutableMapOf<String, Triple<LinearLayout, ImageView, TextView>>()
        var current = initialKey

        fun paint(activeKey: String) {
            current = activeKey
            holders.forEach { (key, triple) ->
                val active = key == activeKey
                val (btn, iv, tv) = triple
                btn.background = pillRipple(
                    ctx,
                    if (active) WarmPalette.PEACH else Color.TRANSPARENT,
                    if (active) Color.parseColor("#EAD2C5") else 0,
                    radiusDp = 12
                )
                val fg = if (active) WarmPalette.RUST else WarmPalette.MUTED
                iv.setColorFilter(fg)
                tv.setTextColor(fg)
                tv.setTypeface(Typeface.DEFAULT, if (active) Typeface.BOLD else Typeface.NORMAL)
            }
        }

        tabs.forEachIndexed { idx, spec ->
            val btn = LinearLayout(ctx).apply {
                orientation = LinearLayout.VERTICAL
                gravity = Gravity.CENTER
                isClickable = true
                isFocusable = true
                setPadding(dp(ctx, 6), dp(ctx, 6), dp(ctx, 6), dp(ctx, 6))
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
                    if (idx < tabs.size - 1) rightMargin = dp(ctx, 6)
                }
                setOnClickListener {
                    paint(spec.key)
                    onSelect(spec.key)
                }
            }
            val iv = ImageView(ctx).apply {
                setImageResource(spec.iconRes)
                layoutParams = LinearLayout.LayoutParams(dp(ctx, 18), dp(ctx, 18)).apply {
                    bottomMargin = dp(ctx, 2)
                }
            }
            val tv = TextView(ctx).apply {
                text = spec.label
                textSize = 11.5f
                maxLines = 1
            }
            btn.addView(iv)
            btn.addView(tv)
            holders[spec.key] = Triple(btn, iv, tv)
            row.addView(btn)
        }
        wrapper.addView(row)
        paint(initialKey)
        return wrapper to ::paint
    }

    data class UrlConfig(
        val getSavedUrl: () -> String,
        val onSaveAndConnect: (String) -> Boolean
    )

    data class P2pProvider(
        val isConnected: () -> Boolean,
        val getNatLabel: () -> String,
        val getStatusJson: () -> String,
        val onReconnect: (() -> Unit)? = null
    )

    data class GyroProvider(
        val getStatusJson: () -> String,
        val onRescan: () -> Unit
    )

    data class ModeConfig(
        val getActiveMode: () -> String,
        val onSelectMode: (String) -> Unit
    )

    data class SettingsConfig(
        val title: String,
        val subtitle: String,
        val modeConfig: ModeConfig? = null,
        val getOrientPref: () -> String,
        val onSetOrientPref: (String) -> Unit,
        val getScreenFillMode: (() -> String)? = null,
        val onSetScreenFillMode: ((String) -> Unit)? = null,
        val onReloadPage: (() -> Unit)? = null,
        val urlConfig: UrlConfig? = null,
        val buildExtraCards: ((LinearLayout) -> () -> Unit)? = null,
        val p2pProvider: P2pProvider? = null,
        val gyroProvider: GyroProvider,
        val onExitApp: () -> Unit
    )

    class SettingsPageHandle(
        val rootView: ScrollView,
        private val refreshFn: () -> Unit
    ) {
        fun refresh() = refreshFn()
    }

    /**
     * Inline Settings page reused identically by both LumiNoxe and LumiNoxe-Direct APKs.
     * Contains ALL settings & diagnostic controls directly on-page (never hidden behind popups).
     */
    fun buildUnifiedSettingsPage(ctx: Context, cfg: SettingsConfig): SettingsPageHandle {
        val scroll = ScrollView(ctx).apply {
            setBackgroundColor(WarmPalette.PAPER)
            isFillViewport = true
            layoutParams = FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
        }
        val outer = FrameLayout(ctx).apply {
            setPadding(dp(ctx, 16), dp(ctx, 20), dp(ctx, 16), dp(ctx, 26))
        }
        val column = LinearLayout(ctx).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = FrameLayout.LayoutParams(
                dp(ctx, 480).coerceAtMost(ctx.resources.displayMetrics.widthPixels - dp(ctx, 24)),
                ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.CENTER_HORIZONTAL or Gravity.TOP
            )
        }

        // Header
        val head = LinearLayout(ctx).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(ctx, 2), 0, dp(ctx, 2), dp(ctx, 14))
        }
        head.addView(ImageView(ctx).apply {
            setImageResource(R.drawable.ic_sunshine_sun)
            layoutParams = LinearLayout.LayoutParams(dp(ctx, 30), dp(ctx, 30)).apply { rightMargin = dp(ctx, 10) }
        })
        val titleCol = LinearLayout(ctx).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }
        titleCol.addView(TextView(ctx).apply {
            text = cfg.title
            textSize = 20f
            typeface = Typeface.create(Typeface.SERIF, Typeface.BOLD)
            setTextColor(WarmPalette.INK)
        })
        titleCol.addView(TextView(ctx).apply {
            text = cfg.subtitle
            textSize = 12f
            setTextColor(WarmPalette.MUTED)
        })
        head.addView(titleCol)
        column.addView(head)

        // 0. Unified Running Mode Switcher (full dual-mode builds only)
        var refreshMode: (() -> Unit)? = null
        cfg.modeConfig?.let { mcfg ->
            val modeCard = sectionCard(ctx)
            modeCard.addView(TextView(ctx).apply {
                text = "连接工作模式"
                textSize = 14.5f
                setTypeface(Typeface.DEFAULT, Typeface.BOLD)
                setTextColor(WarmPalette.INK)
            })
            modeCard.addView(TextView(ctx).apply {
                text = "按需懒加载切换引擎，未启用的模式不占用后台资源"
                textSize = 11.5f
                setTextColor(WarmPalette.MUTED)
                setPadding(0, dp(ctx, 2), 0, dp(ctx, 10))
            })
            val modeOpts = listOf(
                "hub" to ("Hub 云网关模式" to "登录自建 Hub，支持自动 NAT 穿透与云中转回退"),
                "direct" to ("Direct 无中心直连模式" to "无需中心服务器，扫码绑定 + 动态口令直连主机")
            )
            val modeRows = mutableMapOf<String, Triple<LinearLayout, ImageView, TextView>>()
            lateinit var doRefreshMode: () -> Unit
            doRefreshMode = {
                val cur = mcfg.getActiveMode()
                modeOpts.forEach { (value, pair) ->
                    val active = cur == value
                    val triple = modeRows[value] ?: return@forEach
                    val (btn, iv, tv) = triple
                    val fill = if (active) WarmPalette.PEACH else WarmPalette.PAPER
                    val stroke = if (active) WarmPalette.CLAY else WarmPalette.LINE
                    val fg = if (active) WarmPalette.RUST else WarmPalette.INK
                    btn.background = pillRipple(ctx, fill, stroke, radiusDp = 12)
                    iv.setColorFilter(fg)
                    tv.setTextColor(fg)
                    tv.text = if (active) "● 当前 · ${pair.first}" else pair.first
                }
            }
            modeOpts.forEach { (value, pair) ->
                val iconRes = if (value == "hub") R.drawable.ic_globe else R.drawable.ic_p2p_bolt
                val triple = actionButton(ctx, iconRes, pair.first, pair.second) {
                    if (mcfg.getActiveMode() != value) {
                        mcfg.onSelectMode(value)
                    }
                    doRefreshMode()
                }
                modeRows[value] = triple
                modeCard.addView(triple.first)
            }
            refreshMode = doRefreshMode
            column.addView(modeCard)
        }

        // 1. Screen Orientation inline buttons (NO modal popup)
        val orientCard = sectionCard(ctx)
        orientCard.addView(TextView(ctx).apply {
            text = "屏幕方向设置"
            textSize = 14.5f
            setTypeface(Typeface.DEFAULT, Typeface.BOLD)
            setTextColor(WarmPalette.INK)
        })
        orientCard.addView(TextView(ctx).apply {
            text = "点选后立即生效，无需弹窗确认"
            textSize = 11.5f
            setTextColor(WarmPalette.MUTED)
            setPadding(0, dp(ctx, 2), 0, dp(ctx, 10))
        })
        val orientOpts = listOf(
            "auto" to ("串流自动横屏（推荐）" to "大厅自适应，进入游戏自动横屏"),
            "landscape" to ("始终锁定横屏" to "所有页面保持横向显示"),
            "portrait" to ("始终锁定竖屏" to "所有页面保持纵向显示")
        )
        val orientRows = mutableMapOf<String, Triple<LinearLayout, ImageView, TextView>>()
        lateinit var refreshOrient: () -> Unit
        refreshOrient = {
            val cur = cfg.getOrientPref()
            orientOpts.forEach { (value, pair) ->
                val active = cur == value
                val triple = orientRows[value] ?: return@forEach
                val (btn, iv, tv) = triple
                val fill = if (active) WarmPalette.SAGE else WarmPalette.PAPER
                val stroke = if (active) Color.parseColor("#91AC99") else WarmPalette.LINE
                val fg = if (active) WarmPalette.GREEN else WarmPalette.INK
                btn.background = pillRipple(ctx, fill, stroke, radiusDp = 12)
                iv.setColorFilter(fg)
                tv.setTextColor(fg)
                tv.text = if (active) "✓ ${pair.first}" else pair.first
            }
        }
        orientOpts.forEach { (value, pair) ->
            val triple = actionButton(ctx, R.drawable.ic_screen, pair.first, pair.second) {
                cfg.onSetOrientPref(value)
                refreshOrient()
            }
            orientRows[value] = triple
            orientCard.addView(triple.first)
        }
        column.addView(orientCard)

        // 1b. Optional Screen Fill Mode (Anti-Black-Bar full bleed vs cover vs original)
        var refreshFill: (() -> Unit)? = null
        val getFillFn = cfg.getScreenFillMode
        val setFillFn = cfg.onSetScreenFillMode
        if (getFillFn != null && setFillFn != null) {
            val fillCard = sectionCard(ctx)
            fillCard.addView(TextView(ctx).apply {
                text = "防黑边画面适配"
                textSize = 14.5f
                setTypeface(Typeface.DEFAULT, Typeface.BOLD)
                setTextColor(WarmPalette.INK)
            })
            fillCard.addView(TextView(ctx).apply {
                text = "消除 20:9 / 21:9 全面屏两侧黑边（串流侧边栏也可随时切换）"
                textSize = 11.5f
                setTextColor(WarmPalette.MUTED)
                setPadding(0, dp(ctx, 2), 0, dp(ctx, 10))
            })
            val fillOpts = listOf(
                "fill" to ("铺满屏幕（无黑边 · 推荐）" to "自适应全面屏铺满显示，触控坐标 1:1 精准"),
                "cover" to ("等比裁切（无黑边 · 略裁边缘）" to "保持画面原始比例填满屏幕，边缘轻微裁切"),
                "contain" to ("原始比例（保留黑边）" to "保持 16:9 原始比例，两侧保留传统黑边")
            )
            val fillRows = mutableMapOf<String, Triple<LinearLayout, ImageView, TextView>>()
            lateinit var doRefreshFill: () -> Unit
            doRefreshFill = {
                val cur = getFillFn()
                fillOpts.forEach { (value, pair) ->
                    val active = cur == value
                    val triple = fillRows[value] ?: return@forEach
                    val (btn, iv, tv) = triple
                    val fill = if (active) WarmPalette.SAGE else WarmPalette.PAPER
                    val stroke = if (active) Color.parseColor("#91AC99") else WarmPalette.LINE
                    val fg = if (active) WarmPalette.GREEN else WarmPalette.INK
                    btn.background = pillRipple(ctx, fill, stroke, radiusDp = 12)
                    iv.setColorFilter(fg)
                    tv.setTextColor(fg)
                    tv.text = if (active) "✓ ${pair.first}" else pair.first
                }
            }
            fillOpts.forEach { (value, pair) ->
                val triple = actionButton(ctx, R.drawable.ic_screen, pair.first, pair.second) {
                    setFillFn(value)
                    doRefreshFill()
                }
                fillRows[value] = triple
                fillCard.addView(triple.first)
            }
            refreshFill = doRefreshFill
            column.addView(fillCard)
        }

        // 2. Optional Server URL inline editor (LumiNoxe Cloud/LAN entry)
        var refreshUrl: (() -> Unit)? = null
        cfg.urlConfig?.let { ucfg ->
            val urlCard = sectionCard(ctx)
            urlCard.addView(TextView(ctx).apply {
                text = "串流服务器网址"
                textSize = 14.5f
                setTypeface(Typeface.DEFAULT, Typeface.BOLD)
                setTextColor(WarmPalette.INK)
            })
            urlCard.addView(TextView(ctx).apply {
                text = "支持公网 HTTPS 域名或局域网 IP:端口，直接在此修改连接"
                textSize = 11.5f
                setTextColor(WarmPalette.MUTED)
                setPadding(0, dp(ctx, 2), 0, dp(ctx, 8))
            })
            val input = EditText(ctx).apply {
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
                hint = "https://example.com 或 192.168.1.100:8091"
                setText(ucfg.getSavedUrl())
                setSingleLine(true)
                setTextColor(WarmPalette.INK)
                setHintTextColor(WarmPalette.MUTED)
                textSize = 13.5f
                background = roundedBg(ctx, WarmPalette.PAPER, WarmPalette.LINE, 11)
                setPadding(dp(ctx, 12), dp(ctx, 9), dp(ctx, 12), dp(ctx, 9))
                layoutParams = LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT
                ).apply { bottomMargin = dp(ctx, 8) }
            }
            val errTv = TextView(ctx).apply {
                textSize = 11.5f
                setTextColor(WarmPalette.RED)
                visibility = View.GONE
                setPadding(0, 0, 0, dp(ctx, 6))
            }
            urlCard.addView(input)
            urlCard.addView(errTv)

            val (connBtn, _, _) = actionButton(
                ctx, R.drawable.ic_globe, "连接并切换网址", "保存新地址并立即载入", primary = true
            ) {
                val ok = ucfg.onSaveAndConnect(input.text?.toString() ?: "")
                if (ok) {
                    errTv.visibility = View.GONE
                } else {
                    errTv.text = "请输入有效的服务器地址"
                    errTv.visibility = View.VISIBLE
                }
            }
            urlCard.addView(connBtn)
            cfg.onReloadPage?.let { reloadFn ->
                val (relBtn, _, _) = actionButton(
                    ctx, R.drawable.ic_refresh, "强制刷新当前页面", "重新载入主页状态或网页视图"
                ) { reloadFn() }
                urlCard.addView(relBtn)
            }
            column.addView(urlCard)
            refreshUrl = {
                val saved = ucfg.getSavedUrl()
                if (!input.hasFocus() && saved.isNotEmpty() && input.text?.toString() != saved) {
                    input.setText(saved)
                }
            }
        }

        // 3. Optional caller-specific extra settings cards (e.g. Direct EasyTier / Web appearance)
        val refreshExtra = cfg.buildExtraCards?.invoke(column)

        // 4. Optional Local P2P Helper Inline Diagnostics Card
        var refreshP2p: (() -> Unit)? = null
        cfg.p2pProvider?.let { p2p ->
            val p2pCard = sectionCard(ctx)
            val p2pHead = LinearLayout(ctx).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(0, 0, 0, dp(ctx, 8))
            }
            p2pHead.addView(TextView(ctx).apply {
                text = "本机 P2P 协同穿透助手"
                textSize = 14.5f
                setTypeface(Typeface.DEFAULT, Typeface.BOLD)
                setTextColor(WarmPalette.INK)
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            })
            val p2pBadge = statusBadge(ctx, "● 待连接")
            p2pHead.addView(p2pBadge)
            p2pCard.addView(p2pHead)

            val jsonBox = TextView(ctx).apply {
                textSize = 11f
                typeface = Typeface.MONOSPACE
                setTextColor(WarmPalette.INK)
                background = roundedBg(ctx, WarmPalette.PAPER, WarmPalette.LINE, 11)
                setPadding(dp(ctx, 11), dp(ctx, 9), dp(ctx, 11), dp(ctx, 9))
                visibility = View.GONE
                layoutParams = LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT
                ).apply { bottomMargin = dp(ctx, 8) }
            }

            fun prettyP2p(): String {
                val raw = p2p.getStatusJson()
                return try { JSONObject(raw).toString(2) } catch (_: Throwable) { raw }
            }

            refreshP2p = {
                val ok = p2p.isConnected()
                val nat = p2p.getNatLabel()
                p2pBadge.text = if (ok) "● 在线 · $nat" else "● 待登录/连接"
                p2pBadge.setTextColor(if (ok) WarmPalette.GREEN else WarmPalette.RUST)
                p2pBadge.background = roundedBg(ctx, if (ok) WarmPalette.SAGE else WarmPalette.PEACH, 0, 99)
                if (jsonBox.visibility == View.VISIBLE) {
                    jsonBox.text = prettyP2p()
                }
            }

            val row = LinearLayout(ctx).apply { orientation = LinearLayout.HORIZONTAL }
            p2p.onReconnect?.let { rec ->
                val (recBtn, _, _) = compactButton(ctx, R.drawable.ic_p2p_bolt, "重连穿透助手", WarmPalette.CLAY, WarmPalette.WHITE) {
                    rec()
                    refreshP2p?.invoke()
                }
                recBtn.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
                    rightMargin = dp(ctx, 6)
                }
                row.addView(recBtn)
            }
            var toggleJsonLbl: TextView? = null
            val (toggleJsonBtn, _, tLbl) = compactButton(
                ctx, R.drawable.ic_screen, "详情", WarmPalette.OAT, WarmPalette.INK, WarmPalette.LINE
            ) {
                if (jsonBox.visibility == View.VISIBLE) {
                    jsonBox.visibility = View.GONE
                    toggleJsonLbl?.text = "详情"
                } else {
                    jsonBox.text = prettyP2p()
                    jsonBox.visibility = View.VISIBLE
                    toggleJsonLbl?.text = "收起"
                }
            }
            toggleJsonLbl = tLbl
            toggleJsonBtn.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.8f).apply {
                rightMargin = dp(ctx, 6)
            }
            val (copyBtn, _, _) = compactButton(ctx, R.drawable.ic_copy, "复制", WarmPalette.PAPER, WarmPalette.INK, WarmPalette.LINE) {
                copyToClipboard(ctx, "p2p_diag", prettyP2p())
            }
            copyBtn.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.7f)
            row.addView(toggleJsonBtn)
            row.addView(copyBtn)
            p2pCard.addView(jsonBox)
            p2pCard.addView(row)
            column.addView(p2pCard)
        }

        // 5. External Controller Gyroscope Inline Diagnostics Card
        val gyroCard = sectionCard(ctx)
        gyroCard.addView(TextView(ctx).apply {
            text = "外接手柄陀螺仪诊断"
            textSize = 14.5f
            setTypeface(Typeface.DEFAULT, Typeface.BOLD)
            setTextColor(WarmPalette.INK)
        })
        gyroCard.addView(TextView(ctx).apply {
            text = "Android 12+ USB / 蓝牙手柄原生六轴传感器"
            textSize = 11.5f
            setTextColor(WarmPalette.MUTED)
            setPadding(0, dp(ctx, 2), 0, dp(ctx, 8))
        })
        val gyroBox = TextView(ctx).apply {
            textSize = 11f
            typeface = Typeface.MONOSPACE
            setTextColor(WarmPalette.INK)
            background = roundedBg(ctx, WarmPalette.PAPER, WarmPalette.LINE, 11)
            setPadding(dp(ctx, 11), dp(ctx, 9), dp(ctx, 11), dp(ctx, 9))
            visibility = View.GONE
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(ctx, 8) }
        }
        fun prettyGyro(): String {
            val raw = cfg.gyroProvider.getStatusJson()
            return try { JSONObject(raw).toString(2) } catch (_: Throwable) { raw }
        }
        val gyroRow = LinearLayout(ctx).apply { orientation = LinearLayout.HORIZONTAL }
        val (scanBtn, _, _) = compactButton(ctx, R.drawable.ic_gamepad, "重扫手柄", WarmPalette.CLAY, WarmPalette.WHITE) {
            cfg.gyroProvider.onRescan()
            gyroBox.text = prettyGyro()
            gyroBox.visibility = View.VISIBLE
        }
        scanBtn.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
            rightMargin = dp(ctx, 6)
        }
        var gToggleLbl: TextView? = null
        val (gToggleBtn, _, gtLbl) = compactButton(
            ctx, R.drawable.ic_screen, "详情", WarmPalette.OAT, WarmPalette.INK, WarmPalette.LINE
        ) {
            if (gyroBox.visibility == View.VISIBLE) {
                gyroBox.visibility = View.GONE
                gToggleLbl?.text = "详情"
            } else {
                gyroBox.text = prettyGyro()
                gyroBox.visibility = View.VISIBLE
                gToggleLbl?.text = "收起"
            }
        }
        gToggleLbl = gtLbl
        gToggleBtn.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.8f).apply {
            rightMargin = dp(ctx, 6)
        }
        val (gCopyBtn, _, _) = compactButton(ctx, R.drawable.ic_copy, "复制", WarmPalette.PAPER, WarmPalette.INK, WarmPalette.LINE) {
            copyToClipboard(ctx, "gyro_diag", prettyGyro())
        }
        gCopyBtn.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.7f)
        gyroRow.addView(scanBtn)
        gyroRow.addView(gToggleBtn)
        gyroRow.addView(gCopyBtn)
        gyroCard.addView(gyroBox)
        gyroCard.addView(gyroRow)
        column.addView(gyroCard)

        // 6. Exit App Button
        val (exitBtn, _, _) = actionButton(
            ctx, R.drawable.ic_exit, "退出 LumiNoxe", "断开连接并关闭客户端应用", danger = true
        ) { cfg.onExitApp() }
        column.addView(exitBtn)

        outer.addView(column)
        scroll.addView(outer)

        val refreshAll = {
            refreshMode?.invoke()
            refreshOrient()
            refreshFill?.invoke()
            refreshUrl?.invoke()
            refreshExtra?.invoke()
            refreshP2p?.invoke()
            if (gyroBox.visibility == View.VISIBLE) gyroBox.text = prettyGyro()
        }
        refreshAll()
        return SettingsPageHandle(scroll, refreshAll)
    }
}
