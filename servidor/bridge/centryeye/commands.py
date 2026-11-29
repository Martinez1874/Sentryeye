"""SentryEye no envía órdenes al coche.

Se conserva la misma interfaz que en SentryEye (Commander) para que el resto del servidor funcione igual,
pero todas las órdenes se rechazan. El servidor solo RECIBE la telemetría que el coche envía por su cuenta.
"""
import logging

log = logging.getLogger("cmd")

NO_COMMANDS = ("SentryEye es un servidor de monitorización y avisos: no envía órdenes al coche "
               "(abrir, cerrar, clima, carga, Centinela…). Usa la app oficial de Tesla para eso.")

CATALOG = {}


class CommandError(Exception):
    def __init__(self, message, code="error"):
        super().__init__(message)
        self.code = code


class Commander:
    def __init__(self, tesla=None, settings=None, location=None, on_sent=None, clock=None, sleep=None, moving=None):
        self.tesla = tesla
        self.s = settings

    def set_pin(self, pin):
        raise CommandError(NO_COMMANDS, "disabled")

    def has_pin(self):
        return False

    def catalog(self):
        return {}

    def run(self, name, params=None, pin=None, source="panel"):
        log.info("Orden «%s» rechazada (%s): SentryEye no envía órdenes al coche", name, source)
        raise CommandError(NO_COMMANDS, "disabled")

    def nearby(self):
        # preguntar al coche por los supercargadores cercanos es una petición al coche: no se hace
        raise CommandError(NO_COMMANDS, "disabled")
