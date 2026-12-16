package com.luminoxe.mobile

import android.content.Context
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.hardware.input.InputManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.view.InputDevice
import org.json.JSONArray
import org.json.JSONObject
import java.util.Locale

/**
 * Native Android 12+ (API 31+) external gamepad 6-axis IMU reader via InputDevice.getSensorManager().
 * Reads Bluetooth & USB PS4 / DualSense / Switch Pro / compatible controllers WITHOUT detaching
 * kernel HID drivers, so WebView's standard Gamepad API keeps receiving all buttons/sticks/triggers.
 */
class ControllerGyroManager(
    context: Context,
    private val onImuSample: (
        gx: Double, gy: Double, gz: Double,
        ax: Double, ay: Double, az: Double,
        kind: String, srcTag: String, devName: String
    ) -> Unit
) : InputManager.InputDeviceListener {

    companion object {
        private const val RAD_TO_DEG = 57.29577951308232
        private const val G_STD = 9.80665
        private const val SONY_VID = 0x054C
        private const val NINTENDO_VID = 0x057E
        private const val MIN_DISPATCH_NS = 6_200_000L // ~160 Hz cap for smooth WebView JS delivery
    }

    private val inputManager = context.getSystemService(Context.INPUT_SERVICE) as InputManager
    private val mainHandler = Handler(Looper.getMainLooper())

    @Volatile private var running = false
    @Volatile private var activeDeviceId = -1
    @Volatile private var activeName = ""
    @Volatile private var activeKind = "ps4"
    @Volatile private var activeSrcTag = "APK-IMU"
    @Volatile private var lastError = ""
    @Volatile private var currentHz = 0

    private var activeSensorManager: SensorManager? = null
    private var lastAx = 0.0
    private var lastAy = G_STD
    private var lastAz = 0.0
    private var lastDispatchNs = 0L
    private var winStartNs = 0L
    private var winCount = 0

    private val sensorListener = object : SensorEventListener {
        override fun onSensorChanged(event: SensorEvent) {
            if (!running) return
            when (event.sensor.type) {
                Sensor.TYPE_ACCELEROMETER -> {
                    if (event.values.size >= 3) {
                        lastAx = event.values[0].toDouble()
                        lastAy = event.values[1].toDouble()
                        lastAz = event.values[2].toDouble()
                    }
                }
                Sensor.TYPE_GYROSCOPE -> {
                    if (event.values.size < 3) return
                    val nowNs = System.nanoTime()
                    winCount++
                    if (winStartNs == 0L) winStartNs = nowNs
                    val dtWin = nowNs - winStartNs
                    if (dtWin >= 500_000_000L) {
                        currentHz = ((winCount * 1_000_000_000.0) / dtWin).toInt()
                        winCount = 0
                        winStartNs = nowNs
                    }
                    if (nowNs - lastDispatchNs < MIN_DISPATCH_NS) return
                    lastDispatchNs = nowNs

                    // Android TYPE_GYROSCOPE is rad/s -> convert to deg/s for Moonlight ControllerMotion
                    val gx = event.values[0].toDouble() * RAD_TO_DEG
                    val gy = event.values[1].toDouble() * RAD_TO_DEG
                    val gz = event.values[2].toDouble() * RAD_TO_DEG
                    onImuSample(gx, gy, gz, lastAx, lastAy, lastAz, activeKind, activeSrcTag, activeName)
                }
            }
        }

        override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) = Unit
    }

    fun start() {
        running = true
        lastError = ""
        try {
            inputManager.registerInputDeviceListener(this, mainHandler)
        } catch (_: Throwable) {}
        attachBestController()
    }

    fun stop() {
        running = false
        try {
            inputManager.unregisterInputDeviceListener(this)
        } catch (_: Throwable) {}
        detachSensors()
    }

    fun pauseSensors() {
        detachSensors()
    }

    fun resumeIfRunning() {
        if (running && activeDeviceId < 0) {
            attachBestController()
        }
    }

    override fun onInputDeviceAdded(deviceId: Int) {
        if (running && activeDeviceId < 0) {
            attachBestController()
        }
    }

    override fun onInputDeviceChanged(deviceId: Int) {
        if (running && activeDeviceId < 0) {
            attachBestController()
        }
    }

    override fun onInputDeviceRemoved(deviceId: Int) {
        if (deviceId == activeDeviceId) {
            detachSensors()
            if (running) {
                attachBestController()
            }
        }
    }

    private fun isGamepad(dev: InputDevice): Boolean {
        if (dev.isVirtual) return false
        val src = dev.sources
        val isGp = (src and InputDevice.SOURCE_GAMEPAD) == InputDevice.SOURCE_GAMEPAD
        val isJs = (src and InputDevice.SOURCE_JOYSTICK) == InputDevice.SOURCE_JOYSTICK
        return isGp || isJs
    }

    private fun classifyKind(dev: InputDevice): String {
        val vid = dev.vendorId
        val pid = dev.productId
        val low = (dev.name ?: "").lowercase(Locale.US)
        if (vid == SONY_VID) {
            return if (pid == 0x0CE6 || pid == 0x0DF2 || low.contains("dualsense")) "ps5" else "ps4"
        }
        if (vid == NINTENDO_VID) return "ns"
        if (low.contains("dualsense") || low.contains("ps5")) return "ps5"
        if (low.contains("pro controller") || low.contains("joy-con") || low.contains("switch") || low.contains("nintendo")) return "ns"
        return "ps4"
    }

    private fun detachSensors() {
        try {
            activeSensorManager?.unregisterListener(sensorListener)
        } catch (_: Throwable) {}
        activeSensorManager = null
        activeDeviceId = -1
        currentHz = 0
        winCount = 0
        winStartNs = 0L
    }

    private fun attachBestController() {
        detachSensors()
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) {
            lastError = "Android ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT}) < Android 12 (API 31)"
            return
        }
        val ids = InputDevice.getDeviceIds()
        var bestDev: InputDevice? = null
        var bestScore = -1
        for (id in ids) {
            val dev = InputDevice.getDevice(id) ?: continue
            if (!isGamepad(dev)) continue
            val sm = dev.sensorManager
            val gyro = sm.getDefaultSensor(Sensor.TYPE_GYROSCOPE) ?: continue
            val kind = classifyKind(dev)
            val score = when (kind) {
                "ps5" -> 30
                "ns" -> 25
                "ps4" -> 20
                else -> 10
            } + (if (sm.getDefaultSensor(Sensor.TYPE_ACCELEROMETER) != null) 5 else 0) + (if (gyro.minDelay in 1..10000) 2 else 0)
            if (score > bestScore) {
                bestScore = score
                bestDev = dev
            }
        }
        if (bestDev == null) {
            lastError = "No external controller with Gyro sensor found"
            return
        }
        val sm = bestDev.sensorManager
        val gyro = sm.getDefaultSensor(Sensor.TYPE_GYROSCOPE)
        val accel = sm.getDefaultSensor(Sensor.TYPE_ACCELEROMETER)
        if (gyro == null) {
            lastError = "Selected controller has no TYPE_GYROSCOPE"
            return
        }
        val kind = classifyKind(bestDev)
        activeDeviceId = bestDev.id
        activeName = bestDev.name ?: kind.uppercase(Locale.US)
        activeKind = kind
        activeSrcTag = when (kind) {
            "ps5" -> "APK-PS5"
            "ns" -> "APK-NS"
            else -> "APK-PS4"
        }
        activeSensorManager = sm
        lastAx = 0.0
        lastAy = G_STD
        lastAz = 0.0
        lastError = ""
        try {
            // Request 5000us (200Hz) or fastest supported by controller
            sm.registerListener(sensorListener, gyro, 5000)
            if (accel != null) {
                sm.registerListener(sensorListener, accel, 5000)
            }
        } catch (t: Throwable) {
            lastError = "registerListener: ${t.message}"
            detachSensors()
        }
    }

    fun getStatusJson(): String {
        val root = JSONObject()
        root.put("ok", true)
        root.put("api", Build.VERSION.SDK_INT)
        root.put("release", Build.VERSION.RELEASE ?: "")
        root.put("running", running)
        root.put("activeName", activeName)
        root.put("activeKind", activeKind)
        root.put("hz", currentHz)
        root.put("lastError", lastError)

        val arr = JSONArray()
        for (id in InputDevice.getDeviceIds()) {
            val dev = InputDevice.getDevice(id) ?: continue
            if (!isGamepad(dev)) continue
            val obj = JSONObject()
            obj.put("id", dev.id)
            obj.put("name", dev.name ?: "Controller")
            obj.put("vid", String.format(Locale.US, "0x%04x", dev.vendorId))
            obj.put("pid", String.format(Locale.US, "0x%04x", dev.productId))
            obj.put("kind", classifyKind(dev))
            var hasGyro = false
            var hasAccel = false
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                val sm = dev.sensorManager
                hasGyro = sm.getDefaultSensor(Sensor.TYPE_GYROSCOPE) != null
                hasAccel = sm.getDefaultSensor(Sensor.TYPE_ACCELEROMETER) != null
            }
            obj.put("hasGyro", hasGyro)
            obj.put("hasAccel", hasAccel)
            arr.put(obj)
        }
        root.put("controllers", arr)
        return root.toString()
    }
}
