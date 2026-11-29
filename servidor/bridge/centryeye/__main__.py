"""Arranque: python -m centryeye  (SentryEye: monitorización y avisos, todo por un solo puerto)"""
import json
import logging
import os
import signal
import sys
import threading

from .app import Bridge, VERSION, PRODUCT
from .front import FrontDoor
from .web import Web


def main():
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO").upper(),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    log = logging.getLogger("centryeye")
    data_dir = os.environ.get("DATA_DIR", "/data")
    saved = {}
    try:   # lo que se configuró en el asistente de instalación
        with open(os.path.join(data_dir, "settings.json")) as f:
            saved = json.load(f)
    except (OSError, ValueError):
        pass
    host = os.environ.get("PUBLIC_HOSTNAME", "").strip() or ((saved.get("hostname") or "") if saved.get("setup_done") else "")
    tele_host = os.environ.get("TELEMETRY_HOSTNAME", "").strip() or saved.get("telemetry_hostname") or ""
    if not host:
        log.warning("Sin dirección todavía: abre http://IP-DEL-SERVIDOR:%s en tu red para el asistente de instalación",
                    os.environ.get("PUBLIC_PORT", "6333"))
    port = int(os.environ.get("PUBLIC_PORT", "6333"))
    tele = os.environ.get("TELEMETRY_INTERNAL", "telemetry:4443").rsplit(":", 1)
    bridge = Bridge(data_dir, host,
                    telemetry_port=int(tele[1]),
                    mqtt_public_host=os.environ.get("MQTT_PUBLIC_HOST", "bridge"),
                    public_port=port, telemetry_host=tele_host)
    bridge.start()
    # servidor web interno (no se publica): lo alimenta la puerta única
    web = Web(bridge, port=int(os.environ.get("HTTP_PORT", "8787")),
              ping_seconds=int(os.environ.get("PING_SECONDS", "45")))
    web.start()
    front = FrontDoor(bridge, web, port=port, telemetry_addr=(tele[0], int(tele[1])),
                      cert=os.environ.get("TLS_CERT") or None, key=os.environ.get("TLS_KEY") or None)
    bridge.front = front
    front.start()
    log.info("%s %s · todo por el puerto %d · dominio %s · el coche usa %s",
             PRODUCT, VERSION, port, host or "(sin configurar)", bridge.telemetry_host or "—")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    stop.wait()
    bridge.save_state()
    sys.exit(0)


if __name__ == "__main__":
    main()
