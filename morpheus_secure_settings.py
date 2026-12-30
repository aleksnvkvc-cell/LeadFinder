"""Windows-only, per-user DPAPI storage for local SMTP settings.

The SMTP secret is never stored in plain text. Windows CryptProtectData binds
ciphertext to the signed-in Windows user's profile (no roaming or transfer).
This is *not* OAuth2 and cannot protect against malware running as the user.
"""
import base64
import ctypes
import json
import os
import sys
from ctypes import wintypes
from pathlib import Path

CONFIG_FILE = Path.home() / ".morpheus-smtp.json"
MAX_SECRET_BYTES = 65536


class SecureSettingsError(RuntimeError):
    pass


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD),
                ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _protect(raw, *, decrypt=False):
    if sys.platform != "win32":
        raise SecureSettingsError("Bezbedno čuvanje SMTP lozinke dostupno je samo na Windows-u.")
    if not raw or len(raw) > MAX_SECRET_BYTES:
        raise SecureSettingsError("Neispravna dužina SMTP lozinke.")
    buffer = ctypes.create_string_buffer(raw)
    source = _Blob(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    destination = _Blob()
    crypt = ctypes.windll.crypt32
    kernel = ctypes.windll.kernel32
    kernel.LocalFree.argtypes = (ctypes.c_void_p,)
    kernel.LocalFree.restype = ctypes.c_void_p
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    args = ((ctypes.byref(source), None, None, None, None, 0,
             ctypes.byref(destination)) if decrypt
            else (ctypes.byref(source), "Morpheus SMTP", None, None, None, 0,
                  ctypes.byref(destination)))
    if not function(*args):
        raise SecureSettingsError("Windows nije uspeo da zaštiti ili pročita SMTP lozinku.")
    try:
        return ctypes.string_at(destination.pbData, destination.cbData)
    finally:
        kernel.LocalFree(ctypes.cast(destination.pbData, ctypes.c_void_p))


def save_settings(host, port, user, password, sender):
    """Store non-secret configuration and DPAPI ciphertext with atomic replacement."""
    from morpheus_mailer import validate_smtp_config
    validate_smtp_config(host, port, user, password, sender)
    data = {
        "schema": 1, "host": host, "port": int(port), "user": user,
        "sender": sender,
        "encrypted_password": base64.b64encode(_protect(password.encode("utf-8"))).decode("ascii"),
    }
    path = CONFIG_FILE
    temp = path.with_name(path.name + ".tmp")
    try:
        with temp.open("w", encoding="utf-8") as stream:
            json.dump(data, stream)
        os.replace(temp, path)
    finally:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass


def load_settings():
    if not CONFIG_FILE.exists():
        return None
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        if data["schema"] != 1:
            raise ValueError("Unsupported schema")
        secret = base64.b64decode(data["encrypted_password"], validate=True)
        password = _protect(secret, decrypt=True).decode("utf-8")
        values = (data["host"], int(data["port"]), data["user"], password, data["sender"])
        from morpheus_mailer import validate_smtp_config
        validate_smtp_config(*values)
        return values
    except (OSError, UnicodeError, ValueError, KeyError, TypeError, SecureSettingsError) as error:
        raise SecureSettingsError(
            "Sačuvana SMTP konfiguracija je neispravna ili Windows nalog nema pristup. "
            "Ponovo podesi Email Settings."
        ) from error


def delete_settings():
    try:
        CONFIG_FILE.unlink(missing_ok=True)
    except OSError as error:
        raise SecureSettingsError("Nije moguće ukloniti sačuvana SMTP podešavanja.") from error
