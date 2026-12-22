"""Speech bubbles and reminder cards: frameless, translucent, softly shadowed."""
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout, QWidget)

FLOAT_FLAGS = (Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
               | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)

KINDS = {   # accent, icon, title
    "water": ("#3d8bfd", "\U0001F4A7", "Hydration"),
    "stretch": ("#20a36b", "\U0001F9D8", "Stretch break"),
    "tea": ("#b5733a", "\u2615", "Tea break"),
    "lunch": ("#e08a1e", "\U0001F371", "Lunch time"),
    "custom": ("#7a5af8", "\U0001F514", "Reminder"),
    "meeting": ("#d6336c", "\U0001F4C5", "Meeting"),
    "focus": ("#0f9d8a", "\U0001F3AF", "Focus"),
    "summary": ("#5b5fe8", "\U0001F4CA", "Today's wrap-up"),
    "build_failed": ("#e03131", "\u274C", "Build failed"),
    "build_fixed": ("#2f9e44", "\u2705", "Build fixed"),
    "build_passed": ("#2f9e44", "\u2705", "Build passed"),
    "build_started": ("#1c7ed6", "\u25B6", "Pipeline started"),
    "build_scheduled": ("#7048e8", "\u23F0", "Pipeline scheduled"),
}


def floating(widget):
    widget.setWindowFlags(FLOAT_FLAGS)
    widget.setAttribute(Qt.WA_TranslucentBackground)
    widget.setAttribute(Qt.WA_ShowWithoutActivating)


class Bubble(QWidget):
    """Small talk: a rounded bubble with a tail, text wrapped to fit."""
    PAD, TAIL, SHADOW, MAXW = 11, 9, 10, 230

    def __init__(self, ui_scale=1.0):
        super().__init__()
        floating(self)
        self.text = ""
        self.font_ = QFont("Segoe UI")
        self.font_.setPointSizeF(9.5)
        self.frames_left = 0
        self.sticky = False
        self.ui_scale = ui_scale

    def show_text(self, text, seconds=3.5, fps=40):
        self.text = text
        fm = QFontMetrics(self.font_)
        r = fm.boundingRect(QRectF(0, 0, self.MAXW, 1000).toRect(), Qt.TextWordWrap, text)
        self.text_w, self.text_h = r.width() + 2, r.height()
        w = self.text_w + 2 * self.PAD + 2 * self.SHADOW
        h = self.text_h + 2 * self.PAD + self.TAIL + 2 * self.SHADOW
        self.resize(int(w), int(h))
        self.frames_left = int(seconds * fps)
        self.show()
        self.raise_()
        self.update()

    def follow(self, x, top_y):
        if not self.isVisible():
            return
        self.frames_left -= 1
        if self.frames_left <= 0:
            self.hide()
            return
        self.move(int(x - self.width() / 2), int(top_y - self.height() + self.SHADOW))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self.SHADOW
        body = QRectF(s, s, self.width() - 2 * s, self.height() - 2 * s - self.TAIL)
        cx = body.center().x()
        path = QPainterPath()
        path.addRoundedRect(body, 12, 12)
        tail = QPainterPath(QPointF(cx - 8, body.bottom() - 1))
        tail.lineTo(cx, body.bottom() + self.TAIL)
        tail.lineTo(cx + 8, body.bottom() - 1)
        tail.closeSubpath()
        path = path.united(tail)
        sh = path.translated(0, 3)                      # soft shadow: widening faint strokes
        p.setBrush(Qt.NoBrush)
        for width in (14, 10, 6, 3):
            pen = QPen(QColor(40, 20, 10, 9), width)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.drawPath(sh)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(40, 20, 10, 30))
        p.drawPath(sh)
        p.setBrush(QColor("#fffdf8"))
        p.setPen(QPen(QColor(0, 0, 0, 28), 1))
        p.drawPath(path)
        p.setPen(QColor("#2b1d1a"))
        p.setFont(self.font_)
        p.drawText(body.adjusted(self.PAD, self.PAD, -self.PAD, -self.PAD), Qt.TextWordWrap, self.text)


class ReminderCard(QWidget):
    """A reminder with real buttons. Stays until answered (or 90 s)."""

    def __init__(self):
        super().__init__()
        floating(self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 12, 16, 20)
        self.card = QFrame()
        self.card.setObjectName("card")
        shadow = QGraphicsDropShadowEffect(self.card)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(30, 15, 10, 90))
        self.card.setGraphicsEffect(shadow)
        outer.addWidget(self.card)

        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(14, 12, 12, 12)
        lay.setSpacing(8)
        top = QHBoxLayout()
        self.icon = QLabel()
        self.icon.setFixedSize(34, 34)
        self.icon.setAlignment(Qt.AlignCenter)
        self.title = QLabel()
        self.title.setObjectName("title")
        close = QPushButton("\u00d7")
        close.setObjectName("close")
        close.setFixedSize(24, 24)
        close.setCursor(Qt.PointingHandCursor)
        close.clicked.connect(self.dismiss)
        top.addWidget(self.icon)
        top.addSpacing(6)
        top.addWidget(self.title, 1)
        top.addWidget(close, 0, Qt.AlignTop)
        lay.addLayout(top)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setObjectName("text")
        self.text.setMinimumWidth(230)
        self.text.setMaximumWidth(260)
        lay.addWidget(self.text)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(8)
        lay.addLayout(self.buttons)

        self.frames_left = 0
        self.sticky = False
        self._hover = False

    def present(self, kind, text, actions, seconds=90, fps=40):
        """actions: [(label, callback, primary)]"""
        accent, icon, title = KINDS.get(kind, KINDS["custom"])
        self.setStyleSheet(f"""
            #card {{ background: #ffffff; border-radius: 14px; border-top: 4px solid {accent}; }}
            #title {{ font: 600 10.5pt 'Segoe UI'; color: #22180f; }}
            #text {{ font: 10pt 'Segoe UI'; color: #3d3029; }}
            QPushButton {{ font: 600 9.5pt 'Segoe UI'; padding: 6px 12px; border-radius: 8px;
                           background: #f2efea; color: #3d3029; border: none; }}
            QPushButton:hover {{ background: #e8e3dc; }}
            QPushButton[primary="true"] {{ background: {accent}; color: white; }}
            QPushButton[primary="true"]:hover {{ background: {QColor(accent).darker(112).name()}; }}
            QPushButton#close {{ background: transparent; color: #9a8f86; font: 14pt 'Segoe UI';
                                 padding: 0; }}
            QPushButton#close:hover {{ color: #3d3029; }}
        """)
        self.icon.setText(icon)
        self.icon.setStyleSheet(f"background: {QColor(accent).lighter(185).name()}; border-radius: 17px;"
                                f"font: 15pt 'Segoe UI Emoji';")
        self.title.setText(title)
        self.text.setText(text)
        while self.buttons.count():
            w = self.buttons.takeAt(0).widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self.buttons.addStretch(1)
        for label, cb, primary in actions:
            b = QPushButton(label)
            b.setCursor(Qt.PointingHandCursor)
            b.setProperty("primary", "true" if primary else "false")
            b.clicked.connect(lambda _=False, cb=cb: self._run(cb))
            self.buttons.addWidget(b)
        self.adjustSize()
        self.frames_left = int(seconds * fps)
        self.sticky = True
        self.show()
        self.raise_()

    def _run(self, cb):
        self.dismiss()
        if cb:
            QTimer.singleShot(0, cb)

    def dismiss(self):
        self.sticky = False
        self.hide()

    def enterEvent(self, e):
        self._hover = True

    def leaveEvent(self, e):
        self._hover = False

    def follow(self, x, top_y):
        if not self.isVisible():
            return
        if not self._hover:
            self.frames_left -= 1
        if self.frames_left <= 0:
            self.dismiss()
            return
        self.move(int(x - self.width() / 2), int(top_y - self.height() + 14))
