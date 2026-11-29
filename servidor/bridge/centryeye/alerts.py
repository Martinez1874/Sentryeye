"""Alertas: qué avisos llegan por cada canal (app, Telegram, WhatsApp y llamada de WhatsApp).

Se configura en Ajustes -> Alertas (todas) y en Cámaras -> Configuración -> Alertas (las de cámaras). Las dos
pantallas guardan lo mismo: settings["alerts"] = {tipo: {"app": bool, "telegram": bool, "whatsapp": bool, "call": bool}}.
"""
import logging
import threading
import time

log = logging.getLogger("alertas")

CHANNELS = (("app", "App"), ("telegram", "Telegram"), ("whatsapp", "WhatsApp"), ("call", "Llamada"))

# (tipo, nombre, grupo, valores por defecto app/telegram/whatsapp/llamada)
TYPES = (
    ("amenaza", "Amenazas e intrusiones", "Coche", (1, 1, 1, 1)),
    ("centinela", "Centinela (alertas y cambios)", "Coche", (1, 0, 1, 1)),
    ("alerta_coche", "Avisos del coche (averías, neumáticos…)", "Coche", (1, 0, 1, 1)),
    ("conexion", "Conexión del coche", "Coche", (1, 0, 0, 0)),
    ("uso", "Uso normal (puertas, carga…)", "Coche", (0, 0, 0, 0)),
    ("sistema", "Sistema y mantenimiento", "Coche", (1, 0, 0, 0)),
    ("videos", "Grabaciones nuevas (vídeos)", "Cámaras", (1, 1, 1, 1)),
    ("upload", "Subida de grabaciones", "Cámaras", (0, 0, 1, 0)),
    ("box_conn", "Conexión de la Box Car", "Cámaras", (1, 0, 1, 0)),
    ("temperature", "Temperatura de la Box Car", "Cámaras", (1, 0, 1, 0)),
    ("storage", "Espacio de almacenamiento", "Cámaras", (1, 1, 1, 0)),
    ("errors", "Errores (Box Car y envíos)", "Cámaras", (1, 0, 1, 0)),
)
TYPE_KEYS = tuple(t[0] for t in TYPES)
CAMERA_TYPES = tuple(t[0] for t in TYPES if t[2] == "Cámaras")
BY_TYPE = {"CLIP_SENTRY": "videos", "CLIP_DASHCAM": "videos", "UPLOAD_DONE": "upload", "BOX_ONLINE": "box_conn",
           "BOX_OFFLINE": "box_conn", "BOX_TEMP": "temperature", "BOX_LOW_STORAGE": "storage", "BOX_DISK": "storage",
           "BOX_ERROR": "errors", "SEND_ERROR": "errors"}
ICON = {"amenaza": "🚨", "centinela": "🛡️", "alerta_coche": "⚠️", "conexion": "📶", "uso": "🚗", "sistema": "ℹ️",
        "videos": "🎥", "upload": "📤", "box_conn": "📦", "temperature": "🌡️", "storage": "💾", "errors": "❗"}


def defaults():
    return {k: {c[0]: bool(v[i]) for i, c in enumerate(CHANNELS)} for k, _, _, v in TYPES}


def routes(settings):
    out = defaults()
    for k, v in (settings.get("alerts") or {}).items():
        if k in out and isinstance(v, dict):
            for c, _ in CHANNELS:
                if c in v:
                    out[k][c] = bool(v[c])
    return out


def save(settings, data, only=None):
    """data: {tipo: {canal: bool}}. «only» limita a esos tipos (Cámaras solo guarda los suyos)."""
    cur = routes(settings)
    for k, v in (data or {}).items():
        if k in cur and isinstance(v, dict) and (only is None or k in only):
            for c, _ in CHANNELS:
                cur[k][c] = bool(v.get(c))
    settings.update(alerts=cur)
    return cur


def type_of(ev):
    return BY_TYPE.get(ev.get("type")) or (ev.get("category") if ev.get("category") in TYPE_KEYS else "sistema")


class Router:
    def __init__(self, bridge):
        self.b = bridge

    def route(self, kind, channel):
        return routes(self.b.settings).get(kind, {}).get(channel, False)

    def prepare(self, ev):
        """Antes de guardar el aviso: decide si avisa en la app."""
        kind = type_of(ev)
        ev["alert"] = kind
        if self.b.settings.get("alerts_sentry_only") and ev.get("category") not in ("amenaza", "centinela"):
            ev["silent"] = True   # «Solo avisos del Centinela»: se guarda en el historial pero no avisa por ningún canal
        if ev.get("silent"):
            ev["notify"] = False
        elif ev.get("force"):
            ev["notify"] = True
        else:
            ev["notify"] = self.route(kind, "app")
        return kind

    def dispatch(self, ev):
        """Después de guardarlo: Telegram, WhatsApp y llamada, según Ajustes -> Alertas."""
        if ev.get("silent"):
            return
        kind = ev.get("alert") or type_of(ev)
        r = routes(self.b.settings).get(kind, {})
        if not any(r.get(c) for c in ("telegram", "whatsapp", "call")):
            return
        text = self.text(ev, kind)
        threading.Thread(target=self._send, args=(ev, kind, r, text), daemon=True).start()

    def text(self, ev, kind):
        when = time.strftime("%d/%m %H:%M", time.localtime(ev.get("ts") or time.time()))
        parts = [x for x in (ev.get("zone"), ev.get("detail")) if x]
        return "%s %s · %s\n%s\n%s" % (ICON.get(kind, "🔔"), ev.get("vehicle") or "Tesla", ev.get("title") or "Aviso",
                                       " · ".join(parts), when)

    def _send(self, ev, kind, r, text):
        cams = getattr(self.b, "cameras", None)
        wa = getattr(self.b, "whatsapp", None)
        # las grabaciones las envía Cámaras (aviso con el lugar y luego el vídeo); aquí solo el resto
        if r.get("telegram") and cams and kind != "videos":
            try:
                cams.tg_alert(text)
            except Exception as e:  # noqa
                log.warning("Telegram: %s", e)
        if ev.get("no_wa"):
            return
        if r.get("whatsapp") and wa:
            try:
                wa.alert(text, ev)
            except Exception as e:  # noqa
                log.warning("WhatsApp: %s", e)
        if r.get("call") and wa:
            try:
                wa.call_alert(text, ev)
            except Exception as e:  # noqa
                log.warning("Llamada: %s", e)
