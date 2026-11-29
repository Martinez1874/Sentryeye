"""Protección contra intentos de contraseña (SentryEye no tiene pantalla de Accesos).

- 3 intentos seguidos con usuario o contraseña incorrectos desde la misma IP -> esa IP queda bloqueada
  1 hora (no puede abrir nada del servidor); después se desbloquea sola.
- Las IP de la red local (192.168.x.x, 10.x.x.x, 172.16-31.x.x, 127.x) nunca se bloquean: así el
  administrador no puede quedarse fuera de su propio servidor desde casa.
"""
import ipaddress
import json
import os
import threading
import time

MAX_FAILS = 3
BLOCK_SECONDS = 3600        # el bloqueo dura 1 hora
FAIL_WINDOW = 24 * 3600     # los fallos de hace más de un día no cuentan
SESSION_GAP = 30 * 60       # 30 min sin actividad: la siguiente visita es una conexión nueva
MAX_ROWS = 300


def is_private(ip):
    try:
        a = ipaddress.ip_address((ip or "").split("%")[0])
        if a.version == 6 and a.ipv4_mapped:
            a = a.ipv4_mapped
        return a.is_private or a.is_loopback or a.is_link_local
    except ValueError:
        return False


class Access:
    def __init__(self, data_dir, clock=time.time):
        self.path = os.path.join(data_dir, "access.json")
        self.clock = clock
        self._lock = threading.RLock()
        self._dirty_at = 0
        self.d = {"blocked": {}, "fails": {}, "failed_log": [], "visits": []}
        try:
            with open(self.path) as f:
                got = json.load(f)
            for k in self.d:
                if isinstance(got.get(k), type(self.d[k])):
                    self.d[k] = got[k]
        except (OSError, ValueError):
            pass

    # ---------- guardar ----------

    def _save(self, force=True):
        now = self.clock()
        if not force and now - self._dirty_at < 30:
            return
        self._dirty_at = now
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w") as f:
                json.dump(self.d, f)
            os.replace(tmp, self.path)
        except OSError:
            pass

    # ---------- bloqueo ----------

    def is_blocked(self, ip):
        b = self.d["blocked"].get(ip) if ip else None
        if b and self.clock() - (b.get("ts") or 0) > BLOCK_SECONDS:
            self.unblock(ip)
            return False
        return bool(b)

    def blocked(self):
        with self._lock:
            return sorted(({"ip": ip, **v} for ip, v in self.d["blocked"].items()), key=lambda r: -r.get("ts", 0))

    def count_blocked(self):
        return len(self.d["blocked"])

    def fail(self, ip, user="", where="web"):
        """Usuario o contraseña incorrectos. Devuelve True si la IP acaba de quedar bloqueada."""
        now = self.clock()
        with self._lock:
            self.d["failed_log"].insert(0, {"ip": ip, "user": (user or "")[:40], "ts": now, "where": where})
            del self.d["failed_log"][MAX_ROWS:]
            arr = [t for t in self.d["fails"].get(ip, []) if now - t < FAIL_WINDOW] + [now]
            self.d["fails"][ip] = arr
            newly = False
            if len(arr) >= MAX_FAILS and not is_private(ip) and ip not in self.d["blocked"]:
                self.d["blocked"][ip] = {"ts": now, "user": (user or "")[:40], "tries": len(arr), "where": where}
                newly = True
            self._save()
            return newly

    def tries_left(self, ip):
        now = self.clock()
        n = len([t for t in self.d["fails"].get(ip, []) if now - t < FAIL_WINDOW])
        return max(0, MAX_FAILS - n)

    def ok(self, ip):
        """Entrada correcta: se olvidan los fallos de esa IP."""
        with self._lock:
            if self.d["fails"].pop(ip, None) is not None:
                self._save()

    def unblock(self, ip):
        with self._lock:
            self.d["blocked"].pop(ip, None)
            self.d["fails"].pop(ip, None)
            self._save()

    # ---------- visitas (demo y servidor) ----------

    def touch(self, kind, key, ip, user="", ua=""):
        """kind: «demo» o «servidor». key: identifica la sesión (sin guardar la cookie)."""
        now = self.clock()
        with self._lock:
            for v in self.d["visits"][:60]:
                if v["key"] == key and v["ip"] == ip and now - v["last"] < SESSION_GAP:
                    v["last"] = now
                    v["hits"] = v.get("hits", 0) + 1
                    self._save(force=False)
                    return
            self.d["visits"].insert(0, {"kind": kind, "key": key, "ip": ip, "user": user, "ua": (ua or "")[:160],
                                        "start": now, "last": now, "hits": 1})
            del self.d["visits"][MAX_ROWS:]
            self._save()

    def end(self, key):
        now = self.clock()
        with self._lock:
            for v in self.d["visits"][:60]:
                if v["key"] == key and now - v["last"] < SESSION_GAP:
                    v["last"] = now
                    v["ended"] = True
            self._save()

    def visits(self, kind=None):
        with self._lock:
            return [dict(v) for v in self.d["visits"] if kind is None or v["kind"] == kind]

    def failed(self):
        with self._lock:
            return [dict(v) for v in self.d["failed_log"]]

    def clear_log(self):
        with self._lock:
            self.d["visits"] = []
            self.d["failed_log"] = []
            self._save()
