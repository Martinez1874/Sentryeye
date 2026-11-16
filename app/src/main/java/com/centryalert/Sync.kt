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

object VehicleSync {
    private val mutex = Mutex()

    /**
     * Fetches the latest summary, records new events and notifies the enabled ones.
     * Shared by the foreground refresh and the background worker.
     */
    suspend fun run(context: Context, force: Boolean): VehicleSummary = mutex.withLock {
        withContext(Dispatchers.IO) {
            val store = Store(context)
            val current = DeviceAuth.fetchSummary(context, force)
            val previous = store.snapshot
            val now = System.currentTimeMillis()
            val events = EventDetector.detect(previous, current, store.lowBattery, now)
            if (events.isNotEmpty()) {
                store.events = events + store.events
                events.filter { store.alertEnabled(it.kind.category) }.forEach { Notifier.show(context, it) }
            }
            serverAlerts(context, store)
            store.snapshot = current
            store.lastSync = now
            store.linked = true
            current
        }
    }
}

/**
 * Avisos de seguridad que detecta SentryEye en tiempo real (intrusión, alarma, Centinela, alertas del coche).
 * El sondeo de la app no puede verlos, así que se traen del servidor y se notifican.
 */
private fun serverAlerts(context: Context, store: Store) {
    val first = store.lastServerEvent < 0
    val list = runCatching { DeviceAuth.fetchEvents(context, if (first) 0 else store.lastServerEvent) }.getOrNull() ?: return
    var maxId = maxOf(store.lastServerEvent, 0)
    val fresh = mutableListOf<VehicleEvent>()
    for (i in 0 until list.length()) {
        val o = list.optJSONObject(i) ?: continue
        val id = o.optLong("id")
        if (id > maxId) maxId = id
        if (first) continue                      // al vincular no se repiten los avisos antiguos
        val cat = o.optString("category")
        if (cat !in setOf("amenaza", "centinela", "alerta_coche")) continue
        if (!o.optBoolean("notify") && o.optInt("severity") < 2) continue
        fresh += VehicleEvent(
            id = 9_000_000_000_000L + id, kind = EventKind.ALARM,
            title = o.optString("title", "Aviso de SentryEye"),
            description = listOf(o.optString("zone"), o.optString("detail")).filter { it.isNotBlank() }.joinToString(" · "),
            time = (o.optDouble("ts", System.currentTimeMillis() / 1000.0) * 1000).toLong(),
        )
    }
    store.lastServerEvent = maxId
    if (fresh.isNotEmpty()) {
        store.events = fresh + store.events
        if (store.alertEnabled(EventCategory.SECURITY)) fresh.forEach { Notifier.show(context, it) }
    }
}

class SyncWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result = try {
        VehicleSync.run(applicationContext, force = false)
        Result.success()
    } catch (error: DeviceAuth.ApiException) {
        if (error.code == "bad_token" || error.code == "tesla_not_linked") Result.failure() else Result.retry()
    } catch (_: Exception) {
        Result.retry()
    }

    companion object {
        private const val NAME = "centryalert-sync"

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
            description = "Avisos de seguridad, carga y batería de tu Tesla"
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
            .setSubText("SentryAlert")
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
