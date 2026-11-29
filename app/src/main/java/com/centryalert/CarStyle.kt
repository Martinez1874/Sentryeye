package com.centryalert

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * El coche de la app: el mismo que «Pantalla → Personalizar el coche» del panel web (modelo, imagen
 * propia de ese modelo y color de la carrocería). Se guarda en el servidor, así que lo que se cambie
 * aquí o en el panel se ve en los dos; el servidor avisa al momento (evento «car» del stream).
 */
object CarStyle {
    /** Cambia cada vez que hay una imagen nueva del coche: la pantalla la vuelve a cargar. */
    val version = kotlinx.coroutines.flow.MutableStateFlow(0)

    val MODELS = mapOf("s" to "Model S", "3" to "Model 3", "y" to "Model Y", "x" to "Model X")

    /** Los mismos colores que la paleta de «Personalizar el coche» del panel. "" = color original de la imagen. */
    val COLORS = listOf(
        "" to "Original", "#a3161b" to "Rojo", "#e9e9e6" to "Blanco", "#121315" to "Negro", "#3c4045" to "Gris oscuro",
        "#a9adb2" to "Plata", "#1e3a8f" to "Azul", "#2f5d50" to "Verde", "#c96a1c" to "Naranja",
    )

    private const val PREFS = "car_style"

    private fun file(context: Context) = File(context.filesDir, "car.png")

    fun color(context: Context): String = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString("color", "") ?: ""

    /** Nombre del modelo elegido en el servidor (Model S, 3, Y o X). */
    fun modelName(context: Context): String =
        MODELS[context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString("model", "s")] ?: "Model S"

    /** Imagen ya preparada (o null si aún no se ha descargado). */
    fun cached(context: Context): Bitmap? = file(context).takeIf { it.exists() }?.let { BitmapFactory.decodeFile(it.path) }

    private fun open(url: String, token: String, method: String = "GET", body: String? = null): HttpURLConnection =
        (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = method
            connectTimeout = 15000
            readTimeout = 30000
            setRequestProperty("Authorization", "Bearer $token")
            setRequestProperty("User-Agent", "SentryEye-Android-Nativa")
            if (body != null) {
                doOutput = true
                setRequestProperty("Content-Type", "application/json")
                outputStream.use { it.write(body.toByteArray()) }
            }
        }

    /** Descarga el estilo del servidor y, si ha cambiado, prepara la imagen. Devuelve la imagen si es nueva. */
    fun sync(context: Context, url: String, token: String, force: Boolean = false): Bitmap? {
        val c = open("$url/api/v1/car/style", token)
        val st = try {
            if (c.responseCode != 200) return null
            JSONObject(c.inputStream.bufferedReader().use { it.readText() })
        } finally {
            c.disconnect()
        }
        return apply(context, url, token, st, force)
    }

    /** Cambia el color en el servidor (el mismo que Pantalla → Personalizar el coche) sin tocar el modelo, y prepara la imagen. */
    fun setColor(context: Context, url: String, token: String, color: String): Bitmap? {
        val c = open("$url/api/v1/car/style", token, "POST", JSONObject().put("color", color).toString())
        val st = try {
            val code = c.responseCode
            val text = (if (code in 200..299) c.inputStream else c.errorStream)?.bufferedReader()?.use { it.readText() }.orEmpty()
            val j = runCatching { JSONObject(text) }.getOrNull()
            if (code !in 200..299 || j == null || j.optBoolean("demo")) throw DeviceAuth.ApiException(if (j?.optBoolean("demo") == true) "demo" else "http_$code", code)
            j
        } finally {
            c.disconnect()
        }
        return apply(context, url, token, st, true)
    }

    private fun apply(context: Context, url: String, token: String, st: JSONObject, force: Boolean): Bitmap? {
        val color = st.optString("color", "")
        // el modelo elegido en el panel; sin imagen propia de ese modelo, el Model S del servidor (igual que screen.js → carSrc)
        val model = st.optString("model", "s").takeIf { it in MODELS } ?: "s"
        val ts = st.optJSONObject("images")?.optLong(model, 0L) ?: 0L
        val key = "$model|$color|$ts"
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        if (!force && prefs.getString("key", null) == key && file(context).exists()) return null
        val src = if (ts > 0) "$url/api/v1/car/image/$model" else "$url/static/car_s.webp?v=1"
        val c = open(src, token)
        val raw = try {
            if (c.responseCode != 200) return null
            BitmapFactory.decodeStream(c.inputStream)
        } finally {
            c.disconnect()
        } ?: return null
        val out = if (color.matches(Regex("^#[0-9a-fA-F]{6}$"))) recolor(raw, color) else raw
        file(context).outputStream().use { out.compress(Bitmap.CompressFormat.PNG, 100, it) }
        prefs.edit().putString("key", key).putString("color", color).putString("model", model).apply()
        version.value = version.value + 1
        return out
    }

    // ---------- cambio de color: el mismo cálculo que screen.js (recolor) ----------

    private fun rgb2hsl(r0: Int, g0: Int, b0: Int): FloatArray {
        val r = r0 / 255f; val g = g0 / 255f; val b = b0 / 255f
        val mx = max(r, max(g, b)); val mn = min(r, min(g, b)); val l = (mx + mn) / 2; val d = mx - mn
        var h = 0f; var s = 0f
        if (d != 0f) {
            s = if (l > .5f) d / (2 - mx - mn) else d / (mx + mn)
            h = when (mx) {
                r -> (g - b) / d + (if (g < b) 6 else 0)
                g -> (b - r) / d + 2
                else -> (r - g) / d + 4
            } / 6f
        }
        return floatArrayOf(h, s, l)
    }

    private fun hsl2rgb(h: Float, s: Float, l: Float): IntArray {
        if (s == 0f) { val v = (l * 255).roundToInt(); return intArrayOf(v, v, v) }
        fun f(p: Float, q: Float, t0: Float): Float {
            var t = t0
            if (t < 0) t += 1f
            if (t > 1) t -= 1f
            return when {
                t < 1f / 6 -> p + (q - p) * 6 * t
                t < .5f -> q
                t < 2f / 3 -> p + (q - p) * (2f / 3 - t) * 6
                else -> p
            }
        }
        val q = if (l < .5f) l * (1 + s) else l + s - l * s
        val p = 2 * l - q
        return intArrayOf((f(p, q, h + 1f / 3) * 255).roundToInt(), (f(p, q, h) * 255).roundToInt(), (f(p, q, h - 1f / 3) * 255).roundToInt())
    }

    fun recolor(src: Bitmap, hex: String): Bitmap {
        val w = src.width; val hgt = src.height
        val px = IntArray(w * hgt)
        src.copy(Bitmap.Config.ARGB_8888, false).getPixels(px, 0, w, 0, 0, w, hgt)
        val hist = IntArray(36)
        var i = 0
        while (i < px.size) {
            val p = px[i]
            val hs = rgb2hsl(p shr 16 and 255, p shr 8 and 255, p and 255)
            if (hs[1] > .35f && hs[2] > .12f && hs[2] < .85f) hist[(hs[0] * 36).toInt() % 36]++
            i += 4
        }
        var best = 0
        for (k in 1 until 36) if (hist[k] > hist[best]) best = k
        val srcH = (best + .5f) / 36
        var ls = 0f; var ln = 0
        i = 0
        while (i < px.size) {
            val p = px[i]
            val hs = rgb2hsl(p shr 16 and 255, p shr 8 and 255, p and 255)
            var dh = abs(hs[0] - srcH); dh = min(dh, 1 - dh)
            if (hs[1] > .35f && dh < .06f) { ls += hs[2]; ln++ }
            i += 4
        }
        val srcL = if (ln > 0) ls / ln else .4f
        val t = hex.substring(1).toInt(16)
        val tg = rgb2hsl(t shr 16 and 255, t shr 8 and 255, t and 255)
        for (k in px.indices) {
            val p = px[k]
            val r = p shr 16 and 255; val g = p shr 8 and 255; val b = p and 255
            val hs = rgb2hsl(r, g, b)
            var d2 = abs(hs[0] - srcH); d2 = min(d2, 1 - d2)
            val wgt = ((hs[1] - .12f) / .25f).coerceIn(0f, 1f) * ((.09f - d2) / .04f).coerceIn(0f, 1f)
            if (wgt <= 0f) continue
            val nl = (hs[2] + (tg[2] - srcL) * (1 - abs(hs[2] - .5f))).coerceIn(0f, 1f)
            val ns = if (tg[1] < .12f) tg[1] else min(1f, hs[1] * (tg[1] / .75f + .15f))
            val o = hsl2rgb(tg[0], ns, nl)
            val nr = (r * (1 - wgt) + o[0] * wgt).roundToInt()
            val ng = (g * (1 - wgt) + o[1] * wgt).roundToInt()
            val nb = (b * (1 - wgt) + o[2] * wgt).roundToInt()
            px[k] = (p and -0x1000000) or (nr shl 16) or (ng shl 8) or nb
        }
        return Bitmap.createBitmap(px, w, hgt, Bitmap.Config.ARGB_8888)
    }
}
