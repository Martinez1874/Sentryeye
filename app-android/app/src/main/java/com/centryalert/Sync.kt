package com.centryalert

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioAttributes
import android.media.RingtoneManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.util.concurrent.TimeUnit
import org.json.JSONObject

object VehicleSync {
    private val mutex = Mutex()

    private val lock = Any()

    /**
     * Un aviso del servidor (por la conexión en directo o al sincronizar): se guarda en el historial una sola vez
     * y se notifica si el servidor lo marca para la app y es reciente (los de hace más de 30 min solo van al historial).
     */
    fun ingest(context: Context, o: JSONObject, live: Boolean) { synchronized(lock) {
        val store = Store(context)
        val id = o.optLong("id")
        if (id <= 0) return@synchronized
        if (id > store.lastServerEvent) store.lastServerEvent = id
        if (store.events.any { it.id == id }) return@synchronized
        val ev = VehicleEvent(
            id = id, kind = EventKind.fromServer(o.optString("type"), o.optString("category")),
            title = o.optString("title", "Aviso de SentryEye"),
            description = listOf(o.optString("zone"), o.optString("detail")).filter { it.isNotBlank() }.joinToString(" · "),
            time = (o.optDouble("ts", System.currentTimeMillis() / 1000.0) * 1000).toLong(),
        )
        store.events = listOf(ev) + store.events
        if (live && o.optBoolean("notify") && System.currentTimeMillis() - ev.time < 30 * 60_000L) {
            // intrusiones, alarma y Centinela (o cualquier aviso crítico): como una llamada
            val urgent = o.optInt("severity") >= 2 || o.optString("category") in setOf("amenaza", "centinela")
            Notifier.show(context, ev, urgent && store.callAlerts)
        }
    } }

    /** El servidor ha borrado avisos (desde el panel web o desde otro móvil): se quitan también aquí. */
    fun applyDeleted(context: Context, o: JSONObject) { synchronized(lock) {
        val store = Store(context)
        when {
            o.optBoolean("all") -> store.events = emptyList()
            o.has("id") -> { val id = o.optLong("id"); store.events = store.events.filter { it.id != id } }
            o.has("day") -> {
                val day = o.optString("day")
                val f = java.text.SimpleDateFormat("yyyy-MM-dd", java.util.Locale.US)
                store.events = store.events.filter { f.format(java.util.Date(it.time)) != day }
            }
        }
    } }

    /** Deja el historial igual que el del servidor: quita lo que se borró allí mientras el móvil no estaba conectado. */
    fun reconcile(context: Context) {
        val list = DeviceAuth.fetchEvents(context, 0)
        val ids = (0 until list.length()).mapNotNull { list.optJSONObject(it)?.optLong("id") }.toSet()
        synchronized(lock) {
            val store = Store(context)
            store.events = if (ids.isEmpty()) emptyList() else { val min = ids.min(); store.events.filter { it.id < min || it.id in ids } }
            store.lastReconcile = System.currentTimeMillis()
        }
    }

    /** La imagen del coche (Controles → Personalizar) ha cambiado en el servidor. */
    @Volatile var carChanged = false

    /**
     * Trae del servidor el estado del coche, los ajustes compartidos y los avisos nuevos.
     * Los avisos los detecta SentryEye (en tiempo real con la telemetría); la app los guarda en el historial y
     * notifica los que el servidor marca para la app (Ajustes → Alertas → columna App).
     */
    suspend fun run(context: Context, force: Boolean, foreground: Boolean = false): VehicleSummary = mutex.withLock {
        withContext(Dispatchers.IO) {
            val store = Store(context)
            val current = DeviceAuth.fetchSummary(context, force, foreground)
            runCatching { DeviceAuth.fetchSettings(context) }.getOrNull()?.let { store.serverSettingsRaw = it.toString() }
            serverEvents(context, store)
            if (System.currentTimeMillis() - store.lastReconcile > 10 * 60_000L) runCatching { reconcile(context) }
            runCatching {
                DeviceAuth.credentials(context)?.let { (u, t) -> if (CarStyle.sync(context, u, t) != null) carChanged = true }
            }
            store.snapshot = current
            store.lastSync = System.currentTimeMillis()
            store.linked = true
            current
        }
    }
}

private fun serverEvents(context: Context, store: Store) {
    val first = store.lastServerEvent < 0
    val list = runCatching { DeviceAuth.fetchEvents(context, if (first) 0 else store.lastServerEvent) }.getOrNull() ?: return
    for (k in 0 until list.length()) {
        // al vincular se carga el historial del servidor sin volver a notificarlo
        list.optJSONObject(k)?.let { VehicleSync.ingest(context, it, live = !first) }
    }
    if (first && store.lastServerEvent < 0) store.lastServerEvent = 0
}

class SyncWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result = try {
        AlertService.start(applicationContext)          // por si Android cerró la conexión en directo
        VehicleSync.run(applicationContext, force = false)
        Result.success()
    } catch (error: DeviceAuth.ApiException) {
        if (error.code == "bad_token" || error.code == "tesla_not_linked") Result.failure() else Result.retry()
    } catch (_: Exception) {
        Result.retry()
    }

    companion object {
        private const val NAME = "sentryeye-sync"

        /** Android's minimum periodic interval is 15 minutes; it is not real-time. */
        fun schedule(context: Context) {
            val request = PeriodicWorkRequestBuilder<SyncWorker>(15, TimeUnit.MINUTES)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(NAME, ExistingPeriodicWorkPolicy.KEEP, request)
        }

        fun cancel(context: Context) = WorkManager.getInstance(context).cancelUniqueWork(NAME)
    }
}

object Notifier {
    private const val CHANNEL = "vehicle_alerts_v1"
    const val ALARM_CHANNEL = "vehicle_alarm_v2"

    fun createChannel(context: Context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val nm = context.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CHANNEL, "Alertas del vehículo", NotificationManager.IMPORTANCE_HIGH).apply {
            description = "Avisos de tu Tesla enviados por tu servidor SentryEye"
            enableVibration(true)
            vibrationPattern = longArrayOf(0, 300, 150, 300)
            lockscreenVisibility = android.app.Notification.VISIBILITY_PUBLIC
            setSound(
                RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION),
                AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION_EVENT).build()
            )
        })
        // alarmas: como una llamada (pantalla completa, sonido de alarma, salta el «No molestar» si se permite)
        nm.createNotificationChannel(NotificationChannel(ALARM_CHANNEL, "Alarmas del coche (como una llamada)", NotificationManager.IMPORTANCE_HIGH).apply {
            description = "Intrusiones, alarma y Centinela: suenan y se ven aunque el móvil esté bloqueado"
            enableVibration(true)
            vibrationPattern = longArrayOf(0, 700, 400, 700, 400, 1200)
            lockscreenVisibility = android.app.Notification.VISIBILITY_PUBLIC
            setBypassDnd(true)
            setSound(
                RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM),
                AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build()
            )
        })
    }

    /** urgent = alerta como una llamada: pantalla completa aunque esté bloqueado, con sonido de alarma. */
    fun show(context: Context, event: VehicleEvent, urgent: Boolean = false) {
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return
        createChannel(context)
        val nid = (event.id % Int.MAX_VALUE).toInt()
        val open = PendingIntent.getActivity(
            context, nid,
            Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP).putExtra("open_tab", "Alertas"),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        val b = NotificationCompat.Builder(context, if (urgent) ALARM_CHANNEL else CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_alert)
            .setColor(0xFFE82127.toInt())
            .setContentTitle(event.title)
            .setContentText(event.description)
            .setStyle(NotificationCompat.BigTextStyle().bigText(event.description))
            .setSubText("SentryEye")
            .setPriority(if (urgent) NotificationCompat.PRIORITY_MAX else NotificationCompat.PRIORITY_HIGH)
            .setCategory(if (urgent) NotificationCompat.CATEGORY_ALARM else NotificationCompat.CATEGORY_STATUS)
            .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
            .setAutoCancel(true)
            .setContentIntent(open)
            .setWhen(event.time)
        if (urgent) {
            val full = PendingIntent.getActivity(
                context, nid + 1,
                Intent(context, AlarmActivity::class.java)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_NO_USER_ACTION)
                    .putExtra(AlarmActivity.EXTRA_TITLE, event.title)
                    .putExtra(AlarmActivity.EXTRA_DETAIL, event.description)
                    .putExtra(AlarmActivity.EXTRA_TIME, event.time)
                    .putExtra(AlarmActivity.EXTRA_NOTIF, nid),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
            )
            b.setFullScreenIntent(full, true).setOngoing(true).addAction(0, "Ver", full)
        } else {
            b.setDefaults(NotificationCompat.DEFAULT_ALL)
        }
        runCatching { NotificationManagerCompat.from(context).notify(nid, b.build()) }
    }
}
