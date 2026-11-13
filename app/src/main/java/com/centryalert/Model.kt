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
    val tpmsFl: Double? = null,
    val tpmsFr: Double? = null,
    val tpmsRl: Double? = null,
    val tpmsRr: Double? = null,
    val tpmsWarning: List<String> = emptyList(),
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
        put("tpms_fl", tpmsFl ?: JSONObject.NULL); put("tpms_fr", tpmsFr ?: JSONObject.NULL)
        put("tpms_rl", tpmsRl ?: JSONObject.NULL); put("tpms_rr", tpmsRr ?: JSONObject.NULL)
        put("tpms_warning", JSONArray(tpmsWarning))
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
            tpmsFl = o.dbl("tpms_fl"), tpmsFr = o.dbl("tpms_fr"), tpmsRl = o.dbl("tpms_rl"), tpmsRr = o.dbl("tpms_rr"),
            tpmsWarning = o.optJSONArray("tpms_warning")?.let { a -> (0 until a.length()).map { a.optString(it) } } ?: emptyList(),
        )
    }
}

enum class EventCategory(val label: String) { SECURITY("Seguridad"), CHARGING("Carga"), BATTERY("Batería") }

enum class EventKind(val category: EventCategory, val label: String, val available: Boolean = true) {
    LOCKED(EventCategory.SECURITY, "Vehículo bloqueado"),
    UNLOCKED(EventCategory.SECURITY, "Vehículo desbloqueado"),
    DOOR_OPEN(EventCategory.SECURITY, "Puerta abierta"),
    TRUNK_OPEN(EventCategory.SECURITY, "Maletero abierto"),
    SENTRY_ON(EventCategory.SECURITY, "Modo Centinela activado"),
    SENTRY_OFF(EventCategory.SECURITY, "Modo Centinela desactivado"),
    LOCATION(EventCategory.SECURITY, "Cambio de ubicación"),
    ALARM(EventCategory.SECURITY, "Alarma de seguridad", available = false),
    CHARGE_STARTED(EventCategory.CHARGING, "Carga iniciada"),
    CHARGE_COMPLETE(EventCategory.CHARGING, "Carga finalizada"),
    CHARGE_STOPPED(EventCategory.CHARGING, "Carga detenida"),
    CLIMATE_ON(EventCategory.CHARGING, "Climatización iniciada"),
    CLIMATE_OFF(EventCategory.CHARGING, "Climatización finalizada"),
    LOW_BATTERY(EventCategory.BATTERY, "Batería baja"),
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

    fun alertEnabled(k: EventKind) = k.available && prefs.getBoolean("alert_kind_${k.name}", prefs.getBoolean("alert_${k.category.name}", true))
    fun setAlertEnabled(k: EventKind, v: Boolean) = prefs.edit().putBoolean("alert_kind_${k.name}", v).apply()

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

    fun clearVehicleData() = prefs.edit().remove("snapshot").remove("events").remove("last_sync").apply()

    companion object { const val MAX_EVENTS = 300 }
}

data class TrackPoint(val time: Long, val lat: Double, val lon: Double)

/** Positions recorded at each sync (only when the car has moved), kept for one year. */
class LocationTrack(context: Context) {
    private val file = java.io.File(context.applicationContext.filesDir, "track.csv")

    @Synchronized
    fun record(time: Long, lat: Double, lon: Double) {
        val last = all().lastOrNull()
        if (last != null && distance(last.lat, last.lon, lat, lon) < MIN_MOVE_M) return
        file.appendText("$time,$lat,$lon\n")
        if (file.length() > 3_000_000) prune(time - YEAR_MS)
    }

    @Synchronized
    fun all(): List<TrackPoint> = if (!file.exists()) emptyList() else file.readLines().mapNotNull { line ->
        val p = line.split(',')
        if (p.size != 3) null else runCatching { TrackPoint(p[0].toLong(), p[1].toDouble(), p[2].toDouble()) }.getOrNull()
    }

    fun since(from: Long) = all().filter { it.time >= from }

    @Synchronized
    fun clear() { file.delete() }

    private fun prune(from: Long) {
        val keep = all().filter { it.time >= from }
        file.writeText(keep.joinToString("") { "${it.time},${it.lat},${it.lon}\n" })
    }

    companion object {
        private const val MIN_MOVE_M = 40.0
        private const val YEAR_MS = 366L * 24 * 3600 * 1000

        fun distance(lat1: Double, lon1: Double, lat2: Double, lon2: Double): Double {
            val r = 6_371_000.0
            val dLat = Math.toRadians(lat2 - lat1); val dLon = Math.toRadians(lon2 - lon1)
            val a = sin(dLat / 2) * sin(dLat / 2) + cos(Math.toRadians(lat1)) * cos(Math.toRadians(lat2)) * sin(dLon / 2) * sin(dLon / 2)
            return r * 2 * atan2(sqrt(a), sqrt(1 - a))
        }
    }
}
