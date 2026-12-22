"""Colours and Qt stylesheets for the menus and the Settings window.

Follows the Windows theme: light or dark mode and your accent colour
(Settings > Personalisation > Colours). Can be forced to light or dark.
"""
import sys

MODE = "system"          # "system", "light" or "dark"; set by the app from settings

_LIGHT = dict(bg="#f3f3f3", side="#f3f3f3", card="#fbfbfb", input="#ffffff", line="#e5e5e5",
              edge="#d4d4d4", ink="#1b1b1b", muted="#5d5d5d", hover="#f0f0f0", press="#ebebeb",
              navsel="#eaeaea", navhover="#ededed", bad="#c42b1c", scroll="#c4c4c4",
              soft="#f0f0f0", on_accent="#ffffff", toggle_off="#5d5d5d")
_DARK = dict(bg="#202020", side="#202020", card="#2b2b2b", input="#2d2d2d", line="#383838",
             edge="#454545", ink="#ffffff", muted="#c5c5c5", hover="#323232", press="#292929",
             navsel="#2d2d2d", navhover="#292929", bad="#ff99a4", scroll="#5c5c5c",
             soft="#333333", on_accent="#000000", toggle_off="#cfcfcf")


def _hex(r, g, b):
    return f"#{r:02x}{g:02x}{b:02x}"


def _mix(c, other, t):
    a = [int(c[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(other[i:i + 2], 16) for i in (1, 3, 5)]
    return _hex(*(round(x + (y - x) * t) for x, y in zip(a, b)))


def _windows_settings():
    """(dark: bool | None, accent for light mode, accent for dark mode) from the registry."""
    if sys.platform != "win32":
        return None, None, None
    import winreg
    dark = acc_l = acc_d = None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            dark = winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except OSError:
        pass
    try:   # 8 RGBA entries: light3, light2, light1, base, dark1, dark2, dark3, -
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\Accent") as k:
            pal = bytes(winreg.QueryValueEx(k, "AccentPalette")[0])
        col = [_hex(*pal[i * 4:i * 4 + 3]) for i in range(8)]
        acc_l, acc_d = col[4], col[1]
    except (OSError, ValueError, IndexError, TypeError):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\DWM") as k:
                v = winreg.QueryValueEx(k, "AccentColor")[0]       # 0xAABBGGRR
            base = _hex(v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF)
            acc_l, acc_d = _mix(base, "#000000", 0.15), _mix(base, "#ffffff", 0.45)
        except OSError:
            pass
    return dark, acc_l, acc_d


def _qt_settings():
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication, QPalette
        app = QGuiApplication.instance()
        if not app:
            return None, None
        dark = app.styleHints().colorScheme() == Qt.ColorScheme.Dark
        return dark, app.palette().color(QPalette.Highlight).name()
    except Exception:       # noqa: BLE001
        return None, None


def theme():
    """The current colours as a dict (detected fresh each call)."""
    dark, acc_l, acc_d = _windows_settings()
    if dark is None:
        dark = _qt_settings()[0]
    if MODE in ("light", "dark"):
        dark = MODE == "dark"
    dark = bool(dark)
    t = dict(_DARK if dark else _LIGHT)
    accent = (acc_d if dark else acc_l) or ("#60cdff" if dark else "#005fb8")
    t.update(dark=dark, accent=accent,
             accent_hover=_mix(accent, t["bg"], 0.12),
             accent_soft=_mix(accent, t["card"], 0.85))
    return t


def is_dark():
    return theme()["dark"]


# Kept for older callers; reflect the theme at start-up.
_t0 = theme()
ACCENT, INK, MUTED, BG, CARD, LINE = (_t0[k] for k in ("accent", "ink", "muted", "bg", "card", "line"))
ACCENT_DARK = _t0["accent_hover"]


def menu_qss():
    t = theme()
    return f"""
QMenu {{
    background: {t['card']}; border: 1px solid {t['edge']}; border-radius: 8px; padding: 4px;
    font: 10pt 'Segoe UI'; color: {t['ink']};
}}
QMenu::item {{ padding: 7px 28px 7px 12px; border-radius: 4px; margin: 1px 0; }}
QMenu::item:selected {{ background: {t['hover']}; color: {t['ink']}; }}
QMenu::item:disabled {{ color: {t['muted']}; }}
QMenu::separator {{ height: 1px; background: {t['line']}; margin: 4px 6px; }}
QMenu::indicator {{ width: 14px; height: 14px; left: 6px; }}
"""


MENU = menu_qss()


def _arrow_files(colour):
    """Small anti-aliased arrow and tick PNGs (made once per colour)."""
    import os
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
    from .config import data_dir
    folder = os.path.join(data_dir(), "ui")
    os.makedirs(folder, exist_ok=True)
    paths = {}
    for name, pts in (("up", ((3, 9), (8, 4), (13, 9))), ("down", ((3, 6), (8, 11), (13, 6))),
                      ("check", ((3.5, 8.5), (6.8, 11.5), (12.5, 4.5)))):
        path = os.path.join(folder, f"{name}_{colour.lstrip('#')}.png")
        if not os.path.exists(path):
            pm = QPixmap(16, 16)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            pen = QPen(QColor(colour), 1.8)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            pp = QPainterPath(QPointF(*pts[0]))
            for pt in pts[1:]:
                pp.lineTo(QPointF(*pt))
            p.drawPath(pp)
            p.end()
            pm.save(path)
        paths[name] = path.replace("\\", "/")
    return paths


def dialog_qss():
    t = theme()
    a = _arrow_files(t["muted"])
    tick = _arrow_files(t["on_accent"])["check"]
    F = "'Segoe UI'"
    return f"""
QDialog, QWidget#page {{ background: {t['bg']}; }}
QWidget {{ font: 10pt {F}; color: {t['ink']}; }}
QToolTip {{ background: {t['card']}; color: {t['ink']}; border: 1px solid {t['edge']}; padding: 4px 8px; }}
QLabel#h1 {{ font: 600 15pt {F}; }}
QLabel#h2 {{ font: 600 10.5pt {F}; margin-top: 16px; margin-bottom: 2px; }}
QFrame#sidebar {{ background: {t['side']}; border: none; }}
QLabel#brand {{ font: 600 13pt {F}; }}
QLabel#pagetitle {{ font: 600 20pt {F}; }}
QFrame#footer {{ background: {t['bg']}; border-top: 1px solid {t['line']}; }}
QListWidget#nav {{ background: transparent; border: none; outline: none; }}
QListWidget#nav::item {{ padding: 8px 12px; margin: 2px 0; border-radius: 4px; color: {t['ink']};
                         border-left: 3px solid transparent; }}
QListWidget#nav::item:hover {{ background: {t['navhover']}; }}
QListWidget#nav::item:selected {{ background: {t['navsel']}; color: {t['ink']};
                                  border-left: 3px solid {t['accent']}; }}
QFrame#srow, QFrame#card {{ background: {t['card']}; border: 1px solid {t['line']}; border-radius: 6px; }}
QFrame#srow QLabel, QFrame#card QLabel {{ background: transparent; }}
QLabel#rtitle {{ font: 10pt {F}; }}
QLabel#rdesc, QLabel#caption {{ font: 9pt {F}; color: {t['muted']}; }}
QLabel#rbad, QLabel#bad {{ color: {t['bad']}; }}
QLabel#rbad {{ font: 9pt {F}; }}
QLabel#muted {{ color: {t['muted']}; }}
QLabel#big {{ font: 600 26pt {F}; color: {t['ink']}; }}
QLabel#pill {{ font: 600 8.5pt {F}; color: {t['muted']}; background: {t['soft']};
               border-radius: 9px; padding: 2px 10px; }}
QTabWidget::pane {{ border: none; }}
QLineEdit, QSpinBox, QTimeEdit, QDateEdit, QComboBox {{
    background: {t['input']}; border: 1px solid {t['line']}; border-bottom: 1px solid {t['edge']};
    border-radius: 4px; padding: 5px 10px; padding-right: 24px; min-height: 20px;
    selection-background-color: {t['accent']}; selection-color: {t['on_accent']};
}}
QLineEdit:hover, QSpinBox:hover, QTimeEdit:hover, QDateEdit:hover, QComboBox:hover {{
    background: {t['hover']};
}}
QLineEdit:focus, QSpinBox:focus, QTimeEdit:focus, QDateEdit:focus, QComboBox:focus {{
    background: {t['input']}; border-bottom: 2px solid {t['accent']};
}}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{ color: {t['muted']}; }}
QPushButton {{
    background: {t['card']}; border: 1px solid {t['line']}; border-bottom: 1px solid {t['edge']};
    border-radius: 4px; padding: 6px 16px; font: 10pt {F}; color: {t['ink']};
}}
QPushButton:hover {{ background: {t['hover']}; }}
QPushButton:pressed {{ background: {t['press']}; color: {t['muted']}; }}
QPushButton#primary {{ background: {t['accent']}; color: {t['on_accent']}; border: 1px solid {t['accent']}; }}
QPushButton#primary:hover {{ background: {t['accent_hover']}; border-color: {t['accent_hover']}; }}
QPushButton#day {{ border-radius: 16px; min-width: 32px; max-width: 32px; min-height: 32px;
                   max-height: 32px; padding: 0; }}
QPushButton#day:checked {{ background: {t['accent']}; color: {t['on_accent']}; border: none; }}
QPushButton#link {{ background: transparent; border: none; padding: 2px 4px; color: {t['accent']}; }}
QPushButton#link:hover {{ text-decoration: underline; background: transparent; }}
QPushButton#x {{ background: transparent; border: none; padding: 0; min-width: 28px; max-width: 28px;
                 min-height: 28px; max-height: 28px; border-radius: 4px; color: {t['muted']}; font: 10pt {F}; }}
QPushButton#x:hover {{ background: {t['hover']}; color: {t['bad']}; }}
QLabel#step {{ background: {t['accent']}; color: {t['on_accent']}; border-radius: 11px; font: 700 9pt {F};
               min-width: 22px; max-width: 22px; min-height: 22px; max-height: 22px; }}
QLabel#title {{ font: 600 11pt {F}; }}
QCheckBox {{ spacing: 10px; padding: 3px 0; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 4px;
                        border: 1px solid {t['toggle_off']}; background: {t['input']}; }}
QCheckBox::indicator:hover {{ background: {t['hover']}; }}
QCheckBox::indicator:checked {{ background: {t['accent']}; border: 1px solid {t['accent']};
                                image: url({tick}); }}
QCheckBox::indicator:checked:disabled {{ background: {t['line']}; border-color: {t['line']}; }}
QSlider::groove:horizontal {{ height: 4px; background: {t['edge']}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {t['accent']}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: {t['card']}; border: 5px solid {t['accent']}; width: 10px; height: 10px;
    margin: -8px 0; border-radius: 10px;
}}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url({a['down']}); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{
    background: {t['card']}; border: 1px solid {t['edge']}; border-radius: 6px; padding: 4px;
    selection-background-color: {t['hover']}; selection-color: {t['ink']}; outline: none;
}}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{
    subcontrol-origin: border; width: 22px; border: none; background: transparent;
}}
QAbstractSpinBox::up-button {{ subcontrol-position: top right; }}
QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; }}
QAbstractSpinBox::up-arrow {{ image: url({a['up']}); width: 10px; height: 10px; }}
QAbstractSpinBox::down-arrow {{ image: url({a['down']}); width: 10px; height: 10px; }}
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover {{ background: {t['hover']}; }}
QTableWidget, QListWidget {{
    background: {t['card']}; border: 1px solid {t['line']}; border-radius: 6px;
    gridline-color: {t['line']}; selection-background-color: {t['hover']}; selection-color: {t['ink']};
}}
QHeaderView::section {{
    background: {t['card']}; border: none; border-bottom: 1px solid {t['line']}; padding: 6px;
    font: 600 9pt {F}; color: {t['muted']};
}}
QTableCornerButton::section {{ background: {t['card']}; border: none; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t['scroll']}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {t['muted']}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
QProgressBar {{ background: {t['line']}; border: none; border-radius: 2px; height: 4px; text-align: center; }}
QProgressBar::chunk {{ background: {t['accent']}; border-radius: 2px; }}
"""
