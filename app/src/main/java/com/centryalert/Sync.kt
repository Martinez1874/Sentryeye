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
                events.filter { store.alertEnabled(it.kind) }.forEach { Notifier.show(context, it) }
            }
            store.snapshot = current
            store.lastSync = now
            store.linked = true
            // Show any alerts that piled up on the server while the phone was offline.
            runCatching { Push.drainPending(context) }
            current
        }
    }
}

class SyncWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result = try {
        // Deliver any alerts missed while offline, even if the Tesla query below fails.
        withContext(Dispatchers.IO) { runCatching { Push.drainPending(applicationContext) } }
        VehicleSync.run(applicationContext, force = false)
        Result.success()
    } catch (error: DeviceAuth.ApiException) {
        if (error.code == "tesla_reauth_required" || error.code == "tesla_not_linked") Result.failure() else Result.retry()
    } catch (_: Exception) {
        Result.retry()
    }

    companion object {
        private const val NAME = "centryalert-sync"

        /**
         * Backup polling once an hour: every Fleet API data request is billed by Tesla,
         * so real-time alerts will come from Fleet Telemetry instead.
         */
        fun schedule(context: Context) {
            val request = PeriodicWorkRequestBuilder<SyncWorker>(60, TimeUnit.MINUTES)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(NAME, ExistingPeriodicWorkPolicy.UPDATE, request)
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
