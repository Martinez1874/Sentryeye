"""Mantenimiento del coche: tareas por kilómetros y/o por fecha de caducidad, con aviso al acercarse.

Cada tarea: nombre, cada cuántos km (opcional), a qué km se hizo por última vez, fecha de caducidad (opcional),
repetir cada N meses (opcional), con cuánta antelación avisar (km y días) y notas.
El kilometraje es el del coche (el que se ve en LIVE). Cuando a una tarea le faltan los km de antelación
(100 por defecto) o llega la antelación de la fecha, se envía el aviso «Mantenimiento: revise avisos»
una sola vez por cada vencimiento.
"""
import datetime
import re
import secrets
import threading
import time

DEFAULT_WARN_KM = 100
DEFAULT_WARN_DAYS = 7
SUGGESTIONS = ("Cambio de aceite", "Rotación de neumáticos", "Filtro de habitáculo", "Líquido de frenos", "Escobillas",
               "Revisión anual", "ITV", "Seguro", "Neumáticos de invierno")


def _int(v, lo=0, hi=10 ** 7):
    """Número entero escrito a mano: admite «30000», «30.000» (miles con punto) y «30000,5»."""
    if v in (None, ""):
        return None
    t = str(v).strip().replace(" ", "")
    if re.match(r"^\d{1,3}(\.\d{3})+$", t):
        t = t.replace(".", "")
    try:
        n = int(round(float(t.replace(",", "."))))
    except ValueError:
        return None
    return n if lo <= n <= hi else None


def _date(v):
    try:
        return datetime.date.fromisoformat(v) if v else None
    except (TypeError, ValueError):
        return None


def add_months(d, n):
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    last = [31, 29 if y % 4 == 0 and (y % 100 or y % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return datetime.date(y, m, min(d.day, last))


class ServiceError(ValueError):
    pass


class Service:
    def __init__(self, bridge):
        self.b = bridge
        self._lock = threading.Lock()

    # ---------- datos ----------

    def items(self):
        return [dict(i) for i in (self.b.settings.get("service_items") or [])]

    def _save(self, items):
        self.b.settings.update(service_items=items)

    def odometer(self):
        """Kilometraje actual del coche: el de la telemetría (el que muestra LIVE) o el último guardado."""
        vin = self.b.settings.get("vin")
        live = self.b.recorder.live(vin) if vin else {}
        if live.get("odometer") is not None:
            return float(live["odometer"])
        lb = self.b.logbook
        r = lb.one("SELECT odometer FROM positions WHERE odometer IS NOT NULL ORDER BY ts DESC LIMIT 1")
        if r and r["odometer"] is not None:
            return float(r["odometer"])
        r = lb.one("SELECT end_km FROM drives WHERE end_km IS NOT NULL ORDER BY end_ts DESC LIMIT 1")
        return float(r["end_km"]) if r and r["end_km"] is not None else None

    # ---------- estado de cada tarea ----------

    def status(self, item, odo=None, today=None):
        today = today or datetime.date.today()
        s = {"next_km": None, "left_km": None, "due": _date(item.get("due_date")), "left_days": None,
             "state": "ok", "reasons": [], "pct": None}
        every, last = item.get("every_km"), item.get("last_km")
        if every and last is not None:
            s["next_km"] = last + every
            if odo is not None:
                s["left_km"] = s["next_km"] - odo
                s["pct"] = max(0.0, min(1.0, (odo - last) / float(every)))
                if s["left_km"] <= 0:
                    s["state"] = "late"
                    s["reasons"].append("pasado de %d km" % round(-s["left_km"]))
                elif s["left_km"] <= (item.get("warn_km") or DEFAULT_WARN_KM):
                    s["state"] = "soon"
                    s["reasons"].append("faltan %d km" % round(s["left_km"]))
        if s["due"]:
            s["left_days"] = (s["due"] - today).days
            if s["left_days"] < 0:
                s["state"] = "late"
                s["reasons"].append("caducó hace %d %s" % (-s["left_days"], "día" if s["left_days"] == -1 else "días"))
            elif s["left_days"] <= (item.get("warn_days") if item.get("warn_days") is not None else DEFAULT_WARN_DAYS):
                if s["state"] == "ok":
                    s["state"] = "soon"
                s["reasons"].append("caduca hoy" if s["left_days"] == 0 else "caduca en %d %s" % (
                    s["left_days"], "día" if s["left_days"] == 1 else "días"))
        return s

    def pending(self, odo=None):
        odo = self.odometer() if odo is None else odo
        out = []
        for it in self.items():
            st = self.status(it, odo)
            if st["state"] != "ok":
                out.append((it, st))
        return out

    # ---------- cambios ----------

    def _parse(self, f, odo):
        name = (f.get("name") or "").strip()[:60]
        if not name:
            raise ServiceError("Ponle un nombre (por ejemplo, «Cambio de aceite»).")
        every = _int(f.get("every_km"), 100, 500000)
        last = _int(f.get("last_km"), 0, 2000000)
        due = _date(f.get("due_date"))
        months = _int(f.get("every_months"), 1, 120)
        if not every and not due and not months:
            raise ServiceError("Indica cada cuántos km, una fecha de caducidad o cada cuántos meses.")
        if every and last is None:
            if odo is None:
                raise ServiceError("Aún no se conoce el kilometraje del coche: escribe a qué km se hizo por última vez.")
            last = int(round(odo))
        if months and not due:
            due = add_months(datetime.date.today(), months)
        return {"name": name, "every_km": every, "last_km": last, "due_date": due.isoformat() if due else None,
                "every_months": months, "warn_km": _int(f.get("warn_km"), 0, 100000) or DEFAULT_WARN_KM,
                "warn_days": _int(f.get("warn_days"), 0, 365) if f.get("warn_days") not in (None, "") else DEFAULT_WARN_DAYS,
                "notes": (f.get("notes") or "").strip()[:300]}

    def add(self, f):
        with self._lock:
            it = self._parse(f, self.odometer())
            it.update(id=secrets.token_hex(4), created=time.time(), history=[], notified=[])
            self._save(self.items() + [it])
            return it

    def edit(self, item_id, f):
        with self._lock:
            items = self.items()
            for it in items:
                if it["id"] == item_id:
                    upd = self._parse(f, self.odometer())
                    it.update(upd)
                    it["notified"] = []
                    self._save(items)
                    return it
            raise ServiceError("Esa tarea ya no existe.")

    def delete(self, item_id):
        with self._lock:
            items = [i for i in self.items() if i["id"] != item_id]
            self._save(items)

    def done(self, item_id, km=None):
        """Marcar como hecho: empieza otro periodo desde el kilometraje de hoy (y la fecha, si se repite por meses)."""
        with self._lock:
            items = self.items()
            odo = self.odometer()
            km = _int(km, 0, 2000000) if km not in (None, "") else (int(round(odo)) if odo is not None else None)
            for it in items:
                if it["id"] == item_id:
                    today = datetime.date.today()
                    if it.get("every_km"):
                        if km is None:
                            raise ServiceError("No se conoce el kilometraje: escríbelo.")
                        it["last_km"] = km
                    if it.get("every_months"):
                        it["due_date"] = add_months(today, it["every_months"]).isoformat()
                    elif it.get("due_date") and not it.get("every_km"):
                        it["due_date"] = None   # tarea solo por fecha y sin repetición: queda hecha
                    it.setdefault("history", []).append({"date": today.isoformat(), "km": km})
                    it["history"] = it["history"][-20:]
                    it["notified"] = []
                    self._save(items)
                    return it
            raise ServiceError("Esa tarea ya no existe.")

    # ---------- avisos ----------

    def check(self):
        """Se llama cada pocos segundos: avisa una vez por cada vencimiento que entra en la antelación."""
        odo = self.odometer()
        with self._lock:
            items = self.items()
            changed, fire = False, []
            for it in items:
                st = self.status(it, odo)
                if st["state"] == "ok":
                    continue
                keys = []
                if st["next_km"] is not None and st["left_km"] is not None and \
                        st["left_km"] <= (it.get("warn_km") or DEFAULT_WARN_KM):
                    keys.append("km:%d" % st["next_km"])
                if st["due"] and st["left_days"] is not None and st["left_days"] <= (
                        it.get("warn_days") if it.get("warn_days") is not None else DEFAULT_WARN_DAYS):
                    keys.append("date:%s" % st["due"].isoformat())
                new = [k for k in keys if k not in (it.get("notified") or [])]
                if new:
                    it["notified"] = (it.get("notified") or []) + new
                    it["notified_at"] = time.time()
                    changed = True
                    fire.append((it, st))
            if changed:
                self._save(items)
        for it, st in fire:
            self.notify(it, st, odo)
        return len(fire)

    def notify(self, it, st, odo):
        b = self.b
        bits = []
        if st["next_km"] is not None:
            bits.append(("faltan %s km" % _fmt(st["left_km"]) if st["left_km"] > 0 else "pasado de %s km" % _fmt(-st["left_km"]))
                        + " (toca a los %s km)" % _fmt(st["next_km"]))
        if st["due"]:
            bits.append("caduca el %s" % st["due"].strftime("%d/%m/%Y"))
        b._emit({"ts": time.time(), "vin": b.settings.get("vin"), "vehicle": b.settings.get("vehicle_name") or "Tesla",
                 "severity": 1, "category": "sistema", "type": "MAINTENANCE", "zone": it["name"],
                 "title": "Mantenimiento: revise avisos", "detail": "%s: %s." % (it["name"], ", ".join(bits)),
                 "notify": True, "sentry": None, "recording": None})
        # recordatorio también por correo (Servidor → E-mail), si está configurado
        try:
            mailer = getattr(b, "mailer", None)
            if mailer:
                mailer.maintenance(b.settings.get("vehicle_name") or "Tesla", it["name"],
                                   "%s: %s." % (it["name"], ", ".join(bits)),
                                   ("https://%s/log/maint" % b.public) if b.hostname else "")
        except Exception:
            pass


def _fmt(v):
    return "{:,.0f}".format(v).replace(",", ".") if v is not None else "—"
