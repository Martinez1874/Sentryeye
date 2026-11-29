package com.centryalert

import android.content.Context
import java.net.URL
import java.security.KeyStore
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.net.ssl.HostnameVerifier
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManager
import javax.net.ssl.TrustManagerFactory
import javax.net.ssl.X509TrustManager

/**
 * Certificado del servidor SentryEye.
 *
 * Se aceptan siempre los certificados públicos (Let's Encrypt…). Si el servidor usa su propio certificado
 * (el que genera SentryEye cuando no hay Let's Encrypt), se acepta SOLO ese, fijado por su huella SHA-256:
 *  - con el enlace de vinculación del servidor (sentryeye://pair?…&fp=HUELLA), la huella viene del propio servidor;
 *  - vinculando a mano, se fija el certificado que presenta el servidor la primera vez (y se enseña su huella).
 */
object Net {
    private const val PREFS = "sentry_secure"
    private const val KEY = "server_cert_sha256"

    @Volatile private var installedFor: String? = null

    fun norm(fp: String?): String = (fp ?: "").replace(":", "").replace(" ", "").trim().uppercase()

    fun pin(context: Context): String? =
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(KEY, null)?.takeIf { it.isNotBlank() }

    fun setPin(context: Context, fp: String?) {
        val e = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
        if (fp.isNullOrBlank()) e.remove(KEY) else e.putString(KEY, norm(fp))
        e.apply()
        installedFor = null
        install(context)
    }

    /** Pone el comprobador de certificados para todas las conexiones https de la app. */
    fun install(context: Context) {
        val p = pin(context) ?: ""
        if (installedFor == p) return
        synchronized(this) {
            if (installedFor == p) return
            val tm = PinningTrustManager(systemTrustManager(), p.ifEmpty { null })
            val ctx = SSLContext.getInstance("TLS")
            ctx.init(null, arrayOf<TrustManager>(tm), null)
            HttpsURLConnection.setDefaultSSLSocketFactory(ctx.socketFactory)
            installedFor = p
        }
    }

    fun sha256(cert: X509Certificate): String =
        MessageDigest.getInstance("SHA-256").digest(cert.encoded).joinToString("") { "%02X".format(it) }

    /** Huella con dos puntos, como la enseña el panel del servidor. */
    fun pretty(fp: String): String = norm(fp).chunked(2).joinToString(":")

    /** Certificado que presenta el servidor, sin comprobarlo (solo para fijarlo la primera vez). */
    fun probe(url: String): String? {
        val trustAll = object : X509TrustManager {
            override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) {}
            override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {}
            override fun getAcceptedIssuers(): Array<X509Certificate> = arrayOf()
        }
        val ctx = SSLContext.getInstance("TLS")
        ctx.init(null, arrayOf<TrustManager>(trustAll), null)
        val c = URL("$url/health").openConnection() as HttpsURLConnection
        c.sslSocketFactory = ctx.socketFactory
        c.hostnameVerifier = HostnameVerifier { _, _ -> true }
        c.connectTimeout = 15000
        c.readTimeout = 15000
        return try {
            c.connect()
            (c.serverCertificates.firstOrNull() as? X509Certificate)?.let { sha256(it) }
        } finally {
            c.disconnect()
        }
    }

    private fun systemTrustManager(): X509TrustManager {
        val f = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm())
        f.init(null as KeyStore?)
        return f.trustManagers.filterIsInstance<X509TrustManager>().first()
    }
}

class PinningTrustManager(private val sys: X509TrustManager, private val pin: String?) : X509TrustManager {
    override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) {
        sys.checkClientTrusted(chain, authType)
    }

    override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
        try {
            sys.checkServerTrusted(chain, authType)
        } catch (e: CertificateException) {
            val leaf = chain?.firstOrNull()
            if (pin == null || leaf == null || Net.sha256(leaf) != pin) throw e
        }
    }

    override fun getAcceptedIssuers(): Array<X509Certificate> = sys.acceptedIssuers
}
