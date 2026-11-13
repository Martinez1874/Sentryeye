package com.centryalert

import android.content.Context
import android.util.Log
import com.google.firebase.FirebaseApp
import com.google.firebase.messaging.FirebaseMessaging
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import org.json.JSONObject
import kotlin.concurrent.thread

/** Real-time alerts through Firebase Cloud Messaging. Inactive until app/google-services.json is added. */
object Push {
    private const val TAG = "CentryPush"

    fun available(context: Context) = FirebaseApp.getApps(context).isNotEmpty()

    /** Gets the FCM token and sends it to the server (safe to call often). */
    fun register(context: Context) {
        if (!available(context)) return
        val app = context.applicationContext
        FirebaseMessaging.getInstance().token
            .addOnSuccessListener { token ->
                thread(name = "push-register") {
                    runCatching { DeviceAuth.registerPushToken(app, token) }
                        .onFailure { Log.w(TAG, "No se pudo registrar el token push", it) }
                }
            }
            .addOnFailureListener { Log.w(TAG, "Firebase no devolvió token", it) }
    }

    /** Applies a pushed alert: history + notification (if enabled) + snapshot. */
    fun handleEvent(context: Context, data: Map<String, String>) {
        val kind = runCatching { EventKind.valueOf(data["kind"].orEmpty()) }.getOrNull() ?: return
        val time = data["time"]?.toLongOrNull() ?: System.currentTimeMillis()
        val store = Store(context)
        val event = VehicleEvent(time * 100 + kind.ordinal, kind, data["title"] ?: kind.label, data["description"].orEmpty(), time)
        val history = store.events
        if (history.any { it.kind == kind && it.time == time }) return
        store.events = listOf(event) + history
        store.snapshot = store.snapshot?.let { s ->
            when (kind) {
                EventKind.LOCKED -> s.copy(locked = true)
                EventKind.UNLOCKED -> s.copy(locked = false)
                EventKind.SENTRY_ON, EventKind.MOTION, EventKind.ALARM -> s.copy(sentryMode = true)
                EventKind.SENTRY_OFF -> s.copy(sentryMode = false)
                else -> s
            }
        }
        if (store.alertEnabled(kind)) Notifier.show(context, event)
    }

    /**
     * Drains the server outbox: shows any alerts missed while offline, in chronological order,
     * each with its own time and type, then confirms them so they are not repeated.
     * Safe to call often; must run off the main thread (does network).
     */
    fun drainPending(context: Context) {
        val pending = runCatching { DeviceAuth.fetchPendingEvents(context) }.getOrNull() ?: return
        if (pending.length() == 0) return
        val ids = ArrayList<String>(pending.length())
        for (i in 0 until pending.length()) {
            val o = pending.optJSONObject(i) ?: continue
            val eventId = o.optString("event_id")
            // handleEvent de-duplicates by kind+time, so alerts already shown via push are skipped.
            handleEvent(context, mapOf(
                "kind" to o.optString("kind"),
                "title" to o.optString("title"),
                "description" to o.optString("description"),
                "time" to o.optLong("occurred_at").toString(),
            ))
            if (eventId.isNotEmpty()) ids.add(eventId)
        }
        runCatching { DeviceAuth.ackEvents(context, ids) }
    }

    /** Applies streamed values (battery, temperatures, tyres…) and checks the low-battery threshold locally. */
    fun handleState(context: Context, data: Map<String, String>) {
        val json = runCatching { JSONObject(data["state"].orEmpty()) }.getOrNull() ?: return
        val store = Store(context)
        val previous = store.snapshot ?: return
        fun dbl(k: String) = if (json.has(k) && !json.isNull(k)) json.optDouble(k).takeIf { !it.isNaN() } else null
        fun bool(k: String) = if (json.has(k) && !json.isNull(k)) json.optBoolean(k) else null
        val now = System.currentTimeMillis()
        val updated = previous.copy(
            state = bool("online")?.let { if (it) "online" else "asleep" } ?: previous.state,
            locked = bool("locked") ?: previous.locked,
            sentryMode = bool("sentry_mode") ?: previous.sentryMode,
            batteryLevel = dbl("battery_level")?.toInt() ?: previous.batteryLevel,
            insideTemp = dbl("inside_temp") ?: previous.insideTemp,
            outsideTemp = dbl("outside_temp") ?: previous.outsideTemp,
            tpmsFl = dbl("tpms_fl") ?: previous.tpmsFl,
            tpmsFr = dbl("tpms_fr") ?: previous.tpmsFr,
            tpmsRl = dbl("tpms_rl") ?: previous.tpmsRl,
            tpmsRr = dbl("tpms_rr") ?: previous.tpmsRr,
            live = false,
            telemetry = true,
            dataTimestamp = now / 1000,
        )
        // Lock and Sentry alerts already arrive as events; here only the user's battery threshold is evaluated.
        val battery = EventDetector.detect(previous, updated, store.lowBattery, now).filter { it.kind == EventKind.LOW_BATTERY }
        if (battery.isNotEmpty()) {
            store.events = battery + store.events
            battery.filter { store.alertEnabled(it.kind) }.forEach { Notifier.show(context, it) }
        }
        store.snapshot = updated
        store.lastSync = now
    }
}

class CentryMessagingService : FirebaseMessagingService() {
    override fun onNewToken(token: String) {
        runCatching { DeviceAuth.registerPushToken(applicationContext, token) }
    }

    override fun onMessageReceived(message: RemoteMessage) {
        when (message.data["type"]) {
            "event" -> Push.handleEvent(applicationContext, message.data)
            "state" -> Push.handleState(applicationContext, message.data)
        }
    }
}
