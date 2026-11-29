"""Consultas y cálculos para los paneles (resumen, viajes, cargas, batería, estadísticas…)."""
import time

from .geocode import short_name

IDLE_MIN_H = 6.0


def _addr(lb, aid):
    if not aid:
        return None
    return lb.one("SELECT * FROM addresses WHERE id=?", (aid,))


def place(lb, address_id, geofence_id=None, lat=None, lon=None):
    if geofence_id:
        g = lb.one("SELECT name FROM geofences WHERE id=?", (geofence_id,))
        if g and g["name"]:
            return g["name"]
    a = _addr(lb, address_id)
    if a:
        return short_name(a)
    if lat is not None and lon is not None:
        return "%.4f, %.4f" % (lat, lon)
    return "—"


def cars(lb):
    return lb.q("SELECT * FROM cars ORDER BY id")


def default_car(lb, vin=None):
    if vin:
        r = lb.one("SELECT id FROM cars WHERE vin=?", (vin,))
        if r:
            return r["id"]
    r = lb.one("SELECT car_id, COUNT(*) n FROM drives GROUP BY car_id ORDER BY n DESC LIMIT 1")
    if r:
        return r["car_id"]
    r = lb.one("SELECT id FROM cars ORDER BY id LIMIT 1")
    return r["id"] if r else None


def drive_energy(d, eff):
    if d.get("energy_kwh") is not None:
        return d["energy_kwh"]
    if eff and d.get("start_rated_km") is not None and d.get("end_rated_km") is not None:
        return max(0.0, d["start_rated_km"] - d["end_rated_km"]) * eff
    return None


def _drive_row(lb, d, eff):
    e = drive_energy(d, eff)
    dist = d.get("distance") or 0
    return {
        "id": d["id"], "start": d["start_ts"], "end": d["end_ts"], "duration": d["duration_min"],
        "distance": dist, "energy": e, "wh_km": (e * 1000 / dist) if (e and dist > 0.5) else None,
        "from": place(lb, d["start_address_id"], d["start_geofence_id"], d["start_lat"], d["start_lon"]),
        "to": place(lb, d["end_address_id"], d["end_geofence_id"], d["end_lat"], d["end_lon"]),
        "soc_start": d["start_soc"], "soc_end": d["end_soc"], "speed_max": d["speed_max"],
        "temp": d["outside_temp_avg"], "power_max": d["power_max"],
        "avg_speed": (dist / (d["duration_min"] / 60.0)) if d.get("duration_min") else None,
        "source": d["source"],
    }


def drives(lb, car, limit=50, offset=0, month=None):
    eff = lb.efficiency(car)
    where, args = "car_id=? AND end_ts IS NOT NULL", [car]
    if month:
        where += " AND strftime('%Y-%m', start_ts, 'unixepoch', 'localtime') = ?"
        args.append(month)
    rows = lb.q("SELECT * FROM drives WHERE %s ORDER BY start_ts DESC LIMIT ? OFFSET ?" % where, args + [limit, offset])
    total = lb.one("SELECT COUNT(*) n, SUM(distance) km FROM drives WHERE %s" % where, args)
    return [_drive_row(lb, d, eff) for d in rows], total


def _downsample(rows, n=1500):
    if len(rows) <= n:
        return rows
    step = len(rows) / float(n)
    return [rows[int(i * step)] for i in range(n)] + [rows[-1]]


def drive_detail(lb, did):
    d = lb.one("SELECT * FROM drives WHERE id=?", (did,))
    if not d:
        return None
    eff = lb.efficiency(d["car_id"])
    pts = lb.q("""SELECT ts, lat, lon, speed, power, battery_level, rated_km, ideal_km, est_km, usable_soc, elevation, odometer,
                         outside_temp, inside_temp, temp_driver, temp_passenger, climate, fan, bat_heater,
                         tpms_fl, tpms_fr, tpms_rl, tpms_rr
                  FROM positions WHERE drive_id=? ORDER BY ts""", (did,))
    pts = _downsample(pts)
    row = _drive_row(lb, d, eff)
    row.update({
        "car_id": d["car_id"], "start_km": d["start_km"], "end_km": d["end_km"],
        "range_start": d["start_rated_km"], "range_end": d["end_rated_km"], "inside_temp": d["inside_temp_avg"],
        "power_min": d["power_min"], "ascent": d["ascent"], "descent": d["descent"],
        "route": [[p["lat"], p["lon"]] for p in pts if p["lat"] is not None],
        "series": {
            "t": [p["ts"] for p in pts],
            "speed": [p["speed"] for p in pts], "power": [p["power"] for p in pts],
            "lat": [p["lat"] for p in pts], "lon": [p["lon"] for p in pts],
            "soc": [p["battery_level"] for p in pts], "elevation": [p["elevation"] for p in pts],
            **{k: [p[k] for p in pts] for k in ("rated_km", "ideal_km", "est_km", "usable_soc", "outside_temp", "inside_temp", "odometer",
                                               "temp_driver", "temp_passenger", "climate", "fan", "bat_heater",
                                               "tpms_fl", "tpms_fr", "tpms_rl", "tpms_rr")},
        },
    })
    nb = lb.one("SELECT (SELECT id FROM drives WHERE car_id=? AND start_ts<? ORDER BY start_ts DESC LIMIT 1) prev,"
                " (SELECT id FROM drives WHERE car_id=? AND start_ts>? ORDER BY start_ts LIMIT 1) next",
                (d["car_id"], d["start_ts"], d["car_id"], d["start_ts"]))
    row.update(nb)
    return row


def _charge_row(lb, c):
    return {
        "id": c["id"], "start": c["start_ts"], "end": c["end_ts"], "duration": c["duration_min"],
        "energy": c["energy_added"], "used": c["energy_used"], "cost": c["cost"], "fast": bool(c["fast"]),
        "kind": charge_kind(c["charger_type"], c["fast"]),
        "type": CHARGE_KINDS[charge_kind(c["charger_type"], c["fast"])][0],
        "soc_start": c["start_soc"], "soc_end": c["end_soc"], "max_power": c["max_power"],
        "range_added": (c["end_rated_km"] - c["start_rated_km"]) if c["end_rated_km"] is not None and c["start_rated_km"] is not None else None,
        "place": place(lb, c["address_id"], c["geofence_id"], c["lat"], c["lon"]), "temp": c["outside_temp_avg"],
        "lat": c["lat"], "lon": c["lon"], "source": c["source"],
        "efficiency": (c["energy_added"] / c["energy_used"] * 100) if c["energy_added"] and c["energy_used"] else None,
    }


def charges(lb, car, limit=50, offset=0, month=None):
    where, args = "car_id=? AND end_ts IS NOT NULL", [car]
    if month:
        where += " AND strftime('%Y-%m', start_ts, 'unixepoch', 'localtime') = ?"
        args.append(month)
    rows = lb.q("SELECT * FROM charging_processes WHERE %s ORDER BY start_ts DESC LIMIT ? OFFSET ?" % where,
                args + [limit, offset])
    total = lb.one("SELECT COUNT(*) n, SUM(energy_added) kwh, SUM(cost) cost FROM charging_processes WHERE %s" % where, args)
    return [_charge_row(lb, c) for c in rows], total


def charge_detail(lb, cid):
    c = lb.one("SELECT * FROM charging_processes WHERE id=?", (cid,))
    if not c:
        return None
    row = _charge_row(lb, c)
    pts = lb.q("SELECT ts, battery_level, power, energy_added, voltage, current, rated_km FROM charges WHERE cp_id=? ORDER BY ts",
               (cid,))
    row["car_id"] = c["car_id"]
    row["series"] = {k: [p[k] for p in pts] for k in ("ts", "battery_level", "power", "energy_added", "voltage", "current")}
    nb = lb.one("SELECT (SELECT id FROM charging_processes WHERE car_id=? AND start_ts<? ORDER BY start_ts DESC LIMIT 1) prev,"
                " (SELECT id FROM charging_processes WHERE car_id=? AND start_ts>? ORDER BY start_ts LIMIT 1) next",
                (c["car_id"], c["start_ts"], c["car_id"], c["start_ts"]))
    row.update(nb)
    return row


def battery(lb, car):
    """Salud de batería: autonomía al 100 % estimada tras cada carga."""
    eff = lb.efficiency(car)
    rows = lb.q("""SELECT end_ts ts, end_rated_km r, end_soc s FROM charging_processes
                   WHERE car_id=? AND end_soc >= 40 AND end_rated_km IS NOT NULL AND end_ts IS NOT NULL
                   ORDER BY end_ts""", (car,))
    pts = [{"ts": r["ts"], "range100": r["r"] / r["s"] * 100.0} for r in rows if r["s"]]
    out = {"points": pts, "efficiency": eff, "capacity_now": None, "capacity_new": None, "range_now": None,
           "range_new": None, "degradation": None}
    if pts:
        first = sorted(p["range100"] for p in pts[: max(3, min(15, len(pts) // 10 or 3))])
        last = sorted(p["range100"] for p in pts[-10:])
        out["range_new"] = first[-1]
        out["range_now"] = last[len(last) // 2]
        out["degradation"] = max(0.0, (1 - out["range_now"] / out["range_new"]) * 100) if out["range_new"] else None
        if eff:
            out["capacity_new"] = out["range_new"] * eff
            out["capacity_now"] = out["range_now"] * eff
    nominal = lb.one("SELECT nominal_full_kwh FROM battery_snapshots WHERE car_id=? AND nominal_full_kwh IS NOT NULL "
                     "ORDER BY ts DESC LIMIT 1", (car,))
    if nominal:
        out["nominal_full_kwh"] = nominal["nominal_full_kwh"]
    tot = lb.one("""SELECT SUM(energy_added) kwh, SUM(CASE WHEN fast=1 THEN energy_added ELSE 0 END) dc,
                    COUNT(*) n, SUM(cost) cost FROM charging_processes WHERE car_id=?""", (car,))
    out.update({"charged_kwh": tot["kwh"], "dc_kwh": tot["dc"], "charges": tot["n"], "cost": tot["cost"]})
    km = lb.one("SELECT MAX(end_km) - MIN(start_km) km, SUM(distance) d FROM drives WHERE car_id=?", (car,))
    out["km"] = km["d"]
    out["cycles"] = (tot["kwh"] / out["capacity_new"]) if tot["kwh"] and out.get("capacity_new") else None
    # nivel de carga diario (mín./máx.) para la gráfica
    out["soc_daily"] = lb.q("""
        SELECT date(ts, 'unixepoch', 'localtime') d, MIN(soc) lo, MAX(soc) hi FROM (
            SELECT ts, battery_level soc FROM positions WHERE car_id=? AND battery_level IS NOT NULL AND ts > ?
            UNION ALL SELECT ts, soc FROM battery_snapshots WHERE car_id=? AND ts > ?)
        GROUP BY d ORDER BY d""", (car, time.time() - 365 * 86400, car, time.time() - 365 * 86400))
    return out


def vampire(lb, car, limit=100):
    """Pérdidas con el coche parado (≥ 6 h sin viajes ni cargas)."""
    eff = lb.efficiency(car)
    acts = lb.q("""SELECT 'd' k, start_ts s, end_ts e, start_rated_km rs, end_rated_km re, start_soc ss, end_soc se
                   FROM drives WHERE car_id=? AND end_ts IS NOT NULL
                   UNION ALL
                   SELECT 'c', start_ts, end_ts, start_rated_km, end_rated_km, start_soc, end_soc
                   FROM charging_processes WHERE car_id=? AND end_ts IS NOT NULL
                   ORDER BY s""", (car, car))
    out = []
    for a, b in zip(acts, acts[1:]):
        hours = (b["s"] - a["e"]) / 3600.0
        if hours < IDLE_MIN_H or a["re"] is None or b["rs"] is None:
            continue
        lost_km = a["re"] - b["rs"]
        if lost_km < -2:  # subió: probablemente hubo una carga no registrada
            continue
        lost_km = max(0.0, lost_km)
        soc_lost = (a["se"] - b["ss"]) if a["se"] is not None and b["ss"] is not None else None
        kwh = lost_km * eff if eff else None
        asleep = lb.one("""SELECT SUM(MIN(COALESCE(end_ts, ?), ?) - MAX(start_ts, ?)) t FROM states
                           WHERE car_id=? AND state='asleep' AND start_ts < ? AND COALESCE(end_ts, ?) > ?""",
                        (b["s"], b["s"], a["e"], car, b["s"], b["s"], a["e"]))
        out.append({"start": a["e"], "end": b["s"], "hours": hours, "km": lost_km, "soc": soc_lost, "kwh": kwh,
                    "w": (kwh * 1000 / hours) if kwh is not None else None,
                    "km_day": lost_km / hours * 24,
                    "asleep_pct": (asleep["t"] / (hours * 3600) * 100) if asleep and asleep["t"] else None})
    out.reverse()
    return out[:limit]


def monthly(lb, car):
    eff = lb.efficiency(car)
    d = {r["m"]: r for r in lb.q("""
        SELECT strftime('%Y-%m', start_ts, 'unixepoch', 'localtime') m, COUNT(*) n, SUM(distance) km,
               SUM(duration_min) min, SUM(CASE WHEN energy_kwh IS NOT NULL THEN energy_kwh
                   ELSE MAX(0, start_rated_km - end_rated_km) * ? END) kwh,
               AVG(outside_temp_avg) temp
        FROM drives WHERE car_id=? AND end_ts IS NOT NULL GROUP BY m""", (eff or 0, car))}
    c = {r["m"]: r for r in lb.q("""
        SELECT strftime('%Y-%m', start_ts, 'unixepoch', 'localtime') m, COUNT(*) n, SUM(energy_added) kwh,
               SUM(CASE WHEN fast=1 THEN energy_added ELSE 0 END) dc, SUM(cost) cost, SUM(duration_min) min
        FROM charging_processes WHERE car_id=? AND end_ts IS NOT NULL GROUP BY m""", (car,))}
    out = []
    for m in sorted(set(d) | set(c), reverse=True):
        dd, cc = d.get(m, {}), c.get(m, {})
        km = dd.get("km") or 0
        kwh = dd.get("kwh") if eff else None
        out.append({"month": m, "drives": dd.get("n") or 0, "km": km, "hours": (dd.get("min") or 0) / 60.0,
                    "kwh_used": kwh, "wh_km": (kwh * 1000 / km) if kwh and km > 1 else None, "temp": dd.get("temp"),
                    "charges": cc.get("n") or 0, "kwh_added": cc.get("kwh"), "dc_kwh": cc.get("dc"),
                    "cost": cc.get("cost"),
                    "cost_100km": (cc["cost"] / km * 100) if cc.get("cost") and km > 1 else None})
    return out


def updates(lb, car):
    rows = lb.q("SELECT * FROM updates WHERE car_id=? ORDER BY start_ts DESC", (car,))
    for i, r in enumerate(rows):
        nxt = rows[i - 1]["start_ts"] if i > 0 else time.time()
        r["days"] = (nxt - r["start_ts"]) / 86400.0
    return rows


def states_range(lb, car, t0, t1):
    """Estados entre t0 y t1 (recortados al intervalo y a «ahora»): tramos y totales."""
    now = time.time()
    t1c = min(t1, now)
    segs = []
    for r in lb.q("""SELECT state, start_ts s, COALESCE(end_ts, ?) e FROM states
                     WHERE car_id=? AND COALESCE(end_ts, ?) > ? AND start_ts < ? ORDER BY start_ts""",
                  (now, car, now, t0, t1c)):
        segs.append({"state": r["state"], "s": max(r["s"], t0), "e": min(r["e"], t1c)})
    for tbl, st in (("drives", "driving"), ("charging_processes", "charging")):
        for r in lb.q("SELECT start_ts s, COALESCE(end_ts, ?) e FROM %s WHERE car_id=? AND COALESCE(end_ts, ?) > ? AND start_ts < ?" % tbl,
                      (now, car, now, t0, t1c)):
            segs.append({"state": st, "s": max(r["s"], t0), "e": min(r["e"], t1c)})
    segs = [g for g in segs if g["e"] > g["s"]]
    segs.sort(key=lambda g: (g["s"], g["state"] in ("driving", "charging")))
    tot = {}
    for g in segs:
        tot[g["state"]] = tot.get(g["state"], 0) + g["e"] - g["s"]
    return {"segments": segs, "totals": tot, "span": max(1.0, t1c - t0)}


def states(lb, car, days=30):
    since = time.time() - days * 86400
    rows = lb.q("""SELECT state, MAX(start_ts, ?) s, COALESCE(end_ts, ?) e FROM states
                   WHERE car_id=? AND COALESCE(end_ts, ?) > ? ORDER BY start_ts""",
                (since, time.time(), car, time.time(), since))
    tot = {}
    for r in rows:
        tot[r["state"]] = tot.get(r["state"], 0) + max(0, r["e"] - r["s"])
    drive_t = lb.one("SELECT SUM(MIN(end_ts, ?) - MAX(start_ts, ?)) t FROM drives WHERE car_id=? AND end_ts > ?",
                     (time.time(), since, car, since))["t"] or 0
    charge_t = lb.one("SELECT SUM(MIN(end_ts, ?) - MAX(start_ts, ?)) t FROM charging_processes WHERE car_id=? AND end_ts > ?",
                      (time.time(), since, car, since))["t"] or 0
    return {"timeline": rows[-200:], "totals": tot, "driving": drive_t, "charging": charge_t, "span": days * 86400}


def places(lb, car, limit=25):
    dest = lb.q("""SELECT end_address_id a, end_geofence_id g, AVG(end_lat) lat, AVG(end_lon) lon, COUNT(*) n,
                          MAX(end_ts) last
                   FROM drives WHERE car_id=? AND end_ts IS NOT NULL
                   GROUP BY COALESCE(end_geofence_id * -1, end_address_id, ROUND(end_lat, 3) || ',' || ROUND(end_lon, 3))
                   ORDER BY n DESC LIMIT ?""", (car, limit))
    for r in dest:
        r["name"] = place(lb, r["a"], r["g"], r["lat"], r["lon"])
    ch = lb.q("""SELECT address_id a, geofence_id g, AVG(lat) lat, AVG(lon) lon, COUNT(*) n, SUM(energy_added) kwh,
                        SUM(cost) cost, MAX(fast) fast,
                        GROUP_CONCAT(COALESCE(charger_type, '') || '~' || COALESCE(fast, 0), '|') types
                 FROM charging_processes WHERE car_id=? AND end_ts IS NOT NULL
                 GROUP BY COALESCE(geofence_id * -1, address_id, ROUND(lat, 3) || ',' || ROUND(lon, 3))
                 ORDER BY kwh DESC LIMIT ?""", (car, limit))
    for r in ch:
        r["name"] = place(lb, r["a"], r["g"], r["lat"], r["lon"])
        r["kind"] = pick_kind([charge_kind(t.rsplit("~", 1)[0], t.rsplit("~", 1)[-1] == "1")
                               for t in (r.pop("types") or "").split("|") if t]) if r.get("types") else ("dc" if r["fast"] else "ac")
    return {"destinations": dest, "charging": ch}


def pick_kind(kinds):
    """Categoría más repetida en un sitio de carga (si hay empate, la más rápida)."""
    order = list(CHARGE_KINDS)
    n = {}
    for k in kinds:
        n[k] = n.get(k, 0) + 1
    if not n:
        return "other"
    return sorted(n.items(), key=lambda kv: (-kv[1], order.index(kv[0])))[0][0]



def overview(lb, car, live=None):
    eff = lb.efficiency(car)
    now = time.time()
    month = time.strftime("%Y-%m", time.localtime(now))
    m = [x for x in monthly(lb, car) if x["month"] == month]
    last_drive = lb.one("SELECT * FROM drives WHERE car_id=? AND end_ts IS NOT NULL ORDER BY start_ts DESC LIMIT 1", (car,))
    last_charge = lb.one("SELECT * FROM charging_processes WHERE car_id=? AND end_ts IS NOT NULL ORDER BY start_ts DESC LIMIT 1",
                         (car,))
    tot = lb.one("SELECT COUNT(*) n, SUM(distance) km, MIN(start_ts) first FROM drives WHERE car_id=?", (car,))
    odo = lb.one("SELECT MAX(end_km) k FROM drives WHERE car_id=?", (car,))
    ver = lb.one("SELECT version FROM updates WHERE car_id=? ORDER BY start_ts DESC LIMIT 1", (car,))
    car_row = lb.one("SELECT * FROM cars WHERE id=?", (car,))
    bat = battery(lb, car)
    return {
        "car": car_row, "efficiency": eff, "month": m[0] if m else None,
        "last_drive": _drive_row(lb, last_drive, eff) if last_drive else None,
        "last_charge": _charge_row(lb, last_charge) if last_charge else None,
        "total_km": tot["km"], "total_drives": tot["n"], "since": tot["first"],
        "odometer": (live or {}).get("odometer") or odo["k"], "version": (live or {}).get("version") or (ver or {}).get("version"),
        "degradation": bat["degradation"], "range_now": bat["range_now"], "capacity_now": bat["capacity_now"],
        "live": live or {},
    }


# ---------------- panel principal con periodos ----------------

PERIODS = [("today", "Hoy"), ("yesterday", "Ayer"), ("7d", "7 días"), ("30d", "30 días"), ("6m", "6 meses"),
           ("12m", "12 meses"), ("all", "Todo")]
PETROL_L_100KM = 6.5         # coche de gasolina equivalente
CO2_KG_L = 2.31              # kg CO2 por litro de gasolina
GRID_KG_KWH = 0.10           # kg CO2 por kWh de la red eléctrica española (aprox.)


def _midnight(ts):
    t = time.localtime(ts)
    return time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1))


def _add_months(ts, n):
    t = time.localtime(ts)
    y, m = t.tm_year, t.tm_mon + n
    while m > 12:
        y, m = y + 1, m - 12
    while m < 1:
        y, m = y - 1, m + 12
    return time.mktime((y, m, 1, 0, 0, 0, 0, 0, -1))


def period(r, now=None, first=None):
    """Devuelve (inicio, fin, inicio anterior, lista de cubos [(inicio, fin, etiqueta)])."""
    now = now or time.time()
    today = _midnight(now)
    if r == "today":
        t0, t1 = today, now
    elif r == "yesterday":
        t0, t1 = today - 86400, today
    elif r == "7d":
        t0, t1 = today - 6 * 86400, now
    elif r == "6m":
        t0, t1 = _add_months(today, -5), now
    elif r == "12m":
        t0, t1 = _add_months(today, -11), now
    elif r == "all":
        t0, t1 = _midnight(first or now - 365 * 86400), now
    else:
        r, t0, t1 = "30d", today - 29 * 86400, now
    buckets = []
    if r in ("today", "yesterday"):
        for h in range(24):
            buckets.append((t0 + h * 3600, t0 + (h + 1) * 3600, "%d h" % h))
    elif r in ("7d", "30d"):
        d = t0
        while d < t1:
            n = _midnight(d + 86400 + 3600)
            lt = time.localtime(d)
            buckets.append((d, n, "%d/%d" % (lt.tm_mday, lt.tm_mon)))
            d = n
    else:
        m = _add_months(t0, 0) if r != "all" else _add_months(t0, 0)
        if m > t0:
            m = _add_months(m, -1)
        while m < t1:
            n = _add_months(m, 1)
            lt = time.localtime(m)
            buckets.append((m, n, "%s %02d" % (("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov",
                                                 "dic")[lt.tm_mon - 1], lt.tm_year % 100)))
            m = n
    span = t1 - t0 if r not in ("today",) else 86400
    return r, t0, t1, t0 - span, buckets


def _bucket_index(buckets, ts):
    for i, (a, b, _) in enumerate(buckets):
        if a <= ts < b:
            return i
    return None


def dashboard(lb, car, r="30d", now=None):
    now = now or time.time()
    eff = lb.efficiency(car)
    first = (lb.one("SELECT MIN(start_ts) t FROM drives WHERE car_id=?", (car,)) or {}).get("t")
    r, t0, t1, p0, buckets = period(r, now, first)
    span = t1 - t0
    drives = lb.q("""SELECT start_ts, end_ts, distance, duration_min, start_rated_km, end_rated_km, energy_kwh
                     FROM drives WHERE car_id=? AND end_ts IS NOT NULL AND start_ts >= ? AND start_ts < ?""", (car, p0, t1))
    charges = lb.q("""SELECT * FROM charging_processes WHERE car_id=? AND end_ts IS NOT NULL AND start_ts >= ? AND start_ts < ?""",
                   (car, p0, t1))

    def denergy(d):
        return drive_energy(d, eff) or 0.0

    cur = [d for d in drives if d["start_ts"] >= t0]
    prev = [d for d in drives if d["start_ts"] < t0]
    ccur = [c for c in charges if c["start_ts"] >= t0]
    cprev = [c for c in charges if c["start_ts"] < t0]
    n = len(buckets)
    s_km, s_n, s_kwh, s_add, s_cost = [0.0] * n, [0] * n, [0.0] * n, [0.0] * n, [0.0] * n
    p_kwh = [None] * n
    for d in cur:
        i = _bucket_index(buckets, d["start_ts"])
        if i is not None:
            s_km[i] += d["distance"] or 0
            s_n[i] += 1
            s_kwh[i] += denergy(d)
    for d in prev:  # misma posición en el periodo anterior
        i = _bucket_index(buckets, d["start_ts"] + span if r != "today" else d["start_ts"] + 86400)
        if i is not None:
            p_kwh[i] = (p_kwh[i] or 0) + denergy(d)
    if prev:
        p_kwh = [v or 0.0 for v in p_kwh]
    for c in ccur:
        i = _bucket_index(buckets, c["start_ts"])
        if i is not None:
            s_add[i] += c["energy_added"] or 0
            s_cost[i] += c["cost"] or 0

    def tot(rows, f):
        return sum(f(x) for x in rows)

    km, km_p = tot(cur, lambda d: d["distance"] or 0), tot(prev, lambda d: d["distance"] or 0)
    kwh, kwh_p = tot(cur, denergy), tot(prev, denergy)
    add, add_p = tot(ccur, lambda c: c["energy_added"] or 0), tot(cprev, lambda c: c["energy_added"] or 0)
    cost, cost_p = tot(ccur, lambda c: c["cost"] or 0), tot(cprev, lambda c: c["cost"] or 0)
    hours = tot(ccur, lambda c: (c["duration_min"] or 0) / 60.0)
    whkm = kwh * 1000 / km if km > 1 and kwh else None
    whkm_p = kwh_p * 1000 / km_p if km_p > 1 and kwh_p else None
    s_whkm = [(s_kwh[i] * 1000 / s_km[i]) if s_km[i] > 1 else None for i in range(n)]

    def delta(a, b):
        if not b:
            return None
        return (a - b) / b * 100.0

    kpis = [
        {"key": "km", "label": "Distancia", "icon": "route", "value": km, "unit": "km", "dec": 0, "delta": delta(km, km_p),
         "good_up": True, "spark": s_km},
        {"key": "drives", "label": "Viajes", "icon": "car", "value": len(cur), "unit": "", "dec": 0,
         "delta": delta(len(cur), len(prev)), "good_up": True, "spark": s_n},
        {"key": "kwh", "label": "Energía consumida", "icon": "battery", "value": kwh if eff else None, "unit": "kWh", "dec": 1,
         "delta": delta(kwh, kwh_p) if eff else None, "good_up": False, "spark": s_kwh},
        {"key": "whkm", "label": "Consumo medio", "icon": "gauge", "value": whkm, "unit": "Wh/km", "dec": 0,
         "delta": delta(whkm, whkm_p) if whkm and whkm_p else None, "good_up": False,
         "spark": [v or 0 for v in s_whkm]},
        {"key": "add", "label": "Energía cargada", "icon": "bolt", "value": add, "unit": "kWh", "dec": 1, "delta": delta(add, add_p),
         "good_up": True, "spark": s_add},
    ]
    saved = km * PETROL_L_100KM / 100 * CO2_KG_L - kwh * GRID_KG_KWH
    heat = [[0] * 7 for _ in range(12)]
    for c in ccur:
        lt = time.localtime(c["start_ts"])
        heat[lt.tm_hour // 2][lt.tm_wday] += 1
    # puntos de carga del periodo
    groups = {}
    for c in ccur:
        key = ("g", c["geofence_id"]) if c["geofence_id"] else ("a", c["address_id"]) if c["address_id"] else \
            ("l", round(c["lat"] or 0, 3), round(c["lon"] or 0, 3))
        gg = groups.setdefault(key, {"n": 0, "kwh": 0.0, "cost": 0.0, "fast": False, "lat": c["lat"], "lon": c["lon"],
                                     "a": c["address_id"], "g": c["geofence_id"], "last": 0})
        gg["n"] += 1
        gg["kwh"] += c["energy_added"] or 0
        gg["cost"] += c["cost"] or 0
        gg["fast"] = gg["fast"] or bool(c["fast"])
        gg["last"] = max(gg["last"], c["start_ts"])
    stations = sorted(groups.values(), key=lambda x: -x["n"])
    for st in stations:
        st["name"] = place(lb, st["a"], st["g"], st["lat"], st["lon"])
        a = _addr(lb, st["a"])
        st["address"] = ", ".join(x for x in ((a or {}).get("road"), (a or {}).get("city")) if x) if a else ""
        st["per_kwh"] = (st["cost"] / st["kwh"]) if st["kwh"] and st["cost"] else None
    return {
        "r": r, "t0": t0, "t1": t1, "labels": [b[2] for b in buckets], "x": [b[0] for b in buckets],
        "energy": s_kwh, "energy_prev": p_kwh if prev else None, "kpis": kpis,
        "cost": cost, "cost_delta": delta(cost, cost_p), "cost_avg": cost / len(ccur) if ccur else None,
        "cost_100km": cost / km * 100 if km > 1 and cost else None,
        "co2_saved": saved if km else None, "co2_delta": delta(saved, km_p * PETROL_L_100KM / 100 * CO2_KG_L - kwh_p * GRID_KG_KWH)
        if km_p else None, "fuel_l": km * PETROL_L_100KM / 100, "emitted": kwh * GRID_KG_KWH,
        "charges": len(ccur), "kwh_added": add, "hours_charging": hours, "heat": heat, "stations": stations,
        "efficiency": eff,
    }


# ---------------- Consultar: trayectos por años, meses o días ----------------

def query_periods(lb, car, g, year=None, month=None):
    """Agrega viajes y cargas por año (g='year'), por mes de un año (g='month') o por día de un mes (g='day')."""
    eff = lb.efficiency(car)
    fmt = {"year": "%Y", "month": "%Y-%m", "day": "%Y-%m-%d"}[g]
    where, args = "car_id=? AND end_ts IS NOT NULL", [car]
    if g in ("month", "day") and year:
        where += " AND strftime('%Y', start_ts, 'unixepoch', 'localtime') = ?"
        args.append("%04d" % int(year))
    if g == "day" and month:
        where += " AND strftime('%m', start_ts, 'unixepoch', 'localtime') = ?"
        args.append("%02d" % int(month))
    out = {}

    def slot(k):
        return out.setdefault(k, {"key": k, "trips": 0, "km": 0.0, "kwh": 0.0, "min": 0.0, "vmax": None,
                                  "charges": 0, "kwh_added": 0.0, "cost": 0.0, "has_cost": False})
    for d in lb.q("SELECT *, strftime('%s', start_ts, 'unixepoch', 'localtime') k FROM drives WHERE %s" % (fmt, where), args):
        r = slot(d["k"])
        r["trips"] += 1
        r["km"] += d["distance"] or 0
        r["kwh"] += drive_energy(d, eff) or 0
        r["min"] += d["duration_min"] or 0
        if d["speed_max"] is not None:
            r["vmax"] = max(r["vmax"] or 0, d["speed_max"])
    for c in lb.q("SELECT energy_added, cost, strftime('%s', start_ts, 'unixepoch', 'localtime') k FROM charging_processes "
                  "WHERE %s" % (fmt, where), args):
        r = slot(c["k"])
        r["charges"] += 1
        r["kwh_added"] += c["energy_added"] or 0
        if c["cost"] is not None:
            r["cost"] += c["cost"]
            r["has_cost"] = True
    rows = sorted(out.values(), key=lambda x: x["key"], reverse=True)
    for r in rows:
        r["wh_km"] = r["kwh"] * 1000 / r["km"] if r["km"] > 1 and r["kwh"] else None
        if not r["has_cost"]:
            r["cost"] = None
    return rows


def query_years(lb, car):
    return [r["y"] for r in lb.q("SELECT DISTINCT strftime('%Y', start_ts, 'unixepoch', 'localtime') y FROM drives "
                                 "WHERE car_id=? AND end_ts IS NOT NULL ORDER BY y DESC", (car,)) if r["y"]]


def drives_of_day(lb, car, day):
    eff = lb.efficiency(car)
    rows = lb.q("SELECT * FROM drives WHERE car_id=? AND end_ts IS NOT NULL AND "
                "strftime('%Y-%m-%d', start_ts, 'unixepoch', 'localtime') = ? ORDER BY start_ts", (car, day))
    return [_drive_row(lb, d, eff) for d in rows]


# ---------------- tipo de cargador (color e icono por categoría) ----------------

CHARGE_KINDS = {
    # clave: (etiqueta, color del punto en el mapa)
    "sc": ("Supercharger", "#a3262c"),
    "ccs": ("CCS (Combo)", "#3e6ae1"),
    "chademo": ("CHAdeMO", "#d9a02a"),
    "gbt": ("GB/T", "#8b6cf0"),
    "dc": ("Carga rápida DC", "#eb6834"),
    "ac": ("Carga AC", "#30c55a"),
    "other": ("Otro", "#8a8c90"),
}


def charge_kind(charger_type, fast):
    """Supercharger/Tesla, CCS (Combo), CHAdeMO, GB/T, DC genérica, AC u otro."""
    t = (charger_type or "").strip().lower()
    if not t or t in ("<invalid>", "unknown", "sna", "none"):
        return "dc" if fast else "ac"
    if "supercharg" in t or t == "tesla":
        return "sc"
    if "combo" in t or "ccs" in t:
        return "ccs"
    if "chademo" in t:
        return "chademo"
    if t in ("gb", "gbt", "gb/t") or t.startswith("gb"):
        return "gbt"
    if "ac" in t or "singlewirecan" in t or t in ("type2", "j1772", "wall", "mobile"):
        return "ac"
    if t in ("dc",):
        return "dc"
    return "dc" if fast else "other"


def drives_between(lb, car, t0, t1):
    """Trayectos que empiezan entre t0 y t1 (segundos), del más antiguo al más nuevo."""
    eff = lb.efficiency(car)
    rows = lb.q("SELECT * FROM drives WHERE car_id=? AND end_ts IS NOT NULL AND start_ts >= ? AND start_ts < ? "
                "ORDER BY start_ts", (car, t0, t1))
    return [_drive_row(lb, d, eff) for d in rows]


def charges_between(lb, car, t0, t1):
    rows = lb.q("SELECT * FROM charging_processes WHERE car_id=? AND end_ts IS NOT NULL AND start_ts >= ? AND start_ts < ? "
                "ORDER BY start_ts", (car, t0, t1))
    return [_charge_row(lb, c) for c in rows]
