package com.centryalert

import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.Uri
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.provider.Settings
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/**
 * Avisos al instante con la app cerrada: mantiene abierta la conexión en directo con el servidor SentryEye
 * (/api/v1/stream, la misma que usa el panel web) y notifica cada aviso en cuanto llega.
 * Arranca al vincular, al abrir la app y al encender el móvil; si se corta, se reconecta sola.
 */
class AlertService : Service() {
    @Volatile private var running = true
    @Volatile private var conn: HttpURLConnection? = null
    private var thread: Thread? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        val nm = getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            nm.createNotificationChannel(
                NotificationChannel(CHANNEL, "Conexión con el servidor", NotificationManager.IMPORTANCE_MIN).apply {
                    description = "Mantiene SentryEye conectado a tu servidor para avisarte al instante"
                    setShowBadge(false)
                }
            )
        }
        val open = PendingIntent.getActivity(this, 1, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val n: Notification = NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_alert)
            .setContentTitle("SentryEye vigilando")
            .setContentText("Recibirás los avisos de tu coche aunque cierres la app")
            .setPriority(NotificationCompat.PRIORITY_MIN)
            .setOngoing(true)
            .setContentIntent(open)
            .build()
        val type = if (Build.VERSION.SDK_INT >= 34) ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE else 0
        ServiceCompat.startForeground(this, NOTIF_ID, n, type)
        thread = Thread(::loop, "sentryeye-directo").apply { isDaemon = true; start() }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int = START_STICKY

    override fun onDestroy() {
        running = false
        runCatching { conn?.disconnect() }
        super.onDestroy()
    }

    private fun loop() {
        var wait = 2_000L
        while (running) {
            val creds = DeviceAuth.credentials(this)
            if (creds == null) { stopSelf(); return }
            val (url, token) = creds
            try {
                val store = Store(this)
                // recién vinculada: sin repasar avisos antiguos (el historial lo carga la app)
                val after = if (store.lastServerEvent < 0) -1 else store.lastServerEvent
                val c = (URL("$url/api/v1/stream?after=$after").openConnection() as HttpURLConnection).apply {
                    connectTimeout = 15_000
                    readTimeout = 90_000          // el servidor manda un «ping» cada pocos segundos
                    setRequestProperty("Accept", "text/event-stream")
                    setRequestProperty("Authorization", "Bearer $token")
                    setRequestProperty("User-Agent", "SentryEye-Android-Nativa")
                }
                conn = c
                if (c.responseCode == 401) { stopSelf(); return }
                if (c.responseCode != 200) throw IllegalStateException("HTTP ${c.responseCode}")
                wait = 2_000L
                var event = ""
                val data = StringBuilder()
                c.inputStream.bufferedReader().use { r ->
                    while (running) {
                        val line = r.readLine() ?: break
                        when {
                            line.isEmpty() -> {
                                if (event == "event" && data.isNotEmpty()) {
                                    runCatching { VehicleSync.ingest(this, JSONObject(data.toString()), live = true) }
                                } else if (event == "deleted" && data.isNotEmpty()) {
                                    runCatching { VehicleSync.applyDeleted(this, JSONObject(data.toString())) }
                                } else if (event == "car") {
                                    // han cambiado el coche en el panel (modelo, foto o color): la app lo pone igual al momento
                                    runCatching { CarStyle.sync(this, url, token) }
                                }
                                event = ""; data.setLength(0)
                            }
                            line.startsWith("event:") -> event = line.substring(6).trim()
                            line.startsWith("data:") -> data.append(line.substring(5).trim())
                        }
                    }
                }
            } catch (_: Exception) {
                // sin red o servidor caído: se reintenta
            } finally {
                runCatching { conn?.disconnect() }
            }
            if (!running) return
            try { Thread.sleep(wait) } catch (_: InterruptedException) { return }
            wait = minOf(wait * 2, 60_000L)
        }
    }

    companion object {
        private const val CHANNEL = "sentryeye_service"
        private const val NOTIF_ID = 4242

        fun start(context: Context) {
            if (!DeviceAuth.isPaired(context)) return
            runCatching { ContextCompat.startForegroundService(context, Intent(context, AlertService::class.java)) }
        }

        fun stop(context: Context) {
            runCatching { context.stopService(Intent(context, AlertService::class.java)) }
        }

        /** Pide a Android que no corte la conexión para ahorrar batería (una sola vez). */
        @SuppressLint("BatteryLife")
        fun askBatteryExemption(context: Context) {
            val pm = context.getSystemService(PowerManager::class.java)
            if (pm.isIgnoringBatteryOptimizations(context.packageName)) return
            runCatching {
                context.startActivity(
                    Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:" + context.packageName))
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                )
            }
        }
    }
}

/** Al encender el móvil o actualizar la app, vuelve a conectar con el servidor. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action in setOf(Intent.ACTION_BOOT_COMPLETED, Intent.ACTION_MY_PACKAGE_REPLACED, "android.intent.action.QUICKBOOT_POWERON")) {
            AlertService.start(context)
        }
    }
}
