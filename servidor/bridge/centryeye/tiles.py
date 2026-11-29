"""Teselas de mapa de OpenStreetMap a través del servidor, con caché en disco.

Así el móvil y el navegador no dependen de servicios de mapas con clave, y se cumple la
política de uso de OSM: identificación de la aplicación, caché local y pocas conexiones.
"""
import logging
import os
import threading
import time
import urllib.error
import urllib.request

log = logging.getLogger("tiles")

SOURCE = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
UA = "SentryEye-Bridge/1.1 (self-hosted personal car logbook)"
MAX_AGE = 30 * 86400
MAX_ZOOM = 19


class TileCache:
    def __init__(self, data_dir, fetch=None):
        self.dir = os.path.join(data_dir, "tiles")
        self.fetch = fetch or self._fetch
        self._sem = threading.BoundedSemaphore(2)   # OSM pide como máximo 2 conexiones

    @staticmethod
    def valid(z, x, y):
        return 0 <= z <= MAX_ZOOM and 0 <= x < 2 ** z and 0 <= y < 2 ** z

    def get(self, z, x, y):
        """Devuelve los bytes PNG o None si no se puede obtener."""
        if not self.valid(z, x, y):
            return None
        path = os.path.join(self.dir, str(z), str(x), "%d.png" % y)
        cached = None
        if os.path.isfile(path):
            with open(path, "rb") as f:
                cached = f.read()
            if time.time() - os.path.getmtime(path) < MAX_AGE:
                return cached
        with self._sem:
            try:
                data = self.fetch(z, x, y)
            except Exception as e:
                log.warning("Tesela %d/%d/%d no disponible: %s", z, x, y, e)
                return cached  # mejor una copia vieja que nada
        if not data or not data.startswith(b"\x89PNG"):
            return cached
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
        return data

    @staticmethod
    def _fetch(z, x, y):
        req = urllib.request.Request(SOURCE.format(z=z, x=x, y=y), headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=12) as r:
            return r.read()
