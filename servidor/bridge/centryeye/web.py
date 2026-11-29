"""Servidor HTTP: clave pública para Tesla, panel de configuración y API/stream para el móvil."""
import hashlib
import hmac
import html
import json
import logging
import queue
import re
import secrets
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import os

from . import alerts, tesla
from .app import VERSION
from .hub import format_sse
from .commands import CommandError
from .logweb import pair_badge
from .logweb import LogPages
from .tiles import TileCache
from .access import is_private
from .users import Users, UserError, ROLES, DEFAULT_USER, DEFAULT_PASSWORD, MIN_LEN

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
STATIC_TYPES = {".js": "application/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
                ".webp": "image/webp", ".png": "image/png", ".woff": "font/woff",
                ".wav": "audio/wav", ".mp4": "video/mp4", ".apk": "application/vnd.android.package-archive"}

log = logging.getLogger("web")

MANIFEST = {
    "name": "SentryEye", "short_name": "SentryEye", "id": "/log/screen", "start_url": "/log/screen", "scope": "/",
    "display": "standalone", "orientation": "any", "background_color": "#17181a", "theme_color": "#17181a",
    "lang": "es", "icons": [{"src": "/static/icon.png", "sizes": "192x192", "type": "image/png"},
                            {"src": "/static/icon512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"}],
}

SERVICE_WORKER = """/* SentryEye 2.7.4: avisos Web Push (también en la web app del iPhone) y copia sin conexión de LIVE, el diario y el panel */
var CACHE = 'ce-v16';
var NOCACHE = /^\\/(login|logout|password|oauth|api|app|admin\\/|log\\/(cmd|push|events|prefs|users|app|me|maint\\/|settings\\/))/;

self.addEventListener('install', function () { self.skipWaiting(); });
self.addEventListener('activate', function (e) {
  e.waitUntil(caches.keys().then(function (ks) {
    return Promise.all(ks.filter(function (k) { return k !== CACHE; }).map(function (k) { return caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});

// Guarda la respuesta con la hora a la que se guardó (cabecera X-TE-Saved)
function store(req, res) {
  if (!res || !res.ok || res.redirected || res.type !== 'basic') return Promise.resolve();
  return res.clone().blob().then(function (body) {
    var h = new Headers(res.headers);
    h.set('X-TE-Saved', String(Date.now()));
    return caches.open(CACHE).then(function (c) {
      return c.put(cacheKey(req), new Response(body, { status: 200, headers: h }));
    });
  }).catch(function () {});
}
function cacheKey(req) {
  var u = new URL(req.url || req, self.location.origin);
  // el diario por periodo/página se guarda con su consulta; LIVE y los JSON sin ella
  if (/^\\/log\\/(screen|live\\.json|commands\\.json|nearby\\.json)$/.test(u.pathname)) u.search = '';
  u.hash = '';
  return u.href;
}
function hhmm(ms) {
  var d = new Date(ms), p = function (n) { return (n < 10 ? '0' : '') + n; };
  var s = p(d.getHours()) + ':' + p(d.getMinutes());
  if (Date.now() - ms > 86400000) s += ' del ' + p(d.getDate()) + '/' + p(d.getMonth() + 1);
  return s;
}
// Página guardada + aviso «sin conexión» (igual que hace la app de Android)
function offlinePage(res) {
  var saved = +(res.headers.get('X-TE-Saved') || 0);
  return res.text().then(function (t) {
    var note = '<div class="te-off" role="status">Sin conexión con el servidor' + (saved ? ' · copia de las ' + hhmm(saved) : '') +
      '</div><script>window.TE_OFFLINE=1</script>';
    t = t.indexOf('</body>') >= 0 ? t.replace('</body>', note + '</body>') : t + note;
    var h = new Headers(res.headers); h.set('Content-Type', 'text/html; charset=utf-8'); h.set('X-TE-Offline', '1');
    return new Response(t, { status: 200, headers: h });
  });
}
function noCopy(json) {
  if (json) return new Response(JSON.stringify({ error: 'Sin conexión con el servidor' }), { status: 200,
    headers: { 'Content-Type': 'application/json; charset=utf-8', 'X-TE-Offline': '1' } });
  return new Response('<!doctype html><html lang=es><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">' +
    '<title>SentryEye</title><body style="margin:0;background:#161718;color:#f4f4f5;font:15px/1.5 system-ui,sans-serif;display:flex;' +
    'align-items:center;justify-content:center;min-height:100vh;text-align:center;padding:24px"><div><h2 style="font-weight:500">' +
    'Sin conexión con el servidor</h2><p style="color:#9b9ea4">Esta página no estaba guardada en este dispositivo.</p>' +
    '<p><a style="color:#8fb0ff" href="/log/screen">Abrir LIVE</a> · <a style="color:#8fb0ff" href="/log">Diario</a></p></div>',
    { status: 200, headers: { 'Content-Type': 'text/html; charset=utf-8', 'X-TE-Offline': '1' } });
}

self.addEventListener('fetch', function (e) {
  var req = e.request;
  if (req.method !== 'GET') return;
  var u = new URL(req.url);
  if (u.origin !== self.location.origin) return;
  if (u.pathname === '/logout') {  // al salir se borra la copia guardada
    e.waitUntil(caches.delete(CACHE));
    return;
  }
  if (NOCACHE.test(u.pathname) || u.pathname === '/sw.js' || /\\.(wav|mp4)$/.test(u.pathname)) return;
  if (u.pathname.indexOf('/static/') === 0 || u.pathname.indexOf('/tiles/') === 0) {
    // archivos con versión: primero la copia
    e.respondWith(caches.match(cacheKey(req)).then(function (hit) {
      return hit || fetch(req).then(function (res) { e.waitUntil(store(req, res.clone())); return res; });
    }));
    return;
  }
  var page = req.mode === 'navigate' || (req.headers.get('Accept') || '').indexOf('text/html') >= 0;
  var json = /\\.json$/.test(u.pathname);
  if (!page && !json) return;
  if (!(u.pathname === '/' || u.pathname === '/admin' || u.pathname === '/log' || u.pathname.indexOf('/log/') === 0)) return;
  // primero la red; si no hay conexión, la última copia
  e.respondWith(fetch(req).then(function (res) {
    if (res.ok && !res.redirected && !res.headers.get('X-CE-Shell')) e.waitUntil(store(req, res.clone()));
    return res;
  }).catch(function () {
    return caches.match(cacheKey(req)).then(function (hit) {
      if (!hit && page) return caches.match(new URL('/log/screen', self.location.origin).href).then(function (h2) {
        return u.pathname === '/' && h2 ? offlinePage(h2) : noCopy(false);
      });
      if (!hit) return noCopy(json);
      if (page) return offlinePage(hit);
      var h = new Headers(hit.headers); h.set('X-TE-Offline', '1');
      return hit.blob().then(function (b) { return new Response(b, { status: 200, headers: h }); });
    });
  }));
});

// te.js pide guardar LIVE, el diario y el panel cada 20 minutos
self.addEventListener('message', function (e) {
  var urls = (e.data && e.data.warm) || [];
  if (!urls.length) return;
  e.waitUntil(Promise.all(urls.slice(0, 40).map(function (p) {
    var u = new URL(p, self.location.origin);
    if (u.origin !== self.location.origin || NOCACHE.test(u.pathname)) return null;
    return fetch(u.href, { credentials: 'same-origin', cache: 'no-store' }).then(function (res) { return store(u.href, res); })
      .catch(function () {});
  })));
});

self.addEventListener('push', function (e) {
  var d = {};
  try { d = e.data ? e.data.json() : {}; } catch (x) { d = { title: 'SentryEye', body: e.data ? e.data.text() : '' }; }
  e.waitUntil(self.registration.showNotification(d.title || 'SentryEye', {
    body: d.body || '', tag: d.tag || undefined, icon: '/static/icon.png', badge: '/static/icon.png',
    data: { url: d.url || '/log/screen' }, requireInteraction: (d.sev || 0) >= 2
  }).then(function () {
    // iPhone (web app en la pantalla de inicio) y otros: punto en el icono hasta que se abra
    if (self.navigator && self.navigator.setAppBadge) return self.navigator.setAppBadge(d.badge || undefined).catch(function () {});
  }).then(function () {
    // si la web está abierta, que enseñe el aviso en pantalla y suene la campana
    return self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(function (list) {
      list.forEach(function (c) { try { c.postMessage({ type: 'ce-push', data: d }); } catch (x) {} });
    });
  }));
});
self.addEventListener('notificationclick', function (e) {
  e.notification.close();
  var url = (e.notification.data && e.notification.data.url) || '/log/screen';
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(function (list) {
    for (var i = 0; i < list.length; i++) { if ('focus' in list[i]) { list[i].navigate(url); return list[i].focus(); } }
    return self.clients.openWindow(url);
  }));
});
"""

PUBKEY_PATH = "/.well-known/appspecific/com.tesla.3p.public-key.pem"


class Web:

    def __init__(self, bridge, initial_password=None, port=8787, ping_seconds=45, listen=True):
        """initial_password: solo para pruebas automáticas. En producción el primer usuario es admin / admin1234."""
        self.bridge = bridge
        self.port = port
        self.ping_seconds = ping_seconds
        self.flashes = {}
        self._fails = []
        self.users = Users(os.path.join(bridge.data_dir, "users.json"), initial_password)
        self.pages = LogPages(bridge)
        self.pages.users = self.users
        self.tiles = TileCache(bridge.data_dir)
        self._tickets = {}
        bridge.web_login_ticket = self.login_ticket
        bridge.web_users = self.users
        self.httpd = None
        if listen:
            handler = type("H", (Handler,), {"web": self})
            self.httpd = ThreadingHTTPServer(("0.0.0.0", port), handler)
            self.httpd.daemon_threads = True

    def start(self):
        t = threading.Thread(target=self.httpd.serve_forever, name="http", daemon=True)
        t.start()
        return t

    # ---- entrada directa tras vincular el móvil con usuario y contraseña (un solo uso, 10 minutos) ----

    def login_ticket(self, name):
        now = time.time()
        self._tickets = {k: v for k, v in self._tickets.items() if v[1] > now}
        k = secrets.token_urlsafe(24)
        self._tickets[k] = (name, now + 600)
        return k

    def use_ticket(self, k):
        v = self._tickets.pop(k or "", None)
        return v[0] if v and v[1] > time.time() and self.users.get(v[0]) else None

    # ---- sesión de usuario (cookie firmada: usuario, caducidad y versión de sesión) ----

    def _sign(self, msg):
        return hmac.new(self.bridge.settings.get("session_secret").encode(), msg.encode(), hashlib.sha256).hexdigest()

    def make_session(self, name):
        exp = str(int(time.time()) + 60 * 86400)
        sv = str(self.users.session_version(name))
        return "%s.%s.%s.%s" % (name, exp, sv, self._sign("user|%s|%s|%s" % (name, exp, sv)))

    def check_session(self, value):
        """Devuelve el usuario de la cookie o None. Cambiar la contraseña, la categoría o borrar el usuario
        invalida sus sesiones (cambia la versión de sesión)."""
        try:
            name, exp, sv, sig = value.rsplit(".", 3)
            if int(exp) < time.time() or not hmac.compare_digest(sig, self._sign("user|%s|%s|%s" % (name, exp, sv))):
                return None
            u = self.users.get(name)
            return u if u and str(u.get("sv")) == sv else None
        except (ValueError, AttributeError):
            return None

    # ---- sesión de la app (WebView del diario, solo lectura) ----

    def _app_tag(self):
        tok = self.bridge.settings.get("app_token") or ""
        return hashlib.sha256(tok.encode()).hexdigest()[:16]

    def make_app_session(self):
        exp = str(int(time.time()) + 30 * 86400)
        return exp + "." + self._sign("app|" + exp + "|" + self._app_tag())

    def check_app_session(self, value):
        try:
            exp, sig = value.split(".", 1)
            return int(exp) > time.time() and hmac.compare_digest(sig, self._sign("app|" + exp + "|" + self._app_tag()))
        except (ValueError, AttributeError):
            return False

    def login_allowed(self):
        now = time.time()
        self._fails = [t for t in self._fails if now - t < 600]
        return len(self._fails) < 10


class Handler(BaseHTTPRequestHandler):
    web = None
    server_version = "SentryEye"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        if "/api/v1/stream" not in (self.path or ""):
            log.debug("%s %s", self.address_string(), fmt % args)

    # ---------- utilidades ----------

    @property
    def b(self):
        return self.web.bridge

    def _send(self, code, body, ctype="application/json; charset=utf-8", headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if ctype.startswith("text/html"):
            self.send_header("X-Frame-Options", "SAMEORIGIN")   # la Pantalla se muestra dentro del menú principal
            self.send_header("Referrer-Policy", "strict-origin")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _redirect(self, location, cookie=None):
        h = {"Location": location}
        if cookie:
            h["Set-Cookie"] = cookie
        self._send(303, b"", "text/plain", h)

    def _url(self):
        u = urllib.parse.urlsplit(self.path)
        return u.path, urllib.parse.parse_qs(u.query)

    def _form(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 64 * 1024:
            return {}
        raw = self.rfile.read(n).decode("utf-8", "replace") if n else ""
        return {k: v[0] for k, v in urllib.parse.parse_qs(raw, keep_blank_values=True).items()}

    def _cookie(self, name):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == name:
                return v
        return None

    def handle_one_request(self):
        # con keep-alive el mismo objeto atiende varias peticiones: el usuario se calcula de nuevo en cada una
        self.__dict__.pop("_u", None)
        self.__dict__.pop("web", None)
        return super().handle_one_request()

    def _user(self):
        if not hasattr(self, "_u"):
            self._u = self.web.check_session(self._cookie("ce_s")) or self._device_user()
            self._seen_browser()
        return self._u

    def _devid(self):
        m = re.search(r"ce-dev/([A-Za-z0-9_-]{8,64})", self.headers.get("User-Agent") or "")
        return m.group(1) if m else None

    def _device_user(self):
        """App de Android vinculada con usuario y contraseña: entra con ese usuario (hasta que pulse «Salir»).
        Hace falta la sesión de la app (token) y el identificador del móvil que la app añade a su User-Agent."""
        did = self._devid()
        if not did or not self.web.check_app_session(self._cookie("te_app")):
            return None
        rec = self.b.devices.by_devid(did)
        if not rec or not rec.get("user") or rec.get("logged_out"):
            return None
        u = self.web.users.get(rec["user"])
        if not u or (rec.get("sv") is not None and str(u.get("sv")) != str(rec["sv"])):
            return None
        return u

    def _seen_browser(self):
        """Servidor → Móviles: quién entra desde el navegador (móvil u ordenador) con su usuario."""
        u = self._u
        if not u or self.command != "GET" or re.search(r"(Centry|Tesla)Eye-Android", self.headers.get("User-Agent") or ""):
            return
        p = self.path.split("?")[0]
        if not (p == "/" or p.startswith("/log") or p.startswith("/admin")) or p.endswith(".json"):
            return
        try:
            self.b.devices.browser(self._ip(), self.headers.get("User-Agent") or "", u["name"])
        except Exception:
            pass

    def _is_admin(self):
        u = self._user()
        return bool(u) and u["role"] == "admin" and not u.get("must_change")

    def _fkey(self):
        u = self._user()
        return u["name"] if u else "app"

    @property
    def flash(self):
        return self.web.flashes.get(("admin", self._fkey()))

    @flash.setter
    def flash(self, v):
        self.web.flashes[("admin", self._fkey())] = v

    @property
    def log_flash(self):
        return self.web.flashes.get(("log", self._fkey()))

    @log_flash.setter
    def log_flash(self, v):
        self.web.flashes[("log", self._fkey())] = v

    def _session_cookie(self, name):
        return "ce_s=%s; Max-Age=5184000; Path=/; HttpOnly; SameSite=Lax%s" % (
            self.web.make_session(name), "; Secure" if self._https() else "")

    def _must_change(self):
        u = self._user()
        return bool(u and u.get("must_change"))

    def _app_ok(self):
        auth = self.headers.get("Authorization") or ""
        tok = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        want = self.b.settings.get("app_token") or ""
        return bool(tok) and hmac.compare_digest(tok.encode("utf-8"), want.encode("utf-8"))

    def _ours(self):
        """Protección CSRF: solo nuestras páginas (y la app, que aún envía la cabecera antigua) la añaden."""
        return "1" in (self.headers.get("X-CentryEye"), self.headers.get("X-TeslaEye"))

    def _https(self):
        import ssl as _ssl
        return isinstance(self.request, _ssl.SSLSocket) or (self.headers.get("X-Forwarded-Proto") or "").lower() == "https"

    # ---------- GET ----------

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if self._pre("GET"):
            return
        path, q = self._url()
        try:
            if path == PUBKEY_PATH:
                return self._send(200, self.b.key.public_pem(), "application/x-pem-file")
            if path == "/health":
                return self._send(200, {"ok": True, "version": VERSION})
            if path == "/api/v1/whatsapp/webhook":
                ch = self.b.whatsapp.verify({k: v[0] for k, v in q.items()})
                return self._send(200, ch, "text/plain") if ch is not None else self._send(403, {"error": "token no válido"})
            if (path.startswith("/api/v1/box/") or path.startswith("/log/cams")) and self._cams_get(path, q):
                return
            if path == "/oauth/callback":
                return self._oauth_callback(q)
            if path == "/api/v1/discover":
                # sin token: la app lo usa para encontrar el servidor en la red local
                return self._send(200, {"app": "CentryEye", "brand": "SentryEye", "version": VERSION,
                                        "name": self.b.settings.get("vehicle_name") or "Mi Tesla",
                                        "url": ("https://" + self.b.public)
                                        if self.b.hostname else "", "pair": True})
            m = re.match(r"^/api/v1/pair/([A-Za-z0-9_-]{8,40})$", path)
            if m:
                return self._send(200, self.b.devices.status(m.group(1)))
            if path.startswith("/api/v1/"):
                return self._api_get(path, q)
            if path.startswith("/static/"):
                return self._static(path)
            if path == "/manifest.webmanifest":
                return self._send(200, json.dumps(MANIFEST, ensure_ascii=False), "application/manifest+json; charset=utf-8")
            if path == "/sw.js":
                return self._send(200, SERVICE_WORKER, "application/javascript; charset=utf-8")
            if path == "/app/session":
                # La app abre el diario en un WebView: cambia su token por una cookie de solo lectura
                if not self._app_ok():
                    return self._send(401, "<h3 style='font-family:sans-serif'>Vuelve a vincular la app</h3>",
                                      "text/html; charset=utf-8")
                cookie = "te_app=%s; Max-Age=2592000; Path=/; HttpOnly; SameSite=Lax%s" % (
                    self.web.make_app_session(), "; Secure" if self._https() else "")
                nxt = q.get("next", ["/log"])[0]
                return self._redirect(nxt if nxt.startswith("/log") else "/log", cookie)
            if path == "/app/login":
                # la app acaba de vincularse con usuario y contraseña: entra ya con ese usuario
                name = self.web.use_ticket(q.get("k", [""])[0])
                nxt = q.get("next", ["/log/screen"])[0]
                nxt = nxt if nxt.startswith("/") and not nxt.startswith("//") else "/log/screen"
                if not name:
                    return self._redirect(nxt)
                return self._redirect(nxt, self._session_cookie(name))
            m = re.match(r"^/tiles/(\d+)/(\d+)/(\d+)\.png$", path)
            if m:
                return self._tile(*[int(x) for x in m.groups()])
            if path == "/log/car/style.json" or path.startswith("/log/car/image/"):
                if not self._log_viewer():
                    return self._send(401, {"error": "inicia sesión"})
                if path == "/log/car/style.json":
                    return self._send(200, self._car_style())
                model = path.rsplit("/", 1)[-1]
                return self._car_image(model) if model in self.CAR_MODELS else self._send(404, {"error": "no encontrado"})
            if path == "/log/simple.json":
                if not self._log_viewer():
                    return self._send(401, {"error": "inicia sesión"})
                return self._send(200, self.web.pages.simple_json(self.web.pages.car(q)))
            if path == "/log/trips.json":
                if not self._log_viewer():
                    return self._send(401, {"error": "inicia sesión"})
                return self._send(200, self.web.pages.trips(self.web.pages.car(q), q.get("p", ["day"])[0]))
            if path in ("/log/nearby.json", "/log/commands.json"):
                if not self._log_viewer():
                    return self._send(401, {"error": "inicia sesión"})
                if path == "/log/commands.json":
                    return self._send(200, {"commands": self.b.commander.catalog(), "has_pin": self.b.commander.has_pin()})
                try:
                    return self._send(200, self.web.pages.nearby(ask_car=q.get("live", [""])[0] == "1"))
                except (CommandError, tesla.TeslaError) as e:
                    return self._send(400, {"error": str(e)})
            if path == "/log/app/token":
                # «Ajustes de la app» → «Tu servidor»: la app (o un administrador) obtiene la dirección y el token
                # de este servidor sin tener que copiarlos a mano
                who = self._log_viewer()
                if who not in ("admin", "app"):
                    return self._send(401, {"error": "inicia sesión como administrador"})
                return self._send(200, {"url": "https://" + self.b.public if self.b.hostname else "",
                                        "token": self.b.settings.get("app_token")})
            if path == "/log/events.json":
                if not self._log_viewer():
                    return self._send(401, {"error": "inicia sesión"})
                if "after" in q:
                    # avisos nuevos para la campana del ordenador (del más antiguo al más nuevo)
                    evs = self.b.events.list(after_id=_int(q["after"][0]), limit=50)
                    u = self._user()
                    return self._send(200, {"events": evs, "last": evs[-1]["id"] if evs else _int(q["after"][0]),
                                            "pairs": self.b.devices.count() if u and u["role"] == "admin" else 0,
                                            "pv": self.b.devices.version if u and u["role"] == "admin" else 0})
                evs = self.b.events.recent(300)
                u = self._user()
                return self._send(200, {"events": evs, "last": evs[0]["id"] if evs else 0,
                                        "pairs": self.b.devices.count() if u and u["role"] == "admin" else 0,
                                            "pv": self.b.devices.version if u and u["role"] == "admin" else 0})
            if path == "/log/live.json":
                if not self._log_viewer():
                    return self._send(401, {"error": "inicia sesión"})
                if hasattr(self.b, "user_active"):
                    self.b.user_active()
                return self._send(200, self.web.pages.live(self.web.pages.car(q)))
            if path == "/login":
                if self._user():
                    return self._redirect("/")
                return self._send(200, page_login(self.web.users.default_pending()), "text/html; charset=utf-8")
            if path == "/logout":
                if self._devid():
                    self.b.devices.device_logout(self._devid())
                # en la app de Android se vuelve a LIVE (sigue entrando con su token, sin usuario)
                in_app = re.search(r"(Centry|Tesla)Eye-Android", self.headers.get("User-Agent") or "")
                return self._redirect("/log/screen#simple" if in_app else "/login",
                                      "ce_s=; Max-Age=0; Path=/; HttpOnly; SameSite=Lax")
            if path == "/log/me.json":
                u = self._user()
                return self._send(200, {"user": u["name"] if u else None, "role": u["role"] if u else None})
            if path == "/password":
                if not self._user():
                    return self._redirect("/login")
                return self._send(200, page_password(self._user()), "text/html; charset=utf-8")
            if self._must_change():
                # primer acceso (o contraseña restablecida): hay que cambiarla antes de seguir
                if path.endswith(".json"):
                    return self._send(401, {"error": "cambia tu contraseña"})
                return self._redirect("/password")
            if path == "/log" or path.startswith("/log/"):
                return self._log_page(path, q)
            if path == "/":
                if not self._user():
                    return self._redirect("/login")
                if not self._is_admin():
                    return self._redirect("/log/screen")
                return self._redirect("/log/screen" if self.b.settings.get("vin") else "/admin")
            if path == "/admin/moviles.json":
                if not self._is_admin():
                    return self._send(401, {"error": "inicia sesión como administrador"})
                return self._send(200, {"html": moviles_inner(self.b), "v": self.b.devices.version,
                                        "pairs": self.b.devices.count()})
            if path in ("/admin", "/admin/"):
                if not self._is_admin():
                    return self._redirect("/login")
                if self._wants_shell(q):
                    return self._shell("/admin", q, "admin")
                flash, self.flash = self.flash, None
                return self._send(200, page_dashboard(self.b, flash, self.web.pages, self._user()), "text/html; charset=utf-8")
            if path == "/admin/connect":
                if not self._is_admin():
                    return self._redirect("/login")
                if not (self.b.settings.get("client_id") and self.b.settings.get("client_secret")):
                    self.flash = ("err", "Guarda antes el Client ID y el Client Secret (paso 1).")
                    return self._redirect("/admin")
                return self._redirect(self.b.tesla.authorize_url())
            return self._send(404, {"error": "no encontrado"})
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _static(self, path):
        name = os.path.basename(path)
        full = os.path.join(STATIC_DIR, name)
        ext = os.path.splitext(name)[1]
        if ext not in STATIC_TYPES or not os.path.isfile(full):
            return self._send(404, {"error": "no encontrado"})
        with open(full, "rb") as f:
            data = f.read()
        # Safari (iPhone) pide el audio por trozos: sin respuestas 206 no lo reproduce
        rng = re.match(r"^bytes=(\d*)-(\d*)$", (self.headers.get("Range") or "").strip())
        if rng and (rng.group(1) or rng.group(2)):
            n = len(data)
            if rng.group(1):
                a = int(rng.group(1))
                b = min(int(rng.group(2)), n - 1) if rng.group(2) else n - 1
            else:
                a, b = max(0, n - int(rng.group(2))), n - 1
            if a >= n or a > b:
                self.send_response(416)
                self.send_header("Content-Range", "bytes */%d" % n)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(206)
            self.send_header("Content-Range", "bytes %d-%d/%d" % (a, b, n))
            data = data[a:b + 1]
        else:
            self.send_response(200)
        self.send_header("Content-Type", STATIC_TYPES[ext])
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "public, max-age=86400")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _tile(self, z, x, y):
        if not self._log_viewer():
            return self._send(401, {"error": "inicia sesión"})
        data = self.web.tiles.get(z, x, y)
        if data is None:
            return self._send(502, {"error": "mapa no disponible"})
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "private, max-age=604800")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _json(self, limit=16 * 1024):
        n = int(self.headers.get("Content-Length") or 0)
        if not n or n > limit:
            return {}
        try:
            v = json.loads(self.rfile.read(n).decode("utf-8"))
            return v if isinstance(v, dict) else {}
        except ValueError:
            return {}

    # ---- personalización del vehículo (modelo, color e imagen de cada modelo) ----
    CAR_MODELS = ("s", "3", "y", "x")

    def _car_style(self):
        st = dict(self.b.settings.get("car_style") or {})
        st.setdefault("model", "s")
        st.setdefault("color", "")
        st.setdefault("images", {})
        return {"model": st["model"], "color": st["color"], "images": st["images"]}

    def _car_post(self, path):
        if not self._log_viewer() or not self._ours():
            return self._send(403, {"error": "no permitido"})
        st = self._car_style()
        if path == "/log/car/style":
            body = self._json()
            model = str(body.get("model") or "s")
            color = str(body.get("color") or "")
            if model not in self.CAR_MODELS or (color and not re.match(r"^#[0-9a-fA-F]{6}$", color)):
                return self._send(400, {"error": "modelo o color no válidos"})
            if model != "s" and not st["images"].get(model):
                return self._send(400, {"error": "añade antes una imagen de ese modelo"})
            st.update(model=model, color=color.lower())
            self.b.settings.update(car_style=st)
            self.b.hub.publish("car", st)    # la app de Android pone el mismo coche al momento
            return self._send(200, st)
        body = self._json(limit=6 * 1024 * 1024)
        model = str(body.get("model") or "")
        m = re.match(r"^data:image/(webp|png|jpeg);base64,(.+)$", str(body.get("data") or ""), re.S)
        if model not in self.CAR_MODELS or not m:
            return self._send(400, {"error": "imagen no válida (usa JPG, PNG o WebP)"})
        import base64
        try:
            raw = base64.b64decode(m.group(2), validate=False)
        except ValueError:
            return self._send(400, {"error": "imagen no válida"})
        if len(raw) > 4 * 1024 * 1024:
            return self._send(400, {"error": "la imagen es demasiado grande"})
        d = os.path.join(self.b.data_dir, "car")
        os.makedirs(d, exist_ok=True)
        for old in os.listdir(d):
            if old.startswith(model + "."):
                os.remove(os.path.join(d, old))
        with open(os.path.join(d, "%s.%s" % (model, m.group(1))), "wb") as f:
            f.write(raw)
        st["images"][model] = int(time.time())
        self.b.settings.update(car_style=st)
        self.b.hub.publish("car", st)
        return self._send(200, st)

    def _car_image(self, model):
        d = os.path.join(self.b.data_dir, "car")
        for ext, ct in (("webp", "image/webp"), ("png", "image/png"), ("jpeg", "image/jpeg")):
            fp = os.path.join(d, "%s.%s" % (model, ext))
            if os.path.isfile(fp):
                with open(fp, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self.send_header("Content-Type", ct)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "private, max-age=31536000")
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(data)
                return
        return self._send(404, {"error": "sin imagen"})

    def _command(self, path):
        if path == "/api/v1/cmd":
            who = "app" if self._app_ok() else None
        else:
            who = self._log_viewer()
            # protección CSRF: solo nuestras páginas añaden esta cabecera
            if who and not self._ours():
                return self._send(403, {"error": "petición no permitida"})
        if not who:
            return self._send(401, {"error": "inicia sesión"})
        body = self._json()
        try:
            res = self.b.commander.run(str(body.get("cmd") or ""), body.get("params") or {}, body.get("pin"),
                                       source="la app" if who == "app" else "el panel web (%s)" % self._user()["name"] if self._user() else "el panel web")
            return self._send(200, res)
        except CommandError as e:
            return self._send(400, {"error": str(e), "code": e.code})
        except tesla.TeslaError as e:
            return self._send(502, {"error": str(e), "code": "tesla"})

    def _push(self, path):
        who = self._log_viewer()
        if not who:
            return self._send(401, {"error": "inicia sesión"})
        if not self._ours():
            return self._send(403, {"error": "petición no permitida"})
        body = self._json()
        p = self.b.pusher
        try:
            if path == "/log/push/subscribe":
                p.subscribe(body.get("subscription") or {}, str(body.get("label") or ""))
                return self._send(200, {"ok": True, "count": p.count()})
            if path == "/log/push/unsubscribe":
                p.unsubscribe(str((body.get("subscription") or {}).get("endpoint") or ""))
                return self._send(200, {"ok": True, "count": p.count()})
            if path == "/log/push/test-me":
                # notificación de prueba solo a este dispositivo, con la respuesta del servicio (Apple, Google…)
                return self._send(200, p.test_one(str(body.get("endpoint") or "")))
            if path == "/log/push/check":
                return self._send(200, dict(p.last_of(str(body.get("endpoint") or "")), version=VERSION))
            if path == "/log/push/test":
                self.b.test_event("panel LIVE")
                return self._send(200, {"ok": True, "count": p.count()})
        except ValueError as e:
            return self._send(400, {"error": str(e)})
        return self._send(404, {"error": "no encontrado"})

    def _events_delete(self):
        """Borrar avisos desde la web (LIVE → Seguridad / Avisos). Se sincroniza con los móviles vinculados."""
        if not self._log_viewer():
            return self._send(401, {"error": "inicia sesión"})
        if not self._ours():
            return self._send(403, {"error": "petición no permitida"})
        body = self._json()
        if body.get("all") is True:
            n = self.b.events.delete_all()
            self.b.hub.publish("deleted", {"all": True})
        else:
            try:
                i = int(body.get("id"))
            except (TypeError, ValueError):
                return self._send(400, {"error": "indica el aviso que quieres borrar"})
            n = self.b.events.delete(i)
            self.b.hub.publish("deleted", {"id": i})
        return self._send(200, {"ok": True, "deleted": n})

    def _log_viewer(self):
        """«admin», «user» (usuario del panel), «app» (WebView de la app) o None."""
        u = self._user()
        if u and not u.get("must_change"):
            return "admin" if u["role"] == "admin" else "user"
        if self.web.check_app_session(self._cookie("te_app")):
            return "app"
        return None

    def _wants_shell(self, q):
        """Al abrir una página del panel en el navegador (no al cargarla desde el menú) se manda la pantalla principal con
        el menú, y esa página se carga dentro sin recargar: el menú ya no se vuelve a dibujar al pulsarlo."""
        return (self.command == "GET" and (self.headers.get("Sec-Fetch-Dest") or "") == "document"
                and not self.headers.get("X-CE-Pjax") and "full" not in q)

    def _shell(self, path, q, who):
        out = self.web.pages.render("/log/screen", {}, who == "admin", who == "app", None, self._user())
        qs = urllib.parse.urlencode([(k, v) for k, vs in q.items() for v in vs])
        boot = path + ("?" + qs if qs else "")
        out = out.replace("<body class='tsl'", "<body class='tsl ce-boot' data-boot='%s'" % html.escape(boot, quote=True), 1)
        return self._send(200, out, "text/html; charset=utf-8", headers={"X-CE-Shell": "1", "Vary": "Sec-Fetch-Dest"})

    def _log_page(self, path, q):
        who = self._log_viewer()
        if not who:
            return self._redirect("/login")
        if (path.startswith("/log/settings") or path.startswith("/log/users")) and who != "admin":
            return self._redirect("/log")
        if path not in ("/log/screen", "/log/simple") and self._wants_shell(q):
            return self._shell(path, q, who)
        flash, self.log_flash = self.log_flash, None
        try:
            out = self.web.pages.render(path, q, who == "admin", who == "app", flash, self._user())
        except Exception as e:
            log.exception("Página %s", path)
            out = "<h3 style='font-family:sans-serif'>Error: %s</h3>" % html.escape(str(e))
        if out is None:
            return self._send(404, "<h3>No encontrado</h3>", "text/html; charset=utf-8")
        return self._send(200, out, "text/html; charset=utf-8")

    def _oauth_callback(self, q):
        if "error" in q:
            self.flash = ("err", "Tesla canceló el inicio de sesión: %s" % q.get("error_description", q["error"])[0])
            return self._redirect("/admin")
        try:
            self.b.tesla.exchange_code(q.get("code", [""])[0], q.get("state", [""])[0])
            self.flash = ("ok", "Cuenta de Tesla conectada.")
        except tesla.TeslaError as e:
            self.flash = ("err", str(e))
        return self._redirect("/admin")

    # ---------- API del móvil ----------

    def _ip(self):
        """IP del cliente. Si la petición llega de la red local (el proxy inverso del Synology), la real va en
        X-Real-IP o al final de X-Forwarded-For (la que añade el proxy)."""
        peer = self.client_address[0] if self.client_address else ""
        if peer.startswith("::ffff:"):
            peer = peer[7:]
        if is_private(peer):
            real = (self.headers.get("X-Real-IP") or "").strip()
            if not real:
                xff = [x.strip() for x in (self.headers.get("X-Forwarded-For") or "").split(",") if x.strip()]
                real = xff[-1] if xff else ""
            if re.match(r"^[0-9a-fA-F:.]{3,45}$", real):
                return real
        return peer

    # ---------- IP bloqueadas ----------

    def _pre(self, method):
        """Antes de cada petición: IP bloqueada (3 contraseñas mal, 1 hora) -> fuera."""
        ip = self._ip()
        acc = getattr(self.b, "access", None)
        if acc and acc.is_blocked(ip):
            n = int(self.headers.get("Content-Length") or 0)
            if 0 < n <= 1024 * 1024:
                self.rfile.read(n)
            self.close_connection = True
            self._send(403, page_blocked(), "text/html; charset=utf-8")
            return True
        # sin cifrar (puerto 8787 o http://IP:6333) solo desde la red de casa: desde Internet, siempre https por el 6333
        if not self._https() and not is_private(ip):
            self.close_connection = True
            self._send(403, {"error": "Desde Internet entra por https://tu-dominio:6333"})
            return True
        # asistente de instalación (la primera vez) y, mientras no esté terminado, todo lleva a él
        from . import setup
        path, q = self._url()
        if path.startswith("/setup") and setup.handle(self, method, path, q):
            return True
        return setup.gate(self, method, path)

    def _app_settings(self):
        r = alerts.routes(self.b.settings)
        return {"range_mode": self.b.settings.get("range_mode") or "typical",
                "channels": [{"key": k, "name": n} for k, n in alerts.CHANNELS],
                "alerts": [dict({"key": k, "name": n, "group": g}, **r[k]) for k, n, g, _ in alerts.TYPES]}

    def _api_get(self, path, q):
        if not self._app_ok():
            self.b.devices.reject(self._ip(), self.headers.get("User-Agent"), path,
                                  "sin token" if not self.headers.get("Authorization") else "token incorrecto")
            return self._send(401, {"error": "token de la app no válido"})
        self.b.devices.touch(self._ip(), self.headers.get("User-Agent"), path)
        if path == "/api/v1/info":
            return self._send(200, {"version": VERSION, "hostname": self.b.hostname,
                                    "state": self.b.public_state()})
        if path == "/api/v1/state":
            return self._send(200, self.b.public_state())
        if path == "/api/v1/settings":
            return self._send(200, self._app_settings())
        if path == "/api/v1/car/style":   # el mismo coche que Controles (modelo, color e imagen propia)
            return self._send(200, self._car_style())
        if path.startswith("/api/v1/car/image/"):
            model = path.rsplit("/", 1)[-1]
            return self._car_image(model) if model in self.CAR_MODELS else self._send(404, {"error": "no encontrado"})
        if path == "/api/v1/summary":   # app SentryEye (nativa)
            if q.get("fg", [""])[0] == "1" and hasattr(self.b, "user_active"):
                self.b.user_active()    # la app está abierta en pantalla (no la sincronización en segundo plano)
            return self._send(200, self.web.pages.app_summary(self.web.pages.car(q)))
        if path == "/api/v1/events":
            after = _int(q.get("after", ["0"])[0])
            return self._send(200, {"events": self.b.events.list(after_id=after)})
        if path == "/api/v1/stream":
            return self._stream(_int(q.get("after", ["0"])[0]))
        return self._send(404, {"error": "no encontrado"})

    def _stream(self, after):
        sub = self.b.hub.subscribe()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            out = [format_sse("hello", {"version": VERSION, "ping": self.web.ping_seconds}),
                   format_sse("state", self.b.public_state())]
            if after >= 0:
                for ev in self.b.events.list(after_id=after, limit=500):
                    out.append(format_sse("event", ev, ev["id"]))
            self.wfile.write(b"".join(out))
            self.wfile.flush()
            while True:
                try:
                    msg = sub.get(timeout=self.web.ping_seconds)
                except queue.Empty:
                    msg = b": ping\n\n"
                self.wfile.write(msg)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            self.b.hub.unsubscribe(sub)

    # ---------- Cámaras (Raspberry Pi Box Car SentryEye) ----------

    def _file(self, full, ctype, cache="private, max-age=3600", headers=None):
        """Envía un archivo grande por trozos, con Range (los vídeos se pueden adelantar y ver en el iPhone)."""
        n = os.path.getsize(full)
        a, b = 0, n - 1
        rng = re.match(r"^bytes=(\d*)-(\d*)$", (self.headers.get("Range") or "").strip())
        if rng and (rng.group(1) or rng.group(2)):
            if rng.group(1):
                a = int(rng.group(1))
                b = min(int(rng.group(2)), n - 1) if rng.group(2) else n - 1
            else:
                a, b = max(0, n - int(rng.group(2))), n - 1
            if a >= n or a > b:
                self.send_response(416)
                self.send_header("Content-Range", "bytes */%d" % n)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(206)
            self.send_header("Content-Range", "bytes %d-%d/%d" % (a, b, n))
        else:
            self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(b - a + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", cache)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(full, "rb") as f:
            f.seek(a)
            left = b - a + 1
            while left > 0:
                chunk = f.read(min(256 * 1024, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return
                left -= len(chunk)

    def _box_ok(self):
        return self.b.cameras.check_token(self.headers.get("Authorization"))

    def _cams_get(self, path, q):
        cams = self.b.cameras
        if path.startswith("/api/v1/box/"):
            if not self._box_ok():
                return self._send(401, {"error": "token de la Box Car no válido"}) or True
            if path == "/api/v1/box/config":
                return self._send(200, cams.box_config()) or True
            m = re.match(r"^/api/v1/box/event/([a-z0-9_-]+)/([a-z_]+\.(?:mp4|jpg))/size$", path)
            if m:
                return self._send(200, {"have": cams.have(m.group(1), m.group(2))}) or True
            if path == "/api/v1/box/package":
                import io
                import zipfile
                bio = io.BytesIO()
                root = os.path.join(os.path.dirname(__file__), "box")
                with zipfile.ZipFile(bio, "w", zipfile.ZIP_DEFLATED) as z:
                    for name in sorted(os.listdir(root)):
                        if os.path.isfile(os.path.join(root, name)) and not name.endswith(".pyc"):
                            z.write(os.path.join(root, name), name)
                return self._send(200, bio.getvalue(), "application/zip") or True
            return self._send(404, {"error": "no encontrado"}) or True
        if not self._log_viewer():
            return self._send(401, {"error": "inicia sesión"}) or True
        if path.startswith("/log/cams/usb"):
            from .usbread import UsbError
            if not self._is_admin():
                return self._send(403, {"error": "solo administradores"}) or True
            usb = self.b.usb
            try:
                if path == "/log/cams/usb.json":
                    drives = usb.drives()
                    want = q.get("drive", [""])[0]
                    tc = [d for d in drives if d["teslacam"]]
                    drive = want if any(d["id"] == want for d in drives) else (tc[0]["id"] if tc else "")
                    evs = usb.events(drive) if drive and any(d["id"] == drive and d["teslacam"] for d in drives) else []
                    return self._send(200, {"available": usb.available(), "drives": drives, "drive": drive, "events": evs,
                                            "job": usb.job}) or True
                if path == "/log/cams/usb/f":
                    p = usb.path(q.get("p", [""])[0])
                    ctype = "video/mp4" if p.endswith(".mp4") else "image/png" if p.endswith(".png") else "image/jpeg"
                    hd = {"Content-Disposition": 'attachment; filename="%s"' % os.path.basename(p).replace('"', "")} \
                        if q.get("dl", [""])[0] == "1" else None
                    return self._file(p, ctype, headers=hd) or True
            except UsbError as e:
                return self._send(404 if path.endswith("/f") else 400, {"error": str(e)}) or True
            return self._send(404, {"error": "no encontrado"}) or True
        if path == "/log/cams/track.json":
            from .cameras import CamError
            try:
                return self._send(200, cams.track(q.get("from", ["0"])[0], q.get("to", ["0"])[0])) or True
            except (CamError, ValueError) as e:
                return self._send(400, {"error": str(e) or "Intervalo no válido."}) or True
        if path == "/log/cams.json":
            from .cameras import ANGLE_LABEL
            return self._send(200, {"events": cams.list(), "stream": cams.stream_info(), "angles": ANGLE_LABEL,
                                    "box": {k: v for k, v in cams.box_info().items() if k in ("online", "seen", "version",
                                            "usb_free", "usb_total", "signal", "net", "car_connected", "latest")},
                                    "admin": self._is_admin(), "stream_on": False}) or True
        if path == "/log/cams/config.json":
            if not self._is_admin():
                return self._send(403, {"error": "solo administradores"}) or True
            from . import alerts
            c = cams.public_config()
            c["alert_types"] = [{"key": k, "label": lb, "group": g} for k, lb, g, _ in alerts.TYPES]
            c["alert_channels"] = [{"key": k, "label": lb} for k, lb in alerts.CHANNELS]
            c["alert_routes"] = alerts.routes(self.b.settings)
            c["whatsapp"] = self.b.whatsapp.public_config()
            c["token"] = cams.token()
            c["server"] = ("https://" + self.b.public) if self.b.hostname else ""
            return self._send(200, c) or True
        if path == "/log/cams/folders.json":
            if not self._is_admin():
                return self._send(403, {"error": "solo administradores"}) or True
            from .cameras import CamError
            try:
                return self._send(200, cams.folders(q.get("path", [""])[0])) or True
            except CamError as e:
                return self._send(400, {"error": str(e)}) or True
        m = re.match(r"^/log/cams/live/([a-z_]+)\.mp4$", path)
        if m:
            p = cams.stream_path(m.group(1))
            return (self._file(p, "video/mp4", "no-store") if p else self._send(404, {"error": "sin directo"})) or True
        m = re.match(r"^/log/cams/([a-z0-9_-]+)/([a-z_]+\.(?:mp4|jpg))$", path)
        if m:
            p = cams.path(m.group(1), m.group(2))
            if not p:
                return self._send(404, {"error": "no encontrado"}) or True
            hd = {"Content-Disposition": 'attachment; filename="%s-%s"' % (m.group(1), m.group(2))} \
                if q.get("dl", [""])[0] == "1" else None
            return self._file(p, "video/mp4" if p.endswith(".mp4") else "image/jpeg", headers=hd) or True
        return False

    def _cams_post(self, path):
        from .cameras import CamError
        cams = self.b.cameras
        if path.startswith("/api/v1/box/"):
            if not self._box_ok():
                return self._send(401, {"error": "token de la Box Car no válido"}) or True
            try:
                if path == "/api/v1/box/heartbeat":
                    return self._send(200, cams.heartbeat(self._json(64 * 1024), self._ip())) or True
                if path == "/api/v1/box/event":
                    m = cams.new_event(self._json(64 * 1024))
                    return self._send(200, {"ok": True, "id": m["id"], "files": m.get("files")}) or True
                m = re.match(r"^/api/v1/box/event/([a-z0-9_-]+)/done$", path)
                if m:
                    return self._send(200, cams.done(m.group(1))) or True
            except CamError as e:
                return self._send(400, {"error": str(e)}) or True
            return self._send(404, {"error": "no encontrado"}) or True
        if not path.startswith("/log/cams"):
            return False
        if not self._is_admin():
            return self._send(403, {"error": "solo administradores"}) or True
        if not self._ours():
            return self._send(403, {"error": "petición no permitida"}) or True
        body = self._json(256 * 1024)
        try:
            if path == "/log/cams/config":
                from . import alerts
                if isinstance(body.get("alerts"), dict):
                    alerts.save(self.b.settings, body.pop("alerts"), only=alerts.CAMERA_TYPES)
                if isinstance(body.get("whatsapp"), dict):
                    self.b.whatsapp.save_config(body.pop("whatsapp"))
                cams.save_config(body)
                return self._send(200, {"ok": True, "msg": "Configuración guardada. La Box Car la recibe en menos de un minuto."}) or True
            if path == "/log/cams/test/telegram":
                return self._send(200, {"ok": True, "msg": cams.test_telegram(body.get("token"), body.get("recipients"))}) or True
            if path == "/log/cams/test/dropbox":
                return self._send(200, {"ok": True, "msg": cams.test_dropbox()}) or True
            if path == "/log/cams/dropbox/url":
                return self._send(200, {"ok": True, "url": cams.dropbox_auth_url(body.get("app_key"))}) or True
            if path == "/log/cams/dropbox/connect":
                return self._send(200, {"ok": True, "msg": cams.dropbox_connect(body.get("app_key"), body.get("app_secret"),
                                                                                  body.get("code"))}) or True
            if path == "/log/cams/usb/rescan":
                # Sin «rslave», el contenedor solo ve los USB que ya estaban conectados al arrancar: se reinicia solo
                # (Docker lo vuelve a arrancar por «restart: unless-stopped») y al volver ya ve el disco nuevo.
                if self.b.usb.job.get("running"):
                    return self._send(400, {"error": "Espera a que termine de guardar los vídeos."}) or True
                self.b.usb.restart_soon()
                return self._send(200, {"ok": True, "msg": "Reiniciando el servidor para detectar el USB (unos 20 segundos)…"}) or True
            if path == "/log/cams/usb/import":
                from .usbread import UsbError
                try:
                    return self._send(200, {"ok": True, "job": self.b.usb.start_import(body.get("drive")),
                                            "msg": "Guardando los vídeos del USB en la NAS…"}) or True
                except UsbError as e:
                    return self._send(400, {"error": str(e)}) or True
            if path.startswith("/log/cams/wa/"):
                from .whatsapp import WaError, _digits
                wa = self.b.whatsapp
                try:
                    if isinstance(body.get("whatsapp"), dict):
                        wa.save_config(body["whatsapp"])
                    if path == "/log/cams/wa/test":
                        return self._send(200, {"ok": True, "msg": " · ".join(wa.test())}) or True
                    num = _digits(body.get("number"))
                    if num not in wa.recipients():
                        raise WaError("Ese número no está en los destinatarios.")
                    if path == "/log/cams/wa/permission":
                        wa.ask_permission(num)
                        return self._send(200, {"ok": True, "msg": "Petición de permiso enviada a %s." % num}) or True
                    if path == "/log/cams/wa/call":
                        if wa.permission(num, refresh=True) != "granted":
                            raise WaError("%s aún no ha aceptado el permiso de llamadas." % num)
                        wa.call(num, "Llamada de prueba de SentryEye.")
                        return self._send(200, {"ok": True, "msg": "Llamando a %s…" % num}) or True
                except WaError as e:
                    return self._send(400, {"error": str(e)}) or True
                return self._send(404, {"error": "no encontrado"}) or True
            if path == "/log/cams/mkdir":
                return self._send(200, dict(cams.mkdir(body.get("path"), body.get("name")), ok=True)) or True
            if path == "/log/cams/token":
                return self._send(200, {"ok": True, "token": cams.token(regenerate=True),
                                        "msg": "Token nuevo. Pon el nuevo en la Box Car (o vuelve a instalarla)."}) or True
            m = re.match(r"^/log/cams/([a-z0-9_-]+)/delete$", path)
            if m:
                return self._send(200, {"ok": cams.delete(m.group(1))}) or True
        except CamError as e:
            return self._send(400, {"ok": False, "error": str(e), "msg": str(e)}) or True
        return self._send(404, {"error": "no encontrado"}) or True

    def do_PUT(self):
        if self._pre("PUT"):
            return
        path, q = self._url()
        from .cameras import CamError, CHUNK_MAX
        n = int(self.headers.get("Content-Length") or 0)
        if not path.startswith("/api/v1/box/"):
            if 0 < n <= CHUNK_MAX:
                self.rfile.read(n)
            return self._send(404, {"error": "no encontrado"})
        if not self._box_ok():
            self.close_connection = True
            return self._send(401, {"error": "token de la Box Car no válido"})
        if n <= 0 or n > CHUNK_MAX:
            self.close_connection = True
            return self._send(413, {"error": "trozo demasiado grande"})
        body = self.rfile.read(n)
        try:
            off = int(q.get("off", ["0"])[0])
            total = int(q.get("total", [str(n)])[0])
            m = re.match(r"^/api/v1/box/event/([a-z0-9_-]+)/([a-z_]+\.(?:mp4|jpg))$", path)
            if m:
                return self._send(200, self.b.cameras.put_file(m.group(1), m.group(2), off, total, body))
            m = re.match(r"^/api/v1/box/stream/([a-z_]+)\.mp4$", path)
            if m:
                return self._send(200, self.b.cameras.put_stream(m.group(1), off, total, body))
        except (CamError, ValueError) as e:
            return self._send(400, {"error": str(e)})
        return self._send(404, {"error": "no encontrado"})

    def do_DELETE(self):
        if self._pre("DELETE"):
            return
        path, q = self._url()
        if not path.startswith("/api/v1/events"):
            return self._send(404, {"error": "no encontrado"})
        if not self._app_ok():
            return self._send(401, {"error": "token de la app no válido"})
        m = re.match(r"^/api/v1/events/(\d+)$", path)
        if m:
            n = self.b.events.delete(int(m.group(1)))
            self.b.hub.publish("deleted", {"id": int(m.group(1))})
        elif "ids" in q and re.match(r"^\d+(,\d+)*$", q["ids"][0]):
            ids = [int(x) for x in q["ids"][0].split(",")][:5000]
            n = self.b.events.delete_ids(ids)
            for i in ids:
                self.b.hub.publish("deleted", {"id": i})
        elif "day" in q and re.match(r"^\d{4}-\d{2}-\d{2}$", q["day"][0]):
            n = self.b.events.delete_day(q["day"][0])
            self.b.hub.publish("deleted", {"day": q["day"][0]})
        elif q.get("all", [""])[0] == "1":
            n = self.b.events.delete_all()
            self.b.hub.publish("deleted", {"all": True})
        else:
            return self._send(400, {"error": "indica un id, ?ids=1,2, ?day=AAAA-MM-DD o ?all=1"})
        return self._send(200, {"deleted": n})

    # ---------- POST ----------

    def do_POST(self):
        if self._pre("POST"):
            return
        path, _ = self._url()
        if path == "/api/v1/whatsapp/webhook":
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > 1024 * 1024:
                self.close_connection = True
                return self._send(413, {"error": "tamaño no válido"})
            raw = self.rfile.read(n)
            wa = self.b.whatsapp
            if not wa.check_signature(raw, self.headers.get("X-Hub-Signature-256")):
                return self._send(403, {"error": "firma no válida"})
            try:
                data = json.loads(raw.decode("utf-8"))
            except ValueError:
                return self._send(400, {"error": "json"})
            threading.Thread(target=wa.webhook, args=(data,), daemon=True).start()
            return self._send(200, {"ok": True})
        if (path.startswith("/api/v1/box/") or path.startswith("/log/cams")) and self._cams_post(path):
            return
        if path == "/api/v1/pair":
            body = self._json()
            host = (self.headers.get("Host") or "").strip()
            lan_url = ("http://" + host) if host and re.match(r"^[A-Za-z0-9.\-]+(:\d+)?$", host) else ""
            return self._send(200, self.b.devices.request(str(body.get("device") or ""), self._ip(), self.headers, lan_url,
                                                          str(body.get("id") or "")))
        m = re.match(r"^/api/v1/pair/([A-Za-z0-9_-]{8,40})/login$", path)
        if m:
            # segundo paso: ya aceptado en el panel; con usuario y contraseña del servidor recibe el token
            body = self._json()
            res = self.b.devices.login(m.group(1), str(body.get("user") or ""),
                                       str(body.get("password") or ""), self.web.users)
            acc = getattr(self.b, "access", None)
            if acc and isinstance(res, dict):
                if res.get("error") or (res.get("status") == "denied" and "intentos" in str(res.get("msg") or "")):
                    if acc.fail(self._ip(), str(body.get("user") or ""), "app") or acc.is_blocked(self._ip()):
                        return self._send(403, {"status": "denied", "msg": "Acceso bloqueado por intentos fallidos."})
                elif res.get("status") == "linked":
                    acc.ok(self._ip())
            return self._send(200, res)
        if path == "/api/v1/car/style":
            # color del coche desde la app: se guarda igual que en Pantalla → Personalizar el coche (el modelo no cambia)
            if not self._app_ok():
                return self._send(401, {"error": "token de la app no válido"})
            body = self._json()
            color = str(body.get("color") or "")
            if color and not re.match(r"^#[0-9a-fA-F]{6}$", color):
                return self._send(400, {"error": "color no válido"})
            st = self._car_style()
            st.update(color=color.lower())
            self.b.settings.update(car_style=st)
            self.b.hub.publish("car", st)    # el panel y los otros móviles también lo ven
            return self._send(200, st)
        if path == "/api/v1/telemetry":
            # botón «Activar telemetría» de la app (cuando está borrada para que el coche duerma)
            if not self._app_ok():
                return self._send(401, {"error": "token de la app no válido"})
            try:
                resp = self.b.telemetry_on_request()
            except tesla.TeslaError as e:
                return self._send(502, {"error": str(e)})
            return self._send(200, {"ok": bool((resp or {}).get("updated_vehicles")), "telemetry": "active"})
        if path == "/api/v1/settings":
            # la app cambia los mismos ajustes que Ajustes del servidor (autonomía y alertas)
            if not self._app_ok():
                return self._send(401, {"error": "token de la app no válido"})
            body = self._json()
            if body.get("range_mode") in ("typical", "rated"):
                self.b.settings.update(range_mode=body["range_mode"])
            if isinstance(body.get("alerts"), dict):
                alerts.save(self.b.settings, body["alerts"])
            return self._send(200, self._app_settings())
        if path == "/api/v1/test":
            if not self._app_ok():
                return self._send(401, {"error": "token de la app no válido"})
            self.b.test_event("móvil")
            return self._send(200, {"ok": True})
        if path in ("/api/v1/cmd", "/log/cmd"):
            return self._command(path)
        if path.startswith("/log/push/"):
            return self._push(path)
        if path == "/log/events/delete":
            return self._events_delete()
        if path == "/log/prefs":
            return self._prefs()
        if path in ("/log/car/style", "/log/car/image"):
            return self._car_post(path)
        form = self._form()
        if path == "/login":
            return self._login(form)
        if path == "/password":
            return self._password(form)
        if path.startswith("/log/users/"):
            return self._users_post(path, form)
        if path.startswith("/log/maint/"):
            if not self._log_viewer():
                return self._redirect("/login")
            self.log_flash = self.web.pages.maint_post(path, form)
            return self._redirect("/log/maint")
        if not self._is_admin():
            return self._redirect("/login")
        if path.startswith("/log/settings/"):
            try:
                self.log_flash = self.web.pages.settings_post(path, form)
            except Exception as e:
                self.log_flash = ("err", "Error: %s" % e)
            return self._redirect("/log/settings")
        if path.startswith("/admin/mail") and self._ours():
            from .mailer import MailError
            try:
                msg = self._admin_action(path, form)
                ok = not (path == "/admin/mail/diag" and "problemas" in (msg or ""))
                return self._send(200, {"ok": ok, "msg": msg, "html": mail_inner(self.b)})
            except (MailError, ValueError) as e:
                return self._send(200, {"ok": False, "msg": str(e), "html": mail_inner(self.b) if path != "/admin/mail" else None})
            except Exception as e:  # noqa
                log.exception("Correo %s", path)
                return self._send(200, {"ok": False, "msg": "Error: %s" % e})
        if path in ("/admin/pair", "/admin/forget", "/admin/drop") and self._ours():
            # botones de Móviles desde la página: se contesta solo con esa parte
            msg = self._admin_action(path, form)
            return self._send(200, {"ok": True, "msg": msg, "html": moviles_inner(self.b), "v": self.b.devices.version,
                                    "pairs": self.b.devices.count()})
        try:
            msg = self._admin_action(path, form)
            if msg:
                self.flash = ("ok", msg)
        except (tesla.TeslaError, ValueError) as e:
            self.flash = ("err", str(e))
        except Exception as e:  # mostrar cualquier fallo en el panel
            log.exception("Acción %s", path)
            self.flash = ("err", "Error: %s" % e)
        return self._redirect("/admin#email" if path.startswith("/admin/mail") else "/admin")

    def _login(self, form):
        w = self.web
        hint = w.users.default_pending()
        if not w.login_allowed():
            return self._send(429, page_login(hint, "Demasiados intentos. Espera 10 minutos."), "text/html; charset=utf-8")
        ip, acc = self._ip(), getattr(self.b, "access", None)
        u = w.users.authenticate(form.get("user", ""), form.get("password", ""))
        if u:
            if self._devid():          # la app de Android: este móvil queda con ese usuario
                self.b.devices.device_login(self._devid(), u["name"], u.get("sv"))
            if acc:
                acc.ok(ip)
            return self._redirect("/password" if u.get("must_change") else "/", self._session_cookie(u["name"]))
        w._fails.append(time.time())
        time.sleep(1)
        if acc:
            if acc.fail(ip, form.get("user", ""), "web") or acc.is_blocked(ip):
                return self._send(403, page_blocked(), "text/html; charset=utf-8")
            left = acc.tries_left(ip)
            if not is_private(ip) and left:
                return self._send(401, page_login(hint, "Usuario o contraseña incorrectos. Te queda%s %d intento%s antes de "
                                                  "bloquear el acceso." % ("" if left == 1 else "n", left, "" if left == 1 else "s"),
                                                  form.get("user", "")), "text/html; charset=utf-8")
        return self._send(401, page_login(hint, "Usuario o contraseña incorrectos.", form.get("user", "")),
                          "text/html; charset=utf-8")

    def _password(self, form):
        u = self._user()
        if not u:
            return self._redirect("/login")
        forced = bool(u.get("must_change"))
        new, rep_ = form.get("new", ""), form.get("repeat", "")
        try:
            if new != rep_:
                raise UserError("Las dos contraseñas nuevas no coinciden.")
            self.web.users.change_password(u["name"], new, form.get("current", ""), check_current=not forced)
        except UserError as e:
            return self._send(400, page_password(u, str(e)), "text/html; charset=utf-8")
        self.log_flash = ("ok", "Contraseña cambiada.")
        # la versión de sesión cambió: nueva cookie para este navegador (las demás sesiones se cierran)
        return self._redirect("/" if forced else "/log/users" if u["role"] == "admin" else "/log/screen",
                              self._session_cookie(u["name"]))

    def _users_post(self, path, f):
        if not self._is_admin():
            return self._redirect("/login")
        users, me = self.web.users, self._user()["name"]
        action = path.rsplit("/", 1)[-1]
        try:
            if action == "add":
                users.add(f.get("user", ""), f.get("password", ""), f.get("role", "user"))
                msg = "Usuario «%s» añadido. Tendrá que cambiar la contraseña al entrar." % f.get("user", "").strip().lower()
            elif action == "delete":
                users.delete(f.get("user", ""), me)
                msg = "Usuario «%s» eliminado." % f.get("user", "")
            elif action == "role":
                users.set_role(f.get("user", ""), f.get("role", ""), me)
                msg = "Categoría de «%s»: %s." % (f.get("user", ""), ROLES.get(f.get("role", ""), ""))
            elif action == "reset":
                name = f.get("user", "").strip().lower()
                if name == me:
                    raise UserError("Para tu propia contraseña usa «Cambiar contraseña» (te pide la actual).")
                force = f.get("force") == "1"
                users.reset_password(name, f.get("password", ""), force)
                msg = ("Contraseña de «%s» cambiada%s." % (name, ": tendrá que cambiarla al entrar" if force else ""))
            else:
                return self._send(404, {"error": "no encontrado"})
            self.log_flash = ("ok", msg)
        except UserError as e:
            self.log_flash = ("err", str(e))
        return self._redirect("/log/users")

    def _prefs(self):
        """Preferencias del usuario (de momento, el mapa de cada página). Botón del disquete."""
        who = self._log_viewer()
        if not who:
            return self._send(401, {"error": "inicia sesión"})
        if not self._ours():
            return self._send(403, {"error": "petición no permitida"})
        body = self._json()
        key, val = str(body.get("key") or ""), str(body.get("value") or "")
        if key not in ("map_charges", "map_places", "map_query") or val not in ("gm", "gs", "apple"):
            return self._send(400, {"error": "preferencia no válida"})
        if who == "app":  # la app de Android no tiene usuario: su preferencia se guarda aparte
            prefs = dict(self.b.settings.get("app_prefs") or {}, **{key: val})
            self.b.settings.update(app_prefs=prefs)
        else:
            self.web.users.set_pref(self._user()["name"], key, val)
        return self._send(200, {"ok": True})

    def _admin_action(self, path, f):
        b = self.b
        s = b.settings
        if path == "/admin/pair":
            p = b.devices.decide(f.get("id", ""), f.get("accept") == "1")
            if not p:
                return "Esa petición ya no existe (caducó o ya se resolvió)."
            return ("Móvil «%s» aceptado: ahora la app pedirá un usuario y contraseña del servidor para terminar." if f.get("accept") == "1" else
                    "Móvil «%s» rechazado.") % p["device"]
        if path == "/admin/forget":
            b.devices.forget(_int(f.get("idx")))
            return ("Móvil borrado de la lista. Podrá volver a pedir acceso (para impedir que siga conectado, "
                    "regenera el token).")
        if path in ("/admin/mail", "/admin/mail/test"):
            from .mailer import MailError
            try:
                c = b.mailer.save(f)
                if path == "/admin/mail/test":
                    b.mailer.test()
                    return "Correo de prueba enviado a %s. Míralo en tu bandeja y en spam. %s" % (
                        c["to"], (b.mailer.last or {}).get("msg", "") if c.get("security") == "https" else "")
                return "Correo guardado: los recordatorios de mantenimiento irán a %s." % c["to"] if c["enabled"] else \
                    "Correo guardado (recordatorios desactivados)."
            except MailError as e:
                raise ValueError(str(e))
        if path == "/admin/mail/diag":
            from .mailer import MailError
            try:
                b.mailer.save(f)
            except MailError:
                pass
            d = b.mailer.diagnose((f.get("host") or "").strip() or None)
            bad = [i for i in d["items"] if not i["ok"]]
            return ("Diagnóstico hecho: la conexión con %s es correcta." % d["host"]) if not bad else \
                "Diagnóstico hecho: hay problemas con %s (mira el detalle en E-mail)." % d["host"]
        if path == "/admin/mail/clear":
            b.mailer.clear()
            return "Cuenta de correo quitada."
        if path == "/admin/drop":
            return "Petición borrada de la lista." if b.devices.drop(f.get("id", "")) else "Esa petición ya no existe."
        if path == "/admin/app":
            cid, secret = f.get("client_id", "").strip(), f.get("client_secret", "").strip()
            if not cid:
                raise tesla.TeslaError(400, "Falta el Client ID.")
            upd = {"client_id": cid}
            if secret:
                upd["client_secret"] = secret
            s.update(**upd)
            return "Datos de la aplicación de Tesla guardados."
        if path == "/admin/newkey":
            b.new_key()
            return "Clave nueva creada. Ahora: paso 3 (registrar el dominio), paso 6 (emparejar la llave virtual) y paso 7 (telemetría)."
        if path == "/admin/register":
            res = b.tesla.register_partner_checked(b.key.public_bytes.hex())
            s.update(partner_registered=True, partner_domain=s.get("hostname"))
            return "Dominio registrado en Tesla: %s" % json.dumps(res.get("response", res), ensure_ascii=False)[:300]
        if path == "/admin/refresh_token":
            rt = f.get("refresh_token", "").strip()
            if not rt:
                raise tesla.TeslaError(400, "Pega el refresh token.")
            b.tesla.set_refresh_token(rt)
            return "Refresh token aceptado y renovado."
        if path == "/admin/vehicles":
            vs = b.tesla.vehicles()
            s.update(vehicles=[{"vin": v.get("vin"), "name": v.get("display_name") or "Tesla"} for v in vs if v.get("vin")])
            if len(vs) == 1 and vs[0].get("vin"):
                s.update(vin=vs[0]["vin"], vehicle_name=vs[0].get("display_name") or "Tesla")
            return "Encontrados %d vehículo(s)." % len(vs)
        if path == "/admin/vehicle":
            vin = f.get("vin", "").strip()
            name = next((v["name"] for v in s.get("vehicles") or [] if v["vin"] == vin), "Tesla")
            s.update(vin=vin, vehicle_name=name)
            return "Vehículo seleccionado: %s" % name
        if path == "/admin/options":
            was = bool(s.get("smart_tele"))
            # un único selector de modo (antes eran varias casillas que se podían mezclar)
            mode = "full"   # SentryEye: siempre telemetría completa
            flags = {"full": (False, False, False, False), "park_delete": (True, True, False, False),
                     "min": (True, False, False, False), "saver": (False, False, False, True)}.get(mode, (False,) * 4)
            s.update(rhd=f.get("rhd") == "1", use_location=f.get("use_location") == "1",
                     smart_tele=flags[0], smart_delete=flags[1], smart_poll=flags[2], tm_mode=flags[3],
                     alerts_sentry_only=f.get("alerts_sentry_only") == "1")
            if mode in ("park_delete", "min") and s.get("tele_state") not in ("full", "min", "deleted"):
                s.update(tele_state="full" if s.get("telemetry_exp") else "deleted")
            was = was or bool(s.get("tm_mode"))
            b.detector.rhd = s.get("rhd")
            if was and not s.get("smart_tele") and s.get("tele_state") in ("min", "paused", "deleted") and not s.get("tele_off"):
                try:   # se desactiva el modo: vuelve la telemetría completa siempre
                    s.update(tele_state="full")
                    b.activate_telemetry()
                except tesla.TeslaError as e:
                    return "Opciones guardadas, pero no se pudo volver a la telemetría completa: %s" % e
            return "Opciones guardadas. Si cambiaste la ubicación, vuelve a activar la telemetría (paso 7)."
        if path == "/admin/telemetry":
            s.update(tele_off=False, tele_state="full")   # a mano: completa; el modo mínimo se ajusta solo después
            resp = b.activate_telemetry()
            skipped = {k: v for k, v in (resp.get("skipped_vehicles") or {}).items() if v}
            if resp.get("updated_vehicles"):
                return "Telemetría enviada al coche. Comprueba en el paso 8 que aparece «sincronizada»."
            reasons = {"missing_key": "falta emparejar la llave virtual (paso 6)",
                       "unsupported_firmware": "el software del coche es demasiado antiguo",
                       "unsupported_hardware": "este coche no admite Fleet Telemetry",
                       "max_configs": "el coche ya envía datos a 5 aplicaciones (máximo)"}
            raise tesla.TeslaError(400, "Tesla no aplicó la configuración: " + "; ".join(
                reasons.get(k, k) for k in skipped) if skipped else json.dumps(resp, ensure_ascii=False))
        if path == "/admin/telemetry/delete":
            b.tesla.delete_telemetry(s.get("vin"))
            s.update(telemetry_exp=None, tele_off=True, tele_state="off")
            return ("Telemetría borrada del coche: ya no envía nada y SentryEye no la volverá a activar solo. "
                    "Para volver a activarla pulsa «Activar telemetría».")
        if path == "/admin/check":
            st = b.tesla.telemetry_status(s.get("vin")).get("response") or {}
            err = {}
            try:
                err = b.tesla.telemetry_errors(s.get("vin")).get("response") or {}
            except tesla.TeslaError:
                pass
            s.update(last_check={"ts": time.time(), "synced": st.get("synced"), "key_paired": st.get("key_paired"),
                                 "limit_reached": st.get("limit_reached"), "errors": err.get("fleet_telemetry_errors") or []})
            return "Estado consultado."
        if path == "/admin/apptoken":
            import secrets
            s.update(app_token=secrets.token_urlsafe(32))
            return "Token del móvil regenerado: vuelve a vincular la app."
        if path == "/admin/test":
            b.test_event("panel web")
            return "Aviso de prueba enviado a los móviles conectados (%d)." % b.hub.count
        raise tesla.TeslaError(404, "Acción desconocida")


def _no_virtual_key(vin):
    """Model S y Model X anteriores a 2021 (año en la posición 10 del VIN) no usan llave virtual."""
    v = (vin or "").upper()
    if len(v) != 17 or v[3] not in ("S", "X"):
        return False
    years = "ABCDEFGHJKLMNPRSTVWXY123456789"   # 2010 = A … 2020 = L, 2021 = M
    i = years.find(v[9])
    return 0 <= i <= years.find("L")


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


# ---------------- HTML ----------------

AUTH_CSS = """
@font-face{font-family:Poppins;font-weight:400;font-display:swap;src:url(/static/poppins-regular.woff) format("woff")}
@font-face{font-family:Poppins;font-weight:500 600;font-display:swap;src:url(/static/poppins-medium.woff) format("woff")}
*{box-sizing:border-box}
html,body{margin:0;min-height:100%;background:#161718;color:#f4f4f5;font:15px/1.5 Poppins,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
-webkit-font-smoothing:antialiased}
body{display:flex;align-items:center;justify-content:center;min-height:100vh;min-height:100dvh;padding:24px 16px}
.box{width:100%;max-width:400px}
.brand{display:flex;align-items:center;gap:16px;margin:0 0 26px}
.brand img{width:64px;height:64px;display:block}
.brand h1{margin:0;font-size:28px;font-weight:500;letter-spacing:-.3px}.brand p{margin:2px 0 0;color:#9b9ea4;font-size:14px}
form{background:#1e1f21;border-radius:18px;padding:22px}
label{display:block;color:#9b9ea4;font-size:13px;margin:14px 0 6px}label:first-child{margin-top:0}
input{width:100%;background:#26272a;border:1px solid #34353a;color:#fff;border-radius:12px;padding:13px 14px;font:inherit;outline:none}
input:focus{border-color:#3e6ae1}
button{width:100%;margin-top:20px;background:#3e6ae1;color:#fff;border:0;border-radius:12px;padding:14px;font:500 15px Poppins,system-ui;cursor:pointer}
button:hover{filter:brightness(1.1)}
.err{background:rgba(232,33,39,.16);color:#ffb3b6;border-radius:12px;padding:12px 14px;margin:0 0 14px;font-size:14px}
.hint{display:flex;gap:12px;align-items:flex-start;background:#232427;border-radius:14px;padding:14px 16px;margin-top:14px;color:#c9cbcf;font-size:13.6px}
.hint[hidden]{display:none}.hint b{color:#fff;font-weight:500}.hint svg{width:22px;height:22px;flex:none;color:#9db5ff;margin-top:1px}
.note{color:#9b9ea4;font-size:13px;margin:14px 0 0}
a{color:#8fb0ff}
"""

INFO_ICON = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
             'stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 7.5h.01"/></svg>')


def _auth_page(title, body):
    return ("<!doctype html><html lang=es><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1,viewport-fit=cover'>"
            "<meta name=theme-color content='#161718'><link rel=icon href='/static/icon.png'>"
            "<link rel=apple-touch-icon href='/static/icon180.png'><link rel=manifest href='/manifest.webmanifest'>"
            "<meta name=apple-mobile-web-app-capable content=yes><meta name=mobile-web-app-capable content=yes>"
            "<meta name=apple-mobile-web-app-status-bar-style content=black-translucent>"
            "<meta name=apple-mobile-web-app-title content=SentryEye>"
            "<title>%s</title><style>%s</style></head><body><main class=box>"
            "<div class=brand><img src='/static/icon.png' alt=''><div><h1>SentryEye</h1><p>%s</p></div></div>%s%s</main></body></html>"
            % (html.escape(title), AUTH_CSS, html.escape(title.split(" · ")[-1]), body, IOS_HINT))


# iPhone/iPad en Safari (sin instalar): cómo tener SentryEye como app con avisos
IOS_HINT = ("<div class=hint id=ioshint hidden>%s<div><b>¿Usas iPhone o iPad?</b> Pulsa <b>Compartir</b> "
            "<svg viewBox='0 0 24 24' width=16 height=16 fill=none stroke=currentColor stroke-width=2 style='vertical-align:-3px;width:16px;height:16px;margin:0;display:inline'>"
            "<path d='M12 3v12M8 7l4-4 4 4M5 12v7a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-7'/></svg> y luego <b>«Añadir a pantalla de "
            "inicio»</b>. Abre SentryEye desde ese icono, entra con tu usuario y activa los avisos en Seguridad.</div></div>"
            "<script>(function(){var i=/iP(hone|ad|od)/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&"
            "navigator.maxTouchPoints>1),s=navigator.standalone===true||matchMedia('(display-mode: standalone)').matches;"
            "if(i&&!s)document.getElementById('ioshint').hidden=false;})();</script>") % INFO_ICON



def page_blocked():
    return ("<!doctype html><html lang=es><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>Acceso bloqueado</title><body style='margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;"
            "background:#161718;color:#f4f4f5;font:15px/1.5 system-ui,sans-serif;text-align:center;padding:24px'><div>"
            "<h2 style='font-weight:600'>Acceso bloqueado</h2><p style='color:#9b9ea4'>Demasiados intentos con un usuario o una "
            "contraseña incorrectos desde esta conexión.</p></div></body></html>")


def page_login(show_hint, error=None, user=""):
    body = (("<div class=err>%s</div>" % html.escape(error) if error else "")
            + "<form method=post action=/login autocomplete=on><label for=u>Usuario</label>"
              "<input id=u name=user autocomplete=username autocapitalize=off spellcheck=false required value='%s'%s>"
              "<label for=p>Contraseña</label><input id=p type=password name=password autocomplete=current-password required%s>"
              "<button>Entrar</button></form>" % (html.escape(user, quote=True), "" if user else " autofocus",
                                                  " autofocus" if user else ""))
    if show_hint:
        # Desaparece en cuanto el administrador cambia la contraseña inicial
        body += ("<div class=hint>%s<div>Primer acceso: usuario <b>%s</b> y contraseña <b>%s</b>. "
                 "Al entrar te pedirá cambiarla.</div></div>" % (INFO_ICON, DEFAULT_USER, DEFAULT_PASSWORD))
    return _auth_page("SentryEye · Iniciar sesión", body)


def page_password(user, error=None):
    forced = bool(user.get("must_change"))
    body = (("<div class=err>%s</div>" % html.escape(error) if error else "")
            + ("<div class=hint style='margin:0 0 14px'>%s<div>Hola, <b>%s</b>. Antes de seguir, elige una contraseña nueva "
               "(al menos %d caracteres).</div></div>" % (INFO_ICON, html.escape(user["name"]), MIN_LEN) if forced else "")
            + "<form method=post action=/password>"
            + ("" if forced else "<label for=c>Contraseña actual</label>"
               "<input id=c type=password name=current autocomplete=current-password required autofocus>")
            + "<label for=n>Contraseña nueva</label><input id=n type=password name=new autocomplete=new-password minlength=%d "
              "required%s><label for=r>Repite la contraseña nueva</label>"
              "<input id=r type=password name=repeat autocomplete=new-password minlength=%d required>"
              "<button>Guardar contraseña</button></form>" % (MIN_LEN, " autofocus" if forced else "", MIN_LEN)
            + ("<p class=note><a href='/log/screen'>Volver</a> · <a href='/logout'>Salir</a></p>" if not forced else
               "<p class=note><a href='/logout'>Salir</a></p>"))
    return _auth_page("SentryEye · Cambiar contraseña", body)


def _ua_kind(ua):
    """Nombre legible del navegador y si es un móvil."""
    ua = ua or ""
    dev = ("iPhone" if "iPhone" in ua else "iPad" if "iPad" in ua else "Android" if "Android" in ua else
           "Mac" if "Macintosh" in ua else "Windows" if "Windows" in ua else "Linux" if "Linux" in ua else "Navegador")
    br = ("Edge" if "Edg/" in ua else "Firefox" if "Firefox" in ua or "FxiOS" in ua else
          "Chrome" if "Chrome" in ua or "CriOS" in ua else "Safari" if "Safari" in ua else "")
    return ("%s · %s" % (dev, br) if br else dev), dev in ("iPhone", "iPad", "Android")


def moviles_inner(b):
    """Contenido de Servidor → Móviles (se refresca solo esta parte, sin recargar la página)."""
    e = html.escape
    dv = b.devices
    trash = ADM_ICONS["trash"]
    rows = []
    for p in dv.waiting():
        rows.append("<div class='st-row bad'><i>%s</i><div><b>%s</b><span>Pide conectarse · %s%s · %s</span></div>"
                    "<form method=post action=/admin/pair class=mv-act>"
                    "<input type=hidden name=id value='%s'><button name=accept value=1>Aceptar</button>"
                    "<button class=sec name=accept value=0>Rechazar</button>"
                    "<button class='sec mv-del' formaction=/admin/drop title='Borrar de la lista' aria-label='Borrar de la lista'>%s</button>"
                    "</form></div>" % (
                        ADM_ICONS["phone"], e(p["device"]), e(p["ip"]), " (red local)" if p.get("lan") else "",
                        _ago(p["ts"]), e(p["id"]), trash))
    for p in dv.accepted():
        rows.append("<div class='st-row'><i>%s</i><div><b>%s</b><span>Aceptado · esperando el usuario y la contraseña en la "
                    "app · %s</span></div><form method=post action=/admin/drop class=mv-act><input type=hidden name=id value='%s'>"
                    "<button class='sec mv-del' title='Borrar de la lista' aria-label='Borrar de la lista'>%s</button></form></div>"
                    % (ADM_ICONS["phone"], e(p["device"]), _ago(p["ts"]), e(p["id"]), trash))
    lst = dv.linked()
    for idx in range(len(lst) - 1, max(-1, len(lst) - 13), -1):
        d = lst[idx]
        rows.append("<div class='st-row ok'><i>%s</i><div><b>%s</b><span>Vinculado%s · %s · %s</span></div>"
                    "<form method=post action=/admin/forget class=mv-act><input type=hidden name=idx value=%d>"
                    "<button class='sec mv-del' title='Borrar este móvil' aria-label='Borrar este móvil'>%s</button></form></div>" % (
                        ADM_ICONS["phone"], e(d.get("device") or "Móvil"),
                        ((" · usuario " + e(d["user"]) + (" (ha salido)" if d.get("logged_out") else "")) if d.get("user")
                         else (" (%s)" % e(d.get("how") or ""))),
                        e(d.get("ip") or ""), _ago(d.get("ts")), idx, trash))
    for v in dv.browsers_list()[:8]:
        rows.append("<div class='st-row ok'><i>%s</i><div><b>%s</b><span>Navegador · usuario %s · %s · %s</span></div></div>" % (
            ADM_ICONS["phone"] if _ua_kind(v["ua"])[1] else ADM_ICONS["signal"], e(_ua_kind(v["ua"])[0]), e(v["user"]),
            e(v["ip"]), _ago(v["last"])))
    rej = "".join("<li>%s · <code>%s</code> · %s · %s</li>" % (_ago(r["ts"]), e(r["ip"]), e(r["reason"]), e(r["ua"] or ""))
                  for r in reversed(dv.rejected[-8:]))
    seen = "".join("<li>%s · <code>%s</code> · %s</li>" % (_ago(v["last"]), e(ip), e(v["ua"] or "app"))
                   for ip, v in sorted(dv.seen.items(), key=lambda kv: -kv[1]["last"])[:6])
    npend = len(dv.waiting())
    return ("<div class=mv-head><h2>Móviles%s</h2><button type=button class='sec mv-ref' title='Actualizar Móviles' "
            "aria-label='Actualizar Móviles'>%s<span>Actualizar</span></button></div>"
            "<p class=mut>Con el móvil en la misma wifi que el Synology, abre la app y pulsa <b>Buscar mi servidor</b> "
            "(o Ajustes de la app → Tu servidor → <b>Buscar en mi red</b>). Cada móvil envía <b>una sola petición</b>, que "
            "aparece aquí. Al aceptarla, la app pide el <b>usuario y la contraseña</b> de un usuario de este servidor y "
            "entonces recibe el token sola. Un móvil ya vinculado no vuelve a aparecer hasta que lo borres con la papelera.</p>"
            "<div class=st-grid style='grid-template-columns:1fr;margin-top:10px'>%s</div>%s%s" % (
                (" " + pair_badge(npend)) if npend else "", ADM_ICONS["refresh"],
                "".join(rows) or "<p class=mut>Aún no se ha vinculado ningún móvil.</p>",
                ("<p class=mut style='margin-top:14px'><b>Conexiones recientes de la app</b></p><ul class=mut>%s</ul>" % seen)
                if seen else "",
                ("<p class=mut style='margin-top:14px'><b>Intentos rechazados</b> (si tu móvil no conecta, mira aquí el "
                 "motivo):</p><ul class=mut>%s</ul>" % rej) if rej else ""))


def mail_html(b):
    """Servidor → E-mail: cuenta para los recordatorios de mantenimiento."""
    return ("<section class='card mail' id=email>%s</section>" % mail_inner(b))


def mail_inner(b):
    from .mailer import PRESETS, SECURITY
    e = html.escape
    c = b.mailer.cfg()
    prov = c.get("provider") or "google"
    opts = "".join("<option value=%s%s>%s</option>" % (k, " selected" if k == prov else "", e(v["label"])) for k, v in PRESETS.items())
    secs = "".join("<option value=%s%s>%s</option>" % (k, " selected" if k == (c.get("security") or PRESETS[prov]["security"]) else "",
                                                      e(v)) for k, v in SECURITY.items())
    last = b.mailer.last
    state = ("<div class='st-row %s'><i>%s</i><div><b>%s</b><span>%s</span></div></div>" % (
        "ok" if b.mailer.configured() else "", ADM_ICONS["mail"],
        ("Recordatorios activados → %s" % e(c.get("to"))) if b.mailer.configured() else
        ("Configurado pero desactivado" if c.get("host") else "Sin configurar"),
        ("Último envío: %s %s" % ("✓" if last["ok"] else "✕", e(last["msg"]))) if last else
        "Se envía un correo con cada aviso «Mantenimiento: revise avisos»."))
    dg = getattr(b.mailer, "diag", None)
    diag_html = ("<div class=mail-diag><p class=mut><b>Diagnóstico de la conexión</b> (%s, %s)</p>%s</div>" % (
        e(dg["host"]), _ago(dg["ts"]), "".join("<div class='st-row %s'><i>%s</i><div><b>%s</b><span>%s</span></div></div>" % (
            "ok" if i["ok"] else "bad", "✓" if i["ok"] else "✕", e(i["t"]), e(i["d"])) for i in dg["items"]))) if dg else ""
    data = json.dumps({k: {"host": v["host"], "port": v["port"], "security": v["security"], "help": v["help"]} for k, v in PRESETS.items()})
    return ("<h2>E-mail</h2><p class=mut>Añade una cuenta de correo (de Google o de otro "
            "proveedor) y SentryEye te enviará un <b>recordatorio por e-mail</b> cuando un mantenimiento esté a punto de vencer.</p>"
            "<div class='st-grid mail-st' style='grid-template-columns:1fr;margin:10px 0 14px'>%s</div>"
            "<form method=post action=/admin/mail class=mailf data-presets='%s'>"
            "<label>Cuenta<select name=provider>%s</select></label>"
            "<p class='mut mail-help'>%s</p>"
            "<label>Tu correo (usuario)<input name=user type=email autocomplete=username value='%s' placeholder='nombre@gmail.com'></label>"
            "<label>%s%s<input name=password type=password autocomplete=new-password placeholder='%s'></label>"
            "<label>Enviar los recordatorios a<input name=to type=email value='%s' placeholder='el mismo correo u otro'></label>"
            "<details class=mail-adv%s><summary>Servidor SMTP</summary>"
            "<label>Servidor<input name=host value='%s' placeholder='smtp.ejemplo.com'></label>"
            "<label>Puerto<input name=port inputmode=numeric value='%s'></label>"
            "<label>Seguridad<select name=security>%s</select></label></details>"
            "<label class=chk><input type=checkbox name=enabled value=1%s> Enviar recordatorios de mantenimiento</label>"
            "<div class=mail-btns><button>Guardar</button>"
            "<button class=sec formaction=/admin/mail/test>Enviar correo de prueba</button>"
            "<button class=sec formaction=/admin/mail/diag>Diagnosticar conexión</button>%s</div>"
            "<div class=mail-res role=status></div>%s</form>" % (
                state, e(data), opts, e(PRESETS[prov]["help"]), e(c.get("user") or ""),
                "Clave API" if prov == "brevo" else "Contraseña", " (guardada)" if c.get("password") else "",
                "••••••••" if c.get("password") else ("clave API de Brevo (empieza por xkeysib-)" if prov == "brevo" else
                                                    "contraseña de aplicación"),
                e(c.get("to") or ""), " open" if prov == "other" else "", e(c.get("host") or PRESETS[prov]["host"]),
                e(str(c.get("port") or PRESETS[prov]["port"])), secs, "" if c and not c.get("enabled") else " checked",
                "<button class=sec formaction=/admin/mail/clear>Quitar cuenta</button>" if c.get("host") else "",
                diag_html))


KEY_FIELDS = (("Odometer", "Kilómetros (millas en bruto)"), ("BatteryLevel", "Batería %"), ("Soc", "Batería utilizable %"),
              ("IdealBatteryRange", "Autonomía típica (millas)"), ("RatedRange", "Autonomía nominal (millas)"),
              ("EstBatteryRange", "Autonomía estimada (millas)"), ("ChargeLimitSoc", "Límite de carga %"),
              ("DetailedChargeState", "Estado de carga"), ("InsideTemp", "Temperatura interior"),
              ("OutsideTemp", "Temperatura exterior"), ("Locked", "Cerrado"), ("SentryMode", "Centinela"),
              ("Gear", "Marcha"), ("DoorState", "Puertas"), ("Location", "Ubicación"), ("Version", "Software"))


def fields_html(b):
    """Diagnóstico: qué datos está enviando de verdad el coche (último valor y cuándo)."""
    e = html.escape
    log_ = dict(getattr(b, "field_log", {}) or {})
    rows = []
    for k, label in KEY_FIELDS:
        v = log_.get(k)
        if v is None:
            rows.append("<tr><td>%s</td><td><code>%s</code></td><td class=mut>No ha llegado todavía</td><td></td></tr>" % (e(label), k))
        else:
            val = json.dumps(v[0], ensure_ascii=False)
            rows.append("<tr><td>%s</td><td><code>%s</code></td><td>%s</td><td class=mut>%s</td></tr>" % (
                e(label), k, e(val[:80]), _ago(v[1])))
    others = sorted(k for k in log_ if k not in dict(KEY_FIELDS))
    skip = b.settings.get("tele_skip") or []
    return ("<section class=card><h2>Datos que llegan del coche</h2>"
            "<p class=mut>Lo que el coche ha enviado desde que arrancó el servidor. Aparcado y dormido el coche no envía nada: "
            "los valores llegan cuando se despierta (al abrirlo, cargar o con el Centinela) y después cada vez que cambian.</p>"
            "<div style='overflow-x:auto'><table style='width:100%%;border-collapse:collapse;font-size:13px'>"
            "<tr><th align=left>Dato</th><th align=left>Campo</th><th align=left>Último valor</th><th align=left>Cuándo</th></tr>%s</table></div>"
            "<p class=mut>Otros campos recibidos (%d): %s</p>%s</section>") % (
        "".join(rows), len(others), e(", ".join(others)) or "ninguno",
        ("<p class=mut>El coche dice que no admite: <b>%s</b> (ya no se le piden).</p>" % e(", ".join(skip))) if skip else "")


def moviles_html(b):
    return "<section class='card mv' id=moviles data-v='%d'>%s</section>" % (b.devices.version, moviles_inner(b))


ADM_ICONS = {
    "signal": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M5 12.5a10 10 0 0 1 14 0M8 15.5a5.5 5.5 0 0 1 8 0"/><circle cx="12" cy="18.5" r="1.2" fill="currentColor"/></svg>',
    "car": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 15.5v-2.2c0-.9.6-1.6 1.4-1.8l2.6-.6 2.2-2.6c.4-.5 1-.8 1.6-.8h3.4c.7 0 1.3.3 1.7.9l1.8 2.4 1.6.4c.9.2 1.5 1 1.5 1.9v2.4"/><circle cx="7.1" cy="15.6" r="2"/><circle cx="16.9" cy="15.6" r="2"/></svg>',
    "shield": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>',
    "mail": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="m4 7 8 6 8-6"/></svg>',
    "trash": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16"/><path d="M10 11v6M14 11v6"/><path d="M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12"/><path d="M9 7V4.5A1.5 1.5 0 0 1 10.5 3h3A1.5 1.5 0 0 1 15 4.5V7"/></svg>',
    "refresh": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8 8 0 0 0-14.3-4.9L4 8"/><path d="M4 3.5V8h4.5"/><path d="M4 13a8 8 0 0 0 14.3 4.9L20 16"/><path d="M20 20.5V16h-4.5"/></svg>',
    "phone": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><rect x="6.5" y="2.5" width="11" height="19" rx="2.5"/><path d="M10.5 18.5h3"/></svg>',
    "clock": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
}


def _step(n, done, title, inner):
    return ("<section class='card step%s'><div class=st-row><i class=n>%s</i><div><b>%s</b><span>%s</span></div></div>%s</section>" % (
        " done" if done else "", "✓" if done else n, html.escape(title), "Hecho" if done else "Paso %s" % n, inner))


def _ago(ts):
    if not ts:
        return "nunca"
    d = int(time.time() - ts)
    if d < 60:
        return "hace %d s" % d
    if d < 3600:
        return "hace %d min" % (d // 60)
    if d < 86400:
        return "hace %d h" % (d // 3600)
    return time.strftime("%d/%m/%Y %H:%M", time.localtime(ts))


def page_dashboard(b, flash, pages, user=None):
    s = b.settings
    e = html.escape
    host = b.hostname
    has_app = bool(s.get("client_id") and s.get("client_secret"))
    tok = b.tesla.token_info()
    vin = s.get("vin")
    exp = s.get("telemetry_exp")
    chk = s.get("last_check") or {}
    st = b.public_state()
    parts = []
    if not host:
        parts.append("<div class='flash err'>Falta <code>PUBLIC_HOSTNAME</code> en docker-compose.yml.</div>")
    if flash:
        parts.append("<div class='flash %s'>%s</div>" % (flash[0], e(flash[1])))

    recv = st["telemetry_receiver"]
    veh = st.get("vehicle") or {}
    def tile(ic, title, sub, cls=""):
        return ("<div class='st-row %s'><i>%s</i><div><b>%s</b><span>%s</span></div></div>" % (cls, ADM_ICONS[ic], title, e(sub)))
    parts.append("<section class=card><h2>Estado</h2><div class=st-grid>%s%s%s%s%s</div></section>" % (
        tile("signal", "Receptor de telemetría", "Activo" if recv else "Sin conectar", "ok" if recv else "bad"),
        tile("car", "Coche", "En línea" if veh.get("online") else "Sin conexión o dormido", "ok" if veh.get("online") else ""),
        tile("shield", "Centinela", veh.get("sentry_label") or "—", "ok" if veh.get("sentry") in ("armed", "aware", "panic", "quiet") else ""),
        tile("phone", "Móviles conectados", str(b.hub.count), "ok" if b.hub.count else ""),
        tile("clock", "Último dato del coche", _ago(st.get("last_message_at")))))
    fr = b.front.status() if getattr(b, "front", None) else {}
    if fr:
        parts.append("<section class=card><h2>Puerto único %d</h2><div class=st-grid>%s%s</div>"
                     "<p class=mut>El coche se conecta a <code>%s:%d</code> (es lo que se envía en el paso 7). "
                     "Todo lo demás (panel, app, Box Car, WhatsApp y Telegram) entra por <code>https://%s</code>.</p>"
                     "<p class=mut>Huella SHA-256 del certificado (la Raspberry Pi Box Car SentryEye la muestra al fijarlo): "
                     "<code style='word-break:break-all'>%s</code></p>"
                     "<p><a class='btn sec' href='/setup/INSTALACION.txt'>Resumen de instalación</a> "
                     "<a class='btn sec' href='/setup/box-car-sentryeye-instalar.sh'>Script de la Raspberry Pi Box Car SentryEye</a> "
                     "<a class='btn sec' href='/setup?again=1'>Cambiar dirección (asistente)</a></p></section>" % (
            fr["port"],
            tile("car", "Conexión del coche por el puerto %d" % fr["port"],
                 ("Última: " + _ago(fr["car_last"])) if fr.get("car_last") else "Aún no se ha conectado",
                 "ok" if fr.get("car_last") else ""),
            tile("shield", "Certificado del panel", "Autofirmado (el navegador avisa; mira INSTALAR.md para Let's Encrypt)"
                 if fr.get("self_signed") else "Certificado propio (Let's Encrypt)", "" if fr.get("self_signed") else "ok"),
            e(fr["telemetry_host"]), fr["port"], e(b.public), e(fr.get("fingerprint") or "—")))

    parts.append(fields_html(b))

    redirect = "https://%s/oauth/callback" % b.public
    parts.append(_step(1, has_app, "Aplicación en developer.tesla.com",
        "<p class=mut>Crea una aplicación con origen permitido <code>https://%s</code> y URI de redirección "
        "<code>%s</code>. Permisos: solo <i>Vehicle Information</i> y <i>Vehicle Location</i>. "
        "SentryEye no usa <i>Vehicle Commands</i>: no envía órdenes al coche.</p>"
        "<form method=post action=/admin/app><label>Client ID</label><input type=text name=client_id value='%s' required>"
        "<label>Client Secret %s</label><input type=password name=client_secret placeholder='%s'>"
        "<button>Guardar</button></form>" % (e(b.public), e(redirect), e(s.get("client_id") or ""),
                                              "(guardado)" if s.get("client_secret") else "",
                                              "•••••• (déjalo vacío para no cambiarlo)" if s.get("client_secret") else "")))

    parts.append(_step(2, bool(host), "Clave pública publicada",
        "<p class=mut>Tesla la descarga de <a style='color:#fff' href='https://%s%s' target=_blank>https://%s%s</a> "
        "(siempre por el puerto 443). <b>Solo para los pasos 2, 3 y 6</b>: redirige en el router el puerto 443 al 6333 del servidor; "
        "cuando termines puedes quitarlo. Compruébalo con datos móviles. Mientras tanto también se ve en "
        "<a style='color:#fff' href='https://%s%s' target=_blank>https://%s%s</a>.</p>" % (
            e(host), PUBKEY_PATH, e(host), PUBKEY_PATH, e(b.public), PUBKEY_PATH, e(b.public), PUBKEY_PATH)))

    parts.append(_step(3, bool(s.get("partner_registered")) and s.get("partner_domain") in (None, host), "Registrar tu dominio en Tesla",
        "<p class=mut>Solo una vez. Requiere los pasos 1 y 2.</p><form method=post action=/admin/register>"
        "<button %s>Registrar %s</button></form>"
        "<details><summary class=mut style='margin-top:12px;cursor:pointer'>Tesla dice que la clave ya está registrada con otro dominio</summary>"
        "<p class=mut>Pasa si esta clave se usó antes con otro dominio (por ejemplo el antiguo de Cloudflare). Crea una clave nueva y "
        "después repite los pasos 3, 6 y 7. La llave virtual antigua puedes quitarla en la pantalla del coche (Controles → Bloqueos).</p>"
        "<form method=post action=/admin/newkey>"
        "<button class=sec>Crear una clave nueva</button></form></details>" % ("" if has_app else "disabled", e(host))))

    parts.append(_step(4, tok["connected"], "Conectar tu cuenta de Tesla",
        "<p class=mut>Inicias sesión en la web oficial de Tesla y autorizas tu propia aplicación. %s</p>"
        "<a class=btn href=/admin/connect>Conectar con Tesla</a>"
        "<details><summary class=mut style='margin-top:12px;cursor:pointer'>Ya tengo un refresh token de esta aplicación</summary>"
        "<form method=post action=/admin/refresh_token><label>Refresh token (debe generarse con el mismo Client ID)</label>"
        "<input type=password name=refresh_token><button class=sec>Usar este token</button></form></details>" % (
            ("Conectado. Caduca el access token: %s." % time.strftime("%d/%m %H:%M", time.localtime(tok["expires"])))
            if tok["connected"] and tok["expires"] else "")))

    vs = s.get("vehicles") or []
    opts = "".join("<option value='%s'%s>%s · %s</option>" % (e(v["vin"]), " selected" if v["vin"] == vin else "",
                                                               e(v["name"]), e(v["vin"])) for v in vs)
    parts.append(_step(5, bool(vin), "Elegir el coche",
        "<form method=post action=/admin/vehicles><button class=sec %s>Buscar mis coches</button></form>%s" % (
            "" if tok["connected"] else "disabled",
            ("<form method=post action=/admin/vehicle><select name=vin>%s</select><button>Usar este coche</button></form>" % opts)
            if vs else "")))

    legacy = _no_virtual_key(vin)
    if legacy:
        parts.append(_step(6, True, "Llave virtual",
            "<p class=mut>No hace falta en tu coche: los Model S y Model X anteriores a 2021 no usan llave virtual. "
            "La telemetría funciona sin ella (Tesla siempre dirá «Llave emparejada: no»).</p>"))
    else:
        parts.append(_step(6, bool(chk.get("key_paired")), "Emparejar la llave virtual",
            "<p class=mut>Abre este enlace <b>en el móvil donde tienes la app oficial de Tesla</b>, cerca del coche, y acepta:</p>"
            "<a class=btn href='https://tesla.com/_ak/%s'>tesla.com/_ak/%s</a>"
            "<p class=mut>La llave virtual permite a SentryEye recibir la telemetría (Tesla la exige para configurarla). No se usa para enviar órdenes.</p>" % (e(host), e(host))))

    parts.append(_step(7, bool(exp), "Activar Fleet Telemetry en el coche",
        "<p class=mut>Tesla le dirá al coche que envíe sus datos a <code>%s:%d</code>. SentryEye pide siempre la "
        "<b>telemetría completa</b>: km, batería, autonomía, límite de carga, cargas, temperaturas, posición, Centinela, "
        "puertas, ventanillas, cerraduras, marcha y alertas. El coche envía cada dato cuando cambia (aparcado casi nada).</p>"
        "<form method=post action=/admin/options class=row style='gap:18px'>"
        "<label style='margin:0'><input type=checkbox name=rhd value=1 %s> Volante a la derecha</label>"
        "<label style='margin:0'><input type=checkbox name=use_location value=1 %s> Usar ubicación (aviso de grúa)</label>"
        "<label style='margin:0'><input type=checkbox name=alerts_sentry_only value=1 %s> Avisos solo del Centinela</label>"
        "<button class=sec style='margin:0'>Guardar</button></form>"
        "<form method=post action=/admin/telemetry><button %s>%s</button></form>%s" % (
            e(b.telemetry_host), b.public_port, "checked" if s.get("rhd") else "",
            "checked" if s.get("use_location", True) else "",
            "checked" if s.get("alerts_sentry_only") else "", "" if vin else "disabled",
            "Volver a enviar configuración" if exp else "Activar telemetría",
            ("<p class=mut>Configurada hasta %s (se renueva sola).</p>" % time.strftime("%d/%m/%Y", time.localtime(exp)) if exp else "")
            + ("<p class=mut><b>Telemetría borrada a mano:</b> SentryEye no la volverá a activar sola.</p>" if s.get("tele_off") else "")
            + ("<form method=post action=/admin/telemetry/delete><button class=sec>Borrar la telemetría del coche</button></form>"
               if exp and not s.get("tele_off") else ""))))

    errs = chk.get("errors") or []
    err_html = "".join("<li><code>%s</code> %s</li>" % (e(str(x.get("name"))), e(str(x.get("error") or x.get("body") or "")))
                       for x in errs[:5])
    synced = chk.get("synced")
    parts.append(_step(8, bool(synced) and recv, "Comprobar",
        "<form method=post action=/admin/check><button class=sec %s>Consultar estado en Tesla</button></form>"
        "<p class=mut>%s</p>%s" % (
            "" if vin else "disabled",
            ("Sincronizada: <b>%s</b> · Llave emparejada: <b>%s</b> · Consultado %s" % (
                "sí" if synced else "no", "no hace falta (Model S/X anterior a 2021)" if legacy else "sí" if chk.get("key_paired") else "no",
                _ago(chk.get("ts")))) if chk else
            "Tras activar, el coche tarda unos minutos (y debe estar despierto) en conectarse.",
            ("<ul class=mut>%s</ul>" % err_html) if err_html else "")))

    # app SentryEye: enlace de vinculación con la dirección, el token y, si el certificado es el propio del servidor,
    # su huella (la app la fija y no acepta ningún otro certificado)
    app_host = b.public
    fr = getattr(b, "front", None)
    fp = fr.fingerprint if fr and fr.self_signed and fr.fingerprint else ""
    q = {"url": "https://" + app_host, "token": s.get("app_token")}
    if fp:
        q["fp"] = fp.replace(":", "")
    pair = "sentryeye://pair?" + urllib.parse.urlencode(q)
    parts.append(_step(9, b.hub.count > 0, "Vincular la app SentryEye del móvil",
        "<p class=mut>En tu Android: 1) descarga e instala la app (si tenías otra versión de SentryEye o SentryAlert, "
        "desinstálala antes); 2) vuelve a este panel en el móvil y pulsa «Vincular».</p>"
        "<a class='btn sec' href='/static/SentryEye-1.0.apk' download>Descargar la app SentryEye 1.0</a> "
        "<a class=btn href='%s'>Vincular la app SentryEye</a>"
        "<details><summary class=mut style='margin-top:12px;cursor:pointer'>Datos para hacerlo a mano</summary>"
        "<div class=copyrows><div class=copyrow><span class=mut>Servidor</span><code>https://%s</code>"
        "<button type=button class='sec copybtn' data-copy='https://%s'>Copiar</button></div>"
        "<div class=copyrow><span class=mut>Token</span><code>%s</code>"
        "<button type=button class='sec copybtn' data-copy='%s'>Copiar</button></div>%s</div></details>"
        "<form method=post action=/admin/test style='display:inline-block;margin-right:8px'><button class=sec>Enviar aviso de prueba</button></form>"
        "<form method=post action=/admin/apptoken style='display:inline-block'><button class=sec>Regenerar token</button></form>"
        % (e(pair), e(app_host), e(app_host), e(s.get("app_token") or ""), e(s.get("app_token") or ""),
           ("<div class=copyrow><span class=mut>Certificado</span><code style='word-break:break-all'>%s</code></div>"
            "<p class=mut>Vinculando a mano, la app te enseña la huella del certificado: debe empezar igual.</p>" % e(fp)) if fp else "")))

    parts.append(moviles_html(b))
    parts.append(mail_html(b))
    pd = b.pusher.devices() if getattr(b, "pusher", None) else []
    if pd:
        def st(l):
            if not l:
                return "aún no se ha enviado ningún aviso"
            if l["status"] and l["status"] < 300:
                return "último aviso entregado %s" % _ago(l["ts"])
            return "último aviso NO entregado %s (%s)" % (_ago(l["ts"]), e(l.get("err") or "error %s" % l["status"]))
        parts.append("<section class=card><h2>Avisos en navegadores e iPhone</h2><p class=mut>Dispositivos que han activado los "
                     "avisos (Seguridad → Avisos en este dispositivo). Usa «Enviar aviso de prueba» para comprobarlos.</p>"
                     "<div class=st-grid style='grid-template-columns:1fr;margin-top:10px'>%s</div></section>" % "".join(
                         "<div class='st-row %s'><i>%s</i><div><b>%s</b><span>Avisos por %s · %s</span></div></div>" % (
                             "ok" if d["last"] and 0 < d["last"]["status"] < 300 else "bad" if d["last"] else "",
                             ADM_ICONS["phone"], e(d["kind"]), e(d["svc"]), st(d["last"])) for d in pd))

    if b.last_errors:
        sk = s.get("tele_skip") or []
        parts.append("<section class=card><h2>Errores recientes del coche</h2>%s<ul class=mut>%s</ul></section>" % (
            "<p class=mut>Tu coche no admite: <b>%s</b>. SentryEye ya no se lo pide (se ha reenviado la configuración sola). "
            "No afecta al resto de datos.</p>" % e(", ".join(sk)) if sk else "", "".join(
            "<li>%s · <code>%s</code></li>" % (_ago(x["ts"]), e(json.dumps(x["data"], ensure_ascii=False)[:200]))
            for x in b.last_errors[:5])))
    # mismo marco oscuro que LIVE y el diario
    from .logweb import page
    car = pages.car({})
    # Todo lo que SentryEye ha pedido a Tesla desde que arrancó: para comprobar que no despierta el coche
    calls = list(tesla.API_LOG)
    grp = {}
    for c in calls:
        g = grp.setdefault(c["what"], {"n": 0, "last": 0, "wakes": c["wakes"]})
        g["n"] += 1
        g["last"] = max(g["last"], c["ts"])
    rows = "".join("<tr><td>%s</td><td>%d</td><td>%s</td><td>%s</td></tr>" % (
        e(k), v["n"], _ago(v["last"]), "<b style='color:#f0414b'>Sí</b>" if v["wakes"] else "No")
        for k, v in sorted(grp.items(), key=lambda kv: -kv[1]["last"]))
    woke = sum(1 for c in calls if c["wakes"] and time.time() - c["ts"] < 86400)
    parts.append("<section class=card><h2>Peticiones de SentryEye a Tesla</h2><p class=mut>Desde el último arranque del servidor. "
                 "SentryEye nunca despierta el coche ni le envía órdenes. "
                 "En las últimas 24 h: <b>%s</b>.</p>%s</section>" % (
                     "%d petición(es) que despiertan el coche" % woke if woke else "ninguna petición que despierte el coche",
                     "<div class=tw><table><tr><th>Petición</th><th>Veces</th><th>Última</th><th>¿Despierta?</th></tr>%s</table></div>" % rows
                     if rows else "<p class=mut>Todavía ninguna.</p>"))
    return page("Servidor", "admin", "<div class=adm>%s</div>" % "".join(parts), pages.car_name(car), True, False,
                None, "", "Conexión con Tesla, telemetría y app · SentryEye %s" % VERSION, pages.head(car), user)
