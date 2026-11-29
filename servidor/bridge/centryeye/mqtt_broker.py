"""Broker MQTT 3.1/3.1.1 mínimo, solo para recibir lo que publica fleet-telemetry.

Acepta CONNECT (con usuario/contraseña), PUBLISH QoS 0/1/2, PINGREQ y DISCONNECT.
No reenvía mensajes a otros clientes: cada PUBLISH se entrega a `on_message(topic, payload)`.
Solo debe escucharse dentro de la red de Docker.
"""
import hmac
import logging
import socket
import socketserver
import threading

log = logging.getLogger("mqtt")

CONNECT, CONNACK, PUBLISH, PUBACK, PUBREC, PUBREL, PUBCOMP = 1, 2, 3, 4, 5, 6, 7
SUBSCRIBE, SUBACK, UNSUBSCRIBE, UNSUBACK, PINGREQ, PINGRESP, DISCONNECT = 8, 9, 10, 11, 12, 13, 14

MAX_PACKET = 4 * 1024 * 1024


class ProtocolError(Exception):
    pass


def _read_exact(sock, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("conexión cerrada")
        buf.extend(chunk)
    return bytes(buf)


def read_packet(sock):
    first = _read_exact(sock, 1)[0]
    mult, length = 1, 0
    for _ in range(4):
        b = _read_exact(sock, 1)[0]
        length += (b & 0x7F) * mult
        if not b & 0x80:
            break
        mult *= 128
    else:
        raise ProtocolError("longitud mal formada")
    if length > MAX_PACKET:
        raise ProtocolError("paquete demasiado grande")
    return first >> 4, first & 0x0F, _read_exact(sock, length) if length else b""


def encode_remaining(n):
    out = bytearray()
    while True:
        b = n % 128
        n //= 128
        if n:
            b |= 0x80
        out.append(b)
        if not n:
            return bytes(out)


def packet(ptype, flags, body=b""):
    return bytes([(ptype << 4) | flags]) + encode_remaining(len(body)) + body


def _utf8(body, pos):
    if pos + 2 > len(body):
        raise ProtocolError("cadena truncada")
    ln = int.from_bytes(body[pos:pos + 2], "big")
    end = pos + 2 + ln
    if end > len(body):
        raise ProtocolError("cadena truncada")
    return body[pos + 2:end], end


def parse_connect(body):
    proto, pos = _utf8(body, 0)
    if proto not in (b"MQTT", b"MQIsdp"):
        raise ProtocolError("protocolo no soportado")
    level = body[pos]
    flags = body[pos + 1]
    keepalive = int.from_bytes(body[pos + 2:pos + 4], "big")
    pos += 4
    client_id, pos = _utf8(body, pos)
    if flags & 0x04:  # will
        _, pos = _utf8(body, pos)
        _, pos = _utf8(body, pos)
    user = pwd = None
    if flags & 0x80:
        user, pos = _utf8(body, pos)
    if flags & 0x40:
        pwd, pos = _utf8(body, pos)
    return {"level": level, "keepalive": keepalive, "client_id": client_id.decode("utf-8", "replace"),
            "user": user.decode("utf-8", "replace") if user is not None else None,
            "password": pwd.decode("utf-8", "replace") if pwd is not None else None}


class _Handler(socketserver.BaseRequestHandler):
    def handle(self):
        broker = self.server.broker
        sock = self.request
        sock.settimeout(30)
        peer = "%s:%s" % self.client_address[:2]
        is_up = False
        try:
            ptype, _, body = read_packet(sock)
            if ptype != CONNECT:
                return
            info = parse_connect(body)
            if info["level"] not in (3, 4):
                sock.sendall(packet(CONNACK, 0, b"\x00\x01"))
                return
            if not broker.check_auth(info["user"], info["password"]):
                log.warning("MQTT: credenciales incorrectas desde %s", peer)
                sock.sendall(packet(CONNACK, 0, b"\x00\x05" if info["level"] == 4 else b"\x00\x04"))
                return
            sock.sendall(packet(CONNACK, 0, b"\x00\x00"))
            ka = info["keepalive"]
            sock.settimeout(ka * 1.5 + 5 if ka else None)
            log.info("MQTT: conectado %s (%s)", info["client_id"], peer)
            broker.connected(True)
            is_up = True
            pending_qos2 = {}
            while True:
                ptype, flags, body = read_packet(sock)
                if ptype == PUBLISH:
                    qos = (flags >> 1) & 0x03
                    topic, pos = _utf8(body, 0)
                    pid = None
                    if qos > 0:
                        pid = body[pos:pos + 2]
                        pos += 2
                    payload = body[pos:]
                    topic_s = topic.decode("utf-8", "replace")
                    if qos == 2:
                        pending_qos2[pid] = (topic_s, payload)
                        sock.sendall(packet(PUBREC, 0, pid))
                        continue
                    broker.deliver(topic_s, payload)
                    if qos == 1:
                        sock.sendall(packet(PUBACK, 0, pid))
                elif ptype == PUBREL:
                    pid = body[:2]
                    item = pending_qos2.pop(pid, None)
                    if item:
                        broker.deliver(*item)
                    sock.sendall(packet(PUBCOMP, 0, pid))
                elif ptype == PINGREQ:
                    sock.sendall(packet(PINGRESP, 0))
                elif ptype == SUBSCRIBE:
                    pid = body[:2]
                    n = 0
                    pos = 2
                    while pos < len(body):
                        _, pos = _utf8(body, pos)
                        pos += 1
                        n += 1
                    sock.sendall(packet(SUBACK, 0, pid + b"\x80" * n))  # no se permiten suscripciones
                elif ptype == UNSUBSCRIBE:
                    sock.sendall(packet(UNSUBACK, 0, body[:2]))
                elif ptype == DISCONNECT:
                    return
                elif ptype in (PUBACK, PUBREC, PUBCOMP):
                    continue
                else:
                    raise ProtocolError("paquete inesperado %d" % ptype)
        except (ConnectionError, socket.timeout, OSError):
            pass
        except ProtocolError as e:
            log.warning("MQTT: error de protocolo desde %s: %s", peer, e)
        finally:
            if is_up:
                broker.connected(False)


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


class Broker:
    def __init__(self, host, port, username, password, on_message):
        self.username = username
        self.password = password
        self.on_message = on_message
        self._server = _Server((host, port), _Handler)
        self._server.broker = self
        self._lock = threading.Lock()
        self.clients = 0

    @property
    def port(self):
        return self._server.server_address[1]

    def check_auth(self, user, pwd):
        if not self.username:
            return True
        return (user is not None and pwd is not None
                and hmac.compare_digest(user.encode(), self.username.encode())
                and hmac.compare_digest(pwd.encode(), self.password.encode()))

    def connected(self, up):
        with self._lock:
            self.clients += 1 if up else -1
            self.clients = max(self.clients, 0)

    def deliver(self, topic, payload):
        try:
            self.on_message(topic, payload)
        except Exception:
            log.exception("Error procesando %s", topic)

    def start(self):
        self._started = True
        t = threading.Thread(target=self._server.serve_forever, name="mqtt", daemon=True)
        t.start()
        return t

    def stop(self):
        if getattr(self, "_started", False):  # shutdown() se bloquea si serve_forever nunca arrancó
            self._server.shutdown()
        self._server.server_close()
