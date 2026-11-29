"""Certificados TLS del servidor de telemetría (lo que verifica el coche) y su config.json."""
import json
import os
import subprocess
import tempfile

TELEMETRY_UID = 65532  # usuario "nonroot" de la imagen oficial tesla/fleet-telemetry


def _run(args, **kw):
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, **kw)


def _own(path, mode):
    os.chmod(path, mode)
    try:
        os.chown(path, TELEMETRY_UID, TELEMETRY_UID)
    except (PermissionError, OSError):
        pass


def ensure_certs(cert_dir, hostname, extra=()):
    """Crea (si falta o cambió el nombre) una CA propia y el certificado del servidor.

    Devuelve el PEM de la CA, que se envía al coche en la configuración de telemetría.
    """
    os.makedirs(cert_dir, exist_ok=True)
    ca_key = os.path.join(cert_dir, "ca.key")
    ca_crt = os.path.join(cert_dir, "ca.crt")
    srv_key = os.path.join(cert_dir, "server.key")
    srv_crt = os.path.join(cert_dir, "server.crt")
    host_file = os.path.join(cert_dir, "hostname")

    if not (os.path.exists(ca_key) and os.path.exists(ca_crt)):
        _run(["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", ca_key])
        _run(["openssl", "req", "-x509", "-new", "-key", ca_key, "-sha256", "-days", "3650",
              "-subj", "/CN=SentryEye CA",
              "-addext", "basicConstraints=critical,CA:TRUE",
              "-addext", "keyUsage=critical,keyCertSign,cRLSign",
              "-out", ca_crt])
        os.chmod(ca_key, 0o600)
        if os.path.exists(host_file):
            os.remove(host_file)

    names = [hostname] + [n for n in extra if n and n != hostname]
    key_id = ",".join(names)
    current = None
    if os.path.exists(host_file):
        with open(host_file) as f:
            current = f.read().strip()
    if current != key_id or not os.path.exists(srv_crt):
        with tempfile.TemporaryDirectory() as td:
            csr = os.path.join(td, "server.csr")
            ext = os.path.join(td, "ext.cnf")
            with open(ext, "w") as f:
                f.write("basicConstraints=CA:FALSE\nkeyUsage=critical,digitalSignature,keyAgreement\n"
                        "extendedKeyUsage=serverAuth\nsubjectAltName=%s\n" % ",".join("DNS:" + n for n in names))
            _run(["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", srv_key])
            _run(["openssl", "req", "-new", "-key", srv_key, "-subj", "/CN=%s" % hostname, "-out", csr])
            leaf = os.path.join(td, "leaf.crt")
            _run(["openssl", "x509", "-req", "-in", csr, "-CA", ca_crt, "-CAkey", ca_key, "-CAcreateserial",
                  "-days", "3650", "-sha256", "-extfile", ext, "-out", leaf])
            with open(srv_crt, "w") as out, open(leaf) as lf, open(ca_crt) as cf:
                out.write(lf.read())
                out.write(cf.read())
        with open(host_file, "w") as f:
            f.write(key_id)
        _own(srv_key, 0o600)
        _own(srv_crt, 0o644)
    with open(ca_crt) as f:
        return f.read()


def write_telemetry_config(path, telemetry_port, mqtt_host, mqtt_port, mqtt_user, mqtt_password):
    cfg = {
        "host": "0.0.0.0",
        "port": telemetry_port,
        "log_level": "info",
        "json_log_enable": True,
        "namespace": "centryeye",
        "reliable_ack": False,
        "reliable_ack_sources": {"V": "mqtt", "alerts": "mqtt"},
        "rate_limit": {"enabled": False, "message_interval_time": 30, "message_limit": 1000},
        "records": {"V": ["mqtt"], "alerts": ["mqtt"], "errors": ["mqtt"], "connectivity": ["mqtt"]},
        "mqtt": {
            "broker": "%s:%d" % (mqtt_host, mqtt_port),
            "client_id": "fleet-telemetry",
            "username": mqtt_user,
            "password": mqtt_password,
            "topic_base": "telemetry",
            "qos": 1,
            "retained": False,
            "keep_alive_seconds": 30,
        },
        "tls": {
            "server_cert": "/etc/fleet-telemetry/certs/server.crt",
            "server_key": "/etc/fleet-telemetry/certs/server.key",
        },
    }
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2)
    _own(tmp, 0o600)
    os.replace(tmp, path)
