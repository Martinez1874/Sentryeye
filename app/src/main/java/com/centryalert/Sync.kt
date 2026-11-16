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
        if (live && o.optBoolean("notify") && System.currentTimeMillis() - ev.time < 30 * 60_000L) Notifier.show(context, ev)
    } }

    /** La imagen del coche (Controles → Personalizar) ha cambiado en el servidor. */
    @Volatile var carChanged = false

    /**
     * Trae del servidor el estado del coche, los ajustes compartidos y los avisos nuevos.
     * Los avisos los detecta SentryEye (en tiempo real con la telemetría); la app los guarda en el historial y
     * notifica los que el servidor marca para la app (Ajustes → Alertas → columna App).
     */
    suspend fun run(context: Context, force: Boolean): VehicleSummary = mutex.withLock {
        withContext(Dispatchers.IO) {
            val store = Store(context)
            val current = DeviceAuth.fetchSummary(context, force)
            runCatching { DeviceAuth.fetchSettings(context) }.getOrNull()?.let { store.serverSettingsRaw = it.toString() }
            serverEvents(context, store)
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

    fun createChannel(context: Context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val channel = NotificationChannel(CHANNEL, "Alertas del vehículo", NotificationManager.IMPORTANCE_HIGH).apply {
            description = "Avisos de tu Tesla enviados por tu servidor SentryEye"
            enableVibration(true)
            vibrationPattern = longArrayOf(0, 300, 150, 300)
            lockscreenVisibility = android.app.Notification.VISIBILITY_PUBLIC
            setSound(
                RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION),
                AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION_EVENT).build()
            )
        }
        context.getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
    }

    fun show(context: Context, event: VehicleEvent) {
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return
        createChannel(context)
        val open = PendingIntent.getActivity(
            context, 0,
            Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP).putExtra("open_tab", "Alertas"),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        val notification = NotificationCompat.Builder(context, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_alert)
            .setColor(0xFFE82127.toInt())
            .setContentTitle(event.title)
            .setContentText(event.description)
            .setSubText("SentryEye")
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(if (event.kind.category == EventCategory.SECURITY) NotificationCompat.CATEGORY_ALARM else NotificationCompat.CATEGORY_STATUS)
            .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
            .setDefaults(NotificationCompat.DEFAULT_ALL)
            .setAutoCancel(true)
            .setContentIntent(open)
            .setWhen(event.time)
            .build()
        runCatching { NotificationManagerCompat.from(context).notify((event.id % Int.MAX_VALUE).toInt(), notification) }
    }
}
