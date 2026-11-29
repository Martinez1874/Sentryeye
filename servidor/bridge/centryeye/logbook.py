"""Diario del coche: posiciones, viajes, cargas, estados y actualizaciones.

Todo se guarda en /data/logbook.db (SQLite) en km, kWh y °C. Se alimenta de dos fuentes:
  - Fleet Telemetry en directo (Recorder.on_fields / on_connectivity)
  - Importación de un histórico anterior (importer.py)
"""
import math
import re
import sqlite3
import threading
import time

MI = 1.609344

SCHEMA = """
CREATE TABLE IF NOT EXISTS cars (
  id INTEGER PRIMARY KEY, vin TEXT UNIQUE, name TEXT, model TEXT, trim TEXT, color TEXT, wheels TEXT,
  efficiency REAL            -- kWh por km de autonomía nominal
);
CREATE TABLE IF NOT EXISTS addresses (
  id INTEGER PRIMARY KEY, display_name TEXT, name TEXT, road TEXT, house_number TEXT, city TEXT,
  postcode TEXT, state TEXT, country TEXT, lat REAL, lon REAL, source TEXT
);
CREATE INDEX IF NOT EXISTS addr_ll ON addresses(lat, lon);
CREATE TABLE IF NOT EXISTS geofences (
  id INTEGER PRIMARY KEY, name TEXT, lat REAL, lon REAL, radius REAL DEFAULT 50,
  cost_per_kwh REAL, session_fee REAL, source TEXT
);
CREATE TABLE IF NOT EXISTS drives (
  id INTEGER PRIMARY KEY, car_id INTEGER, start_ts REAL, end_ts REAL,
  start_km REAL, end_km REAL, distance REAL, duration_min REAL,
  start_rated_km REAL, end_rated_km REAL, start_ideal_km REAL, end_ideal_km REAL,
  start_soc REAL, end_soc REAL, speed_max REAL, power_max REAL, power_min REAL,
  outside_temp_avg REAL, inside_temp_avg REAL, ascent REAL, descent REAL,
  start_lat REAL, start_lon REAL, end_lat REAL, end_lon REAL,
  start_address_id INTEGER, end_address_id INTEGER, start_geofence_id INTEGER, end_geofence_id INTEGER,
  energy_kwh REAL, source TEXT DEFAULT 'telemetry', ext_id INTEGER
);
CREATE INDEX IF NOT EXISTS drives_car_ts ON drives(car_id, start_ts);
CREATE TABLE IF NOT EXISTS positions (
  id INTEGER PRIMARY KEY, car_id INTEGER, drive_id INTEGER, ts REAL, lat REAL, lon REAL,
  speed REAL, power REAL, odometer REAL, battery_level REAL, rated_km REAL, ideal_km REAL,
  outside_temp REAL, inside_temp REAL, elevation REAL,
  tpms_fl REAL, tpms_fr REAL, tpms_rl REAL, tpms_rr REAL,
  src INTEGER               -- 1 = importada de un histórico anterior
);
CREATE INDEX IF NOT EXISTS pos_drive ON positions(drive_id, ts);
CREATE INDEX IF NOT EXISTS pos_car_ts ON positions(car_id, ts);
CREATE TABLE IF NOT EXISTS charging_processes (
  id INTEGER PRIMARY KEY, car_id INTEGER, start_ts REAL, end_ts REAL,
  energy_added REAL, energy_used REAL, start_soc REAL, end_soc REAL,
  start_rated_km REAL, end_rated_km REAL, start_ideal_km REAL, end_ideal_km REAL,
  duration_min REAL, outside_temp_avg REAL, cost REAL, lat REAL, lon REAL,
  address_id INTEGER, geofence_id INTEGER, fast INTEGER, charger_type TEXT, max_power REAL,
  source TEXT DEFAULT 'telemetry', ext_id INTEGER
);
CREATE INDEX IF NOT EXISTS cp_car_ts ON charging_processes(car_id, start_ts);
CREATE TABLE IF NOT EXISTS charges (
  id INTEGER PRIMARY KEY, cp_id INTEGER, ts REAL, battery_level REAL, energy_added REAL,
  power REAL, voltage REAL, current REAL, phases REAL, fast INTEGER, rated_km REAL, outside_temp REAL
);
CREATE INDEX IF NOT EXISTS charges_cp ON charges(cp_id, ts);
CREATE TABLE IF NOT EXISTS updates (
  id INTEGER PRIMARY KEY, car_id INTEGER, start_ts REAL, end_ts REAL, version TEXT, source TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS upd_u ON updates(car_id, start_ts);
CREATE TABLE IF NOT EXISTS states (
  id INTEGER PRIMARY KEY, car_id INTEGER, state TEXT, start_ts REAL, end_ts REAL, source TEXT
);
CREATE INDEX IF NOT EXISTS states_car_ts ON states(car_id, start_ts);
CREATE TABLE IF NOT EXISTS battery_snapshots (
  id INTEGER PRIMARY KEY, car_id INTEGER, ts REAL, soc REAL, rated_km REAL, energy_remaining REAL,
  nominal_full_kwh REAL
);
CREATE INDEX IF NOT EXISTS bs_car_ts ON battery_snapshots(car_id, ts);
"""

DRIVING_GEARS = ("D", "R", "N")
CHARGING_STATES = ("charging", "starting")
MIN_DRIVE_KM = 0.1
CHARGE_END_GRACE = 120.0
POS_MIN_INTERVAL = 4.0


def haversine_km(a_lat, a_lon, b_lat, b_lon):
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    h = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b_lon - a_lon) / 2) ** 2)
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(h)))


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
        return None if math.isnan(f) else f
    except (TypeError, ValueError):
        return None


def norm_charge_state(v):
    if v is None:
        return None
    s = re.sub(r"^(DetailedChargeState|ChargeState)", "", str(v)).lower()
    return s or None


def _truthy(v):
    if isinstance(v, bool):
        return v
    if v is None:
        return None
    t = str(v).strip().lower()
    if t in ("", "none", "invalid"):
        return None
    return t not in ("0", "false", "off", "no")


def norm_gear(v):
    if v is None:
        return None
    s = re.sub(r"^ShiftState", "", str(v)).upper()
    return s if s in ("P", "R", "N", "D") else None


POS_EXTRA = (("est_km", "REAL"), ("usable_soc", "REAL"), ("temp_driver", "REAL"), ("temp_passenger", "REAL"),
             ("climate", "INTEGER"), ("fan", "REAL"), ("bat_heater", "INTEGER"))


class Logbook:
    """Acceso a la base de datos (hilo-seguro con un candado)."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        # 2.7: lo importado se marca como «importado» (antes llevaba el nombre del programa de origen)
        old = "tesla" + "mate"
        for t in ("drives", "charging_processes", "states", "updates", "positions", "charges", "addresses", "geofences", "cars"):
            cols = [r[1] for r in self.db.execute("PRAGMA table_info(%s)" % t)]
            if "source" in cols:
                self.db.execute("UPDATE %s SET source='importado' WHERE source=?" % t, (old,))
        self.db.execute("UPDATE cars SET vin='IMPORTADO-' || substr(vin, 11) WHERE vin LIKE ?", (old.upper() + "-%",))
        # 1.0.0: más datos en cada punto del viaje (para estudiar la conducción como en Grafana)
        have = [r[1] for r in self.db.execute("PRAGMA table_info(positions)")]
        for col, typ in POS_EXTRA:
            if col not in have:
                self.db.execute("ALTER TABLE positions ADD COLUMN %s %s" % (col, typ))
        self.db.commit()

    # ---------- utilidades ----------

    def q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def one(self, sql, args=()):
        with self.lock:
            r = self.db.execute(sql, args).fetchone()
            return dict(r) if r else None

    def ex(self, sql, args=(), commit=True):
        with self.lock:
            cur = self.db.execute(sql, args)
            if commit:
                self.db.commit()
            return cur.lastrowid

    def insert(self, table, row, commit=True):
        keys = [k for k in row if row[k] is not None]
        sql = "INSERT INTO %s (%s) VALUES (%s)" % (table, ",".join(keys), ",".join("?" * len(keys)))
        return self.ex(sql, [row[k] for k in keys], commit)

    def update(self, table, rid, row, commit=True):
        if not row:
            return
        sql = "UPDATE %s SET %s WHERE id=?" % (table, ",".join("%s=?" % k for k in row))
        self.ex(sql, list(row.values()) + [rid], commit)

    def car_id(self, vin, name=None):
        r = self.one("SELECT id, name FROM cars WHERE vin=?", (vin,))
        if r:
            if name and r["name"] != name:
                self.ex("UPDATE cars SET name=? WHERE id=?", (name, r["id"]))
            return r["id"]
        return self.ex("INSERT INTO cars (vin, name) VALUES (?, ?)", (vin, name or "Tesla"))

    def efficiency(self, car_id):
        """kWh por km nominal. Si no se conoce, se deriva de las cargas."""
        r = self.one("SELECT efficiency FROM cars WHERE id=?", (car_id,))
        if r and r["efficiency"]:
            return r["efficiency"]
        rows = self.q("""SELECT energy_added, end_rated_km - start_rated_km AS d FROM charging_processes
                         WHERE car_id=? AND energy_added > 2 AND end_rated_km - start_rated_km > 10
                         AND fast = 0 ORDER BY start_ts DESC LIMIT 30""", (car_id,))
        vals = sorted(x["energy_added"] / x["d"] for x in rows if x["d"])
        if len(vals) >= 3:
            # mediana: robusta frente a cargas raras
            return vals[len(vals) // 2]
        return None

    def geofence_for(self, lat, lon):
        if lat is None or lon is None:
            return None
        best = None
        for g in self.q("SELECT * FROM geofences"):
            d = haversine_km(lat, lon, g["lat"], g["lon"]) * 1000
            if d <= (g["radius"] or 50) and (best is None or d < best[0]):
                best = (d, g)
        return best[1] if best else None


def fill_elevation(lb, did, opener=None):
    """Altitud de cada punto del viaje (API de elevación de Open-Meteo, hasta 100 puntos por petición) y desnivel."""
    import json
    import urllib.request
    rows = lb.q("SELECT id, lat, lon FROM positions WHERE drive_id=? AND lat IS NOT NULL AND elevation IS NULL ORDER BY ts", (did,))
    if not rows:
        return
    if len(rows) > 600:                       # basta con 600 puntos: el resto se interpola
        step = len(rows) / 600.0
        rows = [rows[int(i * step)] for i in range(600)]
    op = opener or urllib.request.urlopen
    got = {}
    try:
        for i in range(0, len(rows), 100):
            part = rows[i:i + 100]
            url = "https://api.open-meteo.com/v1/elevation?latitude=%s&longitude=%s" % (
                ",".join("%.5f" % r["lat"] for r in part), ",".join("%.5f" % r["lon"] for r in part))
            with op(urllib.request.Request(url, headers={"User-Agent": "SentryEye"}), timeout=10) as res:
                el = json.loads(res.read().decode()).get("elevation") or []
            for r, v in zip(part, el):
                if v is not None:
                    got[r["id"]] = float(v)
    except Exception:  # noqa
        if not got:
            return
    with lb.lock:
        for pid, v in got.items():
            lb.db.execute("UPDATE positions SET elevation=? WHERE id=?", (round(v, 1), pid))
        lb.db.commit()
    els = [r["elevation"] for r in lb.q("SELECT elevation FROM positions WHERE drive_id=? AND elevation IS NOT NULL ORDER BY ts", (did,))]
    if len(els) > 1:
        up = sum(max(0.0, b - a) for a, b in zip(els, els[1:]))
        down = sum(max(0.0, a - b) for a, b in zip(els, els[1:]))
        lb.update("drives", did, {"ascent": round(up), "descent": round(down)})


class Recorder:
    """Convierte la telemetría en directo en viajes, cargas, posiciones y estados."""

    def __init__(self, logbook, settings, geocoder=None, clock=time.time):
        self.lb = logbook
        self.s = settings
        self.geocoder = geocoder
        self.clock = clock
        self.cur = {}     # vin -> valores actuales
        self.ctx = {}     # vin -> contexto (viaje/carga abiertos)
        self._restore()

    def _restore(self):
        # Retoma viajes/cargas que quedaron abiertos al reiniciar el servidor
        for d in self.lb.q("SELECT id, car_id FROM drives WHERE end_ts IS NULL AND source='telemetry'"):
            vin = self._vin(d["car_id"])
            if vin:
                self.ctx.setdefault(vin, {})["drive"] = d["id"]
        for c in self.lb.q("SELECT id, car_id FROM charging_processes WHERE end_ts IS NULL AND source='telemetry'"):
            vin = self._vin(c["car_id"])
            if vin:
                self.ctx.setdefault(vin, {})["charge"] = c["id"]

    def _vin(self, car_id):
        r = self.lb.one("SELECT vin FROM cars WHERE id=?", (car_id,))
        return r["vin"] if r else None

    # ---------- entrada ----------

    def on_fields(self, vin, f, ts):
        c = self.cur.setdefault(vin, {})
        ctx = self.ctx.setdefault(vin, {})
        car = self.lb.car_id(vin, f.get("VehicleName") if f.get("VehicleName") else None)
        ctx["car"] = car
        self._absorb(c, f)

        if any(k in f for k in ("CarType", "Trim", "ExteriorColor", "WheelType")):
            self.lb.ex("UPDATE cars SET model=COALESCE(?,model), trim=COALESCE(?,trim), color=COALESCE(?,color),"
                       " wheels=COALESCE(?,wheels) WHERE id=?",
                       (c.get("model"), c.get("trim"), c.get("color"), c.get("wheels"), car))

        if "Version" in f and c.get("version"):
            self._version(car, c["version"], ts)

        # ---- viajes ----
        gear = c.get("gear")
        if "Gear" in f:
            if gear in DRIVING_GEARS and not ctx.get("drive"):
                self._start_drive(vin, car, c, ts)
            elif gear == "P" and ctx.get("drive"):
                self._end_drive(vin, car, c, ts)
        if ctx.get("drive") and ("Location" in f or "VehicleSpeed" in f or "PackCurrent" in f):
            self._position(car, ctx["drive"], c, ts)

        # ---- cargas ----
        cs = c.get("charge_state")
        power = max(c.get("ac_power") or 0, c.get("dc_power") or 0)
        charging = cs in CHARGING_STATES or (cs is None and power > 0.3)
        if charging:
            ctx.pop("charge_idle_since", None)
            if not ctx.get("charge"):
                self._start_charge(vin, car, c, ts)
            elif any(k in f for k in ("ACChargingPower", "DCChargingPower", "BatteryLevel", "Soc",
                                       "ACChargingEnergyIn", "DCChargingEnergyIn")):
                self._charge_point(ctx["charge"], c, ts)
        elif ctx.get("charge") and ("DetailedChargeState" in f or "ACChargingPower" in f or "DCChargingPower" in f):
            ctx.setdefault("charge_idle_since", ts)

        # ---- batería (para salud y pérdidas en reposo) ----
        if ("BatteryLevel" in f or "RatedRange" in f) and c.get("soc") is not None:
            last = ctx.get("last_snapshot", 0)
            if ts - last >= 3600 or (ctx.get("charge") and ts - last >= 600):
                ctx["last_snapshot"] = ts
                self.lb.insert("battery_snapshots", {
                    "car_id": car, "ts": ts, "soc": c.get("soc"), "rated_km": c.get("rated_km"),
                    "energy_remaining": c.get("energy_remaining"), "nominal_full_kwh": c.get("nominal_full")})

    def on_connectivity(self, vin, status, ts):
        car = self.lb.car_id(vin)
        state = "online" if (status or "").upper() == "CONNECTED" else "asleep"
        last = self.lb.one("SELECT * FROM states WHERE car_id=? ORDER BY start_ts DESC LIMIT 1", (car,))
        if last and last["state"] == state and last["end_ts"] is None:
            return
        if last and last["end_ts"] is None:
            self.lb.update("states", last["id"], {"end_ts": ts}, commit=False)
        self.lb.insert("states", {"car_id": car, "state": state, "start_ts": ts, "source": "telemetry"})

    def tick(self, ts):
        for vin, ctx in self.ctx.items():
            since = ctx.get("charge_idle_since")
            if ctx.get("charge") and since and ts - since >= CHARGE_END_GRACE:
                self._end_charge(vin, ctx.get("car") or self.lb.car_id(vin), self.cur.get(vin, {}), since)

    # ---------- detalle ----------

    @staticmethod
    def _absorb(c, f):
        def put(key, val):
            if val is not None:
                c[key] = val
        if _num(f.get("Odometer")) is not None:
            c["odometer"] = _num(f["Odometer"]) * MI
        put("speed", None if _num(f.get("VehicleSpeed")) is None else _num(f["VehicleSpeed"]) * MI)
        if "BatteryLevel" in f or "Soc" in f:
            put("soc", _num(f.get("BatteryLevel", f.get("Soc"))))
        if "Soc" in f:
            put("usable_soc", _num(f.get("Soc")))     # nivel utilizable (sin la reserva)
        if "BatteryHeaterOn" in f:
            c["bat_heater"] = 1 if str(f["BatteryHeaterOn"]).lower() in ("true", "1") else 0
        for src, dst in (("RatedRange", "rated_km"), ("IdealBatteryRange", "ideal_km"), ("EstBatteryRange", "est_km")):
            if src in f and _num(f[src]) is not None:
                c[dst] = _num(f[src]) * MI
        for src, dst in (("EnergyRemaining", "energy_remaining"), ("NominalFullPackEnergyKwh", "nominal_full"),
                         ("OutsideTemp", "outside_temp"), ("InsideTemp", "inside_temp"),
                         ("ACChargingPower", "ac_power"), ("DCChargingPower", "dc_power"),
                         ("ACChargingEnergyIn", "ac_energy"), ("DCChargingEnergyIn", "dc_energy"),
                         ("ChargerVoltage", "voltage"), ("ChargeAmps", "amps"), ("ChargerPhases", "phases"),
                         ("PackVoltage", "pack_v"), ("PackCurrent", "pack_a"), ("ChargeLimitSoc", "limit"),
                         ("TpmsPressureFl", "tpms_fl"), ("TpmsPressureFr", "tpms_fr"),
                         ("TpmsPressureRl", "tpms_rl"), ("TpmsPressureRr", "tpms_rr"),
                         ("LifetimeEnergyUsed", "lifetime_used"), ("LifetimeEnergyChargedKwh", "lifetime_charged"),
                         ("GpsHeading", "heading"), ("TimeToFullCharge", "ttf_h"),
                         ("HvacLeftTemperatureRequest", "temp_set"), ("HvacRightTemperatureRequest", "temp_set_r"),
                         ("SeatHeaterLeft", "seat_l"), ("SeatHeaterRight", "seat_r"), ("SeatHeaterRearLeft", "seat_rl"),
                         ("SeatHeaterRearRight", "seat_rr"), ("HvacSteeringWheelHeatLevel", "wheel_heat"),
                         ("ChargeCurrentRequestMax", "amps_max")):
            if src in f:
                put(dst, _num(f[src]))
        if "Gear" in f:
            put("gear", norm_gear(f["Gear"]))
        for src, dst, prefix in (("HvacPower", "hvac", "HvacPowerState"), ("ClimateKeeperMode", "keeper", "ClimateKeeperModeState"),
                                 ("DefrostMode", "defrost", "DefrostModeState")):
            if src in f and f[src] is not None:
                c[dst] = re.sub("^" + prefix, "", str(f[src])).lower()
        if "DetailedChargeState" in f:
            put("charge_state", norm_charge_state(f["DetailedChargeState"]))
        if "FastChargerPresent" in f:
            c["fast"] = bool(f["FastChargerPresent"]) and str(f["FastChargerPresent"]).lower() != "false"
            if not c["fast"]:
                c.pop("fast_type", None)   # sin cargador rápido: no arrastrar «Supercharger» de la carga anterior
        if "FastChargerType" in f and f["FastChargerType"]:
            c["fast_type"] = re.sub(r"^FastCharger(Type)?", "", str(f["FastChargerType"]))
        if isinstance(f.get("Location"), dict):
            lat, lon = _num(f["Location"].get("latitude")), _num(f["Location"].get("longitude"))
            if lat is not None and lon is not None and not (lat == 0 and lon == 0):
                c["lat"], c["lon"] = lat, lon
        for src, dst in (("CarType", "model"), ("Trim", "trim"), ("ExteriorColor", "color"), ("WheelType", "wheels")):
            if f.get(src):
                c[dst] = re.sub(r"^(CarType|ExteriorColor|WheelType)", "", str(f[src]))
        if f.get("Version"):
            c["version"] = str(f["Version"]).split(" ")[0]
        # ---- pantalla simple: navegación, conducción, avisos y música ----
        for src, dst in (("MinutesToArrival", "nav_min"), ("RouteTrafficMinutesDelay", "nav_delay"),
                         ("ExpectedEnergyPercentAtTripArrival", "nav_soc"), ("HvacFanSpeed", "fan"),
                         ("MediaNowPlayingDuration", "media_dur"), ("MediaNowPlayingElapsed", "media_pos"),
                         ("MediaAudioVolume", "volume")):
            if src in f:
                c[dst] = _num(f[src])
        if "MilesToArrival" in f:
            v = _num(f["MilesToArrival"])
            c["nav_km"] = v * MI if v is not None else None
        for src, dst in (("CruiseSetSpeed", "cruise"), ("CurrentLimitMph", "speed_limit")):
            if src in f:
                v = _num(f[src])
                c[dst] = v * MI if v else None
        for src, dst in (("DestinationName", "nav_dest"), ("RouteLine", "nav_route"), ("MediaNowPlayingTitle", "media_title"),
                         ("MediaNowPlayingArtist", "media_artist"), ("MediaNowPlayingAlbum", "media_album"),
                         ("MediaPlaybackStatus", "media_status"), ("MediaPlaybackSource", "media_source"),
                         ("LightsTurnSignal", "turn"), ("HvacAutoMode", "hvac_auto"), ("TpmsHardWarnings", "tpms_hard"),
                         ("TpmsSoftWarnings", "tpms_soft"), ("ForwardCollisionWarning", "fcw"),
                         ("BlindSpotCollisionWarningChime", "bsw")):
            if src in f:
                c[dst] = None if f[src] is None else (f[src] if isinstance(f[src], (dict, list)) else str(f[src]))
        for src, dst in (("LightsHighBeams", "high_beams"), ("RearDefrostEnabled", "rear_defrost"),
                         ("SoftwareUpdateAvailable", "update_available"), ("ServiceMode", "service_mode")):
            if src in f:
                c[dst] = _truthy(f[src])
        if isinstance(f.get("DestinationLocation"), dict):
            lat, lon = _num(f["DestinationLocation"].get("latitude")), _num(f["DestinationLocation"].get("longitude"))
            c["nav_lat"], c["nav_lon"] = (lat, lon) if lat or lon else (None, None)
        if c.get("pack_v") is not None and c.get("pack_a") is not None and ("PackVoltage" in f or "PackCurrent" in f):
            c["power"] = round(c["pack_v"] * c["pack_a"] / 1000.0, 1)

    def _version(self, car, version, ts):
        last = self.lb.one("SELECT * FROM updates WHERE car_id=? ORDER BY start_ts DESC LIMIT 1", (car,))
        if last and last["version"] == version:
            return
        self.lb.ex("INSERT OR IGNORE INTO updates (car_id, start_ts, end_ts, version, source) VALUES (?,?,?,?,?)",
                   (car, ts, ts, version, "telemetry"))

    def _geo(self, table, rid, col, lat, lon):
        if self.geocoder and lat is not None and lon is not None:
            self.geocoder.assign(table, rid, col, lat, lon)

    def _start_drive(self, vin, car, c, ts):
        gf = self.lb.geofence_for(c.get("lat"), c.get("lon"))
        did = self.lb.insert("drives", {
            "car_id": car, "start_ts": ts, "start_km": c.get("odometer"), "start_rated_km": c.get("rated_km"),
            "start_ideal_km": c.get("ideal_km"), "start_soc": c.get("soc"),
            "start_lat": c.get("lat"), "start_lon": c.get("lon"),
            "start_geofence_id": gf["id"] if gf else None, "source": "telemetry"})
        self.ctx[vin]["drive"] = did
        self.ctx[vin]["last_pos"] = 0
        self._position(car, did, c, ts, force=True)

    def _position(self, car, drive_id, c, ts, force=False):
        ctx = None
        for v in self.ctx.values():
            if v.get("drive") == drive_id:
                ctx = v
        if ctx is not None and not force and ts - ctx.get("last_pos", 0) < POS_MIN_INTERVAL:
            return
        if ctx is not None:
            ctx["last_pos"] = ts
        self.lb.insert("positions", {
            "car_id": car, "drive_id": drive_id, "ts": ts, "lat": c.get("lat"), "lon": c.get("lon"),
            "speed": None if c.get("speed") is None else round(c["speed"], 1), "power": c.get("power"),
            "odometer": c.get("odometer"), "battery_level": c.get("soc"), "rated_km": c.get("rated_km"),
            "ideal_km": c.get("ideal_km"), "outside_temp": c.get("outside_temp"),
            "inside_temp": c.get("inside_temp"), "tpms_fl": c.get("tpms_fl"), "tpms_fr": c.get("tpms_fr"),
            "tpms_rl": c.get("tpms_rl"), "tpms_rr": c.get("tpms_rr"), "est_km": c.get("est_km"),
            "usable_soc": c.get("usable_soc"), "temp_driver": c.get("temp_set"), "temp_passenger": c.get("temp_set_r"),
            "climate": None if c.get("hvac") is None else (0 if c.get("hvac") in ("off", "") else 1),
            "fan": c.get("fan"), "bat_heater": c.get("bat_heater")})

    def _end_drive(self, vin, car, c, ts):
        did = self.ctx[vin].pop("drive")
        self._position(car, did, c, ts, force=True)
        self.finalize_drive(did, c, ts)

    def finalize_drive(self, did, c, ts):
        d = self.lb.one("SELECT * FROM drives WHERE id=?", (did,))
        agg = self.lb.one("""SELECT MAX(speed) smax, MAX(power) pmax, MIN(power) pmin, AVG(outside_temp) ot,
                             AVG(inside_temp) it, MIN(odometer) o1, MAX(odometer) o2 FROM positions WHERE drive_id=?""", (did,))
        pts = self.lb.q("SELECT lat, lon FROM positions WHERE drive_id=? AND lat IS NOT NULL ORDER BY ts", (did,))
        start_km = d["start_km"] if d["start_km"] is not None else agg["o1"]
        end_km = c.get("odometer") if c.get("odometer") is not None else agg["o2"]
        if start_km is not None and end_km is not None:
            dist = max(0.0, end_km - start_km)
        else:
            dist = sum(haversine_km(a["lat"], a["lon"], b["lat"], b["lon"]) for a, b in zip(pts, pts[1:]))
        if dist < MIN_DRIVE_KM:
            # maniobra: no es un viaje
            self.lb.ex("DELETE FROM positions WHERE drive_id=?", (did,), commit=False)
            self.lb.ex("DELETE FROM drives WHERE id=?", (did,))
            return
        end_lat = c.get("lat") or (pts[-1]["lat"] if pts else None)
        end_lon = c.get("lon") or (pts[-1]["lon"] if pts else None)
        start_lat = d["start_lat"] or (pts[0]["lat"] if pts else None)
        start_lon = d["start_lon"] or (pts[0]["lon"] if pts else None)
        gf = self.lb.geofence_for(end_lat, end_lon)
        row = {
            "end_ts": ts, "end_km": end_km, "start_km": start_km, "distance": round(dist, 2),
            "duration_min": round((ts - d["start_ts"]) / 60.0, 1),
            "end_rated_km": c.get("rated_km"), "end_ideal_km": c.get("ideal_km"), "end_soc": c.get("soc"),
            "speed_max": agg["smax"], "power_max": agg["pmax"], "power_min": agg["pmin"],
            "outside_temp_avg": agg["ot"], "inside_temp_avg": agg["it"],
            "start_lat": start_lat, "start_lon": start_lon, "end_lat": end_lat, "end_lon": end_lon,
            "end_geofence_id": gf["id"] if gf else None,
        }
        if d["start_rated_km"] is not None and c.get("rated_km") is not None:
            eff = self.lb.efficiency(d["car_id"])
            if eff:
                row["energy_kwh"] = round(max(0.0, d["start_rated_km"] - c["rated_km"]) * eff, 2)
        self.lb.update("drives", did, {k: v for k, v in row.items() if v is not None})
        self._geo("drives", did, "start_address_id", start_lat, start_lon)
        self._geo("drives", did, "end_address_id", end_lat, end_lon)
        if self.geocoder:
            # la telemetría no trae la altitud: se pide aparte (Open-Meteo, gratis y sin cuenta) para el gráfico y el desnivel
            threading.Thread(target=fill_elevation, args=(self.lb, did), daemon=True).start()

    def _start_charge(self, vin, car, c, ts):
        lat, lon = c.get("lat"), c.get("lon")
        gf = self.lb.geofence_for(lat, lon)
        cid = self.lb.insert("charging_processes", {
            "car_id": car, "start_ts": ts, "start_soc": c.get("soc"), "start_rated_km": c.get("rated_km"),
            "start_ideal_km": c.get("ideal_km"), "lat": lat, "lon": lon, "geofence_id": gf["id"] if gf else None,
            "fast": 1 if (c.get("dc_power") or 0) > 0 or c.get("fast") else 0,
            "charger_type": c.get("fast_type"), "source": "telemetry"})
        self.ctx[vin]["charge"] = cid
        self._geo("charging_processes", cid, "address_id", lat, lon)
        self._charge_point(cid, c, ts)

    def _charge_point(self, cid, c, ts):
        dc = (c.get("dc_power") or 0) > 0
        self.lb.insert("charges", {
            "cp_id": cid, "ts": ts, "battery_level": c.get("soc"),
            "energy_added": c.get("dc_energy") if dc else c.get("ac_energy"),
            "power": c.get("dc_power") if dc else c.get("ac_power"), "voltage": c.get("voltage"),
            "current": c.get("amps"), "phases": c.get("phases"), "fast": 1 if dc else 0,
            "rated_km": c.get("rated_km"), "outside_temp": c.get("outside_temp")})

    def _end_charge(self, vin, car, c, ts):
        cid = self.ctx[vin].pop("charge")
        self.ctx[vin].pop("charge_idle_since", None)
        self.finalize_charge(cid, c, ts)

    def finalize_charge(self, cid, c, ts):
        cp = self.lb.one("SELECT * FROM charging_processes WHERE id=?", (cid,))
        agg = self.lb.one("""SELECT MAX(energy_added) e, MAX(power) p, MAX(fast) f, MAX(battery_level) b,
                             AVG(outside_temp) ot, COUNT(*) n FROM charges WHERE cp_id=?""", (cid,))
        end_soc = c.get("soc") if c.get("soc") is not None else agg["b"]
        added = agg["e"]
        if (added is None or added <= 0) and cp["start_rated_km"] is not None and c.get("rated_km") is not None:
            eff = self.lb.efficiency(cp["car_id"])
            if eff:
                added = max(0.0, c["rated_km"] - cp["start_rated_km"]) * eff
        if (added or 0) < 0.05 and (end_soc or 0) - (cp["start_soc"] or 0) < 0.5:
            self.lb.ex("DELETE FROM charges WHERE cp_id=?", (cid,), commit=False)
            self.lb.ex("DELETE FROM charging_processes WHERE id=?", (cid,))
            return
        fast = bool(agg["f"]) or bool(cp["fast"])
        row = {"end_ts": ts, "duration_min": round((ts - cp["start_ts"]) / 60.0, 1), "end_soc": end_soc,
               "end_rated_km": c.get("rated_km"), "end_ideal_km": c.get("ideal_km"),
               "energy_added": None if added is None else round(added, 2), "max_power": agg["p"],
               "outside_temp_avg": agg["ot"], "fast": 1 if fast else 0}
        row["cost"] = self.cost(cp, added or 0, fast)
        self.lb.update("charging_processes", cid, {k: v for k, v in row.items() if v is not None})

    def cost(self, cp, kwh, fast):
        if cp.get("geofence_id"):
            g = self.lb.one("SELECT * FROM geofences WHERE id=?", (cp["geofence_id"],))
            if g and g["cost_per_kwh"] is not None:
                return round(kwh * g["cost_per_kwh"] + (g["session_fee"] or 0), 2)
        price = self.s.get("price_dc" if fast else "price_ac")
        return None if price in (None, "") else round(kwh * float(price), 2)

    def live(self, vin):
        """Valores actuales para el resumen."""
        c = dict(self.cur.get(vin, {}))
        ctx = self.ctx.get(vin, {})
        c["driving"] = bool(ctx.get("drive"))
        c["charging"] = bool(ctx.get("charge"))
        return c
