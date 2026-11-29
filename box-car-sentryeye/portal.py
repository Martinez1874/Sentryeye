#!/usr/bin/env python3
"""Raspberry Pi Box Car SentryEye · menú interno de la Box Car (página http://192.168.50.1 y comandos para «sudo sentryeye»).

  python3 portal.py serve                         página de configuración (puerto 80)
  python3 portal.py status                        estado de la Box Car
  python3 portal.py server URL TOKEN              servidor: probar, fijar su certificado si es propio y guardar
  python3 portal.py apn APN [USUARIO] [CLAVE] [PIN]   pen USB 4G/5G (APN vacío = HiLink)
  python3 portal.py modem                         estado del pen USB 4G/5G
  python3 portal.py nets [SSID CLAVE ...]         wifis guardadas para enviar (hasta 3)
  python3 portal.py scan                          wifis visibles
  python3 portal.py usb-resize 64G                crear de nuevo la memoria del coche (BORRA las grabaciones)
  python3 portal.py update                        actualizar desde el servidor
  python3 portal.py set|get|setjson CLAVE [VALOR] ajustes sueltos

La página pide usuario «caja» y la contraseña de la Box Car (por defecto la de su wifi: «sentryeye»).
"""
import base64
import glob
import hashlib
import hmac
import html
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONF = os.environ.get("SENTRYEYE_BOX_CONF", "/etc/sentryeye-box/config.json")
PIN_FILE = os.path.join(os.path.dirname(CONF), "server.pem")
HERE = os.path.dirname(os.path.abspath(__file__))
SERVICE = "sentryeye-box"


# ---------------- configuración ----------------

def load():
    try:
        with open(CONF) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(c):
    os.makedirs(os.path.dirname(CONF), exist_ok=True)
    tmp = CONF + ".tmp"
    with open(tmp, "w") as f:
        json.dump(c, f, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CONF)


def sh(cmd, timeout=30):
    try:
        p = subprocess.run(cmd, shell=isinstance(cmd, str), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
        return p.returncode, p.stdout.decode("utf-8", "replace").strip()
    except Exception as e:  # noqa
        return 1, str(e)


def restart_box():
    sh(["systemctl", "restart", SERVICE])


# ---------------- servidor ----------------

def normalize(url):
    url = (url or "").strip().rstrip("/")
    if url and "://" not in url:
        url = "https://" + url
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" or not u.hostname:
        raise ValueError("La dirección debe ser https://tu-dominio:6333")
    if not u.port:
        url = "https://%s:6333" % u.hostname     # SentryEye usa el puerto 6333
    return url


def fingerprint(pem):
    der = ssl.PEM_cert_to_DER_cert(pem)
    h = hashlib.sha256(der).hexdigest().upper()
    return ":".join(h[i:i + 2] for i in range(0, len(h), 2))


def ctx_with(pem=None):
    ctx = ssl.create_default_context()
    if pem:
        ctx.load_verify_locations(cadata=pem)
        ctx.verify_flags |= getattr(ssl, "VERIFY_X509_PARTIAL_CHAIN", 0)
    elif os.path.exists(PIN_FILE):
        ctx.load_verify_locations(PIN_FILE)
        ctx.verify_flags |= getattr(ssl, "VERIFY_X509_PARTIAL_CHAIN", 0)
    return ctx


def heartbeat(url, token, ctx):
    r = urllib.request.Request(url + "/api/v1/box/config", headers={
        "Authorization": "Bearer " + token, "User-Agent": "SentryEye-Box-Setup"})
    with urllib.request.urlopen(r, timeout=20, context=ctx) as resp:
        return json.loads(resp.read().decode())


def configure_server(url, token, trust=True):
    """Prueba el servidor. Si su certificado no es público (autofirmado de SentryEye), lo fija (primer uso)
    y devuelve la huella para que la compares con la del panel del servidor (Servidor → Puerto único)."""
    url = normalize(url)
    token = (token or "").strip()
    if not token:
        raise ValueError("Falta el token de la Box Car (panel del servidor → Cámaras → Configuración → Raspberry Pi Box Car SentryEye).")
    pinned, fp = None, None
    try:
        heartbeat(url, token, ctx_with())
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise ValueError("El servidor responde, pero el token no es válido.")
        raise ValueError("El servidor respondió con error %s." % e.code)
    except urllib.error.URLError as e:
        reason = getattr(e, "reason", e)
        if not isinstance(reason, ssl.SSLCertVerificationError):
            raise ValueError("No se pudo conectar con %s: %s" % (url, reason))
        if not trust:
            raise ValueError("El servidor usa un certificado propio. Acepta fijarlo para continuar.")
        u = urllib.parse.urlparse(url)
        pem = ssl.get_server_certificate((u.hostname, u.port or 6333), timeout=20)
        fp = fingerprint(pem)
        try:
            heartbeat(url, token, ctx_with(pem))
        except urllib.error.HTTPError as e2:
            if e2.code == 401:
                raise ValueError("El servidor responde, pero el token no es válido.")
            raise ValueError("El servidor respondió con error %s." % e2.code)
        except urllib.error.URLError as e2:
            raise ValueError("Certificado del servidor no válido para %s: %s" % (u.hostname, getattr(e2, "reason", e2)))
        pinned = pem
    c = load()
    c.update(server=url, token=token)
    save(c)
    if pinned:
        with open(PIN_FILE, "w") as f:
            f.write(pinned)
        os.chmod(PIN_FILE, 0o644)
    restart_box()
    return "Servidor guardado y conectado." + (
        " Certificado propio del servidor fijado. Huella SHA-256: %s" % fp if fp else "")


# ---------------- módem 4G/5G (pen USB) ----------------

def set_modem(apn, user="", password="", pin=""):
    """Datos móviles por el pen USB. HiLink (aparece como red por cable): no hace falta nada, deja el APN vacío.
    Módem normal: conexión «gsm» de NetworkManager (ModemManager) con APN, usuario, contraseña y PIN de la SIM."""
    sh("nmcli connection delete sentryeye-4g", 15)
    if not apn:
        return
    cmd = ["nmcli", "connection", "add", "type", "gsm", "ifname", "*", "con-name", "sentryeye-4g", "apn", apn,
           "connection.autoconnect", "yes", "connection.autoconnect-retries", "0", "ipv4.route-metric", "300"]
    if user:
        cmd += ["gsm.username", user]
    if password:
        cmd += ["gsm.password", password]
    if pin:
        cmd += ["gsm.pin", pin]
    code, out = sh(cmd, 20)
    if code:
        raise ValueError("No se pudo crear la conexión 4G: %s" % out[-200:])
    sh("nmcli connection up sentryeye-4g", 40)


def set_apn(apn):   # compatibilidad con el menú antiguo
    c = load()
    set_modem(apn, c.get("apn_user") or "", c.get("apn_password") or "", c.get("sim_pin") or "")


def modem_status():
    st = {"found": False}
    code, out = sh("mmcli -L -J", 10)
    try:
        lst = json.loads(out).get("modem-list") or []
    except ValueError:
        lst = []
    if lst:
        code, out = sh(["mmcli", "-m", lst[0], "-J"], 10)
        try:
            m = json.loads(out).get("modem") or {}
            g = m.get("generic") or {}
            states = {"connected": "conectado", "registered": "registrado en la red", "searching": "buscando red",
                      "connecting": "conectando", "disconnecting": "desconectando", "enabled": "activado", "enabling": "activándose",
                      "disabled": "desactivado", "locked": "bloqueado (falta el PIN)", "failed": "con error", "initializing": "iniciándose"}
            st.update(found=True, model=g.get("model"), state=states.get(g.get("state"), g.get("state")),
                      signal=(g.get("signal-quality") or {}).get("value"),
                      tech=", ".join(g.get("access-technologies") or []),
                      operator=((m.get("3gpp") or {}).get("operator-name")),
                      sim_lock=g.get("unlock-required"))
        except ValueError:
            pass
    # HiLink: el pen aparece como tarjeta de red (eth1/usb0) con IP 192.168.8.x o similar
    code, out = sh("ip -o -4 addr show", 5)
    for line in out.splitlines():
        p = line.split()
        if len(p) > 3 and (p[1].startswith("usb") or p[1].startswith("eth1") or p[1].startswith("enx")):
            st.update(hilink=True, hilink_if=p[1], hilink_ip=p[3])
    return st


# ---------------- memoria USB del coche ----------------

def usb_resize(size):
    """Vuelve a crear la memoria USB que ve el coche con otro tamaño. BORRA todas las grabaciones."""
    if not re.match(r"^\d{1,4}G$", size or ""):
        raise ValueError("Tamaño no válido: escribe por ejemplo 64G.")
    img = load().get("image", "/backingfiles/cam_disk.bin")
    script = """set -e
systemctl stop sentryeye-box sentryeye-usb
rm -f {img}
fallocate -l {size} {img}
echo 'start=2048, type=c' | sfdisk -q {img}
LOOP=$(losetup -f --show -o 1048576 {img})
mkfs.vfat -F 32 -n TESLACAM $LOOP > /dev/null
mkdir -p /mnt/tc-init && mount $LOOP /mnt/tc-init && mkdir -p /mnt/tc-init/TeslaCam && umount /mnt/tc-init
losetup -d $LOOP
systemctl start sentryeye-usb sentryeye-box
""".format(img=img, size=size)
    code, out = sh(["bash", "-c", script], 900)
    if code:
        sh("systemctl start sentryeye-usb sentryeye-box", 30)
        raise ValueError("No se pudo crear la memoria: %s" % out[-300:])
    return "Memoria USB del coche creada de nuevo (%s). Desconecta y vuelve a conectar el cable o espera a que el coche la detecte." % size


# ---------------- wifi ----------------

def wifi_scan():
    code, out = sh(["bash", os.path.join(HERE, "wifi.sh"), "scan"], 30)
    nets = []
    for line in out.splitlines():
        p = line.rsplit(":", 2)
        if len(p) == 3 and p[0]:
            nets.append({"ssid": p[0].replace("\\:", ":"), "signal": p[1], "security": p[2]})
    return nets


def networks(c=None):
    c = c or load()
    nets = [n for n in (c.get("wifi_networks") or []) if n.get("ssid")]
    if not nets and c.get("home_ssid"):
        nets = [{"ssid": c["home_ssid"], "password": c.get("home_password") or ""}]
    return nets[:3]


def apply_wifi():
    subprocess.Popen(["bash", "-c", "sleep 2; systemctl restart sentryeye-wifi"])


# ---------------- estado ----------------

def gb(v):
    return "%.1f GB" % (v / 1e9) if v else "—"


def status():
    c = load()
    work = c.get("work", "/var/lib/sentryeye-box")
    box = {}
    try:
        with open(os.path.join(work, "status.json")) as f:
            box = json.load(f)
    except (OSError, ValueError):
        pass
    st = {"version": "", "configured": bool(c.get("server") and c.get("token")), "server": c.get("server") or "",
          "wifi_mode": c.get("wifi_mode") or "ap", "ap_ssid": c.get("ap_ssid") or "", "apn": c.get("apn") or ""}
    try:
        with open(os.path.join(HERE, "sentryeye_box.py")) as f:
            for line in f:
                if line.startswith("VERSION"):
                    st["version"] = line.split("=")[1].strip().strip('"')
                    break
    except OSError:
        pass
    st["service"] = {"active": "en marcha", "activating": "arrancando", "failed": "con error", "inactive": "parado"}.get(
        sh(["systemctl", "is-active", SERVICE])[1], "—")
    try:
        st["car"] = any(open(p).read().strip() == "configured" for p in glob.glob("/sys/class/udc/*/state"))
    except OSError:
        st["car"] = None
    img = c.get("image", "/backingfiles/cam_disk.bin")
    st["usb_size"] = os.path.getsize(img) if os.path.exists(img) else None
    st["usb_free"], st["usb_total"] = box.get("usb_free"), box.get("usb_total")
    st["pending"] = len(glob.glob(os.path.join(work, "out", "*", "meta.json")))
    st["last_event"] = box.get("last_event")
    try:
        v = os.statvfs("/")
        st["sd_free"] = v.f_bavail * v.f_frsize
    except OSError:
        st["sd_free"] = None
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            st["temp"] = round(int(f.read()) / 1000.0, 1)
    except (OSError, ValueError):
        st["temp"] = None
    route = sh("ip route show default | head -1", 5)[1].split()
    st["out_if"] = route[route.index("dev") + 1] if "dev" in route else ""
    st["out_kind"] = ("wifi" if st["out_if"].startswith("wl") else "4G/5G (pen USB)" if st["out_if"] else "")
    code, out = sh("nmcli -t -f NAME,DEVICE connection show --active 2>/dev/null | grep ':wlan0' | cut -d: -f1", 5)
    if code == 0 and out == "sl-ap":
        st["wifi_now"] = "wifi propia de la Box Car"
    elif code == 0 and out:
        c2, ssid = sh(["nmcli", "-g", "802-11-wireless.ssid", "connection", "show", out], 5)
        st["wifi_now"] = ssid if c2 == 0 and ssid else out
    else:
        st["wifi_now"] = ""
    st["internet"] = False
    try:
        socket.create_connection(("1.1.1.1", 443), timeout=4).close()
        st["internet"] = True
    except OSError:
        pass
    st["ips"] = sh("hostname -I", 5)[1]
    return st


def status_text():
    s = status()
    yes = lambda v: "sí" if v else "no"   # noqa
    wifi = {"ap": "propia", "auto": "automática", "client": "wifis guardadas"}.get(s["wifi_mode"], s["wifi_mode"])
    return "\n".join([
        "Raspberry Pi Box Car SentryEye %s" % s["version"],
        "Servidor:        %s" % (s["server"] or "SIN CONFIGURAR"),
        "Servicio:        %s" % s["service"],
        "Coche conectado: %s" % ("—" if s["car"] is None else yes(s["car"])),
        "Memoria USB:     %s (libre %s)" % (gb(s["usb_size"]), gb(s["usb_free"])),
        "Libre en la SD:  %s" % gb(s["sd_free"]),
        "Pendientes:      %d evento(s) por enviar" % s["pending"],
        "Internet:        %s · salida por %s" % (yes(s["internet"]), s["out_kind"] or "—"),
        "Wifi:            modo %s · ahora %s" % (wifi, s["wifi_now"] or "—"),
        "IP:              %s" % (s["ips"] or "—"),
        "Temperatura:     %s °C" % (s["temp"] if s["temp"] is not None else "—"),
    ])


# ---------------- página web ----------------

CSS = """body{margin:0;background:#161718;color:#f4f4f5;font:15px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
main{max-width:680px;margin:0 auto;padding:22px 16px 60px}h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:0 0 10px}
h3{font-size:14px;margin:16px 0 0;color:#cfd1d6}.sub{color:#9b9ea4;margin:0 0 18px}
.card{background:#232427;border-radius:14px;padding:16px 18px;margin:0 0 14px}
label{display:block;color:#9b9ea4;font-size:13px;margin:10px 0 4px}input,select{width:100%;box-sizing:border-box;padding:11px 12px;border-radius:10px;
border:1px solid #3a3b3e;background:#1e1f21;color:#fff;font:inherit}button{margin-top:12px;padding:11px 16px;border:0;border-radius:10px;background:#3e6ae1;
color:#fff;font:inherit;font-weight:600;cursor:pointer}button.sec{background:#2c2d30}button.red{background:#b3262a}
.row{display:flex;justify-content:space-between;gap:12px;padding:6px 0;border-bottom:1px solid #2c2d30}.row span{color:#9b9ea4}.row b{text-align:right}
.g2{display:grid;grid-template-columns:1fr 1fr;gap:0 12px}.g3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:0 10px}
.ck{display:flex;gap:8px;align-items:center;color:#e6e7e9;font-size:14px;margin:10px 0 0}.ck input{width:auto}
.flash{padding:12px 14px;border-radius:10px;margin:0 0 14px;word-break:break-word}.ok{background:#173d24}.err{background:#4a1c1e}
pre{white-space:pre-wrap;font-size:12px;background:#0f1011;padding:12px;border-radius:10px;max-height:420px;overflow:auto}
.inl{display:inline-block;margin-right:8px}small{color:#9b9ea4}nav{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 14px}
nav a{background:#232427;color:#cfd1d6;padding:7px 11px;border-radius:999px;text-decoration:none;font-size:13px}
@media(max-width:520px){.g2,.g3{grid-template-columns:1fr}}"""


def page(body, flash=None):
    f = ""
    if flash:
        f = "<div class='flash %s'>%s</div>" % ("ok" if flash[0] == "ok" else "err", html.escape(flash[1]))
    return ("<!doctype html><html lang=es><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>Raspberry Pi Box Car SentryEye</title><style>%s</style></head><body><main><h1>Raspberry Pi Box Car SentryEye</h1>"
            "<p class=sub>Menú interno de la Raspberry Pi Box Car SentryEye: memoria USB de la dashcam y del Centinela, y envío de vídeos y avisos.</p>"
            "<nav><a href=#estado>Estado</a><a href=#envio>Dónde enviar</a><a href=#videos>Qué enviar</a><a href=#modem>Pen USB 4G</a>"
            "<a href=#wifi>Wifi</a><a href=#memoria>Memoria del coche</a><a href=#herr>Herramientas</a></nav>"
            "%s%s</main></body></html>" % (CSS, f, body)).encode()


def _sel(name, options, cur):
    return "<select name=%s>%s</select>" % (name, "".join(
        "<option value='%s'%s>%s</option>" % (html.escape(v, quote=True), " selected" if str(cur) == v else "", html.escape(t))
        for v, t in options))


def home_html():
    s, c, e = status(), load(), html.escape
    md = modem_status()
    rows = [("Versión", s["version"]), ("Servidor", s["server"] or "Sin configurar"), ("Servicio", s["service"]),
            ("Coche conectado", "—" if s["car"] is None else ("Sí, la usa como memoria USB" if s["car"] else "No")),
            ("Memoria USB del coche", "%s · libre %s" % (gb(s["usb_size"]), gb(s["usb_free"]))),
            ("Libre en la tarjeta", gb(s["sd_free"])), ("Eventos por enviar", str(s["pending"])),
            ("Internet", ("Sí, por " + (s["out_kind"] or "—")) if s["internet"] else "No"),
            ("Wifi ahora", s["wifi_now"] or "—"),
            ("Pen USB 4G/5G", ("%s · %s · señal %s%%" % (md.get("operator") or "sin operador", md.get("state") or "—", md.get("signal") or "—"))
             if md.get("found") else ("HiLink (%s)" % md.get("hilink_if") if md.get("hilink") else "No detectado")),
            ("Temperatura", "%s °C" % s["temp"] if s["temp"] is not None else "—")]
    st = "".join("<div class=row><span>%s</span><b>%s</b></div>" % (e(a), e(str(b))) for a, b in rows)
    tg = c.get("telegram") or {}
    v = c.get("videos") or {}
    dc, se, no = v.get("dashcam") or {}, v.get("sentry") or {}, v.get("notify") or {}
    q = [("", "La del servidor"), ("alta", "Alta"), ("media", "Media"), ("baja", "Baja")]
    yn = [("", "Lo del servidor"), ("1", "Sí"), ("0", "No")]

    def b2s(x):
        return "" if x is None else ("1" if x else "0")
    nets = networks(c) + [{}] * 3
    scan_list = "".join("<option value='%s'>" % e(n["ssid"], quote=True) for n in (wifi_scan() if s["wifi_now"] != "wifi propia de la Box Car" else []))
    mode = c.get("wifi_mode") or "ap"
    mode = "client" if mode == "home" else mode
    return (
        "<section class=card id=estado><h2>Estado</h2>%s</section>" % st
        # --- dónde enviar ---
        + "<section class=card id=envio><h2>1 · Dónde enviar los vídeos y avisos</h2>"
        "<form method=post action=/server><h3>Servidor SentryEye (principal)</h3>"
        "<label>Dirección del servidor</label><input name=server placeholder='https://tu-dominio:6333' value='%s'>"
        "<label>Token de la Box Car <small>(panel del servidor → Cámaras → Configuración → Raspberry Pi Box Car SentryEye)</small></label>"
        "<input name=token type=password placeholder='%s'>"
        "<label class=ck><input type=checkbox name=trust value=1 checked> Si el servidor usa su certificado propio, fijarlo "
        "(compara la huella con la del panel: Servidor → Puerto único)</label>"
        "<button>Probar y guardar</button></form>"
        "<form method=post action=/send><h3>Telegram directo desde la Box Car</h3>"
        "<label>Token del bot <small>(de @BotFather)</small></label><input name=tg_token type=password placeholder='%s'>"
        "<label>Chat(s) <small>(id numérico; varios separados por comas)</small></label><input name=tg_chat value='%s'>"
        "<label>Cuándo</label>%s"
        "<h3>Por qué red enviar los vídeos al servidor</h3>%s"
        "<button class=sec>Guardar</button></form></section>" % (
            e(c.get("server") or ""), "•••••• (guardado)" if c.get("token") else "",
            "•••••• (guardado)" if tg.get("token") else "", e(tg.get("chat") or ""),
            _sel("tg_mode", [("off", "No usar"), ("fallback", "Solo si el servidor no responde (2 min)"),
                             ("always", "Siempre (aviso y vídeo al momento, además del servidor)")],
                 tg.get("mode") if tg.get("token") else "off"),
            _sel("upload_via", [("any", "Cualquiera: 4G/5G o wifi"), ("wifi", "Solo wifi (ahorra datos: espera a una wifi guardada)")],
                 c.get("upload_via") or "any"))
        # --- qué enviar ---
        + "<section class=card id=videos><h2>2 · Qué grabaciones enviar</h2>"
        "<p class=sub>Por defecto se usa lo del servidor (Cámaras → Configuración). Lo que cambies aquí manda en esta Box Car.</p>"
        "<form method=post action=/videos><input type=hidden name=x value=1>"
        "<h3>Centinela</h3><div class=g3><div><label>Enviar</label>%s</div><div><label>Calidad</label>%s</div>"
        "<div><label>Duración (s)</label><input name=se_dur inputmode=numeric value='%s' placeholder='servidor'></div></div>"
        "<h3>Dashcam (botón de grabar)</h3><div class=g3><div><label>Enviar</label>%s</div><div><label>Calidad</label>%s</div>"
        "<div><label>Duración (s)</label><input name=dc_dur inputmode=numeric value='%s' placeholder='servidor'></div></div>"
        "<h3>Avisos</h3><div class=g3><div><label>Vídeo corto de aviso</label>%s</div><div><label>Vídeo completo</label>%s</div>"
        "<div><label>Aviso de poco espacio</label>%s</div></div>"
        "<label>Nombre del coche en los avisos</label><input name=car_name value='%s' placeholder='el del servidor'>"
        "<button class=sec>Guardar</button></form></section>" % (
            _sel("se_on", yn, b2s(se.get("enabled"))), _sel("se_q", q, se.get("quality") or ""), e(str(se.get("duration") or "")),
            _sel("dc_on", yn, b2s(dc.get("enabled"))), _sel("dc_q", q, dc.get("quality") or ""), e(str(dc.get("duration") or "")),
            _sel("no_early", yn, b2s(no.get("early_video"))), _sel("no_full", yn, b2s(no.get("full_video"))),
            _sel("no_low", yn, b2s(no.get("low_storage"))), e(c.get("car_name") or ""))
        # --- módem ---
        + "<section class=card id=modem><h2>3 · Pen USB 4G/5G (datos móviles)</h2>"
        "<p class=sub>%s</p><form method=post action=/modem>"
        "<label>Tipo</label>%s"
        "<div class=g2><div><label>APN</label><input name=apn value='%s' placeholder='p. ej. internet'></div>"
        "<div><label>PIN de la SIM</label><input name=pin type=password inputmode=numeric placeholder='%s'></div>"
        "<div><label>Usuario APN <small>(casi nunca)</small></label><input name=apn_user value='%s'></div>"
        "<div><label>Contraseña APN</label><input name=apn_password type=password placeholder='%s'></div></div>"
        "<button class=sec>Guardar y conectar</button></form></section>" % (
            e(("Detectado: %s · %s · %s · señal %s%%%s" % (md.get("model") or "módem", md.get("operator") or "sin operador",
                                                       md.get("tech") or "—", md.get("signal") or "—",
                                                       " · ¡PIN de la SIM necesario!" if md.get("sim_lock") not in (None, "--", "none") else ""))
              if md.get("found") else ("Detectado un pen HiLink (%s, %s): funciona solo, sin APN." % (md.get("hilink_if"), md.get("hilink_ip"))
                                       if md.get("hilink") else "No se detecta ningún pen USB 4G/5G.")),
            _sel("kind", [("hilink", "HiLink (funciona solo, sin configurar)"), ("modem", "Módem con APN (ModemManager)")],
                 "modem" if c.get("apn") else "hilink"),
            e(c.get("apn") or ""), "•••• (guardado)" if c.get("sim_pin") else "sin PIN", e(c.get("apn_user") or ""),
            "•••••• (guardada)" if c.get("apn_password") else "")
        # --- wifi ---
        + "<section class=card id=wifi><h2>4 · Wifi</h2><form method=post action=/wifi>"
        "<label>Modo</label>%s"
        "<h3>Wifis guardadas para enviar (casa, garaje, móvil…)</h3>"
        "<datalist id=scan>%s</datalist>"
        "<div class=g2>%s</div>"
        "<h3>Wifi propia de la Box Car (para configurarla)</h3>"
        "<div class=g2><div><label>Nombre</label><input name=ap_ssid value='%s'></div>"
        "<div><label>Contraseña (mínimo 8)</label><input name=ap_password type=password placeholder='sin cambios'></div></div>"
        "<button class=sec>Guardar y aplicar</button></form>"
        "<p class=sub style='margin-top:10px'>Al aplicar se puede cortar esta página: vuelve a conectarte a la wifi de la Box Car "
        "(http://192.168.50.1) o a la red donde esté.</p></section>" % (
            _sel("mode", [("auto", "Automático: wifi propia y, si nadie está conectado, prueba las wifis guardadas cada 10 min"),
                          ("ap", "Solo wifi propia (envía por el pen USB 4G/5G)"),
                          ("client", "Siempre a una wifi guardada (si no hay ninguna, la propia)")], mode),
            scan_list,
            "".join("<div><label>Wifi %d · nombre</label><input name=net%d_ssid list=scan value='%s'></div>"
                    "<div><label>Wifi %d · contraseña</label><input name=net%d_pw type=password placeholder='%s'></div>" % (
                        i + 1, i, e(n.get("ssid") or ""), i + 1, i, "•••••• (guardada)" if n.get("password") else "")
                    for i, n in enumerate(nets[:3])),
            e(c.get("ap_ssid") or ""))
        # --- memoria del coche ---
        + "<section class=card id=memoria><h2>5 · Memoria USB del coche</h2>"
        "<div class=row><span>Tamaño</span><b>%s</b></div><div class=row><span>Libre</span><b>%s</b></div>"
        "<form method=post action=/usb onsubmit=\"return confirm('Se BORRAN todas las grabaciones de la memoria del coche. ¿Seguir?')\">"
        "<label>Crear de nuevo con otro tamaño <small>(p. ej. 64G; borra las grabaciones)</small></label>"
        "<div class=g2><input name=size placeholder='64G' required pattern='[0-9]{1,4}G'>"
        "<input name=confirm placeholder='escribe BORRAR' required></div>"
        "<button class=red>Crear de nuevo</button></form></section>" % (gb(s["usb_size"]), gb(s["usb_free"]))
        # --- herramientas ---
        + "<section class=card id=herr><h2>Herramientas</h2>"
        "<form method=post action=/portalpw><label>Contraseña de esta página (mínimo 8; usuario: caja)</label>"
        "<input name=pw type=password minlength=8 required><button class=sec>Cambiar</button></form>"
        "<form class=inl method=post action=/restart><button class=sec>Reiniciar el servicio</button></form>"
        "<form class=inl method=post action=/sync><button class=sec>Enviar ahora lo pendiente</button></form>"
        "<form class=inl method=post action=/update><button class=sec>Actualizar desde el servidor</button></form>"
        "<form class=inl method=get action=/log><button class=sec>Ver registro</button></form>"
        "<form class=inl method=post action=/reboot><button class=red>Reiniciar la Box Car</button></form>"
        "<form class=inl method=post action=/poweroff><button class=red>Apagar</button></form></section>")


def update_from_server():
    c = load()
    if not c.get("server") or not c.get("token"):
        raise ValueError("Configura antes el servidor.")
    import io
    import zipfile
    r = urllib.request.Request(c["server"] + "/api/v1/box/package", headers={"Authorization": "Bearer " + c["token"]})
    with urllib.request.urlopen(r, timeout=120, context=ctx_with()) as resp:
        data = resp.read()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        z.extractall(HERE)
    for f in glob.glob(os.path.join(HERE, "*.sh")):
        os.chmod(f, 0o755)
    subprocess.Popen(["bash", "-c", "sleep 2; systemctl restart sentryeye-box sentryeye-wifi sentryeye-portal"])
    return "Actualizada desde el servidor: se reinicia en unos segundos."


def _int(v, lo, hi):
    try:
        n = int(v)
        return n if lo <= n <= hi else None
    except (TypeError, ValueError):
        return None


class Handler(BaseHTTPRequestHandler):
    server_version = "SentryEyeBox"

    def log_message(self, *a):
        pass

    def _auth(self):
        c = load()
        want = c.get("portal_password") or c.get("ap_password") or "sentryeye"
        h = self.headers.get("Authorization") or ""
        if h.startswith("Basic "):
            try:
                user, pw = base64.b64decode(h[6:]).decode().split(":", 1)
                if hmac.compare_digest(pw.encode(), want.encode()):
                    return True
            except (ValueError, UnicodeDecodeError):
                pass
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="Raspberry Pi Box Car SentryEye (usuario: caja)"')
        self.end_headers()
        return False

    def _out(self, body, code=200, ctype="text/html; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self._auth():
            return
        if self.path.startswith("/log"):
            out = sh("journalctl -u sentryeye-box -u sentryeye-usb -u sentryeye-wifi -n 250 --no-pager", 20)[1]
            return self._out(page("<section class=card><h2>Registro</h2><pre>%s</pre><a href=/ style='color:#8fb0ff'>Volver</a></section>"
                                  % html.escape(out)))
        if self.path.startswith("/status.json"):
            return self._out(json.dumps(status()).encode(), ctype="application/json")
        return self._out(page(home_html()))

    def do_POST(self):
        if not self._auth():
            return
        n = int(self.headers.get("Content-Length") or 0)
        f = {k: v[0] for k, v in urllib.parse.parse_qs(self.rfile.read(min(n, 65536)).decode(), keep_blank_values=True).items()}
        p = self.path
        flash = ("ok", "Guardado.")
        try:
            c = load()
            if p == "/server":
                flash = ("ok", configure_server(f.get("server"), f.get("token") or c.get("token"), trust=bool(f.get("trust"))))
            elif p == "/send":
                tg = dict(c.get("telegram") or {})
                if f.get("tg_token"):
                    tg["token"] = f["tg_token"].strip()
                tg["chat"] = (f.get("tg_chat") or "").strip()
                tg["mode"] = f.get("tg_mode") if f.get("tg_mode") in ("off", "fallback", "always") else "fallback"
                if tg["mode"] == "off":
                    tg = {"token": "", "chat": "", "mode": "off"}
                elif not (tg.get("token") and tg.get("chat")):
                    raise ValueError("Para Telegram directo pon el token del bot y el chat.")
                c["telegram"] = tg
                c["upload_via"] = "wifi" if f.get("upload_via") == "wifi" else "any"
                save(c)
                restart_box()
            elif p == "/videos":
                def yn(k):
                    return None if f.get(k) in (None, "") else f.get(k) == "1"
                q = lambda k: f.get(k) if f.get(k) in ("alta", "media", "baja") else None   # noqa
                c["videos"] = {
                    "sentry": {"enabled": yn("se_on"), "quality": q("se_q"), "duration": _int(f.get("se_dur"), 5, 600)},
                    "dashcam": {"enabled": yn("dc_on"), "quality": q("dc_q"), "duration": _int(f.get("dc_dur"), 5, 600)},
                    "notify": {"early_video": yn("no_early"), "full_video": yn("no_full"), "low_storage": yn("no_low")}}
                c["car_name"] = (f.get("car_name") or "").strip()[:40]
                save(c)
                restart_box()
            elif p == "/modem":
                kind = f.get("kind")
                c["apn"] = (f.get("apn") or "").strip() if kind == "modem" else ""
                c["apn_user"] = (f.get("apn_user") or "").strip()
                if f.get("apn_password"):
                    c["apn_password"] = f["apn_password"]
                if f.get("pin"):
                    if not re.match(r"^\d{4,8}$", f["pin"]):
                        raise ValueError("El PIN de la SIM son 4 a 8 números.")
                    c["sim_pin"] = f["pin"]
                if kind == "modem" and not c["apn"]:
                    raise ValueError("Pon el APN de tu operador (o elige HiLink).")
                save(c)
                set_modem(c["apn"], c.get("apn_user") or "", c.get("apn_password") or "", c.get("sim_pin") or "")
                flash = ("ok", "Datos móviles: %s." % ("APN %s guardado, conectando" % c["apn"] if c["apn"] else "pen HiLink (sin APN)"))
            elif p == "/wifi":
                old = networks(c)
                nets = []
                for i in range(3):
                    ssid = (f.get("net%d_ssid" % i) or "").strip()[:32]
                    if not ssid:
                        continue
                    pw = f.get("net%d_pw" % i) or next((o.get("password") or "" for o in old if o["ssid"] == ssid), "")
                    if pw and len(pw) < 8:
                        raise ValueError("La contraseña de «%s» debe tener al menos 8 caracteres." % ssid)
                    nets.append({"ssid": ssid, "password": pw})
                c["wifi_networks"] = nets
                c.pop("home_ssid", None)
                c.pop("home_password", None)
                if f.get("ap_ssid", "").strip():
                    c["ap_ssid"] = f["ap_ssid"].strip()[:32]
                if f.get("ap_password"):
                    if len(f["ap_password"]) < 8:
                        raise ValueError("La contraseña de la wifi propia debe tener al menos 8 caracteres.")
                    c["ap_password"] = f["ap_password"]
                c["wifi_mode"] = f.get("mode") if f.get("mode") in ("auto", "ap", "client") else "auto"
                if c["wifi_mode"] == "client" and not nets:
                    raise ValueError("Para «siempre a una wifi guardada» añade al menos una wifi.")
                save(c)
                self._out(page("<section class=card><h2>Aplicando la wifi…</h2><p>Si cambia la red, vuelve a conectarte "
                               "(wifi propia: http://192.168.50.1).</p><a href=/ style='color:#8fb0ff'>Volver</a></section>"))
                subprocess.Popen(["bash", "-c", "sleep 2; bash %s/wifi.sh create; systemctl restart sentryeye-wifi" % HERE])
                return
            elif p == "/usb":
                if (f.get("confirm") or "").strip().upper() != "BORRAR":
                    raise ValueError("Escribe BORRAR para confirmar.")
                flash = ("ok", usb_resize((f.get("size") or "").strip().upper()))
            elif p == "/portalpw":
                if len(f.get("pw", "")) < 8:
                    raise ValueError("Mínimo 8 caracteres.")
                c["portal_password"] = f["pw"]
                save(c)
                flash = ("ok", "Contraseña cambiada. El navegador te la volverá a pedir.")
            elif p in ("/restart", "/sync"):
                restart_box()
                flash = ("ok", "Reiniciado: enviará lo pendiente en cuanto tenga conexión.")
            elif p == "/update":
                flash = ("ok", update_from_server())
            elif p in ("/reboot", "/poweroff"):
                self._out(page("<section class=card><h2>%s…</h2></section>" % ("Reiniciando" if p == "/reboot" else "Apagando")))
                subprocess.Popen(["bash", "-c", "sleep 2; systemctl %s" % p[1:]])
                return
        except ValueError as e:
            flash = ("err", str(e))
        except Exception as e:  # noqa
            flash = ("err", "Error: %s" % e)
        self._out(page(home_html(), flash))


def main():
    args = sys.argv[1:]
    cmd = args[0] if args else "status"
    if cmd == "serve":
        port = int(os.environ.get("PORTAL_PORT", "80"))
        httpd = ThreadingHTTPServer(("0.0.0.0", port), Handler)
        httpd.daemon_threads = True
        httpd.serve_forever()
    elif cmd == "status":
        print(status_text())
    elif cmd == "server" and len(args) >= 3:
        try:
            print(configure_server(args[1], args[2]))
        except ValueError as e:
            print("ERROR: %s" % e)
            sys.exit(1)
    elif cmd == "set" and len(args) >= 3:
        c = load(); c[args[1]] = args[2]; save(c)
    elif cmd == "get" and len(args) >= 2:
        v = load().get(args[1])
        print("" if v is None else v)
    elif cmd == "setjson" and len(args) >= 3:       # p. ej. setjson telegram '{"token":"…","chat":"…","mode":"always"}'
        c = load(); c[args[1]] = json.loads(args[2]); save(c)
    elif cmd == "apn":                               # apn APN [usuario] [contraseña] [PIN]
        a = args[1:] + [""] * 4
        c = load(); c.update(apn=a[0], apn_user=a[1], apn_password=a[2] or c.get("apn_password", ""), sim_pin=a[3] or c.get("sim_pin", ""))
        save(c)
        try:
            set_modem(c["apn"], c["apn_user"], c.get("apn_password") or "", c.get("sim_pin") or "")
        except ValueError as e:
            print("ERROR: %s" % e)
            sys.exit(1)
    elif cmd == "modem":
        m = modem_status()
        if m.get("found"):
            print("Pen USB: %s\nOperador: %s\nEstado: %s\nRed: %s\nSeñal: %s%%%s" % (
                m.get("model"), m.get("operator") or "—", m.get("state"), m.get("tech") or "—", m.get("signal") or "—",
                "\n¡Falta el PIN de la SIM!" if m.get("sim_lock") not in (None, "--", "none") else ""))
        elif m.get("hilink"):
            print("Pen USB HiLink en %s (%s): funciona solo, sin APN." % (m.get("hilink_if"), m.get("hilink_ip")))
        else:
            print("No se detecta ningún pen USB 4G/5G.")
    elif cmd == "nets":                              # nets  |  nets SSID1 CLAVE1 [SSID2 CLAVE2 [SSID3 CLAVE3]]
        if len(args) == 1:
            for n in networks():
                print(n["ssid"])
        else:
            pairs = args[1:7]
            nets = [{"ssid": pairs[i], "password": pairs[i + 1] if i + 1 < len(pairs) else ""} for i in range(0, len(pairs), 2) if pairs[i]]
            c = load(); c["wifi_networks"] = nets; c.pop("home_ssid", None); c.pop("home_password", None); save(c)
    elif cmd == "scan":
        for n in wifi_scan():
            print("%s (%s%%)" % (n["ssid"], n["signal"]))
    elif cmd == "usb-resize" and len(args) >= 2:
        try:
            print(usb_resize(args[1].upper()))
        except ValueError as e:
            print("ERROR: %s" % e)
            sys.exit(1)
    elif cmd == "update":
        try:
            print(update_from_server())
        except Exception as e:  # noqa
            print("ERROR: %s" % e)
            sys.exit(1)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
