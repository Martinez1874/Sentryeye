"""Convierte los datos de Fleet Telemetry en avisos para el móvil.

Entradas (lo que publica fleet-telemetry por MQTT):
  - campos del vehículo  -> on_fields(vin, {campo: valor}, ts)   (agrupados por ráfaga)
  - alertas del coche    -> on_alert(vin, nombre, payload, ts)
  - conectividad         -> on_connectivity(vin, estado, ts)
  - temporizador         -> tick(ts)  (cada ~2 s, para decisiones aplazadas)

Tesla no informa de qué cámara disparó el Centinela. Cuando el coche sí indica una zona
(puerta, ventanilla, maletero, asiento, puerto de carga...) se usa para el aviso.
"""
import math
import re

# Severidades
INFO, WARNING, CRITICAL = 0, 1, 2

# Categorías (el móvil permite activar/desactivar cada una)
CAT_THREAT = "amenaza"
CAT_SENTRY = "centinela"
CAT_CONN = "conexion"
CAT_CAR_ALERT = "alerta_coche"
CAT_USE = "uso"
CAT_SYSTEM = "sistema"

DEFAULT_NOTIFY = {CAT_THREAT: True, CAT_SENTRY: True, CAT_CONN: True, CAT_CAR_ALERT: True,
                  CAT_USE: False, CAT_SYSTEM: True}

ARMED_STATES = ("armed", "aware", "panic", "quiet")

SENTRY_LABEL = {
    "off": "Desactivado", "idle": "En espera", "armed": "Armado", "aware": "Alerta",
    "panic": "ALARMA", "quiet": "Silencioso", "unknown": "Desconocido",
}

UNLOCK_GRACE = 30.0       # s: tras desbloquear, abrir puertas es uso normal
DISARM_WINDOW = 8.0       # s: espera para distinguir propietario de intrusión
THREAT_REPEAT = 90.0      # s: segunda alerta en este margen = amenaza persistente
THREAT_MERGE = 15.0       # s: alertas más juntas cuentan como una
ZONE_LOOKBACK = 15.0      # s: zona física cercana a la alerta
THREAT_TAIL = 60.0        # s: cambios físicos tras una alerta se marcan "durante la alerta"
OFFLINE_GRACE = 120.0     # s: desconexión con Centinela armado antes de avisar
MOVE_COOLDOWN = 600.0
TOW_DISTANCE_M = 150.0
ALERT_REPEAT = 1800.0

DOOR_KEYS = ("DriverFront", "PassengerFront", "DriverRear", "PassengerRear", "TrunkFront", "TrunkRear")
WINDOW_FIELDS = ("FdWindow", "FpWindow", "RdWindow", "RpWindow")

SECURITY_WORDS = ("sentry", "alarm", "intrus", "tilt", "glass", "panic", "secur", "theft", "break", "tow",
                  "siren", "vcsec", "keyfob", "unauthor")


# ---------------- Normalización de valores ----------------

def _bool(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("true", "1", "yes", "on"):
            return True
        if s in ("false", "0", "no", "off"):
            return False
    return None


def _num(v):
    try:
        f = float(v)
        return None if math.isnan(f) else f
    except (TypeError, ValueError):
        return None


def norm_sentry(v):
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return {0: "unknown", 1: "off", 2: "idle", 3: "armed", 4: "aware", 5: "panic", 6: "quiet"}.get(int(v), "unknown")
    s = str(v).strip()
    s = re.sub(r"^SentryModeState", "", s, flags=re.I).lower()
    aliases = {"standby": "armed", "alert": "aware", "alarm": "panic", "on": "armed", "true": "armed",
               "false": "off", "": "unknown"}
    s = aliases.get(s, s)
    return s if s in SENTRY_LABEL else "unknown"


def norm_window(v):
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return {0: "unknown", 1: "closed", 2: "partial", 3: "open"}.get(int(v), "unknown")
    s = re.sub(r"^WindowState", "", str(v).strip(), flags=re.I).lower()
    if s in ("closed", "close"):
        return "closed"
    if s in ("partiallyopen", "partial", "vent", "venting"):
        return "partial"
    if s in ("opened", "open"):
        return "open"
    return "unknown"


def norm_doors(v):
    """Devuelve {DriverFront: bool, ...} o None."""
    if v is None:
        return None
    if isinstance(v, dict):
        out = {}
        for k in DOOR_KEYS:
            if k in v:
                b = _bool(v[k])
                if b is not None:
                    out[k] = b
        return out or None
    if isinstance(v, str):
        low = v.lower()
        return {k: (k.lower() in low) for k in DOOR_KEYS}
    return None


def norm_gear(v):
    if v is None:
        return None
    s = re.sub(r"^ShiftState", "", str(v).strip(), flags=re.I).upper()
    return s if s in ("P", "R", "N", "D") else ("SNA" if s in ("SNA", "INVALID") else None)


def humanize_alert(name):
    n = re.sub(r"^[A-Za-z0-9]+_[a-z]\d+_", "", name or "")
    n = re.sub(r"([a-z])([A-Z])", r"\1 \2", n).replace("_", " ").strip()
    return n[:1].upper() + n[1:] if n else (name or "Alerta")


def distance_m(a, b):
    lat1, lon1 = math.radians(a[0]), math.radians(a[1])
    lat2, lon2 = math.radians(b[0]), math.radians(b[1])
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371000.0 * 2 * math.asin(min(1.0, math.sqrt(h)))


# ---------------- Detector ----------------

class VehicleState:
    def __init__(self, vin):
        self.vin = vin
        self.name = None
        self.sentry = None
        self.locked = None
        self.doors = {}
        self.windows = {}
        self.seat = None
        self.gear = None
        self.speed = None
        self.location = None
        self.parked_at = None
        self.battery = None
        self.charge_door = None
        self.hazards = None
        self.version = None
        self.flags = {}
        self.online = None
        self.last_seen = 0.0
        # memoria para correlaciones
        self.last_unlock = -1e18
        self.last_sentry_off = -1e18
        self.disarm_due = None
        self.last_threat = -1e18
        self.threat_until = -1e18
        self.threat_count = 0
        self.recent_zones = []
        self.offline_since = None
        self.offline_warned = False
        self.low_batt_warned = False
        self.last_move_alert = -1e18
        self.alerts_seen = {}

    def armed(self):
        return self.sentry in ARMED_STATES

    def secure(self):
        return self.armed() or self.locked is True

    def to_public(self):
        return {
            "vin": self.vin, "name": self.name, "sentry": self.sentry,
            "sentry_label": SENTRY_LABEL.get(self.sentry or "unknown"),
            "locked": self.locked, "doors": self.doors, "windows": self.windows,
            "driver_seat": self.seat, "gear": self.gear, "speed_kmh": None if self.speed is None else round(self.speed * 1.609344, 1),
            "battery": self.battery, "charge_door_open": self.charge_door, "hazards": self.hazards,
            "version": self.version, "online": self.online, "last_seen": self.last_seen,
        }

    _PERSIST = ("name", "sentry", "locked", "doors", "windows", "seat", "gear", "battery", "charge_door",
                "hazards", "version", "flags", "online", "last_seen", "parked_at", "low_batt_warned")

    def dump(self):
        return {k: getattr(self, k) for k in self._PERSIST}

    def load(self, d):
        for k in self._PERSIST:
            if k in d:
                setattr(self, k, d[k])
        if isinstance(self.parked_at, list):
            self.parked_at = tuple(self.parked_at)


class Detector:
    def __init__(self, emit, rhd=False):
        """emit(evento: dict) recibe cada aviso generado."""
        self.emit_cb = emit
        self.rhd = rhd
        self.vehicles = {}

    # ---- utilidades ----

    def state(self, vin):
        st = self.vehicles.get(vin)
        if st is None:
            st = self.vehicles[vin] = VehicleState(vin)
        return st

    def side(self, driver):
        left = driver != self.rhd
        return ("lado conductor" if driver else "lado acompañante") + (" (izquierdo)" if left else " (derecho)")

    def door_zone(self, key):
        return {
            "DriverFront": "Puerta delantera · " + self.side(True),
            "DriverRear": "Puerta trasera · " + self.side(True),
            "PassengerFront": "Puerta delantera · " + self.side(False),
            "PassengerRear": "Puerta trasera · " + self.side(False),
            "TrunkFront": "Maletero delantero (frunk)",
            "TrunkRear": "Maletero trasero",
        }[key]

    def window_zone(self, field):
        return {
            "FdWindow": "Ventanilla delantera · " + self.side(True),
            "RdWindow": "Ventanilla trasera · " + self.side(True),
            "FpWindow": "Ventanilla delantera · " + self.side(False),
            "RpWindow": "Ventanilla trasera · " + self.side(False),
        }[field]

    def emit(self, st, ts, severity, category, etype, zone, title, detail, notify=None):
        pref = notify
        if notify is None:
            notify = DEFAULT_NOTIFY.get(category, True)
        self.emit_cb({
            "ts": ts, "vin": st.vin, "vehicle": st.name or "Tesla", "severity": severity,
            "category": category, "type": etype, "zone": zone, "title": title, "detail": detail,
            "notify": bool(notify), "silent": pref is False, "force": pref is True, "sentry": st.sentry,
            "recording": self.recording(st, ts, category, etype),
        })

    @staticmethod
    def recording(st, ts, category, etype):
        """¿Guardó el coche un clip? Tesla no lo informa por telemetría: se deduce del Centinela.
        En alerta (Aware) o alarma (Panic) el coche graba en la memoria USB. None = no se sabe."""
        if category not in (CAT_THREAT, CAT_SENTRY):
            return None
        if st.sentry in ("aware", "panic") or etype in ("SENTRY_THREAT", "SENTRY_THREAT_REPEAT", "SENTRY_ALARM", "THREAT_END"):
            return True
        if category == CAT_THREAT and ts <= st.threat_until:
            return True  # cambio físico durante una alerta
        if st.sentry in ("off", "idle"):
            return False
        return None

    def _intrusion(self, st, ts):
        """¿Un cambio físico ahora mismo es sospechoso?"""
        return st.secure() and (ts - st.last_unlock) > UNLOCK_GRACE

    def _physical(self, st, ts, zone, title_threat, detail_threat, etype, title_use, sev=CRITICAL):
        st.recent_zones.append((ts, zone))
        st.recent_zones = [z for z in st.recent_zones if ts - z[0] <= 30]
        if self._intrusion(st, ts):
            during = ts <= st.threat_until
            detail = detail_threat + (" Ocurrió durante una alerta del Centinela." if during else "")
            self.emit(st, ts, sev, CAT_THREAT, etype, zone, title_threat, detail)
            return True
        self.emit(st, ts, INFO, CAT_USE, etype, zone, title_use, "Con el coche en uso (desbloqueado).")
        return False

    # ---- campos del vehículo ----

    def on_fields(self, vin, fields, ts):
        st = self.state(vin)
        st.last_seen = ts
        if st.online is not True:
            st.online = True
        st.offline_since = None

        if "VehicleName" in fields and fields["VehicleName"]:
            st.name = str(fields["VehicleName"])

        prev_secure = st.secure()

        # 1) Cerraduras (antes que nada: decide si lo demás es uso normal)
        if "Locked" in fields:
            lk = _bool(fields["Locked"])
            if lk is not None and lk != st.locked:
                old = st.locked
                st.locked = lk
                if old is True and lk is False:
                    st.last_unlock = ts
                    if st.armed():
                        self._schedule_disarm(st, ts)
                    else:
                        self.emit(st, ts, INFO, CAT_USE, "UNLOCKED", "Cerraduras", "Coche desbloqueado", "")
                elif old is False and lk is True:
                    self.emit(st, ts, INFO, CAT_USE, "LOCKED", "Cerraduras", "Coche bloqueado", "")

        # 2) Centinela
        if "SentryMode" in fields:
            self._sentry(st, norm_sentry(fields["SentryMode"]), ts)

        # 3) Puertas y maleteros
        if "DoorState" in fields:
            doors = norm_doors(fields["DoorState"])
            if doors:
                for k, is_open in doors.items():
                    was = st.doors.get(k)
                    st.doors[k] = is_open
                    if was is False and is_open:
                        zone = self.door_zone(k)
                        trunk = k.startswith("Trunk")
                        self._physical(st, ts, zone,
                                       ("Apertura: " if trunk else "Puerta abierta: ") + zone,
                                       "Se ha abierto %s con el coche protegido." % zone.lower(),
                                       "TRUNK_OPEN" if trunk else "DOOR_OPEN",
                                       ("Abierto: " if trunk else "Puerta abierta: ") + zone)
                    elif was is True and not is_open:
                        self.emit(st, ts, INFO, CAT_USE, "DOOR_CLOSED", self.door_zone(k),
                                  "Cerrado: " + self.door_zone(k), "")

        # 4) Ventanillas
        for f in WINDOW_FIELDS:
            if f in fields:
                w = norm_window(fields[f])
                if w is None or w == "unknown":
                    continue
                was = st.windows.get(f)
                st.windows[f] = w
                if was == "closed" and w in ("open", "partial"):
                    zone = self.window_zone(f)
                    self._physical(st, ts, zone, "Ventanilla abierta: " + zone,
                                   "Se ha abierto %s con el coche protegido." % zone.lower(),
                                   "WINDOW_OPEN", "Ventanilla abierta: " + zone, sev=WARNING)

        # 5) Asiento del conductor
        if "DriverSeatOccupied" in fields:
            occ = _bool(fields["DriverSeatOccupied"])
            if occ is not None:
                was = st.seat
                st.seat = occ
                if was is False and occ:
                    self._physical(st, ts, "Habitáculo · asiento del conductor",
                                   "Alguien se ha sentado al volante",
                                   "El asiento del conductor está ocupado con el coche protegido.",
                                   "SEAT_OCCUPIED", "Conductor a bordo")

        # 6) Tapa del puerto de carga
        if "ChargePortDoorOpen" in fields:
            cd = _bool(fields["ChargePortDoorOpen"])
            if cd is not None:
                was = st.charge_door
                st.charge_door = cd
                if was is False and cd:
                    self._physical(st, ts, "Puerto de carga", "Tapa de carga abierta",
                                   "Se ha abierto la tapa del puerto de carga con el coche protegido.",
                                   "CHARGE_DOOR_OPEN", "Tapa de carga abierta", sev=WARNING)

        # 7) Luces de emergencia
        if "LightsHazardsActive" in fields:
            hz = _bool(fields["LightsHazardsActive"])
            if hz is not None:
                was = st.hazards
                st.hazards = hz
                if was is False and hz and st.armed():
                    self.emit(st, ts, WARNING, CAT_THREAT, "HAZARDS", "Luces exteriores",
                              "Luces de emergencia encendidas",
                              "El coche ha encendido las luces de emergencia con el Centinela armado.")

        # 8) Marcha, velocidad y posición (robo / grúa)
        if "Gear" in fields:
            g = norm_gear(fields["Gear"])
            if g and g != "SNA":
                was = st.gear
                st.gear = g
                if g == "P":
                    st.parked_at = st.location
                elif was == "P" and g in ("D", "R", "N"):
                    if prev_secure and (ts - st.last_unlock) > UNLOCK_GRACE:
                        self.emit(st, ts, CRITICAL, CAT_THREAT, "GEAR", "Tren motriz",
                                  "¡El coche se ha puesto en marcha!",
                                  "Se ha engranado la marcha %s con el coche protegido." % g)
                    else:
                        self.emit(st, ts, INFO, CAT_USE, "GEAR", "Tren motriz", "Marcha %s" % g, "")

        if "VehicleSpeed" in fields:
            sp = _num(fields["VehicleSpeed"])
            if sp is not None:
                st.speed = sp
                parked = st.gear in (None, "P")
                if sp > 3 and parked and (st.locked is True or st.armed()) and ts - st.last_move_alert > MOVE_COOLDOWN:
                    st.last_move_alert = ts
                    self.emit(st, ts, CRITICAL, CAT_THREAT, "MOVING", "Vehículo completo",
                              "Movimiento con el coche aparcado",
                              "El coche se desplaza a %.0f km/h sin marcha engranada (¿grúa?)." % (sp * 1.609344))

        if "Location" in fields and isinstance(fields["Location"], dict):
            lat = _num(fields["Location"].get("latitude"))
            lon = _num(fields["Location"].get("longitude"))
            if lat is not None and lon is not None and not (lat == 0 and lon == 0):
                st.location = (lat, lon)
                if st.gear in (None, "P"):
                    if st.parked_at is None:
                        st.parked_at = st.location
                    else:
                        d = distance_m(st.parked_at, st.location)
                        if d > TOW_DISTANCE_M and (st.locked is True or st.armed()) and ts - st.last_move_alert > MOVE_COOLDOWN:
                            st.last_move_alert = ts
                            self.emit(st, ts, CRITICAL, CAT_THREAT, "TOWED", "Vehículo completo",
                                      "El coche se está moviendo (posible grúa)",
                                      "Se ha desplazado %.0f m desde donde estaba aparcado." % d)

        # 9) Batería con el Centinela armado
        if "BatteryLevel" in fields or "Soc" in fields:
            b = _num(fields.get("BatteryLevel", fields.get("Soc")))
            if b is not None:
                st.battery = round(b, 1)
                if st.armed() and b < 25 and not st.low_batt_warned:
                    st.low_batt_warned = True
                    self.emit(st, ts, WARNING, CAT_SENTRY, "LOW_BATTERY", "Batería",
                              "Batería baja (%d %%)" % b,
                              "El Centinela se apaga solo cuando la batería baja del 20 %.")
                elif b > 30:
                    st.low_batt_warned = False

        # 10) Ajustes de seguridad
        for f, label in (("GuestModeEnabled", "Modo invitado"), ("ValetModeEnabled", "Modo aparcacoches"),
                         ("PinToDriveEnabled", "PIN para conducir")):
            if f in fields:
                v = _bool(fields[f])
                if v is None:
                    continue
                was = st.flags.get(f)
                st.flags[f] = v
                if was is not None and was != v:
                    sev = WARNING if (f == "PinToDriveEnabled" and not v) else INFO
                    self.emit(st, ts, sev, CAT_SYSTEM, f.upper(), "Ajustes del coche",
                              "%s %s" % (label, "activado" if v else "desactivado"), "")

        if "Version" in fields and fields["Version"]:
            ver = str(fields["Version"]).split(" ")[0]
            if st.version and ver != st.version:
                self.emit(st, ts, INFO, CAT_SYSTEM, "SOFTWARE", "Software",
                          "Software actualizado a %s" % ver, "Versión anterior: %s" % st.version)
            st.version = ver

    def _sentry(self, st, new, ts):
        if new is None:
            return
        old = st.sentry
        if new == "unknown" or new == old:
            return
        st.sentry = new
        if old is None:
            return  # primer dato: solo estado
        was_armed = old in ARMED_STATES

        if new in ("aware", "panic"):
            self._threat(st, ts, new)
            return
        if new in ("armed", "quiet"):
            if old in ("aware", "panic"):
                self.emit(st, ts, INFO, CAT_SENTRY, "THREAT_END", "Perímetro del coche",
                          "Alerta finalizada", "El Centinela vuelve a estar armado.", notify=False)
            elif not was_armed:
                self.emit(st, ts, INFO, CAT_SENTRY, "SENTRY_ARMED", "Sistema", "Centinela armado",
                          "El Modo Centinela vigila el coche.")
            return
        # off / idle
        if was_armed:
            st.last_sentry_off = ts
            self._schedule_disarm(st, ts)
        elif new == "idle" and old == "off":
            self.emit(st, ts, INFO, CAT_SENTRY, "SENTRY_IDLE", "Sistema", "Centinela en espera",
                      "Activado pero sin vigilar (ubicación excluida, coche en uso o desbloqueado).", notify=False)

    def _threat(self, st, ts, kind):
        since_last = ts - st.last_threat
        st.last_threat = ts
        st.threat_until = ts + THREAT_TAIL
        if kind == "aware" and since_last <= THREAT_MERGE:
            return  # misma alerta que hace unos segundos
        st.threat_count = st.threat_count + 1 if since_last <= THREAT_REPEAT else 1
        zones = [z for t, z in st.recent_zones if ts - t <= ZONE_LOOKBACK]
        zone = zones[-1] if zones else "Perímetro del coche (Tesla no indica la cámara)"
        if kind == "panic":
            self.emit(st, ts, CRITICAL, CAT_THREAT, "SENTRY_ALARM", zone, "¡ALARMA ACTIVADA!",
                      "El Centinela ha pasado a modo alarma: suena la alarma y el coche graba en todas las cámaras.")
        elif st.threat_count >= 2:
            self.emit(st, ts, CRITICAL, CAT_THREAT, "SENTRY_THREAT_REPEAT", zone, "Amenaza persistente",
                      "El Centinela ha detectado actividad %d veces en menos de %d s." % (st.threat_count, THREAT_REPEAT))
        else:
            self.emit(st, ts, WARNING, CAT_THREAT, "SENTRY_THREAT", zone, "Amenaza detectada",
                      "El Centinela ha pasado a alerta: hay alguien o algo junto al coche y está grabando.")

    def _schedule_disarm(self, st, ts):
        if st.disarm_due is None:
            st.disarm_due = ts + DISARM_WINDOW

    def _eval_disarm(self, st, ts):
        start = st.disarm_due - DISARM_WINDOW
        st.disarm_due = None
        # Se mide respecto al inicio de la ventana, no al momento (algo posterior) en que se evalúa.
        unlocked = st.last_unlock >= start - 2
        off = not st.armed()
        if unlocked and off:
            self.emit(st, ts, INFO, CAT_SENTRY, "SENTRY_OFF_OWNER", "Sistema", "Centinela desactivado al abrir",
                      "El coche se desbloqueó y el Centinela se desarmó (llave, tarjeta o app).")
        elif unlocked:
            self.emit(st, ts, CRITICAL, CAT_THREAT, "UNLOCKED_ARMED", "Cerraduras",
                      "Desbloqueado con el Centinela armado",
                      "Las cerraduras se han abierto sin que el Centinela se desactivara.")
        elif off:
            self.emit(st, ts, WARNING, CAT_SENTRY, "SENTRY_OFF", "Sistema", "Centinela desactivado",
                      "Se ha desactivado con el coche %s (app, batería baja o ubicación excluida)."
                      % ("cerrado" if st.locked else "en estado desconocido" if st.locked is None else "abierto"))

    # ---- alertas del coche ----

    def on_alert(self, vin, name, payload, ts):
        st = self.state(vin)
        if not isinstance(payload, dict) or not name:
            return
        started = payload.get("StartedAt") or ""
        ended = payload.get("EndedAt")
        key = name + "|" + started
        if key in st.alerts_seen:
            return
        st.alerts_seen[key] = ts
        if len(st.alerts_seen) > 500:
            for k in sorted(st.alerts_seen, key=st.alerts_seen.get)[:250]:
                del st.alerts_seen[k]
        rk = "rate|" + name
        recent = st.flags.get(rk)
        if recent and ts - recent < ALERT_REPEAT and not ended:
            return
        st.flags[rk] = ts
        human = humanize_alert(name)
        security = any(w in name.lower() for w in SECURITY_WORDS)
        detail = "Código del coche: %s%s" % (name, " · ya finalizada" if ended else "")
        if security:
            self.emit(st, ts, CRITICAL, CAT_THREAT, "CAR_ALERT", "Indicada por el coche",
                      "Alerta de seguridad: " + human, detail)
        else:
            self.emit(st, ts, INFO, CAT_CAR_ALERT, "CAR_ALERT", "Indicada por el coche",
                      "Alerta del coche: " + human, detail)

    # ---- conectividad ----

    def on_connectivity(self, vin, status, ts):
        st = self.state(vin)
        s = (status or "").upper()
        if s == "CONNECTED":
            st.online = True
            st.last_seen = ts
            st.offline_since = None
            if st.offline_warned:
                st.offline_warned = False
                self.emit(st, ts, INFO, CAT_CONN, "ONLINE", "Conectividad", "Conexión recuperada",
                          "El coche vuelve a enviar datos.")
        elif s == "DISCONNECTED":
            st.online = False
            st.offline_since = ts
            st.offline_warned = False

    # ---- temporizador ----

    def tick(self, ts):
        for st in list(self.vehicles.values()):
            if st.disarm_due is not None and ts >= st.disarm_due:
                self._eval_disarm(st, ts)
            if (st.offline_since is not None and not st.offline_warned and st.armed()
                    and ts - st.offline_since >= OFFLINE_GRACE):
                st.offline_warned = True
                self.emit(st, ts, WARNING, CAT_CONN, "OFFLINE", "Conectividad", "Coche sin conexión",
                          "El Centinela estaba armado y el coche ha dejado de enviar datos hace %d min "
                          "(cobertura, batería o manipulación)." % ((ts - st.offline_since) // 60))

    # ---- persistencia ----

    def dump(self):
        return {vin: st.dump() for vin, st in self.vehicles.items()}

    def load(self, data):
        for vin, d in (data or {}).items():
            self.state(vin).load(d)
