"""Lectura USB: vídeos de la carpeta TeslaCam de un disco USB conectado al Synology, sin descargarlos.

El contenedor ve el Synology en solo lectura en HOSTFS (docker-compose: «- /:/hostfs:ro»); los discos USB están en
/volumeUSB1/usbshare, /volumeUSB2/usbshare… Se buscan las carpetas TeslaCam (SavedClips, SentryClips, RecentClips) y se
enseñan en el visor de Cámaras. «Guardar en la NAS» las copia a la carpeta de las grabaciones (TeslaCam/…) sin
sobrescribir nada: si ya hay un archivo con el mismo nombre y distinto contenido, se guarda como «nombre_1.mp4», «_2»…
"""
import base64
import json
import logging
import os
import re
import shutil
import threading
import time

log = logging.getLogger("usb")

ANGLES = ("front", "back", "left_repeater", "right_repeater", "left_pillar", "right_pillar")
SEG_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})-(front|back|left_repeater|right_repeater|left_pillar|right_pillar)"
                    r"(?:_\d+)?\.mp4$")
DIR_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}")
USB_RE = re.compile(r"^volumeUSB\d+$")
KINDS = (("SentryClips", "sentry", "Centinela"), ("SavedClips", "saved", "Dashcam (guardado)"),
         ("RecentClips", "recent", "Grabación continua"))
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
COPY_EXT = (".mp4", ".json", ".png", ".jpg")


class UsbError(Exception):
    pass


def _ts(name):
    try:
        return time.mktime(time.strptime(name[:19], "%Y-%m-%d_%H-%M-%S"))
    except ValueError:
        return None


def _tok(rel):
    return base64.urlsafe_b64encode(rel.encode("utf-8")).decode().rstrip("=")


def _untok(t):
    try:
        return base64.urlsafe_b64decode((t or "") + "=" * (-len(t or "") % 4)).decode("utf-8")
    except Exception:  # noqa
        raise UsbError("Archivo no válido.")


def free_name(path):
    """«a.mp4» -> «a_1.mp4», «a_2.mp4»… (el primero libre)."""
    stem, ext = os.path.splitext(path)
    n = 1
    while os.path.exists("%s_%d%s" % (stem, n, ext)):
        n += 1
    return "%s_%d%s" % (stem, n, ext)


def variants(path):
    """El archivo y sus copias numeradas (nombre_1, nombre_2…)."""
    stem, ext = os.path.splitext(path)
    out, n = [path], 1
    while os.path.exists("%s_%d%s" % (stem, n, ext)):
        out.append("%s_%d%s" % (stem, n, ext))
        n += 1
    return out


def same(a, b):
    """Mismo vídeo: mismo tamaño y mismos primeros y últimos 64 KB."""
    try:
        n = os.path.getsize(a)
        if n != os.path.getsize(b):
            return False
        with open(a, "rb") as fa, open(b, "rb") as fb:
            if fa.read(65536) != fb.read(65536):
                return False
            if n > 131072:
                fa.seek(-65536, 2)
                fb.seek(-65536, 2)
                return fa.read() == fb.read()
            return True
    except OSError:
        return False


class UsbReader:
    def __init__(self, bridge, root=None, clock=time.time):
        self.b = bridge
        self.clock = clock
        self.root = root or os.environ.get("HOSTFS") or "/hostfs"
        self._cache = {}
        self._lock = threading.Lock()
        self.job = {"running": False}

    # ---------- discos ----------

    def available(self):
        return not getattr(self.b, "is_demo", False) and os.path.isdir(self.root)

    def _nas_teslacam(self):
        cams = getattr(self.b, "cameras", None)
        p = os.path.join(cams.root, "TeslaCam") if cams else None
        return p if p and os.path.isdir(p) else None

    def drives(self):
        out = []
        if self.available():
            for vol in sorted(n for n in os.listdir(self.root) if USB_RE.match(n)):
                vp = os.path.join(self.root, vol)
                try:
                    shares = sorted(os.listdir(vp))
                except OSError:
                    continue
                for sh in shares:
                    sp = os.path.join(vp, sh)
                    if sh.startswith((".", "@", "#")) or not os.path.isdir(sp):
                        continue
                    tc = self._find_teslacam(sp)
                    num = vol[len("volumeUSB"):]
                    out.append({"id": "usb:%s/%s" % (vol, sh), "label": "USB %s%s" % (num, "" if sh == "usbshare" else " · " + sh),
                                "path": "/%s/%s" % (vol, sh), "teslacam": bool(tc), "usb": True})
        if self._nas_teslacam():
            out.append({"id": "nas", "label": "Guardadas en la NAS", "path": "", "teslacam": True, "usb": False})
        return out

    @staticmethod
    def _find_teslacam(base):
        for cand in (base,) + tuple(os.path.join(base, d) for d in sorted(os.listdir(base))
                                    if os.path.isdir(os.path.join(base, d)) and not d.startswith((".", "@", "#"))):
            try:
                for n in os.listdir(cand):
                    if n.lower() == "teslacam" and os.path.isdir(os.path.join(cand, n)):
                        return os.path.join(cand, n)
            except OSError:
                continue
        return None

    def _teslacam(self, drive):
        if drive == "nas":
            p = self._nas_teslacam()
            if not p:
                raise UsbError("Aún no hay vídeos guardados desde un USB.")
            return p
        m = re.match(r"^usb:(volumeUSB\d+)/([^/]+)$", drive or "")
        if not m or not self.available() or m.group(2).startswith((".", "@", "#", "..")):
            raise UsbError("Disco no válido.")
        p = self._find_teslacam(os.path.join(self.root, m.group(1), m.group(2)))
        if not p:
            raise UsbError("No hay carpeta TeslaCam en ese disco.")
        return p

    # ---------- eventos ----------

    def events(self, drive):
        tc = self._teslacam(drive)
        with self._lock:
            c = self._cache.get(tc)
            if c and self.clock() - c[0] < 20:
                return c[1]
        evs = []
        for sub, kind, label in KINDS:
            d = os.path.join(tc, sub)
            if not os.path.isdir(d):
                continue
            loose = []
            for n in sorted(os.listdir(d)):
                p = os.path.join(d, n)
                if os.path.isdir(p) and DIR_RE.match(n):
                    if kind == "recent":
                        loose += [os.path.join(p, f) for f in sorted(os.listdir(p)) if SEG_RE.match(f)]
                    else:
                        ev = self._event_dir(drive, p, kind, label)
                        if ev:
                            evs.append(ev)
                elif SEG_RE.match(n):
                    loose.append(p)
            if loose:
                evs += self._sessions(drive, loose, kind, label)
        evs.sort(key=lambda e: -e["ts"])
        with self._lock:
            self._cache[tc] = (self.clock(), evs)
        return evs

    def _file_tok(self, drive, path):
        base = os.path.realpath(self.b.cameras.root) if drive == "nas" else os.path.realpath(self.root)
        return _tok(("nas:" if drive == "nas" else "usb:") + os.path.relpath(os.path.realpath(path), base))

    def _segments(self, drive, files):
        segs = {}
        for p in files:
            m = SEG_RE.match(os.path.basename(p))
            if not m:
                continue
            s = segs.setdefault(m.group(1), {"t": _ts(m.group(1)), "files": {}, "size": 0})
            if m.group(2) not in s["files"]:
                s["files"][m.group(2)] = self._file_tok(drive, p)
                try:
                    s["size"] += os.path.getsize(p)
                except OSError:
                    pass
        return [segs[k] for k in sorted(segs) if segs[k]["t"]]

    def _event_dir(self, drive, p, kind, label):
        files = [os.path.join(p, f) for f in sorted(os.listdir(p))]
        segs = self._segments(drive, files)
        if not segs:
            return None
        meta = {}
        try:
            with open(os.path.join(p, "event.json")) as f:
                meta = json.load(f)
        except (OSError, ValueError):
            pass
        ts = _ts(os.path.basename(p)) or segs[-1]["t"]
        reason = str(meta.get("reason") or "")
        thumb = os.path.join(p, "thumb.png")
        lat, lon = meta.get("est_lat"), meta.get("est_lon")
        try:
            lat, lon = (float(lat), float(lon)) if lat not in (None, "") and lon not in (None, "") else (None, None)
        except (TypeError, ValueError):
            lat, lon = None, None
        return {"id": _tok(drive + "|" + os.path.basename(p) + "|" + kind), "kind": kind, "kind_text": label, "ts": ts,
                "reason_text": REASONS.get(reason) or label, "city": str(meta.get("city") or ""), "lat": lat, "lon": lon,
                "thumb": self._file_tok(drive, thumb) if os.path.exists(thumb) else None, "segments": segs,
                "angles": [a for a in ANGLES if any(a in s["files"] for s in segs)], "size": sum(s["size"] for s in segs)}

    def _sessions(self, drive, files, kind, label):
        """RecentClips: trozos de 1 minuto -> una grabación por cada tramo seguido (huecos de más de 90 s la cortan)."""
        segs = self._segments(drive, files)
        out, cur = [], []
        for s in segs:
            if cur and s["t"] - cur[-1]["t"] > 90:
                out.append(cur)
                cur = []
            cur.append(s)
        if cur:
            out.append(cur)
        return [{"id": _tok(drive + "|recent|%d" % g[0]["t"]), "kind": kind, "kind_text": label, "ts": g[0]["t"],
                 "reason_text": "%s · %d min" % (label, len(g)), "city": "", "lat": None, "lon": None, "thumb": None,
                 "segments": g, "angles": [a for a in ANGLES if any(a in s["files"] for s in g)],
                 "size": sum(s["size"] for s in g)} for g in out]

    # ---------- servir un archivo ----------

    def path(self, tok):
        rel = _untok(tok)
        if rel.startswith("nas:"):
            base = os.path.realpath(self.b.cameras.root)
            full = os.path.realpath(os.path.join(base, rel[4:]))
            ok = full.startswith(os.path.join(base, "TeslaCam") + os.sep)
        elif rel.startswith("usb:") and self.available():
            base = os.path.realpath(self.root)
            full = os.path.realpath(os.path.join(base, rel[4:]))
            parts = os.path.relpath(full, base).split(os.sep)
            ok = full.startswith(base + os.sep) and bool(USB_RE.match(parts[0])) and \
                any(p.lower() == "teslacam" for p in parts)
        else:
            ok, full = False, ""
        if not ok or not full.lower().endswith((".mp4", ".png", ".jpg")) or not os.path.isfile(full):
            raise UsbError("Archivo no encontrado.")
        return full

    def restart_soon(self, delay=1.5):
        """Sale del proceso para que Docker reinicie el contenedor y vuelva a montar /hostfs con los USB de ahora."""
        def bye():
            time.sleep(delay)
            try:
                self.b.save_state()
            except Exception:  # noqa
                pass
            log.info("Reinicio para detectar discos USB")
            os._exit(0)
        threading.Thread(target=bye, daemon=True).start()

    # ---------- guardar en la NAS ----------

    def start_import(self, drive):
        if not str(drive or "").startswith("usb:"):
            raise UsbError("Elige un disco USB.")
        src = self._teslacam(drive)
        with self._lock:
            if self.job.get("running"):
                raise UsbError("Ya se están guardando vídeos; espera a que termine.")
            self.job = {"running": True, "drive": drive, "total": 0, "done": 0, "copied": 0, "skipped": 0, "renamed": 0,
                        "bytes": 0, "error": "", "started": self.clock()}
        threading.Thread(target=self._import, args=(src,), name="usb-import", daemon=True).start()
        return dict(self.job)

    def _import(self, src):
        job = self.job
        try:
            dst_root = os.path.join(self.b.cameras.root, "TeslaCam")
            todo = []
            for dp, dns, fns in os.walk(src):
                dns[:] = [d for d in dns if not d.startswith((".", "@", "#"))]
                for f in fns:
                    if f.lower().endswith(COPY_EXT) and not f.startswith("."):
                        todo.append(os.path.join(dp, f))
            job["total"] = len(todo)
            for p in sorted(todo):
                rel = os.path.relpath(p, src)
                dst = os.path.join(dst_root, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                size = os.path.getsize(p)
                if os.path.exists(dst):
                    if any(same(p, c) for c in variants(dst)):   # ese vídeo ya está guardado: no se duplica
                        job["skipped"] += 1
                        job["done"] += 1
                        continue
                    dst = free_name(dst)                  # mismo nombre, distinto vídeo: nombre_1.mp4…
                    job["renamed"] += 1
                tmp = dst + ".part"
                shutil.copyfile(p, tmp)
                os.replace(tmp, dst)
                job["copied"] += 1
                job["bytes"] += size
                job["done"] += 1
        except Exception as e:  # noqa
            log.exception("Guardar USB en la NAS")
            job["error"] = str(e)
        finally:
            job["running"] = False
            job["finished"] = self.clock()
            with self._lock:
                self._cache.clear()
            try:
                self.b.cameras._app_event(
                    "UPLOAD_DONE" if not job["error"] else "SEND_ERROR",
                    "Vídeos del USB guardados en la NAS" if not job["error"] else "Error al guardar los vídeos del USB",
                    ("%d copiados, %d ya estaban, %d renombrados (%.1f GB)" % (job["copied"], job["skipped"], job["renamed"],
                                                                                job["bytes"] / 1e9))
                    if not job["error"] else job["error"][:200], None, 0 if not job["error"] else 1)
            except Exception:  # noqa
                log.exception("aviso USB")
