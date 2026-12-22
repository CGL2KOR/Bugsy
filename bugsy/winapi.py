"""Thin ctypes layer over the Win32 calls Bugsy needs.

On non-Windows systems every function falls back to "one screen, no windows",
so the app (and the tests) still run.
"""
import ctypes
import sys

IS_WIN = sys.platform == "win32"

_mutex = None


if IS_WIN:
    from ctypes import wintypes

    # Must run before Tk creates any window so coordinates are physical pixels.
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    dwmapi = ctypes.windll.dwmapi

    class RECT(ctypes.Structure):
        _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                    ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT),
                    ("rcWork", RECT), ("dwFlags", wintypes.DWORD)]

    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    user32.WindowFromPoint.argtypes = [POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.MonitorFromPoint.argtypes = [POINT, wintypes.DWORD]
    user32.MonitorFromPoint.restype = wintypes.HANDLE
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HANDLE
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
    user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
    user32.GetForegroundWindow.restype = wintypes.HWND
    dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD,
                                             ctypes.c_void_p, wintypes.DWORD]
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE

    GA_ROOT = 2
    MONITOR_DEFAULTTONEAREST = 2
    DWMWA_EXTENDED_FRAME_BOUNDS = 9
    DWMWA_CLOAKED = 14
    ERROR_ALREADY_EXISTS = 183

    SKIP_CLASSES = {
        "Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
        "NotifyIconOverflowWindow", "Windows.UI.Core.CoreWindow",
        "TopLevelWindowForOverflowXamlIsland", "XamlExplorerHostIslandWindow",
    }

    def class_name(hwnd):
        buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, buf, 256)
        return buf.value

    def window_title(hwnd):
        n = user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        return buf.value

    def _cloaked(hwnd):
        val = ctypes.c_int(0)
        try:
            dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED,
                                         ctypes.addressof(val), ctypes.sizeof(val))
        except Exception:
            return False
        return val.value != 0

    def window_rect(hwnd):
        r = RECT()
        # The visible frame, without the invisible resize border of Windows 10/11
        if dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS,
                                        ctypes.addressof(r), ctypes.sizeof(r)) != 0:
            user32.GetWindowRect(hwnd, ctypes.byref(r))
        return r.left, r.top, r.right, r.bottom

    def list_windows(own=frozenset()):
        """Visible top-level app windows, front to back: (hwnd, left, top, right, bottom)."""
        found = []

        def callback(hwnd, _):
            if not hwnd or hwnd in own:
                return True
            if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return True
            if user32.GetWindowTextLengthW(hwnd) == 0:
                return True
            if class_name(hwnd) in SKIP_CLASSES or _cloaked(hwnd):
                return True
            left, top, right, bottom = window_rect(hwnd)
            if right - left < 120 or bottom - top < 60:
                return True
            found.append((hwnd, left, top, right, bottom))
            return True

        user32.EnumWindows(EnumWindowsProc(callback), 0)
        return found

    def top_window_at(x, y):
        hwnd = user32.WindowFromPoint(POINT(int(x), int(y)))
        return user32.GetAncestor(hwnd, GA_ROOT) if hwnd else None

    def _monitor_info(handle):
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        user32.GetMonitorInfoW(handle, ctypes.byref(info))
        return info

    def work_area(x, y):
        info = _monitor_info(user32.MonitorFromPoint(POINT(int(x), int(y)),
                                                     MONITOR_DEFAULTTONEAREST))
        w = info.rcWork
        return w.left, w.top, w.right, w.bottom

    def virtual_screen():
        gsm = user32.GetSystemMetrics
        left, top = gsm(76), gsm(77)
        return left, top, left + gsm(78), top + gsm(79)

    def cursor_pos():
        p = POINT()
        user32.GetCursorPos(ctypes.byref(p))
        return p.x, p.y

    class _LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

    def idle_seconds():
        """Seconds since the last keyboard or mouse input anywhere."""
        info = _LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(info)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return 0.0
        return max(0.0, (ctypes.windll.kernel32.GetTickCount() - info.dwTime) / 1000.0)

    def root_hwnd(widget):
        """Native handle of a top-level Qt window."""
        try:
            return int(widget.winId())
        except Exception:
            return None

    def foreground_is_fullscreen(own=frozenset()):
        hwnd = user32.GetForegroundWindow()
        if not hwnd or hwnd in own or class_name(hwnd) in ("Progman", "WorkerW", "Shell_TrayWnd"):
            return False
        r = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        m = _monitor_info(user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)).rcMonitor
        return r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom

    MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x0001, 0x0002, 0x4000
    WM_HOTKEY = 0x0312
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]

    def register_hotkey(hwnd, hotkey_id, key):
        """Ctrl+Alt+key, delivered as WM_HOTKEY to hwnd. False if another app already uses it."""
        return bool(user32.RegisterHotKey(hwnd, hotkey_id, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT,
                                          ord(key.upper())))

    def unregister_hotkey(hwnd, hotkey_id):
        user32.UnregisterHotKey(hwnd, hotkey_id)

    def hotkey_id_from_msg(message):
        """The hotkey id if this native message is WM_HOTKEY, else None."""
        msg = wintypes.MSG.from_address(int(message))
        return int(msg.wParam) if msg.message == WM_HOTKEY else None

    def single_instance(name):
        """True if this is the only running Bugsy."""
        global _mutex
        _mutex = kernel32.CreateMutexW(None, False, name)
        return kernel32.GetLastError() != ERROR_ALREADY_EXISTS

else:
    def _screen():
        try:
            from PySide6.QtGui import QGuiApplication
            g = QGuiApplication.primaryScreen().geometry()
            return g.width(), g.height()
        except Exception:
            return 1920, 1080

    def window_title(hwnd):
        return ""

    def list_windows(own=frozenset()):
        return []

    def top_window_at(x, y):
        return None

    def work_area(x, y):
        w, h = _screen()
        return 0, 0, w, h

    def virtual_screen():
        w, h = _screen()
        return 0, 0, w, h

    def cursor_pos():
        try:
            from PySide6.QtGui import QCursor
            p = QCursor.pos()
            return p.x(), p.y()
        except Exception:
            return 0, 0

    def idle_seconds():
        return 0.0

    def root_hwnd(widget):
        return None

    def foreground_is_fullscreen(own=frozenset()):
        return False

    def single_instance(name):
        return True

    def register_hotkey(hwnd, hotkey_id, key):
        return False

    def unregister_hotkey(hwnd, hotkey_id):
        pass

    def hotkey_id_from_msg(message):
        return None


def set_dark_titlebar(widget, dark):
    """Match the window's title bar to the dark or light theme (Windows 10 20H1+ / 11)."""
    if not IS_WIN:
        return
    try:
        hwnd = int(widget.winId())
        val = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):          # DWMWA_USE_IMMERSIVE_DARK_MODE (and the older id)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val),
                                                          ctypes.sizeof(val)) == 0:
                break
    except Exception:       # noqa: BLE001
        pass
