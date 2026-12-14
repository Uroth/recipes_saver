"""API keys for Gemini and Groq, stored encrypted in the database.

The app must send the real key to Google/Groq, so keys can't be hashed; they are encrypted instead:
- Windows: with Windows' own protection (DPAPI), so only your Windows account on this PC can decrypt them.
- Elsewhere (Linux, macOS, Docker): with a random key in data/secret.key (Fernet, from the 'cryptography' package).
  Keep that file private; whoever has it and the database can read the keys.
Only the first 8 characters are ever shown in the app.
"""

import base64
import os

from .config import DATA
from .db import get_setting, put_setting

SECRET_FILE = DATA / "secret.key"


def _dpapi(data, encrypt):
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    fn = crypt32.CryptProtectData if encrypt else crypt32.CryptUnprotectData
    fn.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                   wintypes.DWORD, ctypes.POINTER(Blob)]  # fmt: skip
    fn.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = Blob()
    if not fn(ctypes.byref(blob_in), None, None, None, None, 0x1, ctypes.byref(blob_out)):  # 0x1: no UI
        raise OSError("Windows could not " + ("encrypt" if encrypt else "decrypt") + " the key")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(blob_out.pbData, ctypes.c_void_p))


def _fernet():
    """The encryption key in data/secret.key, made the first time it is needed."""
    from cryptography.fernet import Fernet

    if not SECRET_FILE.exists():
        SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(SECRET_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)  # readable only by you
        with os.fdopen(fd, "wb") as f:
            f.write(Fernet.generate_key())
    return Fernet(SECRET_FILE.read_bytes().strip())


def _encrypt(raw):
    if os.name == "nt":
        return "dpapi:" + base64.b64encode(_dpapi(raw, True)).decode()
    return "fernet:" + _fernet().encrypt(raw).decode()


def _decrypt(value):
    kind, _, data = value.partition(":")
    if kind == "dpapi":
        return _dpapi(base64.b64decode(data), False)
    if kind == "fernet":
        return _fernet().decrypt(data.encode())
    raise ValueError(f"unknown key format {kind!r}")


def store_secret(name, key):
    """Saves an API key encrypted (setting <name>) and its first 8 characters (<name>_start)."""
    put_setting(name, _encrypt(key.encode()))
    put_setting(name + "_start", key[:8])


def load_secret(name):
    """The saved key, or "" if there is none or it can't be decrypted here (e.g. the database was copied
    to another PC or Windows account: then enter the key again in Settings)."""
    value = get_setting(name)
    if not value:
        return ""
    try:
        return _decrypt(value).decode()
    except Exception:
        return ""


def remove_secret(name):
    put_setting(name, None)
    put_setting(name + "_start", None)


def _mask(name):
    start = get_setting(name + "_start")
    return f"{start}…" if start and load_secret(name) else None


def gemini_key():
    return load_secret("gemini_api_key")


def groq_key():
    """The Groq key (the backup when Gemini is busy), or ""."""
    return load_secret("groq_api_key")


def key_mask():
    return _mask("gemini_api_key")


def groq_mask():
    return _mask("groq_api_key")
