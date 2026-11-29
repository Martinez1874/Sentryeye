"""Importa un histórico completo desde una copia de su base de datos PostgreSQL (pg_dump en texto).

Copia de seguridad:
    docker exec <contenedor-postgres> pg_dump -U <usuario> <base-de-datos> > historico.bck
Se acepta tal cual o comprimida (.gz). El formato «custom» (-Fc) no se admite.

Es repetible: cada importación sustituye lo importado antes y nunca toca
lo registrado por SentryEye en directo (si se solapan, gana lo registrado en directo).
"""
import gzip
import logging
import os
import re
import sqlite3
import threading
import time

log = logging.getLogger("import")

TABLES = ("cars", "addresses", "geofences", "drives", "positions", "charging_processes", "charges",
          "updates", "states")
COPY_RE = re.compile(r'^COPY\s+(?:"?(\w+)"?\.)?"?(\w+)"?\s*\((.*)\)\s+FROM\s+stdin;\s*$')
_ESC = {"b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v", "\\": "\\"}


class ImportError_(Exception):
    pass


def unescape(v):
    if v == "\\N":
        return None
    if "\\" not in v:
        return v
    out, i, n = [], 0, len(v)
    while i < n:
        ch = v[i]
        if ch == "\\" and i + 1 < n:
            nx = v[i + 1]
            if nx in _ESC:
                out.append(_ESC[nx])
                i += 2
                continue
            if nx.isdigit():
                j = i + 1
                while j < n and j < i + 4 and v[j] in "01234567":
                    j += 1
                out.append(chr(int(v[i + 1:j], 8)))
                i = j
                continue
            out.append(nx)
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def open_dump(path):
    with open(path, "rb") as f:
        head = f.read(5)
    if head[:2] == b"\x1f\x8b":
        return gzip.open(path, "rt", encoding="utf-8", errors="replace", newline="\n")
    if head == b"PGDMP":
        raise ImportError_("La copia está en formato «custom» de pg_dump. Hazla en texto: "
                           "docker exec <contenedor-postgres> pg_dump -U <usuario> <base-de-datos> > historico.bck")
    return open(path, "r", encoding="utf-8", errors="replace", newline="\n")


def _ts(col):
    # fecha UTC sin zona ("2023-05-01 12:34:56.123456") -> segundos epoch
    return "(julianday(substr(%s,1,26)) - 2440587.5) * 86400.0" % col


def _b(col):
    return "CASE %s WHEN 't' THEN 1 WHEN 'f' THEN 0 ELSE NULL END" % col


class Importer:
    def __init__(self, logbook, data_dir):
        self.lb = logbook
        self.dir = os.path.join(data_dir, "import")
        os.makedirs(self.dir, exist_ok=True)
        self.status = {"state": "idle"}
        self._thread = None

    def files(self):
        out = []
        for n in sorted(os.listdir(self.dir)):
            p = os.path.join(self.dir, n)
            if os.path.isfile(p) and not n.startswith(".") and not n.endswith((".db", ".db-wal", ".db-shm", ".db-journal")):
                out.append({"name": n, "size": os.path.getsize(p), "mtime": os.path.getmtime(p)})
        return out

    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self, name):
        if self.running():
            raise ImportError_("Ya hay una importación en marcha.")
        path = os.path.join(self.dir, os.path.basename(name))
        if not os.path.isfile(path):
            raise ImportError_("No encuentro el archivo %s en data/import." % name)
        self.status = {"state": "running", "file": name, "phase": "Leyendo copia", "pct": 0, "started": time.time()}
        self._thread = threading.Thread(target=self._run_safe, args=(path,), name="import", daemon=True)
        self._thread.start()

    def _run_safe(self, path):
        try:
            summary = self.run(path)
            self.status = {"state": "done", "file": os.path.basename(path), "summary": summary, "ended": time.time()}
        except Exception as e:
            log.exception("Importación fallida")
            self.status = {"state": "error", "file": os.path.basename(path), "error": str(e), "ended": time.time()}

    # ---------- fase 1: copia -> tablas temporales ----------

    def stage(self, path, staging):
        total = max(os.path.getsize(path), 1)
        st = sqlite3.connect(staging)
        st.execute("PRAGMA journal_mode=OFF")
        st.execute("PRAGMA synchronous=OFF")
        counts = {}
        with open(path, "rb") as raw:
            gz = raw.read(2) == b"\x1f\x8b"
        f = open_dump(path)
        try:
            table, cols, batch, read = None, None, [], 0
            for line in f:
                read += len(line)
                if table is None:
                    if line.startswith("COPY "):
                        m = COPY_RE.match(line.rstrip("\n"))
                        if m and m.group(2) in TABLES:
                            table = m.group(2)
                            cols = [c.strip().strip('"') for c in m.group(3).split(",")]
                            st.execute("DROP TABLE IF EXISTS tm_%s" % table)
                            st.execute("CREATE TABLE tm_%s (%s)" % (table, ",".join('"%s"' % c for c in cols)))
                            sql = "INSERT INTO tm_%s VALUES (%s)" % (table, ",".join("?" * len(cols)))
                            counts[table] = 0
                        elif m:
                            table, cols = "__skip__", None
                    continue
                if line.startswith("\\."):
                    if batch:
                        st.executemany(sql, batch)
                        batch = []
                    table = None
                    continue
                if table == "__skip__":
                    continue
                vals = [unescape(v) for v in line.rstrip("\n").split("\t")]
                if len(vals) != len(cols):
                    continue
                batch.append(vals)
                counts[table] += 1
                if len(batch) >= 20000:
                    st.executemany(sql, batch)
                    batch = []
                    if not gz:
                        self.status["pct"] = round(min(read, total) * 60.0 / total)
                    self.status["phase"] = "Leyendo %s (%d filas)" % (table, counts[table])
        finally:
            f.close()
        st.commit()
        st.close()
        if "drives" not in counts and "charging_processes" not in counts:
            raise ImportError_("El archivo no parece una copia del histórico del coche (no tiene viajes ni cargas).")
        return counts

    # ---------- fase 2: tablas temporales -> diario ----------

    def run(self, path):
        staging = os.path.join(self.dir, ".staging.db")
        for ext in ("", "-wal", "-shm", "-journal"):
            if os.path.exists(staging + ext):
                os.remove(staging + ext)
        counts = self.stage(path, staging)
        lb = self.lb
        with lb.lock:
            db = lb.db
            db.execute("ATTACH DATABASE ? AS st", (staging,))
            try:
                summary = self._merge(db, counts)
                db.commit()
            except Exception:
                db.rollback()
                raise
            finally:
                db.execute("DETACH DATABASE st")
        for ext in ("", "-wal", "-shm", "-journal"):
            if os.path.exists(staging + ext):
                os.remove(staging + ext)
        return summary

    def _phase(self, text, pct):
        self.status["phase"] = text
        self.status["pct"] = pct
        log.info("Importación: %s", text)

    def _has(self, db, table):
        return db.execute("SELECT 1 FROM st.sqlite_master WHERE name=?", ("tm_" + table,)).fetchone() is not None

    def _cols(self, db, table):
        return {r[1] for r in db.execute("PRAGMA st.table_info(tm_%s)" % table)}

    def _merge(self, db, counts):
        c = lambda t, col, default="NULL": col if col in self._cols(db, t) else default  # noqa: E731
        self._phase("Borrando importación anterior", 62)
        db.execute("DELETE FROM charges WHERE cp_id IN (SELECT id FROM charging_processes WHERE source='importado')")
        db.execute("DELETE FROM positions WHERE drive_id IN (SELECT id FROM drives WHERE source='importado')")
        for t in ("drives", "charging_processes", "updates", "states", "addresses", "geofences"):
            db.execute("DELETE FROM %s WHERE source='importado'" % t)
        db.execute("DELETE FROM positions WHERE src = 1")

        # --- coches (por VIN) ---
        db.execute("CREATE TEMP TABLE IF NOT EXISTS m_car (tm INTEGER PRIMARY KEY, id INTEGER)")
        db.execute("DELETE FROM m_car")
        if self._has(db, "cars"):
            for r in db.execute("SELECT id, vin, name, %s, %s, %s, %s, %s FROM st.tm_cars" % (
                    c("cars", "efficiency"), c("cars", "model"), c("cars", "trim_badging"),
                    c("cars", "exterior_color"), c("cars", "wheel_type"))).fetchall():
                tm_id, vin, name, eff, model, trim, color, wheels = r
                vin = vin or "IMPORTADO-%s" % tm_id
                row = db.execute("SELECT id FROM cars WHERE vin=?", (vin,)).fetchone()
                if row:
                    cid = row[0]
                    db.execute("UPDATE cars SET name=COALESCE(name,?), model=COALESCE(model,?), trim=COALESCE(trim,?),"
                               " color=COALESCE(color,?), wheels=COALESCE(wheels,?), efficiency=COALESCE(?,efficiency)"
                               " WHERE id=?", (name, model, trim, color, wheels, float(eff) if eff else None, cid))
                else:
                    cid = db.execute("INSERT INTO cars (vin,name,model,trim,color,wheels,efficiency) VALUES (?,?,?,?,?,?,?)",
                                     (vin, name, model, trim, color, wheels, float(eff) if eff else None)).lastrowid
                db.execute("INSERT INTO m_car VALUES (?,?)", (int(tm_id), cid))

        # --- direcciones y geocercas ---
        db.execute("CREATE TEMP TABLE IF NOT EXISTS m_addr (tm INTEGER PRIMARY KEY, id INTEGER)")
        db.execute("DELETE FROM m_addr")
        if self._has(db, "addresses"):
            self._phase("Importando direcciones", 65)
            for r in db.execute("SELECT id, display_name, name, road, house_number, city, postcode, state, country,"
                                " latitude, longitude FROM st.tm_addresses").fetchall():
                aid = db.execute("INSERT INTO addresses (display_name,name,road,house_number,city,postcode,state,country,"
                                 "lat,lon,source) VALUES (?,?,?,?,?,?,?,?,?,?,'importado')",
                                 (r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], _f(r[9]), _f(r[10]))).lastrowid
                db.execute("INSERT INTO m_addr VALUES (?,?)", (int(r[0]), aid))
        db.execute("CREATE TEMP TABLE IF NOT EXISTS m_geo (tm INTEGER PRIMARY KEY, id INTEGER)")
        db.execute("DELETE FROM m_geo")
        if self._has(db, "geofences"):
            for r in db.execute("SELECT id, name, latitude, longitude, radius, %s, %s, %s FROM st.tm_geofences" % (
                    c("geofences", "billing_type"), c("geofences", "cost_per_unit"), c("geofences", "session_fee"))).fetchall():
                per_kwh = _f(r[6]) if (r[5] in (None, "per_kwh")) else None
                gid = db.execute("INSERT INTO geofences (name,lat,lon,radius,cost_per_kwh,session_fee,source)"
                                 " VALUES (?,?,?,?,?,?,'importado')",
                                 (r[1], _f(r[2]), _f(r[3]), _f(r[4]) or 50, per_kwh, _f(r[7]))).lastrowid
                db.execute("INSERT INTO m_geo VALUES (?,?)", (int(r[0]), gid))

        summary = {"coches": db.execute("SELECT COUNT(*) FROM m_car").fetchone()[0]}

        # --- viajes ---
        db.execute("CREATE TEMP TABLE IF NOT EXISTS m_drive (tm INTEGER PRIMARY KEY, id INTEGER)")
        db.execute("DELETE FROM m_drive")
        if self._has(db, "drives"):
            self._phase("Importando viajes", 68)
            has_pos = self._has(db, "positions")
            pos_join = ("LEFT JOIN st.tm_positions sp ON sp.id = d.start_position_id "
                        "LEFT JOIN st.tm_positions ep ON ep.id = d.end_position_id") if has_pos else ""
            sp = lambda col: ("sp.%s" % col) if has_pos else "NULL"  # noqa: E731
            ep = lambda col: ("ep.%s" % col) if has_pos else "NULL"  # noqa: E731
            rows = db.execute("""
                SELECT d.id, mc.id, %s, %s, d.start_km, d.end_km, d.distance, d.duration_min,
                       d.start_rated_range_km, d.end_rated_range_km, d.start_ideal_range_km, d.end_ideal_range_km,
                       %s, %s, d.speed_max, d.power_max, d.power_min, d.outside_temp_avg, d.inside_temp_avg,
                       %s, %s, %s, %s, %s, %s, ma1.id, ma2.id, mg1.id, mg2.id
                FROM st.tm_drives d JOIN m_car mc ON mc.tm = d.car_id %s
                LEFT JOIN m_addr ma1 ON ma1.tm = d.start_address_id LEFT JOIN m_addr ma2 ON ma2.tm = d.end_address_id
                LEFT JOIN m_geo mg1 ON mg1.tm = d.start_geofence_id LEFT JOIN m_geo mg2 ON mg2.tm = d.end_geofence_id
                WHERE d.end_date IS NOT NULL""" % (
                _ts("d.start_date"), _ts("d.end_date"), sp("battery_level"), ep("battery_level"),
                "d.ascent" if "ascent" in self._cols(db, "drives") else "NULL",
                "d.descent" if "descent" in self._cols(db, "drives") else "NULL",
                sp("latitude"), sp("longitude"), ep("latitude"), ep("longitude"), pos_join)).fetchall()
            added = skipped = 0
            for r in rows:
                car, start, end = r[1], r[2], r[3]
                if db.execute("SELECT 1 FROM drives WHERE car_id=? AND source!='importado' AND start_ts < ? AND "
                              "COALESCE(end_ts, start_ts) > ?", (car, end + 60, start - 60)).fetchone():
                    skipped += 1
                    continue
                vals = [car, start, end] + [_f(x) for x in r[4:21]] + [_f(x) for x in r[21:25]] + list(r[25:29])
                did = db.execute("""INSERT INTO drives (car_id,start_ts,end_ts,start_km,end_km,distance,duration_min,
                    start_rated_km,end_rated_km,start_ideal_km,end_ideal_km,start_soc,end_soc,speed_max,power_max,power_min,
                    outside_temp_avg,inside_temp_avg,ascent,descent,start_lat,start_lon,end_lat,end_lon,
                    start_address_id,end_address_id,start_geofence_id,end_geofence_id,source,ext_id)
                    VALUES (%s,'importado',?)""" % ",".join("?" * 28), vals + [int(r[0])]).lastrowid
                db.execute("INSERT INTO m_drive VALUES (?,?)", (int(r[0]), did))
                added += 1
            summary["viajes"] = added
            if skipped:
                summary["viajes ya registrados por SentryEye"] = skipped

        # --- posiciones (rutas y datos con el coche aparcado) ---
        if self._has(db, "positions"):
            self._phase("Importando posiciones (puede tardar)", 75)
            pc = self._cols(db, "positions")
            g = lambda col: ("p." + col) if col in pc else "NULL"  # noqa: E731
            n0 = db.execute("SELECT COUNT(*) FROM positions").fetchone()[0]
            db.execute("""
                INSERT INTO positions (car_id, drive_id, ts, lat, lon, speed, power, odometer, battery_level, rated_km,
                    ideal_km, outside_temp, inside_temp, elevation, tpms_fl, tpms_fr, tpms_rl, tpms_rr, src)
                SELECT mc.id, md.id, %s, CAST(p.latitude AS REAL), CAST(p.longitude AS REAL), CAST(%s AS REAL),
                       CAST(%s AS REAL), CAST(%s AS REAL), CAST(%s AS REAL), CAST(%s AS REAL), CAST(%s AS REAL),
                       CAST(%s AS REAL), CAST(%s AS REAL), CAST(%s AS REAL),
                       CAST(%s AS REAL), CAST(%s AS REAL), CAST(%s AS REAL), CAST(%s AS REAL), 1
                FROM st.tm_positions p JOIN m_car mc ON mc.tm = p.car_id
                LEFT JOIN m_drive md ON md.tm = p.drive_id
                WHERE p.drive_id IS NULL OR md.id IS NOT NULL""" % (
                _ts("p.date"), g("speed"), g("power"), g("odometer"), g("battery_level"),
                g("rated_battery_range_km"), g("ideal_battery_range_km"), g("outside_temp"), g("inside_temp"),
                g("elevation"), g("tpms_pressure_fl"), g("tpms_pressure_fr"), g("tpms_pressure_rl"),
                g("tpms_pressure_rr")))
            summary["posiciones"] = db.execute("SELECT COUNT(*) FROM positions").fetchone()[0] - n0

        # --- cargas ---
        db.execute("CREATE TEMP TABLE IF NOT EXISTS m_cp (tm INTEGER PRIMARY KEY, id INTEGER)")
        db.execute("DELETE FROM m_cp")
        if self._has(db, "charging_processes"):
            self._phase("Importando cargas", 88)
            has_pos = self._has(db, "positions")
            pj = "LEFT JOIN st.tm_positions p ON p.id = cp.position_id" if has_pos else ""
            has_ch = self._has(db, "charges")
            fast_sql = ("(SELECT MAX(CASE WHEN ch.fast_charger_present='t' THEN 1 ELSE 0 END) FROM st.tm_charges ch "
                        "WHERE ch.charging_process_id = cp.id)") if has_ch else "0"
            pmax_sql = ("(SELECT MAX(CAST(ch.charger_power AS REAL)) FROM st.tm_charges ch "
                        "WHERE ch.charging_process_id = cp.id)") if has_ch else "NULL"
            ftype_sql = ("(SELECT MAX(ch.fast_charger_type) FROM st.tm_charges ch WHERE ch.charging_process_id = cp.id)"
                         if has_ch and "fast_charger_type" in self._cols(db, "charges") else "NULL")
            rows = db.execute("""
                SELECT cp.id, mc.id, %s, %s, cp.charge_energy_added, %s, cp.start_battery_level, cp.end_battery_level,
                       cp.start_rated_range_km, cp.end_rated_range_km, cp.start_ideal_range_km, cp.end_ideal_range_km,
                       cp.duration_min, cp.outside_temp_avg, cp.cost, %s, %s, ma.id, mg.id, %s, %s, %s
                FROM st.tm_charging_processes cp JOIN m_car mc ON mc.tm = cp.car_id %s
                LEFT JOIN m_addr ma ON ma.tm = cp.address_id LEFT JOIN m_geo mg ON mg.tm = cp.geofence_id
                WHERE cp.end_date IS NOT NULL""" % (
                _ts("cp.start_date"), _ts("cp.end_date"), ("cp.charge_energy_used" if "charge_energy_used" in self._cols(db, "charging_processes") else "NULL"),
                "p.latitude" if has_pos else "NULL", "p.longitude" if has_pos else "NULL",
                fast_sql, ftype_sql, pmax_sql, pj)).fetchall()
            added = skipped = 0
            for r in rows:
                car, start, end = r[1], r[2], r[3]
                if db.execute("SELECT 1 FROM charging_processes WHERE car_id=? AND source!='importado' AND start_ts < ?"
                              " AND COALESCE(end_ts, start_ts) > ?", (car, end + 60, start - 60)).fetchone():
                    skipped += 1
                    continue
                vals = [car, start, end] + [_f(x) for x in r[4:17]] + [r[17], r[18], int(r[19] or 0), r[20], _f(r[21])]
                cid = db.execute("""INSERT INTO charging_processes (car_id,start_ts,end_ts,energy_added,energy_used,
                    start_soc,end_soc,start_rated_km,end_rated_km,start_ideal_km,end_ideal_km,duration_min,
                    outside_temp_avg,cost,lat,lon,address_id,geofence_id,fast,charger_type,max_power,source,ext_id)
                    VALUES (%s,'importado',?)""" % ",".join("?" * 21), vals + [int(r[0])]).lastrowid
                db.execute("INSERT INTO m_cp VALUES (?,?)", (int(r[0]), cid))
                added += 1
            summary["cargas"] = added
            if skipped:
                summary["cargas ya registradas por SentryEye"] = skipped

        if self._has(db, "charges"):
            self._phase("Importando curvas de carga", 93)
            cc = self._cols(db, "charges")
            g = lambda col: ("ch." + col) if col in cc else "NULL"  # noqa: E731
            n0 = db.execute("SELECT COUNT(*) FROM charges").fetchone()[0]
            db.execute("""
                INSERT INTO charges (cp_id, ts, battery_level, energy_added, power, voltage, current, phases, fast,
                    rated_km, outside_temp)
                SELECT m.id, %s, CAST(%s AS REAL), CAST(%s AS REAL), CAST(%s AS REAL), CAST(%s AS REAL),
                       CAST(%s AS REAL), CAST(%s AS REAL), %s, CAST(%s AS REAL), CAST(%s AS REAL)
                FROM st.tm_charges ch JOIN m_cp m ON m.tm = ch.charging_process_id""" % (
                _ts("ch.date"), g("battery_level"), g("charge_energy_added"), g("charger_power"),
                g("charger_voltage"), g("charger_actual_current"), g("charger_phases"),
                _b(g("fast_charger_present")), g("rated_battery_range_km"), g("outside_temp")))
            summary["puntos de carga"] = db.execute("SELECT COUNT(*) FROM charges").fetchone()[0] - n0

        # --- actualizaciones y estados ---
        if self._has(db, "updates"):
            self._phase("Importando actualizaciones", 96)
            n = 0
            for r in db.execute("SELECT mc.id, %s, %s, u.version FROM st.tm_updates u JOIN m_car mc ON mc.tm = u.car_id"
                                % (_ts("u.start_date"), _ts("u.end_date"))).fetchall():
                ver = (r[3] or "").split(" ")[0]
                cur = db.execute("INSERT OR IGNORE INTO updates (car_id,start_ts,end_ts,version,source) VALUES (?,?,?,?,'importado')",
                                 (r[0], r[1], r[2], ver))
                n += cur.rowcount
            summary["actualizaciones"] = n
        if self._has(db, "states"):
            db.execute("""INSERT INTO states (car_id,state,start_ts,end_ts,source)
                          SELECT mc.id, s.state, %s, %s, 'importado' FROM st.tm_states s JOIN m_car mc ON mc.tm = s.car_id
                          WHERE NOT EXISTS (SELECT 1 FROM states x WHERE x.car_id = mc.id AND x.source != 'importado'
                                            AND x.start_ts <= %s)""" % (_ts("s.start_date"), _ts("s.end_date"),
                                                                       _ts("s.start_date")))
            summary["estados"] = db.execute("SELECT changes()").fetchone()[0]
        self._phase("Terminado", 100)
        return summary


def _f(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None
