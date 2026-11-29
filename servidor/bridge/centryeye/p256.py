"""Clave P-256 de la aplicación y firma Schnorr "Tesla.SS256".

Tesla exige que la configuración de Fleet Telemetry vaya firmada con la clave privada
cuya clave pública está publicada en tu dominio. La firma es la misma que usa
tesla-http-proxy (vehicle-command/internal/schnorr). Solo biblioteca estándar.
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import struct

# Parámetros de la curva NIST P-256 (secp256r1)
P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
A = P - 3
B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
GX = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
GY = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5
G = (GX, GY)


def _inv(x, m):
    return pow(x, -1, m)


def _add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2:
        if (y1 + y2) % P == 0:
            return None
        lam = (3 * x1 * x1 + A) * _inv(2 * y1, P) % P
    else:
        lam = (y2 - y1) * _inv(x2 - x1, P) % P
    x3 = (lam * lam - x1 - x2) % P
    return x3, (lam * (x1 - x3) - y1) % P


def mul(k, point=G):
    result = None
    addend = point
    k = k % N
    while k:
        if k & 1:
            result = _add(result, addend)
        addend = _add(addend, addend)
        k >>= 1
    return result


def on_curve(pt):
    x, y = pt
    return (y * y - (x * x * x + A * x + B)) % P == 0


def point_bytes(pt):
    return b"\x04" + pt[0].to_bytes(32, "big") + pt[1].to_bytes(32, "big")


def point_from_bytes(b):
    if len(b) != 65 or b[0] != 4:
        raise ValueError("clave pública no válida")
    pt = (int.from_bytes(b[1:33], "big"), int.from_bytes(b[33:], "big"))
    if not on_curve(pt):
        raise ValueError("punto fuera de la curva")
    return pt


# ---------------- PEM ----------------

_SPKI_PREFIX = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d030107034200")
_OID_P256 = bytes.fromhex("06082a8648ce3d030107")


def _pem(label, der):
    b = base64.encodebytes(der).decode().replace("\n", "")
    lines = [b[i:i + 64] for i in range(0, len(b), 64)]
    return "-----BEGIN %s-----\n%s\n-----END %s-----\n" % (label, "\n".join(lines), label)


def _unpem(text):
    body = [l for l in text.strip().splitlines() if l and not l.startswith("-----")]
    return base64.b64decode("".join(body))


class PrivateKey:
    def __init__(self, d):
        if not 1 <= d < N:
            raise ValueError("escalar fuera de rango")
        self.d = d
        self.public = mul(d)

    @classmethod
    def generate(cls):
        return cls(secrets.randbelow(N - 1) + 1)

    @property
    def scalar_bytes(self):
        return self.d.to_bytes(32, "big")

    @property
    def public_bytes(self):
        return point_bytes(self.public)

    def private_pem(self):
        # SEC1 ECPrivateKey (formato "EC PRIVATE KEY", el que generan openssl y Tesla)
        der = (bytes.fromhex("30770201010420") + self.scalar_bytes + bytes.fromhex("a00a") + _OID_P256
               + bytes.fromhex("a144034200") + self.public_bytes)
        return _pem("EC PRIVATE KEY", der)

    def public_pem(self):
        return _pem("PUBLIC KEY", _SPKI_PREFIX + self.public_bytes)

    @classmethod
    def from_pem(cls, text):
        der = _unpem(text)
        # SEC1: 30 .. 02 01 01 04 20 <d>. PKCS#8 envuelve el mismo SEC1 dentro.
        idx = der.find(bytes.fromhex("020101" + "0420"))
        if idx < 0:
            raise ValueError("formato de clave privada no reconocido (usa una clave EC P-256)")
        d = int.from_bytes(der[idx + 5: idx + 37], "big")
        if _OID_P256 not in der and b"\x2a\x86\x48\xce\x3d\x03\x01\x07" not in der:
            raise ValueError("la clave no es P-256 (prime256v1)")
        return cls(d)

    @classmethod
    def load_or_create(cls, path):
        if os.path.exists(path):
            with open(path) as f:
                return cls.from_pem(f.read())
        key = cls.generate()
        tmp = path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(key.private_pem())
        os.replace(tmp, path)
        return key


# ---------------- Schnorr (idéntico a vehicle-command/internal/schnorr) ----------------

def _lv(h, data):
    h.update(struct.pack(">I", len(data)))
    h.update(data)


def challenge(public_nonce, sender_public, message):
    h = hashlib.sha256()
    _lv(h, point_bytes(G))
    _lv(h, public_nonce)
    _lv(h, sender_public)
    _lv(h, message)
    return h.digest()


def deterministic_nonce(scalar, digest):
    k = b"\x00" * 32
    v = b"\x01" * 32
    h1 = (int.from_bytes(digest, "big") % N).to_bytes(32, "big")
    k = hmac.new(k, v + b"\x00" + scalar + h1, hashlib.sha256).digest()
    v = hmac.new(k, v, hashlib.sha256).digest()
    k = hmac.new(k, v + b"\x01" + scalar + h1, hashlib.sha256).digest()
    v = hmac.new(k, v, hashlib.sha256).digest()
    while True:
        v = hmac.new(k, v, hashlib.sha256).digest()
        n = int.from_bytes(v, "big")
        if 0 < n < N:
            return v
        k = hmac.new(k, v + b"\x00", hashlib.sha256).digest()
        v = hmac.new(k, v, hashlib.sha256).digest()


def schnorr_sign(key, message):
    digest = hashlib.sha256(message).digest()
    nonce = int.from_bytes(deterministic_nonce(key.scalar_bytes, digest), "big")
    public_nonce = point_bytes(mul(nonce))
    c = int.from_bytes(challenge(public_nonce, key.public_bytes, message), "big")
    r = (nonce - key.d * c) % N
    return public_nonce[1:] + r.to_bytes(32, "big")


def schnorr_verify(public_bytes, message, signature):
    if len(signature) != 96:
        return False
    try:
        pub = point_from_bytes(public_bytes)
        nonce_pt = point_from_bytes(b"\x04" + signature[:64])
    except ValueError:
        return False
    c = int.from_bytes(challenge(b"\x04" + signature[:64], public_bytes, message), "big")
    r = int.from_bytes(signature[64:], "big")
    return _add(mul(c, pub), mul(r)) == nonce_pt


# ---------------- JWS para Fleet API ----------------

def _b64url(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def sign_for_fleet(key, app, claims):
    """Equivalente a sign.SignMessageForFleet(privateKey, app, claims) de vehicle-command."""
    claims = dict(claims)
    claims["iss"] = base64.b64encode(key.public_bytes).decode()
    claims["aud"] = "com.tesla.fleet." + app
    header = {"alg": "Tesla.SS256", "typ": "JWT"}
    signing_input = (_b64url(json.dumps(header, separators=(",", ":")).encode()) + "."
                     + _b64url(json.dumps(claims, separators=(",", ":")).encode()))
    sig = schnorr_sign(key, signing_input.encode())
    return signing_input + "." + _b64url(sig)
