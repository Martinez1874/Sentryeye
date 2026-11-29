"""Correo: recordatorios de mantenimiento por e-mail (SMTP).

Se configura en Servidor → E-mail con una cuenta de Google (Gmail) u otra:
- Gmail: smtp.gmail.com, puerto 587 (STARTTLS) y una «contraseña de aplicación» de Google
  (Cuenta de Google → Seguridad → Verificación en dos pasos → Contraseñas de aplicaciones).
- Outlook/Hotmail, iCloud, Yahoo u otro servidor: los mismos datos que en cualquier programa de correo.
Los datos se guardan en settings.json → "mail". Cada aviso de mantenimiento (los mismos que salen en pantalla)
se envía también al correo de destino.
"""
import http.client
import json
import logging
import re
import socket
import smtplib
import urllib.error
import urllib.request
import ssl
import threading
import time
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

log = logging.getLogger("mail")

PRESETS = {
    "google": {"label": "Google (Gmail)", "host": "smtp.gmail.com", "port": 587, "security": "starttls",
               "help": "Usa una «contraseña de aplicación» de Google, no tu contraseña normal: Cuenta de Google → "
                       "Seguridad → Verificación en dos pasos → Contraseñas de aplicaciones."},
    "outlook": {"label": "Outlook / Hotmail", "host": "smtp-mail.outlook.com", "port": 587, "security": "starttls",
                "help": "Si tu cuenta tiene verificación en dos pasos, crea una contraseña de aplicación."},
    "icloud": {"label": "iCloud", "host": "smtp.mail.me.com", "port": 587, "security": "starttls",
               "help": "Necesitas una contraseña específica de app (appleid.apple.com → Inicio de sesión y seguridad)."},
    "yahoo": {"label": "Yahoo", "host": "smtp.mail.yahoo.com", "port": 465, "security": "ssl",
              "help": "Genera una contraseña de aplicación en la seguridad de tu cuenta de Yahoo."},
    "brevo": {"label": "Brevo (por HTTPS, sin puertos de correo)", "host": "api.brevo.com", "port": 443, "security": "https",
              "help": "Para cuando el router o el proveedor bloquean el correo (puertos 587 y 465). Crea una cuenta gratis en "
                      "brevo.com (300 correos al día), valida tu correo como remitente y crea una clave API (SMTP y API → "
                      "Claves API). Pon tu correo en «Tu correo» y la clave API en «Contraseña»."},
    "other": {"label": "Otro servidor", "host": "", "port": 587, "security": "starttls",
              "help": "Escribe los datos SMTP que te da tu proveedor de correo."},
}
SECURITY = {"starttls": "STARTTLS (normalmente puerto 587)", "ssl": "SSL/TLS (normalmente puerto 465)", "none": "Sin cifrar",
            "https": "HTTPS (Brevo)"}


class MailError(Exception):
    pass


class Mailer:
    def __init__(self, bridge, smtp_factory=None):
        self.b = bridge
        self._smtp = smtp_factory          # para las pruebas
        self.last = None                   # {"ts", "ok", "msg"}

    # ---------- ajustes ----------

    def cfg(self):
        return dict(self.b.settings.get("mail") or {})

    def configured(self):
        c = self.cfg()
        return bool(c.get("enabled") and c.get("host") and c.get("to"))

    def save(self, f):
        old = self.cfg()
        provider = f.get("provider") if f.get("provider") in PRESETS else "other"
        p = PRESETS[provider]
        host = (f.get("host") or "").strip() or p["host"]
        try:
            port = int(f.get("port") or p["port"])
        except ValueError:
            raise MailError("El puerto tiene que ser un número.")
        sec = f.get("security") if f.get("security") in SECURITY else p["security"]
        sec = self._mode({"port": port, "security": sec, "provider": provider})
        if provider == "brevo":
            host, port, sec = "api.brevo.com", 443, "https"
            if "@" not in (f.get("user") or ""):
                raise MailError("Con Brevo, «Tu correo» es el remitente que validaste en Brevo.")
        user = (f.get("user") or "").strip()
        to = (f.get("to") or "").strip() or user
        pw = f.get("password") or ""
        if provider == "google":
            pw = pw.replace(" ", "")      # la contraseña de aplicación de Google viene en grupos de 4 letras
        if provider == "brevo":
            pw = "".join(pw.split())
        # al cambiar de cuenta (p. ej. de Gmail a Brevo) no se reutiliza la contraseña de la anterior
        if not pw and old.get("password") and old.get("provider") not in (None, provider):
            raise MailError("Has cambiado de cuenta: escribe la contraseña (o la clave API) de %s." % p["label"].split(" (")[0])
        if provider == "brevo":
            key = pw or old.get("password", "")
            if key.startswith("xsmtpsib-"):
                raise MailError("Esa es la clave SMTP de Brevo. Hace falta la clave API: en Brevo, «SMTP y API» → pestaña "
                                "«Claves API» → «Generar una nueva clave API». Empieza por «xkeysib-».")
            bad = self.key_problem(key)
            if bad:
                raise MailError("La clave API de Brevo no sirve: %s." % bad)
        if not host:
            raise MailError("Falta el servidor SMTP.")
        if not to or "@" not in to:
            raise MailError("Escribe el correo al que se enviarán los recordatorios.")
        if user and "@" not in user and provider in ("google", "outlook", "icloud", "yahoo"):
            raise MailError("El usuario es tu dirección de correo completa.")
        c = {"enabled": f.get("enabled", "1") == "1", "provider": provider, "host": host, "port": port, "security": sec,
             "user": user, "password": pw if pw else old.get("password", ""), "to": to,
             "from_name": (f.get("from_name") or "SentryEye").strip()[:60] or "SentryEye"}
        self.b.settings.update(mail=c)
        return c

    def clear(self):
        self.b.settings.update(mail={})

    # ---------- envío ----------

    @staticmethod
    def _mode(c):
        """El cifrado depende del puerto: 465 = SSL directo; 587 o 25 = STARTTLS. Si el puerto y la opción elegida no
        casan (la causa de «WRONG_VERSION_NUMBER» y de «Connection unexpectedly closed»), manda el puerto."""
        if c.get("security") == "https" or c.get("provider") == "brevo":
            return "https"
        port = int(c.get("port") or 587)
        if port == 465:
            return "ssl"
        if port in (587, 25, 2525):
            return "none" if c.get("security") == "none" and port == 25 else "starttls"
        return c.get("security") or "starttls"

    def _connect(self, c):
        c = dict(c, security=self._mode(c))
        if self._smtp:
            return self._smtp(c)
        ctx = ssl.create_default_context()
        if c["security"] == "ssl":
            s = smtplib.SMTP_SSL(c["host"], int(c["port"]), timeout=20, context=ctx)
        else:
            s = smtplib.SMTP(c["host"], int(c["port"]), timeout=20)
            s.ehlo()
            if c["security"] == "starttls":
                s.starttls(context=ctx)
                s.ehlo()
        if c.get("user"):
            s.login(c["user"], c.get("password") or "")
        return s

    @staticmethod
    def _explain(e):
        t = str(e)
        if "WRONG_VERSION_NUMBER" in t or "unexpectedly closed" in t.lower():
            return "el puerto y el cifrado no casan (465 = SSL, 587 = STARTTLS)"
        if isinstance(e, (TimeoutError, OSError)) and ("timed out" in t or "Network is unreachable" in t):
            return "no hay conexión con el servidor de correo (¿el router o el proveedor bloquean el puerto?)"
        if "Name or service not known" in t or "getaddrinfo" in t or "nodename" in t:
            return "no se encuentra el servidor de correo: revisa el nombre (por ejemplo smtp.gmail.com)"
        if "CERTIFICATE_VERIFY_FAILED" in t:
            return "el certificado del servidor de correo no es válido"
        return t[:160]

    def send(self, subject, text, html=None, cfg=None):
        c = cfg or self.cfg()
        if not c.get("host") or not c.get("to"):
            raise MailError("El correo no está configurado.")
        m = EmailMessage()
        m["Subject"] = subject
        sender = c.get("user") or c["to"]
        m["From"] = formataddr((c.get("from_name") or "SentryEye", sender))
        m["To"] = c["to"]
        m["Message-ID"] = make_msgid(domain=(sender.split("@")[-1] if "@" in sender else "centryeye.local"))
        m.set_content(text)
        if html:
            m.add_alternative(html, subtype="html")
        # primero lo guardado; si la conexión falla, se prueban 587 (STARTTLS) y 465 (SSL)
        tries, seen = [], set()
        for port in (int(c.get("port") or 587), 587, 465):
            k = (port, self._mode(dict(c, port=port)))
            if k not in seen:
                seen.add(k)
                tries.append(port)
        if self._mode(c) == "https":
            return self._send_https(c, subject, text, html)
        first_err = None
        errs = {}
        for port in tries:
            cc = dict(c, port=port)
            try:
                s = self._connect(cc)
                try:
                    s.send_message(m)
                finally:
                    try:
                        s.quit()
                    except Exception:
                        pass
            except smtplib.SMTPAuthenticationError:
                self.last = {"ts": time.time(), "ok": False, "msg": "Usuario o contraseña rechazados por el servidor de correo"}
                raise MailError("El servidor de correo rechazó el usuario o la contraseña. Con Gmail hace falta una "
                                "«contraseña de aplicación» (no la contraseña normal), y el usuario es el correo completo.")
            except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, ssl.SSLError, ConnectionError,
                    TimeoutError, OSError) as e:
                first_err = first_err or e
                errs[port] = e
                log.info("SMTP %s:%s falló (%s); probando otra forma", c["host"], port, e)
                continue
            except smtplib.SMTPException as e:
                self.last = {"ts": time.time(), "ok": False, "msg": str(e)[:160]}
                raise MailError("El servidor de correo no aceptó el mensaje: %s" % e)
            fixed = ""
            if port != int(c.get("port") or 0) or self._mode(cc) != c.get("security"):
                # se guarda la forma que ha funcionado
                if cfg is None or cfg == self.cfg():
                    nc = dict(self.cfg() or c, port=port, security=self._mode(cc))
                    self.b.settings.update(mail=nc)
                fixed = " (puerto %d, %s)" % (port, "SSL" if self._mode(cc) == "ssl" else "STARTTLS")
            self.last = {"ts": time.time(), "ok": True, "msg": "Enviado a %s%s" % (c["to"], fixed)}
            return True
        if len(errs) > 1 and all(self._cut(e) for e in errs.values()):
            why = ("el servidor de correo no responde como debería en ningún puerto (587: %s; 465: %s). Algo entre el Synology "
                   "e internet intercepta el correo (router, firewall, antivirus o el proveedor). Pulsa «Diagnosticar conexión» "
                   "o usa Brevo, que envía por HTTPS" % (self._short(errs.get(587)), self._short(errs.get(465))))
        else:
            why = self._explain(first_err)
        self.last = {"ts": time.time(), "ok": False, "msg": why}
        raise MailError("No se pudo enviar: %s." % why)

    @staticmethod
    def _cut(e):
        t = str(e)
        return "WRONG_VERSION_NUMBER" in t or "unexpectedly closed" in t.lower() or isinstance(e, (ssl.SSLError, ConnectionError))

    @staticmethod
    def _short(e):
        if e is None:
            return "sin probar"
        t = str(e)
        if "WRONG_VERSION_NUMBER" in t:
            return "lo que contesta no es SSL"
        if "unexpectedly closed" in t.lower():
            return "cierra la conexión"
        return t[:60]

    # ---------- envío por HTTPS (Brevo) ----------

    BREVO_KEY = re.compile(r"^xkeysib-[0-9a-f]{64}-[A-Za-z0-9]{6,40}$")

    def _http(self, method, path, key, body=None):
        """Petición a la API de Brevo con la cabecera «api-key» exactamente en minúsculas
        (urllib la cambia a «Api-key» y Brevo responde «Key not found»)."""
        conn = http.client.HTTPSConnection("api.brevo.com", 443, timeout=20, context=ssl.create_default_context())
        try:
            conn.putrequest(method, path, skip_accept_encoding=True)
            conn.putheader("api-key", key)
            conn.putheader("accept", "application/json")
            data = json.dumps(body).encode() if body is not None else None
            if data is not None:
                conn.putheader("content-type", "application/json")
                conn.putheader("content-length", str(len(data)))
            conn.endheaders(data)
            r = conn.getresponse()
            raw = r.read().decode("utf-8", "replace")
            try:
                js = json.loads(raw) if raw.strip() else {}
            except ValueError:
                js = {"message": raw[:200]}
            return r.status, js
        finally:
            conn.close()

    @classmethod
    def key_problem(cls, key):
        """Por qué una clave de Brevo no puede ser buena (o None)."""
        if not key:
            return "falta la clave API"
        if key.startswith("xsmtpsib-"):
            return "es la clave SMTP; hace falta la clave API (empieza por «xkeysib-»)"
        if not key.startswith("xkeysib-"):
            return "la clave API de Brevo empieza por «xkeysib-»"
        if "*" in key or "…" in key or "..." in key or len(key) < 80:
            return ("está recortada (tiene %d caracteres y una completa tiene unos 90). Brevo solo la enseña entera al crearla: "
                    "en la lista sale tapada. Crea una clave nueva y cópiala en ese momento" % len(key))
        if not re.match(r"^xkeysib-[A-Za-z0-9-]+$", key):
            return "tiene caracteres que no son de una clave de Brevo (¿se ha copiado algo de más?)"
        return None

    def brevo_account(self, key):
        """Comprueba la clave: devuelve el correo de la cuenta de Brevo."""
        st, js = self._http("GET", "/v3/account", key)
        if st == 401:
            msg = js.get("message") or ""
            if "ip" in msg.lower():
                raise MailError("Brevo no deja usar la clave desde la IP de tu Synology: en Brevo → Seguridad → «IP autorizadas» "
                                "desactiva el bloqueo de IP o añade tu IP.")
            raise MailError("Brevo no reconoce la clave API (%s). Si la copiaste de la lista de claves, está recortada: crea una "
                            "clave nueva en «SMTP y API» → «Claves API» y cópiala en el momento de crearla." % (msg or st))
        if st >= 300:
            raise MailError("Brevo respondió %s: %s" % (st, js.get("message") or ""))
        return js.get("email") or ""

    def _send_https(self, c, subject, text, html):
        key = c.get("password") or ""
        bad = self.key_problem(key)
        if bad:
            self.last = {"ts": time.time(), "ok": False, "msg": "Clave de Brevo: " + bad}
            raise MailError("La clave API de Brevo no sirve: %s." % bad)
        body = {"sender": {"name": c.get("from_name") or "SentryEye", "email": c.get("user")},
                "to": [{"email": c["to"]}], "subject": subject, "textContent": text,
                "htmlContent": html or "<pre>%s</pre>" % _e(text)}
        try:
            st, js = self._http("POST", "/v3/smtp/email", key, body)
        except (OSError, http.client.HTTPException) as e:
            self.last = {"ts": time.time(), "ok": False, "msg": str(e)[:160]}
            raise MailError("No se pudo conectar con Brevo: %s" % e)
        msg = js.get("message") or ""
        if st == 401:
            self.last = {"ts": time.time(), "ok": False, "msg": "Brevo: 401 %s" % msg}
            if "ip" in msg.lower():
                raise MailError("Brevo bloquea la IP de tu Synology: en Brevo → Seguridad → «IP autorizadas» desactiva el bloqueo "
                                "o añade tu IP.")
            raise MailError("Brevo no reconoce la clave API (%s…, %d caracteres): %s. Crea una clave nueva en «SMTP y API» → "
                            "«Claves API» y cópiala en el momento de crearla (luego solo se ve tapada)." % (key[:12], len(key), msg))
        if st >= 300:
            self.last = {"ts": time.time(), "ok": False, "msg": "Brevo: %s %s" % (st, msg)}
            hint = ""
            if "sender" in msg.lower() or "valid" in msg.lower():
                hint = " Revisa que «Tu correo» es un remitente validado en Brevo (Remitentes, dominios e IP dedicadas)."
            if "not yet activated" in msg.lower() or "activated" in msg.lower():
                hint = " Tu cuenta de Brevo aún no está activada para enviar correos transaccionales: escribe a su soporte."
            raise MailError("Brevo no envió el correo (%s): %s.%s" % (st, msg, hint))
        mid = (js.get("messageId") or "").strip("<>")
        self.last = {"ts": time.time(), "ok": True, "msg": "Brevo lo ha aceptado para %s%s. Si no llega en unos minutos, mira "
                     "en spam y en Brevo → Transaccional → Registros" % (c["to"], (" (id %s)" % mid[:40]) if mid else "")}
        return True

    # ---------- diagnóstico ----------

    def diagnose(self, host=None):
        """Qué contesta de verdad el servidor de correo en cada puerto (para ver si algo lo intercepta)."""
        c = self.cfg()
        host = host or c.get("host") or "smtp.gmail.com"
        out = []
        if self._mode(c) == "https":
            host = "api.brevo.com"
            try:
                socket.create_connection((host, 443), 8).close()
                out.append({"ok": True, "t": "Conexión HTTPS con %s" % host, "d": "correcta (puerto 443)"})
            except OSError as e:
                out.append({"ok": False, "t": "Conexión HTTPS con %s" % host, "d": str(e)[:120]})
            key = c.get("password") or ""
            bad = self.key_problem(key)
            if bad:
                out.append({"ok": False, "t": "Clave API (%s…, %d caracteres)" % (key[:12], len(key)), "d": bad})
            else:
                try:
                    acct = self.brevo_account(key)
                    out.append({"ok": True, "t": "Clave API", "d": "correcta: cuenta de Brevo %s" % (acct or "")})
                except MailError as e:
                    out.append({"ok": False, "t": "Clave API (%s…)" % key[:12], "d": str(e)})
                except OSError as e:
                    out.append({"ok": False, "t": "Clave API", "d": "no se pudo comprobar: %s" % e})
            self.diag = {"ts": time.time(), "host": host, "items": out}
            return self.diag
        try:
            ips = sorted({ai[4][0] for ai in socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)})
            out.append({"ok": True, "t": "Nombre %s" % host, "d": "se resuelve a " + ", ".join(ips[:4])})
        except OSError as e:
            out.append({"ok": False, "t": "Nombre %s" % host, "d": "no se encuentra (%s)" % e})
            self.diag = {"ts": time.time(), "host": host, "items": out}
            return self.diag
        ctx = ssl.create_default_context()

        def line(sk):
            data = b""
            sk.settimeout(8)
            while b"\n" not in data and len(data) < 2048:
                ch = sk.recv(512)
                if not ch:
                    break
                data += ch
            return data.decode("latin-1", "replace").strip()

        def cert_txt(sk):
            cert = sk.getpeercert() or {}
            iss = dict(x[0] for x in cert.get("issuer", ()))
            sub = dict(x[0] for x in cert.get("subject", ()))
            return "certificado de %s emitido por %s" % (sub.get("commonName", "?"), iss.get("organizationName") or iss.get("commonName", "?"))

        # 587 + STARTTLS
        try:
            sk = socket.create_connection((host, 587), 8)
            try:
                b = line(sk)
                if not b.startswith("220"):
                    out.append({"ok": False, "t": "Puerto 587", "d": "no contesta como un servidor de correo: %r" % b[:80]})
                else:
                    sk.sendall(b"EHLO centryeye.local\r\n")
                    ehlo = ""
                    sk.settimeout(8)
                    while True:
                        ch = sk.recv(4096).decode("latin-1", "replace")
                        if not ch:
                            break
                        ehlo += ch
                        if any(l[3:4] == " " for l in ehlo.splitlines() if len(l) > 3):
                            break
                    if "STARTTLS" not in ehlo.upper():
                        out.append({"ok": False, "t": "Puerto 587", "d": "contesta «%s» pero no ofrece STARTTLS: algo intercepta el "
                                    "correo" % b[:60]})
                    else:
                        sk.sendall(b"STARTTLS\r\n")
                        r = line(sk)
                        tls = ctx.wrap_socket(sk, server_hostname=host)
                        out.append({"ok": True, "t": "Puerto 587 (STARTTLS)", "d": "correcto: «%s» y %s" % (b[:50], cert_txt(tls))})
                        sk = tls
            finally:
                try:
                    sk.close()
                except Exception:
                    pass
        except ssl.SSLCertVerificationError as e:
            out.append({"ok": False, "t": "Puerto 587", "d": "el certificado no es el de %s (%s): algo intercepta el correo" % (host, e.verify_message)})
        except (OSError, ssl.SSLError) as e:
            out.append({"ok": False, "t": "Puerto 587", "d": "falla: %s" % (str(e)[:120] or type(e).__name__)})
        # 465 SSL directo
        try:
            raw = socket.create_connection((host, 465), 8)
            try:
                tls = ctx.wrap_socket(raw, server_hostname=host)
                b = line(tls)
                out.append({"ok": b.startswith("220"), "t": "Puerto 465 (SSL)", "d": "%s y contesta «%s»" % (cert_txt(tls), b[:50])})
                tls.close()
            except ssl.SSLError as e:
                try:
                    raw2 = socket.create_connection((host, 465), 8)
                    peek = line(raw2)
                    raw2.close()
                except OSError:
                    peek = ""
                out.append({"ok": False, "t": "Puerto 465", "d": "no habla SSL (%s)%s" % (
                    getattr(e, "reason", None) or str(e)[:60], (": contesta en claro «%s»" % peek[:60]) if peek else "")})
        except (OSError,) as e:
            out.append({"ok": False, "t": "Puerto 465", "d": "falla: %s" % (str(e)[:120] or type(e).__name__)})
        # conclusión
        if not any(i["ok"] for i in out[1:]):
            out.append({"ok": False, "t": "Conclusión", "d": "El Synology no puede hablar con el servidor de correo por los puertos "
                        "587 ni 465. Suele ser el router (filtro o «SMTP ALG»), un firewall/antivirus o el proveedor de internet. "
                        "Puedes desactivar ese filtro o elegir «Brevo», que envía por HTTPS (puerto 443)."})
        self.diag = {"ts": time.time(), "host": host, "items": out}
        return self.diag

    def test(self):
        c = self.cfg()
        if self._mode(c) == "https" and not self.key_problem(c.get("password") or ""):
            acct = self.brevo_account(c.get("password") or "")     # primero, ¿la clave es buena?
            self.account = acct
        return self.send("SentryEye: correo de prueba",
                         "Este es un correo de prueba de SentryEye.\n\nA partir de ahora recibirás aquí los recordatorios "
                         "de mantenimiento de tu coche cuando estén a punto de vencer.\n",
                         _html("Correo de prueba", "A partir de ahora recibirás aquí los recordatorios de mantenimiento "
                               "de tu coche cuando estén a punto de vencer."))

    def maintenance(self, car, item, detail, link=""):
        """Recordatorio de mantenimiento (en segundo plano: nunca bloquea al servidor)."""
        if not self.configured():
            return False
        subject = "SentryEye · Mantenimiento: %s" % item
        text = "%s\n\n%s\n\n%s" % (car, detail, ("Ver en SentryEye: " + link) if link else "")
        html = _html("Mantenimiento: revise avisos", "<b>%s</b><br>%s" % (_e(car), _e(detail)), link)

        def run():
            try:
                self.send(subject, text, html)
            except MailError as e:
                log.warning("Correo de mantenimiento no enviado: %s", e)
        threading.Thread(target=run, daemon=True).start()
        return True


def _e(s):
    import html
    return html.escape(str(s or ""))


def _html(title, body, link=""):
    btn = ('<p style="margin:22px 0 0"><a href="%s" style="background:#3e6ae1;color:#fff;text-decoration:none;'
           'padding:10px 18px;border-radius:8px;display:inline-block">Abrir SentryEye</a></p>' % _e(link)) if link else ""
    return ('<div style="font-family:Helvetica,Arial,sans-serif;background:#f4f4f5;padding:24px">'
            '<div style="max-width:520px;margin:auto;background:#fff;border-radius:12px;padding:24px;color:#171a20">'
            '<div style="font-size:13px;color:#5c5e62;letter-spacing:.08em">CENTRYEYE</div>'
            '<h2 style="margin:8px 0 14px;font-weight:600">%s</h2><div style="font-size:15px;line-height:1.55">%s</div>%s'
            '</div></div>' % (_e(title), body, btn))
