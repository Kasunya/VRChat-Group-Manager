"""Verschlüsselung über Windows DPAPI (CryptProtectData). Nur der angemeldete Windows-Benutzer
kann die Daten wieder entschlüsseln. Auf anderen Systemen (nur für Tests) wird ein klar
gekennzeichneter Fallback ohne echte Verschlüsselung verwendet."""
from __future__ import annotations

import sys

_ENTROPY = b"VRChatGroupManager-session-v1"


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    CRYPTPROTECT_UI_FORBIDDEN = 0x01

    def _blob(data: bytes) -> _BLOB:
        buf = ctypes.create_string_buffer(data, len(data))
        b = _BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        b._buf = buf  # Referenz halten
        return b

    def _call(fn, data: bytes) -> bytes:
        inp, ent, out = _blob(data), _blob(_ENTROPY), _BLOB()
        ok = fn(ctypes.byref(inp), None, ctypes.byref(ent), None, None, CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out))
        if not ok:
            raise OSError(ctypes.get_last_error(), "DPAPI-Aufruf fehlgeschlagen")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            _kernel32.LocalFree(out.pbData)

    def protect(data: bytes) -> bytes:
        inp, ent, out = _blob(data), _blob(_ENTROPY), _BLOB()
        ok = _crypt32.CryptProtectData(ctypes.byref(inp), "VRCGM", ctypes.byref(ent), None, None,
                                       CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out))
        if not ok:
            raise OSError(ctypes.get_last_error(), "DPAPI-Verschlüsselung fehlgeschlagen")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            _kernel32.LocalFree(out.pbData)

    def unprotect(data: bytes) -> bytes:
        return _call(_crypt32.CryptUnprotectData, data)

else:  # pragma: no cover - nur Nicht-Windows-Testumgebungen
    def protect(data: bytes) -> bytes:
        return b"PLAIN:" + data

    def unprotect(data: bytes) -> bytes:
        if not data.startswith(b"PLAIN:"):
            raise OSError("Ungültige Daten")
        return data[6:]
