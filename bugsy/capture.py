"""Quick capture (Ctrl+Alt+N): type one line, get a reminder or a note.

    call Raj at 4 pm            -> reminder today 4:00 PM "Call Raj"
    remind me to deploy in 20 min
    standup notes tomorrow 9:30
    pay bill on friday at 11am
    deploy notes                -> a note (no time in it)
    note: at 4 pm the build broke   -> forced note
"""
import datetime as dt
import re

from .reminders import fmt12

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_DAY = re.compile(r"\b(?:on\s+)?(today|tonight|tomorrow|tmrw|tmr|" + "|".join(WEEKDAYS) +
                  r"|mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)\b", re.I)
_IN = re.compile(r"\bin\s+(?:(an?|half an?|\d+(?:\.\d+)?)\s*)(minutes?|mins?|m|hours?|hrs?|h)\b", re.I)
_AMPM = re.compile(r"\b(?:at\s+|@\s*)?(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)", re.I)
_AT = re.compile(r"(?:\bat\s+|@\s*)(\d{1,2})(?:[:.](\d{2}))?\b(?!\s*(?:min|hour|hr|h\b|m\b))", re.I)
_CLOCK = re.compile(r"\b(\d{1,2}):(\d{2})\b")
_LEAD = re.compile(r"^\s*(?:please\s+)?(?:remind\s+me\s+(?:to\s+|about\s+|that\s+)?|reminder\s*:?\s*|todo\s*:?\s*)",
                   re.I)
_SHORT = {"mon": 0, "tue": 1, "tues": 1, "wed": 2, "thu": 3, "thur": 3, "thurs": 3,
          "fri": 4, "sat": 5, "sun": 6}


def _clean(text):
    text = re.sub(r"\s{2,}", " ", text).strip(" ,.;:-")
    text = re.sub(r"^(?:to|about)\s+", "", text, flags=re.I)
    text = re.sub(r"\s+(?:to|at|on|by)$", "", text, flags=re.I)
    return text[:1].upper() + text[1:] if text else text


def parse(line, now=None):
    """-> ("reminder", datetime, text) or ("note", None, text) or (None, None, "")."""
    now = now or dt.datetime.now()
    raw = (line or "").strip()
    if not raw:
        return None, None, ""
    if re.match(r"^\s*note\s*:", raw, re.I):
        return "note", None, _clean(re.sub(r"^\s*note\s*:", "", raw, flags=re.I))
    text = _LEAD.sub("", raw)

    # "in 20 min" / "in an hour"
    m = _IN.search(text)
    if m:
        n, unit = m.group(1).lower(), m.group(2).lower()
        n = 1.0 if n in ("a", "an") else 0.5 if n.startswith("half") else float(n)
        delta = dt.timedelta(hours=n) if unit.startswith("h") else dt.timedelta(minutes=n)
        when = (now + delta).replace(second=0, microsecond=0)
        body = _clean(text[:m.start()] + " " + text[m.end():])
        return "reminder", when, body or "Reminder"

    # day word
    day, dm = None, _DAY.search(text)
    if dm:
        w = dm.group(1).lower()
        if w in ("today", "tonight"):
            day = now.date()
        elif w in ("tomorrow", "tmrw", "tmr"):
            day = now.date() + dt.timedelta(days=1)
        else:
            idx = WEEKDAYS.index(w) if w in WEEKDAYS else _SHORT[w]
            ahead = (idx - now.weekday()) % 7 or 7
            day = now.date() + dt.timedelta(days=ahead)

    # time of day
    hour = minute = None
    sure = False
    for rx, has_ampm in ((_AMPM, True), (_AT, False), (_CLOCK, False)):
        tm = rx.search(text)
        if not tm:
            continue
        h, mi = int(tm.group(1)), int(tm.group(2) or 0)
        if has_ampm:
            if not 1 <= h <= 12:
                continue
            pm = tm.group(3).lower().startswith("p")
            h = h % 12 + (12 if pm else 0)
            sure = True
        elif h > 23:
            continue
        if mi > 59:
            continue
        hour, minute = h, mi
        sure = sure or h >= 13 or h == 0 or (rx is _CLOCK and h >= 10)
        text = text[:tm.start()] + " " + text[tm.end():]
        break
    if dm:
        text = _DAY.sub(" ", text, count=1)

    if hour is None:
        if day is None:
            return "note", None, _clean(raw)
        hour, minute, sure = 9, 0, True                 # "tomorrow" alone -> 9 AM

    base = day or now.date()
    when = dt.datetime.combine(base, dt.time(hour, minute))
    if not sure and hour <= 12:
        # "at 4" means the next 4 o'clock that is still ahead (and in the afternoon for 1-7)
        options = [when, when + dt.timedelta(hours=12)] if hour < 12 else [when]
        if 1 <= hour <= 7:
            options = [when + dt.timedelta(hours=12)]
        ahead = [o for o in options if o > now] if day is None or day == now.date() else options
        when = ahead[0] if ahead else options[0]
    if day is None and when <= now:
        when += dt.timedelta(days=1)
    return "reminder", when, _clean(text) or "Reminder"


def describe(kind, when, text, now=None):
    """One line for the preview under the box."""
    now = now or dt.datetime.now()
    if kind == "reminder":
        d = when.date()
        day = ("today" if d == now.date() else "tomorrow" if d == now.date() + dt.timedelta(days=1)
               else f"{when:%A %d %b}")
        return f"\u23F0  Reminder {day} at {fmt12(when)}:  {text}"
    if kind == "note":
        return f"\U0001F4DD  Note:  {text}"
    return "Type a reminder with a time (\u201ccall Raj at 4 pm\u201d) or anything else for a note."


# ---- the little window -----------------------------------------------------------
def make_window(app):
    from PySide6.QtCore import QEvent, Qt, QTimer
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget
    from . import style

    class CaptureWindow(QWidget):
        def __init__(self):
            super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
            self.setAttribute(Qt.WA_TranslucentBackground)
            self.setAttribute(Qt.WA_DeleteOnClose)
            self.was_active = False
            t = style.theme()
            self.setStyleSheet(style.dialog_qss() + f"""
                QFrame#capture {{ background: {t['card']}; border: 1px solid {t['edge']}; border-radius: 10px; }}
                QFrame#capture QLabel {{ background: transparent; }}
                QLineEdit#big {{ font: 13pt 'Segoe UI'; padding: 8px 12px; }}
            """)
            outer = QVBoxLayout(self)
            outer.setContentsMargins(0, 0, 0, 0)
            card = QFrame()
            card.setObjectName("capture")
            v = QVBoxLayout(card)
            v.setContentsMargins(18, 14, 18, 14)
            v.setSpacing(8)
            head = QHBoxLayout()
            title = QLabel("Quick add")
            title.setObjectName("title")
            keys = QLabel("Enter to save  \u00b7  Esc to close")
            keys.setObjectName("rdesc")
            head.addWidget(title)
            head.addStretch(1)
            head.addWidget(keys)
            v.addLayout(head)
            self.box = QLineEdit()
            self.box.setObjectName("big")
            self.box.setPlaceholderText("call Raj at 4 pm   \u00b7   deploy in 30 min   \u00b7   any note")
            self.box.textChanged.connect(self.preview)
            self.box.returnPressed.connect(self.save)
            v.addWidget(self.box)
            self.hint = QLabel()
            self.hint.setObjectName("rdesc")
            self.hint.setWordWrap(True)
            v.addWidget(self.hint)
            outer.addWidget(card)
            self.setFixedWidth(560)
            self.preview()
            area = QGuiApplication.primaryScreen().availableGeometry()
            self.adjustSize()
            self.move(area.center().x() - self.width() // 2, area.top() + int(area.height() * 0.28))

        def preview(self, *_):
            kind, when, text = parse(self.box.text())
            self.hint.setText(describe(kind, when, text))

        def save(self):
            kind, when, text = parse(self.box.text())
            if kind:
                app.save_capture(kind, when, text)
            self.close()

        def keyPressEvent(self, e):
            if e.key() == Qt.Key_Escape:
                self.close()
            else:
                super().keyPressEvent(e)

        def changeEvent(self, e):
            if e.type() == QEvent.ActivationChange:
                if self.isActiveWindow():
                    self.was_active = True
                elif self.was_active:
                    QTimer.singleShot(0, self.close)     # clicked elsewhere
            super().changeEvent(e)

        def open(self):
            self.show()
            self.raise_()
            self.activateWindow()
            self.box.setFocus()

    return CaptureWindow()
