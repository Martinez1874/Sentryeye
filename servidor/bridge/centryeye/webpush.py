"""Notificaciones Web Push (iPhone/iPad con la web añadida a la pantalla de inicio, y navegadores de escritorio).

Solo biblioteca estándar: AES-128-GCM, HKDF, ECDH y ECDSA P-256 implementados aquí (RFC 8291 + RFC 8292 VAPID).
"""
import base64
import hashlib
import hmac
import json
import logging
import os
import queue
import secrets
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import p256

log = logging.getLogger("push")


# ---------------- AES-128 ----------------

def _xt(a):
    return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else a << 1


def _make_sbox():
    sbox = [0] * 256
    p = q = 1
    while True:
        p = p ^ ((p << 1) & 0xFF) ^ (0x1B if p & 0x80 else 0)
        q ^= q << 1
        q ^= q << 2
        q ^= q << 4
        q &= 0xFF
        if q & 0x80:
            q ^= 0x09
        x = q ^ ((q << 1) | (q >> 7)) & 0xFF ^ ((q << 2) | (q >> 6)) & 0xFF ^ ((q << 3) | (q >> 5)) & 0xFF ^ ((q << 4) | (q >> 4)) & 0xFF
        sbox[p] = (x ^ 0x63) & 0xFF
        if p == 1:
            break
    sbox[0] = 0x63
    return sbox


SBOX = _make_sbox()


def _expand(key):
    w = list(key)
    rcon = 1
    for i in range(16, 176, 4):
        t = w[i - 4:i]
        if i % 16 == 0:
            t = [SBOX[t[1]] ^ rcon, SBOX[t[2]], SBOX[t[3]], SBOX[t[0]]]
            rcon = _xt(rcon)
        w.extend(w[i - 16 + j] ^ t[j] for j in range(4))
    return [w[r * 16:(r + 1) * 16] for r in range(11)]


def _encrypt_block(rk, block):
    s = [b ^ k for b, k in zip(block, rk[0])]
    for rnd in range(1, 11):
        s = [SBOX[b] for b in s]
        s = [s[(i + 4 * (i % 4)) % 16] for i in range(16)]  # ShiftRows (columna mayor)
        if rnd != 10:
            m = []
            for c in range(4):
                a = s[4 * c:4 * c + 4]
                t = a[0] ^ a[1] ^ a[2] ^ a[3]
                m += [a[0] ^ t ^ _xt(a[0] ^ a[1]), a[1] ^ t ^ _xt(a[1] ^ a[2]),
                      a[2] ^ t ^ _xt(a[2] ^ a[3]), a[3] ^ t ^ _xt(a[3] ^ a[0])]
            s = m
        s = [b ^ k for b, k in zip(s, rk[rnd])]
    return bytes(s)


def _gmul(x, y):
    r = 0xE1000000000000000000000000000000
    z = 0
    for i in range(127, -1, -1):
        if (y >> i) & 1:
            z ^= x
        x = (x >> 1) ^ r if x & 1 else x >> 1
    return z


def aes128gcm_encrypt(key, nonce, plaintext, aad=b""):
    rk = _expand(key)
    h = int.from_bytes(_encrypt_block(rk, bytes(16)), "big")
    j0 = nonce + b"\x00\x00\x00\x01"
    out = bytearray()
    ctr = int.from_bytes(j0, "big")
    for i in range(0, len(plaintext), 16):
        ctr = (ctr & ~0xFFFFFFFF) | ((ctr + 1) & 0xFFFFFFFF)
        ks = _encrypt_block(rk, ctr.to_bytes(16, "big"))
        chunk = plaintext[i:i + 16]
        out += bytes(a ^ b for a, b in zip(chunk, ks))
    def blocks(data):
        for i in range(0, len(data), 16):
            yield int.from_bytes(data[i:i + 16].ljust(16, b"\x00"), "big")
    g = 0
    for b in blocks(aad):
        g = _gmul(g ^ b, h)
    for b in blocks(bytes(out)):
        g = _gmul(g ^ b, h)
    g = _gmul(g ^ ((len(aad) * 8) << 64 | (len(out) * 8)), h)
    tag = int.from_bytes(_encrypt_block(rk, j0), "big") ^ g
    return bytes(out) + tag.to_bytes(16, "big")


# ---------------- utilidades ----------------

def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def b64u_dec(s):
    s = s.strip()
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _hkdf(salt, ikm, info, length):
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:length]


def encrypt_payload(payload, ua_public, auth_secret, as_private=None, salt=None):
    """RFC 8291 (aes128gcm). Devuelve el cuerpo listo para enviar."""
    d = as_private or (secrets.randbelow(p256.N - 1) + 1)
    as_public = p256.point_bytes(p256.mul(d))
    shared = p256.mul(d, p256.point_from_bytes(ua_public))[0].to_bytes(32, "big")
    ikm = _hkdf(auth_secret, shared, b"WebPush: info\x00" + ua_public + as_public, 32)
    salt = salt or os.urandom(16)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    ct = aes128gcm_encrypt(cek, nonce, payload + b"\x02")
    return salt + struct.pack(">I", 4096) + bytes([len(as_public)]) + as_public + ct


def ecdsa_sign(d, msg):
    z = int.from_bytes(hashlib.sha256(msg).digest(), "big")
    while True:
        k = secrets.randbelow(p256.N - 1) + 1
        r = p256.mul(k)[0] % p256.N
        if not r:
            continue
        s = pow(k, -1, p256.N) * (z + r * d) % p256.N
        if s:
            return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def vapid_header(key, endpoint, subject, now=None):
    u = urllib.parse.urlsplit(endpoint)
    aud = "%s://%s" % (u.scheme, u.netloc)
    head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    body = b64u(json.dumps({"aud": aud, "exp": int((now or time.time()) + 12 * 3600), "sub": subject},
                           separators=(",", ":")).encode())
    sig = ecdsa_sign(key.d, (head + "." + body).encode())
    return "vapid t=%s.%s.%s, k=%s" % (head, body, b64u(sig), b64u(key.public_bytes))


# ---------------- envío ----------------

class Pusher:
    def __init__(self, data_dir, hostname, opener=None):
        self.path = os.path.join(data_dir, "push.json")
        self.key = p256.PrivateKey.load_or_create(os.path.join(data_dir, "vapid.pem"))
        self.subject = "https://%s" % (hostname or "centryeye.local")
        self.opener = opener or urllib.request.urlopen
        self._lock = threading.Lock()
        self.q = queue.Queue()
        self.subs = self._load()
        self.worker = None

    def start(self):
        self.worker = threading.Thread(target=self._run, name="push", daemon=True)
        self.worker.start()

    def public_key(self):
        return b64u(self.key.public_bytes)

    def _load(self):
        try:
            with open(self.path) as f:
                return json.load(f)
        except (OSError, ValueError):
            return []

    def _save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.subs, f)
        os.replace(tmp, self.path)

    def _mark(self, sub, status, err=""):
        """Último envío a cada dispositivo (para ver en Servidor si el iPhone recibe los avisos)."""
        with self._lock:
            for x in self.subs:
                if x["endpoint"] == sub["endpoint"]:
                    x["last"] = {"ts": int(time.time()), "status": status, "err": err}
            try:
                self._save()
            except Exception:
                pass

    def devices(self):
        out = []
        for x in list(self.subs):
            host = urllib.parse.urlsplit(x["endpoint"]).netloc
            ua = x.get("label") or ""
            kind = ("iPhone" if "iPhone" in ua else "iPad" if "iPad" in ua or ("Macintosh" in ua and "apple.com" in host)
                    else "Android" if "Android" in ua else "Mac" if "Macintosh" in ua else "Windows" if "Windows" in ua
                    else "Navegador")
            svc = "Apple" if "apple.com" in host else "Google" if "google" in host else "Mozilla" if "mozilla" in host else host
            out.append({"kind": kind, "svc": svc, "created": x.get("created"), "last": x.get("last")})
        return out

    def subscribe(self, sub, label=""):
        ep = (sub or {}).get("endpoint") or ""
        keys = (sub or {}).get("keys") or {}
        u = urllib.parse.urlsplit(ep)
        if u.scheme != "https" or not u.netloc:
            raise ValueError("Suscripción no válida")
        p256.point_from_bytes(b64u_dec(keys.get("p256dh", "")))
        if len(b64u_dec(keys.get("auth", ""))) != 16:
            raise ValueError("Suscripción no válida")
        with self._lock:
            self.subs = [s for s in self.subs if s["endpoint"] != ep]
            self.subs.append({"endpoint": ep, "p256dh": keys["p256dh"], "auth": keys["auth"],
                              "label": label[:80], "created": int(time.time())})
            self.subs = self.subs[-20:]
            self._save()

    def unsubscribe(self, endpoint):
        with self._lock:
            n = len(self.subs)
            self.subs = [s for s in self.subs if s["endpoint"] != endpoint]
            if len(self.subs) != n:
                self._save()

    def count(self):
        return len(self.subs)

    def notify(self, ev):
        """Encola un aviso (no bloquea)."""
        if self.subs:
            self.q.put(ev)

    def _payload(self, ev):
        body = " · ".join(x for x in (ev.get("zone"), ev.get("detail")) if x)
        return json.dumps({"title": ev.get("title") or "SentryEye", "body": body[:300], "tag": "te-%s" % ev.get("id", ""),
                           "sev": ev.get("severity", 0),
                           "url": {"MAINTENANCE": "/log/maint", "PAIR_REQUEST": "/admin#moviles"}.get(ev.get("type")) or
                                  ("/log/screen#camaras" if (ev.get("zone") == "Cámaras" or str(ev.get("type") or "").startswith(("CLIP_", "BOX_", "UPLOAD_")))
                                   else "/log/screen#seguridad")}, ensure_ascii=False).encode()

    def _post(self, sub, payload, subject):
        body = encrypt_payload(payload, b64u_dec(sub["p256dh"]), b64u_dec(sub["auth"]))
        req = urllib.request.Request(sub["endpoint"], data=body, method="POST", headers={
            "TTL": "86400", "Urgency": "high", "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
            "Authorization": vapid_header(self.key, sub["endpoint"], subject)})
        try:
            with self.opener(req, timeout=15) as r:
                return r.status, ""
        except urllib.error.HTTPError as e:
            reason = ""
            try:
                raw = e.read().decode("utf-8", "replace")[:300]
                reason = (json.loads(raw).get("reason") if raw.strip().startswith("{") else raw.strip()) or ""
            except Exception:
                pass
            return e.code, str(reason)[:120]

    def send_detail(self, sub, payload):
        """Envía y devuelve (código, motivo). Apple es muy estricto con el «sub» del JWT: si rechaza la firma
        con la dirección https, se prueba con un mailto y se recuerda el que funciona."""
        subj = getattr(self, "_subject_ok", None) or self.subject
        st, reason = self._post(sub, payload, subj)
        if st == 403 and "jwt" in reason.lower() and subj == self.subject:
            alt = "mailto:centryeye@%s" % (urllib.parse.urlsplit(self.subject).netloc or "centryeye.local")
            st2, reason2 = self._post(sub, payload, alt)
            if st2 < 300:
                self._subject_ok = alt
                return st2, reason2
        return st, reason

    def send_one(self, sub, payload):
        return self.send_detail(sub, payload)[0]

    def test_one(self, endpoint):
        """Prueba inmediata a un dispositivo (botón «Enviar notificación a este dispositivo»)."""
        sub = next((x for x in self.subs if x["endpoint"] == endpoint), None)
        if not sub:
            return {"ok": False, "known": False, "msg": "El servidor no tiene registrado este dispositivo: vuelve a activar los avisos."}
        payload = json.dumps({"title": "SentryEye", "body": "Notificación de prueba. Si la ves, los avisos llegan a este dispositivo.",
                              "tag": "te-test", "sev": 0, "url": "/log/screen#seguridad"}, ensure_ascii=False).encode()
        try:
            st, reason = self.send_detail(sub, payload)
        except Exception as e:
            self._mark(sub, 0, str(e)[:120])
            return {"ok": False, "known": True, "status": 0, "msg": "El servidor no pudo contactar con el servicio de avisos: %s" % e}
        self._mark(sub, st, reason)
        if st in (404, 410):
            self.unsubscribe(endpoint)
        ok = 0 < st < 300
        return {"ok": ok, "known": True, "status": st, "reason": reason,
                "msg": "Entregada al servicio de avisos (%s). Debería aparecer en unos segundos." % st if ok else
                "El servicio de avisos la rechazó: %s %s" % (st, reason)}

    def last_of(self, endpoint):
        sub = next((x for x in self.subs if x["endpoint"] == endpoint), None)
        return {"known": bool(sub), "last": (sub or {}).get("last")}

    def _run(self):
        while True:
            ev = self.q.get()
            payload = self._payload(ev)
            for sub in list(self.subs):
                try:
                    st, reason = self.send_detail(sub, payload)
                except Exception as e:  # red caída, etc.
                    log.warning("Push fallido: %s", e)
                    self._mark(sub, 0, str(e)[:120])
                    continue
                self._mark(sub, st, reason)
                if st in (404, 410):
                    log.info("Suscripción caducada, la borro")
                    self.unsubscribe(sub["endpoint"])
                elif st >= 400:
                    log.warning("Push rechazado (%s) por %s", st, urllib.parse.urlsplit(sub["endpoint"]).netloc)
