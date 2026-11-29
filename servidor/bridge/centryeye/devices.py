"""Móviles: descubrir el servidor en la red local y vincular la app sin copiar el token.

1. La app busca en su red el puerto 8787 y pregunta /api/v1/discover (sin token).
2. Pide /api/v1/pair con un identificador fijo del móvil. Solo hay una petición por móvil: si vuelve a buscar,
   recibe la misma (no se repite el aviso). Las peticiones esperan en Servidor → Móviles (globo rojo con el número).
3. Un administrador la acepta o la rechaza.
4. Aceptada, la app pide el usuario y la contraseña de un usuario del servidor (/api/v1/pair/<id>/login). Solo con
   los dos pasos (aceptada + usuario y contraseña correctos) recibe el token, que la app guarda sola.
- También se guardan los intentos rechazados (token incorrecto) para poder ver por qué un móvil no conecta.
"""
import ipaddress
import re
import secrets
import socket
import struct
import threading
import time

FORWARD_HEADERS = ("X-Forwarded-For", "X-Real-IP", "Forwarded", "X-Forwarded-Proto", "X-Forwarded-Host")


def docker_gateways():
    """Puertas de enlace del contenedor: lo que llega desde ellas viene del propio Synology (p. ej., el proxy de DSM)."""
    gws = set()
    try:
        with open("/proc/net/route") as f:
            for line in f.readlines()[1:]:
                p = line.split()
                if len(p) > 2 and p[2] != "00000000":
                    gws.add(socket.inet_ntoa(struct.pack("<L", int(p[2], 16))))
    except OSError:
        pass
    return gws


def clean_ip(ip):
    ip = (ip or "").strip()
    return ip[7:] if ip.startswith("::ffff:") else ip


def is_lan_direct(ip, headers, gateways=None):
    """¿La petición viene directamente de un aparato de la red local?"""
    ip = clean_ip(ip)
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if not a.is_private or a.is_loopback or a.is_link_local:
        return False
    if any(headers.get(h) for h in FORWARD_HEADERS):
        return False
    if ip in (gateways if gateways is not None else docker_gateways()):
        return False
    return True


PENDING_TTL = 7 * 86400           # una petición sin responder se guarda una semana
DENIED_TTL = 3600                  # un móvil rechazado no puede volver a pedir en 1 hora
MAX_LOGIN_TRIES = 5


class Devices:
    def __init__(self, bridge):
        self.b = bridge
        self._lock = threading.Lock()
        self.pending = {}
        self.rejected = []          # intentos con token incorrecto (en memoria)
        self.seen = {}              # ip -> {ua, last, path}
        self.version = 0            # cambia con cada novedad en Móviles

    # ---------- ajustes ----------

    def linked(self):
        return list(self.b.settings.get("devices") or [])

    def _link(self, device, ip, how, user=None, key=None):
        key = key or ("dev:%s|%s" % (device, ip))
        lst = [d for d in self.linked() if not self._same(d, key, device, ip)]
        sv = None
        try:
            uu = self.b.web_users.get(user) if user and getattr(self.b, "web_users", None) else None
            sv = uu.get("sv") if uu else None
        except Exception:
            pass
        lst.append({"device": device, "ip": ip, "ts": time.time(), "how": how, "user": user, "key": key, "sv": sv})
        self.b.settings.update(devices=lst[-30:])
        self.bump()

    @staticmethod
    def _same(d, key, device, ip):
        """¿Es el mismo móvil? Mismo identificador; o, si no hay, mismo nombre y misma IP."""
        if d.get("key") and key.startswith("id:"):
            return d["key"] == key
        return d.get("device") == device and (d.get("ip") == ip or (d.get("key") or "") == key)

    def linked_match(self, key, device, ip):
        for d in self.linked():
            if self._same(d, key, device, ip):
                return d
        return None

    def forget(self, idx):
        lst = self.linked()
        if 0 <= idx < len(lst):
            del lst[idx]
            self.b.settings.update(devices=lst)
            self.bump()

    # ---------- sesión de la app con el usuario con que se vinculó ----------

    def by_devid(self, did):
        key = "id:" + re.sub(r"[^A-Za-z0-9_-]", "", did or "")[:64]
        for d in self.linked():
            if d.get("key") == key:
                return d
        return None

    def _upd(self, did, **kw):
        key = "id:" + re.sub(r"[^A-Za-z0-9_-]", "", did or "")[:64]
        lst = self.linked()
        hit = False
        for d in lst:
            if d.get("key") == key:
                d.update(kw)
                hit = True
        if hit:
            self.b.settings.update(devices=lst)
            self.bump()
        return hit

    def device_logout(self, did):
        return self._upd(did, logged_out=True)

    def device_login(self, did, name, sv):
        return self._upd(did, logged_out=False, user=name, sv=sv)

    # ---------- navegadores (móvil u ordenador) ----------

    def browser(self, ip, ua, user):
        k = "%s|%s" % (ip, ua[:160])
        now = time.time()
        with self._lock:
            b = getattr(self, "browsers", None)
            if b is None:
                b = self.browsers = {}
            new = k not in b or b[k]["user"] != user
            b[k] = {"ip": ip, "ua": ua, "user": user, "last": now}
            if len(b) > 30:
                for kk in sorted(b, key=lambda x: b[x]["last"])[:len(b) - 30]:
                    del b[kk]
        if new:
            self.bump()

    def browsers_list(self):
        return sorted((getattr(self, "browsers", None) or {}).values(), key=lambda v: -v["last"])

    def drop(self, pid):
        """Borrar de la lista una petición (sin rechazarla: el móvil podrá volver a pedir)."""
        with self._lock:
            ok = self.pending.pop(pid, None) is not None
        if ok:
            self.bump()
        return ok

    def bump(self):
        """Algo ha cambiado en Móviles: la página lo usa para refrescar solo esa parte."""
        self.version = getattr(self, "version", 0) + 1

    # ---------- vinculación ----------

    def grant(self, lan_url):
        b = self.b
        return {"status": "ok", "token": b.settings.get("app_token"),
                "url": ("https://" + b.public) if b.hostname else "", "lan_url": lan_url}

    def _purge(self, now):
        for k in [k for k, v in self.pending.items()
                  if now - v["ts"] > (DENIED_TTL if v["status"] == "denied" else PENDING_TTL)]:
            del self.pending[k]

    @staticmethod
    def _key(devid, device, ip):
        devid = re.sub(r"[^A-Za-z0-9_-]", "", devid or "")[:64]
        return ("id:" + devid) if len(devid) >= 8 else ("dev:%s|%s" % (device, ip))

    def _answer(self, p):
        if p["status"] == "pending":
            return {"status": "pending", "id": p["id"],
                    "msg": "Petición enviada. Espera a que la acepten en el servidor: Servidor → Móviles."}
        if p["status"] == "accepted":
            return {"status": "login", "id": p["id"],
                    "msg": "Aceptado en el servidor. Escribe el usuario y la contraseña del servidor para terminar."}
        return {"status": "denied", "msg": "El servidor ha rechazado este móvil."}

    def request(self, device, ip, headers, lan_url, devid=""):
        device = (device or "Móvil").strip()[:60] or "Móvil"
        ip = clean_ip(ip)
        key = self._key(devid, device, ip)
        linked = self.linked_match(key, device, ip)
        if linked:
            # ya vinculado: no vuelve a salir en el panel hasta que se borre de la lista
            return {"status": "linked", "msg": "Este móvil ya está vinculado al servidor%s. Si lo has reinstalado o no "
                    "tiene acceso, bórralo en Servidor → Móviles y vuelve a buscar." % (
                        (" con el usuario «%s»" % linked["user"]) if linked.get("user") else "")}
        with self._lock:
            now = time.time()
            self._purge(now)
            for p in self.pending.values():
                if p["key"] == key:
                    # el mismo móvil vuelve a buscar: misma petición, sin repetir el aviso
                    p["ip"], p["lan_url"] = ip, lan_url or p["lan_url"]
                    return self._answer(p)
            if sum(1 for v in self.pending.values() if v["status"] == "pending") >= 10:
                return {"status": "busy", "msg": "Hay demasiadas peticiones pendientes. Revisa Servidor → Móviles."}
            pid = secrets.token_urlsafe(12)
            self.version = getattr(self, "version", 0) + 1
            self.pending[pid] = p = {"id": pid, "key": key, "device": device, "ip": ip, "ts": now, "status": "pending",
                                     "lan_url": lan_url, "tries": 0, "lan": is_lan_direct(ip, headers)}
        self.b._emit({"ts": time.time(), "vin": self.b.settings.get("vin"), "vehicle": self.b.settings.get("vehicle_name") or "Tesla",
                      "severity": 0, "category": "sistema", "type": "PAIR_REQUEST", "zone": "Servidor",
                      "title": "Un móvil quiere conectarse",
                      "detail": "«%s» (%s) pide vincularse. Acéptalo en Servidor → Móviles." % (device, ip),
                      "notify": True, "sentry": None, "recording": None, "link": "/admin#moviles"})
        return self._answer(p)

    def status(self, pid):
        with self._lock:
            self._purge(time.time())
            p = self.pending.get(pid)
            if not p:
                return {"status": "expired", "msg": "La petición ya no existe. Vuelve a buscar el servidor."}
            return self._answer(p)

    def login(self, pid, name, password, users):
        """Segundo paso: la petición ya está aceptada y la app manda un usuario y contraseña del servidor."""
        with self._lock:
            p = self.pending.get(pid)
            if not p:
                return {"status": "expired", "msg": "La petición ya no existe. Vuelve a buscar el servidor."}
            if p["status"] != "accepted":
                return self._answer(p)
            u = users.authenticate(name, password)
            if not u:
                p["tries"] += 1
                if p["tries"] >= MAX_LOGIN_TRIES:
                    p["status"], p["ts"] = "denied", time.time()
                    self.version += 1
                    return {"status": "denied", "msg": "Demasiados intentos con un usuario o contraseña incorrectos. "
                                                        "El servidor ha rechazado este móvil."}
                return {"status": "login", "id": pid, "error": "Usuario o contraseña incorrectos (quedan %d intentos)."
                        % (MAX_LOGIN_TRIES - p["tries"])}
            del self.pending[pid]
        self._link(p["device"], p["ip"], "aceptado + usuario", u["name"], p["key"])
        g = self.grant(p["lan_url"])
        # entrada directa con ese usuario en la app (enlace de un solo uso, 10 min)
        g["login"] = "/app/login?k=" + self.b.web_login_ticket(u["name"]) if hasattr(self.b, "web_login_ticket") else ""
        return g

    def decide(self, pid, accept):
        with self._lock:
            p = self.pending.get(pid)
            if not p or p["status"] != "pending":
                return None
            p["status"] = "accepted" if accept else "denied"
            p["ts"] = time.time()
            self.version = getattr(self, "version", 0) + 1
            return dict(p)

    def waiting(self):
        """Peticiones por aceptar (las del globo rojo)."""
        now = time.time()
        with self._lock:
            self._purge(now)
            return [dict(p) for p in sorted(self.pending.values(), key=lambda v: v["ts"]) if p["status"] == "pending"]

    def accepted(self):
        with self._lock:
            return [dict(p) for p in self.pending.values() if p["status"] == "accepted"]

    def count(self):
        return len(self.waiting())

    # ---------- diagnóstico ----------

    def reject(self, ip, ua, path, reason):
        with self._lock:
            self.rejected.append({"ip": clean_ip(ip), "ua": (ua or "")[:80], "path": path, "reason": reason, "ts": time.time()})
            self.rejected = self.rejected[-20:]

    def touch(self, ip, ua, path):
        with self._lock:
            self.seen[clean_ip(ip)] = {"ua": (ua or "")[:80], "last": time.time(), "path": path}
