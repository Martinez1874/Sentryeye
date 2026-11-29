"""Direcciones a partir de coordenadas (OpenStreetMap Nominatim), en segundo plano y con caché.

Respeta la política de Nominatim: máximo 1 petición por segundo e identificación de la aplicación.
"""
import json
import logging
import queue
import threading
import time
import urllib.parse
import urllib.request

from .logbook import haversine_km

log = logging.getLogger("geocode")

URL = "https://nominatim.openstreetmap.org/reverse"
UA = "SentryEye-Bridge/1.0 (self-hosted personal logbook)"
NEAR_M = 40.0


def short_name(a):
    """Nombre corto: «Calle 12, Ciudad» o el nombre del sitio."""
    if not a:
        return "—"
    if a.get("name") and a.get("name") != a.get("road"):
        base = a["name"]
    else:
        base = " ".join(x for x in (a.get("road"), a.get("house_number")) if x) or (a.get("display_name") or "—").split(",")[0]
    city = a.get("city")
    return "%s, %s" % (base, city) if city and city not in base else base


class Geocoder:
    def __init__(self, logbook, enabled=True, fetch=None):
        self.lb = logbook
        self.enabled = enabled
        self.fetch = fetch or self._fetch
        self.q = queue.Queue()
        self._last = 0.0
        self.worker = None

    def start(self):
        self.worker = threading.Thread(target=self._run, name="geocode", daemon=True)
        self.worker.start()

    def cached(self, lat, lon):
        d = 0.0006  # ~60 m
        rows = self.lb.q("SELECT * FROM addresses WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?",
                         (lat - d, lat + d, lon - d, lon + d))
        best = None
        for r in rows:
            m = haversine_km(lat, lon, r["lat"], r["lon"]) * 1000
            if m <= NEAR_M and (best is None or m < best[0]):
                best = (m, r)
        return best[1]["id"] if best else None

    def assign(self, table, row_id, column, lat, lon):
        """Pone la dirección en table.column; si no está en caché, la busca en segundo plano."""
        if lat is None or lon is None:
            return
        aid = self.cached(lat, lon)
        if aid:
            self.lb.ex("UPDATE %s SET %s=? WHERE id=?" % (table, column), (aid, row_id))
        elif self.enabled:
            self.q.put((table, row_id, column, lat, lon))

    def place(self, lat, lon):
        """Nombre corto del sitio donde está el coche; si no está en caché lo pide en segundo plano (como mucho 1/min)."""
        if lat is None or lon is None:
            return None
        aid = self.cached(lat, lon)
        if aid:
            return short_name(self.lb.one("SELECT * FROM addresses WHERE id=?", (aid,)))
        now = time.time()
        if self.enabled and now - getattr(self, "_place_at", 0) > 60:
            self._place_at = now
            self.q.put((None, None, None, lat, lon))
        return None

    def _run(self):
        while True:
            table, rid, col, lat, lon = self.q.get()
            try:
                aid = self.cached(lat, lon) or self.resolve(lat, lon)
                if aid and table:
                    self.lb.ex("UPDATE %s SET %s=? WHERE id=?" % (table, col), (aid, rid))
            except Exception as e:
                log.warning("Geocodificación fallida (%s, %s): %s", lat, lon, e)

    def resolve(self, lat, lon):
        wait = 1.1 - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.time()
        js = self.fetch(lat, lon)
        if not js or "error" in js:
            return None
        a = js.get("address") or {}
        row = {
            "display_name": js.get("display_name"),
            "name": js.get("name") or a.get("amenity") or a.get("shop") or a.get("building"),
            "road": a.get("road") or a.get("pedestrian") or a.get("footway"),
            "house_number": a.get("house_number"),
            "city": a.get("city") or a.get("town") or a.get("village") or a.get("municipality"),
            "postcode": a.get("postcode"), "state": a.get("state"), "country": a.get("country"),
            "lat": lat, "lon": lon, "source": "osm",
        }
        return self.lb.insert("addresses", row)

    @staticmethod
    def _fetch(lat, lon):
        q = urllib.parse.urlencode({"format": "jsonv2", "lat": "%.6f" % lat, "lon": "%.6f" % lon,
                                    "zoom": 18, "addressdetails": 1, "accept-language": "es"})
        req = urllib.request.Request(URL + "?" + q, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8"))
