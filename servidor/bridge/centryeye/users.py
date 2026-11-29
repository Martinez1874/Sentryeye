"""Usuarios del panel: administradores y usuarios, con contraseña cifrada (PBKDF2-SHA256).

Primer arranque: se crea el usuario «admin» con la contraseña «admin1234», que hay que cambiar al entrar.
Mientras no se cambie, la pantalla de acceso muestra esa ayuda.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time

ROLES = {"admin": "Administrador", "user": "Usuario"}
DEFAULT_USER = "admin"
DEFAULT_PASSWORD = "admin1234"
MIN_LEN = 8
ITER = 200_000
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")


class UserError(ValueError):
    pass


def _hash(password, salt=None, it=ITER):
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), it)
    return "pbkdf2$%d$%s$%s" % (it, salt, dk.hex())


def _check(password, stored):
    try:
        _, it, salt, h = stored.split("$")
        return hmac.compare_digest(_hash(password, salt, int(it)).split("$")[3], h)
    except (ValueError, AttributeError):
        return False


def norm_name(name):
    return (name or "").strip().lower()


class Users:
    def __init__(self, path, initial_password=None):
        self.path = path
        self._lock = threading.RLock()
        self._data = {"users": {}}
        if os.path.exists(path):
            with open(path) as f:
                self._data = json.load(f)
        if not self._data.get("users"):
            # Primer arranque. initial_password solo lo usan las pruebas automáticas.
            pw = initial_password or DEFAULT_PASSWORD
            self._data["users"] = {DEFAULT_USER: {
                "role": "admin", "hash": _hash(pw), "must_change": initial_password is None,
                "default": initial_password is None, "sv": 1, "created": time.time(), "last_login": None, "prefs": {}}}
            self._save()

    # ---------- persistencia ----------

    def _save(self):
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(self._data, f, indent=1, sort_keys=True)
        os.replace(tmp, self.path)

    # ---------- consultas ----------

    def get(self, name):
        with self._lock:
            u = self._data["users"].get(norm_name(name))
            return dict(u, name=norm_name(name)) if u else None

    def list(self):
        with self._lock:
            return [dict(u, name=n) for n, u in sorted(self._data["users"].items(),
                                                        key=lambda kv: (kv[1]["role"] != "admin", kv[0]))]

    def admins(self):
        return [u for u in self.list() if u["role"] == "admin"]

    def default_pending(self):
        """¿Sigue existiendo el admin con la contraseña inicial? Entonces se muestra la ayuda en el acceso."""
        u = self.get(DEFAULT_USER)
        return bool(u and u.get("default"))

    # ---------- acceso ----------

    def authenticate(self, name, password):
        with self._lock:
            u = self._data["users"].get(norm_name(name))
            if not u or not _check(password or "", u["hash"]):
                return None
            u["last_login"] = time.time()
            self._save()
            return dict(u, name=norm_name(name))

    def session_version(self, name):
        u = self.get(name)
        return u["sv"] if u else None

    # ---------- cambios ----------

    def _validate_password(self, password, name):
        if len(password or "") < MIN_LEN:
            raise UserError("La contraseña debe tener al menos %d caracteres." % MIN_LEN)
        if password == DEFAULT_PASSWORD:
            raise UserError("Elige una contraseña distinta de la inicial.")
        if password.strip().lower() == norm_name(name):
            raise UserError("La contraseña no puede ser igual que el nombre de usuario.")

    def change_password(self, name, new, current=None, check_current=True):
        with self._lock:
            n = norm_name(name)
            u = self._data["users"].get(n)
            if not u:
                raise UserError("El usuario no existe.")
            if check_current and not _check(current or "", u["hash"]):
                raise UserError("La contraseña actual no es correcta.")
            self._validate_password(new, n)
            u.update(hash=_hash(new), must_change=False, default=False, sv=u.get("sv", 1) + 1)
            self._save()

    def add(self, name, password, role, must_change=True):
        n = norm_name(name)
        if not NAME_RE.match(n):
            raise UserError("El usuario debe tener de 3 a 32 caracteres: letras, números, punto, guion o guion bajo.")
        if role not in ROLES:
            raise UserError("Categoría no válida.")
        self._validate_password(password, n)
        with self._lock:
            if n in self._data["users"]:
                raise UserError("Ya existe un usuario con ese nombre.")
            self._data["users"][n] = {"role": role, "hash": _hash(password), "must_change": bool(must_change),
                                      "default": False, "sv": 1, "created": time.time(), "last_login": None, "prefs": {}}
            self._save()

    def delete(self, name, by):
        n = norm_name(name)
        with self._lock:
            u = self._data["users"].get(n)
            if not u:
                raise UserError("El usuario no existe.")
            if n == norm_name(by):
                raise UserError("No puedes borrar tu propio usuario.")
            if u["role"] == "admin" and len(self.admins()) <= 1:
                raise UserError("Debe quedar al menos un administrador.")
            del self._data["users"][n]
            self._save()

    def set_role(self, name, role, by):
        n = norm_name(name)
        if role not in ROLES:
            raise UserError("Categoría no válida.")
        with self._lock:
            u = self._data["users"].get(n)
            if not u:
                raise UserError("El usuario no existe.")
            if u["role"] == role:
                return
            if n == norm_name(by):
                raise UserError("No puedes cambiar tu propia categoría.")
            if u["role"] == "admin" and len(self.admins()) <= 1:
                raise UserError("Debe quedar al menos un administrador.")
            u.update(role=role, sv=u.get("sv", 1) + 1)
            self._save()

    def reset_password(self, name, password, force=True):
        """El administrador cambia la contraseña de un usuario. Con force, tendrá que cambiarla al entrar."""
        n = norm_name(name)
        with self._lock:
            u = self._data["users"].get(n)
            if not u:
                raise UserError("El usuario no existe.")
            self._validate_password(password, n)
            u.update(hash=_hash(password), must_change=bool(force), default=False, sv=u.get("sv", 1) + 1)
            self._save()

    # ---------- preferencias por usuario (p. ej., el mapa elegido) ----------

    def set_pref(self, name, key, value):
        with self._lock:
            u = self._data["users"].get(norm_name(name))
            if u is not None:
                u.setdefault("prefs", {})[key] = value
                self._save()

    def pref(self, name, key, default=None):
        u = self.get(name) if name else None
        return (u or {}).get("prefs", {}).get(key, default)
