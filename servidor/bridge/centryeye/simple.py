"""Pantalla simple (modo informativo, como la pantalla del coche): ruta, avisos, conducción y música.

Los datos llegan por Fleet Telemetry (campos añadidos en FIELDS_VERSION 6). La ruta (RouteLine) es una polilínea
codificada (formato de Google); según el firmware llega tal cual o dentro de base64, y con 5 o 6 decimales: se prueban
las combinaciones y se queda la que cae cerca del coche o del destino.
"""
import base64
import math
import re
import time

TPMS_LOW_BAR = 2.5          # por debajo: «presión baja» (la recomendada suele ser 2,9 bar)
TIRES = (("tpms_fl", "delantero izquierdo"), ("tpms_fr", "delantero derecho"),
         ("tpms_rl", "trasero izquierdo"), ("tpms_rr", "trasero derecho"))

_route_cache = {}


def _decode_polyline(s, precision):
    pts, i, lat, lon, f = [], 0, 0, 0, 10.0 ** precision
    n = len(s)
    while i < n:
        vals = []
        for _ in range(2):
            shift = result = 0
            while True:
                if i >= n:
                    return None
                b = ord(s[i]) - 63
                i += 1
                if b < 0 or b > 63:
                    return None
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            vals.append(~(result >> 1) if result & 1 else result >> 1)
        lat += vals[0]
        lon += vals[1]
        pts.append((lat / f, lon / f))
    return pts


def _km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(min(1, math.sqrt(h)))


def decode_route(raw, near=()):
    """RouteLine → [[lat, lon], …] (como mucho 600 puntos), o [] si no se entiende."""
    if not raw or not isinstance(raw, str):
        return []
    key = (raw[:64], len(raw), tuple(round(x, 2) for p in near for x in p))
    if key in _route_cache:
        return _route_cache[key]
    cands = [raw.strip()]
    if re.fullmatch(r"[A-Za-z0-9+/=_-]{16,}", raw.strip()):
        try:
            b = base64.b64decode(raw.strip() + "=" * (-len(raw.strip()) % 4), altchars=b"-_" if "-" in raw or "_" in raw else None)
            txt = b.decode("latin-1")
            runs = re.findall(r"[\x3f-\x7e]{12,}", txt)       # el texto de la polilínea dentro del mensaje
            cands += sorted(runs, key=len, reverse=True)[:2]
        except (ValueError, TypeError):
            pass
    best = []
    for c in cands:
        for prec in (6, 5):
            pts = _decode_polyline(c, prec)
            if not pts or len(pts) < 2:
                continue
            if any(abs(a) > 90 or abs(b) > 180 for a, b in pts):
                continue
            if near:
                d = min(_km(pts[0], p) for p in near if p and p[0] is not None)
                d = min(d, min(_km(pts[-1], p) for p in near if p and p[0] is not None))
                if d > 150:
                    continue
            best = pts
            break
        if best:
            break
    if len(best) > 600:
        step = len(best) / 600.0
        best = [best[int(i * step)] for i in range(600)] + [best[-1]]
    out = [[round(a, 6), round(b, 6)] for a, b in best]
    if len(_route_cache) > 20:
        _route_cache.clear()
    _route_cache[key] = out
    return out


def _flag(v):
    """Avisos que llegan como texto/número/lista: ¿hay algo?"""
    if v is None:
        return False
    if isinstance(v, (list, tuple, dict)):
        return bool(v)
    t = str(v).strip().lower()
    return t not in ("", "0", "false", "none", "off", "no", "[]", "{}", "invalid")


def warnings(c, live):
    """Avisos como los de la pantalla del coche: icono, título, detalle y gravedad (0 info, 1 aviso, 2 grave)."""
    out = []
    low = [(name, c.get(k)) for k, name in TIRES if c.get(k) is not None and c.get(k) < TPMS_LOW_BAR]
    if _flag(c.get("tpms_hard")) or low or _flag(c.get("tpms_soft")):
        hard = _flag(c.get("tpms_hard")) or any(p < 2.0 for _, p in low)
        det = ", ".join("%s %.1f bar" % (n, p) for n, p in low).replace(".", ",") if low else \
            "El coche indica una presión de neumáticos incorrecta."
        out.append({"kind": "tpms", "sev": 2 if hard else 1, "title": "Presión de neumáticos baja" if low else
                    "Revisar la presión de los neumáticos", "detail": det[:1].upper() + det[1:]})
    if c.get("service_mode"):
        out.append({"kind": "service", "sev": 1, "title": "Modo servicio activo", "detail": "El coche está en modo servicio."})
    if _flag(c.get("fcw")):
        out.append({"kind": "fcw", "sev": 2, "title": "Aviso de colisión frontal", "detail": "El coche ha avisado de posible colisión."})
    a = live.get("alert")
    if a and a.get("link") == "/log/maint":
        out.append({"kind": "maint", "sev": 1, "title": a["title"], "detail": a.get("zone") or ""})
    elif a:
        out.append({"kind": "sentry", "sev": 2 if (a.get("severity") or 0) >= 2 else 1, "title": a["title"],
                    "detail": a.get("zone") or ""})
    if live.get("hazards"):
        out.append({"kind": "hazards", "sev": 1, "title": "Luces de emergencia encendidas", "detail": ""})
    if c.get("update_available"):
        out.append({"kind": "update", "sev": 0, "title": "Actualización de software disponible",
                    "detail": "Se puede instalar desde el coche."})
    return out


def _limit(v):
    if not v:
        return None
    return int(5 * round(v / 5.0))         # las señales van de 5 en 5 km/h


def _txt(v, prefix):
    return re.sub("^" + prefix, "", str(v)) if v not in (None, "") else None


def build(c, live, now=None):
    now = now or time.time()
    lat, lon = live.get("lat"), live.get("lon")
    near = []
    if lat is not None:
        near.append((lat, lon))
    if c.get("nav_lat") is not None:
        near.append((c["nav_lat"], c["nav_lon"]))
    nav = None
    if c.get("nav_dest") or c.get("nav_min") or c.get("nav_route"):
        mins = c.get("nav_min")
        nav = {"dest": c.get("nav_dest") or "Destino", "km": c.get("nav_km"), "min": mins,
               "eta": (now + mins * 60) if mins is not None else None, "soc": c.get("nav_soc"),
               "delay": c.get("nav_delay"), "lat": c.get("nav_lat"), "lon": c.get("nav_lon"),
               "route": decode_route(c.get("nav_route"), near)}
        if nav["km"] is not None and nav["km"] <= 0.05 and not nav["route"]:
            nav = None
    status = (_txt(c.get("media_status"), "MediaStatus") or "").lower()
    media = None
    if c.get("media_title") or c.get("media_artist"):
        media = {"title": c.get("media_title") or "", "artist": c.get("media_artist") or "", "album": c.get("media_album") or "",
                 "playing": status in ("playing", "play"), "dur": c.get("media_dur"), "pos": c.get("media_pos"),
                 "source": _txt(c.get("media_source"), "MediaSource")}
    turn = (_txt(c.get("turn"), "TurnSignalState") or "").lower()
    return {
        "nav": nav, "media": media, "warnings": warnings(c, live),
        "cruise": round(c["cruise"]) if c.get("cruise") else None, "limit": _limit(c.get("speed_limit")),
        "turn": "left" if "left" in turn else "right" if "right" in turn else "both" if "both" in turn else None,
        "high_beams": bool(c.get("high_beams")), "fan": c.get("fan"), "hvac_auto": _flag(c.get("hvac_auto")),
        "rear_defrost": bool(c.get("rear_defrost")), "volume": c.get("volume"), "temp_r": c.get("temp_set_r"),
    }
