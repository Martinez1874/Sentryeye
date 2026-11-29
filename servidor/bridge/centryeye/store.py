"""Persistencia: ajustes (JSON) e historial de avisos (SQLite)."""
import json
import os
import sqlite3
import threading
import time


class Settings:
    """Ajustes y secretos en /data/settings.json (permisos 600)."""

    def __init__(self, path):
        self.path = path
        self._lock = threading.RLock()
        self._data = {}
        if os.path.exists(path):
            with open(path) as f:
                self._data = json.load(f)

    def get(self, key, default=None):
        with self._lock:
            return self._data.get(key, default)

    def update(self, **kw):
        with self._lock:
            for k, v in kw.items():
                if v is None:
                    self._data.pop(k, None)
                else:
                    self._data[k] = v
            tmp = self.path + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(self._data, f, indent=1, sort_keys=True)
            os.replace(tmp, self.path)

    def snapshot(self):
        with self._lock:
            return dict(self._data)


class EventStore:
    def __init__(self, path):
        self._lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL NOT NULL, day TEXT NOT NULL, vin TEXT, vehicle TEXT,
            severity INTEGER, category TEXT, type TEXT, zone TEXT, title TEXT, detail TEXT,
            notify INTEGER, sentry TEXT)""")
        cols = [r[1] for r in self.db.execute("PRAGMA table_info(events)")]
        if "recording" not in cols:  # 2.6: ¿el coche grabó? (deducido del Centinela; NULL = sin datos)
            self.db.execute("ALTER TABLE events ADD COLUMN recording INTEGER")
        if "clip" not in cols:  # 3.1: grabación de la Raspberry Pi Box Car SentryEye (id del evento de Cámaras)
            self.db.execute("ALTER TABLE events ADD COLUMN clip TEXT")
        self.db.execute("CREATE INDEX IF NOT EXISTS ev_day ON events(day)")
        self.db.commit()

    @staticmethod
    def day_of(ts):
        return time.strftime("%Y-%m-%d", time.localtime(ts))

    def add(self, ev):
        with self._lock:
            cur = self.db.execute(
                "INSERT INTO events (ts, day, vin, vehicle, severity, category, type, zone, title, detail, notify, sentry,"
                " recording, clip) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (ev["ts"], self.day_of(ev["ts"]), ev.get("vin"), ev.get("vehicle"), ev["severity"], ev["category"],
                 ev["type"], ev["zone"], ev["title"], ev["detail"], 1 if ev.get("notify") else 0, ev.get("sentry"),
                 None if ev.get("recording") is None else (1 if ev["recording"] else 0), ev.get("clip")))
            self.db.commit()
            ev = dict(ev)
            ev["id"] = cur.lastrowid
            ev["day"] = self.day_of(ev["ts"])
            return ev

    _COLS = ("id", "ts", "day", "vin", "vehicle", "severity", "category", "type", "zone", "title", "detail",
             "notify", "sentry", "recording", "clip")

    def _row(self, r):
        d = dict(zip(self._COLS, r))
        d["notify"] = bool(d["notify"])
        d["recording"] = None if d["recording"] is None else bool(d["recording"])
        return d

    def recent(self, limit=300):
        """Los avisos más nuevos primero (historial de la web)."""
        with self._lock:
            rows = self.db.execute("SELECT %s FROM events ORDER BY id DESC LIMIT ?" % ",".join(self._COLS),
                                   (limit,)).fetchall()
        return [self._row(r) for r in rows]

    def list(self, after_id=0, limit=500):
        with self._lock:
            if after_id:
                rows = self.db.execute("SELECT %s FROM events WHERE id>? ORDER BY id ASC LIMIT ?" % ",".join(self._COLS),
                                       (after_id, limit)).fetchall()
            else:
                rows = self.db.execute("SELECT %s FROM events ORDER BY id DESC LIMIT ?" % ",".join(self._COLS),
                                       (limit,)).fetchall()
                rows.reverse()
        return [self._row(r) for r in rows]

    def between(self, t0, t1, etype=None):
        """Avisos entre dos horas (opcionalmente de un tipo), del más antiguo al más nuevo."""
        sql = "SELECT %s FROM events WHERE ts BETWEEN ? AND ?" % ",".join(self._COLS)
        args = [t0, t1]
        if etype:
            sql += " AND type=?"
            args.append(etype)
        with self._lock:
            rows = self.db.execute(sql + " ORDER BY ts", args).fetchall()
        return [self._row(r) for r in rows]

    def delete(self, event_id):
        with self._lock:
            n = self.db.execute("DELETE FROM events WHERE id=?", (event_id,)).rowcount
            self.db.commit()
            return n

    def delete_ids(self, ids):
        with self._lock:
            n = 0
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                n += self.db.execute("DELETE FROM events WHERE id IN (%s)" % ",".join("?" * len(chunk)), chunk).rowcount
            self.db.commit()
            return n

    def delete_day(self, day):
        with self._lock:
            n = self.db.execute("DELETE FROM events WHERE day=?", (day,)).rowcount
            self.db.commit()
            return n

    def delete_all(self):
        with self._lock:
            n = self.db.execute("DELETE FROM events").rowcount
            self.db.commit()
            return n

    def prune(self, keep_days=365):
        cutoff = time.time() - keep_days * 86400
        with self._lock:
            self.db.execute("DELETE FROM events WHERE ts<?", (cutoff,))
            self.db.commit()
