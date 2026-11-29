#!/usr/bin/env python3
"""Raspberry Pi Box Car SentryEye: la Raspberry Pi que hace de memoria USB del Tesla (como TeslaBox).

- El coche graba la dashcam y el Centinela en la memoria USB que simula la Pi (/backingfiles/cam_disk.bin).
- Cada ~15 s la Pi mira (solo lectura) si hay eventos nuevos en TeslaCam/SentryClips y TeslaCam/SavedClips.
- Por cada evento: aviso inmediato al servidor SentryEye (la app y Telegram avisan al momento), un vídeo corto
  de aviso, los vídeos de cada cámara y un mosaico, comprimidos con ffmpeg.
- Lo sube una sola vez (4G/5G) al servidor, en trozos que se reanudan si se corta la conexión. El servidor
  lo guarda en la NAS y lo reenvía a Telegram y Dropbox.
- Si el servidor no responde, avisa directamente por Telegram (si está activado) y lo sube más tarde.
- La configuración se hace en la app: Cámaras -> Configuración. La Box Car la descarga cada minuto.
"""
import collections
import glob
import json
import logging
import os
import re
import shutil
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

VERSION = "1.0"
ERRORS = collections.deque(maxlen=20)   # últimos errores: van en el latido y el servidor avisa (Alertas -> Errores)


class _ErrorLog(logging.Handler):
    def emit(self, rec):
        msg = rec.getMessage()
        if rec.levelno >= logging.WARNING and not msg.startswith("Servidor no disponible"):
            ERRORS.append({"ts": rec.created, "msg": msg[:300]})
CONF = os.environ.get("SENTRYEYE_BOX_CONF", "/etc/sentryeye-box/config.json")
PIN_FILE = os.path.join(os.path.dirname(CONF), "server.pem")   # certificado del servidor fijado en el primer uso


def server_context():
    """TLS hacia el servidor: certificados públicos (Let's Encrypt) y, si el servidor usa el suyo propio
    (autofirmado), el certificado que se fijó al configurar la Box Car."""
    ctx = ssl.create_default_context()
    if os.path.exists(PIN_FILE):
        try:
            ctx.load_verify_locations(PIN_FILE)
            ctx.verify_flags |= getattr(ssl, "VERIFY_X509_PARTIAL_CHAIN", 0)
        except (OSError, ssl.SSLError) as e:
            logging.getLogger("sentryeye-box").warning("Certificado fijado no válido: %s", e)
    return ctx
ANGLES = ("front", "back", "left_repeater", "right_repeater", "left_pillar", "right_pillar")
# índice de cámara de event.json (el que disparó el aviso) -> cámara
CAMERA_INDEX = {"0": "front", "1": "front", "2": "front", "3": "left_pillar", "4": "right_pillar",
                "5": "left_repeater", "6": "right_repeater", "7": "back"}
QUALITY = {"alta": (960, 23), "media": (640, 27), "baja": (480, 31)}
SEG_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})-([a-z_]+)\.mp4$")
EVENT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}$")
CHUNK = 900 * 1024            # trozos < 1 MB: pasan por el proxy inverso de DSM (nginx) sin tocar nada
DEFAULT_CFG = {"car_name": "Tesla", "log_level": "info",
               "notify": {"low_storage": True, "early_warning": True, "early_video": True, "full_video": True},
               "dashcam": {"enabled": True, "quality": "media", "duration": 45},
               "sentry": {"enabled": True, "cinematic": True, "quality": "media", "duration": 30, "ignore_angles": []},
               "stream": {"enabled": False, "copy": False, "quality": "baja", "angles": ["front"]},
               "fallback_telegram": None}

log = logging.getLogger("sentryeye-box")


def run(cmd, timeout=900):
    log.debug("$ %s", " ".join(cmd))
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if p.returncode != 0:
        raise RuntimeError("%s: %s" % (cmd[0], p.stderr.decode("utf-8", "replace")[-400:]))
    return p.stdout.decode("utf-8", "replace")


def seg_time(name):
    return time.mktime(time.strptime(name, "%Y-%m-%d_%H-%M-%S"))


def load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.replace(tmp, path)


class Box:
    def __init__(self, conf):
        self.c = conf
        self.server = conf["server"].rstrip("/")
        self.ctx = server_context()
        self.token = conf["token"]
        self.image = conf.get("image", "/backingfiles/cam_disk.bin")
        self.offset = int(conf.get("offset", 1048576))
        self.mnt = conf.get("mnt", "/mnt/teslacam")
        self.work = conf.get("work", "/var/lib/sentryeye-box")
        self.max_work_gb = float(conf.get("max_work_gb", 8))
        for d in (self.mnt, self.work, os.path.join(self.work, "out")):
            os.makedirs(d, exist_ok=True)
        self.state_path = os.path.join(self.work, "state.json")
        self.state = load_json(self.state_path, {"done": [], "seen": {}, "stream": {}})
        self.server_cfg = load_json(os.path.join(self.work, "config-cache.json"), DEFAULT_CFG)
        self.cfg = self.merged(self.server_cfg)
        self.usb = {}
        self.server_fail_since = None
        self.wake = threading.Event()
        self._lock = threading.Lock()

    # ---------- servidor ----------

    def req(self, method, path, body=None, ctype="application/json", timeout=60):
        data = json.dumps(body).encode() if isinstance(body, (dict, list)) else body
        r = urllib.request.Request(self.server + path, data=data, method=method, headers={
            "Authorization": "Bearer " + self.token, "Content-Type": ctype,
            "User-Agent": "SentryEye-Box/" + VERSION})
        with urllib.request.urlopen(r, timeout=timeout, context=self.ctx) as resp:
            raw = resp.read()
            return json.loads(raw.decode()) if raw[:1] in (b"{", b"[") else raw

    def ok(self):
        self.server_fail_since = None

    def failed(self, e):
        if self.server_fail_since is None:
            self.server_fail_since = time.time()
        log.warning("Servidor no disponible: %s", e)

    def local(self):
        """Ajustes de la propia caja (página http://192.168.50.1 o «sudo sentryeye»)."""
        return load_json(CONF, {}) or {}

    def merged(self, server_cfg):
        """Configuración del servidor (Cámaras → Configuración) con lo que se cambie en la Box Car por encima."""
        cfg = json.loads(json.dumps(server_cfg or DEFAULT_CFG))
        loc = self.local()
        for sec, vals in (loc.get("videos") or {}).items():
            if isinstance(vals, dict):
                cfg.setdefault(sec, {}).update({k: v for k, v in vals.items() if v not in (None, "")})
        tg = loc.get("telegram") or {}
        if tg.get("token") and tg.get("chat"):
            cfg["fallback_telegram"] = {"token": tg["token"], "recipients": tg["chat"]}
        if loc.get("car_name"):
            cfg["car_name"] = loc["car_name"]
        return cfg

    def via_ok(self):
        """«Enviar solo por wifi»: espera a que la salida a internet sea una wifi (no el 4G)."""
        if (self.local().get("upload_via") or "any") != "wifi":
            return True
        try:
            out = run(["ip", "route", "show", "default"], timeout=5).split()
            return "dev" in out and out[out.index("dev") + 1].startswith("wl")
        except Exception:  # noqa
            return False

    def sync_config(self):
        try:
            cfg = self.req("POST", "/api/v1/box/heartbeat", self.status())["config"]
            self.ok()
        except Exception as e:  # noqa
            self.failed(e)
            self.cfg = self.merged(self.server_cfg)
            return
        merged = self.merged(cfg)
        if cfg != self.server_cfg or merged != self.cfg:
            self.server_cfg = cfg
            self.cfg = merged
            save_json(os.path.join(self.work, "config-cache.json"), cfg)
            logging.getLogger().setLevel(logging.DEBUG if cfg.get("log_level") == "debug" else logging.INFO)
            log.info("Configuración actualizada")
        if cfg.get("version") and cfg["version"] != VERSION and self.c.get("auto_update", True):
            self.update()

    def update(self):
        """Actualizar: descarga la versión que tiene el servidor y se reinicia (systemd la vuelve a arrancar)."""
        import io
        import zipfile
        try:
            data = self.req("GET", "/api/v1/box/package", timeout=120)
            here = os.path.dirname(os.path.abspath(__file__))
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                z.extractall(here)
            log.info("Actualizada a %s; reiniciando", self.cfg.get("version"))
            os._exit(0)
        except Exception as e:  # noqa
            log.warning("No se pudo actualizar: %s", e)

    def status(self):
        st = {"version": VERSION, "hostname": os.uname().nodename, "queue": len(self.pending())}
        try:
            v = os.statvfs(self.work)
            st["disk_free"], st["disk_total"] = v.f_bavail * v.f_frsize, v.f_blocks * v.f_frsize
        except OSError:
            pass
        st.update({k: v for k, v in self.usb.items() if k in ("usb_free", "usb_total")})
        try:
            with open("/sys/class/thermal/thermal_zone0/temp") as f:
                st["temp"] = int(f.read().strip()) / 1000.0
        except (OSError, ValueError):
            pass
        try:
            with open("/proc/uptime") as f:
                st["uptime"] = float(f.read().split()[0])
        except (OSError, ValueError):
            pass
        try:
            st["car_connected"] = any(open(p).read().strip() == "configured" for p in glob.glob("/sys/class/udc/*/state"))
        except OSError:
            pass
        try:
            out = run(["ip", "route", "show", "default"], timeout=5).split()
            st["net"] = out[out.index("dev") + 1] if "dev" in out else ""
        except Exception:  # noqa
            pass
        st["last_event"] = self.state.get("last_event")
        st["errors"] = list(ERRORS)[-10:]
        return st

    # ---------- memoria USB del coche (solo lectura) ----------

    def mount(self):
        subprocess.run(["sync"])
        try:
            with open("/proc/sys/vm/drop_caches", "w") as f:
                f.write("3")
        except OSError:
            pass
        run(["mount", "-o", "ro,noatime,offset=%d" % self.offset, self.image, self.mnt], timeout=30)

    def umount(self):
        subprocess.run(["umount", self.mnt], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def scan(self):
        """Busca eventos nuevos y ya terminados de escribir (sin cambios entre dos pasadas)."""
        found = []
        for kind, sub in (("sentry", "SentryClips"), ("dashcam", "SavedClips")):
            for d in sorted(glob.glob(os.path.join(self.mnt, "TeslaCam", sub, "*"))):
                name = os.path.basename(d)
                eid = "%s-%s" % (kind, name)
                if not EVENT_RE.match(name) or eid in self.state["done"]:
                    continue
                try:
                    sig = sorted((f, os.path.getsize(os.path.join(d, f))) for f in os.listdir(d))
                except OSError:
                    continue
                key = json.dumps(sig)
                if self.state["seen"].get(eid) == key and any(f.endswith(".mp4") for f, _ in sig):
                    found.append((kind, eid, d))
                else:
                    self.state["seen"][eid] = key
        return found

    def cycle(self):
        try:
            self.mount()
        except Exception as e:  # noqa
            log.debug("No se pudo montar la memoria del coche: %s", e)
            return
        try:
            v = os.statvfs(self.mnt)
            self.usb = {"usb_free": v.f_bavail * v.f_frsize, "usb_total": v.f_blocks * v.f_frsize}
            for kind, eid, d in self.scan():
                if not self.cfg.get(kind, {}).get("enabled", True):
                    self.mark_done(eid)
                    continue
                try:
                    self.process(kind, eid, d)
                except Exception as e:  # noqa
                    log.exception("Error con %s: %s", eid, e)
                self.mark_done(eid)
            if self.cfg.get("stream", {}).get("enabled"):
                self.stream()
        finally:
            self.umount()
            save_json(self.state_path, self.state)
            try:   # estado para la página de configuración de la Box Car
                save_json(os.path.join(self.work, "status.json"), dict(self.status(), ts=time.time()))
            except Exception:  # noqa
                pass

    def mark_done(self, eid):
        self.state["done"].append(eid)
        self.state["done"] = self.state["done"][-2000:]
        self.state["seen"].pop(eid, None)
        self.state["last_event"] = eid

    # ---------- vídeos ----------

    def segments(self, d):
        segs = {}
        for f in os.listdir(d):
            m = SEG_RE.match(f)
            if m and m.group(2) in ANGLES:
                segs.setdefault(m.group(2), []).append((seg_time(m.group(1)), os.path.join(d, f)))
        for a in segs:
            segs[a].sort()
        return segs

    def cut(self, files, ws, dur, width, crf, out, tmp):
        """Recorta [ws, ws+dur] de los trozos de 1 minuto de una cámara y lo comprime."""
        use = [(t, p) for t, p in files if t <= ws + dur and t + 62 >= ws] or files[-1:]
        lst = os.path.join(tmp, uuid.uuid4().hex + ".txt")
        with open(lst, "w") as f:
            for _, p in use:
                f.write("file '%s'\n" % p.replace("'", "'\\''"))
        off = max(0.0, ws - use[0][0])
        run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst,
             "-ss", "%.2f" % off, "-t", "%.2f" % dur, "-an", "-vf", "scale=%d:-2" % width, "-r", "24",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-pix_fmt", "yuv420p",
             "-movflags", "+faststart", out])
        os.remove(lst)

    def mosaic(self, files, out, width, crf, dur, main=None):
        """Mosaico de todas las cámaras. En modo cinematográfico, la cámara que disparó el aviso va en grande."""
        names = [a for a in ("left_pillar", "front", "right_pillar", "left_repeater", "back", "right_repeater")
                 if a in files]
        if not names:
            return
        if main and main in files:
            width = width // 2 * 2
            others = [a for a in names if a != main][:5]
            mh = (width * 3 // 4) // 2 * 2
            inputs = ["-i", files[main]]
            filt = ["[0:v]scale=%d:%d:force_original_aspect_ratio=decrease,pad=%d:%d:(ow-iw)/2:(oh-ih)/2[m]"
                    % (width, mh, width, mh)]
            if others:
                tw = (width // len(others)) // 2 * 2
                th = (tw * 3 // 4) // 2 * 2
                for i, a in enumerate(others, 1):
                    inputs += ["-i", files[a]]
                    filt.append("[%d:v]scale=%d:%d:force_original_aspect_ratio=decrease,pad=%d:%d:(ow-iw)/2:(oh-ih)/2[s%d]"
                                % (i, tw, th, tw, th, i))
                row = "".join("[s%d]" % i for i in range(1, len(others) + 1))
                filt.append((row + "hstack=inputs=%d," % len(others) if len(others) > 1 else "[s1]") +
                            "pad=%d:%d:(ow-iw)/2:0[row]" % (width, th))
                filt.append("[m][row]vstack=inputs=2[v]")
            else:
                filt.append("[m]copy[v]")
        else:
            n = len(names)
            cols = 1 if n == 1 else 2 if n <= 4 else 3
            rows = (n + cols - 1) // cols
            tw = (width // cols) // 2 * 2
            th = (tw * 3 // 4) // 2 * 2
            inputs, filt = [], []
            for i, a in enumerate(names):
                inputs += ["-i", files[a]]
                filt.append("[%d:v]scale=%d:%d:force_original_aspect_ratio=decrease,pad=%d:%d:(ow-iw)/2:(oh-ih)/2[t%d]"
                            % (i, tw, th, tw, th, i))
            pads = cols * rows - n
            for j in range(pads):
                inputs += ["-f", "lavfi", "-i", "color=black:s=%dx%d:d=%.1f:r=24" % (tw, th, dur)]
                filt.append("[%d:v]copy[t%d]" % (n + j, n + j))
            layout = "|".join("%d_%d" % ((k % cols) * tw, (k // cols) * th) for k in range(cols * rows))
            if cols * rows == 1:
                filt.append("[t0]copy[v]")
            else:
                filt.append("".join("[t%d]" % k for k in range(cols * rows)) + "xstack=inputs=%d:layout=%s[v]"
                            % (cols * rows, layout))
        run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"] + inputs +
            ["-filter_complex", ";".join(filt), "-map", "[v]", "-t", "%.2f" % dur, "-c:v", "libx264",
             "-preset", "veryfast", "-crf", str(crf), "-pix_fmt", "yuv420p", "-movflags", "+faststart", out])

    def process(self, kind, eid, d):
        conf = self.cfg.get(kind) or DEFAULT_CFG[kind]
        ev = load_json(os.path.join(d, "event.json"), {})
        try:
            ts = time.mktime(time.strptime(ev["timestamp"][:19], "%Y-%m-%dT%H:%M:%S"))
        except (KeyError, ValueError):
            ts = seg_time(eid.split("-", 1)[1])
        segs = self.segments(d)
        ignore = set(conf.get("ignore_angles") or []) if kind == "sentry" else set()
        angles = [a for a in ANGLES if a in segs and a not in ignore]
        if not angles:
            return
        dur = float(conf.get("duration") or 30)
        ws = ts - (dur - 10) if kind == "sentry" else ts - dur
        last_end = max(segs[a][-1][0] for a in angles) + 60
        ws = max(min(ws, last_end - dur), min(segs[a][0][0] for a in angles))
        main = CAMERA_INDEX.get(str(ev.get("camera", "")), "front")
        main = main if main in angles else angles[0]
        width, crf = QUALITY.get(conf.get("quality"), QUALITY["media"])
        out = os.path.join(self.work, "out", eid)
        os.makedirs(out, exist_ok=True)
        meta = {"id": eid, "ts": ts, "reason": ev.get("reason") or "", "city": ev.get("city") or "",
                "lat": _num(ev.get("est_lat")), "lon": _num(ev.get("est_lon")), "camera": main, "angles": angles,
                "files": [], "posted": False, "telegram_sent": False}
        save_json(os.path.join(out, "meta.json"), meta)
        self.wake.set()                       # aviso inmediato (la app y Telegram) mientras se preparan los vídeos
        tmp = os.path.join(self.work, "tmp")
        os.makedirs(tmp, exist_ok=True)
        notify = self.cfg.get("notify") or {}
        if notify.get("early_video", True):
            self.cut(segs[main], max(ws, ts - 8), 12, 480, 30, os.path.join(out, "early.mp4"), tmp)
            self.add_file(out, "early.mp4")
        files = {}
        for a in angles:
            p = os.path.join(out, a + ".mp4")
            self.cut(segs[a], ws, dur, width, crf, p, tmp)
            files[a] = p
            self.add_file(out, a + ".mp4")
        self.mosaic(files, os.path.join(out, "mosaic.mp4"), min(1280, width * 2), crf + 1, dur,
                    main if (kind == "sentry" and conf.get("cinematic")) else None)
        self.add_file(out, "mosaic.mp4")
        run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", "%.1f" % max(0, min(dur - 1, ts - ws)),
             "-i", os.path.join(out, "mosaic.mp4"), "-frames:v", "1", "-vf", "scale=480:-2", os.path.join(out, "thumb.jpg")])
        self.add_file(out, "thumb.jpg")
        m = load_json(os.path.join(out, "meta.json"), meta)
        m["complete"] = True
        save_json(os.path.join(out, "meta.json"), m)
        self.wake.set()
        log.info("Evento preparado: %s (%d cámaras)", eid, len(angles))

    def add_file(self, out, name):
        with self._lock:
            m = load_json(os.path.join(out, "meta.json"), {})
            if name not in m.get("files", []):
                m.setdefault("files", []).append(name)
            save_json(os.path.join(out, "meta.json"), m)
        self.wake.set()

    # ---------- directo ----------

    def stream(self):
        conf = self.cfg.get("stream") or {}
        d = os.path.join(self.mnt, "TeslaCam", "RecentClips")
        if not os.path.isdir(d):
            return
        width, crf = QUALITY.get(conf.get("quality"), QUALITY["baja"])
        segs = self.segments(d)
        tmp = os.path.join(self.work, "tmp")
        os.makedirs(tmp, exist_ok=True)
        for a in conf.get("angles") or ["front"]:
            if a not in segs or len(segs[a]) < 2:
                continue
            t, p = segs[a][-2]                       # el último trozo ya cerrado
            if self.state["stream"].get(a) == t or time.time() - t > 300:
                continue
            out = os.path.join(tmp, "live-%s.mp4" % a)
            try:
                self.cut([(t, p)], t, 60, width, crf, out, tmp)
                self.upload(out, "/api/v1/box/stream/%s.mp4" % a, None)
                self.state["stream"][a] = t
            except Exception as e:  # noqa
                log.debug("Directo %s: %s", a, e)

    # ---------- subida ----------

    def pending(self):
        return sorted(glob.glob(os.path.join(self.work, "out", "*", "meta.json")))

    def upload(self, path, url, size_url):
        total = os.path.getsize(path)
        have = 0
        if size_url:
            have = int(self.req("GET", size_url).get("have") or 0)
        with open(path, "rb") as f:
            while have < total:
                f.seek(have)
                chunk = f.read(CHUNK)
                r = self.req("PUT", "%s?off=%d&total=%d" % (url, have, total), chunk, "application/octet-stream",
                             timeout=300)
                have = int(r.get("have") or (have + len(chunk)))

    def deliver(self):
        always_tg = (self.local().get("telegram") or {}).get("mode") == "always"
        via_ok = self.via_ok()
        for mp in self.pending():
            out = os.path.dirname(mp)
            m = load_json(mp, None)
            if not m:
                continue
            if always_tg and not m.get("telegram_sent"):
                self.fallback(mp, m, force=True)       # Telegram directo desde la Box Car, además del servidor
            if not via_ok:
                continue                               # «solo por wifi»: se envía al servidor al llegar a una wifi
            try:
                if not m.get("posted"):
                    self.req("POST", "/api/v1/box/event", {k: m.get(k) for k in (
                        "id", "ts", "reason", "city", "lat", "lon", "camera", "angles", "telegram_sent")})
                    m["posted"] = True
                    save_json(mp, m)
                for name in list(m.get("files") or []):
                    if name in (m.get("sent") or []):
                        continue
                    self.upload(os.path.join(out, name), "/api/v1/box/event/%s/%s" % (m["id"], name),
                                "/api/v1/box/event/%s/%s/size" % (m["id"], name))
                    m.setdefault("sent", []).append(name)
                    save_json(mp, m)
                if m.get("complete"):
                    self.req("POST", "/api/v1/box/event/%s/done" % m["id"], {})
                    shutil.rmtree(out, ignore_errors=True)
                    log.info("Evento entregado: %s", m["id"])
                self.ok()
            except Exception as e:  # noqa
                self.failed(e)
                self.fallback(mp, m)
                return

    def fallback(self, mp, m, force=False):
        """Sin servidor más de 2 minutos: Telegram directo (si está activado). Se subirá al servidor más tarde.
        force: modo «siempre» de la Box Car (avisa por Telegram aunque el servidor funcione)."""
        tg = self.cfg.get("fallback_telegram")
        if not tg or m.get("telegram_sent"):
            return
        if not force and (not self.server_fail_since or time.time() - self.server_fail_since < 120):
            return
        name = "mosaic.mp4" if "mosaic.mp4" in (m.get("files") or []) else ("early.mp4" if "early.mp4" in (m.get("files") or []) else None)
        if (name or "msg") in (m.get("tg_sent") or []):
            return                                   # ese vídeo ya se mandó: se espera al siguiente (mosaico)
        cap = "%s %s · %s\n%s" % ("🚨" if m["id"].startswith("sentry") else "🎥", self.cfg.get("car_name") or "Tesla",
                                  "Centinela" if m["id"].startswith("sentry") else "Dashcam",
                                  time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(m["ts"])))
        try:
            for chat in [c.strip() for c in re.split(r"[,\s;]+", tg.get("recipients") or "") if c.strip()]:
                if name:
                    tg_video(tg["token"], chat, os.path.join(os.path.dirname(mp), name), cap + ("" if force else " (sin servidor)"))
                else:
                    tg_call(tg["token"], "sendMessage", {"chat_id": chat, "text": cap + ("" if force else " (sin servidor)")})
                if m.get("lat") is not None:
                    tg_call(tg["token"], "sendLocation", {"chat_id": chat, "latitude": m["lat"], "longitude": m["lon"]})
            m.setdefault("tg_sent", []).append(name or "msg")
            if name == "mosaic.mp4" or m.get("complete"):
                m["telegram_sent"] = True
            save_json(mp, m)
        except Exception as e:  # noqa
            log.warning("Telegram directo: %s", e)

    def trim_work(self):
        items = sorted(self.pending(), key=os.path.getmtime)
        total = sum(os.path.getsize(f) for d in items for f in glob.glob(os.path.join(os.path.dirname(d), "*")))
        while items and total > self.max_work_gb * 1e9:
            d = os.path.dirname(items.pop(0))
            total -= sum(os.path.getsize(f) for f in glob.glob(os.path.join(d, "*")))
            shutil.rmtree(d, ignore_errors=True)
            log.warning("Sin espacio: borrado %s sin entregar", os.path.basename(d))

    # ---------- bucle ----------

    def uploader(self):
        while True:
            self.wake.wait(30)
            self.wake.clear()
            try:
                self.deliver()
                self.trim_work()
            except Exception as e:  # noqa
                log.warning("Subida: %s", e)

    def main(self):
        log.info("Raspberry Pi Box Car SentryEye %s · servidor %s", VERSION, self.server)
        threading.Thread(target=self.uploader, daemon=True).start()
        last_sync = 0
        while True:
            if time.time() - last_sync > 60:
                self.sync_config()
                last_sync = time.time()
            self.cycle()
            time.sleep(15)


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def tg_call(token, method, fields):
    r = urllib.request.Request("https://api.telegram.org/bot%s/%s" % (token, method),
                               data=urllib.parse.urlencode(fields).encode(), method="POST")
    with urllib.request.urlopen(r, timeout=60) as resp:
        return json.loads(resp.read().decode())


def tg_video(token, chat, path, caption):
    bnd = uuid.uuid4().hex
    with open(path, "rb") as f:
        data = f.read()
    parts = []
    for k, v in (("chat_id", chat), ("caption", caption), ("supports_streaming", "true")):
        parts.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (bnd, k, v)).encode())
    parts.append(("--%s\r\nContent-Disposition: form-data; name=\"video\"; filename=\"%s\"\r\nContent-Type: video/mp4\r\n\r\n"
                  % (bnd, os.path.basename(path))).encode())
    parts += [data, ("\r\n--%s--\r\n" % bnd).encode()]
    r = urllib.request.Request("https://api.telegram.org/bot%s/sendVideo" % token, data=b"".join(parts), method="POST",
                               headers={"Content-Type": "multipart/form-data; boundary=" + bnd})
    with urllib.request.urlopen(r, timeout=300) as resp:
        return json.loads(resp.read().decode())


if __name__ == "__main__":
    conf = load_json(CONF, None)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger().addHandler(_ErrorLog())
    # Sin servidor configurado: la Box Car sigue siendo la memoria USB del coche (el coche graba igual) y espera
    # a que la configures desde su wifi (http://192.168.50.1) o con «sudo sentryeye».
    warned = False
    while not conf or not conf.get("server") or not conf.get("token"):
        if not warned:
            log.warning("Sin servidor configurado: conéctate a la wifi de la Box Car y abre http://192.168.50.1 "
                        "(o ejecuta «sudo sentryeye»). Las grabaciones se guardan en la memoria USB mientras tanto.")
            warned = True
        time.sleep(20)
        conf = load_json(CONF, None)
    Box(conf).main()
