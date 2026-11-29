package com.centryalert

import android.content.Context
import android.net.Uri
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Conexión con el servidor SentryEye del propietario (Synology).
 *
 * La app ya no usa ningún servidor intermedio: habla directamente con SentryEye usando
 * la URL del servidor y el token de la app (Servidor → paso 9 en SentryEye).
 * El token se guarda cifrado con una clave AES-GCM del Android Keystore.
 */
object DeviceAuth {
    private const val PREFS = "sentry_secure"
    private const val TOKEN = "server_token_enc"
    private const val URL_KEY = "server_url"
    private const val KEY_ALIAS = "sentryalert_device_key"

    class ApiException(val code: String, val httpStatus: Int) : Exception(code)

    // ---------- almacenamiento seguro ----------

    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(KEY_ALIAS, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(
            KeyGenParameterSpec.Builder(KEY_ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setRandomizedEncryptionRequired(true)
                .build()
        )
        return generator.generateKey()
    }

    private fun prefs(context: Context) = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    private fun saveToken(context: Context, token: String) {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key())
        val packed = cipher.iv + cipher.doFinal(token.toByteArray(Charsets.UTF_8))
        prefs(context).edit().putString(TOKEN, Base64.encodeToString(packed, Base64.NO_WRAP)).apply()
    }

    private fun readToken(context: Context): String? {
        val encoded = prefs(context).getString(TOKEN, null) ?: return null
        return try {
            val packed = Base64.decode(encoded, Base64.NO_WRAP)
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, packed.copyOfRange(0, 12)))
            String(cipher.doFinal(packed.copyOfRange(12, packed.size)), Charsets.UTF_8)
        } catch (_: Exception) {
            null
        }
    }

    fun serverUrl(context: Context): String? = prefs(context).getString(URL_KEY, null)

    /** Dirección y token del servidor (null si no está vinculada). */
    fun credentials(context: Context): Pair<String, String>? {
        Net.install(context)
        val u = serverUrl(context) ?: return null
        val t = readToken(context) ?: return null
        return u to t
    }

    fun isPaired(context: Context) = serverUrl(context) != null && readToken(context) != null

    /**
     * "josephkarlsen.sytes.net" → "https://josephkarlsen.sytes.net".
     * En casa también vale la IP del Synology sin https: "192.168.1.50:8787" → "http://192.168.1.50:8787".
     * http:// solo se acepta con direcciones de la red local (nunca por Internet sin cifrar).
     */
    fun normalizeUrl(raw: String): String {
        var u = raw.trim().trimEnd('/')
        if (u.isEmpty()) throw ApiException("bad_url", 0)
        if (!u.startsWith("http://", true) && !u.startsWith("https://", true)) {
            val host = u.substringBefore('/').substringBefore(':')
            u = (if (isLocal(host)) "http://" else "https://") + u
        }
        val parsed = Uri.parse(u)
        val host = parsed.host
        if (host.isNullOrBlank()) throw ApiException("bad_url", 0)
        if (parsed.scheme.equals("http", true) && !isLocal(host)) throw ApiException("http_public", 0)
        return u
    }

    /** IP privada (192.168.x.x, 10.x.x.x, 172.16-31.x.x), nombre .local o localhost. */
    fun isLocal(host: String): Boolean {
        val h = host.lowercase()
        if (h == "localhost" || h.endsWith(".local") || h.endsWith(".lan")) return true
        val p = h.split('.').mapNotNull { it.toIntOrNull() }
        if (p.size != 4) return false
        return p[0] == 10 || (p[0] == 192 && p[1] == 168) || (p[0] == 172 && p[1] in 16..31) || p[0] == 127
    }

    // ---------- HTTP ----------

    private fun get(url: String, token: String): JSONObject {
        val c = (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = "GET"
            connectTimeout = 15000
            readTimeout = 20000
            instanceFollowRedirects = false
            setRequestProperty("Accept", "application/json")
            setRequestProperty("Authorization", "Bearer $token")
            setRequestProperty("User-Agent", "SentryEye-Android-Nativa")
        }
        try {
            val code = c.responseCode
            val body = (if (code in 200..299) c.inputStream else c.errorStream)?.bufferedReader()?.use { it.readText() }.orEmpty()
            when {
                code == 401 -> throw ApiException("bad_token", code)
                code == 404 -> throw ApiException("not_sentryeye", code)
                code !in 200..299 -> throw ApiException("http_$code", code)
            }
            return runCatching { JSONObject(body) }.getOrElse { throw ApiException("not_sentryeye", code) }
        } finally {
            c.disconnect()
        }
    }

    private fun auth(context: Context): Pair<String, String> {
        Net.install(context)
        val url = serverUrl(context) ?: throw ApiException("tesla_not_linked", 404)
        val token = readToken(context) ?: throw ApiException("tesla_not_linked", 404)
        return url to token
    }

    /**
     * Comprueba la URL y el token contra el servidor y, si son válidos, los guarda.
     * [fingerprint]: huella SHA-256 del certificado propio del servidor (viene en el enlace de vinculación).
     * Devuelve la huella fijada a mano la primera vez (para enseñarla), o null.
     */
    fun pair(context: Context, rawUrl: String, token: String, fingerprint: String? = null): String? {
        val url = normalizeUrl(rawUrl)
        val t = token.trim()
        if (t.isEmpty()) throw ApiException("bad_token", 0)
        val old = Net.pin(context)
        if (!fingerprint.isNullOrBlank()) Net.setPin(context, fingerprint) else Net.install(context)
        var pinned: String? = null
        val info = try {
            get("$url/api/v1/info", t)
        } catch (e: javax.net.ssl.SSLException) {
            // certificado propio del servidor: se fija la primera vez (si no vino ya la huella en el enlace)
            if (!url.startsWith("https", true) || !fingerprint.isNullOrBlank()) { Net.setPin(context, old); throw ApiException("cert", 0) }
            val fp = runCatching { Net.probe(url) }.getOrNull()
            if (fp == null) { Net.setPin(context, old); throw ApiException("cert", 0) }
            Net.setPin(context, fp)
            pinned = fp
            try {
                get("$url/api/v1/info", t)
            } catch (e2: Exception) {
                Net.setPin(context, old)
                throw e2
            }
        }
        if (!info.has("version")) throw ApiException("not_sentryeye", 200)
        prefs(context).edit().putString(URL_KEY, url).apply()
        saveToken(context, t)
        return pinned
    }

    fun unlinkTesla(context: Context) {
        prefs(context).edit().remove(URL_KEY).remove(TOKEN).apply()
        Net.setPin(context, null)
    }

    /** Estado actual del coche según SentryEye. */
    fun fetchSummary(context: Context, @Suppress("UNUSED_PARAMETER") force: Boolean = false, foreground: Boolean = false): VehicleSummary {
        val (url, token) = auth(context)
        // fg=1: la app está abierta en pantalla (el servidor puede reactivar la telemetría si la había borrado)
        return VehicleSummary.fromJson(get("$url/api/v1/summary" + if (foreground) "?fg=1" else "", token))
    }

    /** Avisos que SentryEye ha detectado con id mayor que [after] (del más antiguo al más nuevo). */
    fun fetchEvents(context: Context, after: Long): JSONArray {
        val (url, token) = auth(context)
        return get("$url/api/v1/events?after=$after", token).optJSONArray("events") ?: JSONArray()
    }

    /** Botón «Activar telemetría»: el servidor la vuelve a poner en el coche (no lo despierta). */
    fun activateTelemetry(context: Context) {
        val (url, token) = auth(context)
        val c = (URL("$url/api/v1/telemetry").openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            connectTimeout = 15000
            readTimeout = 30000
            doOutput = true
            setRequestProperty("Content-Type", "application/json")
            setRequestProperty("Authorization", "Bearer $token")
            setRequestProperty("User-Agent", "SentryEye-Android-Nativa")
        }
        try {
            c.outputStream.use { it.write("{}".toByteArray()) }
            val code = c.responseCode
            if (code == 401) throw ApiException("bad_token", code)
            if (code !in 200..299) throw ApiException("http_$code", code)
        } finally {
            c.disconnect()
        }
    }

    /** Borra avisos también en el servidor: uno (id) o todos. */
    fun deleteEvents(context: Context, id: Long? = null) {
        val (url, token) = auth(context)
        val c = (URL(if (id != null) "$url/api/v1/events/$id" else "$url/api/v1/events?all=1").openConnection() as HttpURLConnection).apply {
            requestMethod = "DELETE"
            connectTimeout = 15000
            readTimeout = 20000
            setRequestProperty("Authorization", "Bearer $token")
            setRequestProperty("User-Agent", "SentryEye-Android-Nativa")
        }
        try {
            val code = c.responseCode
            val text = (if (code in 200..299) c.inputStream else c.errorStream)?.bufferedReader()?.use { it.readText() }.orEmpty()
            if (code == 401) throw ApiException("bad_token", code)
            if (code !in 200..299) throw ApiException("http_$code", code)
            if (runCatching { JSONObject(text).optBoolean("demo") }.getOrDefault(false)) throw ApiException("demo", code)
        } finally {
            c.disconnect()
        }
    }

    /** Ajustes compartidos con el servidor (autonomía y alertas por canal). */
    fun fetchSettings(context: Context): JSONObject {
        val (url, token) = auth(context)
        return get("$url/api/v1/settings", token)
    }

    /** Cambia ajustes en el servidor; devuelve los ajustes ya guardados. */
    fun saveSettings(context: Context, body: JSONObject): JSONObject {
        val (url, token) = auth(context)
        val c = (URL("$url/api/v1/settings").openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            connectTimeout = 15000
            readTimeout = 20000
            doOutput = true
            setRequestProperty("Content-Type", "application/json")
            setRequestProperty("Accept", "application/json")
            setRequestProperty("Authorization", "Bearer $token")
            setRequestProperty("User-Agent", "SentryEye-Android-Nativa")
        }
        try {
            c.outputStream.use { it.write(body.toString().toByteArray()) }
            val code = c.responseCode
            val text = (if (code in 200..299) c.inputStream else c.errorStream)?.bufferedReader()?.use { it.readText() }.orEmpty()
            if (code == 401) throw ApiException("bad_token", code)
            if (code !in 200..299) throw ApiException("http_$code", code)
            val j = JSONObject(text)
            if (j.optBoolean("demo")) throw ApiException("demo", code)
            return j
        } finally {
            c.disconnect()
        }
    }

    /** Explicación en español de los errores. */
    fun describeError(error: Throwable): String = when ((error as? ApiException)?.code) {
        "bad_url" -> "La dirección del servidor no es válida. Ejemplo: https://tu-dominio.com o, en casa, 192.168.1.50:8787"
        "http_public" -> "Sin https solo se puede conectar por la IP de casa (192.168.x.x). Por Internet usa https://tu-dominio."
        "bad_token" -> "El token no es válido. Cópialo del panel web: Servidor → «Vincular la app» (si lo regeneraste, usa el nuevo)."
        "not_sentryeye" -> "En esa dirección no responde un servidor SentryEye 1.0."
        "cert" -> "No se pudo comprobar el certificado del servidor. Usa el enlace «Vincular la app» del panel (Servidor → paso 9)."
        "tesla_not_linked" -> "Esta app no está vinculada a tu servidor SentryEye."
        "demo" -> "Servidor de demostración: los cambios no se guardan."
        null -> "Sin conexión con el servidor SentryEye. Comprueba tu conexión a Internet y la dirección."
        else -> "Error del servidor SentryEye (${(error as ApiException).code})."
    }
}
