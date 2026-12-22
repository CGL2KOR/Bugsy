"""Keep access tokens out of plain text.

On Windows tokens are encrypted with DPAPI (CryptProtectData): only your Windows
account on this PC can decrypt them. Elsewhere they are just base64-encoded.
"""
import base64
import ctypes
import sys

IS_WIN = sys.platform == "win32"
PREFIX_DPAPI, PREFIX_PLAIN = "dpapi:", "b64:"

if IS_WIN:
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.windll.crypt32
    _kernel32 = ctypes.windll.kernel32

    def _blob(data):
        buf = ctypes.create_string_buffer(data, len(data))
        return _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf

    def _call(fn, data, *extra):
        src, _keep = _blob(data)
        out = _Blob()
        if not fn(ctypes.byref(src), *extra, ctypes.byref(out)):
            raise OSError("DPAPI call failed")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            _kernel32.LocalFree(out.pbData)


def protect(text):
    if not text:
        return ""
    raw = text.encode("utf-8")
    if IS_WIN:
        try:
            enc = _call(_crypt32.CryptProtectData, raw, "Bugsy", None, None, None, 0)
            return PREFIX_DPAPI + base64.b64encode(enc).decode()
        except Exception:
            pass
    return PREFIX_PLAIN + base64.b64encode(raw).decode()


def unprotect(stored):
    if not stored:
        return ""
    try:
        if stored.startswith(PREFIX_DPAPI) and IS_WIN:
            enc = base64.b64decode(stored[len(PREFIX_DPAPI):])
            return _call(_crypt32.CryptUnprotectData, enc, None, None, None, None, 0).decode("utf-8")
        if stored.startswith(PREFIX_PLAIN):
            return base64.b64decode(stored[len(PREFIX_PLAIN):]).decode("utf-8")
    except Exception:
        return ""
    return ""
