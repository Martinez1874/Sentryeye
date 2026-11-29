"""Supercargadores de Tesla cercanos sin despertar el coche.

Fuente principal: el mapa oficial de tesla.com («Dónde estamos»): el listado de ubicaciones
(/cua-api/tesla-locations) y, para los más cercanos, la ficha de cada uno (/cua-api/tesla-location?id=…).
Tesla a veces rechaza las descargas automáticas: entonces se usa el listado público de supercharge.info.
Todo se guarda en data/ y se renueva una vez por semana. Si el coche está despierto, la API del coche da
además las plazas libres en ese momento (se combinan en logweb).
"""
import json
import logging
import math
import re
import os
import threading
import time
import urllib.request

log = logging.getLogger("superchargers")

URL = "https://supercharge.info/service/supercharge/allSites"
TESLA_LIST = "https://www.tesla.com/cua-api/tesla-locations?translate=es_ES&usetrt=true"
TESLA_ONE = "https://www.tesla.com/cua-api/tesla-location?id=%s&translate=es_ES&usetrt=true"
TESLA_PAGE = "https://www.tesla.com/es_ES/findus/location/supercharger/%s"
BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/130.0 Safari/537.36",
           "Accept": "application/json, text/plain, */*", "Accept-Language": "es-ES,es;q=0.9",
           "Referer": "https://www.tesla.com/es_ES/findus"}
UA = "SentryEye/2.7 (servidor personal; listado de supercargadores cercanos)"
MAX_AGE = 7 * 86400
RETRY = 6 * 3600


def km_between(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(min(1.0, a)))


class Superchargers:
    def __init__(self, data_dir, fetch=None, enabled=True, tesla_fetch=None):
        self.path = os.path.join(data_dir, "superchargers.json")
        self.details_path = os.path.join(data_dir, "superchargers-tesla.json")
        self.fetch = fetch or self._fetch
        # en las pruebas, sin red: solo la fuente que se pase
        self.tesla_fetch = tesla_fetch if tesla_fetch is not None else (self._tesla_get if fetch is None else None)
        self._details = None
        self.source = None
        self.enabled = enabled
        self._lock = threading.Lock()
        self._sites = None
        self._loaded_at = 0
        self._last_try = 0
        self._busy = False

    # ---------- datos ----------

    @staticmethod
    def _fetch():
        req = urllib.request.Request(URL, headers={"User-Agent": UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))

    @staticmethod
    def _tesla_get(url):
        req = urllib.request.Request(url, headers=BROWSER)
        with urllib.request.urlopen(req, timeout=12 if "tesla-location?" in url else 60) as r:
            body = r.read().decode("utf-8", "replace")
        if not body.lstrip().startswith(("[", "{")):
            raise ValueError("tesla.com no ha devuelto datos (probablemente bloqueo de descargas automáticas)")
        return json.loads(body)

    @staticmethod
    def _slim_tesla(raw):
        if isinstance(raw, dict):
            raw = raw.get("locations") or raw.get("data") or list(raw.values())
        out = []
        for s in raw or []:
            if not isinstance(s, dict):
                continue
            types = s.get("location_type") or []
            types = [types] if isinstance(types, str) else types
            if "supercharger" not in [str(t).lower() for t in types] or str(s.get("open_soon", "0")) == "1":
                continue
            try:
                lat, lon = float(s["latitude"]), float(s["longitude"])
            except (KeyError, TypeError, ValueError):
                continue
            lid = s.get("location_id") or ""
            out.append({"name": s.get("title") or _pretty_id(lid), "lat": lat, "lon": lon, "stalls": None, "kw": None,
                        "status": "OPEN", "city": None, "street": None, "other": False, "tesla_id": lid,
                        "url": TESLA_PAGE % lid if lid else None})
        return out

    @staticmethod
    def _slim(raw):
        out = []
        for s in raw or []:
            g = s.get("gps") or {}
            st = (s.get("status") or "").upper()
            if g.get("latitude") is None or st not in ("OPEN", "CLOSED_TEMP", "EXPANDING"):
                continue
            a = s.get("address") or {}
            out.append({"name": s.get("name") or "Supercargador", "lat": g["latitude"], "lon": g["longitude"],
                        "stalls": s.get("stallCount"), "kw": s.get("powerKilowatt"), "status": st,
                        "city": a.get("city"), "street": a.get("street"), "other": bool(s.get("otherEVs"))})
        return out

    def _load(self):
        if self._sites is not None:
            return
        if os.path.isfile(self.path):
            try:
                with open(self.path) as f:
                    d = json.load(f)
                self._sites, self._loaded_at = d.get("sites") or [], d.get("ts") or 0
                self.source = d.get("source") or "supercharge.info"
            except (OSError, ValueError) as e:
                log.warning("No se pudo leer %s: %s", self.path, e)

    def refresh(self):
        """Descarga el listado (en segundo plano; la primera vez tarda unos segundos): tesla.com y, si no, supercharge.info."""
        try:
            sites, source = None, None
            if self.tesla_fetch:
                try:
                    sites = self._slim_tesla(self.tesla_fetch(TESLA_LIST))
                    if len(sites) < 100:
                        raise ValueError("listado de tesla.com incompleto (%d)" % len(sites))
                    source = "tesla"
                except Exception as e:
                    log.warning("Supercargadores de tesla.com no disponibles (%s): uso supercharge.info", e)
                    sites = None
            if sites is None:
                sites = self._slim(self.fetch())
                source = "supercharge.info"
            if len(sites) < 100:
                raise ValueError("listado incompleto (%d)" % len(sites))
            tmp = self.path + ".tmp"
            with open(tmp, "w") as f:
                json.dump({"ts": time.time(), "source": source, "sites": sites}, f, separators=(",", ":"))
            os.replace(tmp, self.path)
            with self._lock:
                self._sites, self._loaded_at, self.source = sites, time.time(), source
            log.info("Supercargadores actualizados (%s): %d", source, len(sites))
        except Exception as e:
            log.warning("No se pudo descargar el listado de supercargadores: %s", e)
        finally:
            self._busy = False

    def _maybe_refresh(self, wait=False):
        now = time.time()
        if not self.enabled or self._busy or now - self._loaded_at < MAX_AGE or now - self._last_try < (5 if wait else RETRY):
            return
        self._last_try = now
        self._busy = True
        if wait:
            self.refresh()
        else:
            threading.Thread(target=self.refresh, name="superchargers", daemon=True).start()

    def ready(self):
        with self._lock:
            self._load()
        return bool(self._sites)

    def nearest(self, lat, lon, n=8, max_km=300):
        with self._lock:
            self._load()
        # sin copia aún: se descarga ahora (una sola vez); con copia vieja: se actualiza en segundo plano
        self._maybe_refresh(wait=not self._sites)
        sites = self._sites or []
        res = []
        for s in sites:
            if abs(s["lat"] - lat) > 4 or abs(s["lon"] - lon) > 6:
                continue
            d = km_between(lat, lon, s["lat"], s["lon"])
            if d <= max_km:
                res.append((d, s))
        res.sort(key=lambda x: x[0])
        out = [dict(s, km=round(d, 1)) for d, s in res[:n]]
        for s in out:
            if s.get("tesla_id"):
                s.update(self.detail(s["tesla_id"]))
        return out

    # ---------- ficha de cada supercargador en tesla.com (nombre, dirección, puntos y potencia) ----------

    def _load_details(self):
        if self._details is None:
            self._details = {}
            if os.path.isfile(self.details_path):
                try:
                    with open(self.details_path) as f:
                        self._details = json.load(f)
                except (OSError, ValueError):
                    self._details = {}

    def detail(self, lid):
        with self._lock:
            self._load_details()
            d = self._details.get(lid)
        if d and time.time() - d.get("ts", 0) < 30 * 86400:
            return d["info"]
        if not self.tesla_fetch or (d and time.time() - d.get("ts", 0) < 86400):
            return (d or {}).get("info") or {}
        info = {}
        try:
            info = parse_tesla_detail(self.tesla_fetch(TESLA_ONE % urllib.request.quote(lid)))
        except Exception as e:
            log.info("Ficha de %s no disponible en tesla.com: %s", lid, e)
        with self._lock:
            self._details[lid] = {"ts": time.time(), "info": info}
            try:
                tmp = self.details_path + ".tmp"
                with open(tmp, "w") as f:
                    json.dump(self._details, f, separators=(",", ":"))
                os.replace(tmp, self.details_path)
            except OSError:
                pass
        return info


def _pretty_id(lid):
    """«madridsupercharger» → «Madrid» (si tesla.com no da el nombre)."""
    t = re.sub(r"supercharger$", "", lid or "", flags=re.I).replace("-", " ").replace("_", " ").strip()
    t = re.sub(r"(\d+)$", r" \1", t).strip()
    return (t[:1].upper() + t[1:]) if t else "Supercargador"


def _text(v):
    return re.sub(r"<[^>]+>", " ", v if isinstance(v, str) else "").replace("&nbsp;", " ").strip()


def parse_tesla_detail(raw):
    """Saca de la ficha de tesla.com el nombre, la dirección, los puntos de carga y la potencia, buscando con
    tolerancia porque Tesla cambia los nombres de los campos."""
    if isinstance(raw, list):
        raw = raw[0] if raw else {}
    d = raw.get("data") if isinstance(raw.get("data"), dict) else raw
    info = {}
    for k in ("title", "common_name", "name", "location_name"):
        if d.get(k):
            info["name"] = _text(d[k])
            break
    addr = [_text(d.get(k)) for k in ("address_line_1", "address", "address_line_2") if d.get(k)]
    if addr:
        info["street"] = ", ".join(a for a in addr if a)
    if d.get("city"):
        info["city"] = _text(d["city"])
    blob = " ".join(_text(v) for v in d.values() if isinstance(v, str))
    m = re.search(r"(\d{1,3})\s*(?:puntos? de carga|supercargadores?|superchargers?|stalls?|cargadores?)", blob, re.I)
    if m:
        info["stalls"] = int(m.group(1))
    m = re.search(r"(\d{2,3})\s*kW", blob, re.I)
    if m:
        info["kw"] = int(m.group(1))
    return info
