"""Bot de WhatsApp (API oficial de Meta, WhatsApp Cloud API): avisos, vídeos, órdenes y llamadas.

- Avisos: texto dentro de la ventana de 24 h (desde el último mensaje que te escribió el número); fuera de ella,
  con la plantilla aprobada (un solo parámetro {{1}} con el texto del aviso).
- Vídeos: se suben a Meta (máx. 16 MB) y se envían; si no cabe o la ventana está cerrada, aviso con «responde VIDEO».
- Órdenes: el coche se maneja escribiendo al número del bot (solo desde los números autorizados).
- Llamadas (WhatsApp Business Calling API): el bot te llama para que suene el teléfono; al contestar se cuelga y
  te llega el aviso por escrito. Necesita que aceptes antes el permiso de llamadas (el bot te lo pide).

Webhook (Meta -> servidor): https://TU_DOMINIO/api/v1/whatsapp/webhook
"""
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from .cameras import multipart

log = logging.getLogger("whatsapp")

GRAPH = "https://graph.facebook.com"
VIDEO_MAX = 16 * 1024 * 1024
WINDOW = 24 * 3600
FREQS = (("all", "Todas las alertas marcadas"), ("critical", "Solo las críticas"), ("hourly", "Como mucho una por hora"))

DEFAULT = {"enabled": False, "token": "", "phone_id": "", "waba_id": "", "app_secret": "", "verify_token": "",
           "api_version": "v23.0", "recipients": "", "template": "", "template_lang": "es", "commands": True,
           "videos": True,
           "calls": {"enabled": False, "frequency": "all", "ring": 30, "max_day": 90, "perm_template": ""}}
SECRETS = ("token", "app_secret")

HELP = ("🤖 *SentryEye* — consultas (solo información, no envía órdenes al coche):\n"
        "• *estado* — batería, cierre, Centinela\n"
        "• *ubicacion* — dónde está el coche\n"
        "• *video* — última grabación\n"
        "• *caja* — estado de la Raspberry Pi Box Car SentryEye\n"
        "• *llamadas* — permitir que el bot te llame\n"
        "• *silencio 1h* / *silencio off* — pausar avisos\n"
        "• *ayuda*")


def _norm(s):
    s = unicodedata.normalize("NFD", s or "").encode("ascii", "ignore").decode().lower().strip()
    return re.sub(r"\s+", " ", s)


def _digits(s):
    return re.sub(r"\D", "", s or "")


class WaError(Exception):
    pass


class NoCallPermission(WaError):
    """Aún sin permiso de llamadas (o pausadas): no es un error que haya que avisar."""


class WhatsApp:
    def __init__(self, bridge, opener=None, clock=time.time):
        self.b = bridge
        self.clock = clock
        self.opener = opener or urllib.request.urlopen
        self._lock = threading.RLock()
        self.calls = {}           # call_id -> {"to", "ts", "text", "answered"}
        self._last_call = 0
        if not self.cfg().get("verify_token"):
            c = self.b.settings.get("whatsapp") or {}
            c["verify_token"] = secrets.token_urlsafe(18)
            self.b.settings.update(whatsapp=c)

    # ---------- configuración ----------

    def cfg(self):
        out = json.loads(json.dumps(DEFAULT))
        for k, v in (self.b.settings.get("whatsapp") or {}).items():
            if k == "calls" and isinstance(v, dict):
                out["calls"].update(v)
            elif k in out:
                out[k] = v
        return out

    def public_config(self):
        from .cameras import mask
        c = self.cfg()
        for k in SECRETS:
            c[k] = mask(c[k])
        c["configured"] = self.ready()
        c["webhook"] = self.webhook_url()
        st = self.b.settings.get("wa_state") or {}
        c["numbers"] = [{"number": n, "window": self.in_window(n),
                         "call_permission": (st.get("perm") or {}).get(n, {}).get("status") or "sin pedir",
                         "unanswered": (st.get("unanswered") or {}).get(n, 0)} for n in self.recipients()]
        c["mute_until"] = st.get("mute_until") or 0
        c["calls_today"] = self._calls_today()
        c["frequencies"] = FREQS
        return c

    def webhook_url(self):
        # Meta no admite puertos en la URL del webhook: va por el 443 (redirígelo en el router al 6333 del servidor)
        host = self.b.settings.get("hostname") or getattr(self.b, "hostname", "") or "TU_DOMINIO"
        return "https://%s/api/v1/whatsapp/webhook" % host

    def save_config(self, new):
        cur = self.b.settings.get("whatsapp") or {}
        c = self.cfg()
        c.update({k: v for k, v in cur.items() if k in c and k != "calls"})
        for k in ("enabled", "commands", "videos"):
            if k in new:
                c[k] = bool(new[k])
        for k in ("phone_id", "waba_id", "template", "template_lang", "api_version", "verify_token"):
            if k in new:
                c[k] = str(new[k] or "").strip()[:200]
        if "recipients" in new:
            c["recipients"] = ", ".join(n for n in (_digits(x) for x in re.split(r"[,;\n]+", str(new["recipients"] or "")))
                                        if 8 <= len(n) <= 15)
        for k in SECRETS:
            v = str(new.get(k) or "").strip()
            if v and "•" not in v:
                c[k] = v
        if isinstance(new.get("calls"), dict):
            nc = new["calls"]
            if "enabled" in nc:
                c["calls"]["enabled"] = bool(nc["enabled"])
            if nc.get("frequency") in dict(FREQS):
                c["calls"]["frequency"] = nc["frequency"]
            for k, lo, hi in (("ring", 10, 60), ("max_day", 1, 100)):
                if k in nc:
                    try:
                        c["calls"][k] = max(lo, min(hi, int(nc[k])))
                    except (TypeError, ValueError):
                        pass
            if "perm_template" in nc:
                c["calls"]["perm_template"] = str(nc["perm_template"] or "").strip()[:120]
        if not c["verify_token"]:
            c["verify_token"] = secrets.token_urlsafe(18)
        self.b.settings.update(whatsapp=c)
        return self.public_config()

    def ready(self):
        c = self.cfg()
        return bool(c["enabled"] and c["token"] and c["phone_id"] and self.recipients())

    def recipients(self):
        return [n for n in (_digits(x) for x in re.split(r"[,;\s]+", self.cfg()["recipients"] or "")) if n]

    # ---------- estado (ventana de 24 h, permisos, silencio) ----------

    def _state(self):
        st = self.b.settings.get("wa_state") or {}
        for k in ("last_in", "perm", "unanswered", "perm_asked", "call_log"):
            st.setdefault(k, {} if k != "call_log" else [])
        return st

    def _save_state(self, st):
        self.b.settings.update(wa_state=st)

    def in_window(self, n):
        return self.clock() - (self._state()["last_in"].get(n) or 0) < WINDOW - 300

    def muted(self):
        return self.clock() < (self._state().get("mute_until") or 0)

    # ---------- API de Meta ----------

    def _api(self, method, path, body=None, files=None, timeout=60):
        c = self.cfg()
        if not c["token"]:
            raise WaError("Falta el token de acceso de WhatsApp.")
        url = "%s/%s/%s" % (GRAPH, c["api_version"] or "v23.0", path.lstrip("/"))
        headers = {"Authorization": "Bearer " + c["token"]}
        data = None
        if files:
            data, ctype = multipart(body or {}, files)
            headers["Content-Type"] = ctype
        elif body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with self.opener(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace") or "{}")
        except urllib.error.HTTPError as e:
            try:
                err = json.loads(e.read().decode("utf-8", "replace")).get("error") or {}
                msg = err.get("error_user_msg") or err.get("message") or str(e)
                code = err.get("code")
            except Exception:
                msg, code = str(e), None
            raise WaError("WhatsApp: %s%s" % (msg, " (código %s)" % code if code else ""))
        except (urllib.error.URLError, OSError) as e:
            raise WaError("WhatsApp: sin conexión (%s)" % getattr(e, "reason", e))

    def _msg(self, to, payload):
        body = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to}
        body.update(payload)
        return self._api("POST", "%s/messages" % self.cfg()["phone_id"], body)

    def send_text(self, to, text, force_template=False):
        """Texto libre si la ventana de 24 h está abierta; si no, la plantilla aprobada."""
        c = self.cfg()
        if self.in_window(to) and not force_template:
            return self._msg(to, {"type": "text", "text": {"body": text[:4000], "preview_url": False}})
        if not c["template"]:
            raise WaError("Ventana de 24 h cerrada y no hay plantilla configurada: escribe «hola» al bot o crea la plantilla.")
        param = re.sub(r"\s*\n\s*", " · ", text).strip()
        param = re.sub(r" {4,}", "   ", param)[:1000]
        return self._msg(to, {"type": "template", "template": {
            "name": c["template"], "language": {"code": c["template_lang"] or "es"},
            "components": [{"type": "body", "parameters": [{"type": "text", "text": param}]}]}})

    def send_video(self, to, path, caption):
        size = os.path.getsize(path)
        if size > VIDEO_MAX or not self.in_window(to):
            raise WaError("grande" if size > VIDEO_MAX else "ventana")
        with open(path, "rb") as f:
            data = f.read()
        up = self._api("POST", "%s/media" % self.cfg()["phone_id"], {"messaging_product": "whatsapp", "type": "video/mp4"},
                       {"file": (os.path.basename(path), data, "video/mp4")}, timeout=300)
        return self._msg(to, {"type": "video", "video": {"id": up["id"], "caption": caption[:1000]}})

    def test(self):
        if not self.ready():
            raise WaError("Rellena el token, el identificador del número y al menos un destinatario, y actívalo.")
        out = []
        for n in self.recipients():
            try:
                self.send_text(n, "✅ SentryEye: WhatsApp configurado correctamente. Escribe *ayuda* para ver las consultas.")
                out.append("%s: enviado" % n)
            except WaError as e:
                out.append("%s: %s" % (n, e))
        return out

    # ---------- avisos ----------

    def alert(self, text, ev=None):
        if not self.ready() or self.muted():
            return
        for n in self.recipients():
            try:
                extra = ""
                if ev and ev.get("clip") and not self.in_window(n) and self.cfg()["videos"]:
                    extra = "\nResponde VIDEO para recibir la grabación."
                self.send_text(n, text + extra)
            except WaError as e:
                log.warning("%s -> %s", n, e)
                self._error(str(e))

    def send_clip(self, m, path, caption):
        """Llamado por Cámaras cuando la grabación ya está completa."""
        if not self.ready() or not self.cfg()["videos"] or self.muted():
            return "desactivado"
        res = []
        for n in self.recipients():
            try:
                self.send_video(n, path, caption)
                res.append("ok")
            except WaError as e:
                if str(e) in ("grande", "ventana"):
                    res.append("aviso" if str(e) == "ventana" else "demasiado grande")
                    if str(e) == "grande" and self.in_window(n):
                        try:
                            self.send_text(n, "🎥 %s\nEl vídeo pasa de 16 MB: míralo en la app (Cámaras)." % caption)
                        except WaError:
                            pass
                else:
                    res.append(str(e))
                    self._error(str(e))
        return ", ".join(sorted(set(res))) or "sin destinatarios"

    def _error(self, msg):
        now = self.clock()
        st = self._state()
        if now - (st.get("err_at") or 0) < 3600:
            return
        st["err_at"] = now
        self._save_state(st)
        try:
            self.b._emit({"ts": now, "vin": self.b.settings.get("vin"), "vehicle": self.b.settings.get("vehicle_name") or "Tesla",
                          "severity": 1, "category": "sistema", "type": "SEND_ERROR", "zone": "WhatsApp",
                          "title": "Error al enviar por WhatsApp", "detail": msg[:200], "notify": None, "sentry": None,
                          "recording": None, "no_wa": True})
        except Exception:
            log.exception("aviso de error")

    # ---------- llamadas ----------

    def _calls_today(self):
        now = self.clock()
        return len([t for t in self._state()["call_log"] if now - t < 86400])

    def call_alert(self, text, ev=None):
        c = self.cfg()
        if not (self.ready() and c["calls"]["enabled"]) or self.muted():
            return
        now = self.clock()
        freq = c["calls"]["frequency"]
        if freq == "critical" and (ev or {}).get("severity", 0) < 2:
            return
        if freq == "hourly" and now - self._last_call < 3600:
            return
        if self._calls_today() >= c["calls"]["max_day"]:
            log.info("Llamadas: límite diario alcanzado")
            return
        self._last_call = now
        for n in self.recipients():
            try:
                self.call(n, text)
            except NoCallPermission as e:
                log.info("Llamada a %s: %s", n, e)
            except WaError as e:
                log.warning("Llamada a %s: %s", n, e)
                self._error(str(e))

    def permission(self, n, refresh=False):
        st = self._state()
        p = st["perm"].get(n) or {}
        if not refresh and p.get("status") == "granted" and (not p.get("exp") or p["exp"] > self.clock()):
            return "granted"
        try:
            r = self._api("GET", "%s/call_permissions?user_wa_id=%s" % (self.cfg()["phone_id"], n))
            perm = r.get("permission") or {}
            status = perm.get("status") or "no_permission"
            st = self._state()
            st["perm"][n] = {"status": status, "exp": perm.get("expiration_time") or 0, "at": self.clock()}
            self._save_state(st)
            return status
        except WaError as e:
            log.info("Permiso de llamadas de %s: %s", n, e)
            return p.get("status") or "no_permission"

    def ask_permission(self, n):
        """Pide permiso para llamar. Meta limita: 1 cada 24 h y 2 cada 7 días por número."""
        now = self.clock()
        st = self._state()
        asked = [t for t in (st["perm_asked"].get(n) or []) if now - t < 7 * 86400]
        if (asked and now - asked[-1] < 86400) or len(asked) >= 2:
            raise WaError("Meta solo deja pedir permiso 1 vez al día y 2 por semana; ya se pidió.")
        c = self.cfg()
        body_txt = "SentryEye quiere poder llamarte cuando haya una alerta del coche o de las cámaras."
        if self.in_window(n):
            self._msg(n, {"type": "interactive", "interactive": {
                "type": "call_permission_request", "action": {"name": "call_permission_request"},
                "body": {"text": body_txt}}})
        elif c["calls"]["perm_template"]:
            self._msg(n, {"type": "template", "template": {
                "name": c["calls"]["perm_template"], "language": {"code": c["template_lang"] or "es"}}})
        else:
            raise WaError("Para pedir el permiso escribe antes «hola» al bot (o crea la plantilla de permiso).")
        st = self._state()
        st["perm_asked"][n] = asked + [now]
        self._save_state(st)
        return True

    def call(self, n, text):
        st = self._state()
        if (st["unanswered"].get(n) or 0) >= 3:
            # Meta avisa al usuario con 2 llamadas sin contestar y retira el permiso con 4: se para antes.
            raise NoCallPermission("3 llamadas seguidas sin contestar: pausadas hasta que escribas al bot o contestes.")
        if self.permission(n) != "granted":
            try:
                self.ask_permission(n)
                self.send_text(n, "📞 Para recibir llamadas de alerta acepta el permiso que te acabo de enviar.")
            except WaError as e:
                log.info("%s", e)
            raise NoCallPermission("sin permiso de llamadas")
        r = self._api("POST", "%s/calls" % self.cfg()["phone_id"], {
            "messaging_product": "whatsapp", "to": n, "action": "connect",
            "session": {"sdp_type": "offer", "sdp": sdp_offer()},
            "biz_opaque_callback_data": "centryeye-alerta"})
        cid = ((r.get("calls") or [{}])[0]).get("id") or r.get("id") or ""
        now = self.clock()
        st = self._state()
        st["call_log"] = [t for t in st["call_log"] if now - t < 86400] + [now]
        self._save_state(st)
        with self._lock:
            self.calls[cid] = {"to": n, "ts": now, "text": text, "answered": False}
        ring = self.cfg()["calls"]["ring"]
        t = threading.Timer(ring, self._timeout, args=(cid,))
        t.daemon = True
        t.start()
        return cid

    def _terminate(self, cid):
        try:
            self._api("POST", "%s/calls" % self.cfg()["phone_id"],
                      {"messaging_product": "whatsapp", "call_id": cid, "action": "terminate"})
        except WaError as e:
            log.info("Colgar %s: %s", cid, e)

    def _timeout(self, cid):
        with self._lock:
            c = self.calls.pop(cid, None)
        if not c or c["answered"]:
            return
        self._terminate(cid)
        st = self._state()
        st["unanswered"][c["to"]] = (st["unanswered"].get(c["to"]) or 0) + 1
        self._save_state(st)

    def _answered(self, cid):
        with self._lock:
            c = self.calls.get(cid)
            if not c:
                return
            c["answered"] = True
            self.calls.pop(cid, None)
        st = self._state()
        st["unanswered"][c["to"]] = 0
        self._save_state(st)
        time.sleep(1.5)
        self._terminate(cid)
        try:
            self.send_text(c["to"], "📞 Te he llamado por esta alerta:\n" + c["text"])
        except WaError as e:
            log.info("%s", e)

    # ---------- webhook ----------

    def verify(self, q):
        """GET de verificación de Meta."""
        if q.get("hub.mode") == "subscribe" and q.get("hub.verify_token") and \
                hmac.compare_digest(q.get("hub.verify_token"), self.cfg()["verify_token"] or "\0"):
            return q.get("hub.challenge") or ""
        return None

    def check_signature(self, raw, header):
        secret = self.cfg()["app_secret"]
        if not secret:
            return True
        want = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        return hmac.compare_digest(want, header or "")

    def webhook(self, data):
        for entry in data.get("entry") or []:
            for ch in entry.get("changes") or []:
                v = ch.get("value") or {}
                if ch.get("field") == "calls" or v.get("calls"):
                    for call in v.get("calls") or []:
                        if call.get("event") == "connect" or (call.get("session") or {}).get("sdp_type") == "answer":
                            threading.Thread(target=self._answered, args=(call.get("id"),), daemon=True).start()
                for m in v.get("messages") or []:
                    try:
                        self._incoming(m)
                    except Exception:
                        log.exception("mensaje entrante")
        return {"ok": True}

    def _incoming(self, m):
        n = _digits(m.get("from"))
        if n not in self.recipients():
            log.info("Mensaje de WhatsApp de un número no autorizado: ignorado")
            return
        st = self._state()
        st["last_in"][n] = self.clock()
        st["unanswered"][n] = 0
        self._save_state(st)
        t = m.get("type")
        if t == "interactive":
            it = m.get("interactive") or {}
            if it.get("type") == "call_permission_reply":
                r = it.get("call_permission_reply") or {}
                ok = r.get("response") == "accept"
                st = self._state()
                st["perm"][n] = {"status": "granted" if ok else "denied",
                                 "exp": 0 if r.get("is_permanent") else (r.get("expiration_timestamp") or 0),
                                 "at": self.clock()}
                self._save_state(st)
                self.send_text(n, "📞 Perfecto: te llamaré cuando haya una alerta." if ok else
                               "De acuerdo, no te llamaré. Escribe *llamadas* si cambias de idea.")
                return
            text = ((it.get("button_reply") or {}).get("title") or (it.get("list_reply") or {}).get("title") or "")
        elif t == "button":
            text = (m.get("button") or {}).get("text") or ""
        else:
            text = (m.get("text") or {}).get("body") or ""
        if not self.cfg()["commands"]:
            return
        reply = self.command(text, n)
        if reply:
            self.send_text(n, reply)

    # ---------- órdenes ----------

    def command(self, text, n=None):
        raw = (text or "").strip()
        t = _norm(raw)
        if not t:
            return None
        words = t.split(" ")
        w0 = words[0]
        arg = words[1] if len(words) > 1 else ""
        pin = next((x for x in raw.split() if x.isdigit() and 4 <= len(x) <= 8), None)
        if w0 in ("ayuda", "help", "menu", "hola", "?", "comandos", "ordenes"):
            return HELP
        if w0 == "estado":
            return self._status()
        if w0 in ("ubicacion", "donde", "localizacion", "ubi"):
            return self._where(n)
        if w0 == "caja":
            return self._box()
        if w0 in ("video", "grabacion", "clip"):
            return self._last_video(n)
        if w0 == "llamadas":
            try:
                self.ask_permission(n)
                return "📞 Te he enviado la petición de permiso de llamadas: acéptala para recibirlas."
            except WaError as e:
                return "No se pudo pedir el permiso: %s" % e
        if w0 == "silencio":
            st = self._state()
            if arg in ("off", "no", "fin", "0"):
                st["mute_until"] = 0
                self._save_state(st)
                return "🔔 Avisos reactivados."
            hours = int(re.sub(r"\D", "", arg) or 1)
            st["mute_until"] = self.clock() + max(1, min(72, hours)) * 3600
            self._save_state(st)
            return "🔕 Avisos en pausa %d h. Escribe *silencio off* para reactivarlos." % max(1, min(72, hours))
        if w0 in ("bloquear", "cerrar", "lock", "desbloquear", "abrir", "unlock", "pitar", "claxon", "pita", "bocina",
                  "luces", "destellar", "rafaga", "despertar", "centinela", "clima", "climatizador", "aire", "carga"):
            return "ℹ️ SentryEye solo vigila y avisa: no envía órdenes al coche. Usa la app de Tesla."
        return "No te he entendido. Escribe *ayuda* para ver las consultas."

    def _status(self):
        st = self.b.public_state()
        v = st.get("vehicle") or {}
        if not v:
            return "Aún no hay datos del coche."
        when = time.strftime("%d/%m %H:%M", time.localtime(v.get("last_seen") or self.clock()))
        lines = ["🚗 *%s*" % (v.get("name") or st.get("vehicle_name") or "Tesla"),
                 "🔋 Batería: %s%%" % (v.get("battery") if v.get("battery") is not None else "--"),
                 "🔒 %s" % ("Cerrado" if v.get("locked") else "Abierto" if v.get("locked") is False else "Cierre: --"),
                 "🛡️ Centinela: %s" % (v.get("sentry_label") or "--"),
                 "📶 %s · último dato %s" % ("En línea" if v.get("online") else "Dormido / sin conexión", when)]
        if v.get("speed_kmh"):
            lines.insert(2, "🏁 En marcha: %s km/h" % round(v["speed_kmh"]))
        return "\n".join(lines)

    def _where(self, n):
        loc = None
        try:
            loc = self.b._car_location()
        except Exception:  # noqa
            pass
        if not loc:
            return "Aún no sé dónde está el coche."
        if n:
            try:
                self._msg(n, {"type": "location", "location": {"latitude": loc[0], "longitude": loc[1],
                                                               "name": self.b.settings.get("vehicle_name") or "Tesla"}})
                return None
            except WaError:
                pass
        return "📍 https://maps.google.com/?q=%.6f,%.6f" % (loc[0], loc[1])

    def _box(self):
        cams = getattr(self.b, "cameras", None)
        if not cams:
            return "Cámaras no disponibles."
        s = cams.box_info()
        if not s.get("seen"):
            return "📦 La Box Car aún no se ha conectado nunca."
        parts = ["📦 Box Car %s" % ("en línea" if s.get("online") else "SIN CONEXIÓN"),
                 "Versión %s" % (s.get("version") or "?")]
        if s.get("temp") is not None:
            parts.append("🌡️ %s °C" % s["temp"])
        if s.get("usb_total"):
            parts.append("💾 USB %.1f/%.1f GB libres" % ((s.get("usb_free") or 0) / 1e9, s["usb_total"] / 1e9))
        if s.get("disk_total"):
            parts.append("SD %.1f/%.1f GB libres" % ((s.get("disk_free") or 0) / 1e9, s["disk_total"] / 1e9))
        if s.get("queue"):
            parts.append("📤 %s pendientes de subir" % s["queue"])
        return "\n".join(parts)

    def _last_video(self, n):
        cams = getattr(self.b, "cameras", None)
        items = [m for m in (cams.list(20) if cams else []) if m.get("status") == "listo"]
        if not items:
            return "No hay grabaciones."
        m = items[0]
        name = "mosaic.mp4" if "mosaic.mp4" in m["files"] else next((f for f in m["files"] if f.endswith(".mp4")), None)
        p = cams.path(m["id"], name) if name else None
        if not p:
            return "La última grabación no tiene vídeo."
        cap = "🎥 %s · %s" % (m.get("reason_text") or "", time.strftime("%d/%m %H:%M", time.localtime(m["ts"])))
        try:
            self.send_video(n, p, cap)
            return None
        except WaError as e:
            if str(e) == "grande" and "front.mp4" in m["files"]:
                try:
                    self.send_video(n, cams.path(m["id"], "front.mp4"), cap + " (cámara delantera)")
                    return None
                except WaError:
                    pass
            return cap + "\nEl vídeo pasa de 16 MB: míralo en la app (Cámaras)." if str(e) == "grande" else "❌ %s" % e


def sdp_offer():
    """Oferta WebRTC (solo audio Opus). El bot no habla: la llamada sirve para que suene el teléfono."""
    ufrag = base64.b32encode(os.urandom(5)).decode().lower()[:8]
    pwd = base64.b64encode(os.urandom(18)).decode().replace("+", "a").replace("/", "b")[:24]
    fp = ":".join("%02X" % b for b in hashlib.sha256(os.urandom(64)).digest())
    sid = int.from_bytes(os.urandom(6), "big")
    lines = ["v=0", "o=- %d 2 IN IP4 127.0.0.1" % sid, "s=-", "t=0 0", "a=group:BUNDLE 0", "a=msid-semantic: WMS centryeye",
             "m=audio 9 UDP/TLS/RTP/SAVPF 111", "c=IN IP4 0.0.0.0", "a=rtcp:9 IN IP4 0.0.0.0",
             "a=ice-ufrag:" + ufrag, "a=ice-pwd:" + pwd, "a=ice-options:trickle", "a=fingerprint:sha-256 " + fp,
             "a=setup:actpass", "a=mid:0", "a=sendrecv", "a=msid:centryeye audio0", "a=rtcp-mux",
             "a=rtpmap:111 opus/48000/2", "a=rtcp-fb:111 transport-cc", "a=fmtp:111 minptime=10;useinbandfec=1",
             "a=ssrc:%d cname:centryeye" % (sid & 0x7fffffff)]
    return "\r\n".join(lines) + "\r\n"
