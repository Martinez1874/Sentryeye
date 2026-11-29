"""Páginas del diario (Resumen, Viajes, Cargas, Batería, Estadísticas, Reposo, Lugares, Estados,
Actualizaciones y Ajustes del diario). HTML generado en el servidor + static/te.js para gráficas y mapas."""
import os
import html
import logging
import json
import time
import urllib.parse

from . import stats
from .app import VERSION as APP_VERSION


def _asset_version():
    """Versión de los archivos de /static para la caché del navegador: cambia si cambia cualquier archivo, aunque la
    versión del servidor siga siendo la misma."""
    import hashlib
    h = hashlib.sha1()
    d = os.path.join(os.path.dirname(__file__), "static")
    for n in sorted(os.listdir(d)):
        if n.endswith((".js", ".css")):
            with open(os.path.join(d, n), "rb") as f:
                h.update(f.read())
    return "%s-%s" % (APP_VERSION, h.hexdigest()[:8])


VERSION = _asset_version()   # solo para «?v=» de los archivos estáticos

# Justo después del menú de la izquierda: lo deja donde estaba ANTES de pintar la página (sin salto visible)
SIDE_KEEP = ('<script>(function(){var s=document.querySelector(".t-side");if(!s)return;function go(){var v;try{v=JSON.parse(sessionStorage.getItem("ce_side")||"null")}catch(e){}if(!v||Date.now()-v.t>1800000)return;var a=null,L=s.querySelectorAll("a[href]");var hh=v.h||"",k=hh.indexOf("#"),alt=k>=0?hh.slice(k):"#\0";for(var i=0;i<L.length;i++){var g=L[i].getAttribute("href");if(g===hh||g===alt){a=L[i];break}}if(a){var r=s.getBoundingClientRect(),q=a.getBoundingClientRect();s.scrollTop=s.scrollTop+(q.top-r.top)-v.o}else s.scrollTop=v.y}window.__ceSide=go;go()})()</script>')

e = html.escape
log = logging.getLogger("web")

TABS = [("", "Resumen", "grid"), ("places", "Mapa y lugares", "pin"), ("drives", "Viajes", "route"),
        ("charges", "Cargas", "bolt"), ("battery", "Batería", "battery"), ("stats", "Estadísticas", "chart"),
        ("vampire", "Reposo", "moon"), ("states", "Estados", "clock"), ("updates", "Software", "chip")]

ICONS = {
    "grid": '<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
    "pin": '<path d="M12 21s-7-6.2-7-11.5A7 7 0 0 1 19 9.5C19 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>',
    "route": '<circle cx="6" cy="19" r="2.5"/><circle cx="18" cy="5" r="2.5"/><path d="M8.5 19H15a3.5 3.5 0 0 0 0-7H9a3.5 3.5 0 0 1 0-7h6.5"/>',
    "bolt": '<path d="M13 2 4 14h7l-1 8 9-12h-7l1-8z"/>',
    "battery": '<rect x="2" y="7" width="17" height="10" rx="2.5"/><path d="M22 11v2"/><path d="M6 10v4M9.5 10v4"/>',
    "chart": '<path d="M3 3v18h18"/><path d="m7 15 4-5 3 3 5-7"/>',
    "moon": '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "chip": '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
    "gear": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    "shield": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
    "car": '<path d="M3.5 15.5v-2.2c0-.9.6-1.6 1.4-1.8l2.6-.6 2.2-2.6c.4-.5 1-.8 1.6-.8h3.4c.7 0 1.3.3 1.7.9l1.8 2.4 1.6.4c.9.2 1.5 1 1.5 1.9v2.4"/><path d="M3.5 15.5h1.6M9.2 15.5h5.6M18.9 15.5h1.6"/><circle cx="7.1" cy="15.6" r="2"/><circle cx="16.9" cy="15.6" r="2"/><path d="M7.5 10.9h9.6"/>',
    "gauge": '<path d="M12 14l4-4"/><path d="M3.3 17a9 9 0 1 1 17.4 0"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/>',
    "leaf": '<path d="M11 20A7 7 0 0 1 9.8 6.1C15.5 5 17 4.5 19 2c1 2 2 4.2 2 8 0 5.5-4.8 10-10 10z"/><path d="M2 21c0-3 1.9-5.4 5-6"/>',
    "euro": '<path d="M17 6.5A7 7 0 1 0 17 17.5"/><path d="M4 10h9M4 14h9"/>',
    "flame": '<path d="M12 22c4 0 7-2.7 7-7 0-4.5-4-7-4-11-3 2-4 4.5-4 7-1.5-1-2-2.5-2-4-2.5 2-4 5-4 8 0 4.3 3 7 7 7z"/>',
    "pulse": '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
    "list": '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
    "user": '<circle cx="12" cy="8" r="3.8"/><path d="M4.5 20.5c.7-4 3.7-6.2 7.5-6.2s6.8 2.2 7.5 6.2"/>',
    "trash": '<path d="M4 6.5h16M9.5 6.5V4.8c0-.6.5-1 1-1h3c.6 0 1 .4 1 1v1.7M6.2 6.5l.9 12.6c.1 1 .9 1.8 1.9 1.8h6c1 0 1.8-.8 1.9-1.8l.9-12.6"/>',
    "users": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.6-3.6 3.2-5.6 6.5-5.6s5.9 2 6.5 5.6"/><path d="M16 4.8a3.3 3.3 0 0 1 0 6.4M18 14.6c2 .7 3.2 2.5 3.6 5.4"/>',
    # llave inglesa (ajustable): cabeza con boca abierta y tornillo, mango en diagonal
    "wrench": '<g transform="translate(12 12) scale(1.12) rotate(45) translate(-12 -12)"><path d="M10.2 11.2 7.9 8.9V4.4L9.9 2.4h1.4V6.2h1.4V4.1h2.4v4.8l-2.3 2.3"/>'
              '<path d="M10.2 11.2v8.4a1.8 1.8 0 0 0 3.6 0v-8.4"/><path d="M10 8.7h3.9"/></g>',
    "search": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m20.5 20.5-5.4-5.4"/>',
    "access": '<path d="M12 3l7 3v5.5c0 4.4-3 8-7 9.5-4-1.5-7-5.1-7-9.5V6z"/><circle cx="12" cy="10.5" r="2.2"/><path d="M12 12.7V16"/>',
    "server": '<rect x="3.5" y="4" width="17" height="7" rx="1.6"/><rect x="3.5" y="13" width="17" height="7" rx="1.6"/><path d="M7 7.5h.01M7 16.5h.01"/>',
}


WRENCH_IMG = ('<span style="display:block;width:100%;height:100%;background:currentColor;'
              '-webkit-mask:url(/static/ic-wrench.png?v=1) center/contain no-repeat;'
              'mask:url(/static/ic-wrench.png?v=1) center/contain no-repeat" aria-hidden="true"></span>')


def icon(name, size=None):
    st = ' style="width:%dpx;height:%dpx"' % (size, size) if size else ""
    return ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
            'stroke-linejoin="round"%s>%s</svg>' % (st, ICONS.get(name, "")))


EYE_LOGO = '<img src="/static/icon.png" width="46" height="46" alt="SentryEye" style="display:block">'

MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
WEEKDAYS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
MONTHS_L = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


# ---------------- formato ----------------

def num(v, d=0):
    if v is None:
        return "—"
    s = "{:,.{}f}".format(v, d)
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def dt(ts, with_year=False):
    if not ts:
        return "—"
    t = time.localtime(ts)
    s = "%d %s" % (t.tm_mday, MONTHS[t.tm_mon - 1])
    if with_year or t.tm_year != time.localtime().tm_year:
        s += " %d" % t.tm_year
    return s + " · %02d:%02d" % (t.tm_hour, t.tm_min)


def day(ts):
    t = time.localtime(ts)
    return "%d %s %d" % (t.tm_mday, MONTHS[t.tm_mon - 1], t.tm_year)


def dur(minutes):
    if minutes is None:
        return "—"
    m = int(round(minutes))
    if m < 60:
        return "%d min" % m
    h, r = divmod(m, 60)
    if h < 48:
        return "%d h %02d min" % (h, r)
    return "%d d %d h" % divmod(h, 24)


def month_name(m):
    y, mm = m.split("-")
    return "%s %s" % (MONTHS[int(mm) - 1].capitalize(), y)


def euro(v):
    return "—" if v is None else num(v, 2) + " €"


def cfg(kind, data, cls="", height=None):
    if height:
        data = dict(data, height=height)
    return '<div class="%s" data-te="%s" data-cfg="%s"></div>' % (
        cls, kind, e(json.dumps(data, separators=(",", ":")), quote=True))


def stat(label, value, unit="", sub="", cls="c3"):
    return ('<div class="p stat %s"><div class="l">%s</div><div class="v">%s<small>%s</small></div>%s</div>'
            % (cls, e(label), value, e(unit), '<div class="s">%s</div>' % sub if sub else ""))


def panel(title, body, cls=""):
    return '<section class="p %s">%s%s</section>' % (cls, "<h2>%s</h2>" % e(title) if title else "", body)


def table(headers, rows, links=None):
    th = "".join('<th class="%s">%s</th>' % ("n" if h.startswith("#") else "", e(h.lstrip("#"))) for h in headers)
    trs = []
    for i, r in enumerate(rows):
        attrs = ' class="lnk" onclick="location.href=\'%s\'"' % links[i] if links else ""
        tds = "".join('<td class="%s" data-l="%s"><div class="tc">%s</div></td>' % ("n" if headers[j].startswith("#") else "",
                                                             e(headers[j].lstrip("#"), quote=True), c) for j, c in enumerate(r))
        trs.append("<tr%s>%s</tr>" % (attrs, tds))
    if not rows:
        return '<div class="empty">Todavía no hay datos.</div>'
    return '<div class="tw"><table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (th, "".join(trs))


CHEV = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
        'stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>')
CHEVL = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
         'stroke-linejoin="round"><path d="M15 4.5 7.5 12l7.5 7.5"/></svg>')


def diary_group(tab=None):
    """«Diario» plegable con sus secciones (igual en LIVE, el diario y el panel)."""
    on = tab is not None and tab in [k for k, _, _ in TABS]
    subs = "".join('<a href="/log%s" class="t-sr%s">%s%s</a>' % ("/" + k if k else "", " on" if on and k == tab else "",
                                                                icon(ic), e(label)) for k, label, ic in TABS)
    return ('<a href="/log" class="t-row" data-grp><i>%s</i><div><b>Diario</b><span>Viajes, cargas y estadísticas</span></div>'
            '<em class="t-chev">%s</em></a>\n      <div class="t-grp">%s</div>' % (icon("chart"), CHEV, subs))


def pair_badge(n):
    """Globo rojo con el número de móviles que piden conectarse (en Servidor)."""
    return '<em class="ce-badge" title="Móviles que piden conectarse">%d</em>' % n if n else ""


def blocked_badge(n):
    """Globo rojo con el número de IP bloqueadas (en Accesos)."""
    return '<em class="ce-badge" title="IP bloqueadas">%d</em>' % n if n else ""


def admin_rows(admin, tab=None, png=False, maint=None, pairs=0, blocked=0, access=True):
    """Debajo de «Diario»: Usuarios (administrador), Consultar (todos), Ajustes y Servidor (administrador)."""
    def row(href, ic, title, sub, on, live_ic=None):
        if ic == "wrench":   # la llave inglesa del usuario (imagen), toma el color del tema
            i = '<i class="tm" style="--m:url(/static/ic-wrench.png?v=1)" aria-hidden="true"></i>'
        else:
            i = '<i data-ic="%s"></i>' % live_ic if live_ic and not png else "<i>%s</i>" % icon(ic)
        return '<a href="%s" class="t-row%s">%s<div><b>%s</b><span>%s</span></div></a>' % (href, " on" if on else "", i, title, sub)
    out = []
    if admin:
        out.append(row("/log/users", "users", "Usuarios", "Administradores y usuarios", tab == "users"))
    out.append(row("/log/query", "search", "Consultar", "Trayectos por días, meses o años", tab == "query"))
    out.append(row("/log/maint", "wrench", "Mantenimiento", maint or "Cambios de aceite, revisiones y caducidades",
                   tab == "maint").replace('<span>', '<span class="dot">' if maint and "revise" in maint else '<span>', 1))
    if admin:
        out.append(row("/log/settings", "gear", "Ajustes", "Alertas, mapa y precios", tab == "settings", "gear"))
        r = row("/admin", "server", "Servidor", ("%d %s conectarse" % (pairs, "móvil pide" if pairs == 1 else "móviles piden"))
                if pairs else "Conexión con Tesla y telemetría", tab == "admin", "server")
        out.append(r.replace("</i>", pair_badge(pairs) + "</i>", 1).replace("<span>", '<span class="dot">', 1) if pairs else r)
    return "".join(out)


LOGOUT_IC = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
             'stroke-linejoin="round"><path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3"/><path d="M10 16l-4-4 4-4"/><path d="M6 12h10"/></svg>')


def account_html(user):
    """Pie del menú: usuario con el que has entrado y botón Salir (o «Entrar con tu usuario» si aún no has entrado)."""
    if not user:
        # dentro de la app de Android (entra con su token, sin usuario): acceso para configurar el servidor
        return ('<div class="t-acct" data-user=""><a class="t-in" href="/login">Entrar con tu usuario</a>'
                '<small>para ver Ajustes, Servidor y Usuarios</small></div>')
    return ('<div class="t-acct" data-user="%s"><div class="t-who"><b>%s</b><small>%s</small></div>'
            '<a class="t-out" href="/logout" title="Salir">%s<span>Salir</span></a>'
            '<a class="t-pw" href="/password">Cambiar contraseña</a></div>'
            % (e(user["name"]), e(user["name"]), "Administrador" if user["role"] == "admin" else "Usuario", LOGOUT_IC))


LIVE_ROWS = [("simple", "carside", "Pantalla"), ("ubicacion", "navarrow", "Ubicación"),
             ("carga", "bolt", "Carga"), ("seguridad", "shield", "Seguridad"), ("camaras", None, "Cámaras")]
SIMPLE_SVG = ('<svg viewBox="0 0 24 24" aria-hidden="true"><rect fill="none" stroke="currentColor" stroke-width="1.9" x="3.5" y="4.5" width="17" '
              'height="15" rx="2.5"/><path fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" d="M7.5 9h9M7.5 12.5h5.5M7.5 16h7"/></svg>')
CAMERA_SVG = ('<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" fill-rule="evenodd" d="M8.6 5.5 9.8 3.8h4.4l1.2 1.7H19a2.5 2.5 0 0 1 2.5 2.5v9a2.5 2.5 0 0 1-2.5 2.5H5A2.5 2.5 0 0 1 2.5 17V8A2.5 2.5 0 0 1 5 5.5zM12 8.3a4.2 4.2 0 1 0 0 8.4 4.2 4.2 0 0 0 0-8.4z"/>'
              '<circle fill="currentColor" cx="12" cy="12.5" r="2.3"/><circle fill="currentColor" cx="18.2" cy="8.4" r="0.9"/></svg>')


def side_html(tab, admin, head, user=None):
    """Columna izquierda de LIVE para las páginas del diario, ajustes y panel del servidor."""
    soc = head.get("soc")
    cls = "chg" if head.get("charging") else "low" if soc is not None and soc < 20 else ""
    fill = ' style="width:calc(%s%% - 4px)"%s' % (max(0, min(100, soc or 0)), ' class="%s"' % cls if cls else "")
    rows = "".join('<a href="%s" class="t-row">%s<div><b>%s</b><span%s>%s</span></div></a>' % (
        "/log/simple" if v == "simple" else "/log/screen#" + v,
        ('<i class="tm" style="--m:url(/static/ic-%s.png?v=1)"></i>' % png) if png else "<i>%s</i>" % CAMERA_SVG, e(label),
        "",
        e(head.get("m_" + v) or ("Grabaciones de la dashcam y el Centinela" if v == "camaras" else "\u00a0"))) for v, png, label in LIVE_ROWS)
    return (('<aside class="t-side"><header class="t-head"><h1>%s</h1>'
            '<div class="t-bat"><span class="t-batic" aria-hidden="true"><i%s></i></span><b>%s</b><span>km</span><em>%s</em></div>'
            '<div class="t-state">%s</div></header><nav class="t-menu" aria-label="Secciones">%s%s%s</nav>'
            '<footer class="t-info"><div class="t-model">%s</div><div class="t-trim">%s</div>'
            '<p>%s<br>VIN: %s<br>Software: %s</p>%s</footer></aside>' % (
                e(head.get("name") or "Mi Tesla"), fill, num(head.get("range"), 0), "" if soc is None else "· %s %%" % num(soc, 0),
                e(head.get("state") or "\u00a0"), rows, diary_group(tab), admin_rows(admin, tab, True, head.get("m_maint"), head.get("pairs") or 0, head.get("blocked") or 0,
                           not head.get("demo")),
                e((head.get("model") or "Model S").upper()), e(head.get("trim") or "\u00a0"),
                e(head.get("odo") or "—"), e(head.get("vin") or "—"), e(head.get("version") or "—"), account_html(user))) + SIDE_KEEP)


def nav_html(tab, admin):
    def item(href, label, ic, on, extra=""):
        return ('<a class="nv%s%s" href="%s" aria-label="%s" title="%s">%s<span class="tip">%s</span></a>'
                % (" on" if on else "", extra, href, e(label), e(label), icon(ic), e(label)))
    nav = ['<a class="logo" href="/log/screen" aria-label="Inicio">%s</a>' % EYE_LOGO, '<div class="nvs">']
    for i, (k, label, ic) in enumerate(TABS):
        nav.append(item("/log" + ("/" + k if k else ""), label, ic, k == tab))
        if i == 0:
            nav.append(item("/log/screen", "LIVE · coche en directo", "car", tab == "screen", " live"))
    nav.append('</div><div class="nvs bot">')
    if admin:
        nav.append(item("/log/settings", "Ajustes del diario", "gear", tab == "settings"))
        nav.append(item("/admin", "Panel del servidor", "shield", False))
    nav.append("</div>")
    return "".join(nav)


def page(title, tab, body, car_name, admin, app_mode, flash=None, tools="", sub="", head=None, user=None, mk=""):
    """Diario, ajustes y panel del servidor: mismo marco oscuro que LIVE (menú a la izquierda)."""
    fl = '<div class="flash %s">%s</div>' % (flash[0], e(flash[1])) if flash else ""
    head = head or {"name": car_name}
    return ("<!doctype html><html lang=es><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1,viewport-fit=cover'>"
            "<meta name=theme-color content='#161718'><title>%s · SentryEye</title>"
            "<link rel=manifest href='/manifest.webmanifest'><meta name=apple-mobile-web-app-capable content=yes>"
            "<meta name=mobile-web-app-capable content=yes><meta name=apple-mobile-web-app-status-bar-style content=black-translucent>"
            "<link rel=icon href='/static/icon.png'><link rel=apple-touch-icon href='/static/icon180.png'>"
            "<link rel=preload href='/static/poppins-light.woff' as=font type='font/woff' crossorigin><link rel=preload href='/static/poppins-regular.woff' as=font type='font/woff' crossorigin><link rel=preload href='/static/poppins-medium.woff' as=font type='font/woff' crossorigin><link rel=preload href='/static/poppins-bold.woff' as=font type='font/woff' crossorigin><link rel=stylesheet href='/static/te.css?v=%s'><link rel=stylesheet href='/static/screen.css?v=%s'>"
            "<script src='/static/te.js?v=%s' defer></script></head><body class='tsl tdoc'%s><div class='t-app'>%s"
            "<main class='t-doc'><header class=head><button class='t-mb' id='mb' type='button' aria-label='Menú'>%s</button>"
            "<div><h1>%s</h1><div class=sub>%s</div></div><span class=grow></span>%s</header><div class=wrap>%s%s</div></main>"
            "</div></body></html>" % (
                e(title), VERSION, VERSION, VERSION, " data-mk='%s'" % e(mk, quote=True) if mk else "",
                side_html(tab, admin, head, user), CHEVL, e(title),
                e(sub or car_name or "Mi Tesla"), tools, fl, body))


# Icono de Supercharger: una «T» estilizada con un rayo (dibujo propio, no es el logotipo oficial de Tesla)
SC_ICON = ('<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3.5 5.2c5.6-2 11.4-2 17 0l-.6 1.6c-1.7-.5-3.4-.8-5.2-.9'
           'L12 20.5 9.3 5.9c-1.8.1-3.5.4-5.2.9z" fill="currentColor"/><path d="M17.6 11.2l-3.4 5h2.3l-.8 4.3 3.6-5.2h-2.3l.6-4.1z" '
           'fill="currentColor" stroke="#4e1a1d" stroke-width=".8" stroke-linejoin="round"/></svg>')
BOLT_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M13 2 4 14h7l-1 8 9-12h-7l1-8z" fill="currentColor"/></svg>'
PLUG_ICON = ('<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8.5 3h1.6v4h3.8V3h1.6v4H17v4.2a5 5 0 0 1-4.2 4.9V21h-1.6v-4.9'
             'A5 5 0 0 1 7 11.2V7h1.5z" fill="currentColor"/></svg>')


def ctype(kind, label=None):
    """Etiqueta del tipo de carga: cuadro oscuro con el color de su categoría."""
    ic = SC_ICON if kind == "sc" else PLUG_ICON if kind in ("ac", "other") else BOLT_ICON
    return '<span class="ctype k-%s"><i>%s</i>%s</span>' % (kind, ic, e(label or stats.CHARGE_KINDS[kind][0]))


def charge_marker(lat, lon, kind, title):
    """Supercharger/Tesla: rayo rojo; el resto, un punto del color de su categoría."""
    m = {"lat": lat, "lon": lon, "kind": "ch-" + kind, "title": title}
    if kind == "sc":
        m["bolt"] = True
    else:
        m["color"] = stats.CHARGE_KINDS[kind][1]
    return m


def charge_legend(kinds):
    return '<div class="legend-row">%s</div>' % "".join(ctype(k) for k in stats.CHARGE_KINDS if k in kinds)


FLOPPY = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
          '<path d="M5 3.5h11.2L20.5 7.8V19a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 19V5A1.5 1.5 0 0 1 5 3.5z"/>'
          '<path d="M7.5 3.5v5h8v-5M7 20.5v-6.5h10v6.5"/></svg>')
MAP_LAYERS = (("gm", "Google Maps"), ("gs", "Google Satélite"), ("apple", "Mapas de Apple"))


def map_selector(map_id, key, current):
    opts = "".join('<option value="%s"%s>%s</option>' % (k, " selected" if k == current else "", lab) for k, lab in MAP_LAYERS)
    return ('<div class="te-mapsel" data-map="%s" data-key="%s"><select aria-label="Tipo de mapa">%s</select>'
            '<button type="button" title="Guardar este mapa como predeterminado" aria-label="Guardar mapa">%s</button></div>'
            % (map_id, key, opts, FLOPPY))


def datetime_es(iso):
    try:
        y, m, d = (int(x) for x in iso.split("-"))
        return "%d %s %d" % (d, MONTHS[m - 1], y)
    except (ValueError, AttributeError):
        return iso or "—"


def seg(base, current, options, extra=None):
    q = dict(extra or {})
    links = []
    for k, label in options:
        q["r"] = k
        links.append('<a href="%s?%s" class="%s">%s</a>' % (base, urllib.parse.urlencode(q), "on" if k == current else "", e(label)))
    return '<nav class="seg" aria-label="Periodo">%s</nav>' % "".join(links)


def delta_html(d, good_up=True):
    if d is None:
        return '<span class="delta nt"><span class="bx">–</span>sin datos previos</span>'
    up = d >= 0
    good = up == good_up
    arrow = "↗" if up else "↘"
    return '<span class="delta %s"><span class="bx">%s</span>%s %%</span>' % ("up" if good else "dn", arrow, num(abs(d), 1))


class LogPages:
    def __init__(self, bridge):
        self.b = bridge
        self.lb = bridge.logbook

    def car(self, q):
        cid = q.get("car", [None])[0]
        if cid and cid.isdigit():
            return int(cid)
        return stats.default_car(self.lb, self.b.settings.get("vin"))

    def car_name(self, car):
        r = self.lb.one("SELECT name FROM cars WHERE id=?", (car,)) if car else None
        return (r or {}).get("name") or self.b.settings.get("vehicle_name") or "Mi Tesla"

    def car_model(self, car):
        r = self.lb.one("SELECT * FROM cars WHERE id=?", (car,)) if car else None
        if not r:
            return "", ""
        model = {"S": "Model S", "X": "Model X", "3": "Model 3", "Y": "Model Y", "MODELS": "Model S", "MODELX": "Model X",
                 "MODEL3": "Model 3", "MODELY": "Model Y"}.get((r.get("model") or "").upper().replace(" ", ""), r.get("model") or "")
        return model, r.get("trim") or ""

    def car_sub(self, car):
        r = self.lb.one("SELECT name FROM cars WHERE id=?", (car,)) if car else None
        if not r:
            return ""
        model, trim = self.car_model(car)
        return " · ".join(x for x in (r.get("name"), model, trim) if x)

    def render(self, path, q, admin, app_mode, flash=None, user=None):
        self.user = user
        parts = [p for p in path.split("/") if p][1:]
        tab = parts[0] if parts else ""
        car = self.car(q)
        if car is None and tab not in ("settings", "screen", "simple", "users", "maint"):
            body = panel("", '<div class="empty">Aún no hay datos del coche. Llegarán en cuanto conduzcas o cargues, '
                             'o importa tu histórico anterior en Ajustes.</div>')
            return page("Resumen", tab, body, None, admin, app_mode, flash, head=self.head(None), user=self.user)
        if tab == "screen":
            return self.screen(car, admin, self.user)
        if tab == "simple":
            return self.simple_page()
        fn = {
            "": self.overview, "drives": self.drives, "drive": self.drive, "charges": self.charges,
            "charge": self.charge, "battery": self.battery, "stats": self.stats, "vampire": self.vampire,
            "places": self.places, "states": self.states, "updates": self.updates, "settings": self.settings,
            "users": self.users_page, "query": self.query, "maint": self.maint_page,
        }.get(tab)
        if fn is None:
            return None
        res = fn(car, parts[1:], q)
        title, body, active = res[:3]
        tools = res[3] if len(res) > 3 else ""
        return page(title, active, body, self.car_name(car), admin, app_mode, flash, tools, self.car_sub(car), self.head(car),
                    self.user, self.b.settings.get("mapkit_token") or "")

    def head(self, car):
        """Cabecera y resumen del menú lateral (lo mismo que muestra LIVE, sin JavaScript)."""
        try:
            d = self.live(car)
        except Exception:  # el menú no debe impedir ver la página
            d = {}
        soc = d.get("soc")
        # mismos textos que LIVE (screen.js · render)
        if d.get("driving"):
            state = "Conduciendo · %s km/h" % num(d.get("speed") or 0, 0)
        elif d.get("charging"):
            state = "Cargando"
        else:
            state = "Despierto" if d.get("tele_silent") else "Durmiendo" if d.get("online") is False else "Estacionado"
        doors, wins, opened = d.get("doors") or {}, d.get("windows") or {}, []
        if any(doors.get(k) for k in ("DriverFront", "PassengerFront", "DriverRear", "PassengerRear")):
            opened.append("puerta")
        if doors.get("TrunkFront"):
            opened.append("maletero delantero")
        if doors.get("TrunkRear"):
            opened.append("maletero")
        if any(v in ("open", "partial") for v in wins.values()):
            opened.append("ventanillas")
        locked = d.get("locked")
        cl = d.get("climate") or {}
        rng, lim, c = d.get("range"), d.get("limit"), d.get("charge")
        if d.get("charging") and c:
            m_chg = "Cargando · %s kW" % num(c.get("power"), 1 if (c.get("power") or 0) < 20 else 0)
        else:
            m_chg = (("%s km" % num(rng, 0)) if rng is not None else "") + \
                ((" · " if rng is not None else "") + "límite %s %%" % num(lim, 0) if lim is not None else "")
        odo = d.get("odometer")
        return {
            "name": d.get("name") or self.car_name(car), "soc": soc, "range": rng, "charging": d.get("charging"),
            "state": state, "model": d.get("model"), "trim": d.get("trim"), "vin": d.get("vin"), "version": d.get("version"),
            "odo": ("%s km" % num(odo, 0)) if odo is not None else "—",
            "m_simple": "Ruta, carga y estado",
            "m_clima": ("Interior %s°C" % num(d["inside"], 0) if d.get("inside") is not None else "Interior —") +
                       (" · encendida" if cl.get("hvac") else ""),
            "m_ubicacion": d.get("place") or ("%s, %s" % (num(d["lat"], 5), num(d["lon"], 5)) if d.get("lat") is not None else "—"),
            "m_carga": m_chg,
            "m_seguridad": "Avisos · Centinela " + (d.get("sentry_label") or "—").lower(),
            "sentry_on": d.get("sentry") in ("armed", "aware", "panic", "quiet"),
            "m_maint": self.maint_sub(),
            "pairs": self.pairs(), "blocked": self.blocked(), "demo": getattr(self.b, "is_demo", False),
        }

    def pairs(self):
        try:
            return self.b.devices.count()
        except Exception:
            return 0

    def blocked(self):
        try:
            return self.b.access.count_blocked()
        except Exception:
            return 0

    def maint_sub(self):
        try:
            n = len(self.b.service.pending())
        except Exception:
            return None
        return ("%d %s · revise avisos" % (n, "aviso" if n == 1 else "avisos")) if n else None

    # ---- Pantalla en directo (estilo pantalla del coche) ----
    def live(self, car):
        vin_row = self.lb.one("SELECT vin, name FROM cars WHERE id=?", (car,)) if car else None
        vin = (vin_row or {}).get("vin") or self.b.settings.get("vin")
        c = self.b.recorder.live(vin) if vin else {}
        st = self.b.public_state()
        v = st.get("vehicle") or {}
        trail = []
        did = self.b.recorder.ctx.get(vin, {}).get("drive") if vin else None
        if did:
            pts = self.lb.q("SELECT lat, lon FROM positions WHERE drive_id=? AND lat IS NOT NULL ORDER BY ts", (did,))
            step = max(1, len(pts) // 400)
            trail = [[p["lat"], p["lon"]] for p in pts[::step]]
            if pts:
                trail.append([pts[-1]["lat"], pts[-1]["lon"]])
        evs = self.b.events.list(limit=1)
        alert = None
        if evs and time.time() - evs[-1]["ts"] < 600 and evs[-1]["category"] in ("amenaza", "centinela"):
            a = evs[-1]
            alert = {"title": a["title"], "zone": a["zone"], "ts": a["ts"], "severity": a["severity"]}
        if alert is None:
            try:
                pend = self.b.service.pending(c.get("odometer"))
            except Exception:
                pend = []
            if pend:
                it, stt = pend[0]
                alert = {"title": "Mantenimiento: revise avisos", "zone": "%s: %s" % (it["name"], ", ".join(stt["reasons"])),
                         "ts": it.get("notified_at") or it.get("created") or 0, "severity": 1, "link": "/log/maint"}
        charge = None
        if c.get("charging"):
            dc = (c.get("dc_power") or 0) > 0
            charge = {"power": c.get("dc_power") if dc else c.get("ac_power"), "dc": dc,
                      "energy": c.get("dc_energy") if dc else c.get("ac_energy"), "limit": c.get("limit"),
                      "ttf_h": c.get("ttf_h"), "voltage": c.get("voltage"), "amps": c.get("amps")}
        if c.get("lat") is None:
            # sin telemetría reciente: última ubicación guardada (el mapa de LIVE y los cargadores parten de ahí)
            loc = self.last_location()
            if loc:
                c = dict(c, lat=loc[0], lon=loc[1])
        online, silent = v.get("online"), False
        last = st.get("last_message_at")
        if not last or time.time() - last > 600:
            # la telemetría está callada: se pregunta a Tesla si el coche está despierto (no lo despierta)
            api = self.b.api_state(vin) if hasattr(self.b, "api_state") else None
            if api == "online":
                online, silent = True, True
            elif api in ("asleep", "offline"):
                online = False
        return {
            "tele_silent": silent,
            "now": time.time(), "name": st.get("vehicle_name") or (vin_row or {}).get("name") or "Mi Tesla",
            "soc": c.get("soc") if c.get("soc") is not None else v.get("battery"),
            "range": self.range_km(c), "range_kind": "típica" if self.typical() and c.get("ideal_km") is not None else "nominal",
            "speed": c.get("speed") if c.get("driving") else 0,
            "gear": c.get("gear") or v.get("gear"), "odometer": c.get("odometer"), "power": c.get("power") if c.get("driving") else None,
            "lat": c.get("lat"), "lon": c.get("lon"), "heading": c.get("heading"),
            "driving": c.get("driving"), "charging": c.get("charging"), "charge": charge,
            "inside": c.get("inside_temp"), "outside": c.get("outside_temp"),
            "tpms": [c.get("tpms_fl"), c.get("tpms_fr"), c.get("tpms_rl"), c.get("tpms_rr")],
            "locked": v.get("locked"), "doors": v.get("doors") or {}, "windows": v.get("windows") or {},
            "sentry": v.get("sentry"), "sentry_label": v.get("sentry_label"), "online": online,
            "hazards": v.get("hazards"), "seat": v.get("driver_seat"), "charge_door": v.get("charge_door_open"),
            "version": c.get("version") or v.get("version"), "last": st.get("last_message_at"),
            "rhd": bool(self.b.settings.get("rhd")), "trail": trail, "alert": alert,
            "climate": {"hvac": c.get("hvac"), "temp_set": c.get("temp_set"), "seat_l": c.get("seat_l"), "seat_r": c.get("seat_r"),
                        "seat_rl": c.get("seat_rl"), "seat_rr": c.get("seat_rr"), "wheel": c.get("wheel_heat"),
                        "keeper": c.get("keeper"), "defrost": c.get("defrost")},
            "limit": c.get("limit"), "amps": c.get("amps"), "amps_max": c.get("amps_max"),
            "sub": " · ".join(x for x in (self.car_sub(car).split(" · ")[1:] + (["software " + str(c.get("version") or v.get("version"))]
                                                                              if (c.get("version") or v.get("version")) else [])) if x),
            "slow": self._slow(car), "admin_pin": self.b.commander.has_pin(),
            "model": self.car_model(car)[0] or "Model S", "trim": self.car_model(car)[1],
            "vin": vin, "place": self.b.geocoder.place(c.get("lat"), c.get("lon")) if c.get("lat") is not None else None,
            "bio": c.get("bio"), "sunroof": c.get("sunroof"), "overheat": c.get("overheat"),
        }

    def app_summary(self, car):
        """Resumen del coche con el formato de la app SentryAlert (/api/v1/summary)."""
        d = self.live(car)
        vin = d.get("vin")
        c = self.b.recorder.live(vin) if vin else {}
        cs = {"charging": "Charging", "starting": "Starting", "complete": "Complete", "stopped": "Stopped",
              "disconnected": "Disconnected", "nopower": "NoPower"}.get(str(c.get("charge_state") or "").lower())
        doors, wins = d.get("doors") or {}, d.get("windows") or {}

        def anyof(dct, keys):
            vals = [dct.get(k) for k in keys if dct.get(k) is not None]
            return any(vals) if vals else None
        state = ("driving" if d.get("driving") else "charging" if d.get("charging") else
                 "online" if d.get("online") or d.get("tele_silent") else "asleep" if d.get("online") is False else "unknown")
        ttf = (d.get("charge") or {}).get("ttf_h")
        sentry = d.get("sentry")
        return {
            "vin": vin or "", "name": d.get("name") or "Tesla", "model": d.get("model") or "Tesla",
            "state": state, "live": bool(d.get("last")) and time.time() - d["last"] < 600,
            "data_timestamp": int(d["last"] * 1000) if d.get("last") else None,
            "battery_level": None if d.get("soc") is None else round(d["soc"]),
            "range_km": None if d.get("range") is None else round(d["range"]),
            "charging_state": cs or ("Charging" if d.get("charging") else None),
            "charge_limit": d.get("limit"), "minutes_to_full": None if ttf is None else round(ttf * 60),
            "locked": d.get("locked"),
            "doors_open": anyof(doors, ("DriverFront", "PassengerFront", "DriverRear", "PassengerRear")),
            "trunk_open": doors.get("TrunkRear"), "frunk_open": doors.get("TrunkFront"),
            "windows_open": anyof(wins, tuple(wins.keys())),
            "sentry_mode": None if sentry in (None, "unknown") else sentry not in ("off",),
            "inside_temp": d.get("inside"), "outside_temp": d.get("outside"),
            "climate_on": None if (d.get("climate") or {}).get("hvac") is None else
                          str(d["climate"]["hvac"]).lower() not in ("off", "", "0", "false"),
            "shift_state": d.get("gear"), "latitude": d.get("lat"), "longitude": d.get("lon"),
            "place": d.get("place"),
            # SentryEye 1.0.0: datos extra para la app
            "range_mode": "typical" if self.typical() else "rated", "range_kind": d.get("range_kind"),
            "tpms_bar": [None if x is None else round(x, 2) for x in (d.get("tpms") or [None] * 4)],
            "charge_power_kw": (d.get("charge") or {}).get("power"), "charge_amps": d.get("amps"),
            "temp_set": (d.get("climate") or {}).get("temp_set"),
            "sentry_label": d.get("sentry_label"), "odometer_km": None if d.get("odometer") is None else round(d["odometer"]),
            "speed_kmh": d.get("speed"), "version": d.get("version"), "trim": d.get("trim"),
            "telemetry": "deleted" if (self.b.settings.get("tele_state") == "deleted" or self.b.settings.get("tele_off")
                                       or not self.b.settings.get("telemetry_exp")) else "active",
        }

    def typical(self):
        return (self.b.settings.get("range_mode") or "typical") == "typical"

    def range_km(self, c):
        """Autonomía como la muestra el coche: «típica» (IdealBatteryRange) o «nominal» (RatedRange)."""
        if self.typical() and c.get("ideal_km") is not None:
            return c.get("ideal_km")
        return c.get("rated_km")

    def _slow(self, car):
        """Datos que cambian poco (media de consumo, capacidad): se recalculan cada 5 minutos."""
        now = time.time()
        cache = getattr(self, "_slow_cache", {})
        if car in cache and now - cache[car][0] < 300:
            return cache[car][1]
        eff = self.lb.efficiency(car)
        rows = self.lb.q("SELECT distance, start_rated_km, end_rated_km, energy_kwh FROM drives WHERE car_id=? AND "
                         "end_ts IS NOT NULL AND start_ts > ?", (car, now - 30 * 86400))
        km = sum(r["distance"] or 0 for r in rows)
        kwh = sum(stats.drive_energy(r, eff) or 0 for r in rows)
        pts = self.lb.q("""SELECT end_rated_km r, end_soc s FROM charging_processes WHERE car_id=? AND end_soc >= 40 AND
                           end_rated_km IS NOT NULL ORDER BY end_ts DESC LIMIT 10""", (car,))
        r100 = sorted(p["r"] / p["s"] * 100 for p in pts if p["s"])
        cap = r100[len(r100) // 2] * eff if r100 and eff else None
        val = {"whkm": kwh * 1000 / km if km > 5 and kwh else None, "capacity": cap}
        cache[car] = (now, val)
        self._slow_cache = cache
        return val

    def last_location(self):
        """Última posición guardada del coche: telemetría en directo o, si no, la última del diario."""
        vin = self.b.settings.get("vin")
        c = self.b.recorder.live(vin) if vin else {}
        if c.get("lat") is not None:
            return c["lat"], c["lon"], self.b.last_message_at or time.time()
        car = self.car({})
        if car:
            p = self.lb.one("SELECT lat, lon, ts FROM positions WHERE car_id=? AND lat IS NOT NULL ORDER BY ts DESC LIMIT 1", (car,))
            if not p:
                p = self.lb.one("SELECT end_lat lat, end_lon lon, end_ts ts FROM drives WHERE car_id=? AND end_lat IS NOT NULL "
                                "ORDER BY end_ts DESC LIMIT 1", (car,))
            if p:
                return p["lat"], p["lon"], p["ts"]
        return None

    def trips(self, car, period):
        """Ubicación → Hoy / Semana / Mes / Año: trayectos de ese periodo para dibujarlos en el mapa de LIVE."""
        import datetime as _dt
        now = _dt.datetime.now()
        day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
        start = {"day": day0, "week": day0 - _dt.timedelta(days=day0.weekday()), "month": day0.replace(day=1),
                 "year": day0.replace(month=1, day=1)}.get(period)
        if start is None or not car:
            return {"routes": [], "count": 0, "km": 0}
        t0 = start.timestamp()
        drives = self.lb.q("SELECT id, distance FROM drives WHERE car_id=? AND end_ts IS NOT NULL AND start_ts >= ? "
                           "ORDER BY start_ts DESC LIMIT 400", (car, t0))
        per = 160 if len(drives) < 20 else 70 if len(drives) < 120 else 30
        routes, km = [], 0.0
        for d in drives:
            km += d["distance"] or 0
            pts = self.lb.q("SELECT lat, lon FROM positions WHERE drive_id=? AND lat IS NOT NULL ORDER BY ts", (d["id"],))
            if len(pts) > 1:
                step = max(1, len(pts) // per)
                routes.append([[round(x["lat"], 5), round(x["lon"], 5)] for x in pts[::step]] +
                              [[round(pts[-1]["lat"], 5), round(pts[-1]["lon"], 5)]])
        return {"routes": routes, "count": len(drives), "km": round(km, 1), "since": int(t0)}

    def nearby(self, ask_car=False):
        """Supercargadores cercanos a la última ubicación guardada. Nunca despierta el coche: si está en línea,
        se añaden las plazas libres que da Tesla; si duerme, se usa el listado guardado en el servidor."""
        now = time.time()
        c = getattr(self, "_nearby_cache", None)
        if c and now - c[0] < 180:
            return c[1]
        loc = self.last_location()
        if not loc:
            return {"asleep": False, "sites": [], "note": "Aún no hay ninguna ubicación guardada del coche."}
        lat, lon, ts = loc
        sites = [{"name": s.get("name"), "km": s["km"], "lat": s["lat"], "lon": s["lon"], "kind": "sc",
                  "total": s.get("stalls"), "available": None, "kw": s.get("kw"), "closed": s.get("status") == "CLOSED_TEMP",
                  "city": s.get("city"), "street": s.get("street"), "url": s.get("url")}
                 for s in self.b.superchargers.nearest(lat, lon)]
        live = False
        veh = (self.b.public_state().get("vehicle") or {})
        if veh.get("online") and ask_car:
            # solo cuando se pulsa el botón de los cargadores (preguntar al coche le impide dormirse)
            try:
                res = self.b.commander.nearby()  # no despierta: si duerme, Tesla responde «asleep»
                for t in res.get("sites") or []:
                    if t.get("kind") != "sc" or t.get("lat") is None:
                        continue
                    live = True
                    m = min(sites, key=lambda s: abs(s["lat"] - t["lat"]) + abs(s["lon"] - t["lon"]), default=None)
                    if m and abs(m["lat"] - t["lat"]) + abs(m["lon"] - t["lon"]) < 0.01:
                        m.update(available=t.get("available"), total=t.get("total") or m["total"], closed=t.get("closed"))
                    else:
                        sites.append(dict(t))
            except Exception as e:  # sin Tesla (o sin permisos) seguimos con el listado guardado
                log.info("Cargadores en directo no disponibles: %s", e)
        sites.sort(key=lambda x: x["km"] if x.get("km") is not None else 1e9)
        if not sites and not self.b.superchargers.ready():
            note = "No se pudo descargar el listado de supercargadores. Se reintentará más tarde."
        else:
            ago = int(now - ts) if ts else None
            when = ("ahora" if ago is not None and ago < 120 else "hace %s" % dur(ago / 60.0) if ago is not None else "")
            src = "tesla.com" if self.b.superchargers.source == "tesla" else "supercharge.info (tesla.com no respondió)"
            note = "Desde la última ubicación guardada del coche%s. Datos de %s%s." % (
                " (%s)" % when if when else "", src, "; plazas libres en directo de Tesla" if live else "")
        res = {"asleep": False, "sites": sites[:10], "origin": {"lat": lat, "lon": lon, "ts": ts}, "note": note}
        self._nearby_cache = (now, res)
        return res

    GOOGLE_TILES = "https://mt{s}.google.com/vt/lyrs={lyrs}&hl=es&x={x}&y={y}&z={z}&s=Ga"

    def screen(self, car, admin, user=None):
        mt = self.b.settings.get("map_tiles") or "google"
        tiles = self.GOOGLE_TILES if mt == "google" else ""
        extra = admin_rows(admin, None, False, self.maint_sub(), self.pairs(), self.blocked(), not getattr(self.b, "is_demo", False))
        return ("<!doctype html><html lang=es><head><meta charset=utf-8>"
                "<meta name=viewport content='width=device-width,initial-scale=1,viewport-fit=cover'>"
                "<meta name=theme-color content='#161718'><title>SentryEye</title>"
                "<link rel=manifest href='/manifest.webmanifest'>"
                "<meta name=apple-mobile-web-app-capable content=yes><meta name=mobile-web-app-capable content=yes>"
                "<meta name=apple-mobile-web-app-status-bar-style content=black-translucent>"
                "<meta name=apple-mobile-web-app-title content=SentryEye>"
                "<link rel=icon href='/static/icon.png'><link rel=apple-touch-icon href='/static/icon180.png'>"
                "<link rel=preload href='/static/poppins-light.woff' as=font type='font/woff' crossorigin><link rel=preload href='/static/poppins-regular.woff' as=font type='font/woff' crossorigin><link rel=preload href='/static/poppins-medium.woff' as=font type='font/woff' crossorigin><link rel=preload href='/static/poppins-bold.woff' as=font type='font/woff' crossorigin><link rel=stylesheet href='/static/te.css?v=%s'><link rel=stylesheet href='/static/screen.css?v=%s'>"
                "<script src='/static/te.js?v=%s' defer></script><script src='/static/screen.js?v=%s' defer></script>"
                "<script src='/static/cams.js?v=%s' defer></script>"
                "</head><body class='tsl' data-tiles='%s' data-vk='%s'>%s</body></html>" % (
                    VERSION, VERSION, VERSION, VERSION, VERSION, e(tiles, quote=True), e(self.b.pusher.public_key(), quote=True),
                    SCREEN_BODY.replace("{{SIDE_KEEP}}", SIDE_KEEP).replace("{{DIARY}}", diary_group()).replace("{{ADMIN}}", extra)
                    .replace("{{ACCT}}", account_html(user))))

    # ---- Pantalla simple (como la pantalla del coche; solo en pantallas grandes) ----
    def simple_page(self):
        mt = self.b.settings.get("map_tiles") or "google"
        tiles = self.GOOGLE_TILES if mt == "google" else ""
        return ("<!doctype html><html lang=es><head><meta charset=utf-8>"
                "<meta name=viewport content='width=device-width,initial-scale=1'>"
                "<meta name=color-scheme content='light dark'><title>SentryEye · Pantalla</title>"
                "<link rel=icon href='/static/icon.png'>"
                "<link rel=preload href='/static/poppins-light.woff' as=font type='font/woff' crossorigin><link rel=preload href='/static/poppins-regular.woff' as=font type='font/woff' crossorigin><link rel=preload href='/static/poppins-medium.woff' as=font type='font/woff' crossorigin><link rel=preload href='/static/poppins-bold.woff' as=font type='font/woff' crossorigin><link rel=stylesheet href='/static/te.css?v=%s'><link rel=stylesheet href='/static/simple.css?v=%s'>"
                "<script src='/static/te.js?v=%s' defer></script><script src='/static/simple.js?v=%s' defer></script>"
                "</head><body class='sx' data-tiles='%s'>%s</body></html>" % (
                    VERSION, VERSION, VERSION, VERSION, e(tiles, quote=True), SIMPLE_BODY))

    def simple_json(self, car):
        from . import simple
        live = self.live(car)
        vin = live.get("vin")
        c = self.b.recorder.live(vin) if vin else {}
        out = {"live": live, "s": simple.build(c, live)}
        if live.get("lat") is not None:
            try:
                out["chargers"] = [{"lat": x["lat"], "lon": x["lon"], "name": x.get("name"), "km": x.get("km")}
                                   for x in self.b.superchargers.nearest(live["lat"], live["lon"])][:8]
            except Exception:
                out["chargers"] = []
        st = self.b.settings.get("car_style") or {}
        out["car"] = {"model": st.get("model") or "s", "color": st.get("color") or "", "images": st.get("images") or {}}
        return out

    # ---- Resumen (panel principal) ----
    def overview(self, car, rest, q):
        r = q.get("r", ["30d"])[0]
        dsh = stats.dashboard(self.lb, car, r)
        vin_row = self.lb.one("SELECT vin FROM cars WHERE id=?", (car,))
        live = self.b.recorder.live(vin_row["vin"]) if vin_row else {}
        st = self.b.public_state().get("vehicle") or {}
        h = ['<div class="grid">']
        # Resumen con KPIs y gráfica principal
        k_html = []
        colors = {True: "#16a34a", False: "#dc2626"}
        for k in dsh["kpis"]:
            good = None if k["delta"] is None else ((k["delta"] >= 0) == k["good_up"])
            k_html.append('<div class="kpi"><div class="l">%s%s</div><div class="row"><div class="v">%s<small>%s</small></div>%s</div>%s</div>' % (
                icon(k["icon"]), e(k["label"]), num(k["value"], k["dec"]), e(k["unit"]),
                cfg("spark", {"y": [round(v or 0, 2) for v in k["spark"]], "color": colors.get(good, "#8a93a3")}, "spark"),
                delta_html(k["delta"], k["good_up"])))
        main_chart = cfg("line", {"x": list(range(len(dsh["labels"]))), "xlabels": dsh["labels"], "xfmt": "num",
                                  "y": [round(v, 2) for v in dsh["energy"]],
                                  "prev": [None if v is None else round(v, 2) for v in dsh["energy_prev"]] if dsh["energy_prev"] else None,
                                  "unit": "kWh", "label": "Consumido", "prevLabel": "periodo anterior", "decimals": 1,
                                  "area": True, "zero": True, "height": 260}) if dsh["efficiency"] else \
            '<div class="empty">El consumo aparecerá cuando haya cargas suficientes para conocer la eficiencia del coche.</div>'
        h.append('<section class="card c12"><div class="ch"><span class="ico">%s</span><h2>Resumen</h2><span class="grow"></span>%s</div>'
                 '<div class="kpis">%s</div><h2 style="font-size:14px;color:var(--mut);font-weight:500">Energía consumida %s</h2>%s'
                 '<div class="legend-row"><span><i style="background:var(--s1)"></i>Este periodo</span>'
                 '<span><i style="background:#8a93a3"></i>Periodo anterior (línea de puntos)</span></div></section>' % (
                     icon("pulse"), seg("/log", dsh["r"], stats.PERIODS), "".join(k_html),
                     "por hora" if dsh["r"] in ("today", "yesterday") else "por día" if dsh["r"] in ("7d", "30d") else "por mes",
                     main_chart))
        # Coste, CO2 y totales
        tiles = ('<div class="grid" style="gap:14px">'
                 '<div class="tile c4"><h3>Coste de carga (€)</h3>%s<div class="l" style="margin-top:14px">En el periodo</div>'
                 '<div class="v">%s</div><div class="s">%s de media por carga</div></div>'
                 '<div class="tile c4"><h3>CO₂ evitado</h3>%s<div class="l" style="margin-top:14px">Frente a un coche de gasolina</div>'
                 '<div class="v">%s<small>kg</small></div><div class="s">%s kg emitidos por la electricidad</div></div>'
                 '<div class="tile c4"><h3>Reducción de huella</h3><div style="display:flex;gap:18px;margin-top:22px">'
                 '<div><div class="v">%s<small>l</small></div><div class="s">gasolina evitada</div></div>'
                 '<div style="border-left:1px solid var(--line);padding-left:18px"><div class="v">%s</div><div class="s">€ / 100 km</div></div>'
                 '</div><div class="s" style="margin-top:12px">%s kWh cargados en el periodo.</div></div>'
                 '<div class="tile c3"><div class="l">Gasto en carga</div><div class="v">%s</div></div>'
                 '<div class="tile c3"><div class="l">Cargas</div><div class="v">%s</div></div>'
                 '<div class="tile c3"><div class="l">kWh cargados</div><div class="v">%s<small>kWh</small></div></div>'
                 '<div class="tile c3"><div class="l">Tiempo cargando</div><div class="v">%s<small>h</small></div></div></div>'
                 '<p class="note">Estimación: gasolina 6,5 l/100 km (2,31 kg CO₂/l) y red eléctrica 0,10 kg CO₂/kWh.</p>' % (
                     delta_html(dsh["cost_delta"], False), euro(dsh["cost"]).replace(" €", " €") if dsh["cost"] else "—",
                     euro(dsh["cost_avg"]), delta_html(dsh["co2_delta"], True), num(dsh["co2_saved"], 0), num(dsh["emitted"], 0),
                     num(dsh["fuel_l"], 0), num(dsh["cost_100km"], 2), num(dsh["kwh_added"], 0), euro(dsh["cost"]),
                     num(dsh["charges"], 0), num(dsh["kwh_added"], 0), num(dsh["hours_charging"], 0)))
        h.append('<section class="card c8">%s</section>' % tiles)
        # Estado ahora
        soc = live.get("soc") if live.get("soc") is not None else st.get("battery")
        state = "Conduciendo" if live.get("driving") else "Cargando" if live.get("charging") else \
            "En línea" if st.get("online") else "Dormido" if st else "Sin datos"
        cls = {"Conduciendo": "b", "Cargando": "g", "En línea": "g"}.get(state, "")
        s_cls = {"panic": "r", "aware": "w", "armed": "g"}.get(st.get("sentry"), "")
        h.append('<section class="card c4"><div class="ch"><span class="ico">%s</span><h2>Ahora</h2></div>'
                 '<div class="stat"><div class="l">Batería</div><div class="v">%s<small>%%</small></div>'
                 '<div class="bat"><i style="width:%s%%"></i></div><div class="s">%s</div></div>'
                 '<div style="display:flex;gap:6px;flex-wrap:wrap;margin:14px 0"><span class="pill %s">%s</span>'
                 '<span class="pill %s">Centinela: %s</span><span class="pill">%s</span></div>'
                 '<a class="btn live" href="/log/screen" style="width:100%%;justify-content:center;padding:12px">● Abrir LIVE</a></section>' % (
                     icon("car"), num(soc, 0), max(0, min(100, soc or 0)),
                     ("%s km de autonomía" % num(self.range_km(live), 0)) if self.range_km(live) else "&nbsp;",
                     cls, state, s_cls, e(st.get("sentry_label") or "—"),
                     "Cerrado" if st.get("locked") else "Abierto" if st.get("locked") is False else "—"))
        # Mapa de calor de cargas
        h.append('<section class="card c6"><div class="ch"><span class="ico">%s</span><h2>Mapa de calor de cargas</h2>'
                 '<span class="grow"></span><a class="btn sm" href="/log/charges">Detalles</a></div>%s</section>' % (
                     icon("flame"), cfg("heat", {"matrix": dsh["heat"]}) if dsh["charges"] else
                     '<div class="empty">No hay cargas en este periodo.</div>'))
        # Ubicación y puntos de carga
        addr = ""
        if live.get("lat") is not None:
            a = self.lb.one("SELECT * FROM addresses WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ? LIMIT 1",
                            (live["lat"] - 0.0006, live["lat"] + 0.0006, live["lon"] - 0.0006, live["lon"] + 0.0006))
            addr = (a or {}).get("display_name") or "%.5f, %.5f" % (live["lat"], live["lon"])
        markers = [{"lat": x["lat"], "lon": x["lon"], "kind": "chargedc" if x["fast"] else "charge", "title": x["name"]}
                   for x in dsh["stations"] if x["lat"] is not None]
        if live.get("lat") is not None:
            markers.append({"lat": live["lat"], "lon": live["lon"], "kind": "car", "title": "Tu coche"})
        rows = []
        for x in dsh["stations"][:6]:
            gm = "https://www.google.com/maps/dir/?api=1&destination=%s,%s" % (x["lat"], x["lon"]) if x["lat"] is not None else ""
            rows.append(['<div class="nm"><span class="thumb%s">%s</span><div><b>%s</b><span>%s</span></div></div>' % (
                " dc" if x["fast"] else "", icon("bolt"), e(x["name"]), e(x["address"] or ("Carga rápida DC" if x["fast"] else "Carga AC"))),
                num(x["n"], 0), num(x["kwh"], 1), euro(x["per_kwh"]).replace(" €", " €/kWh") if x["per_kwh"] else "—",
                '<a class="btn sm" href="/log/charges">Ver</a> ' + ('<a class="btn sm" href="%s" target="_blank" rel="noopener">Cómo llegar</a>' % gm if gm else "")])
        h.append('<section class="card c6"><div class="ch"><span class="ico">%s</span><h2>Ubicación</h2></div>%s%s'
                 '<h2 style="margin-top:16px;font-size:14px">Tus puntos de carga:</h2>%s</section>' % (
                     icon("pin"), ('<div class="addr">%s%s</div>' % (icon("pin"), e(addr))) if addr else "",
                     cfg("map", {"markers": markers}, "te-map short") if markers else "",
                     table(["Lugar", "#Cargas", "#kWh", "#€/kWh", ""], rows)))
        h.append("</div>")
        return "Resumen", "".join(h), "", ""

    # ---- Viajes ----
    def drives(self, car, rest, q):
        pg = max(0, int(q.get("p", ["0"])[0] or 0))
        month = q.get("m", [None])[0]
        rows, tot = stats.drives(self.lb, car, 50, pg * 50, month)
        months = self.lb.q("SELECT DISTINCT strftime('%Y-%m', start_ts, 'unixepoch', 'localtime') m FROM drives "
                           "WHERE car_id=? ORDER BY m DESC", (car,))
        sel = '<form class="inl" method="get" style="margin-bottom:12px"><select name="m" onchange="this.form.submit()">' \
              '<option value="">Todos los meses</option>%s</select></form>' % "".join(
                  '<option value="%s"%s>%s</option>' % (x["m"], " selected" if x["m"] == month else "", month_name(x["m"]))
                  for x in months if x["m"])
        trs = [[dt(r["start"]) + ('<div class="m">%s</div>' % ("Importado" if r["source"] == "importado" else "")),
                '%s<div class="m">→ %s</div>' % (e(r["from"]), e(r["to"])), dur(r["duration"]), num(r["distance"], 1),
                num(r["energy"], 1), num(r["wh_km"], 0), "%s → %s" % (num(r["soc_start"], 0), num(r["soc_end"], 0)),
                num(r["speed_max"], 0), num(r["temp"], 1)] for r in rows]
        body = sel + panel("%s viajes · %s km" % (num(tot["n"], 0), num(tot["km"], 0)),
                           table(["Fecha", "Ruta", "Duración", "#km", "#kWh", "#Wh/km", "#Batería %", "#Vel. máx",
                                  "#°C"], trs, ["/log/drive/%d" % r["id"] for r in rows]) + self._pager(pg, tot["n"], q))
        return "Viajes", body, "drives"

    def _pager(self, pg, n, q):
        if n <= 50:
            return ""
        qs = dict((k, v[0]) for k, v in q.items() if k != "p")
        prev = "?" + urllib.parse.urlencode(dict(qs, p=pg - 1))
        nxt = "?" + urllib.parse.urlencode(dict(qs, p=pg + 1))
        return '<div class="pager"><a class="btn" href="%s" %s>← Recientes</a><span>Página %d de %d</span>' \
               '<a class="btn" href="%s" %s>Anteriores →</a></div>' % (
                   prev, "" if pg > 0 else "disabled", pg + 1, (n - 1) // 50 + 1, nxt, "" if (pg + 1) * 50 < n else "disabled")

    _elev_asked = set()

    def drive(self, car, rest, q):
        """Viaje con todo para estudiar la conducción (como un panel de Grafana): velocidad, potencia, batería y autonomía,
        altitud, presión de neumáticos y temperaturas, con media, máximo y mínimo de cada dato."""
        d = stats.drive_detail(self.lb, int(rest[0])) if rest and rest[0].isdigit() else None
        if not d:
            return "Viaje", panel("", '<div class="empty">Viaje no encontrado.</div>'), "drives"
        s = d["series"]
        t = s["t"]

        def has(*keys):
            return any(v is not None for k in keys for v in s.get(k) or [])
        # viajes antiguos sin altitud: se pide una vez en segundo plano (la próxima visita ya la tiene)
        if not has("elevation") and d["route"] and d["id"] not in self._elev_asked and not getattr(self.b, "is_demo", False) \
                and getattr(self.b.recorder, "geocoder", None):
            self._elev_asked.add(d["id"])
            import threading as _th
            from .logbook import fill_elevation
            _th.Thread(target=fill_elevation, args=(self.lb, d["id"]), daemon=True).start()
        markers = []
        if d["route"]:
            markers = [{"lat": d["route"][0][0], "lon": d["route"][0][1], "kind": "start", "title": d["from"]},
                       {"lat": d["route"][-1][0], "lon": d["route"][-1][1], "kind": "end", "title": d["to"]}]
        nav = '<div class="pager" style="margin:0 0 12px"><a class="btn" href="/log/drive/%s" %s>← Anterior</a>' \
              '<a class="btn" href="/log/drives">Todos los viajes</a><a class="btn" href="/log/drive/%s" %s>Siguiente →</a></div>' % (
                  d["prev"] or "", "" if d["prev"] else "disabled", d["next"] or "", "" if d["next"] else "disabled")
        h = [nav, '<h1>%s → %s</h1><div class="grid">' % (e(d["from"]), e(d["to"]))]
        h.append(stat("Distancia", num(d["distance"], 2), "km", dt(d["start"], True), "c3"))
        h.append(stat("Duración", dur(d["duration"]), "", "Media %s km/h" % num(d["avg_speed"], 0), "c3"))
        h.append(stat("Energía usada", num(d["energy"], 2), "kWh",
                      "Batería %s → %s %%" % (num(d["soc_start"], 0), num(d["soc_end"], 0)), "c3"))
        h.append(stat("Consumo", num(d["wh_km"], 0), "Wh/km", "Cuentakilómetros %s – %s km" % (num(d["start_km"], 0), num(d["end_km"], 0)), "c3"))

        def ser(key, name, color, unit="", axis="l", dec=0, **kw):
            o = {"name": name, "y": s.get(key) or [], "color": color, "unit": unit, "axis": axis, "dec": dec}
            o.update(kw)
            return o
        drive = [ser("speed", "Velocidad", "#73bf69", "km/h"), ser("power", "Potencia", "#f2cc0c", "kW", dec=1),
                 ser("est_km", "Autonomía (estimada)", "#ff7383", "km", "r"), ser("ideal_km", "Autonomía (ideal)", "#ff9830", "km", "r"),
                 ser("rated_km", "Autonomía (nominal)", "#b877d9", "km", "r"),
                 ser("bat_heater", "Calefacción de la batería", "#8ab8ff", bool=True)]
        battery = [ser("soc", "Batería", "#5794f2", "%", step=True), ser("usable_soc", "Batería utilizable", "#b877d9", "%", step=True)]
        tires = [ser("tpms_fl", "Delantera izquierda", "#73bf69", "bar", dec=2, step=True),
                 ser("tpms_fr", "Delantera derecha", "#f2cc0c", "bar", dec=2, step=True),
                 ser("tpms_rl", "Trasera izquierda", "#8ab8ff", "bar", dec=2, step=True),
                 ser("tpms_rr", "Trasera derecha", "#ff9830", "bar", dec=2, step=True)]
        temps = [ser("outside_temp", "Exterior", "#5794f2", "°C", dec=1), ser("inside_temp", "Interior", "#f2cc0c", "°C", dec=1),
                 ser("temp_driver", "Conductor (climatizador)", "#8ab8ff", "°C", dec=1, step=True),
                 ser("temp_passenger", "Pasajero (climatizador)", "#ff9830", "°C", dec=1, step=True),
                 ser("fan", "Ventilador", "#73bf69", "", "r", step=True),
                 ser("climate", "Climatizador encendido", "#e8e8ea", bool=True)]
        h.append(panel("Conducción", cfg("multi", {"x": t, "series": drive, "height": 330, "unitL": "", "unitR": "km",
                                                   "label": "Velocidad, potencia y autonomía"}), "c8"))
        side = []
        if d["route"]:
            side.append(cfg("map", {"route": d["route"], "markers": markers}, "te-map tall")
                        .replace('<div class="te-map tall"', '<div id="drive-map" class="te-map tall"', 1))
            # reproductor: el viaje paso a paso, con el coche en el mapa y los datos de cada momento
            side.append(cfg("player", {"map": "drive-map", "markers": markers, "t": t, "lat": s["lat"], "lon": s["lon"],
                                       "speed": s["speed"], "power": s["power"], "soc": s["soc"],
                                       "range": s.get("est_km") if any(v is not None for v in s.get("est_km") or []) else s.get("rated_km"),
                                       "temp": s.get("outside_temp"), "elev": s.get("elevation"), "odo": s.get("odometer")},
                            "te-player"))
        h.append(panel("Ruta", "".join(side) or '<div class="empty">Sin posiciones.</div>', "c4 rs2"))
        h.append(panel("Batería", cfg("multi", {"x": t, "series": battery, "height": 200, "unitL": "%"}), "c8"))
        h.append(panel("Altitud", cfg("multi", {"x": t, "series": [ser("elevation", "Altitud", "#5794f2", "m", area=True)],
                                                "height": 200, "unitL": "m"})
                       if has("elevation") else '<div class="empty">Calculando la altitud del recorrido… vuelve a abrir el viaje en un momento.</div>', "c6"))
        h.append(panel("Presión de los neumáticos", cfg("multi", {"x": t, "series": tires, "height": 220, "unitL": "bar"})
                       if has("tpms_fl", "tpms_fr", "tpms_rl", "tpms_rr") else '<div class="empty">Sin datos de presión en este viaje.</div>', "c6"))
        h.append(panel("Temperaturas", cfg("multi", {"x": t, "series": temps, "height": 220, "unitL": "°C"}), "c12"))
        kv = [("Salida", dt(d["start"], True)), ("Llegada", dt(d["end"], True)),
              ("Cuentakilómetros", "%s → %s km" % (num(d["start_km"], 0), num(d["end_km"], 0))),
              ("Velocidad máxima", "%s km/h" % num(d["speed_max"], 0)),
              ("Potencia máx. / regeneración", "%s / %s kW" % (num(d["power_max"], 0), num(d["power_min"], 0))),
              ("Temperatura exterior / interior", "%s / %s °C" % (num(d["temp"], 1), num(d["inside_temp"], 1))),
              ("Autonomía", "%s → %s km" % (num(d["range_start"], 0), num(d["range_end"], 0)))]
        if d["ascent"] is not None:
            kv.append(("Desnivel", "+%s / −%s m" % (num(d["ascent"], 0), num(d["descent"], 0))))
        h.append(panel("Detalles", '<div class="kv">%s</div>' % "".join(
            "<div><span>%s</span><b>%s</b></div>" % (e(a), b) for a, b in kv), "c12"))
        h.append("</div>")
        return "Viaje", "".join(h), "drives"

    # ---- Cargas ----
    def map_pref(self, key):
        if self.user and getattr(self, "users", None):
            v = self.users.pref(self.user["name"], key, "gm")
        else:
            v = (self.b.settings.get("app_prefs") or {}).get(key, "gm")
        return v if v in ("gm", "gs", "apple") else "gm"

    def charges(self, car, rest, q):
        pg = max(0, int(q.get("p", ["0"])[0] or 0))
        rows, tot = stats.charges(self.lb, car, 50, pg * 50)
        trs = [[dt(r["start"]), e(r["place"]), ctype(r["kind"], r["type"]),
                dur(r["duration"]), num(r["energy"], 1), "%s → %s" % (num(r["soc_start"], 0), num(r["soc_end"], 0)),
                num(r["max_power"], 0), euro(r["cost"])] for r in rows]
        body = panel("%s cargas · %s kWh · %s" % (num(tot["n"], 0), num(tot["kwh"], 0), euro(tot["cost"])),
                     table(["Fecha", "Lugar", "Tipo", "Duración", "#kWh", "#Batería %", "#kW máx", "#Coste"], trs,
                           ["/log/charge/%d" % r["id"] for r in rows]) + self._pager(pg, tot["n"], q))
        groups = {}
        for c in self.lb.q("SELECT lat, lon, fast, charger_type FROM charging_processes WHERE car_id=? AND lat IS NOT NULL "
                           "AND end_ts IS NOT NULL", (car,)):
            g = groups.setdefault((round(c["lat"], 3), round(c["lon"], 3)), {"lat": 0.0, "lon": 0.0, "n": 0, "kinds": []})
            g["lat"] += c["lat"]; g["lon"] += c["lon"]; g["n"] += 1
            g["kinds"].append(stats.charge_kind(c["charger_type"], c["fast"]))
        if groups:
            markers, kinds = [], set()
            for g in groups.values():
                k = stats.pick_kind(g["kinds"])
                kinds.add(k)
                markers.append(charge_marker(g["lat"] / g["n"], g["lon"] / g["n"], k, "%s · %d %s" % (
                    stats.CHARGE_KINDS[k][0], g["n"], "carga" if g["n"] == 1 else "cargas")))
            # el Supercharger encima del resto
            markers.sort(key=lambda m: 1 if m.get("bolt") else 0)
            layer = self.map_pref("map_charges")
            body = ('<section class="p"><div class="ch mh"><h2>Dónde cargas</h2>%s</div>%s%s</section>' % (
                map_selector("map-charges", "map_charges", layer),
                cfg("map", {"markers": markers, "layer": layer}, "te-map", None).replace('<div class="te-map"', '<div id="map-charges" class="te-map"', 1),
                charge_legend(kinds))) + body
        return "Cargas", '<div class="grid">%s</div>' % body, "charges"

    def charge(self, car, rest, q):
        c = stats.charge_detail(self.lb, int(rest[0])) if rest and rest[0].isdigit() else None
        if not c:
            return "Carga", panel("", '<div class="empty">Carga no encontrada.</div>'), "charges"
        s = c["series"]
        nav = '<div class="pager" style="margin:0 0 12px"><a class="btn" href="/log/charge/%s" %s>← Anterior</a>' \
              '<a class="btn" href="/log/charges">Todas las cargas</a><a class="btn" href="/log/charge/%s" %s>Siguiente →</a></div>' % (
                  c["prev"] or "", "" if c["prev"] else "disabled", c["next"] or "", "" if c["next"] else "disabled")
        h = [nav, "<h1>%s</h1><div class=\"grid\">" % e(c["place"])]
        h.append(stat("Energía añadida", num(c["energy"], 2), "kWh", dt(c["start"], True)))
        h.append(stat("Duración", dur(c["duration"]), "", ctype(c["kind"], c["type"])))
        h.append(stat("Batería", "%s → %s" % (num(c["soc_start"], 0), num(c["soc_end"], 0)), "%",
                      "+%s km" % num(c["range_added"], 0) if c["range_added"] else ""))
        h.append(stat("Coste", euro(c["cost"]).replace(" €", ""), "€" if c["cost"] is not None else "",
                      "Potencia máx. %s kW" % num(c["max_power"], 0)))
        if len(s["ts"]) >= 2:
            h.append(panel("Curva de carga (potencia según % de batería)",
                           cfg("line", {"x": s["battery_level"], "y": s["power"], "xfmt": "num", "xunit": " %", "unit": "kW",
                                        "label": "Potencia", "area": True, "zero": True}), "c6"))
            h.append(panel("Nivel de batería", cfg("line", {"x": s["ts"], "y": s["battery_level"], "unit": "%",
                                                            "label": "Batería", "area": True}), "c6"))
            h.append(panel("Energía añadida", cfg("line", {"x": s["ts"], "y": s["energy_added"], "unit": "kWh",
                                                           "label": "Energía", "decimals": 1, "zero": True}), "c6"))
            if any(v for v in s["voltage"]):
                h.append(panel("Voltaje", cfg("line", {"x": s["ts"], "y": s["voltage"], "unit": "V", "label": "Voltaje"}), "c6"))
        if c["lat"] is not None:
            h.append(panel("Ubicación", cfg("map", {"markers": [{"lat": c["lat"], "lon": c["lon"], "kind": "charge"}],
                                                    "maxZoom": 16}, "te-map short"), "c12"))
        h.append("</div>")
        return "Carga", "".join(h), "charges"

    # ---- Batería ----
    def battery(self, car, rest, q):
        b = stats.battery(self.lb, car)
        h = ['<div class="grid">']
        h.append(stat("Salud estimada", num(100 - b["degradation"], 1) if b["degradation"] is not None else "—", "%",
                      "Degradación %s %%" % num(b["degradation"], 1) if b["degradation"] is not None else "Hacen falta varias cargas"))
        h.append(stat("Autonomía al 100 %", num(b["range_now"], 0), "km", "Nueva: %s km" % num(b["range_new"], 0)))
        h.append(stat("Capacidad útil", num(b["capacity_now"], 1), "kWh", "Nueva: %s kWh" % num(b["capacity_new"], 1)
                      if b["capacity_new"] else "Según la eficiencia del coche"))
        h.append(stat("Energía cargada", num(b["charged_kwh"], 0), "kWh",
                      "%s ciclos · %s %% en DC" % (num(b["cycles"], 0),
                                                 num((b["dc_kwh"] or 0) / b["charged_kwh"] * 100, 0) if b["charged_kwh"] else "—")))
        h.append(panel("Autonomía estimada al 100 % (tras cada carga)",
                       cfg("scatter", {"points": [{"x": p["ts"], "y": round(p["range100"], 1)} for p in b["points"]],
                                       "unit": "km", "label": "al 100 %", "trend": True}), "c12"))
        sd = b["soc_daily"]
        if sd:
            xs = [time.mktime(time.strptime(r["d"], "%Y-%m-%d")) + 43200 for r in sd]
            h.append(panel("Nivel de carga diario: mínimo", cfg("line", {"x": xs, "y": [r["lo"] for r in sd], "unit": "%",
                                                                       "label": "Mínimo", "area": True, "zero": True}), "c6"))
            h.append(panel("Nivel de carga diario: máximo", cfg("line", {"x": xs, "y": [r["hi"] for r in sd], "unit": "%",
                                                                       "label": "Máximo", "area": True, "zero": True}), "c6"))
        h.append(panel("", '<p style="color:var(--dim);margin:0">La autonomía al 100 %% se calcula '
                           'con la autonomía nominal y el %% de batería al terminar cada carga (≥ 40 %%). La capacidad usa la '
                           'eficiencia del coche (%s Wh/km).</p>' % num((b["efficiency"] or 0) * 1000 or None, 0), "c12"))
        h.append("</div>")
        return "Batería", "".join(h), "battery"

    # ---- Estadísticas ----
    def stats(self, car, rest, q):
        rows = stats.monthly(self.lb, car)
        last = list(reversed(rows[:24]))
        labels = ["%s %s" % (MONTHS[int(r["month"][5:]) - 1], r["month"][2:4]) for r in last]
        h = ['<div class="grid">']
        if rows:
            h.append(panel("Kilómetros por mes", cfg("bars", {"labels": labels, "series": [
                {"name": "km", "data": [round(r["km"] or 0) for r in last]}], "unit": "km"}), "c6"))
            h.append(panel("Energía cargada por mes", cfg("bars", {"labels": labels, "stacked": True, "unit": "kWh", "series": [
                {"name": "AC", "data": [round((r["kwh_added"] or 0) - (r["dc_kwh"] or 0), 1) for r in last], "color": "var(--s1)"},
                {"name": "DC (rápida)", "data": [round(r["dc_kwh"] or 0, 1) for r in last], "color": "var(--s2)"}]}), "c6"))
            h.append(panel("Consumo medio por mes", cfg("bars", {"labels": labels, "series": [
                {"name": "Wh/km", "data": [round(r["wh_km"] or 0) for r in last], "color": "var(--s3)"}], "unit": "Wh/km"}), "c6"))
            h.append(panel("Coste de carga por mes", cfg("bars", {"labels": labels, "decimals": 2, "series": [
                {"name": "€", "data": [round(r["cost"] or 0, 2) for r in last]}], "unit": "€"}), "c6"))
        years = {}
        for r in rows:
            y = years.setdefault(r["month"][:4], {"km": 0, "drives": 0, "kwh": 0, "cost": 0, "charges": 0})
            y["km"] += r["km"] or 0
            y["drives"] += r["drives"]
            y["kwh"] += r["kwh_added"] or 0
            y["cost"] += r["cost"] or 0
            y["charges"] += r["charges"]
        h.append(panel("Por año", table(["Año", "#km", "#Viajes", "#Cargas", "#kWh cargados", "#Coste", "#€/100 km"],
                                        [[y, num(v["km"], 0), num(v["drives"], 0), num(v["charges"], 0), num(v["kwh"], 0),
                                          euro(v["cost"]), euro(v["cost"] / v["km"] * 100 if v["km"] > 1 and v["cost"] else None)]
                                         for y, v in sorted(years.items(), reverse=True)]), "c12"))
        h.append(panel("Por mes", table(["Mes", "#km", "#Viajes", "#Horas", "#Wh/km", "#°C", "#Cargas", "#kWh", "#Coste",
                                         "#€/100 km"],
                                        [[month_name(r["month"]), num(r["km"], 0), num(r["drives"], 0), num(r["hours"], 1),
                                          num(r["wh_km"], 0), num(r["temp"], 1), num(r["charges"], 0),
                                          num(r["kwh_added"], 1), euro(r["cost"]), euro(r["cost_100km"])] for r in rows],
                                        ["/log/drives?m=%s" % r["month"] for r in rows]), "c12"))
        h.append("</div>")
        return "Estadísticas", "".join(h), "stats"

    # ---- Reposo (vampire drain) ----
    def vampire(self, car, rest, q):
        rows = stats.vampire(self.lb, car)
        avg = (sum(r["km"] for r in rows) / sum(r["hours"] for r in rows) * 24) if rows else None
        wavg = [r["w"] for r in rows if r["w"] is not None]
        h = ['<div class="grid">', stat("Pérdida media", num(avg, 1), "km/día", "con el coche parado ≥ 6 h", "c4"),
             stat("Consumo medio en reposo", num(sum(wavg) / len(wavg), 0) if wavg else "—", "W",
                  "El Centinela suele gastar 200-300 W", "c4"),
             stat("Periodos analizados", num(len(rows), 0), "", "", "c4")]
        trs = [[dt(r["start"]), dur(r["hours"] * 60), num(r["km"], 1), num(r["soc"], 1), num(r["kwh"], 2),
                num(r["w"], 0), num(r["km_day"], 1), num(r["asleep_pct"], 0)] for r in rows]
        h.append(panel("Periodos en reposo", table(["Desde", "#Duración", "#km perdidos", "#% perdido", "#kWh", "#W medios",
                                                    "#km/día", "#% dormido"], trs), "c12"))
        h.append("</div>")
        return "Reposo", "".join(h), "vampire"

    # ---- Lugares ----
    def places(self, car, rest, q):
        p = stats.places(self.lb, car)
        markers = [{"lat": r["lat"], "lon": r["lon"], "kind": "pin", "title": "%s (%d)" % (r["name"], r["n"])}
                   for r in p["destinations"] if r["lat"] is not None]
        routes = []
        for d in self.lb.q("SELECT id FROM drives WHERE car_id=? AND end_ts IS NOT NULL ORDER BY start_ts DESC LIMIT 60", (car,)):
            pts = self.lb.q("SELECT lat, lon FROM positions WHERE drive_id=? AND lat IS NOT NULL ORDER BY ts", (d["id"],))
            if len(pts) > 1:
                step = max(1, len(pts) // 150)
                routes.append([[x["lat"], x["lon"]] for x in pts[::step]] + [[pts[-1]["lat"], pts[-1]["lon"]]])
        kinds = set()
        for r in p["charging"]:
            if r["lat"] is not None:
                kinds.add(r["kind"])
                markers.append(charge_marker(r["lat"], r["lon"], r["kind"], "%s · %s · %d %s" % (
                    r["name"], stats.CHARGE_KINDS[r["kind"]][0], r["n"], "carga" if r["n"] == 1 else "cargas")))
        markers.sort(key=lambda m: 2 if m.get("bolt") else 1 if m.get("color") else 0)
        h = ['<div class="grid">']
        if markers or routes:
            layer = self.map_pref("map_places")
            h.append('<section class="p c12"><div class="ch mh"><h2>Tus últimos 60 viajes</h2>%s</div>%s%s</section>' % (
                map_selector("map-places", "map_places", layer),
                cfg("map", {"routes": routes, "markers": markers, "layer": layer}, "te-map tall").replace(
                    '<div class="te-map tall"', '<div id="map-places" class="te-map tall"', 1),
                ('<div class="legend-row"><span><i style="background:#6b7280;border-radius:50%%"></i>Destinos</span>'
                 '<span><i style="background:var(--blue)"></i>Viajes</span></div>%s' % (charge_legend(kinds) if kinds else ""))))
        h.append(panel("Destinos más frecuentes", table(["Lugar", "#Visitas", "Última"],
                                                       [[e(r["name"]), num(r["n"], 0), dt(r["last"])] for r in p["destinations"]]), "c6"))
        h.append(panel("Dónde cargas", table(["Lugar", "Tipo", "#Cargas", "#kWh", "#Coste"],
                                            [[e(r["name"]), ctype(r["kind"]), num(r["n"], 0), num(r["kwh"], 0),
                                              euro(r["cost"])] for r in p["charging"]]), "c6"))
        h.append("</div>")
        return "Lugares", "".join(h), "places"

    # ---- Estados ----
    def states(self, car, rest, q):
        """Estados del coche por día o por semana: barra grande con todo y, debajo, una línea de tiempo por estado."""
        import datetime as _dt
        r = q.get("r", ["day"])[0]
        r = r if r in ("day", "week") else "day"
        try:
            day = _dt.date.fromisoformat(q.get("d", [""])[0])
        except ValueError:
            day = _dt.date.today()
        today = _dt.date.today()
        day = min(day, today)
        if r == "week":
            first = day - _dt.timedelta(days=day.weekday())
            last = first + _dt.timedelta(days=7)
            step = _dt.timedelta(days=7)
            title = "Semana del %d %s al %d %s" % (first.day, MONTHS[first.month - 1],
                                                   (last - _dt.timedelta(days=1)).day,
                                                   MONTHS[(last - _dt.timedelta(days=1)).month - 1])
        else:
            first, last, step = day, day + _dt.timedelta(days=1), _dt.timedelta(days=1)
            title = ("Hoy · " if day == today else "") + "%s %d de %s" % (WEEKDAYS[day.weekday()], day.day, MONTHS_L[day.month - 1])
        t0 = time.mktime(first.timetuple())
        t1 = time.mktime(last.timetuple())
        s = stats.states_range(self.lb, car, t0, t1)
        base = [g for g in s["segments"] if g["state"] in ("online", "asleep", "offline")]
        wakes = self.wakes(base, s["segments"])
        colors = {"online": "var(--s3)", "asleep": "#3a3a40", "offline": "#5a2a2e", "driving": "var(--s1)", "charging": "var(--s2)"}
        labels = {"online": "En línea", "asleep": "Dormido", "offline": "Sin conexión", "driving": "Conduciendo", "charging": "Cargando"}
        tot, span = s["totals"], s["span"]
        prev_d = (first - step).isoformat()
        next_d = first + step
        nav = ('<div class="seg-btns"><a class="nav" href="/log/states?r=%s&d=%s" aria-label="Anterior">←</a>'
               '<a href="/log/states?r=day&d=%s"%s>Día</a><a href="/log/states?r=week&d=%s"%s>Semana</a>%s</div>') % (
            r, prev_d, (min(day, today)).isoformat(), ' class="on"' if r == "day" else "", day.isoformat(),
            ' class="on"' if r == "week" else "",
            '<a class="nav" href="/log/states?r=%s&d=%s" aria-label="Siguiente">→</a>' % (r, next_d.isoformat())
            if next_d <= today else '<a class="nav" aria-disabled="true" style="opacity:.35">→</a>')
        sub = "hoy" if r == "day" and day == today else ("este día" if r == "day" else "esta semana")
        h = ['<div class="grid">']
        for k, label in (("asleep", "Dormido"), ("online", "En línea")):
            h.append(stat(label, num(tot.get(k, 0) / span * 100, 0), "%", sub))
        h.append(stat("Conduciendo", dur(tot.get("driving", 0) / 60), "", sub))
        h.append(stat("Cargando", dur(tot.get("charging", 0) / 60), "", sub))
        lanes = [k for k in ("driving", "charging", "online", "asleep", "offline")]
        h.append('<section class="p c12"><div class="ch mh"><h2>%s</h2>%s</div>%s<div class="legend-row">%s</div></section>' % (
            e(title), nav, cfg("timeline", {"segments": s["segments"], "from": t0, "to": t1, "now": time.time(),
                                            "colors": colors, "labels": labels, "height": 68, "lanes": lanes,
                                            "marks": [{"t": w["t"], "kind": w["kind"], "label": w["why"]} for w in wakes]}),
            "".join('<span><i style="background:%s"></i>%s</span>' % (colors[k], labels[k]) for k in colors)))
        WK = {"se": ("#ff0000", "SentryEye"), "drive": ("var(--s1)", "Viaje"), "charge": ("var(--s2)", "Carga"),
              "other": ("#e8e8ea", "Otro")}
        if wakes:
            h.append(panel("Despertares (%d)" % len(wakes), table(["Hora", "Por qué se despertó"], [[
                dt(w["t"]), '<span class="wk"><i style="background:%s"></i>%s</span>' % (WK[w["kind"]][0], e(w["why"]))]
                for w in reversed(wakes)]) + '<p class="note">En la barra de arriba, cada despertar lleva una marca: '
                '<b style="color:#ff0000">roja</b> si SentryEye mandó una orden en ese momento, azul si fue para conducir, '
                'naranja si fue para cargar y <b>blanca</b> si no fue SentryEye (el propio coche, la app de Tesla, el móvil '
                'como llave cerca del coche u otra aplicación con acceso al coche).</p>', "c12"))
        h.append(panel("Cambios de estado", table(["Estado", "Desde", "Hasta", "#Duración"],
                                                 [[labels.get(g["state"], g["state"]), dt(g["s"]), dt(g["e"]),
                                                   dur((g["e"] - g["s"]) / 60)] for g in reversed(base[-80:])])
                       if base else '<div class="empty">Sin cambios de estado en este periodo.</div>', "c12"))
        h.append("</div>")
        return "Estados", "".join(h), "states"

    def wakes(self, base, segs):
        """Cada vez que el coche pasa de dormido o sin conexión a en línea, y por qué: una orden de SentryEye (con su
        origen), un viaje, una carga u otra causa ajena a SentryEye."""
        out = []
        base = sorted(base, key=lambda g: g["s"])
        for prev, g in zip(base, base[1:]):
            if g["state"] != "online" or prev["state"] not in ("asleep", "offline"):
                continue
            w = g["s"]
            cmds = self.b.events.between(w - 120, w + 240, "COMMAND")
            from . import tesla as _t
            calls = [c for c in list(_t.API_LOG) if c["wakes"] and w - 180 <= c["ts"] <= w + 30]
            if calls and not cmds:
                why, kind = "SentryEye: %s" % calls[-1]["what"], "se"
            elif cmds:
                c = cmds[0]
                why = "SentryEye: %s · %s" % (c["title"].replace("Orden: ", ""), c["detail"][:1].lower() + c["detail"][1:])
                kind = "se"
            elif any(x["state"] == "driving" and -60 <= x["s"] - w <= 900 for x in segs):
                why, kind = "Para conducir (empezó un viaje)", "drive"
            elif any(x["state"] == "charging" and -60 <= x["s"] - w <= 900 for x in segs):
                why, kind = "Para cargar", "charge"
            else:
                why, kind = ("No fue SentryEye (no pidió nada a Tesla que pueda despertarlo): el propio coche, la app de Tesla, "
                             "el móvil como llave u otra aplicación con acceso a tu cuenta"), "other"
            out.append({"t": w, "kind": kind, "why": why})
        return out

    # ---- Software ----
    def updates(self, car, rest, q):
        rows = stats.updates(self.lb, car)
        body = panel("Versiones instaladas", table(["Versión", "Instalada", "#Días en uso"],
                                                  [["<b>%s</b>" % e(r["version"] or "—"), dt(r["start_ts"], True), num(r["days"], 0)]
                                                   for r in rows]))
        return "Software", '<div class="grid">%s</div>' % body, "updates"

    # ---- Consultar: trayectos por años, meses o días ----
    def query(self, car, rest, q):
        g = q.get("g", ["month"])[0]
        g = g if g in ("year", "month", "day", "trips", "range") else "month"
        now = time.localtime()
        years = stats.query_years(self.lb, car)

        def iv(k, lo, hi, default):
            v = q.get(k, [""])[0]
            return int(v) if v.isdigit() and lo <= int(v) <= hi else default
        y = iv("y", 2000, 2100, int(years[0]) if years else now.tm_year)
        m = iv("m", 1, 12, now.tm_mon if y == now.tm_year else 12)
        day = q.get("d", [""])[0]
        MES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre",
               "Noviembre", "Diciembre"]
        DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

        def link(**kw):
            return "/log/query?" + urllib.parse.urlencode(kw)
        tabs = '<nav class="seg" aria-label="Agrupar">%s</nav>' % "".join(
            '<a href="%s" class="%s">%s</a>' % (link(g=k, y=y, m=m), "on" if (g == k or (g == "trips" and k == "day")) else "", lab)
            for k, lab in (("year", "Años"), ("month", "Meses"), ("day", "Días")))
        if g == "range":
            tabs = tabs.replace(' class="on"', ' class=""')
        h = ['<div class="grid">']
        crumbs = ['<a href="%s">Todos los años</a>' % link(g="year")]

        def pdate(v):
            try:
                return time.strptime(v, "%Y-%m-%d")
            except (TypeError, ValueError):
                return None
        f_s, t_s = q.get("from", [""])[0], q.get("to", [""])[0]
        if not (pdate(f_s) and pdate(t_s)):
            t_s = time.strftime("%Y-%m-%d")
            f_s = time.strftime("%Y-%m-%d", time.localtime(time.time() - 6 * 86400))
        search = ('<form class="q-search" method="get" action="/log/query" role="search"><input type="hidden" name="g" value="range">'
                  '<label>Desde<input type="date" name="from" value="%s" required></label>'
                  '<label>Hasta<input type="date" name="to" value="%s" required></label>'
                  '<button class="q-go" aria-label="Buscar en estas fechas" title="Buscar">%s</button></form>' % (
                      f_s, t_s, icon("search")))

        if g == "range" and pdate(f_s) and pdate(t_s):
            a, b = time.mktime(pdate(f_s)), time.mktime(pdate(t_s)) + 86400
            if b <= a:
                a, b = b - 86400, a + 86400
                f_s, t_s = t_s, f_s
            b = min(b, a + 3 * 366 * 86400)
            crumbs.append("Del %s al %s" % (dt(a).split(" ·")[0], dt(b - 1).split(" ·")[0]))
            rows = stats.drives_between(self.lb, car, a, b)
            chs = stats.charges_between(self.lb, car, a, b)
            km = sum(r["distance"] or 0 for r in rows)
            kwh = sum(r["energy"] or 0 for r in rows)
            cost = [c["cost"] for c in chs if c["cost"] is not None]
            h.append(stat("Trayectos", num(len(rows), 0), "", "", "c3"))
            h.append(stat("Distancia", num(km, 1), "km", "", "c3"))
            h.append(stat("Consumo", num(kwh * 1000 / km, 0) if km > 1 and kwh else "—", "Wh/km",
                          "%s kWh" % num(kwh, 1), "c3"))
            h.append(stat("Cargas", num(len(chs), 0), "", "%s kWh · %s" % (num(sum(c["energy"] or 0 for c in chs), 1),
                                                                         euro(sum(cost)) if cost else "sin coste"), "c3"))
            # mapa: rutas, inicio/fin de cada trayecto y cargas
            routes, markers, kinds = [], [], set()
            ids = [r["id"] for r in rows][-120:]
            for did in ids:
                pts = self.lb.q("SELECT lat, lon FROM positions WHERE drive_id=? AND lat IS NOT NULL ORDER BY ts", (did,))
                if len(pts) > 1:
                    step = max(1, len(pts) // 200)
                    routes.append([[x["lat"], x["lon"]] for x in pts[::step]] + [[pts[-1]["lat"], pts[-1]["lon"]]])
            places = {}
            for r in rows:
                d = self.lb.one("SELECT start_lat, start_lon, end_lat, end_lon FROM drives WHERE id=?", (r["id"],))
                for nm, la, lo in ((r["from"], d["start_lat"], d["start_lon"]), (r["to"], d["end_lat"], d["end_lon"])):
                    if la is None:
                        continue
                    pl = places.setdefault(nm, {"n": 0, "lat": la, "lon": lo, "last": 0})
                    pl["n"] += 1
                    pl["last"] = max(pl["last"], r["end"] or r["start"])
            for nm, pl in places.items():
                markers.append({"lat": pl["lat"], "lon": pl["lon"], "kind": "pin", "title": "%s (%d)" % (nm, pl["n"])})
            for c in chs:
                if c["lat"] is not None:
                    kinds.add(c["kind"])
                    markers.append(charge_marker(c["lat"], c["lon"], c["kind"], "%s · %s · %s kWh" % (
                        c["place"], c["type"], num(c["energy"], 1))))
            markers.sort(key=lambda m: 2 if m.get("bolt") else 1 if m.get("color") else 0)
            if routes or markers:
                layer = self.map_pref("map_query")
                h.append('<section class="p c12"><div class="ch mh"><h2>Ubicaciones</h2>%s</div>%s%s</section>' % (
                    map_selector("map-query", "map_query", layer),
                    cfg("map", {"routes": routes, "markers": markers, "layer": layer}, "te-map tall").replace(
                        '<div class="te-map tall"', '<div id="map-query" class="te-map tall"', 1),
                    '<div class="legend-row"><span><i style="background:#6b7280;border-radius:50%%"></i>Lugares</span>'
                    '<span><i style="background:var(--blue)"></i>Trayectos</span></div>%s' % (charge_legend(kinds) if kinds else "")))
            trs = [[dt(r["start"]), '%s<div class="m">→ %s</div>' % (e(r["from"]), e(r["to"])), dur(r["duration"]),
                    num(r["distance"], 1), num(r["energy"], 1), num(r["wh_km"], 0),
                    "%s → %s" % (num(r["soc_start"], 0), num(r["soc_end"], 0))] for r in reversed(rows)]
            h.append(panel("Trayectos", table(["Fecha", "Ruta", "Duración", "#km", "#kWh", "#Wh/km", "#Batería %"], trs,
                                              ["/log/drive/%d" % r["id"] for r in reversed(rows)]), "c12"))
            pl_rows = sorted(places.items(), key=lambda kv: -kv[1]["n"])
            h.append(panel("Lugares", table(["Lugar", "#Veces", "Última vez"], [
                [e(nm), num(pl["n"], 0), dt(pl["last"])] for nm, pl in pl_rows]), "c6"))
            h.append(panel("Cargas", table(["Fecha", "Lugar", "Tipo", "#kWh", "#Coste"], [
                [dt(c["start"]), e(c["place"]), ctype(c["kind"], c["type"]), num(c["energy"], 1), euro(c["cost"])]
                for c in reversed(chs)], ["/log/charge/%d" % c["id"] for c in reversed(chs)]), "c6"))
        elif g == "trips" and len(day) == 10 and day[:4].isdigit():
            t = time.strptime(day, "%Y-%m-%d")
            y, m = t.tm_year, t.tm_mon
            crumbs += ['<a href="%s">%d</a>' % (link(g="month", y=y), y), '<a href="%s">%s</a>' % (link(g="day", y=y, m=m), MES[m - 1]),
                       "%s %d" % (DIAS[t.tm_wday].capitalize(), t.tm_mday)]
            rows = stats.drives_of_day(self.lb, car, day)
            tot_km = sum(r["distance"] or 0 for r in rows)
            tot_kwh = sum(r["energy"] or 0 for r in rows)
            h.append(stat("Trayectos", num(len(rows), 0), "", "", "c3"))
            h.append(stat("Distancia", num(tot_km, 1), "km", "", "c3"))
            h.append(stat("Energía", num(tot_kwh, 1), "kWh", "", "c3"))
            h.append(stat("Consumo", num(tot_kwh * 1000 / tot_km, 0) if tot_km > 1 and tot_kwh else "—", "Wh/km", "", "c3"))
            trs = [["%s → %s" % (time.strftime("%H:%M", time.localtime(r["start"])),
                                time.strftime("%H:%M", time.localtime(r["end"])) if r["end"] else "—"),
                    '%s<div class="m">→ %s</div>' % (e(r["from"]), e(r["to"])), dur(r["duration"]), num(r["distance"], 1),
                    num(r["energy"], 1), num(r["wh_km"], 0), "%s → %s" % (num(r["soc_start"], 0), num(r["soc_end"], 0)),
                    num(r["speed_max"], 0)] for r in rows]
            h.append(panel("Trayectos del día", table(["Hora", "Ruta", "Duración", "#km", "#kWh", "#Wh/km", "#Batería %",
                                                        "#Vel. máx"], trs, ["/log/drive/%d" % r["id"] for r in rows]), "c12"))
        else:
            rows = stats.query_periods(self.lb, car, g, y, m)
            if g == "year":
                label = lambda k: k
                nxt = lambda k: link(g="month", y=k)
                title = "Por años"
            elif g == "month":
                crumbs.append(str(y))
                label = lambda k: "%s %s" % (MES[int(k[5:]) - 1], k[:4])
                nxt = lambda k: link(g="day", y=k[:4], m=int(k[5:]))
                title = "Meses de %d" % y
            else:
                crumbs += ['<a href="%s">%d</a>' % (link(g="month", y=y), y), MES[m - 1]]

                def label(k):
                    t = time.strptime(k, "%Y-%m-%d")
                    return "%s %d" % (DIAS[t.tm_wday].capitalize(), t.tm_mday)
                nxt = lambda k: link(g="trips", d=k)
                title = "Días de %s %d" % (MES[m - 1].lower(), y)
            # selectores de año / mes
            sel = ""
            if g in ("month", "day"):
                yopts = "".join('<option value="%s"%s>%s</option>' % (x, " selected" if int(x) == y else "", x) for x in years) \
                    or '<option>%d</option>' % y
                mopts = "".join('<option value="%d"%s>%s</option>' % (i + 1, " selected" if i + 1 == m else "", MES[i])
                                for i in range(12)) if g == "day" else ""
                sel = ('<form class="inl q-sel" method="get"><input type="hidden" name="g" value="%s">'
                       '<select name="y" aria-label="Año" onchange="this.form.submit()">%s</select>%s</form>' % (
                           g, yopts, '<select name="m" aria-label="Mes" onchange="this.form.submit()">%s</select>' % mopts if mopts else ""))
            km = sum(r["km"] for r in rows)
            kwh = sum(r["kwh"] for r in rows)
            h.append(stat("Trayectos", num(sum(r["trips"] for r in rows), 0), "", "", "c3"))
            h.append(stat("Distancia", num(km, 0), "km", "", "c3"))
            h.append(stat("Energía consumida", num(kwh, 0), "kWh", "", "c3"))
            h.append(stat("Consumo medio", num(kwh * 1000 / km, 0) if km > 1 and kwh else "—", "Wh/km", "", "c3"))
            if rows:
                ch = list(reversed(rows))
                h.append(panel("Kilómetros", cfg("bars", {"labels": [label(r["key"]) if g != "day" else r["key"][8:] for r in ch],
                                                          "series": [{"name": "km", "data": [round(r["km"]) for r in ch]}],
                                                          "unit": "km"}), "c12"))
            trs = [["<b>%s</b>" % e(label(r["key"])), num(r["trips"], 0), num(r["km"], 1), num(r["kwh"], 1), num(r["wh_km"], 0),
                    dur(r["min"]), num(r["vmax"], 0), num(r["charges"], 0), num(r["kwh_added"], 1), euro(r["cost"])] for r in rows]
            h.append('<section class="p c12"><div class="ch"><h2>%s</h2><span class="grow"></span>%s</div>%s</section>' % (
                e(title), sel, table(["Periodo", "#Trayectos", "#km", "#kWh", "#Wh/km", "Tiempo", "#Vel. máx", "#Cargas",
                                      "#kWh cargados", "#Coste"], trs, [nxt(r["key"]) for r in rows])))
        h.append("</div>")
        body = '%s<nav class="crumbs">%s</nav>%s' % (search, " › ".join(crumbs), "".join(h))
        return "Consultar", body, "query", tabs

    # ---- Mantenimiento ----
    def maint_page(self, car, rest, q):
        from . import service as sv
        S = self.b.service
        odo = S.odometer()
        edit_id = q.get("edit", [""])[0]
        items = S.items()

        def km(v):
            return "—" if v is None else num(v, 0) + " km"

        def form(it=None):
            it = it or {}
            action = "/log/maint/edit" if it.get("id") else "/log/maint/add"
            return ('<form class="mt-form" method="post" action="%s" autocomplete="off">%s'
                    '<div class="mt-f wide"><label>Tarea</label><input type="text" name="name" list="mt-sug" required maxlength="60" '
                    'value="%s" placeholder="Cambio de aceite"></div>'
                    '<div class="mt-f"><label>Cada (km)</label><input type="number" name="every_km" min="100" step="1" value="%s" '
                    'placeholder="10000"></div>'
                    '<div class="mt-f"><label>Última vez a los (km)</label><input type="number" name="last_km" min="0" step="1" '
                    'value="%s" placeholder="%s"></div>'
                    '<div class="mt-f"><label>Fecha de caducidad</label><input type="date" name="due_date" value="%s"></div>'
                    '<div class="mt-f"><label>Repetir cada (meses)</label><input type="number" name="every_months" min="1" max="120" '
                    'step="1" value="%s" placeholder="—"></div>'
                    '<div class="mt-f"><label>Avisar antes (km)</label><input type="number" name="warn_km" min="0" step="1" value="%s"></div>'
                    '<div class="mt-f"><label>Avisar antes (días)</label><input type="number" name="warn_days" min="0" max="365" step="1" '
                    'value="%s"></div>'
                    '<div class="mt-f wide"><label>Notas</label><input type="text" name="notes" maxlength="300" value="%s" '
                    'placeholder="Taller, referencia, precio…"></div>'
                    '<div class="mt-f wide mt-b"><button class="btn pri">%s</button>%s</div></form>' % (
                        action, '<input type="hidden" name="id" value="%s">' % e(it["id"], quote=True) if it.get("id") else "",
                        e(it.get("name") or "", quote=True), it.get("every_km") or "", "" if it.get("last_km") is None else it["last_km"],
                        ("%d (hoy)" % round(odo)) if odo is not None else "", it.get("due_date") or "", it.get("every_months") or "",
                        it.get("warn_km") or sv.DEFAULT_WARN_KM,
                        it.get("warn_days") if it.get("warn_days") is not None else sv.DEFAULT_WARN_DAYS,
                        e(it.get("notes") or "", quote=True), "Guardar cambios" if it.get("id") else "Añadir tarea",
                        '<a class="btn" href="/log/maint">Cancelar</a>' if it.get("id") else ""))
        cards = []
        order = {"late": 0, "soon": 1, "ok": 2}
        for it in sorted(items, key=lambda i: (order[S.status(i, odo)["state"]], i["name"].lower())):
            st = S.status(it, odo)
            pill = {"late": '<span class="mt-st late">Vencido</span>', "soon": '<span class="mt-st soon">Revise</span>',
                    "ok": '<span class="mt-st ok">Al día</span>'}[st["state"]]
            lines = []
            if st["next_km"] is not None:
                lines.append("Cada %s · toca a los <b>%s</b> · %s" % (
                    km(it["every_km"]), km(st["next_km"]),
                    ("faltan <b>%s</b>" % km(st["left_km"]) if st["left_km"] > 0 else "<b>pasado de %s</b>" % km(-st["left_km"]))
                    if st["left_km"] is not None else "kilometraje desconocido"))
            if st["due"]:
                d = st["left_days"]
                lines.append("Caduca el <b>%s</b> · %s%s" % (
                    st["due"].strftime("%d/%m/%Y"),
                    "hoy" if d == 0 else ("en %d días" % d if d > 0 else "<b>caducó hace %d días</b>" % -d),
                    " · se repite cada %d meses" % it["every_months"] if it.get("every_months") else ""))
            hist = it.get("history") or []
            if hist:
                lines.append("Última vez hecho: %s%s" % (
                    datetime_es(hist[-1]["date"]), (" a los " + km(hist[-1]["km"])) if hist[-1].get("km") is not None else ""))
            if it.get("notes"):
                lines.append(e(it["notes"]))
            bar = ('<div class="mt-bar %s"><i style="width:%d%%"></i></div>' % (st["state"], round(st["pct"] * 100))
                   if st["pct"] is not None else "")
            cards.append(
                '<div class="mt-item %s"><div class="mt-h"><i class="mt-ic">%s</i><div class="mt-t"><b>%s</b>%s</div>%s</div>'
                '%s<div class="mt-l">%s</div><div class="mt-a">'
                '<form method="post" action="/log/maint/done" class="mt-done"><input type="hidden" name="id" value="%s">'
                '<input type="number" name="km" min="0" step="1" placeholder="%s" aria-label="Kilometraje al hacerlo">'
                '<button class="btn sm pri">Hecho</button></form>'
                '<a class="btn sm" href="/log/maint?edit=%s">Editar</a>'
                '<form method="post" action="/log/maint/delete" onsubmit="return confirm(\'¿Borrar «%s»?\')">'
                '<input type="hidden" name="id" value="%s"><button class="u-del" aria-label="Borrar">%s</button></form>'
                '</div>%s</div>' % (
                    st["state"], WRENCH_IMG, e(it["name"]), pill, "", bar, "<br>".join(lines), e(it["id"], quote=True),
                    ("%d" % round(odo)) if odo is not None else "km", e(it["id"], quote=True), e(it["name"], quote=True),
                    e(it["id"], quote=True), icon("trash"), form(it) if it["id"] == edit_id else ""))
        top = ('<div class="grid">%s%s%s</div>' % (
            stat("Kilometraje actual", num(odo, 0) if odo is not None else "—", "km", "el que marca el coche", "c4"),
            stat("Tareas", num(len(items), 0), "", "programadas", "c4"),
            stat("Avisos", num(len(S.pending(odo)), 0), "", "pendientes de revisar", "c4")))
        body = (top + '<div class="grid" style="margin-top:16px">%s%s%s</div>' % (
            panel("Tareas de mantenimiento", '<div class="mt-list">%s</div>' % "".join(cards) if cards else
                  '<div class="empty">Aún no hay tareas. Añade la primera abajo (por ejemplo, el cambio de aceite cada 10.000 km).</div>',
                  "c12"),
            panel("Añadir tarea", form() + '<datalist id="mt-sug">%s</datalist>' % "".join(
                '<option value="%s">' % e(x, quote=True) for x in sv.SUGGESTIONS) +
                  '<p class="note">Cuando a una tarea le falten los km de antelación (100 por defecto) o lleguen los días de antelación '
                  'de su fecha de caducidad, recibirás el aviso «Mantenimiento: revise avisos» en el móvil y en LIVE. '
                  'Al pulsar «Hecho» empieza el siguiente periodo desde el kilometraje de hoy.</p>', "c12"), ""))
        return "Mantenimiento", body, "maint"

    def maint_post(self, path, form):
        from .service import ServiceError
        S = self.b.service
        act = path.rsplit("/", 1)[-1]
        try:
            if act == "add":
                it = S.add(form)
                return "ok", "Tarea «%s» añadida." % it["name"]
            if act == "edit":
                it = S.edit(form.get("id", ""), form)
                return "ok", "Tarea «%s» guardada." % it["name"]
            if act == "done":
                it = S.done(form.get("id", ""), form.get("km"))
                return "ok", "«%s» hecho: empieza un periodo nuevo." % it["name"]
            if act == "delete":
                S.delete(form.get("id", ""))
                return "ok", "Tarea borrada."
        except ServiceError as ex:
            return "err", str(ex)
        return "err", "Acción desconocida"

    # ---- Usuarios (solo administrador) ----
    def users_page(self, car, rest, q):
        U = self.users
        me = (self.user or {}).get("name")
        roles = (("admin", "Administrador"), ("user", "Usuario"))
        rows = []
        for u in U.list():
            sel = "".join('<option value="%s"%s>%s</option>' % (k, " selected" if u["role"] == k else "", v) for k, v in roles)
            state = []
            if u.get("must_change"):
                state.append('<span class="u-tag w">Debe cambiar la contraseña</span>')
            if u["name"] == me:
                state.append('<span class="u-tag">Tú</span>')
            last = ("último acceso " + dt(u["last_login"])) if u.get("last_login") else "nunca ha entrado"
            mine = u["name"] == me
            if mine:
                pw_html = '<a class="btn sm" href="/password">Cambiar contraseña</a>'
            else:
                pw_html = ('<details class="u-reset"><summary class="btn sm">Cambiar contraseña</summary>'
                           '<form method="post" action="/log/users/reset"><input type="hidden" name="user" value="%s">'
                           '<input type="password" name="password" placeholder="Contraseña nueva" minlength="8" required '
                           'autocomplete="new-password"><label class="u-force"><input type="checkbox" name="force" value="1" checked>'
                           ' Pedir que la cambie al entrar</label><button class="btn sm pri">Guardar</button></form></details>'
                           % e(u["name"], quote=True))
            rows.append(
                '<div class="u-row"><i class="u-ic%s">%s</i><div class="u-tx"><b>%s</b>%s<span>%s · %s</span></div>'
                '<div class="u-act">'
                '<form method="post" action="/log/users/role"><input type="hidden" name="user" value="%s">'
                '<select name="role" aria-label="Categoría" onchange="this.form.submit()"%s>%s</select></form>'
                '%s'
                '<form method="post" action="/log/users/delete" onsubmit="return confirm(\'¿Eliminar el usuario %s?\')">'
                '<input type="hidden" name="user" value="%s"><button class="u-del" aria-label="Eliminar %s"%s>%s</button></form>'
                '</div></div>' % (
                    " adm" if u["role"] == "admin" else "", icon("users" if u["role"] == "admin" else "user"), e(u["name"]),
                    "".join(state), "Administrador" if u["role"] == "admin" else "Usuario", e(last),
                    e(u["name"], quote=True), " disabled" if mine else "", sel, pw_html,
                    e(u["name"], quote=True), e(u["name"], quote=True), e(u["name"], quote=True),
                    " disabled" if mine else "", icon("trash")))
        add = ('<form class="u-add" method="post" action="/log/users/add" autocomplete="off">'
               '<div><label for="nu">Usuario</label><input id="nu" type="text" name="user" required minlength="3" maxlength="32" '
               'autocapitalize="off" spellcheck="false" placeholder="p. ej. maria"></div>'
               '<div><label for="np">Contraseña temporal</label><input id="np" type="password" name="password" required minlength="8" '
               'autocomplete="new-password" placeholder="Mínimo 8 caracteres"></div>'
               '<div><label for="nr">Categoría</label><select id="nr" name="role"><option value="user">Usuario</option>'
               '<option value="admin">Administrador</option></select></div>'
               '<button class="btn pri">Añadir usuario</button></form>'
               '<p class="note">El usuario nuevo tendrá que cambiar la contraseña la primera vez que entre.</p>')
        body = ('<div class="grid">%s%s%s</div>' % (
            panel("%d %s" % (len(rows), "usuario" if len(rows) == 1 else "usuarios"), '<div class="u-list">%s</div>' % "".join(rows), "c12"),
            panel("Añadir usuario", add, "c12"),
            panel("Qué puede hacer cada categoría",
                  '<div class="u-help"><div><b>Administrador</b><span>Todo: LIVE, avisos, diario, consultas, ajustes, '
                  'servidor y usuarios.</span></div><div><b>Usuario</b><span>LIVE, avisos, '
                  'diario y consultas. No ve Ajustes, Servidor ni Usuarios.</span></div></div>', "c12")))
        return "Usuarios", body, "users"

    # ---- Ajustes del diario (solo administrador) ----
    def settings(self, car, rest, q):
        s = self.b.settings
        imp = self.b.importer
        st = imp.status
        h = ['<div class="grid">']
        h.append(panel("Solo monitorización",
                       '<p class="note">SentryEye solo recibe la telemetría que el coche envía por su cuenta y avisa. '
                       'No envía órdenes al coche ni lo despierta.</p>', "c12"))
        h.append(self.alerts_panel())
        # Mapa y autonomía de LIVE
        mt = self.b.settings.get("map_tiles") or "google"
        rm = self.b.settings.get("range_mode") or "typical"
        live = self.b.recorder.live(self.b.settings.get("vin")) if self.b.settings.get("vin") else {}
        def opt(v, cur, label):
            return '<option value="%s"%s>%s</option>' % (v, " selected" if v == cur else "", label)
        h.append(panel("Pantalla LIVE: mapa y autonomía",
                       '<form class="inl" method="post" action="/log/settings/live">'
                       '<div><label>Mapa de Ubicación</label><select name="map_tiles">%s%s</select></div>'
                       '<div><label>Autonomía en km</label><select name="range_mode">%s%s</select></div>'
                       '<button class="btn pri">Guardar</button></form>'
                       '<p class="note">Google Maps (mapa con tráfico y, con el botón del globo, satélite). '
                       'No es la API oficial: Google puede cambiarlas o limitarlas. Ahora mismo el coche marca %s km típicos y %s km '
                       'nominales; elige la que coincida con la pantalla del coche.</p>' % (
                           opt("google", mt, "Google Maps"), opt("osm", mt, "OpenStreetMap"),
                           opt("typical", rm, "Típica (como el coche)"), opt("rated", rm, "Nominal"),
                           num(live.get("ideal_km"), 0), num(live.get("rated_km"), 0)), "c12"))
        # Mapas de Apple
        mk = s.get("mapkit_token")
        h.append(panel("Mapas de Apple (Cargas y Mapa y lugares)",
                       '<form class="inl" method="post" action="/log/settings/mapkit">'
                       '<div style="flex:1;min-width:240px"><label>Token de MapKit JS</label>'
                       '<input type="password" name="token" style="width:100%%" autocomplete="off" placeholder="%s"></div>'
                       '<button class="btn pri">Guardar</button>%s</form>'
                       '<p class="note">Google Maps y Google Satélite funcionan sin nada más. Para Mapas de Apple, Apple exige un token: '
                       'en developer.apple.com (cuenta de Apple Developer) → Certificates, Identifiers &amp; Profiles → crea un '
                       '<b>Maps ID</b> y una <b>clave de MapKit JS</b>, y genera con ella un token limitado a tu dominio '
                       '(<code>https://%s</code>). Pégalo aquí.</p>' % (
                           "•••••• (guardado; déjalo vacío para no cambiarlo)" if mk else "eyJ… (token JWT)",
                           '<button class="btn" name="clear" value="1">Quitar</button>' if mk else "", e(self.b.hostname or "tu-dominio")),
                       "c12"))
        # Precios
        h.append(panel("Precios para calcular el coste de las cargas",
                       '<form class="inl" method="post" action="/log/settings/prices">'
                       '<div><label>Carga AC (casa u otros) · €/kWh</label><input type="number" step="0.001" min="0" name="price_ac" value="%s"></div>'
                       '<div><label>Carga rápida DC · €/kWh</label><input type="number" step="0.001" min="0" name="price_dc" value="%s"></div>'
                       '<button class="btn pri">Guardar</button></form><p style="color:var(--dim);font-size:12px">'
                       'Si una carga ocurre dentro de un lugar con precio propio (abajo), se usa el de ese lugar.</p>'
                       % (e(str(s.get("price_ac") or "")), e(str(s.get("price_dc") or ""))), "c12"))
        # Lugares (geocercas)
        gf = self.lb.q("SELECT * FROM geofences ORDER BY name")
        rows = [[e(g["name"] or ""), "%.5f, %.5f" % (g["lat"], g["lon"]), num(g["radius"], 0), euro(g["cost_per_kwh"]).replace(" €", " €/kWh"),
                 '<form method="post" action="/log/settings/geofence_del" style="margin:0"><input type="hidden" name="id" value="%d">'
                 '<button class="btn">Borrar</button></form>' % g["id"]] for g in gf]
        live = {}
        vin = s.get("vin")
        if vin:
            live = self.b.recorder.live(vin)
        h.append(panel("Lugares con nombre (geocercas)", table(["Nombre", "Coordenadas", "#Radio m", "#Precio", ""], rows) +
                       '<form class="inl" method="post" action="/log/settings/geofence" style="margin-top:12px">'
                       '<div><label>Nombre</label><input type="text" name="name" placeholder="Casa" required></div>'
                       '<div><label>Latitud</label><input type="text" name="lat" value="%s" required></div>'
                       '<div><label>Longitud</label><input type="text" name="lon" value="%s" required></div>'
                       '<div><label>Radio (m)</label><input type="number" name="radius" value="60"></div>'
                       '<div><label>Precio €/kWh (opcional)</label><input type="number" step="0.001" name="price"></div>'
                       '<button class="btn pri">Añadir</button></form><p style="color:var(--dim);font-size:12px">%s</p>'
                       % (live.get("lat", "") if live.get("lat") is not None else "",
                          live.get("lon", "") if live.get("lon") is not None else "",
                          "Las coordenadas vienen rellenas con la posición actual del coche." if live.get("lat") is not None else ""),
                       "c12"))
        # Importación
        files = imp.files()
        if st.get("state") == "running":
            imp_html = ('<meta http-equiv="refresh" content="3"><p><b>Importando %s…</b> %s</p>'
                        '<div class="prog"><i style="width:%s%%"></i></div>' % (e(st.get("file", "")), e(st.get("phase", "")),
                                                                            st.get("pct", 0)))
        else:
            if st.get("state") == "done":
                imp_html = '<div class="flash ok">Importación terminada: %s</div>' % e(
                    ", ".join("%s %s" % (num(v, 0), k) for k, v in st.get("summary", {}).items()))
            elif st.get("state") == "error":
                imp_html = '<div class="flash err">Error en la importación: %s</div>' % e(st.get("error", ""))
            else:
                imp_html = ""
            if files:
                opts = "".join('<option value="%s">%s · %s MB · %s</option>' % (e(f["name"]), e(f["name"]), num(f["size"] / 1e6, 1),
                                                                                 dt(f["mtime"], True)) for f in files)
                imp_html += ('<form class="inl" method="post" action="/log/settings/import"><div><label>Copia del histórico</label>'
                             '<select name="file">%s</select></div><button class="btn pri">Importar histórico</button></form>' % opts)
            else:
                imp_html += '<p>No hay ninguna copia en la carpeta <code>data/import</code>.</p>'
        n = self.lb.one("SELECT (SELECT COUNT(*) FROM drives WHERE source='importado') d,"
                        " (SELECT COUNT(*) FROM charging_processes WHERE source='importado') c")
        h.append(panel("Importar histórico anterior", imp_html +
                       '<ol style="color:var(--mut);padding-left:18px;margin:12px 0 0">'
                       '<li>En DSM: <b>Panel de control → Programador de tareas → Crear → Tarea activada → '
                       'Script definido por el usuario</b>. Usuario: <b>root</b>. En «Configuración de tarea» pega '
                       '(cambia lo que va entre &lt; &gt; por el contenedor de PostgreSQL de tu programa anterior, su usuario y su base de datos; los ves en Container Manager):<br>'
                       '<code>docker exec &lt;contenedor-postgres&gt; pg_dump -U &lt;usuario&gt; &lt;base-de-datos&gt; &gt; '
                       '/volume1/docker/centryeye-server/data/import/historico.bck</code></li>'
                       '<li>Guarda la tarea, selecciónala y pulsa <b>Ejecutar</b>. Espera a que termine.</li>'
                       '<li>Recarga esta página: aparecerá <code>historico.bck</code>. Pulsa «Importar histórico».</li></ol>'
                       '<p style="color:var(--dim);font-size:12px">Ya importado: %s viajes y %s cargas. Puedes repetirlo cuando quieras: '
                       'sustituye lo importado antes y nunca duplica lo que SentryEye ya registró.</p>' % (num(n["d"], 0), num(n["c"], 0)),
                       "c12"))
        h.append("</div>")
        return "Ajustes del diario", "".join(h), "settings"

    def alerts_panel(self):
        """Ajustes -> Alertas: qué avisos llegan por la app, Telegram, WhatsApp y llamada."""
        from . import alerts
        r = alerts.routes(self.b.settings)
        cams = getattr(self.b, "cameras", None)
        tg_ok = bool(cams) and cams.config()["telegram"]["enabled"] and bool(cams.config()["telegram"]["token"])
        wa = getattr(self.b, "whatsapp", None)
        wa_ok = bool(wa) and wa.ready()
        call_ok = wa_ok and wa.cfg()["calls"]["enabled"]
        state = {"app": True, "telegram": tg_ok, "whatsapp": wa_ok, "call": call_ok}
        head = "".join('<th class="ac">%s%s</th>' % (e(lb), "" if state[k] else '<small class="off">sin configurar</small>')
                       for k, lb in alerts.CHANNELS)
        rows, group = [], None
        for key, label, grp, _ in alerts.TYPES:
            if grp != group:
                group = grp
                rows.append('<tr class="grp"><td colspan="5">%s</td></tr>' % e(grp))
            rows.append('<tr><td>%s %s</td>%s</tr>' % (alerts.ICON.get(key, ""), e(label), "".join(
                '<td class="ac"><input type="checkbox" name="a_%s_%s" value="1"%s aria-label="%s por %s"></td>'
                % (key, ch, " checked" if r[key][ch] else "", e(label), e(lb)) for ch, lb in alerts.CHANNELS)))
        body = ('<form method="post" action="/log/settings/alerts"><input type="hidden" name="alerts" value="1">'
                '<div class="atw"><table class="alerts-tbl"><thead><tr><th>Aviso</th>%s</tr></thead><tbody>%s</tbody></table></div>'
                '<div class="inl" style="margin-top:12px"><button class="btn pri">Guardar alertas</button>'
                '<button class="btn" name="test" value="1">Enviar aviso de prueba</button></div></form>'
                '<p class="note">Marca por dónde quieres recibir cada aviso. <b>App</b>: notificación en el móvil y el navegador. '
                '<b>Telegram</b>, <b>WhatsApp</b> y <b>Llamada</b> (WhatsApp te llama y, al contestar, te manda el aviso por escrito) '
                'se configuran en <a href="/log/screen#camaras">Cámaras → Configuración → Destinos</a>. Las grabaciones de vídeo '
                'llegan con el vídeo adjunto por Telegram y WhatsApp. Lo de Cámaras se puede cambiar también allí: es la misma '
                'configuración.</p>' % (head, "".join(rows)))
        body = ('<div id="push-here" class="push-here" data-vk="%s"><span class="ph-s">Comprobando las notificaciones de este '
                'ordenador…</span><button type="button" class="btn pri ph-b" hidden>Activar</button></div>'
                % e(self.b.pusher.public_key(), quote=True)) + body
        return panel("Alertas", body, "c12")

    def settings_post(self, path, form):
        s = self.b.settings
        if path.endswith("/alerts"):
            from . import alerts
            data = {k: {ch: bool(form.get("a_%s_%s" % (k, ch))) for ch, _ in alerts.CHANNELS} for k in alerts.TYPE_KEYS}
            alerts.save(s, data)
            if form.get("test"):
                self.b.test_event("panel web (Alertas)")
                return "ok", "Alertas guardadas y aviso de prueba enviado por los canales marcados en «Sistema»."
            return "ok", "Alertas guardadas."
        if path.endswith("/prices"):
            def val(k):
                v = (form.get(k) or "").replace(",", ".").strip()
                return float(v) if v else None
            s.update(price_ac=val("price_ac"), price_dc=val("price_dc"))
            return "ok", "Precios guardados (se aplican a las cargas nuevas)."
        if path.endswith("/geofence"):
            lat = float(form["lat"].replace(",", "."))
            lon = float(form["lon"].replace(",", "."))
            price = (form.get("price") or "").replace(",", ".").strip()
            self.lb.insert("geofences", {"name": form.get("name", "Lugar")[:60], "lat": lat, "lon": lon,
                                         "radius": float(form.get("radius") or 60), "cost_per_kwh": float(price) if price else None,
                                         "source": "manual"})
            return "ok", "Lugar añadido."
        if path.endswith("/geofence_del"):
            self.lb.ex("DELETE FROM geofences WHERE id=?", (int(form.get("id", 0)),))
            return "ok", "Lugar borrado."
        if path.endswith("/live"):
            mt = form.get("map_tiles") if form.get("map_tiles") in ("google", "osm") else "google"
            rm = form.get("range_mode") if form.get("range_mode") in ("typical", "rated") else "typical"
            s.update(map_tiles=mt, range_mode=rm)
            return "ok", "Ajustes de LIVE guardados."
        if path.endswith("/mapkit"):
            if form.get("clear"):
                s.update(mapkit_token=None)
                return "ok", "Token de Mapas de Apple eliminado."
            tok = form.get("token", "").strip()
            if not tok:
                return "err", "Pega el token de MapKit JS."
            if tok.count(".") != 2 or len(tok) > 4096:
                return "err", "Eso no parece un token de MapKit JS (es un JWT: tres bloques separados por puntos)."
            s.update(mapkit_token=tok)
            return "ok", "Token de Mapas de Apple guardado."
        if path.endswith("/pin"):
            return "err", "SentryEye no envía órdenes al coche: no hay PIN de órdenes."
        if path.endswith("/import"):
            self.b.importer.start(form.get("file", ""))
            return "ok", "Importación iniciada."
        return "err", "Acción desconocida"


SIMPLE_BODY = ("<noscript><p style='font-family:sans-serif;padding:20px'>La pantalla simple necesita JavaScript. "
               "<a href='/log/screen'>Volver al menú principal</a></p></noscript>")

SCREEN_BODY = """
<div class="t-app" id="app">
  <aside class="t-side">
    <header class="t-head">
      <div class="t-hrow"><h1 id="name">Mi Tesla</h1></div>
      <div class="t-bat"><span class="t-batic" aria-hidden="true"><i id="batfill"></i></span><b id="rng">—</b><span>km</span><em id="socl"></em></div>
      <div class="t-state" id="state">Conectando…</div>
    </header>
    <nav class="t-menu" aria-label="Secciones">
      <a href="#simple" data-v="simple" class="t-row on" id="r-simple"><i data-ic="carside"></i><div><b>Pantalla</b><span id="m-ctl">Ruta, carga y estado</span></div></a>
      <a href="#ubicacion" data-v="ubicacion" class="t-row"><i data-ic="navarrow"></i><div><b>Ubicación</b><span id="m-loc">&nbsp;</span></div></a>
      <a href="#carga" data-v="carga" class="t-row"><i data-ic="bolt"></i><div><b>Carga</b><span id="m-chg">&nbsp;</span></div></a>
      <a href="#seguridad" data-v="seguridad" class="t-row"><i data-ic="shield"></i><div><b>Seguridad</b><span id="m-sec">&nbsp;</span></div></a>
      <a href="#camaras" data-v="camaras" class="t-row"><i data-ic="camera"></i><div><b>Cámaras</b><span id="m-cam">Grabaciones del Centinela y la dashcam</span></div></a>
      {{DIARY}}
      {{ADMIN}}
    </nav>
    <footer class="t-info">
      <div class="t-model" id="model">MODEL S</div>
      <div class="t-trim" id="trim">&nbsp;</div>
      <p><span id="odo">—</span><br>VIN: <span id="vin">—</span><br>Software: <span id="sw">—</span></p>
      {{ACCT}}
    </footer>
  </aside>{{SIDE_KEEP}}
  <main class="t-main">
    <button class="t-back" id="back" aria-label="Volver al menú"><i data-ic="chevl"></i></button>
    <div class="t-pill" id="upd">Conectando…</div>
    <div class="t-alert" id="alert" hidden></div>

    <section class="t-view t-scr" id="v-simple" aria-label="Pantalla">
      <div class="t-scrbar"><b>Pantalla</b><a class="t-scrfull" href="/log/simple" title="Abrir en pantalla completa">Pantalla completa</a></div>
      <iframe class="t-scrframe" id="scr-frame" title="Pantalla del coche" allow="fullscreen"></iframe>
    </section>

    <section class="t-view t-mapview" id="v-ubicacion" aria-label="Ubicación">
      <div id="map" class="t-map"></div>
      <div class="t-per" id="per" role="group" aria-label="Trayectos realizados">
        <button type="button" data-p="day">Hoy</button><button type="button" data-p="week">Semana</button><button type="button" data-p="month">Mes</button><button type="button" data-p="year">Año</button>
      </div>
      <div class="t-mpill" id="place">Buscando vehículo…</div>
      <div class="t-near" id="near" hidden>
        <div class="t-nh"><b>Cargadores cercanos</b><button id="near-x" aria-label="Cerrar la lista"><i data-ic="close"></i></button></div>
        <div class="t-nl" id="nearl"><p class="t-muted">Buscando cargadores…</p></div>
      </div>
      <div class="t-mctl">
        <button id="m-rec" aria-label="Centrar en el coche" title="Centrar en el coche"><i data-ic="navarrow"></i></button>
        <button id="m-type" aria-label="Satélite o mapa" title="Satélite o mapa"><i data-ic="globe"></i></button>
        <button id="m-zin" aria-label="Acercar">+</button><button id="m-zout" aria-label="Alejar">−</button>
        <button id="m-near" aria-label="Cargadores cercanos" title="Cargadores cercanos"><i data-ic="bolt"></i></button>
      </div>
      <div class="t-mnote" id="mnote" hidden></div>
    </section>

    <section class="t-view" id="v-carga" aria-label="Carga">
      <div class="t-card">
        <div class="t-kmbig"><b id="ch-km">—</b><span>km restantes</span></div>
        <h3 id="ch-lim">Límite de carga: —</h3>
        <p class="t-sub" id="ch-sub">&nbsp;</p>
        <div class="t-slider t-ro-slider"><i id="ch-soc"></i><em id="ch-mark" hidden></em></div>
        <p class="t-sub" id="ch-info">&nbsp;</p>
      </div>
      <a class="t-row t-link" href="/log/charges"><i data-ic="stats"></i><div><b>Estadísticas de carga</b><span>Historial, energía y coste</span></div></a>
      <a class="t-row t-link" href="/log/battery"><i data-ic="battery"></i><div><b>Batería</b><span>Capacidad y degradación</span></div></a>
    </section>

    <section class="t-view cam-view" id="v-camaras" aria-label="Cámaras">
      <div id="cam-root">
        <h2 class="t-h2">Cámaras</h2>
        <div class="cam-top" id="cam-top"></div>
        <div id="cam-body"></div>
        <div class="cam-cfg" id="cam-cfg" hidden></div>
        <div class="cam-fab" id="cam-fab">
          <button type="button" class="cam-cfgb cam-savb" id="cam-savb" hidden>Guardar en la NAS</button>
          <button type="button" class="cam-cfgb cam-usbb" id="cam-usbb" hidden>Lectura USB</button>
          <button type="button" class="cam-cfgb" id="cam-cfgb" hidden>Configuración</button>
        </div>
      </div>
    </section>

    <section class="t-view" id="v-seguridad" aria-label="Seguridad">
      <h2 class="t-h2">Avisos</h2>
      <div class="t-sw big" id="se-push"><i data-ic="bell" class="t-ic"></i><div><b>Avisos en este dispositivo</b><span id="se-push-s">Comprobando…</span></div><button class="t-pbtn" id="se-push-b" hidden>Activar</button><button class="t-pbtn sec" id="se-push-t" hidden>Probar</button></div>
      <button class="t-hbtn t-diag" id="se-diag" type="button" hidden><i data-ic="bell"></i><span>Comprobar avisos y sonido en este dispositivo</span></button>
      <div class="t-hist">
        <button class="t-hbtn" id="se-hist-b" type="button"><span>Ver historial</span><i data-ic="chevd"></i></button>
        <div class="t-histin" id="se-hist" hidden>
          <button class="t-hdel" id="se-hist-all" type="button"><i data-ic="trash"></i><span>Borrar todo</span></button>
          <div class="t-evl" id="se-evl"></div>
        </div>
      </div>
      <div class="t-sw big" id="se-last"><i data-ic="bell" class="t-ic"></i><div><b>Último aviso</b><span id="se-last-s">Sin avisos recientes</span></div></div>
      <p class="t-note">SentryEye solo vigila y avisa: no envía órdenes al coche.</p>
    </section>

    <section class="t-view" id="v-avisos" aria-label="Avisos">
      <h2 class="t-h2">Historial de avisos del Centinela</h2>
      <p class="t-hsub" id="av-sub">&nbsp;</p>
      <div class="t-hist">
        <button class="t-hdel" id="av-all" type="button"><i data-ic="trash"></i><span>Borrar todo</span></button>
        <div class="t-evl" id="av-evl"></div>
      </div>
    </section>

    <section class="t-view" id="v-app" aria-label="Ajustes de la app">
      <h2 class="t-h2">Ajustes de la app</h2>
      <p class="t-hsub" id="app-sub">&nbsp;</p>
      <div class="t-acc" id="app-acc"></div>
    </section>
  </main>
</div>
<div class="t-sheet" id="sheet" hidden><div class="t-sheet-in" id="sheetin" role="dialog" aria-modal="true"></div></div>
<div class="t-toast" id="toast" hidden role="status"></div>
"""
