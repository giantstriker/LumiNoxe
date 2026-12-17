package com.luminoxe.mobile

import android.os.Build
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedInputStream
import java.io.ByteArrayOutputStream
import java.io.InputStream
import java.io.OutputStream
import java.net.Inet4Address
import java.net.Inet6Address
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.Socket
import java.net.URI
import java.nio.ByteBuffer
import java.nio.channels.DatagramChannel
import java.nio.channels.SelectionKey
import java.nio.channels.Selector
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean
import java.util.zip.CRC32
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec
import javax.net.ssl.SSLSocket
import javax.net.ssl.SSLSocketFactory

/**
 * Native Android P2P Hole-Punching Helper (zero external dependencies).
 *
 * Connects to Hub `/lp-api/mobile-helper/ws` using the WebView's existing login cookie,
 * runs dual-stack NAT probing + 3-stage aggressive UDP punching (IPv6 Direct / STUN Direct /
 * Stride-PBA / 256-socket Birthday Paradox collision) byte-for-byte compatible with LumiNoxe's
 * Windows Host (`net_traversal.py`), and relays WebRTC UDP seamlessly over loopback (`127.0.0.1`)
 * to the in-app Chromium WebView.
 */
class MobileP2PHelper(
    private val onHelperNodeReady: (nodeId: String) -> Unit
) {

    companion object {
        private val PUNCH_MAGIC = byteArrayOf('L'.code.toByte(), 'N'.code.toByte(), 'X'.code.toByte(), 'P'.code.toByte())
        private val DATA_MAGIC = byteArrayOf('L'.code.toByte(), 'N'.code.toByte(), 'X'.code.toByte(), 'D'.code.toByte())
        private const val PUNCH_SYN = 0
        private const val PUNCH_SYN_ACK = 1
        private const val PUNCH_ACK = 2
        private const val PUNCH_KEEPALIVE = 3
        private const val STUN_MAGIC_COOKIE = 0x2112A442
        private const val STUN_FINGERPRINT_XOR = 0x5354554E
        private val RNG = SecureRandom()
    }

    @Volatile var helperNodeId: String = ""
        private set
    @Volatile var connected: Boolean = false
        private set
    @Volatile var natLabel: String = "检测中"
        private set
    @Volatile var hasIpv6: Boolean = false
        private set
    @Volatile var lastPunchSummary: String = "尚未触发"
        private set
    @Volatile var lastError: String = ""
        private set

    private var originUrl: String = ""
    private var sessionCookie: String = ""
    private var turnHost: String = ""
    private var turnPort: Int = 43478

    private val running = AtomicBoolean(false)
    private var wsThread: Thread? = null
    @Volatile private var activeSocket: Socket? = null
    private val wsWriteLock = Any()
    private val rpcExecutor = Executors.newCachedThreadPool()
    private val sessions = ConcurrentHashMap<String, AndroidPunchSession>()

    @Synchronized
    fun connectOrUpdate(url: String, cookie: String) {
        val cleanCookie = cookie.trim()
        if (cleanCookie.isEmpty() || !cleanCookie.contains("lp_portal_session=")) return
        val baseOrigin = extractOrigin(url) ?: return
        if (running.get() && baseOrigin == originUrl && cleanCookie == sessionCookie) {
            return
        }
        originUrl = baseOrigin
        sessionCookie = cleanCookie
        if (!running.get()) {
            running.set(true)
            wsThread = Thread({ wsReconnectLoop() }, "lp-apk-p2p-ws").apply {
                isDaemon = true
                start()
            }
        } else {
            // Force reconnect with updated origin/cookie
            try { activeSocket?.close() } catch (_: Throwable) {}
        }
    }

    fun destroy() {
        running.set(false)
        try { activeSocket?.close() } catch (_: Throwable) {}
        closeAllSessions()
        try { rpcExecutor.shutdownNow() } catch (_: Throwable) {}
    }

    fun getStatusJson(): String {
        val obj = JSONObject()
        obj.put("connected", connected)
        obj.put("node_id", helperNodeId)
        obj.put("nat_label", natLabel)
        obj.put("has_ipv6", hasIpv6)
        obj.put("active_sessions", sessions.size)
        obj.put("last_punch", lastPunchSummary)
        obj.put("last_error", lastError)
        return obj.toString()
    }

    private fun closeAllSessions() {
        for ((_, s) in sessions) {
            s.close()
        }
        sessions.clear()
    }

    private fun extractOrigin(rawUrl: String): String? {
        return try {
            val u = URI(rawUrl)
            val scheme = (u.scheme ?: return null).lowercase(Locale.US)
            val host = u.host ?: return null
            val port = u.port
            if (port > 0) "$scheme://$host:$port" else "$scheme://$host"
        } catch (_: Throwable) {
            null
        }
    }

    private fun wsReconnectLoop() {
        var backoffMs = 1500L
        while (running.get()) {
            val curOrigin = originUrl
            val curCookie = sessionCookie
            if (curOrigin.isEmpty() || curCookie.isEmpty()) {
                try { Thread.sleep(1000) } catch (_: InterruptedException) { break }
                continue
            }
            try {
                runSingleWsConnection(curOrigin, curCookie)
                backoffMs = 1500L
            } catch (t: Throwable) {
                lastError = t.message ?: t.javaClass.simpleName
            } finally {
                connected = false
                helperNodeId = ""
                onHelperNodeReady("")
                try { activeSocket?.close() } catch (_: Throwable) {}
                activeSocket = null
            }
            if (!running.get()) break
            try { Thread.sleep(backoffMs) } catch (_: InterruptedException) { break }
            backoffMs = (backoffMs * 2).coerceAtMost(15000L)
        }
    }

    private fun runSingleWsConnection(baseOrigin: String, cookie: String) {
        val uri = URI(baseOrigin)
        val isTls = uri.scheme.equals("https", ignoreCase = true)
        val host = uri.host ?: throw IllegalArgumentException("Invalid host")
        val port = if (uri.port > 0) uri.port else if (isTls) 443 else 80
        val hostHeader = if ((isTls && port == 443) || (!isTls && port == 80)) host else "$host:$port"

        val sock: Socket = if (isTls) {
            val ssl = SSLSocketFactory.getDefault().createSocket() as SSLSocket
            ssl.connect(InetSocketAddress(host, port), 10000)
            ssl.startHandshake()
            ssl
        } else {
            Socket().apply { connect(InetSocketAddress(host, port), 10000) }
        }
        sock.tcpNoDelay = true
        sock.soTimeout = 35000
        activeSocket = sock

        val out = sock.getOutputStream()
        val inp = BufferedInputStream(sock.getInputStream())

        // RFC 6455 HTTP Upgrade handshake
        val keyBytes = ByteArray(16).also { RNG.nextBytes(it) }
        val wsKey = Base64.getEncoder().encodeToString(keyBytes)
        val req = buildString {
            append("GET /lp-api/mobile-helper/ws HTTP/1.1\r\n")
            append("Host: ").append(hostHeader).append("\r\n")
            append("Upgrade: websocket\r\n")
            append("Connection: Upgrade\r\n")
            append("Sec-WebSocket-Key: ").append(wsKey).append("\r\n")
            append("Sec-WebSocket-Version: 13\r\n")
            append("Origin: ").append(baseOrigin).append("\r\n")
            append("Cookie: ").append(cookie).append("\r\n\r\n")
        }
        out.write(req.toByteArray(Charsets.UTF_8))
        out.flush()

        val statusLine = readAsciiLine(inp) ?: throw IllegalStateException("EOF on WS handshake")
        if (!statusLine.contains(" 101 ")) {
            throw IllegalStateException("WS rejected: $statusLine")
        }
        while (true) {
            val ln = readAsciiLine(inp) ?: throw IllegalStateException("EOF in WS headers")
            if (ln.isEmpty()) break
        }

        // Read frames until closed
        val textBuf = ByteArrayOutputStream()
        while (running.get() && !sock.isClosed) {
            val b0 = inp.read()
            if (b0 < 0) break
            val b1 = inp.read()
            if (b1 < 0) break

            val fin = (b0 and 0x80) != 0
            val opcode = b0 and 0x0F
            val masked = (b1 and 0x80) != 0
            var payloadLen = (b1 and 0x7F).toLong()
            if (payloadLen == 126L) {
                val hi = inp.read()
                val lo = inp.read()
                if (hi < 0 || lo < 0) break
                payloadLen = ((hi shl 8) or lo).toLong()
            } else if (payloadLen == 127L) {
                var len64 = 0L
                for (i in 0 until 8) {
                    val v = inp.read()
                    if (v < 0) return
                    len64 = (len64 shl 8) or (v.toLong() and 0xFFL)
                }
                payloadLen = len64
            }
            if (payloadLen > 2 * 1024 * 1024) break

            val maskKey = if (masked) readExact(inp, 4) else null
            val payload = readExact(inp, payloadLen.toInt())
            if (maskKey != null) {
                for (i in payload.indices) {
                    payload[i] = (payload[i].toInt() xor maskKey[i and 3].toInt()).toByte()
                }
            }

            when (opcode) {
                0x8 -> { // Close
                    try { writeWsFrame(out, 0x8, ByteArray(0)) } catch (_: Throwable) {}
                    break
                }
                0x9 -> { // Ping -> Pong
                    writeWsFrame(out, 0xA, payload)
                }
                0xA -> Unit // Pong
                0x1, 0x0 -> { // Text / Continuation
                    textBuf.write(payload)
                    if (fin) {
                        val msgStr = textBuf.toString("UTF-8")
                        textBuf.reset()
                        handleServerMessage(out, msgStr)
                    }
                }
            }
        }
    }

    private fun readAsciiLine(inp: InputStream): String? {
        val sb = StringBuilder()
        var prev = -1
        while (true) {
            val c = inp.read()
            if (c < 0) return if (sb.isEmpty()) null else sb.toString()
            if (c == '\n'.code) {
                if (prev == '\r'.code && sb.isNotEmpty()) sb.setLength(sb.length - 1)
                return sb.toString()
            }
            sb.append(c.toChar())
            prev = c
        }
    }

    private fun readExact(inp: InputStream, n: Int): ByteArray {
        val buf = ByteArray(n)
        var off = 0
        while (off < n) {
            val r = inp.read(buf, off, n - off)
            if (r < 0) throw IllegalStateException("Unexpected EOF in WS frame")
            off += r
        }
        return buf
    }

    private fun writeWsFrame(out: OutputStream, opcode: Int, payload: ByteArray) {
        val mask = ByteArray(4).also { RNG.nextBytes(it) }
        val header = ByteArrayOutputStream(14)
        header.write(0x80 or (opcode and 0x0F))
        val len = payload.size
        when {
            len < 126 -> header.write(0x80 or len)
            len <= 65535 -> {
                header.write(0x80 or 126)
                header.write((len ushr 8) and 0xFF)
                header.write(len and 0xFF)
            }
            else -> {
                header.write(0x80 or 127)
                for (shift in 56 downTo 0 step 8) {
                    header.write(((len.toLong() ushr shift) and 0xFFL).toInt())
                }
            }
        }
        header.write(mask)
        val masked = ByteArray(len)
        for (i in 0 until len) {
            masked[i] = (payload[i].toInt() xor mask[i and 3].toInt()).toByte()
        }
        synchronized(wsWriteLock) {
            out.write(header.toByteArray())
            out.write(masked)
            out.flush()
        }
    }

    private fun sendJson(out: OutputStream, obj: JSONObject) {
        try {
            writeWsFrame(out, 0x1, obj.toString().toByteArray(Charsets.UTF_8))
        } catch (_: Throwable) {}
    }

    private fun handleServerMessage(out: OutputStream, raw: String) {
        val msg = try { JSONObject(raw) } catch (_: Throwable) { return }
        when (msg.optString("type")) {
            "welcome" -> {
                val nid = msg.optString("node_id", "")
                turnHost = msg.optString("turn_host", "")
                turnPort = msg.optInt("turn_port", 43478)
                helperNodeId = nid
                connected = nid.isNotEmpty()
                lastError = ""
                onHelperNodeReady(nid)

                val model = "${Build.MANUFACTURER} ${Build.MODEL}".trim().take(36)
                sendJson(out, JSONObject().apply {
                    put("type", "hello")
                    put("display_name", if (model.isNotEmpty()) "Android ($model)" else "Android APK")
                    put("lan_ip", "127.0.0.1")
                })

                // Async NAT + IPv6 probe so Hub knows phone's NAT level (NAT 3 vs NAT 4 + IPv6)
                rpcExecutor.execute {
                    val report = probeMobileNatProfile(turnHost, turnPort)
                    sendJson(out, report)
                }
            }
            "p2p_punch_prepare" -> {
                val reqId = msg.optString("req_id", "")
                val punchId = msg.optString("punch_id", "")
                val secret = msg.optString("secret", "")
                val maxBday = msg.optInt("max_birthday_sockets", 256).coerceIn(16, 256)
                rpcExecutor.execute {
                    try {
                        // Prune stale sessions (keep max 3)
                        if (sessions.size >= 3) {
                            val oldest = sessions.entries.minByOrNull { it.value.lastActiveMs }
                            if (oldest != null) {
                                sessions.remove(oldest.key)?.close()
                            }
                        }
                        val sess = AndroidPunchSession(punchId, secret, turnHost, turnPort, maxBday)
                        sessions[punchId] = sess
                        val ready = sess.readyJson()
                        ready.put("type", "p2p_punch_ready")
                        ready.put("req_id", reqId)
                        ready.put("ok", true)
                        sendJson(out, ready)
                    } catch (t: Throwable) {
                        sendJson(out, JSONObject().apply {
                            put("type", "p2p_punch_ready")
                            put("req_id", reqId)
                            put("punch_id", punchId)
                            put("ok", false)
                            put("error", t.message ?: "prepare_error")
                        })
                    }
                }
            }
            "p2p_punch_go" -> {
                val reqId = msg.optString("req_id", "")
                val punchId = msg.optString("punch_id", "")
                val peer = msg.optJSONObject("peer") ?: JSONObject()
                val timeoutSecs = msg.optDouble("timeout_secs", 2.4)
                val sess = sessions[punchId]
                if (sess == null) {
                    sendJson(out, JSONObject().apply {
                        put("type", "p2p_punch_result")
                        put("req_id", reqId)
                        put("punch_id", punchId)
                        put("ok", false)
                        put("error", "session_not_found")
                    })
                    return
                }
                sess.startPunchAndRelay(peer, timeoutSecs) { res ->
                    lastPunchSummary = if (res.optBoolean("ok")) {
                        "${res.optString("method")} · ${res.optInt("elapsed_ms")}ms · ${res.optInt("sockets_opened")}口"
                    } else {
                        "未命中 (${res.optString("method", "timeout")})"
                    }
                    res.put("type", "p2p_punch_result")
                    res.put("req_id", reqId)
                    sendJson(out, res)
                }
            }
            "p2p_punch_bind" -> {
                val punchId = msg.optString("punch_id", "")
                val ansPwd = msg.optString("answer_ice_pwd", "")
                val offPwd = msg.optString("offer_ice_pwd", "")
                sessions[punchId]?.bindIcePasswords(ansPwd, offPwd)
            }
            "p2p_punch_close" -> {
                val punchId = msg.optString("punch_id", "")
                sessions.remove(punchId)?.close()
            }
        }
    }

    private fun probeMobileNatProfile(tHost: String, tPort: Int): JSONObject {
        val v6Addrs = getGlobalIpv6Addresses(2)
        val v6Ok = v6Addrs.isNotEmpty()
        hasIpv6 = v6Ok

        var r1: Pair<String, Int>? = null
        var r2: Pair<String, Int>? = null
        val ch = try { DatagramChannel.open() } catch (_: Throwable) { null }
        if (ch != null) {
            try {
                ch.socket().soTimeout = 450
                ch.bind(InetSocketAddress("0.0.0.0", 0))
                val targets = mutableListOf<Pair<String, Int>>()
                if (tHost.isNotEmpty() && tPort > 0) targets.add(tHost to tPort)
                targets.add("stun.hitv.com" to 3478)
                targets.add("stun.chat.bilibili.com" to 3478)
                for ((h, p) in targets) {
                    val m = stunMappedAddr(ch, h, p) ?: continue
                    if (r1 == null) r1 = m
                    else if (r2 == null) {
                        r2 = m
                        break
                    }
                }
            } catch (_: Throwable) {
            } finally {
                try { ch.close() } catch (_: Throwable) {}
            }
        }

        val (natType, natLevel, label) = when {
            r1 == null -> Triple("unknown", 0, if (v6Ok) "IPv6 可用" else "未知 NAT")
            r2 != null && (r1.first != r2.first || r1.second != r2.second) ->
                Triple("symmetric", 4, if (v6Ok) "NAT 4 (对称+IPv6)" else "NAT 4 (对称 NAT)")
            else ->
                Triple("cone", 3, if (v6Ok) "NAT 3 (锥形+IPv6)" else "NAT 3 (锥形 NAT)")
        }
        natLabel = label

        return JSONObject().apply {
            put("type", "nat_report")
            put("nat_type", natType)
            put("nat_level", natLevel)
            put("nat_label", label)
            put("has_ipv6", v6Ok)
            put("ipv6_udp_ok", v6Ok)
            put("ipv4_udp_ok", r1 != null)
            put("port_allocation", if (natLevel == 4) "random" else "fixed")
            put("port_stride", 0)
            put("recommendation", if (v6Ok) "IPv6 P2P 直连" else if (natLevel == 4) "协同生日碰撞打洞" else "UDP 直连打洞")
        }
    }

    // -------------------- Low-level STUN / Crypto / Network Helpers --------------------

    private fun getGlobalIpv6Addresses(maxAddrs: Int): List<String> {
        val out = mutableListOf<String>()
        try {
            val ifaces = NetworkInterface.getNetworkInterfaces() ?: return out
            while (ifaces.hasMoreElements()) {
                val nif = ifaces.nextElement()
                if (!nif.isUp || nif.isLoopback) continue
                val addrs = nif.inetAddresses
                while (addrs.hasMoreElements()) {
                    val addr = addrs.nextElement()
                    if (addr is Inet6Address && !addr.isLoopbackAddress && !addr.isLinkLocalAddress && !addr.isMulticastAddress && !addr.isSiteLocalAddress) {
                        val b0 = addr.address[0].toInt() and 0xFF
                        // Skip ULA fc00::/7
                        if ((b0 and 0xFE) == 0xFC) continue
                        val hostAddr = addr.hostAddress?.substringBefore('%') ?: continue
                        if (hostAddr !in out) {
                            out.add(hostAddr)
                            if (out.size >= maxAddrs) return out
                        }
                    }
                }
            }
        } catch (_: Throwable) {}
        return out
    }

    private fun stunMappedAddr(ch: DatagramChannel, host: String, port: Int): Pair<String, Int>? {
        return try {
            val resolved = InetAddress.getAllByName(host).firstOrNull { it is Inet4Address } ?: return null
            val txid = ByteArray(12).also { RNG.nextBytes(it) }
            val req = ByteBuffer.allocate(20)
            req.putShort(0x0001)
            req.putShort(0x0000)
            req.putInt(STUN_MAGIC_COOKIE)
            req.put(txid)
            req.flip()
            ch.send(req, InetSocketAddress(resolved, port))

            val rx = ByteArray(512)
            val dp = java.net.DatagramPacket(rx, rx.size)
            ch.socket().receive(dp)
            val n = dp.length
            if (n < 20) return null
            val bb = ByteBuffer.wrap(rx, 0, n)
            if ((bb.short.toInt() and 0xFFFF) != 0x0101) return null
            val mlen = bb.short.toInt() and 0xFFFF
            if (bb.int != STUN_MAGIC_COOKIE) return null
            for (i in 0 until 12) {
                if (rx[8 + i] != txid[i]) return null
            }
            var off = 20
            val end = (20 + mlen).coerceAtMost(n)
            while (off + 4 <= end) {
                val atype = ((rx[off].toInt() and 0xFF) shl 8) or (rx[off + 1].toInt() and 0xFF)
                val alen = ((rx[off + 2].toInt() and 0xFF) shl 8) or (rx[off + 3].toInt() and 0xFF)
                off += 4
                if (off + alen > end) break
                if ((atype == 0x0020 || atype == 0x0001) && alen >= 8 && (rx[off + 1].toInt() and 0xFF) == 0x01) {
                    var p = ((rx[off + 2].toInt() and 0xFF) shl 8) or (rx[off + 3].toInt() and 0xFF)
                    val ipBytes = ByteArray(4)
                    System.arraycopy(rx, off + 4, ipBytes, 0, 4)
                    if (atype == 0x0020) {
                        p = p xor (STUN_MAGIC_COOKIE ushr 16)
                        ipBytes[0] = (ipBytes[0].toInt() xor ((STUN_MAGIC_COOKIE ushr 24) and 0xFF)).toByte()
                        ipBytes[1] = (ipBytes[1].toInt() xor ((STUN_MAGIC_COOKIE ushr 16) and 0xFF)).toByte()
                        ipBytes[2] = (ipBytes[2].toInt() xor ((STUN_MAGIC_COOKIE ushr 8) and 0xFF)).toByte()
                        ipBytes[3] = (ipBytes[3].toInt() xor (STUN_MAGIC_COOKIE and 0xFF)).toByte()
                    }
                    val ipStr = InetAddress.getByAddress(ipBytes).hostAddress ?: return null
                    return ipStr to p
                }
                off += (alen + 3) and 3.inv()
            }
            null
        } catch (_: Throwable) {
            null
        }
    }

    private fun sha256(data: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").digest(data)

    private fun hmacSha256(key: ByteArray, data: ByteArray, len: Int): ByteArray {
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(key, "HmacSHA256"))
        mac.update(data, 0, len)
        return mac.doFinal()
    }

    private fun hmacSha1(key: ByteArray, data: ByteArray): ByteArray {
        val mac = Mac.getInstance("HmacSHA1")
        mac.init(SecretKeySpec(key, "HmacSHA1"))
        return mac.doFinal(data)
    }

    private fun hexToBytes(hex: String): ByteArray {
        return try {
            val clean = hex.trim()
            if (clean.length >= 16 && clean.length % 2 == 0) {
                ByteArray(clean.length / 2) { i ->
                    clean.substring(i * 2, i * 2 + 2).toInt(16).toByte()
                }
            } else {
                sha256(clean.toByteArray(Charsets.UTF_8)).copyOf(16)
            }
        } catch (_: Throwable) {
            sha256(hex.toByteArray(Charsets.UTF_8)).copyOf(16)
        }
    }

    private fun punchSessionTag(secret: ByteArray): ByteArray {
        val suffix = ":tag".toByteArray(Charsets.US_ASCII)
        val combined = ByteArray(secret.size + suffix.size)
        System.arraycopy(secret, 0, combined, 0, secret.size)
        System.arraycopy(suffix, 0, combined, secret.size, suffix.size)
        return sha256(combined).copyOf(4)
    }

    private fun punchObfMagic(secret: ByteArray): ByteArray =
        hmacSha256(secret, ":lnxp-obf-v2".toByteArray(Charsets.US_ASCII), 12).copyOf(4)

    private fun dataObfMagic(secret: ByteArray): ByteArray =
        hmacSha256(secret, ":lnxd-obf-v2".toByteArray(Charsets.US_ASCII), 12).copyOf(4)

    private fun packPunchPacket(secret: ByteArray, tag: ByteArray, stage: Int, kind: Int, seq: Int): ByteArray {
        val obfMagic = punchObfMagic(secret)
        val nonce = ByteArray(8).also { RNG.nextBytes(it) }
        val plain8 = ByteArray(8)
        plain8[0] = (0x80 or (stage and 0x7F)).toByte() // helper role bit = 0x80
        plain8[1] = (kind and 0xFF).toByte()
        System.arraycopy(tag, 0, plain8, 2, 4)
        plain8[6] = ((seq ushr 8) and 0xFF).toByte()
        plain8[7] = (seq and 0xFF).toByte()

        val maskInput = ":lnxp-mask".toByteArray(Charsets.US_ASCII) + nonce
        val mask = hmacSha256(secret, maskInput, maskInput.size)
        val masked8 = ByteArray(8) { i -> (plain8[i].toInt() xor mask[i].toInt()).toByte() }

        val padLen = RNG.nextInt(16)
        val pad = if (padLen > 0) ByteArray(padLen).also { RNG.nextBytes(it) } else ByteArray(0)
        val pkt = ByteArray(36 + padLen)
        System.arraycopy(obfMagic, 0, pkt, 0, 4)
        System.arraycopy(nonce, 0, pkt, 4, 8)
        System.arraycopy(masked8, 0, pkt, 12, 8)
        val macSrc = ByteArray(20 + padLen)
        System.arraycopy(pkt, 0, macSrc, 0, 20)
        if (padLen > 0) System.arraycopy(pad, 0, macSrc, 20, padLen)
        val mac = hmacSha256(secret, macSrc, macSrc.size)
        System.arraycopy(mac, 0, pkt, 20, 16)
        if (padLen > 0) System.arraycopy(pad, 0, pkt, 36, padLen)
        return pkt
    }

    private fun unpackPeerPunchPacket(data: ByteArray, n: Int, secret: ByteArray, expectedTag: ByteArray): Triple<Int, Int, Int>? {
        if (n < 36 || n > 64) return null
        val obfMagic = punchObfMagic(secret)
        val isV2 = data[0] == obfMagic[0] && data[1] == obfMagic[1] && data[2] == obfMagic[2] && data[3] == obfMagic[3]
        val isV1 = n == 36 && data[0] == PUNCH_MAGIC[0] && data[1] == PUNCH_MAGIC[1] && data[2] == PUNCH_MAGIC[2] && data[3] == PUNCH_MAGIC[3]
        if (!isV2 && !isV1) return null

        val plain8 = if (isV2) {
            val padLen = n - 36
            val macSrc = ByteArray(20 + padLen)
            System.arraycopy(data, 0, macSrc, 0, 20)
            if (padLen > 0) System.arraycopy(data, 36, macSrc, 20, padLen)
            val expectedMac = hmacSha256(secret, macSrc, macSrc.size)
            var diff = 0
            for (i in 0 until 16) diff = diff or (data[20 + i].toInt() xor expectedMac[i].toInt())
            if (diff != 0) return null
            val nonce = data.copyOfRange(4, 12)
            val maskInput = ":lnxp-mask".toByteArray(Charsets.US_ASCII) + nonce
            val mask = hmacSha256(secret, maskInput, maskInput.size)
            ByteArray(8) { i -> (data[12 + i].toInt() xor mask[i].toInt()).toByte() }
        } else {
            val expectedMac = hmacSha256(secret, data, 20)
            var diff = 0
            for (i in 0 until 16) diff = diff or (data[20 + i].toInt() xor expectedMac[i].toInt())
            if (diff != 0) return null
            ByteArray(8) { i -> data[4 + i] }
        }
        val stgByte = plain8[0].toInt() and 0xFF
        // Reject reflected helper packets (helper role bit = 0x80)
        if ((stgByte and 0x80) != 0) return null
        for (i in 0 until 4) if (plain8[2 + i] != expectedTag[i]) return null
        val kind = plain8[1].toInt() and 0xFF
        val seq = ((plain8[6].toInt() and 0xFF) shl 8) or (plain8[7].toInt() and 0xFF)
        return Triple(stgByte and 0x7F, kind, seq)
    }

    private fun hasStunUseCandidate(pkt: ByteArray, offStart: Int, n: Int): Boolean {
        if (n < 20) return false
        val mlen = ((pkt[offStart + 2].toInt() and 0xFF) shl 8) or (pkt[offStart + 3].toInt() and 0xFF)
        var off = offStart + 20
        val end = (offStart + 20 + mlen).coerceAtMost(offStart + n)
        while (off + 4 <= end) {
            val atype = ((pkt[off].toInt() and 0xFF) shl 8) or (pkt[off + 1].toInt() and 0xFF)
            val alen = ((pkt[off + 2].toInt() and 0xFF) shl 8) or (pkt[off + 3].toInt() and 0xFF)
            off += 4
            if (off + alen > end) break
            if (atype == 0x0025) return true
            off += (alen + 3) and 3.inv()
        }
        return false
    }

    private fun rewriteStunResponseXorMappedIpv4(
        pkt: ByteArray,
        offset: Int,
        length: Int,
        targetIp: Inet4Address,
        targetPort: Int,
        icePwd: String
    ): ByteArray {
        if (length < 20) return pkt.copyOfRange(offset, offset + length)
        val mtype = ((pkt[offset].toInt() and 0xFF) shl 8) or (pkt[offset + 1].toInt() and 0xFF)
        val mlen = ((pkt[offset + 2].toInt() and 0xFF) shl 8) or (pkt[offset + 3].toInt() and 0xFF)
        if (mtype != 0x0101 || 20 + mlen > length) return pkt.copyOfRange(offset, offset + length)
        val cookie = ByteBuffer.wrap(pkt, offset + 4, 4).int
        if (cookie != STUN_MAGIC_COOKIE) return pkt.copyOfRange(offset, offset + length)
        val txid = pkt.copyOfRange(offset + 8, offset + 20)

        val v4Int = ByteBuffer.wrap(targetIp.address).int xor STUN_MAGIC_COOKIE
        val attrs = mutableListOf<Pair<Int, ByteArray>>()
        var hasMi = false
        var hasFp = false
        var replaced = false
        var off = offset + 20
        val end = offset + 20 + mlen
        while (off + 4 <= end) {
            val atype = ((pkt[off].toInt() and 0xFF) shl 8) or (pkt[off + 1].toInt() and 0xFF)
            val alen = ((pkt[off + 2].toInt() and 0xFF) shl 8) or (pkt[off + 3].toInt() and 0xFF)
            off += 4
            if (off + alen > end) return pkt.copyOfRange(offset, offset + length)
            val aval = pkt.copyOfRange(off, off + alen)
            off += (alen + 3) and 3.inv()
            when (atype) {
                0x0008 -> hasMi = true
                0x8028 -> hasFp = true
                0x0020 -> {
                    val fam = if (alen >= 2) (aval[1].toInt() and 0xFF) else 0
                    if ((alen >= 20 && fam == 0x02) || (alen >= 8 && fam == 0x01)) {
                        val nv = ByteBuffer.allocate(8)
                        nv.put(0.toByte())
                        nv.put(0x01.toByte())
                        nv.putShort((targetPort xor (STUN_MAGIC_COOKIE ushr 16)).toShort())
                        nv.putInt(v4Int)
                        attrs.add(0x0020 to nv.array())
                        replaced = true
                    } else {
                        attrs.add(atype to aval)
                    }
                }
                else -> attrs.add(atype to aval)
            }
        }
        if (!replaced) return pkt.copyOfRange(offset, offset + length)

        val bodyOut = ByteArrayOutputStream()
        for ((atype, aval) in attrs) {
            bodyOut.write((atype ushr 8) and 0xFF)
            bodyOut.write(atype and 0xFF)
            bodyOut.write((aval.size ushr 8) and 0xFF)
            bodyOut.write(aval.size and 0xFF)
            bodyOut.write(aval)
            val pad = (4 - (aval.size % 4)) % 4
            for (p in 0 until pad) bodyOut.write(0)
        }
        var body = bodyOut.toByteArray()

        if (hasMi && icePwd.isNotEmpty()) {
            val miLen = body.size + 24
            val hdr = ByteBuffer.allocate(20 + body.size)
            hdr.putShort(0x0101)
            hdr.putShort(miLen.toShort())
            hdr.putInt(STUN_MAGIC_COOKIE)
            hdr.put(txid)
            hdr.put(body)
            val digest = hmacSha1(icePwd.toByteArray(Charsets.UTF_8), hdr.array())
            val next = ByteArrayOutputStream(body.size + 24)
            next.write(body)
            next.write(0x00); next.write(0x08); next.write(0x00); next.write(20)
            next.write(digest)
            body = next.toByteArray()
        }

        if (hasFp) {
            val fpLen = body.size + 8
            val hdr = ByteBuffer.allocate(20 + body.size)
            hdr.putShort(0x0101)
            hdr.putShort(fpLen.toShort())
            hdr.putInt(STUN_MAGIC_COOKIE)
            hdr.put(txid)
            hdr.put(body)
            val crc32 = CRC32().apply { update(hdr.array()) }.value.toInt() xor STUN_FINGERPRINT_XOR
            val next = ByteArrayOutputStream(body.size + 8)
            next.write(body)
            next.write(0x80); next.write(0x28); next.write(0x00); next.write(4)
            next.write((crc32 ushr 24) and 0xFF)
            next.write((crc32 ushr 16) and 0xFF)
            next.write((crc32 ushr 8) and 0xFF)
            next.write(crc32 and 0xFF)
            body = next.toByteArray()
        }

        val finalPkt = ByteBuffer.allocate(20 + body.size)
        finalPkt.putShort(0x0101)
        finalPkt.putShort(body.size.toShort())
        finalPkt.putInt(STUN_MAGIC_COOKIE)
        finalPkt.put(txid)
        finalPkt.put(body)
        return finalPkt.array()
    }

    private fun generateStrideAndPbaPorts(basePort: Int, stride: Int, alloc: String): List<Int> {
        if (basePort !in 1024..65535) return emptyList()
        val out = mutableListOf<Int>()
        val seen = HashSet<Int>()
        fun add(p: Int) {
            if (p in 1024..65535 && seen.add(p)) out.add(p)
        }
        if (stride != 0 && kotlin.math.abs(stride) <= 64) {
            for (k in 1..12) {
                add(basePort + k * stride)
                add(basePort - k * stride)
            }
        }
        for (d in 1..20) {
            add(basePort + d)
            add(basePort - d)
        }
        if (alloc == "pba_block") {
            val blk = (basePort and 63.inv()).coerceAtLeast(1024)
            var off = 0
            while (off < 64) {
                add(blk + off)
                add(blk + off + 1)
                off += 2
            }
        }
        return out.take(64)
    }

    // -------------------- Single Punch + Relay Session --------------------

    private inner class AndroidPunchSession(
        val punchId: String,
        secretHex: String,
        tHost: String,
        tPort: Int,
        private val maxBirthdaySockets: Int
    ) {
        private val secret = hexToBytes(secretHex)
        private val tag = punchSessionTag(secret)
        private val punchObf = punchObfMagic(secret)
        private val dataMagic = dataObfMagic(secret)
        private val dataPrefix = ByteArray(8).apply {
            System.arraycopy(dataMagic, 0, this, 0, 4)
            System.arraycopy(tag, 0, this, 4, 4)
        }
        private val legacyDataPrefix = ByteArray(8).apply {
            System.arraycopy(DATA_MAGIC, 0, this, 0, 4)
            System.arraycopy(tag, 0, this, 4, 4)
        }
        private val stopped = AtomicBoolean(false)
        @Volatile var lastActiveMs: Long = System.currentTimeMillis()
        @Volatile private var answerIcePwd: String = ""
        @Volatile private var offerIcePwd: String = ""

        private var v4Chan: DatagramChannel? = null
        private var v6Chan: DatagramChannel? = null
        private var lanChan: DatagramChannel? = null
        private val bdayChans = mutableListOf<DatagramChannel>()

        private var v4LocalPort = 0
        private var pubIp = ""
        private var pubPort = 0
        private var v6Addrs: List<String> = emptyList()
        private var v6Port = 0
        private var helperLanPort = 0
        private var socketsOpened = 1

        private var winChan: DatagramChannel? = null
        private var winPeer: InetSocketAddress? = null
        private var browserPeer: InetSocketAddress? = null
        private var mediaPeerMs = 0L
        private val stunTxPeers = LinkedHashMap<String, Pair<InetSocketAddress, Long>>()

        private var workerThread: Thread? = null

        init {
            // 1. Primary IPv4 WAN channel + fast STUN check
            val c4 = DatagramChannel.open()
            c4.socket().receiveBufferSize = 2 * 1024 * 1024
            c4.socket().sendBufferSize = 2 * 1024 * 1024
            c4.socket().soTimeout = 350
            c4.bind(InetSocketAddress("0.0.0.0", 0))
            v4LocalPort = c4.socket().localPort
            val stunTargets = mutableListOf<Pair<String, Int>>()
            if (tHost.isNotEmpty() && tPort > 0) stunTargets.add(tHost to tPort)
            stunTargets.add("stun.hitv.com" to 3478)
            stunTargets.add("stun.chat.bilibili.com" to 3478)
            for ((sh, sp) in stunTargets) {
                val m = stunMappedAddr(c4, sh, sp)
                if (m != null) {
                    pubIp = m.first
                    pubPort = m.second
                    break
                }
            }
            c4.configureBlocking(false)
            v4Chan = c4

            // 2. Primary IPv6 channel if global IPv6 exists
            v6Addrs = getGlobalIpv6Addresses(2)
            if (v6Addrs.isNotEmpty()) {
                try {
                    val c6 = DatagramChannel.open()
                    c6.socket().receiveBufferSize = 2 * 1024 * 1024
                    c6.socket().sendBufferSize = 2 * 1024 * 1024
                    c6.bind(InetSocketAddress(InetAddress.getByName("::"), 0))
                    c6.configureBlocking(false)
                    v6Port = c6.socket().localPort
                    v6Chan = c6
                    socketsOpened++
                } catch (_: Throwable) {
                    v6Chan = null
                    v6Port = 0
                }
            }

            // 3. Local WebRTC-facing loopback/LAN channel for WebView ICE
            val lc = DatagramChannel.open()
            lc.socket().receiveBufferSize = 2 * 1024 * 1024
            lc.socket().sendBufferSize = 2 * 1024 * 1024
            lc.bind(InetSocketAddress("0.0.0.0", 0))
            lc.configureBlocking(false)
            helperLanPort = lc.socket().localPort
            lanChan = lc
        }

        fun readyJson(): JSONObject = JSONObject().apply {
            put("punch_id", punchId)
            put("role", "helper")
            put("lan_ip", "127.0.0.1")
            put("v4_local_port", v4LocalPort)
            put("pub_ip", pubIp)
            put("pub_port", pubPort)
            put("mapped_ext", JSONObject.NULL)
            put("v6_addrs", JSONArray(v6Addrs))
            put("v6_port", v6Port)
            put("helper_lan_ip", "127.0.0.1")
            put("helper_lan_port", helperLanPort)
        }

        fun bindIcePasswords(ansPwd: String, offPwd: String) {
            if (ansPwd.isNotEmpty()) answerIcePwd = ansPwd
            if (offPwd.isNotEmpty()) offerIcePwd = offPwd
        }

        fun startPunchAndRelay(peer: JSONObject, timeoutSecs: Double, onResult: (JSONObject) -> Unit) {
            if (workerThread != null) return
            workerThread = Thread({ runPunchAndRelay(peer, timeoutSecs, onResult) }, "lp-apk-punch-${punchId.take(6)}").apply {
                priority = Thread.MAX_PRIORITY
                isDaemon = true
                start()
            }
        }

        fun close() {
            stopped.set(true)
            closeAllSockets()
        }

        private fun closeNonWinning() {
            for (c in bdayChans) {
                if (c !== winChan) try { c.close() } catch (_: Throwable) {}
            }
            bdayChans.clear()
            if (v4Chan != null && v4Chan !== winChan) {
                try { v4Chan?.close() } catch (_: Throwable) {}
                v4Chan = null
            }
            if (v6Chan != null && v6Chan !== winChan) {
                try { v6Chan?.close() } catch (_: Throwable) {}
                v6Chan = null
            }
        }

        private fun closeAllSockets() {
            for (c in bdayChans) try { c.close() } catch (_: Throwable) {}
            bdayChans.clear()
            try { winChan?.close() } catch (_: Throwable) {}
            try { v4Chan?.close() } catch (_: Throwable) {}
            try { v6Chan?.close() } catch (_: Throwable) {}
            try { lanChan?.close() } catch (_: Throwable) {}
            winChan = null; v4Chan = null; v6Chan = null; lanChan = null
        }

        private fun runPunchAndRelay(peer: JSONObject, timeoutSecs: Double, onResult: (JSONObject) -> Unit) {
            val t0 = System.nanoTime()
            val deadlineNs = t0 + (timeoutSecs.coerceAtLeast(1.0) * 1_000_000_000.0).toLong()

            val peerLanIp = peer.optString("lan_ip", "")
            val peerV4Local = peer.optInt("v4_local_port", 0)
            val peerPubIp = peer.optString("pub_ip", "")
            val peerPubPort = peer.optInt("pub_port", 0)
            val peerMapped = peer.optJSONArray("mapped_ext")
            val peerV6Arr = peer.optJSONArray("v6_addrs")
            val peerV6Port = peer.optInt("v6_port", 0)
            val peerStride = peer.optInt("port_stride", 0)
            val peerAlloc = peer.optString("port_allocation", "unknown")
            val samePub = pubIp.isNotEmpty() && peerPubIp.isNotEmpty() && pubIp == peerPubIp

            val stage1V4 = mutableListOf<Triple<InetSocketAddress, String, Int>>()
            fun addV4(ip: String, port: Int, label: String) {
                if (ip.isEmpty() || port !in 1..65535) return
                try {
                    stage1V4.add(Triple(InetSocketAddress(InetAddress.getByName(ip), port), label, port))
                } catch (_: Throwable) {}
            }
            if (samePub) addV4(peerLanIp, peerV4Local, "lan_direct")
            if (peerMapped != null && peerMapped.length() == 2) {
                addV4(peerMapped.optString(0, ""), peerMapped.optInt(1, 0), "upnp_mapped")
            }
            addV4(peerPubIp, peerPubPort, "stun_direct")

            val stage1V6 = mutableListOf<InetSocketAddress>()
            if (v6Chan != null && peerV6Arr != null && peerV6Port in 1..65535) {
                for (i in 0 until peerV6Arr.length().coerceAtMost(2)) {
                    val v6s = peerV6Arr.optString(i, "")
                    if (v6s.isNotEmpty()) {
                        try {
                            stage1V6.add(InetSocketAddress(InetAddress.getByName(v6s), peerV6Port))
                        } catch (_: Throwable) {}
                    }
                }
            }

            val peerPubAddr = if (peerPubIp.isNotEmpty() && peerPubPort in 1..65535) {
                try { InetSocketAddress(InetAddress.getByName(peerPubIp), peerPubPort) } catch (_: Throwable) { null }
            } else null

            val stridePorts = if (peerPubIp.isNotEmpty() && peerPubPort in 1024..65535) {
                generateStrideAndPbaPorts(peerPubPort, peerStride, peerAlloc)
            } else emptyList()

            val selector = Selector.open()
            try {
                v4Chan?.register(selector, SelectionKey.OP_READ, "v4")
                v6Chan?.register(selector, SelectionKey.OP_READ, "v6")

                var established = false
                var method = "failed"
                var seq = 0
                var probesSent = 0
                var lastS1WaveNs = 0L
                var stage2Fired = false
                var stage3Fired = false
                var openerCursor = 0
                var openerWave = 0
                var openerWaveDoneNs = 0L
                val rxBuf = ByteBuffer.allocate(2048)

                while (!stopped.get() && !established && System.nanoTime() < deadlineNs) {
                    val nowNs = System.nanoTime()
                    val elapsedMs = (nowNs - t0) / 1_000_000L

                    // Stage 1 waves (0ms..450ms every 70ms): IPv6 direct + LAN + UPnP + STUN IPv4
                    if ((nowNs - lastS1WaveNs) >= 70_000_000L && elapsedMs < 450L) {
                        lastS1WaveNs = nowNs
                        seq++
                        val pkt = packPunchPacket(secret, tag, 1, PUNCH_SYN, seq)
                        for (a6 in stage1V6) {
                            try {
                                v6Chan?.send(ByteBuffer.wrap(pkt), a6)
                                probesSent++
                            } catch (_: Throwable) {}
                        }
                        for ((a4, _, _) in stage1V4) {
                            try {
                                v4Chan?.send(ByteBuffer.wrap(pkt), a4)
                                probesSent++
                            } catch (_: Throwable) {}
                        }
                    }

                    // Stage 2: Stride / PBA window at 150ms
                    if (!stage2Fired && elapsedMs >= 150L && stridePorts.isNotEmpty() && peerPubIp.isNotEmpty()) {
                        stage2Fired = true
                        seq++
                        val pkt = packPunchPacket(secret, tag, 2, PUNCH_SYN, seq)
                        val hostAddr = try { InetAddress.getByName(peerPubIp) } catch (_: Throwable) { null }
                        if (hostAddr != null) {
                            for (sp in stridePorts) {
                                try {
                                    v4Chan?.send(ByteBuffer.wrap(pkt), InetSocketAddress(hostAddr, sp))
                                    probesSent++
                                } catch (_: Throwable) {}
                            }
                        }
                    }

                    // Stage 3: Birthday-Paradox 256-socket opener (NAT 4 cellular/Wi-Fi -> Host fixed port) at 240ms
                    if (!stage3Fired && elapsedMs >= 240L && peerPubAddr != null) {
                        stage3Fired = true
                        val count = maxBirthdaySockets.coerceIn(16, 256)
                        for (i in 0 until count) {
                            try {
                                val bc = DatagramChannel.open()
                                bc.bind(InetSocketAddress("0.0.0.0", 0))
                                bc.configureBlocking(false)
                                bc.register(selector, SelectionKey.OP_READ, "bday")
                                bdayChans.add(bc)
                                socketsOpened++
                            } catch (_: Throwable) {
                                break
                            }
                        }
                    }

                    if (stage3Fired && peerPubAddr != null && bdayChans.isNotEmpty() && openerWave < 4) {
                        if (openerCursor < bdayChans.size) {
                            seq++
                            val pkt = packPunchPacket(secret, tag, 3, PUNCH_SYN, seq)
                            val batchEnd = (openerCursor + 32).coerceAtMost(bdayChans.size)
                            for (i in openerCursor until batchEnd) {
                                try {
                                    bdayChans[i].send(ByteBuffer.wrap(pkt), peerPubAddr)
                                    probesSent++
                                } catch (_: Throwable) {}
                            }
                            openerCursor = batchEnd
                            if (openerCursor >= bdayChans.size) {
                                openerWave++
                                openerWaveDoneNs = nowNs
                            }
                        } else if ((nowNs - openerWaveDoneNs) >= 320_000_000L) {
                            openerCursor = 0
                        }
                    }

                    val ready = selector.select(12)
                    if (ready <= 0) continue
                    val it = selector.selectedKeys().iterator()
                    while (it.hasNext()) {
                        val key = it.next()
                        it.remove()
                        if (!key.isValid || !key.isReadable) continue
                        val ch = key.channel() as DatagramChannel
                        val kindTag = key.attachment() as? String ?: ""
                        rxBuf.clear()
                        val sender = try { ch.receive(rxBuf) as? InetSocketAddress } catch (_: Throwable) { null } ?: continue
                        rxBuf.flip()
                        val n = rxBuf.remaining()
                        if (n < 36 || n > 64) continue
                        val arr = ByteArray(n)
                        rxBuf.get(arr)
                        val parsed = unpackPeerPunchPacket(arr, n, secret, tag) ?: continue
                        val (stg, pKind, pSeq) = parsed
                        if (pKind == PUNCH_SYN) {
                            val reply = packPunchPacket(secret, tag, stg, PUNCH_SYN_ACK, pSeq)
                            try { ch.send(ByteBuffer.wrap(reply), sender) } catch (_: Throwable) {}
                            // Also accept direct SYN win if Host already verified us
                            winChan = ch
                            winPeer = sender
                            method = when {
                                kindTag == "v6" -> "ipv6_direct"
                                kindTag == "bday" || stg == 3 -> "birthday_collision"
                                samePub && sender.address.hostAddress == peerLanIp -> "lan_direct"
                                stg == 2 -> "stride_predict"
                                else -> "stun_direct"
                            }
                            established = true
                            // Send extra SYN_ACK burst so peer confirms cleanly
                            try { ch.send(ByteBuffer.wrap(reply), sender) } catch (_: Throwable) {}
                            break
                        } else if (pKind == PUNCH_SYN_ACK || pKind == PUNCH_ACK) {
                            if (pKind == PUNCH_SYN_ACK) {
                                val ack = packPunchPacket(secret, tag, stg, PUNCH_ACK, pSeq)
                                try { ch.send(ByteBuffer.wrap(ack), sender) } catch (_: Throwable) {}
                                try { ch.send(ByteBuffer.wrap(ack), sender) } catch (_: Throwable) {}
                            }
                            winChan = ch
                            winPeer = sender
                            method = when {
                                kindTag == "v6" -> "ipv6_direct"
                                kindTag == "bday" || stg == 3 -> "birthday_collision"
                                samePub && sender.address.hostAddress == peerLanIp -> "lan_direct"
                                stg == 2 -> "stride_predict"
                                else -> "stun_direct"
                            }
                            established = true
                            break
                        }
                    }
                }

                val elapsedFinal = ((System.nanoTime() - t0) / 1_000_000L).toInt()
                if (!established || winChan == null || winPeer == null) {
                    onResult(JSONObject().apply {
                        put("punch_id", punchId)
                        put("ok", false)
                        put("method", "timeout")
                        put("elapsed_ms", elapsedFinal)
                        put("rtt_ms", 0)
                        put("sockets_opened", socketsOpened)
                        put("probes_sent", probesSent)
                    })
                    return
                }

                // Upgrade winning channel buffers & close all non-winning sockets immediately!
                try {
                    winChan?.socket()?.receiveBufferSize = 4 * 1024 * 1024
                    winChan?.socket()?.sendBufferSize = 4 * 1024 * 1024
                } catch (_: Throwable) {}
                closeNonWinning()

                onResult(JSONObject().apply {
                    put("punch_id", punchId)
                    put("ok", true)
                    put("method", method)
                    put("elapsed_ms", elapsedFinal)
                    put("rtt_ms", elapsedFinal.coerceAtMost(250))
                    put("sockets_opened", socketsOpened)
                    put("probes_sent", probesSent)
                })

                // Enter zero-copy relay loop between winChan (remote Host) <-> lanChan (local WebView WebRTC)
                runRelayLoop()
            } finally {
                try { selector.close() } catch (_: Throwable) {}
                closeAllSockets()
                sessions.remove(punchId)
            }
        }

        private fun runRelayLoop() {
            val wChan = winChan ?: return
            val lChan = lanChan ?: return
            val relaySel = Selector.open()
            try {
                wChan.register(relaySel, SelectionKey.OP_READ, "win")
                lChan.register(relaySel, SelectionKey.OP_READ, "lan")

                val rxRaw = ByteArray(65536)
                val rxBuf = ByteBuffer.wrap(rxRaw)
                val txRaw = ByteArray(65536)
                System.arraycopy(dataPrefix, 0, txRaw, 0, 8)
                val txPayloadBuf = ByteBuffer.wrap(txRaw, 8, txRaw.size - 8)

                var lastKaMs = System.currentTimeMillis()
                lastActiveMs = lastKaMs

                while (!stopped.get()) {
                    val nowMs = System.currentTimeMillis()
                    if (nowMs - lastActiveMs > 120_000L) break
                    if (nowMs - lastKaMs >= 3000L) {
                        lastKaMs = nowMs
                        val wp = winPeer
                        if (wp != null) {
                            val ka = packPunchPacket(secret, tag, 0, PUNCH_KEEPALIVE, 0)
                            try { wChan.send(ByteBuffer.wrap(ka), wp) } catch (_: Throwable) {}
                        }
                    }

                    val ready = relaySel.select(50)
                    if (ready <= 0) continue
                    val it = relaySel.selectedKeys().iterator()
                    while (it.hasNext()) {
                        val key = it.next()
                        it.remove()
                        if (!key.isValid || !key.isReadable) continue
                        val roleTag = key.attachment() as? String ?: ""

                        if (roleTag == "win") {
                            var drained = 0
                            while (drained < 64) {
                                rxBuf.clear()
                                val raddr = try { wChan.receive(rxBuf) as? InetSocketAddress } catch (_: Throwable) { null } ?: break
                                drained++
                                val n = rxBuf.position()
                                if (n <= 0) continue

                                // Control punch packet (SYN / SYN_ACK / ACK / KEEPALIVE, v2 obfuscated or v1 legacy)
                                if (n in 36..64 && (
                                        (rxRaw[0] == punchObf[0] && rxRaw[1] == punchObf[1] && rxRaw[2] == punchObf[2] && rxRaw[3] == punchObf[3]) ||
                                        (n == 36 && rxRaw[0] == PUNCH_MAGIC[0] && rxRaw[1] == PUNCH_MAGIC[1] && rxRaw[2] == PUNCH_MAGIC[2] && rxRaw[3] == PUNCH_MAGIC[3])
                                    )) {
                                    val up = unpackPeerPunchPacket(rxRaw, n, secret, tag)
                                    if (up != null) {
                                        if (up.second == PUNCH_SYN_ACK || up.second == PUNCH_ACK || up.second == PUNCH_KEEPALIVE) {
                                            winPeer = raddr
                                        }
                                        if (up.second == PUNCH_SYN) {
                                            val rep = packPunchPacket(secret, tag, up.first, PUNCH_SYN_ACK, up.third)
                                            try { wChan.send(ByteBuffer.wrap(rep), raddr) } catch (_: Throwable) {}
                                        } else if (up.second == PUNCH_SYN_ACK) {
                                            val ack = packPunchPacket(secret, tag, up.first, PUNCH_ACK, up.third)
                                            try { wChan.send(ByteBuffer.wrap(ack), raddr) } catch (_: Throwable) {}
                                        }
                                        lastActiveMs = nowMs
                                        continue
                                    }
                                }

                                // Authenticated data packet (v2 obfuscated or v1 legacy)
                                if (n <= 8) continue
                                var prefixOk = true
                                for (i in 0 until 8) {
                                    if (rxRaw[i] != dataPrefix[i]) {
                                        prefixOk = false
                                        break
                                    }
                                }
                                if (!prefixOk) {
                                    prefixOk = true
                                    for (i in 0 until 8) {
                                        if (rxRaw[i] != legacyDataPrefix[i]) {
                                            prefixOk = false
                                            break
                                        }
                                    }
                                }
                                if (!prefixOk) continue
                                winPeer = raddr
                                lastActiveMs = nowMs

                                val plen = n - 8
                                val isStunResp = plen >= 20 &&
                                    rxRaw[8] == 0x01.toByte() && rxRaw[9] == 0x01.toByte() &&
                                    ByteBuffer.wrap(rxRaw, 12, 4).int == STUN_MAGIC_COOKIE

                                var bp = browserPeer
                                if (isStunResp) {
                                    val txKey = Base64.getEncoder().encodeToString(rxRaw.copyOfRange(16, 28))
                                    val rec = stunTxPeers.remove(txKey)
                                    if (rec != null) bp = rec.first
                                }
                                if (bp != null) {
                                    val bpAddr = bp.address
                                    if (isStunResp && answerIcePwd.isNotEmpty() && bpAddr is Inet4Address) {
                                        val rewritten = rewriteStunResponseXorMappedIpv4(rxRaw, 8, plen, bpAddr, bp.port, answerIcePwd)
                                        try { lChan.send(ByteBuffer.wrap(rewritten), bp) } catch (_: Throwable) {}
                                    } else {
                                        try { lChan.send(ByteBuffer.wrap(rxRaw, 8, plen), bp) } catch (_: Throwable) {}
                                    }
                                }
                            }
                        } else if (roleTag == "lan") {
                            var drained = 0
                            while (drained < 64) {
                                txPayloadBuf.clear()
                                val baddr = try { lChan.receive(txPayloadBuf) as? InetSocketAddress } catch (_: Throwable) { null } ?: break
                                drained++
                                val n = txPayloadBuf.position()
                                if (n <= 0) continue

                                val b0 = txRaw[8].toInt() and 0xFF
                                val isStun = n >= 20 && b0 <= 3 && ByteBuffer.wrap(txRaw, 12, 4).int == STUN_MAGIC_COOKIE
                                if (isStun) {
                                    if (stunTxPeers.size >= 64) {
                                        val firstKey = stunTxPeers.keys.firstOrNull()
                                        if (firstKey != null) stunTxPeers.remove(firstKey)
                                    }
                                    val txKey = Base64.getEncoder().encodeToString(txRaw.copyOfRange(16, 28))
                                    stunTxPeers[txKey] = baddr to nowMs
                                    val mediaActive = mediaPeerMs > 0L && (nowMs - mediaPeerMs) <= 4000L
                                    val hasUseCand = hasStunUseCandidate(txRaw, 8, n)
                                    if (browserPeer == null || hasUseCand || !mediaActive) {
                                        browserPeer = baddr
                                    }
                                } else {
                                    // RFC 7983 non-STUN packet (DTLS/RTP/RTCP) locks active WebRTC media peer
                                    browserPeer = baddr
                                    mediaPeerMs = nowMs
                                }

                                val wp = winPeer ?: continue
                                try {
                                    wChan.send(ByteBuffer.wrap(txRaw, 0, 8 + n), wp)
                                    lastActiveMs = nowMs
                                } catch (_: Throwable) {}
                            }
                        }
                    }
                }
            } finally {
                try { relaySel.close() } catch (_: Throwable) {}
            }
        }
    }
}
