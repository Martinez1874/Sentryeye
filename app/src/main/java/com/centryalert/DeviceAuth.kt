package com.centryalert

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Device credential storage protected by an AES-GCM key held in Android Keystore.
 * The raw device bearer token is never written to disk in plaintext.
 */
object DeviceAuth {
    private const val API = "https://centryalert-api.jose-martinez1874.workers.dev"
    private const val PREFS = "sentry_secure"
    private const val TOKEN = "device_token_enc"
    private const val KEY_ALIAS = "sentryalert_device_key"

    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(KEY_ALIAS, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(
            KeyGenParameterSpec.Builder(
                KEY_ALIAS,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT
            ).setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setRandomizedEncryptionRequired(true)
                .build()
        )
        return generator.generateKey()
    }

    private fun saveToken(context: Context, token: String) {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key())
        val encrypted = cipher.doFinal(token.toByteArray(Charsets.UTF_8))
        val packed = cipher.iv + encrypted
        val encoded = Base64.encodeToString(packed, Base64.NO_WRAP)
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .edit().putString(TOKEN, encoded).apply()
    }

    private fun readToken(context: Context): String? {
        val encoded = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(TOKEN, null) ?: return null
        return try {
            val packed = Base64.decode(encoded, Base64.NO_WRAP)
            val iv = packed.copyOfRange(0, 12)
            val ciphertext = packed.copyOfRange(12, packed.size)
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, iv))
            String(cipher.doFinal(ciphertext), Charsets.UTF_8)
        } catch (_: Exception) {
            null
        }
    }

    private val USER_AGENT =
        "SentryAlert/${BuildConfig.VERSION_NAME} (Android ${android.os.Build.VERSION.RELEASE}; " +
            "${android.os.Build.MANUFACTURER} ${android.os.Build.MODEL})".replace(Regex("[^\\x20-\\x7E]"), "")

    private fun request(url: String, method: String, bearer: String? = null): HttpURLConnection {
        val connection = (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = method
            connectTimeout = 15000
            readTimeout = 20000
            instanceFollowRedirects = false
            setRequestProperty("Accept", "application/json")
            setRequestProperty("User-Agent", USER_AGENT)
            if (bearer != null) setRequestProperty("Authorization", "Bearer $bearer")
        }
        return connection
    }

    private fun register(context: Context): String {
        val connection = request("$API/v1/devices", "POST").apply {
            doOutput = true
            setRequestProperty("Content-Type", "application/json")
        }
        try {
            connection.outputStream.use { it.write("{}".toByteArray()) }
            val code = connection.responseCode
            val body = (if (code in 200..299) connection.inputStream else connection.errorStream)
                ?.bufferedReader()?.use { it.readText() }.orEmpty()
            if (code != 201) throw IllegalStateException("No se pudo registrar el dispositivo (HTTP $code)")
            val token = JSONObject(body).getString("device_token")
            saveToken(context, token)
            return token
        } finally {
            connection.disconnect()
        }
    }

    fun isTeslaLinked(context: Context): Boolean {
        val token = readToken(context) ?: return false
        val connection = request("$API/v1/tesla/status", "GET", token)
        try {
            val code = connection.responseCode
            val body = (if (code in 200..299) connection.inputStream else connection.errorStream)
                ?.bufferedReader()?.use { it.readText() }.orEmpty()
            if (code != 200) return false
            return JSONObject(body).optBoolean("linked", false)
        } finally {
            connection.disconnect()
        }
    }

    class ApiException(val code: String, val httpStatus: Int) : Exception(code)

    /** Latest vehicle summary. `force` skips the server's "let the car sleep" shortcut. */
    fun fetchSummary(context: Context, force: Boolean = false): VehicleSummary {
        val token = readToken(context) ?: throw ApiException("tesla_not_linked", 404)
        val connection = request("$API/v1/vehicle/summary" + if (force) "?force=1" else "", "GET", token)
        try {
            val code = connection.responseCode
            val body = (if (code in 200..299) connection.inputStream else connection.errorStream)
                ?.bufferedReader()?.use { it.readText() }.orEmpty()
            if (code != 200) {
                val error = runCatching { JSONObject(body).optString("error") }.getOrNull().orEmpty()
                throw ApiException(error.ifBlank { "http_$code" }, code)
            }
            return VehicleSummary.fromJson(JSONObject(body))
        } finally {
            connection.disconnect()
        }
    }

    /** Sends the Firebase Cloud Messaging token so the server can push real-time alerts. */
    fun registerPushToken(context: Context, fcmToken: String) {
        val token = readToken(context) ?: return
        val connection = request("$API/v1/push/register", "POST", token).apply {
            doOutput = true
            setRequestProperty("Content-Type", "application/json")
        }
        try {
            connection.outputStream.use { it.write(JSONObject().put("token", fcmToken).toString().toByteArray()) }
            val code = connection.responseCode
            if (code !in 200..299) throw ApiException("http_$code", code)
        } finally {
            connection.disconnect()
        }
    }

    /** Registers the RGPD consent evidence. Returns the server response, or null on failure. */
    fun postConsent(context: Context, payload: JSONObject): JSONObject? {
        val token = readToken(context) ?: runCatching { register(context) }.getOrNull() ?: return null
        val connection = request("$API/v1/consent/accept", "POST", token).apply {
            doOutput = true
            setRequestProperty("Content-Type", "application/json")
        }
        return try {
            connection.outputStream.use { it.write(payload.toString().toByteArray()) }
            val code = connection.responseCode
            val body = (if (code in 200..299) connection.inputStream else connection.errorStream)
                ?.bufferedReader()?.use { it.readText() }.orEmpty()
            if (code in 200..299) JSONObject(body) else null
        } catch (_: Exception) {
            null
        } finally {
            connection.disconnect()
        }
    }

    /** Marks the consent as withdrawn on the server (best effort). */
    fun withdrawConsent(context: Context) {
        val token = readToken(context) ?: return
        val connection = request("$API/v1/consent/withdraw", "POST", token).apply {
            doOutput = true
            setRequestProperty("Content-Type", "application/json")
        }
        try {
            connection.outputStream.use { it.write("{}".toByteArray()) }
            connection.responseCode
        } catch (_: Exception) {
        } finally {
            connection.disconnect()
        }
    }

    /** Asks the server to send a real push to this device. Returns the server's reason string. */
    fun sendTestPush(context: Context): String {
        val token = readToken(context) ?: return "no_device"
        val connection = request("$API/v1/push/test", "POST", token).apply {
            doOutput = true
            setRequestProperty("Content-Type", "application/json")
        }
        return try {
            connection.outputStream.use { it.write("{}".toByteArray()) }
            val code = connection.responseCode
            val body = (if (code in 200..299) connection.inputStream else connection.errorStream)
                ?.bufferedReader()?.use { it.readText() }.orEmpty()
            if (code in 200..299) JSONObject(body).optString("reason", "ok") else "http_$code"
        } catch (e: Exception) {
            "network_error"
        } finally {
            connection.disconnect()
        }
    }

    /** Alerts stored on the server that this phone has not shown yet (oldest first). */
    fun fetchPendingEvents(context: Context): org.json.JSONArray {
        val token = readToken(context) ?: return org.json.JSONArray()
        val connection = request("$API/v1/events/pending", "GET", token)
        return try {
            val code = connection.responseCode
            val body = (if (code in 200..299) connection.inputStream else connection.errorStream)
                ?.bufferedReader()?.use { it.readText() }.orEmpty()
            if (code in 200..299) JSONObject(body).optJSONArray("events") ?: org.json.JSONArray() else org.json.JSONArray()
        } catch (_: Exception) {
            org.json.JSONArray()
        } finally {
            connection.disconnect()
        }
    }

    /** Confirms the given alerts as delivered so the server stops re-sending them. */
    fun ackEvents(context: Context, eventIds: List<String>) {
        if (eventIds.isEmpty()) return
        val token = readToken(context) ?: return
        val connection = request("$API/v1/events/ack", "POST", token).apply {
            doOutput = true
            setRequestProperty("Content-Type", "application/json")
        }
        try {
            val payload = JSONObject().put("event_ids", org.json.JSONArray(eventIds))
            connection.outputStream.use { it.write(payload.toString().toByteArray()) }
            connection.responseCode
        } catch (_: Exception) {
        } finally {
            connection.disconnect()
        }
    }

    fun unlinkTesla(context: Context) {
        val token = readToken(context) ?: return
        val connection = request("$API/v1/tesla/unlink", "POST", token).apply {
            doOutput = true
            setRequestProperty("Content-Type", "application/json")
        }
        try {
            connection.outputStream.use { it.write("{}".toByteArray()) }
            val code = connection.responseCode
            if (code !in 200..299) throw ApiException("http_$code", code)
        } finally {
            connection.disconnect()
        }
    }

    /** Human-readable Spanish explanation for API error codes. */
    fun describeError(error: Throwable): String = when ((error as? ApiException)?.code) {
        "partner_not_registered" -> "La app aún no está registrada en la Fleet API de Tesla para esta región. Falta el paso de registro partner (ver docs)."
        "tesla_reauth_required" -> "La autorización de Tesla ha caducado o se revocó. Vuelve a vincular la cuenta."
        "tesla_scope_missing" -> "Falta un permiso en la autorización de Tesla. Vuelve a vincular la cuenta y acepta todos los permisos."
        "wrong_region" -> "Tu cuenta Tesla pertenece a otra región. Hay que cambiar TESLA_AUDIENCE en el servidor."
        "no_vehicles" -> "Tu cuenta Tesla no tiene vehículos asociados."
        "rate_limited" -> "Demasiadas consultas a Tesla. Inténtalo en unos minutos."
        "tesla_not_linked" -> "Cuenta Tesla sin vincular."
        "device_auth_required" -> "Este teléfono no está registrado en el servidor. Vuelve a vincular la cuenta."
        null -> "Sin conexión con el servidor. Comprueba tu conexión a Internet."
        else -> "Error al consultar Tesla (${(error as ApiException).code})."
    }

    fun startTeslaAuthorization(context: Context): String {
        val token = readToken(context) ?: register(context)
        val connection = request("$API/oauth/start", "GET", token)
        try {
            val code = connection.responseCode
            val location = connection.getHeaderField("Location")
            if (code !in 300..399 || location.isNullOrBlank()) {
                throw IllegalStateException("El servidor no ha podido iniciar la autorización (HTTP $code)")
            }
            return location
        } finally {
            connection.disconnect()
        }
    }
}
