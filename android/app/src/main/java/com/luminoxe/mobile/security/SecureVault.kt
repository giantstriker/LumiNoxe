package com.luminoxe.mobile.security

import android.content.SharedPreferences
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Shared hardware-backed Android Keystore AES-256-GCM encrypted vault.
 * Used at rest for Direct identities/profiles and Hub server URL / app mode settings.
 * Zero runtime overhead during active streaming.
 */
object SecureVault {
    private const val ALIAS = "luminoxe-direct-v1"
    private const val PREFIX = "enc:v1:"

    @Synchronized
    private fun getOrCreateKey(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(
            KeyGenParameterSpec.Builder(
                ALIAS,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build()
        )
        return generator.generateKey()
    }

    fun encrypt(plain: String): String {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, getOrCreateKey())
        val raw = cipher.iv + cipher.doFinal(plain.toByteArray(Charsets.UTF_8))
        return Base64.encodeToString(raw, Base64.NO_WRAP)
    }

    fun decrypt(encoded: String): String {
        val payload = if (encoded.startsWith(PREFIX)) encoded.substring(PREFIX.length) else encoded
        val bytes = Base64.decode(payload, Base64.NO_WRAP)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, getOrCreateKey(), GCMParameterSpec(128, bytes, 0, 12))
        return String(cipher.doFinal(bytes, 12, bytes.size - 12), Charsets.UTF_8)
    }

    fun putString(prefs: SharedPreferences, key: String, value: String) {
        val stored = runCatching { PREFIX + encrypt(value) }.getOrNull() ?: return
        prefs.edit().putString(key, stored).apply()
    }

    fun getString(prefs: SharedPreferences, key: String, default: String = ""): String {
        val raw = prefs.getString(key, null) ?: return default
        if (raw.startsWith(PREFIX)) {
            return runCatching { decrypt(raw) }.getOrDefault(default)
        }
        // Seamless one-time migration of legacy plaintext setting into Keystore AES-GCM
        putString(prefs, key, raw)
        return raw
    }
}
