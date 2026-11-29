"""Puerta única de SentryEye: TODO entra por un solo puerto TCP (6333 por defecto).

Por ese puerto llegan dos tipos de conexión TLS:

  1. El coche (Fleet Telemetry, con certificado de cliente de Tesla).  Se reenvía SIN descifrar al contenedor
     oficial de Tesla (tesla/fleet-telemetry), que comprueba el certificado del coche y entrega los datos al
     servidor por MQTT interno.
  2. Todo lo demás: el panel web, la app de Android, la Raspberry Pi Box Car SentryEye, los webhooks de WhatsApp y Telegram.
     Se descifra aquí (certificado del panel) y lo atiende el servidor web de siempre.

Para distinguirlas se mira el nombre (SNI) del saludo TLS, sin descifrar nada:
  - Si TELEMETRY_HOSTNAME es otro nombre (p. ej. un segundo DDNS o un subdominio), las conexiones a ese nombre
    son del coche.
  - Si no se pone, al coche se le da el mismo dominio escrito en MAYÚSCULAS (el DNS no distingue mayúsculas,
    pero el saludo TLS lleva el nombre tal cual). Los navegadores y las apps siempre lo envían en minúsculas.
"""
import logging
import os
import socket
import ssl
import struct
import threading
import time

from . import certs
from .access import is_private

log = logging.getLogger("front")

PEEK_TIMEOUT = 10.0


def parse_sni(data):
    """Nombre del servidor (SNI) del ClientHello TLS, sin modificar mayúsculas. None si no hay o no es TLS.
    Devuelve (sni, completo): completo=False si faltan bytes para decidir."""
    if len(data) < 5:
        return None, False
    if data[0] != 0x16:            # no es un saludo TLS
        return None, True
    rec_len = struct.unpack(">H", data[3:5])[0]
    if len(data) < 5 + rec_len:
        return None, False
    p = data[5:5 + rec_len]
    try:
        if p[0] != 1:              # ClientHello
            return None, True
        i = 4 + 2 + 32             # tipo+longitud, versión, random
        i += 1 + p[i]              # session id
        i += 2 + struct.unpack(">H", p[i:i + 2])[0]   # cipher suites
        i += 1 + p[i]              # compresión
        if i + 2 > len(p):
            return None, True
        end = i + 2 + struct.unpack(">H", p[i:i + 2])[0]
        i += 2
        while i + 4 <= end:
            etype, elen = struct.unpack(">HH", p[i:i + 4])
            i += 4
            if etype == 0:         # server_name
                j = i + 2
                while j + 3 <= i + elen:
                    ntype, nlen = p[j], struct.unpack(">H", p[j + 1:j + 3])[0]
                    j += 3
                    if ntype == 0:
                        return p[j:j + nlen].decode("ascii", "replace"), True
                    j += nlen
                return None, True
            i += elen
    except (IndexError, struct.error):
        return None, True
    return None, True


def telemetry_hostname(public_host, explicit=None):
    """Nombre que se pone en la configuración del coche."""
    explicit = (explicit or "").strip().rstrip(".")
    if explicit and explicit.lower() != (public_host or "").lower():
        return explicit.lower()
    return (public_host or "").upper()


class FrontDoor:
    def __init__(self, bridge, web, port=6333, telemetry_addr=("telemetry", 4443), cert=None, key=None):
        self.b = bridge
        self.web = web
        self.port = int(port)
        self.tele_addr = telemetry_addr
        self.public = (bridge.hostname or "").lower()
        self.tele_host = bridge.telemetry_host
        self.split = self.tele_host.lower() != self.public    # dos nombres distintos
        self.cert = cert or os.path.join(bridge.data_dir, "tls", "fullchain.pem")
        self.key = key or os.path.join(bridge.data_dir, "tls", "privkey.pem")
        self._ctx = None
        self._ctx_at = 0
        self._ctx_mtime = None
        self.self_signed = False
        self.fingerprint = None
        self.car_last = None        # última conexión del coche
        self.car_conns = 0
        self.sock = None

    # ---------- certificado del panel ----------

    def _load_ctx(self):
        now = time.time()
        if self._ctx and now - self._ctx_at < 60:
            return self._ctx
        self._ctx_at = now
        cert, key = self.cert, self.key
        if not (os.path.exists(cert) and os.path.exists(key)):
            # sin certificado propio (Let's Encrypt): uno firmado por la CA de SentryEye (el navegador avisará)
            tdir = os.path.join(self.b.data_dir, "telemetry", "certs")
            cert, key = os.path.join(tdir, "server.crt"), os.path.join(tdir, "server.key")
            if not os.path.exists(cert):
                certs.ensure_certs(tdir, self.public or "localhost", extra=[self.tele_host.lower()])
            self.self_signed = True
        else:
            self.self_signed = False
        try:
            mt = (os.path.getmtime(cert), os.path.getmtime(key), cert)
        except OSError:
            mt = None
        if self._ctx and mt == self._ctx_mtime:
            return self._ctx
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(cert, key)
        ctx.set_alpn_protocols(["http/1.1"])
        self._ctx, self._ctx_mtime = ctx, mt
        try:
            import hashlib
            with open(cert) as fh:
                pem = fh.read()
            first = pem[:pem.index("-----END CERTIFICATE-----") + 25]
            h = hashlib.sha256(ssl.PEM_cert_to_DER_cert(first)).hexdigest().upper()
            self.fingerprint = ":".join(h[i:i + 2] for i in range(0, len(h), 2))
        except (OSError, ValueError):
            self.fingerprint = None
        log.info("Certificado del panel: %s%s", cert, " (autofirmado: el navegador pedirá confirmación)" if self.self_signed else "")
        return ctx

    # ---------- bucle ----------

    def start(self):
        self._load_ctx()
        try:   # IPv6 y IPv4 a la vez si el sistema lo permite (Docker en Synology a veces no tiene IPv6)
            s = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
            s.bind(("::", self.port))
        except OSError:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("0.0.0.0", self.port))
        s.listen(128)
        self.sock = s
        threading.Thread(target=self._accept, name="front", daemon=True).start()
        log.info("Puerto único %d · coche: SNI «%s» → %s:%d · resto: panel, app, caja y webhooks",
                 self.port, self.tele_host, self.tele_addr[0], self.tele_addr[1])

    def _accept(self):
        while True:
            try:
                conn, addr = self.sock.accept()
            except OSError:
                time.sleep(0.2)
                continue
            threading.Thread(target=self._handle, args=(conn, addr), daemon=True).start()

    def is_car(self, sni):
        if not sni:
            return False
        if self.split:
            return sni.rstrip(".").lower() == self.tele_host.lower()
        return sni.rstrip(".") == self.tele_host and sni != sni.lower()

    def _handle(self, conn, addr):
        addr = (addr[0][7:] if addr[0].startswith("::ffff:") else addr[0], addr[1])
        try:
            conn.settimeout(PEEK_TIMEOUT)
            data, sni, done = b"", None, False
            t0 = time.time()
            while not done and time.time() - t0 < PEEK_TIMEOUT:
                data = conn.recv(16384, socket.MSG_PEEK)
                if not data:
                    conn.close()
                    return
                sni, done = parse_sni(data)
                if not done:
                    time.sleep(0.05)
            if data[:1] != b"\x16" and is_private(addr[0]):
                # en casa también vale http://IP-DEL-SERVIDOR:6333 (sin certificado): funciona aunque no haya Internet
                conn.settimeout(None)
                httpd = self.web.httpd
                try:
                    httpd.finish_request(conn, addr)
                finally:
                    httpd.shutdown_request(conn)
                return
            if data[:1] != b"\x16":
                # HTTP sin cifrar desde Internet: se explica en vez de cortar
                conn.sendall(b"HTTP/1.1 400 Bad Request\r\nContent-Type: text/plain; charset=utf-8\r\nConnection: close\r\n\r\n"
                             b"SentryEye: usa https:// en este puerto.\n")
                conn.close()
                return
            if self.is_car(sni):
                self._to_telemetry(conn, addr)
            else:
                self._to_panel(conn, addr)
        except Exception as e:  # noqa
            log.debug("Conexión de %s cerrada: %s", addr[0], e)
            try:
                conn.close()
            except OSError:
                pass

    # ---------- coche -> fleet-telemetry (sin descifrar) ----------

    def _to_telemetry(self, conn, addr):
        self.car_last = time.time()
        self.car_conns += 1
        try:
            up = socket.create_connection(self.tele_addr, timeout=10)
        except OSError as e:
            log.warning("El coche se conectó pero el receptor de telemetría no responde (%s:%d): %s",
                        self.tele_addr[0], self.tele_addr[1], e)
            conn.close()
            return
        log.info("Coche conectado desde %s → receptor de telemetría", addr[0])
        conn.settimeout(None)
        up.settimeout(None)

        def pipe(a, b):
            try:
                while True:
                    chunk = a.recv(65536)
                    if not chunk:
                        break
                    b.sendall(chunk)
            except OSError:
                pass
            finally:
                for s in (a, b):
                    try:
                        s.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass

        t = threading.Thread(target=pipe, args=(up, conn), daemon=True)
        t.start()
        pipe(conn, up)
        t.join(5)
        for s in (conn, up):
            try:
                s.close()
            except OSError:
                pass

    # ---------- todo lo demás -> panel (TLS aquí) ----------

    def _to_panel(self, conn, addr):
        ctx = self._load_ctx()
        conn.settimeout(PEEK_TIMEOUT)
        tls = ctx.wrap_socket(conn, server_side=True)
        tls.settimeout(None)
        httpd = self.web.httpd
        try:
            httpd.finish_request(tls, addr)
        finally:
            try:
                httpd.shutdown_request(tls)
            except OSError:
                pass

    def status(self):
        return {"port": self.port, "telemetry_host": self.tele_host, "split": self.split,
                "self_signed": self.self_signed, "fingerprint": self.fingerprint, "car_last": self.car_last, "car_conns": self.car_conns}
