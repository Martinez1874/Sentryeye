"""Asistente de instalación (ventana flotante la primera vez que se abre el servidor).

1. Contraseña del administrador (sustituye a admin / admin1234).
2. Dirección pública (dominio o DDNS) y, si se quiere, un segundo nombre solo para el coche.
3. Comprobación automática: el dominio apunta a tu IP pública, el puerto 6333 está abierto en el router (desde fuera,
   con portchecker.io) y llega a ESTE servidor (se conecta a sí mismo por tu IP pública con un código de un solo uso).
4. Instalar: guarda todo, genera el resumen de instalación y el script de la Raspberry Pi Box Car SentryEye, y reinicia el servidor
   con la dirección nueva. Después la ventana no vuelve a salir.

Antes de terminar, el asistente solo se puede abrir desde la red de casa.
"""
import html
import json
import logging
import os
import re
import secrets
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request

from .access import is_private

log = logging.getLogger("setup")

HOST_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
_NONCES = {}


def done(settings):
    return bool(settings.get("setup_done"))


def clean_host(v):
    v = (v or "").strip().lower()
    v = re.sub(r"^https?://", "", v)
    v = re.split(r"[/:]", v)[0].rstrip(".")
    return v


# ---------------- comprobaciones ----------------

def _get(url, timeout=8, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers=dict({"User-Agent": "SentryEye-setup"}, **(headers or {})))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def public_ip():
    for url in ("https://api.ipify.org", "https://ifconfig.me/ip", "https://ipv4.icanhazip.com"):
        try:
            ip = _get(url).strip()
            if re.match(r"^\d{1,3}(\.\d{1,3}){3}$", ip):
                return ip
        except Exception:  # noqa
            continue
    return None


def resolve(host):
    try:
        return sorted({a[4][0] for a in socket.getaddrinfo(host, None, socket.AF_INET)})
    except socket.gaierror:
        return []


def external_check(host, port):
    """¿Se puede conectar a host:port desde Internet? True / False / None (no se pudo comprobar).
    Servicio externo portchecker.io (código abierto): POST /api/query y, si falla, GET /api/host/port."""
    try:
        r = json.loads(_get("https://portchecker.io/api/query", timeout=20,
                            data=json.dumps({"host": host, "ports": [port]}).encode(),
                            headers={"Content-Type": "application/json"}))
        for c in r.get("check") or []:
            if int(c.get("port")) == port:
                return bool(c.get("status"))
    except Exception as e:  # noqa
        log.info("portchecker.io (POST): %s", e)
    try:
        t = _get("https://portchecker.io/api/%s/%d" % (host, port), timeout=20).strip().lower()
        if t in ("true", "false"):
            return t == "true"
    except Exception as e:  # noqa
        log.info("portchecker.io (GET): %s", e)
    return None


def self_check(ip, host, port):
    """Se conecta a sí mismo por la IP pública: si contesta con el código, el router lleva el puerto a ESTE servidor.
    None si el router no permite conectarse desde dentro a la IP pública (bucle NAT)."""
    if not ip:
        return None
    nonce = secrets.token_hex(8)
    _NONCES[nonce] = time.time()
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        with socket.create_connection((ip, port), timeout=6) as s:
            with ctx.wrap_socket(s, server_hostname=host or None) as t:
                t.settimeout(6)
                t.sendall(("GET /setup/ping?n=%s HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n" % (nonce, host or ip)).encode())
                data = b""
                while len(data) < 4096:
                    chunk = t.recv(4096)
                    if not chunk:
                        break
                    data += chunk
        return nonce.encode() in data
    except (OSError, ssl.SSLError):
        return None
    finally:
        _NONCES.pop(nonce, None)


def run_checks(host, tele, port):
    out = {"host": host, "port": port}
    ip = public_ip()
    out["public_ip"] = ip
    out["dns"] = resolve(host) if host else []
    out["dns_ok"] = bool(ip and ip in out["dns"])
    if tele and tele != host:
        out["tele_dns"] = resolve(tele)
        out["tele_dns_ok"] = bool(ip and ip in out["tele_dns"])
    res = {}
    t1 = threading.Thread(target=lambda: res.update(ext=external_check(host or ip, port)))
    t2 = threading.Thread(target=lambda: res.update(own=self_check(ip, host, port)))
    t1.start(); t2.start(); t1.join(30); t2.join(15)
    out["external"] = res.get("ext")
    out["self"] = res.get("own")
    if out["self"]:
        out["verdict"] = "ok"
    elif out["external"] is True:
        out["verdict"] = "open"     # abierto, pero no se pudo confirmar que llegue a este servidor (sin bucle NAT)
    elif out["external"] is False:
        out["verdict"] = "closed"
    else:
        out["verdict"] = "unknown"
    return out


# ---------------- generación ----------------

def lan_base(handler):
    host = (handler.headers.get("Host") or "").strip()
    if re.match(r"^\d{1,3}(\.\d{1,3}){3}(:\d+)?$", host):
        ip = host.split(":")[0]
        return ip, "http://%s:%d" % (ip, handler.b.public_port)
    return None, None


def panel_cert_pem(b):
    fr = getattr(b, "front", None)
    path = None
    if fr and not fr.self_signed and os.path.exists(fr.cert):
        return None     # certificado público (Let's Encrypt): la Box Car no necesita fijar nada
    path = os.path.join(b.data_dir, "telemetry", "certs", "server.crt")
    try:
        with open(path) as f:
            pem = f.read()
        return pem[:pem.index("-----END CERTIFICATE-----") + 25] + "\n"
    except (OSError, ValueError):
        return None


def summary(b):
    s = b.settings
    host = b.hostname
    pub = "https://%s" % b.public if host else ""
    lan = s.get("lan_url") or ""
    lan_ip = s.get("lan_ip") or "IP-DEL-SERVIDOR"
    token = b.cameras.token()
    return {
        "host": host, "public_url": pub, "lan_url": lan, "lan_ip": lan_ip, "port": b.public_port,
        "telemetry": "%s:%d" % (b.telemetry_host, b.public_port),
        "router": ["TCP %d → %s:%d (siempre)" % (b.public_port, lan_ip, b.public_port),
                   "TCP 443 → %s:%d (solo mientras haces los pasos 2, 3 y 6 de Tesla, o siempre si usas el bot de WhatsApp)"
                   % (lan_ip, b.public_port)],
        "tesla": {"origins": ["https://%s" % host, pub], "redirect": "%s/oauth/callback" % pub,
                  "scopes": "Vehicle Information y Vehicle Location"},
        "box_token": token,
        "self_signed": bool(getattr(b, "front", None) and b.front.self_signed),
        "fingerprint": getattr(getattr(b, "front", None), "fingerprint", None),
        "setup_at": s.get("setup_at"),
    }


def box_script(b):
    sm = summary(b)
    pem = panel_cert_pem(b)
    lines = ["#!/bin/bash",
             "# SentryEye · instalación de la Raspberry Pi Box Car SentryEye (Raspberry Pi 4 con Raspberry Pi OS Lite 64 bits).",
             "# Generado por tu servidor el %s: ya lleva la dirección, el token y el certificado del servidor." % time.strftime("%d/%m/%Y %H:%M"),
             "#   Cópialo a la Pi y ejecuta:  sudo bash box-car-sentryeye-instalar.sh",
             "set -e",
             'SERVER="%s"' % sm["public_url"],
             'LAN="%s"' % sm["lan_url"],
             'TOKEN="%s"' % sm["box_token"],
             '[ "$(id -u)" = "0" ] || { echo "Ejecuta con sudo: sudo bash $0"; exit 1; }',
             "apt-get update -qq && apt-get install -y -qq unzip curl > /dev/null",
             "TMP=$(mktemp -d)",
             "# se descarga por la red de casa si se puede; si no, por la dirección pública",
             'curl -sfL "$LAN/api/v1/box/package" -H "Authorization: Bearer $TOKEN" -o $TMP/box.zip 2>/dev/null || \\',
             '  curl -sfLk "$SERVER/api/v1/box/package" -H "Authorization: Bearer $TOKEN" -o $TMP/box.zip',
             "mkdir -p $TMP/caja && cd $TMP/caja && unzip -q -o $TMP/box.zip"]
    if pem:
        lines += ["mkdir -p /etc/sentryeye-box",
                  "cat > /etc/sentryeye-box/server.pem <<'PEM'", pem.strip(), "PEM"]
    lines += ['bash setup.sh --server "$SERVER" --token "$TOKEN" "$@"',
              'echo; echo "Raspberry Pi Box Car SentryEye instalada y enlazada con $SERVER. Reinicia la Pi (sudo reboot) y conéctala al USB del coche."']
    return "\n".join(lines) + "\n"


def install_text(b):
    sm = summary(b)
    t = ["SentryEye · resumen de instalación (%s)" % time.strftime("%d/%m/%Y %H:%M"), "",
         "Acceso al panel",
         "  Desde casa:      %s" % (sm["lan_url"] or "http://IP-DEL-SERVIDOR:%d" % sm["port"]),
         "  Desde fuera:     %s" % sm["public_url"],
         "  Usuario:         admin (la contraseña que pusiste en el asistente)", "",
         "Router (redirecciones de puertos)"] + ["  " + r for r in sm["router"]] + [
         "", "developer.tesla.com (tu aplicación)",
         "  Allowed Origins: %s" % ", ".join(sm["tesla"]["origins"]),
         "  Redirect URI:    %s" % sm["tesla"]["redirect"],
         "  Permisos:        %s (no hace falta Vehicle Commands)" % sm["tesla"]["scopes"], "",
         "El coche enviará la telemetría a: %s" % sm["telemetry"], "",
         "Raspberry Pi Box Car SentryEye",
         "  Token:           %s" % sm["box_token"],
         "  Script:          box-car-sentryeye-instalar.sh (descárgalo del asistente o de Servidor → Resumen de instalación)",
         "", "Siguiente paso: en el panel, Servidor → pasos 1 a 9 (aplicación de Tesla, registrar dominio, conectar, coche, "
             "llave virtual, activar telemetría y vincular el móvil)."]
    if sm["self_signed"]:
        t += ["", "Certificado: propio de SentryEye (el navegador avisará). Huella SHA-256: %s" % (sm["fingerprint"] or "—")]
    return "\n".join(t) + "\n"


def write_files(b):
    d = os.path.join(b.data_dir, "instalacion")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "INSTALACION.txt"), "w") as f:
        f.write(install_text(b))
    p = os.path.join(d, "box-car-sentryeye-instalar.sh")
    with open(p, "w") as f:
        f.write(box_script(b))
    os.chmod(p, 0o700)


def restart_soon(delay=1.5):
    """Docker vuelve a arrancar el contenedor (restart: unless-stopped) ya con la dirección nueva."""
    def go():
        time.sleep(delay)
        log.info("Asistente terminado: reiniciando el servidor con la configuración nueva")
        os._exit(3)
    threading.Thread(target=go, daemon=True).start()


# ---------------- peticiones ----------------

def handle(h, method, path, q):
    """Devuelve True si la petición era del asistente (y ya se ha respondido)."""
    b = h.b
    s = b.settings
    if path == "/setup/ping":
        n = (q.get("n") or [""])[0]
        return h._send(200, n if n in _NONCES else "", "text/plain") or True
    is_done = done(s)
    lan = is_private(h._ip())
    admin = h._is_admin() if is_done else False
    again = is_done and admin and (q.get("again") or [""])[0] == "1"
    if path == "/setup" and method == "GET":
        if is_done and not again:
            return h._redirect("/admin") or True
        if not lan:
            return h._send(403, PAGE_REMOTE, "text/html; charset=utf-8") or True
        return h._send(200, page(b, h, again), "text/html; charset=utf-8") or True
    if path in ("/setup/check", "/setup/save"):
        if method != "POST" or not lan or (is_done and not admin) or (not h._ours()):
            return h._send(403, {"error": "El asistente solo se puede usar desde la red de casa."}) or True
        body = h._json()
        host = clean_host(body.get("host"))
        tele = clean_host(body.get("tele"))
        if host and not HOST_RE.match(host):
            return h._send(400, {"error": "Esa dirección no es válida: escribe solo el nombre, por ejemplo midominio.sytes.net"}) or True
        if tele and not HOST_RE.match(tele):
            return h._send(400, {"error": "El nombre para el coche no es válido."}) or True
        if path == "/setup/check":
            if not host:
                return h._send(400, {"error": "Escribe primero tu dirección (dominio o DDNS)."}) or True
            return h._send(200, run_checks(host, tele, b.public_port)) or True
        # ---- instalar ----
        pw, pw2 = str(body.get("password") or ""), str(body.get("password2") or "")
        if not host:
            return h._send(400, {"error": "Falta la dirección."}) or True
        if not is_done or pw:
            if pw != pw2:
                return h._send(400, {"error": "Las dos contraseñas no coinciden."}) or True
            try:
                h.web.users.change_password("admin", pw, check_current=False)
            except Exception as e:  # noqa
                return h._send(400, {"error": str(e)}) or True
        ip, lan_url = lan_base(h)
        upd = {"hostname": host, "telemetry_hostname": tele or None, "setup_done": True, "setup_at": time.time()}
        if lan_url:
            upd.update(lan_ip=ip, lan_url=lan_url)
        s.update(**upd)
        log.info("Asistente: dirección %s%s; se reinicia", host, (" · coche: %s" % tele) if tele else "")
        restart_soon()
        return h._send(200, {"ok": True, "restart": True},
                       headers={"Set-Cookie": h._session_cookie("admin")}) or True
    if path in ("/setup/summary", "/setup/box-car-sentryeye-instalar.sh", "/setup/INSTALACION.txt"):
        if not (is_done and h._is_admin()):
            return h._send(401, {"error": "inicia sesión como administrador"}) or True
        try:
            write_files(b)
        except OSError as e:
            log.warning("No se pudieron guardar los archivos de instalación: %s", e)
        if path == "/setup/summary":
            return h._send(200, summary(b)) or True
        if path.endswith(".sh"):
            return h._send(200, box_script(b), "text/x-shellscript; charset=utf-8",
                           {"Content-Disposition": "attachment; filename=box-car-sentryeye-instalar.sh"}) or True
        return h._send(200, install_text(b), "text/plain; charset=utf-8",
                       {"Content-Disposition": "attachment; filename=INSTALACION.txt"}) or True
    return False


def gate(h, method, path):
    """Antes de terminar el asistente todo lleva a /setup (salvo lo necesario para pintarlo)."""
    if done(h.b.settings):
        return False
    if path.startswith(("/static/", "/setup")) or path in ("/health", "/favicon.ico", "/manifest.webmanifest", "/sw.js"):
        return False
    if method == "GET" and not path.startswith("/api/"):
        return h._redirect("/setup") or True
    return h._send(503, {"error": "SentryEye aún no está instalado: abre el asistente en http://IP-DEL-SERVIDOR:6333"}) or True


# ---------------- página ----------------

PAGE_REMOTE = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
               "<title>SentryEye</title><body style='margin:0;background:#161718;color:#eee;font:16px system-ui;"
               "display:grid;place-items:center;height:100vh'><div style='max-width:420px;padding:24px;text-align:center'>"
               "<h2>SentryEye aún no está instalado</h2><p style='color:#9b9ea4'>Por seguridad, la instalación inicial solo "
               "se puede hacer desde la red de casa: abre <b>http://IP-DEL-SERVIDOR:6333</b> en un ordenador o móvil "
               "conectado a tu wifi.</p></div></body>")


def page(b, h, again=False):
    e = html.escape
    s = b.settings
    ip, lan_url = lan_base(h)
    data = {"again": again, "host": b.hostname or s.get("hostname") or "", "tele": s.get("telemetry_hostname") or "",
            "port": b.public_port, "lan_ip": ip or "", "lan_url": lan_url or ""}
    return SETUP_HTML.replace("{{DATA}}", e(json.dumps(data), quote=True)).replace("{{PORT}}", str(b.public_port))


SETUP_HTML = r"""<!doctype html><html lang=es><head><meta charset=utf-8>
<meta name=viewport content='width=device-width,initial-scale=1'><meta name=color-scheme content=dark>
<title>SentryEye · Instalación</title><link rel=icon href='/static/icon.png'>
<style>
@font-face{font-family:Poppins;src:url(/static/poppins-regular.woff) format("woff");font-weight:400}
@font-face{font-family:Poppins;src:url(/static/poppins-medium.woff) format("woff");font-weight:500}
:root{--bg:#161718;--card:#232427;--card2:#2c2d30;--line:#3a3b3e;--mut:#9b9ea4;--blue:#3e6ae1;--green:#30c55a;--red:#e82127;--amber:#e6a23c}
*{box-sizing:border-box}body{margin:0;min-height:100vh;background:var(--bg);color:#f4f4f5;font:15px/1.45 Poppins,system-ui,sans-serif}
.bg{position:fixed;inset:0;background:url(/static/car_s.webp) center 40%/min(1100px,120vw) no-repeat;filter:blur(18px) brightness(.45);transform:scale(1.1)}
.ov{position:fixed;inset:0;display:grid;place-items:center;padding:16px;overflow:auto}
.modal{width:min(560px,100%);background:rgba(35,36,39,.96);border:1px solid var(--line);border-radius:20px;
box-shadow:0 30px 80px rgba(0,0,0,.55);padding:26px 26px 22px;animation:pop .25s ease-out}
@keyframes pop{from{transform:translateY(12px) scale(.98);opacity:0}}
.top{display:flex;align-items:center;gap:12px;margin-bottom:6px}.top img{width:38px;height:38px}
h1{font-size:20px;font-weight:500;margin:0}h2{font-size:17px;font-weight:500;margin:4px 0 6px}.mut{color:var(--mut)}
.steps{display:flex;gap:6px;margin:14px 0 18px}.steps i{flex:1;height:4px;border-radius:2px;background:var(--card2)}.steps i.on{background:var(--blue)}
label{display:block;color:var(--mut);font-size:13px;margin:12px 0 5px}
input{width:100%;padding:12px 13px;border-radius:11px;border:1px solid var(--line);background:#1b1c1e;color:#fff;font:inherit}
input:focus{outline:2px solid var(--blue);border-color:transparent}
.row{display:flex;gap:10px;justify-content:flex-end;margin-top:20px;flex-wrap:wrap}
button{border:0;border-radius:11px;padding:12px 18px;font:500 15px Poppins,system-ui;cursor:pointer;color:#fff;background:var(--blue)}
button.sec{background:var(--card2)}button:disabled{opacity:.55;cursor:default}
.chk{display:flex;gap:12px;align-items:flex-start;padding:11px 0;border-bottom:1px solid var(--card2)}
.chk b{font-weight:500}.chk small{display:block;color:var(--mut);font-size:13px}
.dot{flex:none;width:22px;height:22px;border-radius:50%;display:grid;place-items:center;font-size:13px;font-weight:700;margin-top:1px;background:var(--card2)}
.dot.ok{background:var(--green);color:#06220f}.dot.bad{background:var(--red)}.dot.warn{background:var(--amber);color:#2a1a00}
.dot.run{border:2px solid var(--mut);border-top-color:transparent;background:none;animation:spin .8s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}
.box{background:#1b1c1e;border:1px solid var(--line);border-radius:12px;padding:12px 14px;margin:10px 0;font-size:14px}
code{background:#111214;border-radius:6px;padding:2px 6px;font-size:13px;word-break:break-all}
.err{background:rgba(232,33,39,.18);border:1px solid rgba(232,33,39,.4);border-radius:10px;padding:10px 12px;margin-top:12px}
.kv{display:grid;grid-template-columns:auto 1fr;gap:6px 12px;font-size:14px}.kv span{color:var(--mut)}
details{margin-top:10px}summary{cursor:pointer;color:var(--mut);font-size:14px}
a.btn{display:inline-block;text-decoration:none;border-radius:11px;padding:11px 16px;background:var(--card2);color:#fff;font-weight:500;margin:6px 6px 0 0}
.cp{margin-left:6px;padding:3px 8px;font-size:12px;border-radius:7px;background:var(--card2)}
</style></head><body><div class=bg></div><div class=ov><div class=modal id=m data-d="{{DATA}}"></div></div>
<script>
(function () {
  var M = document.getElementById("m"), D = JSON.parse(M.getAttribute("data-d")), S = { step: 0, pw: "", pw2: "", host: D.host, tele: D.tele, chk: null };
  var N = D.again ? 3 : 4;
  function esc(t) { var d = document.createElement("div"); d.textContent = t == null ? "" : String(t); return d.innerHTML; }
  function head(title, sub) {
    var bars = ""; for (var i = 0; i < N; i++) bars += "<i class='" + (i <= S.step ? "on" : "") + "'></i>";
    return "<div class=top><img src='/static/icon.png' alt=''><div><h1>SentryEye</h1><div class=mut style='font-size:13px'>" +
      (D.again ? "Cambiar la instalación" : "Instalación inicial") + "</div></div></div><div class=steps>" + bars + "</div><h2>" + title + "</h2>" +
      (sub ? "<p class=mut style='margin:0 0 6px'>" + sub + "</p>" : "");
  }
  function post(url, body) {
    return fetch(url, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-CentryEye": "1" },
      body: JSON.stringify(body) }).then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || "Error"); return j; }); });
  }
  function err(msg) { var e = M.querySelector(".err"); if (!e) { e = document.createElement("div"); e.className = "err"; M.querySelector(".row").before(e); } e.textContent = msg; }
  function go(n) { S.step = n; render(); }
  var steps = [];
  // 1 · contraseña
  if (!D.again) steps.push(function () {
    M.innerHTML = head("Contraseña del administrador", "Bienvenido. Elige la contraseña con la que entrarás al panel (usuario <b>admin</b>). " +
      "Sustituye a la contraseña de fábrica.") +
      "<label>Usuario</label><input value='admin' disabled>" +
      "<label>Contraseña nueva (mínimo 8 caracteres)</label><input id=p1 type=password autocomplete=new-password>" +
      "<label>Repite la contraseña</label><input id=p2 type=password autocomplete=new-password>" +
      "<div class=row><button id=nx>Siguiente</button></div>";
    var p1 = M.querySelector("#p1"), p2 = M.querySelector("#p2"); p1.value = S.pw; p2.value = S.pw2; p1.focus();
    M.querySelector("#nx").onclick = function () {
      S.pw = p1.value; S.pw2 = p2.value;
      if (S.pw.length < 8) return err("La contraseña debe tener al menos 8 caracteres.");
      if (S.pw === "admin1234") return err("Usa una contraseña distinta de la de fábrica.");
      if (S.pw !== S.pw2) return err("Las dos contraseñas no coinciden.");
      go(S.step + 1);
    };
  });
  // 2 · dirección
  steps.push(function () {
    M.innerHTML = head("Dirección de tu servidor", "El nombre público que apunta a tu casa (DDNS como No-IP o DuckDNS, o un dominio propio). " +
      "Todo entrará por el puerto <b>{{PORT}}</b>.") +
      "<label>Dirección (sin https:// ni puerto)</label><input id=h placeholder='midominio.sytes.net' autocapitalize=off spellcheck=false>" +
      "<details" + (S.tele ? " open" : "") + "><summary>Opcional: un segundo nombre solo para el coche</summary>" +
      "<label>Si tienes otro nombre que apunta a tu misma IP (otro DDNS o un subdominio), el coche lo usará. Si lo dejas vacío, " +
      "se usa tu dirección en MAYÚSCULAS.</label><input id=t placeholder='coche.midominio.com' autocapitalize=off spellcheck=false></details>" +
      "<div class=row>" + (S.step ? "<button class=sec id=bk>Atrás</button>" : "") + "<button id=nx>Comprobar</button></div>";
    var h = M.querySelector("#h"), t = M.querySelector("#t"); h.value = S.host; t.value = S.tele; h.focus();
    if (M.querySelector("#bk")) M.querySelector("#bk").onclick = function () { S.host = h.value; S.tele = t.value; go(S.step - 1); };
    M.querySelector("#nx").onclick = function () {
      S.host = h.value.trim().toLowerCase().replace(/^https?:\/\//, "").split(/[\/:]/)[0];
      S.tele = t.value.trim().toLowerCase().replace(/^https?:\/\//, "").split(/[\/:]/)[0];
      if (!/^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$/.test(S.host)) return err("Escribe solo el nombre, por ejemplo midominio.sytes.net");
      S.chk = null; go(S.step + 1);
    };
  });
  // 3 · comprobación del router
  steps.push(function () {
    function line(id, title, sub) { return "<div class=chk><div class='dot run' id=" + id + "></div><div><b>" + title + "</b><small id=" + id + "s>" + sub + "</small></div></div>"; }
    M.innerHTML = head("Comprobación del router", "Compruebo desde Internet que tu dirección llega a este servidor.") +
      line("c1", "Tu dirección apunta a tu casa", "Buscando " + esc(S.host) + "…") +
      line("c2", "Puerto {{PORT}} abierto en el router", "Probando desde fuera de tu red…") +
      line("c3", "El puerto llega a este servidor", "Conectando por tu IP pública…") +
      "<div id=help></div><div class=row><button class=sec id=bk>Atrás</button><button class=sec id=rt disabled>Repetir</button>" +
      "<button id=nx disabled>Siguiente</button></div>";
    M.querySelector("#bk").onclick = function () { go(S.step - 1); };
    function set(id, cls, txt) { var d = M.querySelector("#" + id); d.className = "dot " + cls; d.textContent = cls === "ok" ? "✓" : cls === "bad" ? "✕" : cls === "warn" ? "!" : ""; M.querySelector("#" + id + "s").innerHTML = txt; }
    function show(c) {
      set("c1", c.dns_ok ? "ok" : "bad", c.dns_ok ? esc(S.host) + " → " + esc(c.public_ip) + " (tu IP pública)" :
        (c.dns.length ? esc(S.host) + " apunta a " + esc(c.dns.join(", ")) + ", pero tu IP pública es " + esc(c.public_ip || "?") + ". Actualiza tu DDNS."
                      : "No existe todavía: crea el nombre en tu DDNS y espera unos minutos."));
      set("c2", c.external === true ? "ok" : c.external === false ? "bad" : "warn",
        c.external === true ? "Abierto: se puede conectar desde Internet." : c.external === false ? "Cerrado desde Internet." :
        "No se pudo comprobar desde fuera (servicio externo sin respuesta).");
      set("c3", c.self === true ? "ok" : c.self === false ? "bad" : "warn",
        c.self === true ? "Confirmado: el router lleva el puerto a este servidor." :
        c.self === false ? "Contesta otro equipo: revisa a qué IP apunta la redirección." :
        "Tu router no deja comprobarlo desde dentro de casa (es normal en muchos routers).");
      var ip = D.lan_ip || "IP-DE-ESTE-SERVIDOR";
      var bad = c.verdict === "closed" || !c.dns_ok;
      M.querySelector("#help").innerHTML = bad || c.verdict === "unknown" ?
        "<div class=box><b>Qué hacer en el router</b><br>Crea una redirección de puertos (NAT / «port forwarding»):<br>" +
        "<code>TCP {{PORT}} → " + esc(ip) + ":{{PORT}}</code><br><span class=mut>Después pulsa «Repetir». Puedes seguir sin que esté listo y " +
        "comprobarlo más tarde: en casa funcionará igual.</span></div>" :
        "<div class=box>Todo listo para usar SentryEye desde fuera de casa. Durante la conexión con Tesla necesitarás además " +
        "<code>TCP 443 → " + esc(ip) + ":{{PORT}}</code> un momento (te lo recordará el panel).</div>";
      M.querySelector("#rt").disabled = false; M.querySelector("#nx").disabled = false;
      M.querySelector("#nx").textContent = bad ? "Seguir igualmente" : "Siguiente";
    }
    function run() {
      ["c1", "c2", "c3"].forEach(function (id) { set(id, "run", M.querySelector("#" + id + "s").innerHTML); });
      M.querySelector("#rt").disabled = true; M.querySelector("#nx").disabled = true;
      post("/setup/check", { host: S.host, tele: S.tele }).then(function (c) { S.chk = c; show(c); })
        .catch(function (e) { err(e.message); M.querySelector("#rt").disabled = false; M.querySelector("#nx").disabled = false; });
    }
    M.querySelector("#rt").onclick = run;
    M.querySelector("#nx").onclick = function () { go(S.step + 1); };
    if (S.chk) show(S.chk); else run();
  });
  // 4 · instalar
  steps.push(function () {
    M.innerHTML = head("Instalar", "Se guarda la configuración, se generan los certificados, la configuración del receptor de Tesla, " +
      "el resumen de instalación y el script de la Raspberry Pi Box Car SentryEye. El servidor se reinicia (unos segundos).") +
      "<div class=box><div class=kv><span>Usuario</span><b>admin</b><span>Dirección</span><b>https://" + esc(S.host) + ":{{PORT}}</b>" +
      "<span>En casa</span><b>" + esc(D.lan_url || "http://IP-DEL-SERVIDOR:{{PORT}}") + "</b>" +
      "<span>El coche usa</span><b>" + esc((S.tele || S.host.toUpperCase())) + ":{{PORT}}</b></div></div>" +
      "<div class=row><button class=sec id=bk>Atrás</button><button id=nx>Instalar</button></div>";
    M.querySelector("#bk").onclick = function () { go(S.step - 1); };
    M.querySelector("#nx").onclick = function () {
      var b = this; b.disabled = true; b.textContent = "Instalando…";
      post("/setup/save", { password: S.pw, password2: S.pw2, host: S.host, tele: S.tele }).then(function () { waitRestart(); })
        .catch(function (e) { b.disabled = false; b.textContent = "Instalar"; err(e.message); });
    };
  });
  function waitRestart() {
    M.innerHTML = head("Reiniciando el servidor…", "Aplicando la configuración. No cierres esta ventana.") +
      "<div class=chk><div class='dot run'></div><div><b>Arrancando SentryEye</b><small id=w>Esperando…</small></div></div>";
    var t0 = Date.now();
    setTimeout(function poll() {
      fetch("/setup/summary", { credentials: "same-origin", cache: "no-store" }).then(function (r) { if (!r.ok) throw 0; return r.json(); })
        .then(done).catch(function () {
          var w = M.querySelector("#w"); if (w) w.textContent = "Esperando… " + Math.round((Date.now() - t0) / 1000) + " s";
          if (Date.now() - t0 < 180000) setTimeout(poll, 2000);
          else M.querySelector("#w").textContent = "Tarda más de lo normal: recarga la página en un minuto.";
        });
    }, 4000);
  }
  function cp(t) { return "<button class=cp type=button data-c='" + esc(t).replace(/'/g, "&#39;") + "'>Copiar</button>"; }
  function done(sm) {
    N = 1; S.step = 0;
    M.innerHTML = head("¡Instalado!", "Esta ventana no volverá a salir. Guarda estos datos (también puedes descargarlos).") +
      "<div class=box><div class=kv>" +
      "<span>En casa</span><b>" + esc(sm.lan_url || "http://IP-DEL-SERVIDOR:" + sm.port) + "</b>" +
      "<span>Desde fuera</span><b>" + esc(sm.public_url) + "</b>" +
      "<span>Router</span><b>" + sm.router.map(esc).join("<br>") + "</b>" +
      "<span>Tesla · Origins</span><b>" + esc(sm.tesla.origins.join(", ")) + cp(sm.tesla.origins.join(",")) + "</b>" +
      "<span>Tesla · Redirect</span><b>" + esc(sm.tesla.redirect) + cp(sm.tesla.redirect) + "</b>" +
      "<span>Tesla · Permisos</span><b>" + esc(sm.tesla.scopes) + "</b>" +
      "<span>Coche</span><b>" + esc(sm.telemetry) + "</b>" +
      "<span>Token de la Box Car</span><b><code>" + esc(sm.box_token) + "</code>" + cp(sm.box_token) + "</b></div></div>" +
      "<a class=btn href='/setup/box-car-sentryeye-instalar.sh'>Script de la Raspberry Pi Box Car SentryEye</a>" +
      "<a class=btn href='/setup/INSTALACION.txt'>Resumen (.txt)</a>" +
      "<div class=box style='margin-top:14px'><b>Raspberry Pi Box Car SentryEye:</b> copia el script a la Raspberry Pi del coche y ejecuta " +
      "<code>sudo bash box-car-sentryeye-instalar.sh</code>. Ya lleva la dirección, el token y el certificado de este servidor.</div>" +
      "<div class=row><button id=go>Ir al panel: conectar con Tesla</button></div>";
    M.querySelectorAll(".cp").forEach(function (b) { b.onclick = function () { if (navigator.clipboard) navigator.clipboard.writeText(b.getAttribute("data-c")); b.textContent = "Copiado"; }; });
    M.querySelector("#go").onclick = function () { location.href = "/admin"; };
  }
  function render() { steps[S.step](); }
  render();
})();
</script></body></html>"""
