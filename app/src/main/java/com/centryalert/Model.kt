package com.centryalert

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.sin
import kotlin.math.sqrt

/** Vehicle state as returned by the Worker's /v1/vehicle/summary. Null = unknown. */
data class VehicleSummary(
    val vin: String,
    val name: String,
    val model: String,
    val state: String,
    val live: Boolean,
    val dataTimestamp: Long?,
    val batteryLevel: Int?,
    val rangeKm: Int?,
    val chargingState: String?,
    val chargeLimit: Int?,
    val minutesToFull: Int?,
    val locked: Boolean?,
    val doorsOpen: Boolean?,
    val trunkOpen: Boolean?,
    val frunkOpen: Boolean?,
    val windowsOpen: Boolean?,
    val sentryMode: Boolean?,
    val insideTemp: Double?,
    val outsideTemp: Double?,
    val climateOn: Boolean?,
    val shiftState: String?,
    val latitude: Double?,
    val longitude: Double?,
    val rangeMode: String? = null,
    val rangeKind: String? = null,
    val tpms: List<Double?> = emptyList(),
    val chargePowerKw: Double? = null,
    val sentryLabel: String? = null,
    val odometerKm: Int? = null,
    val place: String? = null,
    val tempSet: Double? = null,
    val version: String? = null,
    val speedKmh: Double? = null,
    val telemetry: String? = null,
) {
    val isCharging get() = chargingState == "Charging" || chargingState == "Starting"

    fun toJson(): JSONObject = JSONObject().apply {
        put("vin", vin); put("name", name); put("model", model); put("state", state); put("live", live)
        put("data_timestamp", dataTimestamp ?: JSONObject.NULL)
        put("battery_level", batteryLevel ?: JSONObject.NULL); put("range_km", rangeKm ?: JSONObject.NULL)
        put("charging_state", chargingState ?: JSONObject.NULL); put("charge_limit", chargeLimit ?: JSONObject.NULL)
        put("minutes_to_full", minutesToFull ?: JSONObject.NULL)
        put("locked", locked ?: JSONObject.NULL); put("doors_open", doorsOpen ?: JSONObject.NULL)
        put("trunk_open", trunkOpen ?: JSONObject.NULL); put("frunk_open", frunkOpen ?: JSONObject.NULL)
        put("windows_open", windowsOpen ?: JSONObject.NULL); put("sentry_mode", sentryMode ?: JSONObject.NULL)
        put("inside_temp", insideTemp ?: JSONObject.NULL); put("outside_temp", outsideTemp ?: JSONObject.NULL)
        put("climate_on", climateOn ?: JSONObject.NULL); put("shift_state", shiftState ?: JSONObject.NULL)
        put("latitude", latitude ?: JSONObject.NULL); put("longitude", longitude ?: JSONObject.NULL)
        put("range_mode", rangeMode ?: JSONObject.NULL); put("range_kind", rangeKind ?: JSONObject.NULL)
        put("tpms_bar", JSONArray().apply { tpms.forEach { put(it ?: JSONObject.NULL) } })
        put("charge_power_kw", chargePowerKw ?: JSONObject.NULL); put("sentry_label", sentryLabel ?: JSONObject.NULL)
        put("odometer_km", odometerKm ?: JSONObject.NULL); put("place", place ?: JSONObject.NULL)
        put("temp_set", tempSet ?: JSONObject.NULL); put("version", version ?: JSONObject.NULL)
        put("speed_kmh", speedKmh ?: JSONObject.NULL); put("telemetry", telemetry ?: JSONObject.NULL)
    }

    companion object {
        private fun JSONObject.str(k: String) = if (isNull(k) || !has(k)) null else optString(k)
        private fun JSONObject.int(k: String) = if (isNull(k) || !has(k)) null else optDouble(k).takeIf { !it.isNaN() }?.toInt()
        private fun JSONObject.dbl(k: String) = if (isNull(k) || !has(k)) null else optDouble(k).takeIf { !it.isNaN() }
        private fun JSONObject.bool(k: String) = if (isNull(k) || !has(k)) null else optBoolean(k)
        private fun JSONObject.long(k: String) = if (isNull(k) || !has(k)) null else optLong(k)

        fun fromJson(o: JSONObject) = VehicleSummary(
            vin = o.optString("vin"), name = o.optString("name", "Tesla"), model = o.optString("model", "Tesla"),
            state = o.optString("state", "unknown"), live = o.optBoolean("live"),
            dataTimestamp = o.long("data_timestamp"), batteryLevel = o.int("battery_level"), rangeKm = o.int("range_km"),
            chargingState = o.str("charging_state"), chargeLimit = o.int("charge_limit"), minutesToFull = o.int("minutes_to_full"),
            locked = o.bool("locked"), doorsOpen = o.bool("doors_open"), trunkOpen = o.bool("trunk_open"),
            frunkOpen = o.bool("frunk_open"), windowsOpen = o.bool("windows_open"), sentryMode = o.bool("sentry_mode"),
            insideTemp = o.dbl("inside_temp"), outsideTemp = o.dbl("outside_temp"), climateOn = o.bool("climate_on"),
            shiftState = o.str("shift_state"), latitude = o.dbl("latitude"), longitude = o.dbl("longitude"),
            rangeMode = o.str("range_mode"), rangeKind = o.str("range_kind"),
            tpms = o.optJSONArray("tpms_bar")?.let { a -> (0 until a.length()).map { if (a.isNull(it)) null else a.optDouble(it).takeIf { v -> !v.isNaN() } } } ?: emptyList(),
            chargePowerKw = o.dbl("charge_power_kw"), sentryLabel = o.str("sentry_label"), odometerKm = o.int("odometer_km"),
            place = o.str("place"), tempSet = o.dbl("temp_set"), version = o.str("version"), speedKmh = o.dbl("speed_kmh"), telemetry = o.str("telemetry"),
        )
    }
}

enum class EventCategory(val label: String) {
    SECURITY("Seguridad"), CAR("Coche"), CHARGING("Carga"), BATTERY("Batería"), CAMERAS("Cámaras"), SYSTEM("Sistema")
}

enum class EventKind(val category: EventCategory) {
    CHARGE_STARTED(EventCategory.CHARGING), CHARGE_COMPLETE(EventCategory.CHARGING), CHARGE_STOPPED(EventCategory.CHARGING),
    CLIMATE_ON(EventCategory.CHARGING), CLIMATE_OFF(EventCategory.CHARGING),
    LOCKED(EventCategory.SECURITY), UNLOCKED(EventCategory.SECURITY), DOOR_OPEN(EventCategory.SECURITY),
    TRUNK_OPEN(EventCategory.SECURITY), SENTRY_ON(EventCategory.SECURITY), SENTRY_OFF(EventCategory.SECURITY),
    ALARM(EventCategory.SECURITY), LOCATION(EventCategory.SECURITY), LOW_BATTERY(EventCategory.BATTERY),
    CAR_ALERT(EventCategory.CAR), USE(EventCategory.CAR), CONNECTION(EventCategory.SYSTEM), SYSTEM_MSG(EventCategory.SYSTEM),
    CAMERA(EventCategory.CAMERAS);

    companion object {
        private val CAMERA_TYPES = setOf("CLIP_SENTRY", "CLIP_DASHCAM", "UPLOAD_DONE", "BOX_ONLINE", "BOX_OFFLINE", "BOX_TEMP",
            "BOX_LOW_STORAGE", "BOX_DISK", "BOX_ERROR", "SEND_ERROR")

        /** Tipo y categoría de un aviso de SentryEye → icono y filtro de la app. */
        fun fromServer(type: String, category: String): EventKind = when {
            type in CAMERA_TYPES -> CAMERA
            type == "LOCKED" -> LOCKED
            type == "UNLOCKED" -> UNLOCKED
            type == "SENTRY_ARMED" -> SENTRY_ON
            type.startsWith("SENTRY_OFF") || type == "SENTRY_IDLE" -> SENTRY_OFF
            type == "LOW_BATTERY" -> LOW_BATTERY
            type.contains("CHARGE_DOOR") -> USE
            type.contains("CHARG") && (type.contains("COMPLETE") || type.contains("DONE")) -> CHARGE_COMPLETE
            type.contains("CHARG") && type.contains("STOP") -> CHARGE_STOPPED
            type.contains("CHARG") -> CHARGE_STARTED
            category == "amenaza" -> ALARM
            category == "centinela" -> ALARM
            category == "alerta_coche" -> CAR_ALERT
            category == "conexion" -> CONNECTION
            category == "uso" -> USE
            else -> SYSTEM_MSG
        }
    }
}

/** Ajustes compartidos con el servidor (Ajustes → Alertas y Autonomía en SentryEye). */
data class AlertRoute(val key: String, val name: String, val group: String, val channels: Map<String, Boolean>)

data class ServerSettings(val rangeMode: String, val channels: List<Pair<String, String>>, val alerts: List<AlertRoute>) {
    companion object {
        fun fromJson(o: JSONObject): ServerSettings {
            val ch = o.optJSONArray("channels")?.let { a -> (0 until a.length()).map { a.getJSONObject(it).let { c -> c.optString("key") to c.optString("name") } } }
                ?: listOf("app" to "App", "telegram" to "Telegram", "whatsapp" to "WhatsApp", "call" to "Llamada")
            val al = o.optJSONArray("alerts")?.let { a ->
                (0 until a.length()).map { i ->
                    val r = a.getJSONObject(i)
                    AlertRoute(r.optString("key"), r.optString("name"), r.optString("group"), ch.associate { (k, _) -> k to r.optBoolean(k) })
                }
            } ?: emptyList()
            return ServerSettings(o.optString("range_mode", "typical"), ch, al)
        }
    }
}

data class VehicleEvent(val id: Long, val kind: EventKind, val title: String, val description: String, val time: Long) {
    fun toJson() = JSONObject().put("id", id).put("kind", kind.name).put("title", title).put("description", description).put("time", time)

    companion object {
        fun fromJson(o: JSONObject) = runCatching {
            VehicleEvent(o.getLong("id"), EventKind.valueOf(o.getString("kind")), o.getString("title"), o.getString("description"), o.getLong("time"))
        }.getOrNull()
    }
}

/** Compares two consecutive snapshots and returns the events that happened in between. */
object EventDetector {
    private const val MOVE_THRESHOLD_M = 500.0

    fun detect(prev: VehicleSummary?, curr: VehicleSummary, lowBattery: Int, now: Long): List<VehicleEvent> {
        if (prev == null || prev.vin != curr.vin) return emptyList()
        val out = mutableListOf<VehicleEvent>()
        var seq = 0
        fun add(kind: EventKind, title: String, desc: String) { out += VehicleEvent(now * 100 + seq++, kind, title, desc, now) }
        fun changed(a: Boolean?, b: Boolean?, to: Boolean) = a != null && b != null && a != b && b == to

        val wasCharging = prev.isCharging
        if (!wasCharging && curr.isCharging) add(EventKind.CHARGE_STARTED, "Carga iniciada", "La carga ha comenzado.")
        if (prev.chargingState != "Complete" && curr.chargingState == "Complete") add(EventKind.CHARGE_COMPLETE, "Carga finalizada", "La carga se ha completado.")
        else if (wasCharging && prev.chargingState != null && curr.chargingState in setOf("Stopped", "Disconnected", "NoPower"))
            add(EventKind.CHARGE_STOPPED, "Carga detenida", "La carga se ha detenido antes de completarse.")

        if (changed(prev.locked, curr.locked, true)) add(EventKind.LOCKED, "Vehículo bloqueado", "El vehículo se ha bloqueado.")
        if (changed(prev.locked, curr.locked, false)) add(EventKind.UNLOCKED, "Vehículo desbloqueado", "El vehículo se ha desbloqueado.")
        if (changed(prev.doorsOpen, curr.doorsOpen, true)) add(EventKind.DOOR_OPEN, "Puerta abierta", "Se ha abierto una puerta del vehículo.")
        if (changed(prev.trunkOpen, curr.trunkOpen, true) || changed(prev.frunkOpen, curr.frunkOpen, true))
            add(EventKind.TRUNK_OPEN, "Maletero abierto", "Se ha abierto un maletero.")
        if (changed(prev.sentryMode, curr.sentryMode, true)) add(EventKind.SENTRY_ON, "Modo Centinela activado", "El vehículo está vigilando su entorno.")
        if (changed(prev.sentryMode, curr.sentryMode, false)) add(EventKind.SENTRY_OFF, "Modo Centinela desactivado", "El Modo Centinela se ha desactivado.")
        if (changed(prev.climateOn, curr.climateOn, true)) add(EventKind.CLIMATE_ON, "Climatización iniciada", "La climatización se ha encendido.")
        if (changed(prev.climateOn, curr.climateOn, false)) add(EventKind.CLIMATE_OFF, "Climatización finalizada", "La climatización se ha apagado.")

        val pb = prev.batteryLevel; val cb = curr.batteryLevel
        if (pb != null && cb != null && pb >= lowBattery && cb < lowBattery)
            add(EventKind.LOW_BATTERY, "Batería baja ($lowBattery %)", "El nivel de batería es del $cb %.")

        val d = distanceMeters(prev.latitude, prev.longitude, curr.latitude, curr.longitude)
        if (d != null && d > MOVE_THRESHOLD_M) {
            val text = if (d >= 1000) String.format(ES_LOCALE, "%.1f km", d / 1000) else "${d.toInt()} m"
            add(EventKind.LOCATION, "Cambio de ubicación", "El vehículo se ha desplazado $text.")
        }
        return out
    }

    private fun distanceMeters(lat1: Double?, lon1: Double?, lat2: Double?, lon2: Double?): Double? {
        if (lat1 == null || lon1 == null || lat2 == null || lon2 == null) return null
        val r = 6_371_000.0
        val dLat = Math.toRadians(lat2 - lat1); val dLon = Math.toRadians(lon2 - lon1)
        val a = sin(dLat / 2) * sin(dLat / 2) + cos(Math.toRadians(lat1)) * cos(Math.toRadians(lat2)) * sin(dLon / 2) * sin(dLon / 2)
        return r * 2 * atan2(sqrt(a), sqrt(1 - a))
    }
}

val ES_LOCALE: java.util.Locale = java.util.Locale.forLanguageTag("es-ES")

/** Small persistent store (SharedPreferences) for settings, last snapshot and event history. */
class Store(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences("centryalert", Context.MODE_PRIVATE)

    var linked: Boolean
        get() = prefs.getBoolean("linked", false)
        set(v) = prefs.edit().putBoolean("linked", v).apply()
    var model: String
        get() = prefs.getString("model", "Model S")!!
        set(v) = prefs.edit().putString("model", v).apply()
    var modelFromCar: Boolean
        get() = prefs.getBoolean("model_from_car", true)
        set(v) = prefs.edit().putBoolean("model_from_car", v).apply()
    var paint: String
        get() = prefs.getString("paint", "red")!!
        set(v) = prefs.edit().putString("paint", v).apply()
    var theme: String
        get() = prefs.getString("theme", "dark")!!
        set(v) = prefs.edit().putString("theme", v).apply()
    var lowBattery: Int
        get() = prefs.getInt("low_battery", 20)
        set(v) = prefs.edit().putInt("low_battery", v).apply()
    var lastSync: Long
        get() = prefs.getLong("last_sync", 0)
        set(v) = prefs.edit().putLong("last_sync", v).apply()

    /** Último aviso de SentryEye ya visto (-1 = recién vinculado). */
    var lastServerEvent: Long
        get() = prefs.getLong("last_server_event", -1)
        set(v) = prefs.edit().putLong("last_server_event", v).apply()

    /** Alarmas como una llamada (pantalla completa con el móvil bloqueado). */
    var callAlerts: Boolean
        get() = prefs.getBoolean("call_alerts", true)
        set(v) = prefs.edit().putBoolean("call_alerts", v).apply()

    var lastReconcile: Long
        get() = prefs.getLong("last_reconcile", 0)
        set(v) = prefs.edit().putLong("last_reconcile", v).apply()

    var serverSettingsRaw: String?
        get() = prefs.getString("server_settings", null)
        set(v) = prefs.edit().putString("server_settings", v).apply()
    val serverSettings: ServerSettings?
        get() = serverSettingsRaw?.let { runCatching { ServerSettings.fromJson(JSONObject(it)) }.getOrNull() }

    fun alertEnabled(c: EventCategory) = prefs.getBoolean("alert_${c.name}", true)
    fun setAlertEnabled(c: EventCategory, v: Boolean) = prefs.edit().putBoolean("alert_${c.name}", v).apply()

    var snapshot: VehicleSummary?
        get() = prefs.getString("snapshot", null)?.let { runCatching { VehicleSummary.fromJson(JSONObject(it)) }.getOrNull() }
        set(v) = prefs.edit().putString("snapshot", v?.toJson()?.toString()).apply()

    var events: List<VehicleEvent>
        get() = prefs.getString("events", null)?.let { raw ->
            runCatching { JSONArray(raw) }.getOrNull()?.let { arr -> (0 until arr.length()).mapNotNull { VehicleEvent.fromJson(arr.getJSONObject(it)) } }
        } ?: emptyList()
        set(v) {
            val arr = JSONArray(); v.sortedByDescending { it.time }.take(MAX_EVENTS).forEach { arr.put(it.toJson()) }
            prefs.edit().putString("events", arr.toString()).apply()
        }

    fun clearVehicleData() = prefs.edit().remove("snapshot").remove("events").remove("last_sync").remove("last_server_event").apply()

    companion object { const val MAX_EVENTS = 300 }
}
