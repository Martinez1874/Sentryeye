"""Cliente de la Fleet API de Tesla (solo lo necesario para configurar la telemetría).

Nunca se llama a vehicle_data ni se despierta el coche: los datos llegan por Fleet Telemetry.
"""
import base64
import json
import re
import collections
import logging
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("tesla")

AUTH_URL = "https://auth.tesla.com/oauth2/v3/authorize"
TOKEN_URL = "https://fleet-auth.prd.vn.cloud.tesla.com/oauth2/v3/token"
REGION_PROBE = "https://fleet-api.prd.na.vn.cloud.tesla.com"
EU_BASE = "https://fleet-api.prd.eu.vn.cloud.tesla.com"
SCOPES = "openid offline_access user_data vehicle_device_data vehicle_location"   # sin permisos de órdenes
UA = "SentryEye-Bridge/1.0"


class TeslaError(Exception):
    def __init__(self, status, message, body=None):
        super().__init__(message)
        self.status = status
        self.body = body


def jwt_payload(token):
    try:
        part = token.split(".")[1]
        part += "=" * (-len(part) % 4)
        return json.loads(base64.urlsafe_b64decode(part))
    except Exception:
        return {}


def _request(method, url, data=None, token=None, form=False, timeout=30):
    headers = {"Accept": "application/json", "User-Agent": UA}
    body = None
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            js = json.loads(raw)
            msg = js.get("error_description") or js.get("error") or raw
        except ValueError:
            js, msg = None, raw
        raise TeslaError(e.code, "HTTP %d: %s" % (e.code, str(msg)[:400]), js)
    except urllib.error.URLError as e:
        raise TeslaError(0, "Sin conexión con Tesla: %s" % e.reason)


class Tesla:
    def __init__(self, settings):
        self.s = settings
        self._lock = threading.RLock()
        self._oauth_states = {}

    # ---------- OAuth del propietario ----------

    def redirect_uri(self):
        return "https://%s/oauth/callback" % (self.s.get("public") or self.s.get("hostname"))

    def authorize_url(self):
        state = secrets.token_urlsafe(24)
        self._oauth_states[state] = time.time()
        q = {
            "response_type": "code", "client_id": self.s.get("client_id"), "redirect_uri": self.redirect_uri(),
            "scope": SCOPES, "state": state, "locale": "es-ES", "prompt_missing_scopes": "true",
        }
        return AUTH_URL + "?" + urllib.parse.urlencode(q)

    def exchange_code(self, code, state):
        t = self._oauth_states.pop(state, None)
        if t is None or time.time() - t > 900:
            raise TeslaError(400, "El enlace de inicio de sesión ha caducado. Vuelve a pulsar «Conectar con Tesla».")
        res = _request("POST", TOKEN_URL, {
            "grant_type": "authorization_code", "client_id": self.s.get("client_id"),
            "client_secret": self.s.get("client_secret"), "code": code,
            "audience": self.s.get("fleet_base") or EU_BASE, "redirect_uri": self.redirect_uri(),
        }, form=True)
        self._store_tokens(res)
        self.detect_region()

    def set_refresh_token(self, refresh_token):
        self.s.update(refresh_token=refresh_token.strip(), access_token=None)
        self.access_token(force=True)
        self.detect_region()

    def _store_tokens(self, res):
        at = res.get("access_token")
        if not at:
            raise TeslaError(500, "Tesla no devolvió access_token")
        upd = {"access_token": at, "token_refreshed_at": time.time()}
        if res.get("refresh_token"):
            upd["refresh_token"] = res["refresh_token"]
        self.s.update(**upd)

    def access_token(self, force=False):
        with self._lock:
            at = self.s.get("access_token")
            exp = jwt_payload(at).get("exp", 0) if at else 0
            if at and not force and exp - time.time() > 300:
                return at
            rt = self.s.get("refresh_token")
            if not rt:
                raise TeslaError(401, "Falta conectar la cuenta de Tesla (paso 4).")
            res = _request("POST", TOKEN_URL, {
                "grant_type": "refresh_token", "client_id": self.s.get("client_id"), "refresh_token": rt,
            }, form=True)
            self._store_tokens(res)
            return self.s.get("access_token")

    def token_info(self):
        at = self.s.get("access_token")
        p = jwt_payload(at) if at else {}
        return {"connected": bool(self.s.get("refresh_token")), "expires": p.get("exp"),
                "scopes": p.get("scp") or p.get("scope"), "client_id": p.get("azp") or p.get("client_id")}

    # ---------- Región ----------

    def base(self):
        return self.s.get("fleet_base") or EU_BASE

    def detect_region(self):
        try:
            res = _request("GET", REGION_PROBE + "/api/1/users/region", token=self.access_token())
            url = (res.get("response") or {}).get("fleet_api_base_url")
            if url:
                self.s.update(fleet_base=url.rstrip("/"))
        except TeslaError as e:
            log.warning("No se pudo detectar la región: %s", e)

    def api(self, method, path, data=None):
        if not allowed(method, path):
            # SentryEye: nada que pueda llegar al coche (órdenes, despertar, datos pedidos al coche)
            raise TeslaError(403, "SentryEye no envía nada al coche: %s %s bloqueado" % (method, path.split("?")[0]))
        status = 200
        try:
            try:
                return _request(method, self.base() + path, data, token=self.access_token())
            except TeslaError as e:
                if e.status != 401:
                    raise
                return _request(method, self.base() + path, data, token=self.access_token(force=True))
        except TeslaError as e:
            status = e.status
            raise
        finally:
            # registro de todo lo que SentryEye pide a Tesla (Estados → Despertares y Servidor → Peticiones a Tesla)
            API_LOG.append({"ts": time.time(), "method": method, "what": describe(method, path), "status": status,
                            "wakes": can_wake(method, path)})

    # ---------- Socio (registro del dominio) ----------

    def partner_token(self):
        res = _request("POST", TOKEN_URL, {
            "grant_type": "client_credentials", "client_id": self.s.get("client_id"),
            "client_secret": self.s.get("client_secret"),
            "scope": "openid vehicle_device_data vehicle_location", "audience": self.base(),
        }, form=True)
        return res["access_token"]

    def register_partner(self):
        tok = self.partner_token()
        return _request("POST", self.base() + "/api/1/partner_accounts", {"domain": self.s.get("hostname")}, token=tok)

    def register_partner_checked(self, public_hex):
        """Registra el dominio. Si Tesla dice que la clave «ya está cogida», comprueba si es porque este mismo dominio
        ya está registrado con nuestra clave (entonces todo está bien) o porque la tiene otro dominio."""
        try:
            return self.register_partner()
        except TeslaError as e:
            if "already been taken" not in str(e).lower():
                raise
            try:
                got = (self.partner_public_key().get("response") or {}).get("public_key") or ""
            except TeslaError:
                got = ""
            if got and got.lower().replace(" ", "") == public_hex.lower():
                return {"response": {"domain": self.s.get("hostname"), "already_registered": True}}
            raise TeslaError(e.status, "La clave de SentryEye ya está registrada en Tesla con OTRO dominio (seguramente el antiguo "
                                       "de Cloudflare, centryalert-api…workers.dev), así que no se puede usar para %s. "
                                       "Solución: en Servidor pulsa «Crear una clave nueva», vuelve a emparejar la llave virtual "
                                       "(paso 6) y reenvía la telemetría (paso 7)." % self.s.get("hostname"))

    def partner_public_key(self):
        tok = self.partner_token()
        q = urllib.parse.urlencode({"domain": self.s.get("hostname")})
        return _request("GET", self.base() + "/api/1/partner_accounts/public_key?" + q, token=tok)

    # ---------- Vehículos y telemetría ----------

    def vehicles(self):
        res = self.api("GET", "/api/1/vehicles")
        return res.get("response") or []

    def configure_telemetry(self, vin, jws):
        return self.api("POST", "/api/1/vehicles/fleet_telemetry_config_jws", {"vins": [vin], "token": jws})

    def telemetry_status(self, vin):
        return self.api("GET", "/api/1/vehicles/%s/fleet_telemetry_config" % urllib.parse.quote(vin))

    def telemetry_errors(self, vin):
        return self.api("GET", "/api/1/vehicles/%s/fleet_telemetry_errors" % urllib.parse.quote(vin))

    def delete_telemetry(self, vin):
        return self.api("DELETE", "/api/1/vehicles/%s/fleet_telemetry_config" % urllib.parse.quote(vin))


API_LOG = collections.deque(maxlen=3000)


_ALLOWED = (
    ("GET", r"^/api/1/vehicles$"),
    ("GET", r"^/api/1/vehicles/[^/]+$"),                      # estado (dormido/despierto) en Tesla; no despierta
    ("GET", r"^/api/1/vehicles/[^/]+/fleet_telemetry_config$"),
    ("GET", r"^/api/1/vehicles/[^/]+/fleet_telemetry_errors$"),
    ("POST", r"^/api/1/vehicles/fleet_telemetry_config_jws$"),  # decir a Tesla adónde enviar la telemetría
    ("DELETE", r"^/api/1/vehicles/[^/]+/fleet_telemetry_config$"),
    ("GET", r"^/api/1/users/"),
)


def allowed(method, path):
    """Lista cerrada de peticiones a la Fleet API. Ninguna es una orden al coche."""
    p = (path or "").split("?")[0]
    return any(method.upper() == m and re.match(rx, p) for m, rx in _ALLOWED)


def can_wake(method, path):
    """Solo despertarían el coche «wake_up» y las órdenes, que SentryEye tiene bloqueadas."""
    return method == "POST" and ("/wake_up" in path or "/command/" in path)


def describe(method, path):
    p = path.split("?")[0]
    if not p.endswith("/fleet_telemetry_config_jws"):
        p = re.sub(r"/vehicles/[^/?]+", "/vehicles/…", p)
    names = {"GET /api/1/vehicles/…": "Estado del coche (dormido o despierto, no lo despierta)",
             "GET /api/1/vehicles": "Lista de coches",
             "POST /api/1/vehicles/…/wake_up": "Despertar el coche",
             "GET /api/1/vehicles/…/nearby_charging_sites": "Supercargadores cercanos (no lo despierta)",
             "GET /api/1/vehicles/…/fleet_telemetry_config": "Estado de la telemetría (no lo despierta)",
             "GET /api/1/vehicles/…/fleet_telemetry_errors": "Errores de la telemetría (no lo despierta)",
             "POST /api/1/vehicles/fleet_telemetry_config_jws": "Configurar la telemetría (no lo despierta)",
             "DELETE /api/1/vehicles/…/fleet_telemetry_config": "Desactivar la telemetría"}
    k = "%s %s" % (method, p)
    if k in names:
        return names[k]
    m = re.search(r"/command/([a-z_]+)", p)
    return ("Orden: " + m.group(1)) if m else k


FIELDS_VERSION = 6


def telemetry_fields(include_location=True, skip=()):
    """Campos que el coche enviará: solo cuando cambian, como mucho cada interval_seconds y,
    si se indica, solo cuando el cambio supera minimum_delta (así el coche aparcado casi no envía nada)."""
    f = {
        # Seguridad (alertas)
        "SentryMode": 1, "DoorState": 1, "Locked": 1,
        "FdWindow": 1, "FpWindow": 1, "RdWindow": 1, "RpWindow": 1,
        "DriverSeatOccupied": 1, "Gear": 1, "ChargePortDoorOpen": 1, "LightsHazardsActive": 1,
        "GuestModeEnabled": 60, "ValetModeEnabled": 60, "PinToDriveEnabled": 60,
        # Viajes
        "VehicleSpeed": 2, "Odometer": (10, 0.05), "GpsHeading": (5, 10),
        "PackVoltage": (10, 5), "PackCurrent": (10, 5),
        # Batería
        "BatteryLevel": (60, 0.5), "Soc": (60, 0.5), "RatedRange": (60, 0.5), "IdealBatteryRange": (60, 0.5),
        "EstBatteryRange": (300, 1), "EnergyRemaining": (60, 0.2), "NominalFullPackEnergyKwh": 3600,
        # Carga
        "DetailedChargeState": 1, "ACChargingPower": (30, 0.3), "DCChargingPower": (10, 2),
        "ACChargingEnergyIn": (60, 0.2), "DCChargingEnergyIn": (30, 0.3), "ChargerVoltage": (60, 5),
        "ChargeAmps": (60, 1), "ChargerPhases": 300, "FastChargerPresent": 1, "FastChargerType": 60,
        "ChargeLimitSoc": 60, "TimeToFullCharge": (300, 0.1),
        # Clima y ruedas
        "OutsideTemp": (300, 0.5), "InsideTemp": (300, 0.5),
        "HvacPower": 1, "HvacLeftTemperatureRequest": (5, 0.5), "HvacRightTemperatureRequest": (5, 0.5),
        "SeatHeaterLeft": 2, "SeatHeaterRight": 2, "SeatHeaterRearLeft": 5, "SeatHeaterRearRight": 5,
        "HvacSteeringWheelHeatLevel": 5, "ClimateKeeperMode": 1, "DefrostMode": 1, "ChargeCurrentRequestMax": 300,
        "TpmsPressureFl": (900, 0.05), "TpmsPressureFr": (900, 0.05),
        "TpmsPressureRl": (900, 0.05), "TpmsPressureRr": (900, 0.05),
        # Pantalla simple (2.9): navegación, conducción, avisos y música
        "DestinationName": 5, "DestinationLocation": 30, "MilesToArrival": (10, 0.1), "MinutesToArrival": (10, 1),
        "RouteLine": 10, "RouteTrafficMinutesDelay": (30, 1), "ExpectedEnergyPercentAtTripArrival": (30, 1),
        "CruiseSetSpeed": 1, "CurrentLimitMph": 1, "LightsHighBeams": 1, "LightsTurnSignal": 1,
        "TpmsHardWarnings": 1, "TpmsSoftWarnings": 1, "HvacFanSpeed": 2, "HvacAutoMode": 2, "RearDefrostEnabled": 1,
        "ForwardCollisionWarning": 1, "BlindSpotCollisionWarningChime": 1, "LaneDepartureAvoidance": 60,
        "SoftwareUpdateAvailable": 600, "ServiceMode": 600,
        "MediaPlaybackStatus": 1, "MediaPlaybackSource": 5, "MediaNowPlayingTitle": 1, "MediaNowPlayingArtist": 1,
        "MediaNowPlayingAlbum": 1, "MediaNowPlayingDuration": 5, "MediaNowPlayingElapsed": (5, 1), "MediaAudioVolume": 2,
        # Coche y software
        "VehicleName": 3600, "Version": 3600, "CarType": 3600, "Trim": 3600, "ExteriorColor": 3600,
        "WheelType": 3600, "LifetimeEnergyUsed": (3600, 1),
    }
    out = {}
    for k, v in f.items():
        if isinstance(v, tuple):
            out[k] = {"interval_seconds": v[0], "minimum_delta": v[1]}
        else:
            out[k] = {"interval_seconds": v}
    if include_location:
        out["Location"] = {"interval_seconds": 5}
    for k in skip or ():
        out.pop(k, None)   # campos que este coche no admite (lo dice él mismo en sus errores)
    return out


# Telemetría inteligente: lo que el coche envía según esté aparcado, en marcha o con el Centinela.
# Todos llevan Gear y SentryMode: son los que avisan al servidor de que hay que cambiar de perfil.
PROFILES = {
    # Aparcado (P) sin Centinela: casi nada. Solo la marcha y el Centinela, y solo cuando cambian.
    # Aparcado, cerrado y sin Centinela: solo lo que avisa de que alguien llega (desbloqueo y puertas),
    # además de la marcha y el Centinela. Aparcado y cerrado estos datos no cambian, así que el coche no envía nada.
    "reposo": {"Gear": 1, "SentryMode": 1, "Locked": 1, "DoorState": 1},
    # En marcha: lo justo para los viajes.
    "marcha": {"Gear": 1, "SentryMode": 1, "VehicleSpeed": 5, "Odometer": (30, 0.1),
               "BatteryLevel": (60, 0.5), "EstBatteryRange": (120, 1), "Location": 10},
    # Aparcado con Centinela: solo alarma y avisos críticos (intrusión, puertas, ventanillas, grúa).
    "centinela": {"Gear": 1, "SentryMode": 1, "Locked": 1, "DoorState": 1,
                  "FdWindow": 1, "FpWindow": 1, "RdWindow": 1, "RpWindow": 1,
                  "DriverSeatOccupied": 1, "LightsHazardsActive": 1, "Location": 60},
}
PROFILE_LABEL = {"reposo": "Mínima (marcha, Centinela, cierre y puertas)", "marcha": "En marcha (lo justo)",
                 "centinela": "Centinela (solo alarma y críticos)", "completo": "Completa (todos los datos)"}


def profile_fields(profile, include_location=True, skip=()):
    out = {}
    for k, v in PROFILES[profile].items():
        if k == "Location" and not include_location:
            continue
        out[k] = {"interval_seconds": v[0], "minimum_delta": v[1]} if isinstance(v, tuple) else {"interval_seconds": v}
    for k in skip or ():
        out.pop(k, None)
    return out


def telemetry_claims(hostname, port, ca_pem, include_location=True, days=330, legacy=True, skip=(), profile=None):
    fields = profile_fields(profile, include_location, skip) if profile in PROFILES else telemetry_fields(include_location, skip)
    claims = {
        "hostname": hostname, "port": int(port), "ca": ca_pem,
        "fields": fields,
        # avisos críticos del coche: con todos los datos o con el Centinela
        "alert_types": ["service"] if profile in (None, "completo", "centinela") else [],
        "exp": int(time.time()) + days * 86400,
    }
    if legacy:
        claims["prefer_typed"] = True
        claims["delivery_policy"] = "latest"
    return claims
