"""Núcleo del puente: une MQTT (telemetría), detector, historial, Tesla y el móvil."""
import json
import logging
import os
import secrets
import threading
import time

from . import certs, p256, tesla
from .front import telemetry_hostname
from .detector import Detector, CAT_SYSTEM, INFO
from .commands import Commander
from .geocode import Geocoder
from .superchargers import Superchargers
from .service import Service
from .devices import Devices
from .mailer import Mailer
from .webpush import Pusher
from .importer import Importer
from .logbook import Logbook, Recorder
from .hub import Hub
from .access import Access
from .cameras import Cameras
from .alerts import Router
from .whatsapp import WhatsApp
from .usbread import UsbReader
from .mqtt_broker import Broker
from .store import EventStore, Settings

log = logging.getLogger("bridge")

VERSION = "1.0"
PRODUCT = "SentryEye"
BATCH_SECONDS = 1.0


class Bridge:
    def __init__(self, data_dir, hostname, telemetry_port=4443, mqtt_host="0.0.0.0", mqtt_port=1883,
                 mqtt_public_host="bridge", clock=time.time, make_certs=True, geocode=True,
                 public_port=6333, telemetry_host=None):
        self.data_dir = data_dir
        self.clock = clock
        os.makedirs(data_dir, exist_ok=True)
        self.settings = Settings(os.path.join(data_dir, "settings.json"))
        self.events = EventStore(os.path.join(data_dir, "events.db"))
        self.hub = Hub()
        self.tesla = tesla.Tesla(self.settings)
        self.key = p256.PrivateKey.load_or_create(os.path.join(data_dir, "private-key.pem"))
        self.hostname = (hostname or "").strip().lower()
        self.telemetry_port = int(telemetry_port)          # puerto interno del receptor oficial de Tesla
        self.public_port = int(public_port)                 # el único puerto abierto en el router (6333)
        self.public = self.hostname + (":%d" % self.public_port if self.public_port != 443 else "")
        self.telemetry_host = telemetry_hostname(self.hostname, telemetry_host)   # nombre que usa el coche
        self.front = None
        self._lock = threading.RLock()
        self._pending = {}
        self._dirty = False
        self.last_message_at = None
        self.field_log = {}
        self.last_errors = []

        upd = {}
        if not self.settings.get("app_token"):
            upd["app_token"] = secrets.token_urlsafe(32)
        if not self.settings.get("mqtt_password"):
            upd["mqtt_password"] = secrets.token_urlsafe(24)
        if not self.settings.get("session_secret"):
            upd["session_secret"] = secrets.token_hex(32)
        if self.hostname and self.settings.get("hostname") != self.hostname:
            upd["hostname"] = self.hostname
        if self.hostname and self.settings.get("public") != self.public:
            upd["public"] = self.public
        if upd:
            self.settings.update(**upd)

        self.detector = Detector(self._emit, rhd=bool(self.settings.get("rhd", False)))
        try:
            with open(os.path.join(data_dir, "state.json")) as f:
                self.detector.load(json.load(f))
        except (OSError, ValueError):
            pass

        # Diario del coche
        self.logbook = Logbook(os.path.join(data_dir, "logbook.db"))
        self.geocoder = Geocoder(self.logbook, enabled=geocode)
        self.superchargers = Superchargers(self.data_dir, enabled=geocode)
        self.service = Service(self)
        self.devices = Devices(self)
        self.access = Access(self.data_dir)
        self.cameras = Cameras(self)
        self.usb = UsbReader(self)
        self.alerts = Router(self)
        self.whatsapp = WhatsApp(self)
        self.is_demo = False
        self.mailer = Mailer(self)
        self.pusher = Pusher(self.data_dir, self.hostname)
        self.recorder = Recorder(self.logbook, self.settings, self.geocoder, clock=clock)
        try:
            with open(os.path.join(data_dir, "recorder.json")) as f:
                self.recorder.cur.update(json.load(f))
        except (OSError, ValueError):
            pass
        self.importer = Importer(self.logbook, data_dir)
        self.commander = Commander(self.tesla, self.settings, location=self._car_location, on_sent=self._cmd_sent,
                                   moving=self.car_moving)

        self.ca_pem = None
        if make_certs and self.hostname:
            tdir = os.path.join(data_dir, "telemetry")
            self.ca_pem = certs.ensure_certs(os.path.join(tdir, "certs"), self.hostname, extra=[self.telemetry_host.lower()])
            certs.write_telemetry_config(os.path.join(tdir, "config.json"), self.telemetry_port,
                                         mqtt_public_host, mqtt_port, "telemetry", self.settings.get("mqtt_password"))

        self.broker = Broker(mqtt_host, mqtt_port, "telemetry", self.settings.get("mqtt_password"), self.on_mqtt)

    # ---------------- arranque ----------------

    def start(self):
        self.broker.start()
        self.geocoder.start()
        self.pusher.start()
        for target, name in ((self._ticker, "tick"), (self._maintenance, "maint")):
            threading.Thread(target=target, name=name, daemon=True).start()

    def _ticker(self):
        n = 0
        while True:
            time.sleep(0.5)
            self.tick()
            n += 1
            if n % 60 == 0:
                self.save_state()
                self._record(self.service.check)   # avisos de mantenimiento (cada 30 s)
                self._record(self.cameras.watch)   # la Box Car dejó de dar señales

    def _maintenance(self):
        time.sleep(60)
        while True:
            try:
                self.maintenance()
            except Exception as e:
                log.warning("Mantenimiento: %s", e)
            time.sleep(6 * 3600)

    # ---------------- MQTT -> detector ----------------

    def on_mqtt(self, topic, payload):
        parts = topic.split("/")
        if len(parts) < 3:
            return
        vin, kind = parts[1], parts[2]
        try:
            value = json.loads(payload.decode("utf-8")) if payload else None
        except ValueError:
            value = payload.decode("utf-8", "replace")
        now = self.clock()
        self.last_message_at = now
        with self._lock:
            if kind == "v" and len(parts) >= 4:
                field = parts[3]
                # diagnóstico (Servidor → Datos que llegan del coche): último valor y hora de cada campo
                self.field_log[field] = (value, now)
                if value is None:
                    return  # dato no disponible
                batch = self._pending.get(vin)
                if batch is not None and field in batch["fields"] and batch["fields"][field] != value:
                    # El mismo campo cambia otra vez antes de procesar: no se pisa ningún cambio
                    # (p. ej. Armado -> Alerta -> Armado en un segundo).
                    self.flush(vin)
                    batch = None
                if batch is None:
                    batch = self._pending[vin] = {"due": now + BATCH_SECONDS, "fields": {}}
                batch["fields"][field] = value
            elif kind == "alerts" and len(parts) >= 5 and parts[-1] == "current":
                self.flush(vin)
                self.detector.on_alert(vin, "/".join(parts[3:-1]), value, now)
                self._changed()
            elif kind == "connectivity":
                self.flush(vin)
                status = (value or {}).get("Status") if isinstance(value, dict) else value
                self.detector.on_connectivity(vin, status, now)
                self._record(self.recorder.on_connectivity, vin, status, now)
                self._changed()
            elif kind == "errors":
                self.last_errors = ([{"ts": now, "name": "/".join(parts[3:]), "data": value}] + self.last_errors)[:20]
                log.warning("Error de telemetría del coche %s: %s %s", vin, "/".join(parts[3:]), value)
                self._skip_field(value)

    def _skip_field(self, value):
        """El coche dice que no puede enviar un campo (p. ej. RouteLine en un Model S con MCU2): se quita de la
        configuración y se vuelve a enviar sola, una vez por hora como mucho. Enviarla no despierta el coche."""
        items = value if isinstance(value, list) else [value]
        new = []
        for it in items:
            tags = (it or {}).get("Tags") if isinstance(it, dict) else None
            f = (tags or {}).get("field_name") if isinstance(tags, dict) else None
            if f and f in tesla.telemetry_fields(True) and f not in (self.settings.get("tele_skip") or []):
                new.append(f)
        if not new or self.is_demo:
            return
        self.settings.update(tele_skip=sorted(set((self.settings.get("tele_skip") or []) + new)))
        log.info("El coche no admite %s: se quita de la telemetría", ", ".join(new))
        if (self.clock() - (getattr(self, "_skip_resent", 0) or 0) < 3600 or not self.settings.get("telemetry_exp")
                or self.settings.get("tele_off")):
            return
        self._skip_resent = self.clock()

        def resend():
            time.sleep(10)
            try:
                self.activate_telemetry()
                log.info("Telemetría reenviada sin %s", ", ".join(new))
            except Exception as e:  # noqa
                log.warning("No se pudo reenviar la telemetría: %s", e)
        threading.Thread(target=resend, daemon=True).start()

    def flush(self, vin=None, force=False):
        now = self.clock()
        with self._lock:
            for v in list(self._pending):
                if vin is not None and v != vin:
                    continue
                b = self._pending[v]
                if force or vin is not None or now >= b["due"]:
                    del self._pending[v]
                    self.detector.on_fields(v, b["fields"], now)
                    self._record(self.recorder.on_fields, v, b["fields"], now)
                    self._changed()

    def tick(self):
        self.flush()
        with self._lock:
            self.detector.tick(self.clock())
            self._record(self.recorder.tick, self.clock())
        self._smart_tele()

    SMART_STABLE_S = 60      # al cerrar: 1 min cerrado y sin Centinela antes de volver a la mínima
    SMART_MIN_GAP_S = 120    # y como mucho una vuelta a la mínima cada 2 min
    SMART_MAX_PER_HOUR = 6   # tope de envíos de configuración por hora (evita que el coche esté recibiendo cambios sin parar)
    SMART_RETRY_S = 300

    def wanted_profile(self, vin):
        st = self.detector.vehicles.get(vin)
        if st is None:
            return None
        gear = (st.gear or "").upper()
        if gear in ("D", "R", "N"):
            return "marcha"
        if st.sentry in ("armed", "aware", "panic", "quiet"):
            return "centinela"
        # desbloqueado o con alguna puerta/maletero abierto: alguien está usando el coche → completa
        if st.locked is False or any(v for v in (st.doors or {}).values()):
            return "abierto"
        if st.sentry in ("off", "idle") and st.locked is True:
            return "reposo"     # cerrado y sin Centinela (sin marcha puesta)
        return None   # aún no se sabe: no se toca

    def telemetry_on_request(self):
        """Botón «Activar telemetría» (app o panel): completa ahora; si el coche sigue aparcado y cerrado se volverá a borrar."""
        vin = self.settings.get("vin")
        self.settings.update(tele_off=False, tele_state="full")
        resp = self._activate_telemetry(vin) if vin else {}
        self._smart_since, self._smart_last = None, self.clock()
        return resp

    def user_active(self):
        self._user_seen = self.clock()

    def _smart_tele(self):
        """Telemetría mínima en reposo, sin consultas a Tesla.
        · Aparcado en P sin Centinela: configuración MÍNIMA (solo marcha y Centinela, y solo cuando cambian).
        · En marcha (D, R, N) o con el Centinela: configuración COMPLETA (todos los datos).
        El propio coche avisa por la telemetría mínima cuando pones la D o el Centinela; nada de esto despierta el coche.

        SentryEye: desactivado. Para monitorizar hace falta la telemetría COMPLETA siempre (km, batería,
        autonomía, límite, temperaturas…); con «Borrar al aparcar» o «Mínima en reposo» el coche dejaba de enviarlos."""
        return
        vin = self.settings.get("vin")
        if not vin or getattr(self, "_smart_busy", False):
            return
        now = self.clock()
        if self.settings.get("tm_mode"):
            return self._tm_tick(vin, now)
        if not self.settings.get("smart_tele"):
            return
        if self.settings.get("tele_state") == "deleted":
            # Borrada al cerrar: el coche no envía nada. Se vuelve a activar al usar la app o el panel y,
            # si lo eliges, cuando Tesla dice que el coche se ha despertado (consulta que no lo despierta).
            since = self.settings.get("tele_deleted_at") or now
            # Solo vuelve sola si lo has pedido expresamente (botón «Activar telemetría» en la app o el panel).
            # Tener la app o el panel abiertos NO la reactiva: eso creaba un bucle borrar/activar que dejaba el coche despierto.
            used = False
            woke = False
            if self.settings.get("smart_poll"):
                api = self.api_state(vin)
                if api in ("asleep", "offline"):
                    self._smart_slept = True
                woke = api == "online" and (getattr(self, "_smart_slept", False) or now - since > 1200)
            if (used or woke) and now - (getattr(self, "_smart_last", 0) or 0) > 30:
                self._smart_last = now
                self._smart_apply("full", vin)
            return
        if not self.settings.get("telemetry_exp"):
            return
        want = self.wanted_profile(vin)
        target = {"reposo": "min", "marcha": "full", "centinela": "full", "abierto": "full"}.get(want)
        if target is None or target == (self.settings.get("tele_state") or "full"):
            self._smart_since = None
            return
        if getattr(self, "_smart_target", None) != target or getattr(self, "_smart_since", None) is None:
            self._smart_target, self._smart_since = target, now
            # a la completa se pasa enseguida (al arrancar o poner el Centinela); a la mínima, tras 45 s
            if target == "min":
                return
        if target == "min" and now - self._smart_since < self.SMART_STABLE_S:
            return
        if now - (getattr(self, "_smart_last", 0) or 0) < (self.SMART_MIN_GAP_S if target == "min" else 5):
            return
        pushes = [t for t in (getattr(self, "_smart_pushes", None) or []) if now - t < 3600]
        if len(pushes) >= self.SMART_MAX_PER_HOUR:
            if not getattr(self, "_smart_capped", False):
                log.warning("Telemetría mínima en reposo: %d cambios en la última hora; se pausa para no molestar al coche",
                            len(pushes))
                self._smart_capped = True
            return
        self._smart_capped = False
        self._smart_pushes = pushes + [now]
        self._smart_last = now
        self._smart_apply(target, vin)

    TM_IDLE_S = 15 * 60      # 15 min parado sin Centinela ni carga → se deja dormir

    def _tm_tick(self, vin, now):
        """Modo ahorro.
        · Coche despierto (según Tesla, consulta que no lo despierta, cada 10 min como mucho) → telemetría completa.
        · Con el Centinela, en marcha o cargando → se mantiene la completa (los avisos del Centinela llegan al momento).
        · Parado 15 min sin Centinela ni carga → se BORRA la telemetría para que el coche se duerma y no se despierte cada hora."""
        if self.settings.get("tele_state") != "full" or not self.settings.get("telemetry_exp"):
            api = self.api_state(vin)
            if api in ("asleep", "offline"):
                self._smart_slept = True
            since = self.settings.get("tele_deleted_at") or 0
            if api == "online" and (getattr(self, "_smart_slept", False) or now - since > 1200) \
                    and now - (getattr(self, "_smart_last", 0) or 0) > 60:
                self._smart_last = now
                self._smart_apply("full", vin)
            return
        st = self.detector.vehicles.get(vin)
        gear = ((st.gear if st else "") or "").upper()
        sentry_on = bool(st) and st.sentry in ("armed", "aware", "panic", "quiet")
        charging = str((self.recorder.live(vin) or {}).get("charge_state") or "").lower() in ("charging", "starting")
        busy = gear in ("D", "R", "N") or sentry_on or charging
        if busy or st is None:
            self._tm_idle_since = None
            return
        if getattr(self, "_tm_idle_since", None) is None:
            self._tm_idle_since = now
            return
        if now - self._tm_idle_since >= self.TM_IDLE_S and now - (getattr(self, "_smart_last", 0) or 0) > 120:
            self._smart_last, self._tm_idle_since = now, None
            self._smart_apply("min", vin)

    def _smart_apply(self, target, vin):
        self._smart_busy = True

        def run():
            try:
                if target == "min" and (self.settings.get("smart_delete") or self.settings.get("tm_mode")):
                    # cerrado y sin Centinela: se BORRA (con cualquier configuración puesta el coche se despierta cada hora)
                    self.tesla.delete_telemetry(vin)
                    self.settings.update(tele_state="deleted", tele_deleted_at=self.clock(), telemetry_exp=None)
                    self._smart_slept, self._smart_since = False, None
                    log.info("Telemetría borrada del coche al cerrarlo (no enviará nada)")
                    return
                resp = self._activate_telemetry(vin, "reposo" if target == "min" else "completo")
                if resp.get("updated_vehicles"):
                    self.settings.update(tele_state=target, tele_deleted_at=None)
                    self._smart_since = None
                    log.info("Telemetría %s", "mínima (cerrado sin Centinela)" if target == "min" else "completa")
                else:
                    self._smart_last = self.clock() + self.SMART_RETRY_S
            except Exception as e:  # noqa
                log.warning("Telemetría mínima en reposo: %s", e)
                self._smart_last = self.clock() + self.SMART_RETRY_S
            finally:
                self._smart_busy = False
        threading.Thread(target=run, daemon=True).start()

    API_STATE_TTL = 600

    def api_state(self, vin):
        """Estado del coche según la API de Tesla (online / asleep / offline), sin despertarlo.

        Solo se usa cuando la telemetría lleva tiempo callada; se consulta como mucho cada 10 min
        y en segundo plano, para que el panel no espere a Tesla."""
        if (self.is_demo or not vin or not self.settings.get("refresh_token")
                or (self.settings.get("smart_tele") and not self.settings.get("smart_poll") and not self.settings.get("tm_mode"))):
            return None   # con la telemetría mínima no se hacen consultas a Tesla
        cache = getattr(self, "_api_state", None) or {}
        now = self.clock()
        if cache.get("vin") == vin and now - cache.get("ts", 0) < self.API_STATE_TTL:
            return cache.get("state")
        if not getattr(self, "_api_state_busy", False):
            self._api_state_busy = True

            def run():
                try:
                    r = self.tesla.api("GET", "/api/1/vehicles/%s" % vin).get("response") or {}
                    self._api_state = {"vin": vin, "ts": self.clock(), "state": r.get("state")}
                except Exception as e:
                    log.info("Estado del coche en Tesla: %s", e)
                    self._api_state = {"vin": vin, "ts": self.clock(), "state": cache.get("state")}
                finally:
                    self._api_state_busy = False
            threading.Thread(target=run, daemon=True).start()
        return cache.get("state") if cache.get("vin") == vin else None

    def car_moving(self):
        """El coche está en marcha: viaje en curso y marcha R/N/D o velocidad. Con él en marcha no se envían órdenes."""
        vin = self.settings.get("vin")
        if not vin:
            return False
        c = self.recorder.live(vin)
        if not c.get("driving"):
            return False
        g = str(c.get("gear") or "").replace("ShiftState", "").upper()
        return g in ("R", "N", "D") or (c.get("speed") or 0) > 1

    def _car_location(self):
        c = self.recorder.cur.get(self.settings.get("vin") or "", {})
        return (c["lat"], c["lon"]) if c.get("lat") is not None else None

    def _cmd_sent(self, label, ok, reason, source):
        vin = self.settings.get("vin") or ""
        st = self.detector.state(vin)
        with self._lock:
            self.detector.emit(st, self.clock(), INFO, CAT_SYSTEM, "COMMAND", "Orden remota",
                               "Orden: %s" % label, "%s desde %s%s" % ("Hecha" if ok else "Rechazada", source,
                                                                   (" (%s)" % reason) if reason and not ok else ""),
                               notify=False)

    def _record(self, fn, *args):
        # El diario nunca debe interrumpir las alertas
        try:
            fn(*args)
        except Exception:
            log.exception("Error en el diario")

    def _changed(self):
        self._dirty = True
        self.hub.publish("state", self.public_state())

    def _emit(self, ev):
        # Ajustes -> Alertas decide por qué canales sale cada aviso (app, Telegram, WhatsApp, llamada)
        self.alerts.prepare(ev)
        stored = self.events.add(ev)
        # los avisos del coche simulado de la demo se marcan, para no confundirlos con los del coche real
        log.info("%s: %s | %s | %s", "Aviso DEMO (simulado)" if self.is_demo else "Aviso", stored["title"], stored["zone"], stored["detail"])
        self.hub.publish("event", stored, event_id=stored["id"])
        if stored.get("notify"):
            self.pusher.notify(stored)
        if not self.is_demo:
            full = dict(ev)
            full.update(stored)
            self.alerts.dispatch(full)

    def save_state(self):
        if not self._dirty:
            return
        with self._lock:
            data = self.detector.dump()
            rec = {vin: dict(v) for vin, v in self.recorder.cur.items()}
            self._dirty = False
        for name, obj in (("state.json", data), ("recorder.json", rec)):
            path = os.path.join(self.data_dir, name)
            with open(path + ".tmp", "w") as f:
                json.dump(obj, f)
            os.replace(path + ".tmp", path)

    # ---------------- estado para el móvil ----------------

    def public_state(self):
        with self._lock:
            vin = self.settings.get("vin")
            st = self.detector.vehicles.get(vin) if vin else None
            if st is None and self.detector.vehicles:
                st = next(iter(self.detector.vehicles.values()))
            vehicle = st.to_public() if st else None
        return {
            "server_time": self.clock(), "vehicle": vehicle,
            "vehicle_name": (vehicle or {}).get("name") or self.settings.get("vehicle_name"),
            "telemetry_configured": bool(self.settings.get("telemetry_exp")),
            "telemetry_receiver": self.broker.clients > 0,
            "last_message_at": self.last_message_at,
        }

    def test_event(self, source="servidor"):
        with self._lock:
            vin = self.settings.get("vin") or "TEST"
            st = self.detector.state(vin)
            self.detector.emit(st, self.clock(), INFO, CAT_SYSTEM, "TEST", "Prueba",
                               "Aviso de prueba", "Enviado desde el %s. Si lo ves, las notificaciones funcionan." % source,
                               notify=True)

    # ---------------- telemetría ----------------

    def activate_telemetry(self):
        vin = self.settings.get("vin")
        if not vin:
            raise tesla.TeslaError(400, "Elige primero el vehículo (paso 5).")
        if not self.ca_pem:
            raise tesla.TeslaError(400, "Falta PUBLIC_HOSTNAME en docker-compose.yml.")
        try:
            return self._activate_telemetry(vin)
        except tesla.TeslaError as e:
            if "does not match with partner" not in str(e).lower():
                raise
            # El dominio no está registrado en la cuenta de socio de ESTA aplicación de Tesla
            # (p. ej. se creó otra aplicación en developer.tesla.com): se registra de nuevo y se reintenta.
            log.info("Telemetría: el dominio no coincide con la cuenta de socio; registrando %s de nuevo", self.hostname)
            self.settings.update(partner_registered=False)
            try:
                self.tesla.register_partner_checked(self.key.public_bytes.hex())
            except tesla.TeslaError as e2:
                raise tesla.TeslaError(400, "Tesla no reconoce %s como dominio de tu aplicación y no se ha podido "
                                       "registrar de nuevo (%s). En developer.tesla.com, el «origen permitido» de la "
                                       "aplicación debe ser exactamente https://%s, y la clave pública debe verse en "
                                       "https://%s/.well-known/appspecific/com.tesla.3p.public-key.pem."
                                       % (self.hostname, e2, self.hostname, self.hostname))
            self.settings.update(partner_registered=True, partner_domain=self.hostname)
            return self._activate_telemetry(vin)

    def tele_profile(self):
        """Perfil que se envía al coche: «completo» o, con la telemetría inteligente, el que toque ahora."""
        return "completo"   # SentryEye: siempre todos los datos

    def _activate_telemetry(self, vin, profile=None):
        loc = bool(self.settings.get("use_location", True))
        skip = tuple(self.settings.get("tele_skip") or ())
        profile = profile or self.tele_profile()
        prof = profile if profile in tesla.PROFILES else None
        claims = tesla.telemetry_claims(self.telemetry_host, self.public_port, self.ca_pem, include_location=loc, skip=skip, profile=prof)
        try:
            res = self.tesla.configure_telemetry(vin, p256.sign_for_fleet(self.key, "TelemetryClient", claims))
        except tesla.TeslaError as e:
            if e.status != 400 or "partner" in str(e).lower():
                raise
            # Firmwares nuevos ya no usan prefer_typed / delivery_policy: se reintenta sin ellos.
            claims = tesla.telemetry_claims(self.telemetry_host, self.public_port, self.ca_pem,
                                            include_location=loc, legacy=False, skip=skip, profile=prof)
            res = self.tesla.configure_telemetry(vin, p256.sign_for_fleet(self.key, "TelemetryClient", claims))
        resp = res.get("response") or {}
        if resp.get("updated_vehicles"):
            self.settings.update(tele_state="full", tele_deleted_at=None,
                                 smart_tele=False, smart_delete=False, smart_poll=False, tm_mode=False)
            self.settings.update(telemetry_exp=claims["exp"], telemetry_set_at=self.clock(),
                                 telemetry_fields_version=tesla.FIELDS_VERSION, tele_profile_sent=profile,
                                 tele_target="%s:%d" % (self.telemetry_host, self.public_port))
        return resp

    def new_key(self):
        """Clave nueva para Tesla (cuando la actual ya está registrada con otro dominio). La antigua se guarda aparte."""
        path = os.path.join(self.data_dir, "private-key.pem")
        if os.path.exists(path):
            os.replace(path, os.path.join(self.data_dir, "private-key.old-%d.pem" % int(self.clock())))
        self.key = p256.PrivateKey.load_or_create(path)
        self.settings.update(partner_registered=False, partner_domain=None, telemetry_exp=None)
        log.info("Clave nueva creada: hay que registrar el dominio (3), emparejar la llave (6) y reenviar la telemetría (7)")

    def maintenance(self):
        try:
            self.cameras.maintenance()
        except Exception:
            log.exception("Cámaras: limpieza")
        if not self.settings.get("refresh_token"):
            return
        if self.clock() - (self.settings.get("token_refreshed_at") or 0) > 7 * 86400:
            self.tesla.access_token(force=True)  # mantiene vivo el refresh token
        exp = self.settings.get("telemetry_exp")
        outdated = (self.settings.get("telemetry_fields_version", 1) != tesla.FIELDS_VERSION or
                    self.settings.get("tele_state") not in (None, "full") or
                    self.settings.get("tele_profile_sent") not in (None, "completo") or
                    self.settings.get("tele_target") != "%s:%d" % (self.telemetry_host, self.public_port))
        deleted = self.settings.get("tele_state") == "deleted" and self.settings.get("vin")   # borrada por el modo antiguo
        if not self.settings.get("tele_off") and ((exp and (exp - self.clock() < 30 * 86400 or outdated)) or deleted):
            # renovación o actualización de SentryEye con campos nuevos: se reenvía la configuración
            self.activate_telemetry()
        self.events.prune()
