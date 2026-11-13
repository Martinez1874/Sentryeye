package com.centryalert

import android.content.ContentValues
import android.content.Context
import android.graphics.Paint
import android.graphics.Typeface
import android.graphics.pdf.PdfDocument
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import org.json.JSONObject
import java.io.File
import java.security.MessageDigest
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * RGPD consent: the versioned privacy-policy text, the evidence sent to the Worker,
 * and the on-device PDF the user can download from Settings.
 *
 * Transparency is the whole point: the policy discloses every category of data that is
 * processed (account/device identifiers, technical connection data including IP address,
 * and the Tesla vehicle data), who processes it and why. Nothing is collected silently.
 */
object Consent {
    /** Bump these (and the texts) whenever the policy or disclaimer changes materially. */
    const val LEGAL_VERSION = "1.0"
    const val DISCLAIMER_VERSION = "1.0"
    const val LEGAL_DATE = "2026-11-13"

    /** Normalised UI language: es / ca / en (fallback en). */
    fun lang(): String = when (Locale.getDefault().language.lowercase()) {
        "es" -> "es"; "ca" -> "ca"; else -> "en"
    }

    fun sha256(text: String): String =
        MessageDigest.getInstance("SHA-256").digest(text.toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it) }

    // ---------- Persistence of the accepted record (for the downloadable PDF) ----------

    private fun prefs(context: Context) =
        context.applicationContext.getSharedPreferences("centryalert_consent", Context.MODE_PRIVATE)

    fun accepted(context: Context): Boolean = prefs(context).getBoolean("accepted", false)

    private fun save(context: Context, record: JSONObject) {
        prefs(context).edit()
            .putBoolean("accepted", true)
            .putString("record", record.toString())
            .apply()
    }

    fun record(context: Context): JSONObject? =
        prefs(context).getString("record", null)?.let { runCatching { JSONObject(it) }.getOrNull() }

    fun clear(context: Context) = prefs(context).edit().clear().apply()

    // ---------- Record the consent on the server ----------

    /**
     * Sends the acceptance evidence to the Worker and stores a local copy for the PDF.
     * Must run off the main thread. Returns the server consent id, or null on failure.
     */
    fun accept(context: Context): String? {
        val language = lang()
        val text = legalText(language)
        val hash = sha256(text)
        val disclaimer = disclaimerText(language)
        val disclaimerHash = sha256(disclaimer)
        val localTime = SimpleDateFormat("dd/MM/yyyy HH:mm:ss", Locale.getDefault()).format(Date())
        val tz = TimeZone.getDefault().id
        val payload = JSONObject()
            .put("text", text).put("text_sha256", hash)
            .put("legal_version", LEGAL_VERSION).put("language", language)
            .put("disclaimer_text", disclaimer).put("disclaimer_sha256", disclaimerHash)
            .put("disclaimer_version", DISCLAIMER_VERSION)
            .put("local_time", localTime).put("tz", tz)

        val result = DeviceAuth.postConsent(context, payload)
        val consentId = result?.optString("consent_id").takeUnless { it.isNullOrBlank() }
            ?: ("local-" + java.util.UUID.randomUUID())
        val acceptedAt = result?.optLong("accepted_at", System.currentTimeMillis() / 1000)
            ?: (System.currentTimeMillis() / 1000)

        save(context, JSONObject()
            .put("consent_id", consentId)
            .put("accepted_at", acceptedAt)
            .put("local_time", localTime).put("tz", tz)
            .put("legal_version", LEGAL_VERSION).put("language", language)
            .put("text", text).put("text_sha256", hash)
            .put("disclaimer_version", DISCLAIMER_VERSION)
            .put("disclaimer_text", disclaimer).put("disclaimer_sha256", disclaimerHash)
            .put("record_sha256", result?.optString("record_sha256") ?: "")
            .put("synced", result != null))
        return consentId
    }

    // ---------- PDF ----------

    /**
     * Builds the signed-consent PDF and saves it to the device's Downloads folder.
     * Returns the saved file name, or null if nothing has been accepted yet.
     */
    fun downloadPdf(context: Context): String? {
        val rec = record(context) ?: return null
        val s = strings(lang())
        val doc = PdfDocument()
        val title = Paint().apply { color = 0xFF111111.toInt(); textSize = 15f; typeface = Typeface.create(Typeface.DEFAULT, Typeface.BOLD) }
        val label = Paint().apply { color = 0xFF555555.toInt(); textSize = 10f }
        val value = Paint().apply { color = 0xFF111111.toInt(); textSize = 11f }
        val body = Paint().apply { color = 0xFF222222.toInt(); textSize = 10f }
        val mono = Paint().apply { color = 0xFF333333.toInt(); textSize = 8.5f; typeface = Typeface.MONOSPACE }

        val pageW = 595; val pageH = 842; val margin = 44f
        var pageNo = 1
        var page = doc.startPage(PdfDocument.PageInfo.Builder(pageW, pageH, pageNo).create())
        var canvas = page.canvas
        var y = margin + 10f
        fun newPage() { doc.finishPage(page); pageNo++; page = doc.startPage(PdfDocument.PageInfo.Builder(pageW, pageH, pageNo).create()); canvas = page.canvas; y = margin }
        fun ensure(h: Float) { if (y + h > pageH - margin) newPage() }
        fun line(text: String, p: Paint, gap: Float = 4f) {
            val max = pageW - margin * 2
            for (ln in wrap(text, p, max)) { ensure(p.textSize + gap); canvas.drawText(ln, margin, y, p); y += p.textSize + gap }
        }
        fun field(l: String, v: String) { ensure(26f); canvas.drawText(l, margin, y, label); y += 12f; line(v, value, 3f); y += 4f }

        canvas.drawText("SentryAlert", margin, y, title); y += 20f
        line(s.pdfTitle, title); y += 6f
        line(s.pdfIntro, body); y += 10f

        field(s.fId, rec.optString("consent_id"))
        field(s.fAction, s.fActionValue)
        field(s.fWhenUtc, SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US).apply { timeZone = TimeZone.getTimeZone("UTC") }.format(Date(rec.optLong("accepted_at") * 1000)))
        field(s.fWhenLocal, rec.optString("local_time") + "  (" + rec.optString("tz") + ")")
        field(s.fVersion, "v" + rec.optString("legal_version") + "  ·  " + LEGAL_DATE)
        if (rec.optString("disclaimer_version").isNotBlank()) field(s.fDisclaimerVersion, "v" + rec.optString("disclaimer_version") + "  ·  " + LEGAL_DATE)
        field(s.fLanguage, LANG_NAMES[rec.optString("language")] ?: rec.optString("language"))
        field(s.fHashText, rec.optString("text_sha256"))
        if (rec.optString("disclaimer_sha256").isNotBlank()) field("SHA-256 " + s.pdfDisclaimerHeader.lowercase(), rec.optString("disclaimer_sha256"))
        if (rec.optString("record_sha256").isNotBlank()) field(s.fHashRecord, rec.optString("record_sha256"))

        val recLang = rec.optString("language", lang())
        fun section(header: String, documentText: String) {
            y += 8f; line("— — —", label); y += 8f
            line(header, title); y += 6f
            for (para in documentText.split("\n")) {
                if (para.isBlank()) { y += 6f } else line(para, if (para.length < 60 && para == para.uppercase()) value else body, 3f)
            }
        }
        section(s.pdfTextHeader, rec.optString("text").ifBlank { legalText(recLang) })
        section(s.pdfDisclaimerHeader, rec.optString("disclaimer_text").ifBlank { disclaimerText(recLang) })
        y += 10f; line(s.pdfFooter, label)

        doc.finishPage(page)
        val name = "SentryAlert-consentimiento-${rec.optString("consent_id").take(8)}.pdf"
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                val values = ContentValues().apply {
                    put(MediaStore.Downloads.DISPLAY_NAME, name)
                    put(MediaStore.Downloads.MIME_TYPE, "application/pdf")
                    put(MediaStore.Downloads.IS_PENDING, 1)
                }
                val resolver = context.contentResolver
                val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values) ?: return null
                resolver.openOutputStream(uri)?.use { doc.writeTo(it) }
                values.clear(); values.put(MediaStore.Downloads.IS_PENDING, 0); resolver.update(uri, values, null, null)
            } else {
                val dir = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
                if (!dir.exists()) dir.mkdirs()
                File(dir, name).outputStream().use { doc.writeTo(it) }
            }
        } finally {
            doc.close()
        }
        return name
    }

    private fun wrap(text: String, paint: Paint, maxWidth: Float): List<String> {
        if (text.isEmpty()) return listOf("")
        val out = ArrayList<String>()
        for (raw in text.split("\n")) {
            if (paint.measureText(raw) <= maxWidth) { out.add(raw); continue }
            val sb = StringBuilder()
            for (word in raw.split(" ")) {
                val candidate = if (sb.isEmpty()) word else "$sb $word"
                if (paint.measureText(candidate) <= maxWidth) sb.replace(0, sb.length, candidate)
                else {
                    if (sb.isNotEmpty()) out.add(sb.toString())
                    if (paint.measureText(word) <= maxWidth) sb.replace(0, sb.length, word)
                    else { // hard-break a very long token (e.g. a hash)
                        var chunk = StringBuilder()
                        for (ch in word) {
                            if (paint.measureText(chunk.toString() + ch) <= maxWidth) chunk.append(ch)
                            else { out.add(chunk.toString()); chunk = StringBuilder().append(ch) }
                        }
                        sb.replace(0, sb.length, chunk.toString())
                    }
                }
            }
            if (sb.isNotEmpty()) out.add(sb.toString())
        }
        return out
    }

    private val LANG_NAMES = mapOf("es" to "Español", "ca" to "Català", "en" to "English")
}
