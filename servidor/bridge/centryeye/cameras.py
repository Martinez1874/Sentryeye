"""Cámaras: grabaciones del coche que envía la Raspberry Pi Box Car SentryEye (Raspberry Pi en el USB del coche).

La Box Car hace de memoria USB del coche. Cuando el coche guarda un evento (Centinela o el botón de grabar de la
dashcam), la Box Car lo recorta y comprime, y lo sube aquí una sola vez por 4G/5G. El servidor (en la NAS) lo guarda,
avisa en la app y lo reenvía a Telegram y Dropbox según la configuración de Cámaras -> Configuración.

Menú como el de TeslaBox: General · Dashcam · Centinela · Directo · Destinos (Telegram, NAS, Dropbox) · Caja.
"""
import base64
import json
import logging
import os
import queue
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

log = logging.getLogger("camaras")

ANGLES = ("front", "back", "left_repeater", "right_repeater", "left_pillar", "right_pillar")
ANGLE_LABEL = {"front": "Delantera", "back": "Trasera", "left_repeater": "Lateral izquierda",
               "right_repeater": "Lateral derecha", "left_pillar": "Pilar izquierdo", "right_pillar": "Pilar derecho"}
FILE_RE = re.compile(r"^(mosaic|early|front|back|left_repeater|right_repeater|left_pillar|right_pillar)\.mp4$|^thumb\.jpg$")
VOL_RE = re.compile(r"^volume(USB)?\d+$")
ID_RE = re.compile(r"^(sentry|dashcam)-\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}$")
REASONS = {
    "sentry_aware_object_detection": "Centinela: algo se acercó al coche",
    "sentry_aware_accel": "Centinela: golpe o movimiento del coche",
    "sentry_panic_accel": "Centinela: alarma por golpe",
    "sentry_locked_handle_pulled": "Centinela: tiraron de una manilla",
    "user_interaction_dashcam_icon_tapped": "Dashcam: botón de grabar",
    "user_interaction_dashcam_panel_save": "Dashcam: guardado desde la pantalla",
    "user_interaction_dashcam_launcher_action_tapped": "Dashcam: botón de grabar",
    "user_interaction_honk": "Dashcam: claxon",
    "vehicle_auto_emergency_braking": "Frenada de emergencia",
}
QUALITY = ("alta", "media", "baja")
CHUNK_MAX = 8 * 1024 * 1024
TG_MAX = 49 * 1024 * 1024
BOX_VERSION = "1.0"

DEFAULT = {
    "general": {"car_name": "", "log_level": "info", "temp_max": 75, "offline_min": 10,
                "notify": {"low_storage": True, "early_warning": True, "early_video": True, "full_video": True}},
    "dashcam": {"enabled": True, "quality": "media", "duration": 45},
    "sentry": {"enabled": True, "cinematic": True, "quality": "media", "duration": 30, "ignore_angles": []},
    "stream": {"enabled": False, "copy": False, "quality": "baja", "angles": ["front"]},
    "telegram": {"enabled": False, "token": "", "recipients": ""},
    "nas": {"enabled": True, "keep_days": 90, "max_gb": 200, "folder": ""},
    "dropbox": {"enabled": False, "app_key": "", "app_secret": "", "refresh_token": "", "folder": "/SentryEye"},
}
SECRETS = (("telegram", "token"), ("dropbox", "app_secret"), ("dropbox", "refresh_token"))


def merged(cfg):
    out = json.loads(json.dumps(DEFAULT))
    for sec, vals in (cfg or {}).items():
        if isinstance(vals, dict) and sec in out:
            for k, v in vals.items():
                if isinstance(v, dict) and isinstance(out[sec].get(k), dict):
                    out[sec][k].update(v)
                else:
                    out[sec][k] = v
    return out


def mask(s):
    s = s or ""
    return "" if not s else ("•" * 6 + s[-4:] if len(s) > 8 else "•" * len(s))


def multipart(fields, files):
    """Cuerpo multipart/form-data (para la API de Telegram)."""
    bnd = uuid.uuid4().hex
    out = []
    for k, v in fields.items():
        out.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (bnd, k, v)).encode())
    for k, (name, data, ctype) in files.items():
        out.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"; filename=\"%s\"\r\nContent-Type: %s\r\n\r\n"
                    % (bnd, k, name, ctype)).encode())
        out.append(data)
        out.append(b"\r\n")
    out.append(("--%s--\r\n" % bnd).encode())
    return b"".join(out), "multipart/form-data; boundary=" + bnd


def _dur(sec):
    sec = max(0, int(sec))
    if sec < 3600:
        return "%d min" % (sec // 60)
    if sec < 86400:
        return "%d h %d min" % (sec // 3600, sec % 3600 // 60)
    return "%d días" % (sec // 86400)


class CamError(Exception):
    pass


class Cameras:
    def __init__(self, bridge, root=None, opener=None, clock=time.time):
        self.b = bridge
        self.clock = clock
        self.default_root = root or os.environ.get("CAMERAS_DIR") or os.path.join(bridge.data_dir, "camaras")
        # Volumen del Synology montado en el contenedor (docker-compose: «- /volume1:/nas»): desde la app se elige
        # cualquier carpeta de dentro. La demo nunca lo usa.
        self.nas_root = None if root else (os.environ.get("NAS_ROOT") or "/nas")
        self.root = self.default_root
        self._moving = False
        self._fallback = False
        try:
            self.root = self._resolve(merged(bridge.settings.get("box_config"))["nas"]["folder"]) or self.default_root
        except Exception:
            self.root = self.default_root
        os.makedirs(self.root, exist_ok=True)
        self.opener = opener or urllib.request.urlopen
        self._lock = threading.RLock()
        self.index = {}
        self.status = {}
        self.stream = {}
        self._dbx = {"token": None, "exp": 0}
        self.q = queue.Queue()
        self._scan()
        threading.Thread(target=self._worker, name="camaras", daemon=True).start()

    # ---------- carpeta de la NAS ----------

    def nas_available(self):
        return bool(self.nas_root) and os.path.isdir(self.nas_root) and os.access(self.nas_root, os.W_OK)

    # Rutas del Synology tal y como se ven en File Station / SSH: /volume1/..., /volumeUSB1/usbshare/...
    # Dentro del contenedor están en NAS_ROOT (/nas). Dos formas de montarlas en docker-compose.yml:
    #   antigua:  - /volume1:/nas                    (solo /volume1)
    #   nueva:    - /volume1:/nas/volume1  y  - /volume2:/nas/volume2  (las que quieras)
    def _mirror(self):
        try:
            return any(VOL_RE.match(n) for n in os.listdir(self.nas_root))
        except OSError:
            return False

    @staticmethod
    def host_path(folder):
        """Normaliza la ruta escrita en la app. Sin «/» delante = relativa a /volume1 (como en la 3.1.1)."""
        f = (folder or "").strip().replace("\\", "/")
        if not f:
            return ""
        if not f.startswith("/"):
            f = "/volume1/" + f
        parts = [p for p in f.split("/") if p]
        if not parts or not VOL_RE.match(parts[0]) or any(p in ("..", ".") or p.startswith(("@", "#")) for p in parts):
            raise CamError("Ruta no válida: tiene que empezar por /volume1, /volume2… o /volumeUSB1/usbshare… "
                           "(como la ves en File Station → Propiedades → Ruta).")
        return "/" + "/".join(parts)

    @staticmethod
    def mount_root(host):
        parts = host.strip("/").split("/")
        if parts[0].startswith("volumeUSB"):
            return "/" + "/".join(parts[:2]) if len(parts) > 1 else "/" + parts[0] + "/usbshare"
        return "/" + parts[0]

    def _compose_hint(self, mr):
        line = "- %s:/nas%s" % (mr, mr)
        extra = "" if self._mirror() or not self.nas_available() else \
            " y cambia la línea «- /volume1:/nas» por «- /volume1:/nas/volume1»"
        return ("El servidor no ve %s. En docker-compose.yml, en el servicio bridge → volumes, añade «%s»%s "
                "(y en environment «NAS_ROOT: /nas»). Luego Container Manager → Proyecto → Construir."
                % (mr, line, extra))

    def _container(self, host):
        """Ruta dentro del contenedor de una ruta del Synology; error claro si ese volumen no está montado."""
        if not self.nas_root:
            raise CamError("Carpetas del Synology no disponibles.")
        mr = self.mount_root(host)
        if self._mirror():
            full, mroot = self.nas_root + host, self.nas_root + mr
        elif mr == "/volume1" and self.nas_available():
            full, mroot = self.nas_root + host[len("/volume1"):], self.nas_root
        else:
            raise CamError(self._compose_hint(mr))
        if not os.path.isdir(mroot):
            raise CamError(self._compose_hint(mr))
        base = os.path.realpath(self.nas_root)
        full = os.path.realpath(full)
        if not (full == base or full.startswith(base + os.sep)):
            raise CamError("Carpeta no válida.")
        return full

    def _resolve(self, folder):
        """Ruta real (en el contenedor) de la carpeta elegida o escrita en la app. Nunca fuera de NAS_ROOT."""
        host = self.host_path(folder)
        return self._container(host) if host else None

    def folders(self, path=""):
        """Carpetas del Synology para elegir en la app (Cámaras -> Configuración -> NAS). path = ruta del Synology."""
        if not self.nas_available():
            return {"available": False, "path": "", "dirs": [], "parent": None}
        mirror = self._mirror()
        host = self.host_path(path) if (path or "").strip("/") else ("" if mirror else "/volume1")
        if not host:   # arriba del todo: los volúmenes montados
            dirs = sorted((n for n in os.listdir(self.nas_root) if VOL_RE.match(n)), key=str.lower)
            return {"available": True, "path": "", "dirs": dirs, "parent": None}
        if mirror:
            full = os.path.realpath(self.nas_root + host)
            if not full.startswith(os.path.realpath(self.nas_root) + os.sep):
                raise CamError("Carpeta no válida.")
        else:
            full = self._container(host)
        if not os.path.isdir(full):
            raise CamError("Esa carpeta no existe (o el disco no está conectado).")
        dirs = [n for n in sorted(os.listdir(full), key=str.lower)
                if not n.startswith((".", "@", "#")) and os.path.isdir(os.path.join(full, n))]
        parent = "/".join(host.split("/")[:-1])
        if not mirror and host == "/volume1":
            parent = None
        return {"available": True, "path": host, "dirs": dirs[:500], "parent": parent}

    def mkdir(self, path, name):
        name = (name or "").strip()
        if not name or "/" in name or name.startswith((".", "@", "#")) or len(name) > 100:
            raise CamError("Nombre de carpeta no válido.")
        host = self.host_path(path)
        if not host:
            raise CamError("Elige primero una carpeta.")
        os.makedirs(self._container(host + "/" + name), exist_ok=True)
        return self.folders(host)

    # Disco USB: si se desconecta, se guarda en la carpeta del servidor y, al volver, se mueve allí
    def _usb_marker(self):
        host = self.host_path(self.config()["nas"]["folder"])
        if not host or not host.startswith("/volumeUSB"):
            return None
        try:
            return os.path.join(self._container(self.mount_root(host)), ".sentryeye-disco")
        except CamError:
            return None

    def _target_ok(self):
        m = self._usb_marker()
        if not m:
            return True
        try:
            return os.path.exists(m)
        except OSError:
            return False

    def _check_target(self):
        """Antes de guardar y cada 30 s: si el disco USB elegido no está, usar la carpeta del servidor."""
        c = self.config()["nas"]
        if not c["folder"] or self._moving:
            return
        ok = self._target_ok()
        if not ok and not self._fallback:
            self._fallback = True
            self.root = self.default_root
            os.makedirs(self.root, exist_ok=True)
            self._scan()
            self._app_event("SEND_ERROR", "Disco de grabaciones no disponible",
                            "%s no está conectado: las grabaciones se guardan en la carpeta del servidor hasta que vuelva."
                            % self.host_path(c["folder"]), None, 1)
        elif ok and self._fallback:
            self._fallback = False
            try:
                self._set_root(self._resolve(c["folder"]))
            except CamError:
                self._fallback = True

    def _set_root(self, new):
        """Cambia la carpeta de las grabaciones y lleva allí las que ya había (en segundo plano)."""
        new = new or self.default_root
        if os.path.realpath(new) == os.path.realpath(self.root):
            return
        os.makedirs(new, exist_ok=True)
        old = self.root
        self.root = new
        self._moving = True
        threading.Thread(target=self._move_all, args=(old, new), daemon=True).start()

    def _move_all(self, old, new):
        self._moving = True
        try:
            tc = os.path.join(old, "TeslaCam")          # vídeos guardados desde un USB: se juntan con los de destino
            if os.path.isdir(tc):
                for dp, _, fns in os.walk(tc):
                    for f in fns:
                        dst = os.path.join(new, "TeslaCam", os.path.relpath(os.path.join(dp, f), tc))
                        if os.path.exists(dst):
                            continue
                        os.makedirs(os.path.dirname(dst), exist_ok=True)
                        try:
                            shutil.move(os.path.join(dp, f), dst)
                        except OSError as e:
                            log.warning("No se pudo mover %s: %s", f, e)
            for day in sorted(os.listdir(old)) if os.path.isdir(old) else []:
                src = os.path.join(old, day)
                if not os.path.isdir(src) or not (re.match(r"^\d{4}-\d{2}-\d{2}$", day) or day == "_directo"):
                    continue
                for item in os.listdir(src):
                    dst = os.path.join(new, day, item)
                    if os.path.exists(dst):
                        continue
                    os.makedirs(os.path.join(new, day), exist_ok=True)
                    try:
                        shutil.move(os.path.join(src, item), dst)
                    except OSError as e:
                        log.warning("No se pudo mover %s: %s", item, e)
                try:
                    os.rmdir(src)
                except OSError:
                    pass
        finally:
            self._moving = False
            self._scan()
            self._publish()

    # ---------- configuración ----------

    def config(self):
        return merged(self.b.settings.get("box_config"))

    def public_config(self):
        c = self.config()
        for sec, k in SECRETS:
            c[sec][k + "_set"] = bool(c[sec].get(k))
            c[sec][k] = mask(c[sec].get(k))
        c["folder"] = self.root
        c["fallback"] = self._fallback
        c["nas_available"] = self.nas_available()
        c["moving"] = self._moving
        c["box"] = self.box_info()
        return c

    def save_config(self, new):
        """Guarda lo que llega del formulario. Los secretos solo cambian si se escriben de nuevo."""
        cur = self.config()
        out = merged(cur)
        for sec, vals in (new or {}).items():
            if sec not in DEFAULT or sec == "stream" or not isinstance(vals, dict):   # directo desactivado
                continue
            for k, v in vals.items():
                if k not in DEFAULT[sec]:
                    continue
                if (sec, k) in SECRETS:
                    v = (v or "").strip()
                    if not v or "•" in v:
                        continue
                if isinstance(DEFAULT[sec][k], bool):
                    v = bool(v)
                elif isinstance(DEFAULT[sec][k], int) and not isinstance(DEFAULT[sec][k], bool):
                    try:
                        v = max(0, int(float(v)))
                    except (TypeError, ValueError):
                        continue
                elif isinstance(DEFAULT[sec][k], list):
                    v = [a for a in (v or []) if a in ANGLES]
                elif isinstance(DEFAULT[sec][k], dict):
                    v = {kk: bool(vv) for kk, vv in (v or {}).items() if kk in DEFAULT[sec][k]}
                    v = dict(out[sec][k], **v)
                else:
                    v = str(v or "").strip()[:500]
                out[sec][k] = v
        for sec in ("dashcam", "sentry", "stream"):
            if out[sec]["quality"] not in QUALITY:
                out[sec]["quality"] = "media"
        out["dashcam"]["duration"] = min(max(out["dashcam"]["duration"], 10), 180)
        out["sentry"]["duration"] = min(max(out["sentry"]["duration"], 10), 180)
        out["dropbox"]["folder"] = "/" + out["dropbox"]["folder"].strip("/ ") if out["dropbox"]["folder"].strip("/ ") else "/SentryEye"
        out["nas"]["folder"] = self.host_path(out["nas"]["folder"])
        same = out["nas"]["folder"] == self.host_path(cur["nas"]["folder"])
        try:
            new_root = self._resolve(out["nas"]["folder"]) if out["nas"]["folder"] else None
        except CamError:
            if not same:
                raise
            new_root = self.root          # la carpeta no cambia: se guardan el resto de ajustes
        if new_root and not same:
            os.makedirs(new_root, exist_ok=True)
            if out["nas"]["folder"].startswith("/volumeUSB"):
                try:
                    open(os.path.join(self._container(self.mount_root(out["nas"]["folder"])), ".sentryeye-disco"), "a").close()
                except OSError as e:
                    raise CamError("No se puede escribir en %s: %s" % (out["nas"]["folder"], e))
        self._fallback = False
        if out["telegram"]["enabled"] and not (out["telegram"]["token"] and out["telegram"]["recipients"]):
            raise CamError("Para Telegram hace falta el token del bot y al menos un destinatario (chat id).")
        if out["dropbox"]["enabled"] and not out["dropbox"]["refresh_token"]:
            raise CamError("Para Dropbox hay que conectar la cuenta primero (clave de la app y código de autorización).")
        self.b.settings.update(box_config=out)
        self._set_root(new_root)
        return out

    def token(self, regenerate=False):
        t = self.b.settings.get("box_token")
        if not t or regenerate:
            t = base64.urlsafe_b64encode(os.urandom(24)).decode().rstrip("=")
            self.b.settings.update(box_token=t)
        return t

    def check_token(self, header):
        t = self.b.settings.get("box_token")
        m = re.match(r"^Bearer\s+(\S+)$", header or "")
        if not t or not m:
            return False
        import hmac
        return hmac.compare_digest(m.group(1), t)

    def box_config(self):
        """Lo que descarga la Box Car: cómo grabar y (solo si hace falta) Telegram para avisar sin servidor."""
        c = self.config()
        return {"version": BOX_VERSION, "server_time": self.clock(), "car_name": c["general"]["car_name"] or
                self.b.settings.get("vehicle_name") or "Tesla", "log_level": c["general"]["log_level"],
                "notify": c["general"]["notify"], "dashcam": c["dashcam"], "sentry": c["sentry"],
                "stream": dict(c["stream"], enabled=False),   # directo desactivado (el Model S no lo permite)
                "fallback_telegram": {"token": c["telegram"]["token"], "recipients": c["telegram"]["recipients"]}
                if c["telegram"]["enabled"] else None}

    # ---------- estado de la Box Car ----------

    def heartbeat(self, data, ip):
        st = {k: data.get(k) for k in ("version", "hostname", "disk_free", "disk_total", "usb_free", "usb_total",
                                       "temp", "uptime", "queue", "net", "signal", "car_connected", "last_event")}
        st["ip"] = ip
        st["seen"] = self.clock()
        prev = self.b.settings.get("box_status") or {}
        now = self.clock()
        for k in ("low_warned", "disk_warned", "temp_warned", "err_ts"):
            st[k] = prev.get(k) or 0
        st["errors"] = [e for e in (data.get("errors") or []) if isinstance(e, dict)][-20:]
        c = self.config()
        ev = []
        if prev.get("offline_warned"):
            ev.append(("BOX_ONLINE", "La Box Car vuelve a estar conectada",
                       "Sin conexión durante %s." % _dur(now - (prev.get("seen") or now)), 0))
        elif not prev.get("seen"):
            ev.append(("BOX_ONLINE", "Box Car conectada por primera vez", "Raspberry Pi Box Car SentryEye %s" % (st.get("version") or ""), 0))
        low = st.get("usb_total") and st.get("usb_free") is not None and st["usb_free"] < 0.1 * st["usb_total"]
        if low and now - st["low_warned"] > 86400:
            st["low_warned"] = now
            ev.append(("BOX_LOW_STORAGE", "Poco espacio en la memoria del coche",
                       "Quedan %.1f GB libres en la memoria USB de la Box Car." % (st["usb_free"] / 1e9), 1))
        sd = st.get("disk_total") and st.get("disk_free") is not None and st["disk_free"] < 0.1 * st["disk_total"]
        if sd and now - st["disk_warned"] > 86400:
            st["disk_warned"] = now
            ev.append(("BOX_DISK", "Poco espacio en la tarjeta de la Box Car",
                       "Quedan %.1f GB libres en la tarjeta SD." % (st["disk_free"] / 1e9), 1))
        try:
            hot = st.get("temp") is not None and float(st["temp"]) >= float(c["general"]["temp_max"] or 75)
        except (TypeError, ValueError):
            hot = False
        if hot and now - st["temp_warned"] > 3600:
            st["temp_warned"] = now
            ev.append(("BOX_TEMP", "Temperatura alta en la Box Car",
                       "%.0f °C (límite %s °C). Revisa la ventilación." % (float(st["temp"]), c["general"]["temp_max"]),
                       2 if float(st["temp"]) >= 82 else 1))
        new_err = [e for e in st["errors"] if (e.get("ts") or 0) > st["err_ts"]]
        if new_err:
            st["err_ts"] = max(e.get("ts") or 0 for e in new_err)
            ev.append(("BOX_ERROR", "Error en la Box Car" if len(new_err) == 1 else "%d errores en la Box Car" % len(new_err),
                       "; ".join(str(e.get("msg") or "")[:120] for e in new_err[-3:]), 1))
        st["offline_warned"] = 0
        self.b.settings.update(box_status=st)
        for etype, title, detail, sev in ev:
            self._app_event(etype, title, detail, None, sev)
        return {"ok": True, "config": self.box_config()}

    def watch(self):
        """Cada 30 s: avisa si la Box Car deja de dar señales de vida (y comprueba el disco de las grabaciones)."""
        try:
            self._check_target()
        except Exception:  # noqa
            log.exception("disco de grabaciones")
        st = self.b.settings.get("box_status") or {}
        if not st.get("seen") or st.get("offline_warned"):
            return
        mins = self.config()["general"]["offline_min"] or 10
        if self.clock() - st["seen"] > mins * 60:
            st["offline_warned"] = self.clock()
            self.b.settings.update(box_status=st)
            self._app_event("BOX_OFFLINE", "La Box Car no responde",
                            "Sin señales de la Raspberry Pi Box Car SentryEye desde hace %d min (coche sin cobertura o apagado)." % mins,
                            None, 1)

    def tg_alert(self, text):
        self._tg_text(text)

    def box_info(self):
        st = dict(self.b.settings.get("box_status") or {})
        st["online"] = bool(st.get("seen")) and self.clock() - st["seen"] < 180
        st["latest"] = BOX_VERSION
        return st

    # ---------- eventos ----------

    def _dir(self, eid):
        day = eid.split("-", 1)[1][:10]
        return os.path.join(self.root, day, eid)

    def _scan(self):
        with self._lock:
            self.index = {}
            for day in sorted(os.listdir(self.root)) if os.path.isdir(self.root) else []:
                p = os.path.join(self.root, day)
                if not os.path.isdir(p) or not re.match(r"^\d{4}-\d{2}-\d{2}$", day):
                    continue
                for eid in os.listdir(p):
                    try:
                        with open(os.path.join(p, eid, "meta.json")) as f:
                            self.index[eid] = json.load(f)
                    except (OSError, ValueError):
                        continue

    def _save_meta(self, m):
        d = self._dir(m["id"])
        os.makedirs(d, exist_ok=True)
        tmp = os.path.join(d, "meta.json.tmp")
        with open(tmp, "w") as f:
            json.dump(m, f)
        os.replace(tmp, os.path.join(d, "meta.json"))
        with self._lock:
            self.index[m["id"]] = m

    def _car(self):
        return self.config()["general"]["car_name"] or self.b.settings.get("vehicle_name") or "Tesla"

    def new_event(self, data):
        eid = str(data.get("id") or "")
        if not ID_RE.match(eid):
            raise CamError("Identificador de evento no válido.")
        try:
            self._check_target()
        except Exception:  # noqa
            log.exception("disco de grabaciones")
        kind = eid.split("-", 1)[0]
        ts = float(data.get("ts") or self.clock())
        with self._lock:
            m = self.index.get(eid)
        if m:
            return m
        reason = str(data.get("reason") or "")
        m = {"id": eid, "kind": kind, "ts": ts, "reason": reason,
             "reason_text": REASONS.get(reason) or ("Centinela" if kind == "sentry" else "Dashcam"),
             "city": str(data.get("city") or "")[:80], "lat": data.get("lat"), "lon": data.get("lon"),
             "camera": data.get("camera"), "angles": [a for a in (data.get("angles") or []) if a in ANGLES],
             "files": {}, "status": "recibiendo", "created": self.clock(), "dest": {},
             "tg_done": bool(data.get("telegram_sent"))}   # la Box Car ya lo mandó a Telegram (sin servidor)
        self._save_meta(m)
        c = self.config()
        title = "Grabación del Centinela" if kind == "sentry" else "Grabación de la dashcam"
        detail = m["reason_text"] + (" · " + m["city"] if m["city"] else "")
        self._app_event("CLIP_SENTRY" if kind == "sentry" else "CLIP_DASHCAM", title, detail, eid,
                        2 if kind == "sentry" else 0)
        if self._tg_videos(c) and c["general"]["notify"]["early_warning"] and not m["tg_done"]:
            self.q.put(("tg_early", eid))
        self._publish()
        return m

    def _app_event(self, etype, title, detail, clip, sev):
        from .detector import CAT_SENTRY, CAT_SYSTEM
        ev = {"ts": self.clock(), "vin": self.b.settings.get("vin"), "vehicle": self._car(), "severity": sev,
              "category": CAT_SENTRY if etype == "CLIP_SENTRY" else CAT_SYSTEM, "type": etype, "zone": "Cámaras",
              "title": title, "detail": detail, "notify": None, "sentry": None, "recording": True if clip else None,
              "clip": clip}
        try:
            self.b._emit(ev)
        except Exception:
            log.exception("aviso de cámaras")

    def put_file(self, eid, name, off, total, body):
        if not ID_RE.match(eid) or not FILE_RE.match(name):
            raise CamError("Archivo no válido.")
        with self._lock:
            m = self.index.get(eid)
        if not m:
            raise CamError("Evento desconocido.")
        if total <= 0 or total > 500 * 1024 * 1024 or off < 0 or off + len(body) > total:
            raise CamError("Tamaño no válido.")
        d = self._dir(eid)
        part = os.path.join(d, name + ".part")
        have = os.path.getsize(part) if os.path.exists(part) else 0
        if off != have:
            return {"ok": False, "have": have}
        with open(part, "ab") as f:
            f.write(body)
        have += len(body)
        if have >= total:
            os.replace(part, os.path.join(d, name))
            with self._lock:
                m["files"][name] = total
                self._save_meta(m)
            if name == "early.mp4":
                self.q.put(("tg_video", eid, "early.mp4"))
            self._publish()
        return {"ok": True, "have": have}

    def have(self, eid, name):
        d = self._dir(eid)
        if os.path.exists(os.path.join(d, name)):
            return os.path.getsize(os.path.join(d, name))
        part = os.path.join(d, name + ".part")
        return os.path.getsize(part) if os.path.exists(part) else 0

    def done(self, eid):
        with self._lock:
            m = self.index.get(eid)
        if not m:
            raise CamError("Evento desconocido.")
        m["status"] = "listo"
        m["done"] = self.clock()
        self._save_meta(m)
        self.q.put(("fanout", eid))
        self._publish()
        return {"ok": True}

    def list(self, limit=300):
        with self._lock:
            items = sorted(self.index.values(), key=lambda m: -m["ts"])[:limit]
        out = []
        for m in items:
            d = {k: m.get(k) for k in ("id", "kind", "ts", "reason", "reason_text", "city", "lat", "lon", "camera",
                                       "angles", "status", "dest")}
            d["files"] = sorted(m.get("files") or {})
            d["size"] = sum((m.get("files") or {}).values())
            d["t0"], d["t1"] = self.window(m)
            out.append(d)
        return out

    def window(self, m):
        """Hora real del principio y del final del vídeo (como lo recorta la Box Car)."""
        c = self.config()
        if m.get("kind") == "sentry":
            dur = c["sentry"]["duration"]
            return m["ts"] - max(0, dur - 10), m["ts"] + 10
        return m["ts"] - c["dashcam"]["duration"], m["ts"]

    def track(self, t0, t1):
        """Posiciones del coche entre t0 y t1 (del diario), para el mapa del vídeo. Si estaba aparcado, su última posición."""
        lb = getattr(self.b, "logbook", None)
        vin = self.b.settings.get("vin")
        if not lb or not vin:
            return {"points": [], "parked": None}
        cid = lb.car_id(vin)
        t0, t1 = float(t0), float(t1)
        if t1 < t0 or t1 - t0 > 6 * 3600:
            raise CamError("Intervalo no válido.")
        rows = lb.q("SELECT ts, lat, lon, speed FROM positions WHERE car_id=? AND ts BETWEEN ? AND ? AND lat IS NOT NULL "
                    "ORDER BY ts LIMIT 5000", (cid, t0 - 90, t1 + 90))
        pts = [[r["ts"], r["lat"], r["lon"], None if r["speed"] is None else round(r["speed"], 1)] for r in rows]
        parked = None
        if not pts:
            r = lb.one("SELECT ts, lat, lon FROM positions WHERE car_id=? AND ts<=? AND lat IS NOT NULL ORDER BY ts DESC LIMIT 1",
                       (cid, t1))
            if r:
                parked = {"ts": r["ts"], "lat": r["lat"], "lon": r["lon"]}
        return {"points": pts, "parked": parked}

    def path(self, eid, name):
        if not ID_RE.match(eid or "") or not FILE_RE.match(name or ""):
            return None
        p = os.path.join(self._dir(eid), name)
        return p if os.path.isfile(p) else None

    def delete(self, eid):
        if not ID_RE.match(eid or ""):
            return False
        shutil.rmtree(self._dir(eid), ignore_errors=True)
        with self._lock:
            self.index.pop(eid, None)
        self._publish()
        return True

    def _publish(self):
        try:
            self.b.hub.publish("cams", {"n": len(self.index)})
        except Exception:
            pass

    # ---------- directo (stream) ----------

    def put_stream(self, angle, off, total, body):
        if angle not in ANGLES:
            raise CamError("Cámara no válida.")
        d = os.path.join(self.root, "_directo")
        os.makedirs(d, exist_ok=True)
        part = os.path.join(d, angle + ".mp4.part")
        if off == 0 and os.path.exists(part):
            os.remove(part)
        have = os.path.getsize(part) if os.path.exists(part) else 0
        if off != have:
            return {"ok": False, "have": have}
        with open(part, "ab") as f:
            f.write(body)
        have += len(body)
        if have >= total:
            os.replace(part, os.path.join(d, angle + ".mp4"))
            self.stream[angle] = self.clock()
            if self.config()["stream"]["copy"]:
                day = time.strftime("%Y-%m-%d")
                keep = os.path.join(self.root, "_directo", day)
                os.makedirs(keep, exist_ok=True)
                shutil.copy(os.path.join(d, angle + ".mp4"),
                            os.path.join(keep, time.strftime("%H-%M-%S") + "-" + angle + ".mp4"))
            self._publish()
        return {"ok": True, "have": have}

    def stream_info(self):
        d = os.path.join(self.root, "_directo")
        out = {}
        for a in ANGLES:
            p = os.path.join(d, a + ".mp4")
            if os.path.isfile(p):
                out[a] = os.path.getmtime(p)
        return out

    def stream_path(self, angle):
        p = os.path.join(self.root, "_directo", angle + ".mp4")
        return p if angle in ANGLES and os.path.isfile(p) else None

    # ---------- limpieza (NAS) ----------

    def maintenance(self):
        c = self.config()["nas"]
        keep = c["keep_days"] if c["enabled"] else 2     # sin NAS: solo 2 días, para verlos en la app
        now = self.clock()
        with self._lock:
            items = sorted(self.index.values(), key=lambda m: m["ts"])
        if keep:
            for m in items:
                if now - m["ts"] > keep * 86400:
                    self.delete(m["id"])
        if c["enabled"] and c["max_gb"]:
            total = sum(sum((m.get("files") or {}).values()) for m in items)
            for m in items:
                if total <= c["max_gb"] * 1e9:
                    break
                total -= sum((m.get("files") or {}).values())
                self.delete(m["id"])

    # ---------- Telegram ----------

    def _tg(self, method, fields, files=None, token=None, timeout=60):
        tok = token or self.config()["telegram"]["token"]
        url = "https://api.telegram.org/bot%s/%s" % (tok, method)
        if files:
            body, ctype = multipart(fields, files)
        else:
            body, ctype = urllib.parse.urlencode(fields).encode(), "application/x-www-form-urlencoded"
        req = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": ctype})
        try:
            with self.opener(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read().decode("utf-8", "replace")).get("description")
            except Exception:
                msg = str(e)
            raise CamError("Telegram: %s" % msg)
        except (urllib.error.URLError, OSError) as e:
            raise CamError("Telegram: sin conexión (%s)" % getattr(e, "reason", e))

    def _recipients(self, c=None):
        c = c or self.config()
        return [r.strip() for r in re.split(r"[,\s;]+", c["telegram"]["recipients"] or "") if r.strip()]

    def _tg_text(self, text):
        c = self.config()
        if not c["telegram"]["enabled"]:
            return
        for chat in self._recipients(c):
            try:
                self._tg("sendMessage", {"chat_id": chat, "text": text, "disable_web_page_preview": "true"})
            except CamError as e:
                log.warning("%s", e)

    def _route(self, kind, channel):
        try:
            from .alerts import routes
            return routes(self.b.settings).get(kind, {}).get(channel, False)
        except Exception:  # noqa
            return True

    def _tg_videos(self, c):
        return c["telegram"]["enabled"] and self._route("videos", "telegram")

    def _caption(self, m):
        when = time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(m["ts"]))
        icon = "🚨" if m["kind"] == "sentry" else "🎥"
        cap = "%s %s · %s\n%s\n%s" % (icon, self._car(), "Centinela" if m["kind"] == "sentry" else "Dashcam",
                                       m["reason_text"], when)
        if m.get("city"):
            cap += " · " + m["city"]
        host = getattr(self.b, "public", "") or self.b.hostname
        if host:
            cap += "\nhttps://%s/log/screen#camaras" % host
        return cap

    def test_telegram(self, token=None, recipients=None):
        c = self.config()
        token = token if token and "•" not in token else c["telegram"]["token"]
        rec = [r.strip() for r in re.split(r"[,\s;]+", recipients if recipients is not None else c["telegram"]["recipients"]) if r.strip()]
        if not token or not rec:
            raise CamError("Escribe el token del bot y al menos un destinatario.")
        me = self._tg("getMe", {}, token=token).get("result") or {}
        for chat in rec:
            self._tg("sendMessage", {"chat_id": chat, "text": "✅ SentryEye: Telegram funciona (%s)." % self._car()},
                     token=token)
        return "Mensaje de prueba enviado por @%s a %d destinatario%s." % (me.get("username", "bot"), len(rec),
                                                                          "" if len(rec) == 1 else "s")

    # ---------- Dropbox ----------

    def dropbox_auth_url(self, key=None):
        key = key or self.config()["dropbox"]["app_key"]
        if not key:
            raise CamError("Escribe primero la clave de la app (App key) de Dropbox.")
        return ("https://www.dropbox.com/oauth2/authorize?client_id=%s&response_type=code&token_access_type=offline"
                % urllib.parse.quote(key))

    def _dbx_post(self, url, data):
        req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), method="POST",
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        try:
            with self.opener(req, timeout=30) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            raise CamError("Dropbox: %s" % e.read().decode("utf-8", "replace")[:200])
        except (urllib.error.URLError, OSError) as e:
            raise CamError("Dropbox: sin conexión (%s)" % getattr(e, "reason", e))

    def dropbox_connect(self, key, secret, code):
        cur = self.config()["dropbox"]
        key = (key or cur["app_key"]).strip()
        secret = secret if secret and "•" not in secret else cur["app_secret"]
        if not (key and secret and code):
            raise CamError("Faltan la clave de la app, el secreto o el código de autorización.")
        j = self._dbx_post("https://api.dropboxapi.com/oauth2/token", {
            "code": code.strip(), "grant_type": "authorization_code", "client_id": key, "client_secret": secret})
        if not j.get("refresh_token"):
            raise CamError("Dropbox no devolvió el permiso permanente. Genera un código nuevo e inténtalo otra vez.")
        c = self.config()
        c["dropbox"].update(app_key=key, app_secret=secret, refresh_token=j["refresh_token"], enabled=True)
        self.b.settings.update(box_config=c)
        self._dbx = {"token": j.get("access_token"), "exp": self.clock() + int(j.get("expires_in") or 3600) - 60}
        return "Dropbox conectado."

    def _dbx_token(self):
        if self._dbx["token"] and self.clock() < self._dbx["exp"]:
            return self._dbx["token"]
        c = self.config()["dropbox"]
        j = self._dbx_post("https://api.dropboxapi.com/oauth2/token", {
            "grant_type": "refresh_token", "refresh_token": c["refresh_token"], "client_id": c["app_key"],
            "client_secret": c["app_secret"]})
        self._dbx = {"token": j["access_token"], "exp": self.clock() + int(j.get("expires_in") or 3600) - 60}
        return self._dbx["token"]

    def _dbx_upload(self, path, data):
        req = urllib.request.Request("https://content.dropboxapi.com/2/files/upload", data=data, method="POST", headers={
            "Authorization": "Bearer " + self._dbx_token(), "Content-Type": "application/octet-stream",
            "Dropbox-API-Arg": json.dumps({"path": path, "mode": "add", "autorename": True, "mute": True})})
        try:
            with self.opener(req, timeout=300) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            raise CamError("Dropbox: %s" % e.read().decode("utf-8", "replace")[:200])
        except (urllib.error.URLError, OSError) as e:
            raise CamError("Dropbox: sin conexión (%s)" % getattr(e, "reason", e))

    def test_dropbox(self):
        c = self.config()["dropbox"]
        if not c["refresh_token"]:
            raise CamError("Conecta antes la cuenta de Dropbox.")
        self._dbx_upload("%s/prueba-centryeye.txt" % c["folder"].rstrip("/"),
                         ("Prueba de SentryEye %s" % time.strftime("%d/%m/%Y %H:%M")).encode())
        return "Archivo de prueba subido a %s en tu Dropbox." % c["folder"]

    # ---------- envíos en segundo plano ----------

    def _worker(self):
        while True:
            job = self.q.get()
            try:
                self._run(job)
            except Exception as e:  # noqa
                log.warning("Cámaras: %s", e)

    def _mark(self, eid, dest, val):
        with self._lock:
            m = self.index.get(eid)
            if m:
                m.setdefault("dest", {})[dest] = val
                self._save_meta(m)

    def _run(self, job):
        kind, eid = job[0], job[1]
        with self._lock:
            m = self.index.get(eid)
        if not m:
            return
        c = self.config()
        if kind == "tg_early":
            for chat in self._recipients(c):
                self._tg("sendMessage", {"chat_id": chat, "text": self._caption(m)})
                if m.get("lat") is not None and m.get("lon") is not None:
                    self._tg("sendLocation", {"chat_id": chat, "latitude": m["lat"], "longitude": m["lon"]})
            return
        if kind == "tg_video":
            if m.get("tg_done") or not (self._tg_videos(c) and c["general"]["notify"]["early_video"]):
                return
            self._tg_video(m, job[2], c, "Aviso rápido · " + m["reason_text"])
            return
        if kind == "fanout":
            errors = []
            if m.get("tg_done"):
                self._mark(eid, "telegram", "ok (desde la Box Car)")
            elif self._tg_videos(c) and c["general"]["notify"]["full_video"]:
                name = "mosaic.mp4" if "mosaic.mp4" in m["files"] else next(iter(sorted(m["files"])), None)
                if name and name.endswith(".mp4"):
                    try:
                        self._tg_video(m, name, c, self._caption(m))
                        self._mark(eid, "telegram", "ok")
                    except CamError as e:
                        self._mark(eid, "telegram", str(e))
                        errors.append("Telegram: %s" % e)
            wa = getattr(self.b, "whatsapp", None)
            if wa and self._route("videos", "whatsapp"):
                name = "mosaic.mp4" if "mosaic.mp4" in m["files"] else next((f for f in sorted(m["files"]) if f.endswith(".mp4")), None)
                if name:
                    try:
                        self._mark(eid, "whatsapp", wa.send_clip(m, os.path.join(self._dir(eid), name), self._caption(m)))
                    except Exception as e:  # noqa
                        self._mark(eid, "whatsapp", str(e))
            if c["dropbox"]["enabled"] and c["dropbox"]["refresh_token"]:
                try:
                    base = "%s/%s/%s" % (c["dropbox"]["folder"].rstrip("/"), eid.split("-", 1)[1][:10], eid)
                    for name in sorted(m["files"]):
                        with open(os.path.join(self._dir(eid), name), "rb") as f:
                            self._dbx_upload("%s/%s" % (base, name), f.read())
                    self._mark(eid, "dropbox", "ok")
                except (CamError, OSError) as e:
                    self._mark(eid, "dropbox", str(e))
                    errors.append("Dropbox: %s" % e)
            self._mark(eid, "nas", "ok" if c["nas"]["enabled"] else "solo 2 días")
            with self._lock:
                m = self.index.get(eid) or m
            size = sum((m.get("files") or {}).values())
            dest = ", ".join("%s %s" % (k.capitalize() if k != "nas" else "NAS", v) for k, v in (m.get("dest") or {}).items())
            self._app_event("UPLOAD_DONE", "Grabación subida", "%s · %.1f MB · %s" % (m.get("reason_text") or "",
                                                                                       size / 1e6, dest), eid, 0)
            if errors:
                self._app_event("SEND_ERROR", "Error al reenviar una grabación", "; ".join(errors)[:300], eid, 1)

    def _tg_video(self, m, name, c, caption):
        p = os.path.join(self._dir(m["id"]), name)
        size = os.path.getsize(p)
        for chat in self._recipients(c):
            if size > TG_MAX:
                self._tg("sendMessage", {"chat_id": chat, "text": caption + "\n(vídeo demasiado grande para Telegram)"})
                continue
            with open(p, "rb") as f:
                data = f.read()
            self._tg("sendVideo", {"chat_id": chat, "caption": caption[:1000], "supports_streaming": "true"},
                     {"video": (name, data, "video/mp4")}, timeout=300)
