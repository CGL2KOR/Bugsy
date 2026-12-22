"""The Settings window: General, Avatar, Reminders, Meetings, Pipelines, Today."""
import datetime as dt

from PySide6.QtCore import QDate, Qt, QTime, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDialog,
                               QScrollArea,
                               QFileDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMessageBox, QProgressBar,
                               QPushButton, QSlider, QSpinBox, QTableWidget, QTableWidgetItem,
                               QTabWidget, QTimeEdit, QVBoxLayout, QWidget)

from . import autostart, avatar, avatar3d, depth, phrases, pipelines, renderer, secret, skins, style, voice
from .avatar import to_qimage
from .config import SKIN_ORDER
from .reminders import fmt12, parse_hhmm, parse_times

DAYS = ["M", "T", "W", "T", "F", "S", "S"]
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
REPEATS = ["daily", "weekdays", "once"]
STYLES = [("default", "Robot (default)"), ("flat", "My picture"), ("3d", "My picture in 3D")]
TIME_FMT = "h:mm AP"


def _time(text, default="09:00"):
    try:
        t = parse_hhmm(text or default)
    except ValueError:
        t = parse_hhmm(default)
    return QTime(t.hour, t.minute)


def _card():
    f = QFrame()
    f.setObjectName("card")
    return f


def _label(text, name=None, wrap=False):
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    return lab


class Toggle(QCheckBox):
    """A Windows 11 style on/off switch (still a QCheckBox underneath)."""

    def __init__(self, checked=False, parent=None):
        super().__init__(parent)
        self.setChecked(bool(checked))
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(44, 24)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, _):
        from PySide6.QtGui import QColor, QPainter, QPen
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = style.theme() if not hasattr(self, "_t") else self._t
        self._t = t
        on = self.isChecked()
        if not self.isEnabled():
            p.setOpacity(0.4)
        r = self.rect().adjusted(1, 1, -1, -1)
        if on:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t["accent"]))
        else:
            p.setPen(QPen(QColor(t["toggle_off"]), 1.2))
            p.setBrush(QColor(t["input"]))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = 12 if on else 10
        cx = r.right() - 5 - d if on else r.left() + 6
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(t["on_accent"]) if on else QColor(t["toggle_off"]))
        p.drawEllipse(int(cx), int(r.center().y() - d / 2 + 1), d, d)
        p.end()


class SettingsWindow(QDialog):
    def __init__(self, app, tab=0):
        super().__init__()
        self.app, self.st = app, app.store
        self.setWindowTitle("Bugsy settings")
        self.setWindowIcon(QIcon(avatar3d.icon_pixmap(64)))
        self.setStyleSheet(style.dialog_qss())
        self.setMinimumSize(680, 460)
        self.setWindowFlag(Qt.WindowStaysOnTopHint)
        self.preview_frames, self.preview_i, self.preview_job = [], 0, None

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # sidebar: who we are + where you are
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(200)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(12, 18, 12, 18)
        sv.setSpacing(4)
        brand = QHBoxLayout()
        brand.setContentsMargins(8, 0, 0, 10)
        icon = QLabel()
        icon.setPixmap(avatar3d.icon_pixmap(34))
        brand.addWidget(icon)
        brand.addSpacing(6)
        brand.addWidget(_label("Bugsy", "brand"))
        brand.addStretch(1)
        sv.addLayout(brand)
        from PySide6.QtWidgets import QListWidget
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setFocusPolicy(Qt.NoFocus)
        sv.addWidget(self.nav, 1)
        root.addWidget(side)

        main = QVBoxLayout()
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)
        self.page_title = _label("", "pagetitle")
        self.page_title.setContentsMargins(36, 22, 36, 10)
        main.addWidget(self.page_title)

        self.tabs = QTabWidget()
        self.tabs.tabBar().hide()
        pages = [("General", self.page_general), ("Avatar", self.page_avatar),
                 ("Reminders", self.page_reminders), ("Meetings", self.page_meetings),
                 ("Pipelines", self.page_pipelines), ("Today", self.page_today),
                 ("Notes", self.page_notes)]
        for name, build in pages:
            self.tabs.addTab(self._scroll(build()), name)
            self.nav.addItem(name)
        self.nav.currentRowChanged.connect(self.tabs.setCurrentIndex)
        self.tabs.currentChanged.connect(self._page_changed)
        main.addWidget(self.tabs, 1)

        foot = QFrame()
        foot.setObjectName("footer")
        buttons = QHBoxLayout(foot)
        buttons.setContentsMargins(36, 12, 24, 12)
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.close)
        save = QPushButton("Save")
        save.setObjectName("primary")
        save.setMinimumWidth(96)
        save.clicked.connect(self.save)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        main.addWidget(foot)
        root.addLayout(main, 1)
        self.tabs.setCurrentIndex(min(tab, self.tabs.count() - 1))
        self._page_changed(self.tabs.currentIndex())

        self.fit_to_screen()
        QTimer.singleShot(0, self.fit_to_screen)     # again once fonts and layouts have settled
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.animate)
        self.timer.start(70)
        self.refresh_avatar_preview()

    def preview_theme(self, *_):
        style.MODE = self.theme_box.currentData()
        self.apply_theme()

    def apply_theme(self):
        from . import winapi
        self.setStyleSheet(style.dialog_qss())
        for t in self.findChildren(Toggle):
            if hasattr(t, "_t"):
                del t._t
            t.update()
        winapi.set_dark_titlebar(self, style.is_dark())
        if hasattr(self, "ci_state"):
            self.update_ci_status()

    def showEvent(self, e):
        super().showEvent(e)
        from . import winapi
        winapi.set_dark_titlebar(self, style.is_dark())

    def _page_changed(self, i):
        if self.nav.currentRow() != i:
            self.nav.setCurrentRow(i)
        self.page_title.setText(self.tabs.tabText(i))

    def fit_to_screen(self):
        """Open at a size that fits the screen; long tabs scroll."""
        from PySide6.QtGui import QGuiApplication
        screen = QGuiApplication.primaryScreen()
        if not screen:
            self.resize(900, 720)
            return
        area = screen.availableGeometry()
        w = min(1280, int(area.width() * 0.92))
        h = min(980, int(area.height() * 0.92))
        self.resize(w, h)
        self.move(area.x() + (area.width() - w) // 2, area.y() + (area.height() - h) // 2)

    def _scroll(self, page):
        page.setMaximumWidth(820)               # don't stretch forms across a wide window
        holder = QWidget()
        holder.setObjectName("page")
        h = QHBoxLayout(holder)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(page, 100)
        h.addStretch(1)
        area = QScrollArea()
        area.setWidget(holder)
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setStyleSheet("QScrollArea { background: transparent; }")
        area.viewport().setAutoFillBackground(False)
        return area

    # ---- pages ----------------------------------------------------------------
    def _page(self):
        w = QWidget()
        w.setObjectName("page")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(36, 4, 28, 28)
        lay.setSpacing(8)
        return w, lay

    def _form_card(self, lay, title=None):
        if title:
            lay.addWidget(_label(title, "h2"))
        card = _card()
        form = QFormLayout(card)
        form.setContentsMargins(16, 12, 16, 12)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(10)
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        lay.addWidget(card)
        return form

    def _w(self, widget, width=260):
        widget.setFixedWidth(width)
        return widget

    def page_general(self):
        st = self.st
        w, lay = self._page()

        rows = self._group(lay, "Companions")
        self.count = QSpinBox()
        self.count.setRange(1, 4)
        self.count.setValue(st["pet_count"])
        rows.addWidget(self._row("How many", "Up to 4 robots on your screen", self._w(self.count, 96)))
        self.names = QLineEdit(", ".join(st["names"]))
        self.names.setPlaceholderText("Bugsy, Buzz")
        rows.addWidget(self._row("Names", "Separate with commas, one per companion", self._w(self.names)))
        self.scale = self._slider(60, 200, int(st["scale"] * 100), "%")
        rows.addWidget(self._row("Size", None, self._w(self.scale[0])))
        self.speed = self._slider(40, 250, int(st["speed"] * 100), "%")
        rows.addWidget(self._row("Speed", None, self._w(self.speed[0])))
        self.skin = QComboBox()
        for k in SKIN_ORDER:
            self.skin.addItem(QIcon(renderer.bug_icon(40, k)), skins.get(k)["label"], k)
        self.skin.setCurrentIndex(max(0, SKIN_ORDER.index(st["first_skin"])
                                      if st["first_skin"] in SKIN_ORDER else 0))
        rows.addWidget(self._row("Bug colours", "Only for the classic bug style", self._w(self.skin)))

        rows = self._group(lay, "Personality and look")
        self.persona = QComboBox()
        for key, (label, *_rest) in phrases.PERSONALITIES.items():
            self.persona.addItem(label, key)
        self.persona.setCurrentIndex(max(0, self.persona.findData(st["personality"])))
        rows.addWidget(self._row("Personality", "Cheerful, Grumpy engineer, Calm or Hyper",
                                 self._w(self.persona)))
        self.theme_box = QComboBox()
        for key, text in (("system", "Use my Windows theme"), ("light", "Light"), ("dark", "Dark")):
            self.theme_box.addItem(text, key)
        self.theme_box.setCurrentIndex(max(0, self.theme_box.findData(st["theme"])))
        self.theme_box.currentIndexChanged.connect(self.preview_theme)
        rows.addWidget(self._row("App theme", "Colours of Settings and menus", self._w(self.theme_box)))
        self.signs = Toggle(st["feeling_signs"])
        rows.addWidget(self._row("Feeling signs", "Small icons above the head when you are near",
                                 self.signs))

        rows = self._group(lay, "Behaviour")
        self.owner = QLineEdit(st["owner_name"])
        self.owner.setPlaceholderText("Your name")
        rows.addWidget(self._row("Your name", "Used in greetings", self._w(self.owner)))
        self.chatty = Toggle(st["chatty"])
        rows.addWidget(self._row("Small talk", "Speech bubbles now and then", self.chatty))
        self.follow = Toggle(st["follow_cursor"])
        rows.addWidget(self._row("Follow my cursor", "Walks towards the mouse sometimes", self.follow))
        self.fullscreen = Toggle(st["hide_on_fullscreen"])
        rows.addWidget(self._row("Hide in full screen", "Games, slides and videos", self.fullscreen))
        self.sound = Toggle(st["sound"])
        rows.addWidget(self._row("Reminder sound", "A soft chime with each reminder card", self.sound))
        self.auto = Toggle(autostart.is_enabled() or st["autostart"])
        rows.addWidget(self._row("Start with Windows", None, self.auto))

        rows = self._group(lay, "Voice")
        self.voice_on = Toggle(st["voice"])
        rows.addWidget(self._row("Read reminders aloud", "Your reminders and meeting reminders only",
                                 self.voice_on))
        self.voice_lang = QComboBox()
        self.voice_lang.addItem(voice.language_name(st["voice_lang"]), st["voice_lang"])
        self.voice_lang.currentIndexChanged.connect(self.refresh_voice_list)
        rows.addWidget(self._row("Language", None, self._w(self.voice_lang)))
        self.voice_pick = QComboBox()
        self.voice_pick.addItem("Loading voices\u2026", st["voice_key"])
        self.voice_hint = _label("", "rdesc", wrap=True)
        self.voice_hint.hide()
        self.voice_settings_btn = QPushButton("Add voices\u2026")
        self.voice_settings_btn.clicked.connect(voice.open_speech_settings)
        self.voice_settings_btn.hide()
        hint = QWidget()
        hl = QVBoxLayout(hint)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(self.voice_hint)
        rows.addWidget(self._row("Voice", None, self.voice_settings_btn, self._w(self.voice_pick),
                                 desc_widget=hint))
        self.all_voices = []
        self.voice_rate = self._slider(-5, 5, int(st["voice_rate"]), "")
        rows.addWidget(self._row("Speaking speed", None, self._w(self.voice_rate[0])))
        self.voice_volume = self._slider(10, 100, int(st["voice_volume"]), "%")
        rows.addWidget(self._row("Volume", None, self._w(self.voice_volume[0])))
        test = QPushButton("Test voice")
        test.clicked.connect(self.test_voice)
        rows.addWidget(self._row("Try it", "Plays a sample meeting reminder" if voice.available()
                                 else "Speaking needs Windows", test))
        self.voices_job = self.app.workers.submit(voice.list_voices)
        lay.addStretch(1)
        return w

    def fill_voices(self):
        job = getattr(self, "voices_job", None)
        if not (job and job.done()):
            return
        self.voices_job = None
        self.all_voices = job.result() or []
        langs = sorted({v.lang for v in self.all_voices} | {voice.DEFAULT_LANG, self.st["voice_lang"]},
                       key=lambda c: (c != voice.DEFAULT_LANG, voice.language_name(c)))
        want = self.st["voice_lang"]
        self.voice_lang.blockSignals(True)
        self.voice_lang.clear()
        for code in langs:
            n = sum(1 for v in self.all_voices if v.lang == code)
            self.voice_lang.addItem(f"{voice.language_name(code)}  ({n} voice{'s' if n != 1 else ''})", code)
        self.voice_lang.setCurrentIndex(max(0, self.voice_lang.findData(want)))
        self.voice_lang.blockSignals(False)
        self.refresh_voice_list()

    def refresh_voice_list(self, *_):
        lang = self.voice_lang.currentData()
        current = self.voice_pick.currentData() or self.st["voice_key"]
        voices = [v for v in self.all_voices if v.lang == lang]
        self.voice_pick.clear()
        for v in voices:
            self.voice_pick.addItem(v.label, v.key)
        if voices:
            self.voice_pick.setCurrentIndex(max(0, self.voice_pick.findData(current)))
            self.voice_pick.setEnabled(True)
            self.voice_hint.hide()
            self.voice_settings_btn.hide()
        else:
            self.voice_pick.addItem("No voice installed for this language", "")
            self.voice_pick.setEnabled(False)
            name = voice.language_name(lang)
            self.voice_hint.setText(
                f"To add one: Windows Settings > Time & language > Speech > Add voices > {name}. "
                "Then reopen this window. Until then the default Windows voice is used.")
            self.voice_hint.show()
            self.voice_settings_btn.setVisible(voice.available())

    def voice_settings(self):
        return (self.voice_on.isChecked(), self.voice_pick.currentData() or "",
                self.voice_lang.currentData() or voice.DEFAULT_LANG,
                self.voice_rate[1].value(), self.voice_volume[1].value())

    def test_voice(self):
        name = self.owner.text().strip()
        hey = f"Hey {name}, " if name else "Hey, "
        self.app.voice.say(hey + "meeting reminder. Sprint review at 3:00 PM. It starts in 5 minutes.",
                           force=True, override=self.voice_settings())

    def page_avatar(self):
        st = self.st
        w, lay = self._page()
        row = QHBoxLayout()
        row.setSpacing(20)
        left = QVBoxLayout()
        left.setSpacing(4)

        rows = self._group(left, "Your avatar")
        self.style_box = QComboBox()
        for key, label in STYLES:
            self.style_box.addItem(label, key)
        self.style_box.addItem("3D model file (.glb, .gltf, .obj)", "model")
        self.style_box.addItem("Classic bug", "bug")
        cur = st["avatar_style"]
        if cur == "3d" and avatar3d.is_model_file(st["avatar_path"]):
            cur = "model"
        self.style_box.setCurrentIndex(max(0, self.style_box.findData(cur)))
        self.style_box.currentIndexChanged.connect(self.refresh_avatar_preview)
        rows.addWidget(self._row("Style", None, self._w(self.style_box, 210)))
        self.avatar_path = QLineEdit(st["avatar_path"])
        self.avatar_path.setPlaceholderText("Choose a picture or 3D model\u2026")
        browse = QPushButton("Browse\u2026")
        browse.clicked.connect(self.browse_avatar)
        file_row = QFrame()
        file_row.setObjectName("srow")
        fh = QHBoxLayout(file_row)
        fh.setContentsMargins(18, 10, 14, 10)
        fh.setSpacing(10)
        fh.addWidget(_label("File", "rtitle"))
        fh.addSpacing(20)
        fh.addWidget(self.avatar_path, 1)
        fh.addWidget(browse)
        rows.addWidget(file_row)
        self.remove_bg = Toggle(st["avatar_remove_bg"])
        self.remove_bg.toggled.connect(self.refresh_avatar_preview)
        rows.addWidget(self._row("Remove plain background", "For pictures", self.remove_bg))
        self.front = QComboBox()
        for deg in (0, 90, 180, 270):
            self.front.addItem(f"Turn {deg}\u00b0", deg)
        self.front.setCurrentIndex(max(0, self.front.findData(st["avatar_front_yaw"])))
        self.front.currentIndexChanged.connect(self.refresh_avatar_preview)
        rows.addWidget(self._row("Model facing", "For 3D models", self._w(self.front, 140)))

        rows = self._group(left, "AI depth for 3D pictures")
        self.ai = Toggle(st["avatar_ai_depth"])
        self.ai.toggled.connect(self.refresh_avatar_preview)
        self.ai_status = _label("", "rdesc", wrap=True)
        rows.addWidget(self._row("Use AI depth", None, self.ai, desc_widget=self.ai_status))
        self.ai_button = QPushButton("Download depth model (95 MB)")
        self.ai_button.clicked.connect(self.download_depth)
        self.ai_bar = QProgressBar()
        self.ai_bar.setRange(0, 100)
        self.ai_bar.setTextVisible(False)
        self.ai_bar.setFixedHeight(6)
        dl = QWidget()
        dv = QVBoxLayout(dl)
        dv.setContentsMargins(0, 4, 0, 0)
        dv.addWidget(self.ai_button, 0, Qt.AlignLeft)
        dv.addWidget(self.ai_bar)
        left.addWidget(dl)
        left.addStretch(1)
        row.addLayout(left, 3)

        right = QVBoxLayout()
        right.setSpacing(4)
        right.addWidget(_label("Preview", "h2"))
        stage = QFrame()
        stage.setObjectName("srow")
        stage.setMinimumSize(190, 300)
        sl = QVBoxLayout(stage)
        sl.setContentsMargins(12, 12, 12, 12)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(170, 240)
        self.preview_note = _label("", "rdesc", wrap=True)
        self.preview_note.setAlignment(Qt.AlignCenter)
        sl.addWidget(self.preview, 1)
        sl.addWidget(self.preview_note)
        right.addWidget(stage)
        right.addStretch(1)
        row.addLayout(right, 2)
        lay.addLayout(row)
        self.update_ai_status()
        return w

    def page_reminders(self):
        st = self.st
        w, lay = self._page()
        rows = self._group(lay, "Work hours")
        hours = QWidget()
        hh = QHBoxLayout(hours)
        hh.setContentsMargins(0, 0, 0, 0)
        hh.setSpacing(8)
        self.work_start = QTimeEdit(_time(st["work_start"]))
        self.work_end = QTimeEdit(_time(st["work_end"], "18:30"))
        for t in (self.work_start, self.work_end):
            t.setDisplayFormat(TIME_FMT)
            t.setFixedWidth(118)
        hh.addWidget(self.work_start)
        hh.addWidget(_label("to", "rdesc"))
        hh.addWidget(self.work_end)
        rows.addWidget(self._row("Hours", "Used for the goodbye wave and finds", hours))
        days = QWidget()
        dh = QHBoxLayout(days)
        dh.setContentsMargins(0, 0, 0, 0)
        dh.setSpacing(6)
        self.day_buttons = []
        for i, d in enumerate(DAYS):
            b = QPushButton(d)
            b.setObjectName("day")
            b.setCheckable(True)
            b.setChecked(i in st["work_days"])
            b.setToolTip(DAY_NAMES[i])
            self.day_buttons.append(b)
            dh.addWidget(b)
        rows.addWidget(self._row("Work days", None, days))
        self.focus_min = self._spin(5, 180, st["focus_minutes"], " min")
        rows.addWidget(self._row("Focus session", "Length of a focus session from the menu",
                                 self._w(self.focus_min, 110)))

        self.custom = [dict(r) for r in st["custom_reminders"]]
        rows = self._group(lay, "My reminders")
        self.custom_list = QVBoxLayout()
        self.custom_list.setSpacing(4)
        rows.addLayout(self.custom_list)
        add = QFrame()
        add.setObjectName("srow")
        ah = QHBoxLayout(add)
        ah.setContentsMargins(14, 10, 14, 10)
        ah.setSpacing(8)
        self.c_text = QLineEdit()
        self.c_text.setPlaceholderText("e.g. Fill in my timesheet")
        self.c_text.returnPressed.connect(self.add_custom)
        self.c_time = QTimeEdit(QTime(17, 30))
        self.c_time.setDisplayFormat(TIME_FMT)
        self.c_time.setFixedWidth(118)
        self.c_repeat = QComboBox()
        self.c_repeat.addItems(REPEATS)
        self.c_repeat.setCurrentText("weekdays")
        self.c_repeat.setFixedWidth(120)
        self.c_add = QPushButton("Add")
        self.c_add.setObjectName("primary")
        self.c_add.clicked.connect(self.add_custom)
        self.c_cancel = QPushButton("Cancel")
        self.c_cancel.clicked.connect(self.cancel_custom_edit)
        self.c_cancel.hide()
        self.c_editing = None
        ah.addWidget(self.c_text, 1)
        ah.addWidget(self.c_time)
        ah.addWidget(self.c_repeat)
        ah.addWidget(self.c_cancel)
        ah.addWidget(self.c_add)
        rows.addWidget(add)
        lay.addWidget(_label("Tip: press Ctrl+Alt+N anywhere and type \u201ccall Raj at 4 pm\u201d.", "caption"))
        lay.addStretch(1)
        self.refresh_custom()
        return w

    def page_meetings(self):
        st = self.st
        w, lay = self._page()
        rows = self._group(lay, "Outlook calendar")
        self.outlook = Toggle(st["outlook"])
        rows.addWidget(self._row("Remind me of today's meetings", self.app.outlook_status(), self.outlook))
        self.links = Toggle(st["outlook_links"])
        rows.addWidget(self._row("Find join links", "Teams, Zoom, Google Meet and Webex", self.links))
        self.lead = self._spin(0, 60, st["meeting_lead_min"], " min before")
        rows.addWidget(self._row("Remind me", None, self._w(self.lead, 150)))

        rows = self._group(lay, "Today")
        items = self.app.todays_meetings()
        if not items:
            rows.addWidget(self._row("No meetings today", "Outlook meetings and the ones you add below"))
        for m in items[:10]:
            span = fmt12(m["start"]) + (f" \u2013 {fmt12(m['end'])}" if m.get("end") else "")
            rows.addWidget(self._row(m["title"], span + ("  \u00b7  has a join link"
                                                         if m.get("link") else "")))

        today = dt.date.today().isoformat()
        self.meetings = [dict(m) for m in st["meetings"] if m.get("date", "") >= today]
        rows = self._group(lay, "Meetings added by hand")
        self.meeting_list = QVBoxLayout()
        self.meeting_list.setSpacing(4)
        rows.addLayout(self.meeting_list)
        add = QFrame()
        add.setObjectName("srow")
        g = QGridLayout(add)
        g.setContentsMargins(14, 10, 14, 10)
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(8)
        self.m_title = QLineEdit()
        self.m_title.setPlaceholderText("Title")
        self.m_date = QDateEdit(QDate.currentDate())
        self.m_date.setCalendarPopup(True)
        self.m_date.setDisplayFormat("ddd d MMM")
        self.m_date.setFixedWidth(130)
        self.m_time = QTimeEdit(QTime(15, 0))
        self.m_time.setDisplayFormat(TIME_FMT)
        self.m_time.setFixedWidth(118)
        self.m_time.setToolTip("Starts")
        self.m_end = QTimeEdit(QTime(15, 30))
        self.m_end.setDisplayFormat(TIME_FMT)
        self.m_end.setFixedWidth(118)
        self.m_end.setToolTip("Ends")
        self.m_time.timeChanged.connect(self._keep_end_after_start)
        self.m_link = QLineEdit()
        self.m_link.setPlaceholderText("Join link (optional)")
        b_add = self.m_add = QPushButton("Add")
        b_add.setObjectName("primary")
        b_add.clicked.connect(self.add_meeting)
        self.m_cancel = QPushButton("Cancel")
        self.m_cancel.clicked.connect(self.cancel_meeting_edit)
        self.m_cancel.hide()
        self.m_editing = None
        span = QWidget()
        sh = QHBoxLayout(span)
        sh.setContentsMargins(0, 0, 0, 0)
        sh.setSpacing(6)
        sh.addWidget(self.m_date)
        sh.addSpacing(4)
        sh.addWidget(self.m_time)
        sh.addWidget(_label("to", "rdesc"))
        sh.addWidget(self.m_end)
        sh.addStretch(1)
        g.addWidget(self.m_title, 0, 0, 1, 2)
        g.addWidget(b_add, 0, 2)
        g.addWidget(span, 1, 0, 1, 3)
        g.addWidget(self.m_link, 2, 0, 1, 2)
        g.addWidget(self.m_cancel, 2, 2)
        self.m_error = _label("", "rbad")
        self.m_error.hide()
        g.addWidget(self.m_error, 3, 0, 1, 3)
        g.setColumnStretch(0, 1)
        rows.addWidget(add)
        lay.addStretch(1)
        self.refresh_meetings()
        return w

    # ---- pipelines ------------------------------------------------------------
    def _group(self, lay, title, right=None):
        """A section heading with rows under it; returns the rows' layout."""
        head = QHBoxLayout()
        head.addWidget(_label(title, "h2"))
        head.addStretch(1)
        if right:
            head.addWidget(right, 0, Qt.AlignBottom)
        lay.addLayout(head)
        rows = QVBoxLayout()
        rows.setSpacing(4)
        lay.addLayout(rows)
        return rows

    def _row(self, title, desc=None, *controls, desc_widget=None, lead=None):
        """One settings row: title and description on the left, controls on the right."""
        f = QFrame()
        f.setObjectName("srow")
        f.setMinimumHeight(62)
        h = QHBoxLayout(f)
        h.setContentsMargins(18, 10, 14, 10)
        h.setSpacing(12)
        if lead:
            h.addWidget(lead)
        text = QVBoxLayout()
        text.setSpacing(1)
        text.addStretch(1)
        t = _label(title, "rtitle")
        text.addWidget(t)
        if desc_widget is not None:
            text.addWidget(desc_widget)
        elif desc:
            text.addWidget(_label(desc, "rdesc", wrap=True))
        text.addStretch(1)
        h.addLayout(text, 1)
        for c in controls:
            h.addWidget(c, 0, Qt.AlignVCenter)
        f.title_label = t
        return f

    def page_pipelines(self):
        st = self.st
        w, lay = self._page()
        lay.addWidget(_label("Bugsy keeps an eye on your CI pipelines and tells you when a build "
                             "starts, fails, is fixed or passes. It only reads; it never changes anything.",
                             "rdesc", wrap=True))

        # master switch with live status
        rows = self._group(lay, "Status")
        self.ci_on = Toggle(st["pipelines_on"])
        self.ci_on.toggled.connect(lambda _=None: self.update_ci_status())
        status = QWidget()
        sh = QHBoxLayout(status)
        sh.setContentsMargins(0, 0, 0, 0)
        sh.setSpacing(6)
        self.ci_dot = QLabel()
        self.ci_dot.setFixedSize(8, 8)
        self.ci_state = _label("", "rdesc", wrap=True)
        sh.addWidget(self.ci_dot, 0, Qt.AlignVCenter)
        sh.addWidget(self.ci_state, 1)
        rows.addWidget(self._row("Pipeline alerts", None, self.ci_on, desc_widget=status))

        # account
        rows = self._group(lay, "CI providers")
        change = QPushButton("Change")
        change.clicked.connect(lambda: self.show_gitlab_form(True))
        self.gl_summary_desc = _label("", "rdesc")
        self.gl_summary = self._row("", None, change, desc_widget=self.gl_summary_desc,
                                    lead=_provider_badge("GitLab", "#fc6d26", 32))
        rows.addWidget(self.gl_summary)

        self.gl_form = QFrame()
        self.gl_form.setObjectName("srow")
        fv = QVBoxLayout(self.gl_form)
        fv.setContentsMargins(18, 16, 18, 16)
        fv.setSpacing(12)
        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        self.gl_url = QLineEdit(st["gitlab_url"])
        self.gl_url.setPlaceholderText("https://gitlab.com")
        self.gl_token = QLineEdit(secret.unprotect(st["gitlab_token"]))
        self.gl_token.setEchoMode(QLineEdit.Password)
        self.gl_token.setPlaceholderText("glpat-\u2026")
        self.gl_user = QLineEdit(st["gitlab_username"])
        self.gl_user.setPlaceholderText("Your GitLab username")
        for label, field in (("Server URL", self.gl_url), ("Access token", self.gl_token),
                             ("Username", self.gl_user)):
            lab = _label(label)
            lab.setMinimumWidth(96)
            form.addRow(lab, field)
        fv.addLayout(form)
        btns = QHBoxLayout()
        btns.setSpacing(10)
        howto = QPushButton("Which permissions does the token need?")
        howto.setObjectName("link")
        howto.clicked.connect(self.token_help)
        self.gl_cancel = QPushButton("Cancel")
        self.gl_cancel.clicked.connect(lambda: self.show_gitlab_form(False))
        connect = QPushButton("Connect")
        connect.setObjectName("primary")
        connect.setMinimumWidth(96)
        connect.clicked.connect(self.test_gitlab)
        btns.addWidget(howto)
        btns.addStretch(1)
        btns.addWidget(self.gl_cancel)
        btns.addWidget(connect)
        fv.addLayout(btns)
        self.gl_result = _label("", "rdesc", wrap=True)
        self.gl_result.hide()
        fv.addWidget(self.gl_result)
        rows.addWidget(self.gl_form)
        # other providers: shown, not yet usable
        others = [x for x in pipelines.PROVIDERS if not x[3]]
        icons = QWidget()
        ih = QHBoxLayout(icons)
        ih.setContentsMargins(0, 0, 0, 0)
        ih.setSpacing(6)
        for pid, name, colour, ready in others:
            ic = QLabel()
            ic.setPixmap(_provider_icon(name, colour, 26, False))
            ic.setToolTip(f"{name}: coming soon")
            ih.addWidget(ic)
        pill = _label("Coming soon", "pill")
        ih.addSpacing(8)
        ih.addWidget(pill)
        rows.addWidget(self._row("More providers", ", ".join(x[1] for x in others), icons))

        # projects
        self.gl_pick = QPushButton("Choose from my projects\u2026")
        self.gl_pick.setObjectName("link")
        self.gl_pick.clicked.connect(self.find_gitlab_projects)
        self.gl_rows = self._group(lay, "Projects", self.gl_pick)
        self.gl_projects = [dict(p) for p in st["gitlab_projects"]]
        self.gl_checks = {}            # project -> (ok, text)
        self.gl_check_jobs = []
        self.gl_list = QVBoxLayout()
        self.gl_list.setSpacing(4)
        self.gl_rows.addLayout(self.gl_list)
        add = QFrame()
        add.setObjectName("srow")
        ah = QHBoxLayout(add)
        ah.setContentsMargins(14, 10, 14, 10)
        ah.setSpacing(10)
        self.gl_project = QLineEdit()
        self.gl_project.setPlaceholderText("Paste a project link, e.g. https://gitlab.com/group/project")
        self.gl_project.returnPressed.connect(self.add_gitlab_project)
        b_add = QPushButton("Add project")
        b_add.setObjectName("primary")
        b_add.clicked.connect(self.add_gitlab_project)
        ah.addWidget(self.gl_project, 1)
        ah.addWidget(b_add)
        self.gl_rows.addWidget(add)
        self.gl_find_msg = _label("", "caption", wrap=True)
        self.gl_find_msg.hide()
        lay.addWidget(self.gl_find_msg)

        # notifications
        rows = self._group(lay, "Notify me when")
        always = Toggle(True)
        always.setEnabled(False)
        always.setToolTip("Always on")
        self.ci_success = Toggle(st["pipelines_notify_success"])
        self.ci_start = Toggle(st["pipelines_notify_start"])
        self.ci_mine = Toggle(st["pipelines_only_mine"])
        rows.addWidget(self._row("A build fails or is fixed", "Always on, with a link to the failed job",
                                 always))
        rows.addWidget(self._row("A build passes", "A green card when a pipeline succeeds",
                                 self.ci_success))
        rows.addWidget(self._row("A pipeline starts or is scheduled",
                                 "A short notice that closes by itself", self.ci_start))
        rows.addWidget(self._row("Only my own pipelines",
                                 "Ignore pipelines started by other people", self.ci_mine))
        self.ci_interval = QSpinBox()
        self.ci_interval.setRange(15, 900)
        self.ci_interval.setSingleStep(15)
        self.ci_interval.setSuffix(" s")
        self.ci_interval.setValue(int(st["pipelines_interval"]))
        self.ci_interval.setFixedWidth(96)
        rows.addWidget(self._row("Check every", "Every 20 seconds while a pipeline is running",
                                 self.ci_interval))
        lay.addStretch(1)

        self.gl_job = self.gl_find_job = None
        self.show_gitlab_form(not self.gl_token.text().strip())
        for p in self.gl_projects:
            self._check_project(p["project"])
        self.refresh_gitlab_projects()
        return w

    def show_gitlab_form(self, editing):
        has_token = bool(self.gl_token.text().strip())
        self.gl_form.setVisible(editing)
        self.gl_summary.setVisible(not editing)
        self.gl_cancel.setVisible(has_token)
        if not editing:
            host = self.gl_url.text().strip().split("://")[-1].strip("/") or "gitlab.com"
            user = self.gl_user.text().strip()
            self.gl_summary.title_label.setText(host)
            self.gl_summary_desc.setText(f"Connected as {user}" if user else "Connected")
            self.gl_result.hide()
        self.update_ci_status()

    def token_help(self):
        box = QMessageBox(self)
        box.setWindowTitle("GitLab access token")
        box.setTextFormat(Qt.RichText)
        box.setText(
            "<b>In GitLab:</b> avatar \u203a Edit profile \u203a Access \u203a Personal access tokens "
            "\u203a Generate token.<br><br>"
            "<b>Fine-grained token</b> (recommended), add these permissions, all <i>Read</i>:"
            "<table cellpadding=3 style='margin-top:4px'>"
            "<tr><td>\u2022 Pipeline</td><td>Read</td><td><i>required</i>: pipelines and failed jobs</td></tr>"
            "<tr><td>\u2022 User</td><td>Read</td><td><i>optional</i>: fills in your username</td></tr>"
            "<tr><td>\u2022 Project</td><td>Read</td><td><i>optional</i>: \u201cChoose from my projects\u201d</td></tr>"
            "</table><br>"
            "Pick the projects (or groups) you want to watch as the token's scope.<br><br>"
            "<b>Classic token:</b> tick only <b>read_api</b>.<br><br>"
            "Bugsy only reads. The token is stored encrypted for your Windows account.")
        box.exec()

    def update_ci_status(self):
        if not hasattr(self, "ci_state") or not hasattr(self, "gl_projects"):
            return
        token = self.gl_token.text().strip()
        if not self.ci_on.isChecked():
            level, text = "off", "Off"
        elif not token:
            level, text = "warn", "Connect your GitLab account to start"
        elif not self.gl_projects:
            level, text = "warn", "Add a project to watch"
        else:
            level, text = self.app.pipeline_status()
            saved = [p["project"] for p in self.st["gitlab_projects"]]
            if [p["project"] for p in self.gl_projects] != saved or level != "ok":
                if not (level == "warn" and not text.startswith(("No projects", "Add your", "Save"))):
                    level, text = "warn", "Ready \u2014 click Save to start watching"
        colour = {"ok": "#2f9e44", "warn": "#f08c00"}.get(level, "#adb5bd")
        self.ci_dot.setStyleSheet(f"background: {colour}; border-radius: 4px;")
        if self.ci_state.text() != text:
            self.ci_state.setText(text)

    def refresh_gitlab_projects(self):
        while self.gl_list.count():
            item = self.gl_list.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().setParent(None)
        if not self.gl_projects:
            empty = QFrame()
            empty.setObjectName("srow")
            el = QVBoxLayout(empty)
            el.setContentsMargins(18, 14, 18, 14)
            el.addWidget(_label("No projects yet. Open a project in GitLab, copy the address "
                                "from the browser and paste it below.", "rdesc", wrap=True))
            self.gl_list.addWidget(empty)
        for i, p in enumerate(self.gl_projects):
            check = self.gl_checks.get(p["project"])
            colour = "#adb5bd" if check is None else ("#2f9e44" if check[0] else "#e03131")
            dot = QLabel()
            dot.setFixedSize(10, 10)
            dot.setStyleSheet(f"background: {colour}; border-radius: 5px;")
            branches = (p.get("branches") or "*").strip()
            sub = "All branches" if branches == "*" else f"Branches: {branches}"
            sub += "  \u00b7  " + ("Checking\u2026" if check is None else check[1].capitalize())
            desc = _label(sub, "rbad" if check is not None and not check[0] else "rdesc")
            br = QPushButton("Branches")
            br.clicked.connect(lambda _=False, i=i: self.edit_branches(i))
            x = QPushButton("\u2715")
            x.setObjectName("x")
            x.setToolTip("Stop watching this project")
            x.clicked.connect(lambda _=False, i=i: self.remove_gitlab_project(i))
            self.gl_list.addWidget(self._row(p["project"], None, br, x, desc_widget=desc, lead=dot))
        self.update_ci_status()

    def edit_branches(self, i):
        from PySide6.QtWidgets import QInputDialog
        p = self.gl_projects[i]
        cur = "" if (p.get("branches") or "*").strip() == "*" else p["branches"]
        text, ok = QInputDialog.getText(self, "Branches", f"Branches to watch in {p['project']}\n"
                                        "Leave empty for all, or e.g.  main, release/*", text=cur)
        if ok:
            p["branches"] = text.strip() or "*"
            self.refresh_gitlab_projects()

    def _check_project(self, project):
        self.gl_checks.pop(project, None)
        url, token = self.gl_url.text().strip(), self.gl_token.text().strip()
        if not token:
            self.gl_checks[project] = (False, "connect to GitLab first")
            return
        self.gl_check_jobs.append((project, self.app.workers.submit(
            pipelines.check_project, url, token, project)))

    def add_gitlab_project(self, project=None):
        project = pipelines.normalize_project(project if isinstance(project, str) else self.gl_project.text())
        self.gl_project.clear()
        if not project or any(p["project"] == project for p in self.gl_projects):
            return
        self.gl_projects.append({"project": project, "branches": "*"})
        self._check_project(project)
        if not self.ci_on.isChecked():
            self.ci_on.setChecked(True)
        self.refresh_gitlab_projects()

    def remove_gitlab_project(self, i):
        if 0 <= i < len(self.gl_projects):
            del self.gl_projects[i]
            self.refresh_gitlab_projects()

    def find_gitlab_projects(self):
        self.gl_find_msg.setText("Looking for your projects\u2026")
        self.gl_find_msg.show()
        url, token = self.gl_url.text().strip(), self.gl_token.text().strip()
        self.gl_find_job = self.app.workers.submit(pipelines.find_projects, url, token)

    def pick_projects(self, found):
        from PySide6.QtWidgets import QListWidget, QListWidgetItem
        dlg = QDialog(self)
        dlg.setWindowTitle("Your GitLab projects")
        dlg.setStyleSheet(style.dialog_qss())
        dlg.resize(460, 440)
        v = QVBoxLayout(dlg)
        v.addWidget(_label("Tick the projects to watch.", "muted"))
        flt = QLineEdit()
        flt.setPlaceholderText("Filter\u2026")
        v.addWidget(flt)
        lst = QListWidget()
        have = {p["project"] for p in self.gl_projects}
        for name in found:
            it = QListWidgetItem(name)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if name in have else Qt.Unchecked)
            lst.addItem(it)
        v.addWidget(lst, 1)
        flt.textChanged.connect(lambda t: [lst.item(i).setHidden(t.lower() not in lst.item(i).text().lower())
                                           for i in range(lst.count())])
        b = QHBoxLayout()
        b.addStretch(1)
        cancel, ok = QPushButton("Cancel"), QPushButton("Add selected")
        ok.setObjectName("primary")
        cancel.clicked.connect(dlg.reject)
        ok.clicked.connect(dlg.accept)
        b.addWidget(cancel)
        b.addWidget(ok)
        v.addLayout(b)
        if dlg.exec():
            for i in range(lst.count()):
                it = lst.item(i)
                if it.checkState() == Qt.Checked and it.text() not in have:
                    self.add_gitlab_project(it.text())

    def test_gitlab(self):
        self.gl_result.setStyleSheet("")
        self.gl_result.setText("Connecting\u2026")
        self.gl_result.show()
        url, token = self.gl_url.text().strip(), self.gl_token.text().strip()
        self.gl_job = self.app.workers.submit(pipelines.test_connection, url, token, None)

    def check_gitlab_job(self):
        if not hasattr(self, "gl_rows"):
            return
        job = self.gl_job
        if job and job.done():
            self.gl_job = None
            ok, msg, username = job.result()
            if username and not self.gl_user.text().strip():
                self.gl_user.setText(username)
            if ok:
                self.show_gitlab_form(False)
                for p in self.gl_projects:          # re-check projects with the new details
                    self._check_project(p["project"])
                self.refresh_gitlab_projects()
            else:
                self.gl_result.setText("\u26A0  " + msg.replace("Could not connect: ", ""))
                self.gl_result.setStyleSheet(f"color: {style.theme()['bad']};")
        changed = False
        for item in list(self.gl_check_jobs):
            project, fut = item
            if fut.done():
                self.gl_check_jobs.remove(item)
                try:
                    self.gl_checks[project] = fut.result()
                except Exception as e:      # noqa: BLE001
                    self.gl_checks[project] = (False, str(e))
                changed = True
        if changed:
            self.refresh_gitlab_projects()
        job = self.gl_find_job
        if job and job.done():
            self.gl_find_job = None
            found, msg = job.result()
            if found:
                self.gl_find_msg.hide()
                self.pick_projects(found)
            else:
                self.gl_find_msg.setText("\u26A0  " + (msg or "No projects found for this token."))
        self._ci_tick = getattr(self, "_ci_tick", 0) + 1
        if self._ci_tick % 15 == 0:
            self.update_ci_status()

    def page_today(self):
        st, t = self.st, self.st.today()
        w, lay = self._page()
        lay.addWidget(_label(f"{dt.date.today():%A, %d %B}", "rdesc"))
        grid = QGridLayout()
        grid.setSpacing(8)
        tiles = [("\U0001F514", "Reminders", t.get("custom", 0)),
                 ("\U0001F3AF", "Focus sessions", t.get("focus", 0)),
                 ("\U0001F4C5", "Meetings joined", t.get("meetings", 0)),
                 ("\u2764\ufe0f", "Days together", st.days_together())]
        for i, (icon, label, value) in enumerate(tiles):
            c = QFrame()
            c.setObjectName("srow")
            cl = QVBoxLayout(c)
            cl.setContentsMargins(18, 14, 18, 14)
            cl.setSpacing(2)
            top = QHBoxLayout()
            top.addWidget(_label(label, "rdesc"))
            top.addStretch(1)
            top.addWidget(_label(icon))
            cl.addLayout(top)
            cl.addWidget(_label(str(value), "big"))
            grid.addWidget(c, i // 2, i % 2)
        lay.addSpacing(6)
        lay.addLayout(grid)
        from .character import LEVELS, friendship_level, special_day
        pts = st["friendship"]
        lvl, name, nxt = friendship_level(pts)
        rows = self._group(lay, "Friendship")
        bar = QProgressBar()
        lo = LEVELS[lvl][0]
        bar.setRange(0, 100)
        bar.setValue(100 if nxt is None else int((pts - lo) * 100 / max(1, nxt - lo)))
        bar.setTextVisible(False)
        bar.setFixedWidth(180)
        desc = (f"{pts} points \u00b7 " + ("the highest level!" if nxt is None else
                f"{nxt - pts} more to {LEVELS[lvl + 1][1].lower()}") +
                ". Grows when you pet, feed and visit every day.")
        rows.addWidget(self._row(f"\u2764\ufe0f  {name}", desc, bar))
        _, _, why = special_day(dt.date.today(), st["first_seen"])
        if why:
            lay.addWidget(_label(f"\U0001F389  {why}", "caption"))

        found = st["collection"]
        rows = self._group(lay, f"Bugsy's shelf  ({len(found)} found)")
        shelf = QFrame()
        shelf.setObjectName("srow")
        g = QGridLayout(shelf)
        g.setContentsMargins(16, 12, 16, 12)
        g.setSpacing(6)
        if not found:
            g.addWidget(_label("Nothing yet. Bugsy finds one small thing on most work days.", "rdesc"), 0, 0)
        for i, c in enumerate(found[-40:]):
            cell = _label(c["icon"])
            cell.setStyleSheet("font: 18pt 'Segoe UI Emoji';")
            cell.setAlignment(Qt.AlignCenter)
            cell.setToolTip(f"{c['name'][0].upper() + c['name'][1:]}\nfound {c['date']}")
            cell.setFixedSize(40, 40)
            g.addWidget(cell, i // 10, i % 10)
        g.setColumnStretch(10, 1)
        rows.addWidget(shelf)

        s = st["stats"]
        rows = self._group(lay, "With Bugsy, all time")
        for title, key in (("Fed", "fed"), ("Petted", "petted"), ("Thrown around", "thrown")):
            n = s.get(key, 0)
            rows.addWidget(self._row(title, None, _label(f"{n} time{'s' if n != 1 else ''}", "rdesc")))
        lay.addStretch(1)
        return w

    # ---- small widgets ------------------------------------------------------------
    def _check(self, text, value):
        c = QCheckBox(text)
        c.setChecked(bool(value))
        return c

    def _spin(self, lo, hi, value, suffix, zero_text=None):
        s = QSpinBox()
        s.setRange(lo, hi)
        s.setSingleStep(5)
        s.setValue(int(value or 0))
        s.setSuffix(suffix)
        if zero_text:
            s.setSpecialValueText(zero_text)
        s.setMaximumWidth(170)
        return s

    def _slider(self, lo, hi, value, unit):
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        s = QSlider(Qt.Horizontal)
        s.setRange(lo, hi)
        s.setValue(value)
        lab = QLabel(f"{value}{unit}")
        lab.setMinimumWidth(44)
        s.valueChanged.connect(lambda v: lab.setText(f"{v}{unit}"))
        h.addWidget(s, 1)
        h.addWidget(lab)
        return box, s

    def _table(self, headers):
        t = QTableWidget(0, len(headers))
        t.setHorizontalHeaderLabels(headers)
        t.verticalHeader().setVisible(False)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        t.horizontalHeader().setStretchLastSection(True)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setMinimumHeight(120)
        t.setMaximumHeight(170)
        return t

    # ---- avatar ---------------------------------------------------------------
    def browse_avatar(self):
        model = self.style_box.currentData() == "model"
        filt = ("3D models (*.glb *.gltf *.obj *.ply *.stl)" if model
                else "Images (*.png *.jpg *.jpeg *.webp *.gif *.bmp)")
        path, _ = QFileDialog.getOpenFileName(self, "Choose your avatar", self.avatar_path.text(),
                                              filt + ";;All files (*.*)")
        if path:
            self.avatar_path.setText(path)
            if avatar3d.is_model_file(path):
                self.style_box.setCurrentIndex(self.style_box.findData("model"))
            elif self.style_box.currentData() in ("bug", "model"):
                self.style_box.setCurrentIndex(self.style_box.findData("3d"))
            self.refresh_avatar_preview()

    def refresh_avatar_preview(self, *_):
        kind = self.style_box.currentData()
        path = self.avatar_path.text().strip()
        self.front.setEnabled(kind == "model")
        self.preview_frames = []
        if kind == "bug":
            self.preview.setPixmap(renderer.bug_icon(160, SKIN_ORDER[self.skin.currentIndex()]))
            self.preview_note.setText("The classic ladybug and friends.")
            return
        if kind == "default" or not path:
            folder = avatar3d.default_pack_folder()
            if folder:
                self.preview.setText("Loading\u2026")
                self.preview_job = self.app.workers.submit(
                    lambda: (avatar3d.load_pack(folder, 1.6).preview_frames(),
                             "The robot: climbs walls, walks on the ceiling, hangs from windows."))
            self.preview_note.setText("" if kind == "default" else "Choose a file to see your avatar.")
            return
        if not avatar.available():
            self.preview_note.setText("Avatars need Pillow:  pip install pillow")
            return
        style_key = "3d" if kind == "model" else kind
        self.preview.setText("Building\u2026")
        self.preview_note.setText("Making the 3D turn-table takes a few seconds the first time."
                                  if style_key == "3d" else "")
        self.preview_job = self.app.workers.submit(
            lambda: _build_preview(path, style_key, self.remove_bg.isChecked(),
                                   self.front.currentData(), self.ai.isChecked()))

    def animate(self):
        self.fill_voices()
        self.check_gitlab_job()
        job = self.preview_job
        if job and job.done():
            self.preview_job = None
            try:
                frames, note = job.result()
                self.preview_frames = [QPixmap.fromImage(to_qimage(f)) for f in frames]
                self.preview_i = 0
                self.preview_note.setText(note)
            except Exception as e:
                self.preview.setText("")
                self.preview_note.setText(f"Couldn't use that file: {e}")
        if self.preview_frames:
            pm = self.preview_frames[self.preview_i % len(self.preview_frames)]
            self.preview.setPixmap(pm.scaled(200, 240, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            self.preview_i += 1
        self.update_ai_status()

    def update_ai_status(self):
        s = depth.status
        if s["state"] == "downloading":
            self.ai_status.setText(f"Downloading\u2026 {s['progress'] * 100:.0f}%")
            self.ai_button.setEnabled(False)
            self.ai_bar.show()
            self.ai_bar.setValue(int(s["progress"] * 100))
        elif depth.ready():
            how = "fast engine (onnxruntime)" if depth.engine() == "onnxruntime" else "built-in engine"
            self.ai_status.setText(f"Ready, using the {how}. 3D pictures get real relief.")
            self.ai_button.hide()
            self.ai_bar.hide()
        elif depth.can_download():
            err = f" Last try failed: {s['error'][:80]}" if s["state"] == "error" else ""
            self.ai_status.setText("Not installed yet. Without it, 3D uses a softer balloon shape." + err)
            self.ai_button.show()
            self.ai_button.setEnabled(True)
            self.ai_bar.hide()
        else:
            self.ai_status.setText("Model file missing: put depth_anything_v2_vits.npz into the "
                                   "Bugsy\\models folder. Until then, 3D uses a softer balloon shape.")
            self.ai_button.hide()
            self.ai_bar.hide()

    def download_depth(self):
        depth.download(on_done=lambda: None)

    # ---- tables ---------------------------------------------------------------
    def _fill(self, table, rows):
        table.setRowCount(len(rows))
        for r, values in enumerate(rows):
            for c, v in enumerate(values):
                table.setItem(r, c, QTableWidgetItem(str(v)))

    def _rebuild(self, layout, items, empty_text, editing=None):
        """items: [(title, desc, on_edit, on_remove)] shown as rows with Edit and remove buttons."""
        while layout.count():
            it = layout.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().setParent(None)
        if not items:
            layout.addWidget(self._row(empty_text, None))
        for i, (title, desc, edit, remove) in enumerate(items):
            e = QPushButton("Edit")
            e.clicked.connect(edit)
            x = QPushButton("\u2715")
            x.setObjectName("x")
            x.setToolTip("Remove")
            x.clicked.connect(remove)
            row = self._row(title, desc, e, x)
            if i == editing:
                row.setStyleSheet(f"QFrame#srow {{ border: 1px solid {style.theme()['accent']}; }}")
                e.setEnabled(False)
            layout.addWidget(row)

    # -- my reminders
    def refresh_custom(self):
        def desc(r):
            when = _t12(r["time"])
            if r["repeat"] == "once":
                try:
                    d = dt.date.fromisoformat(r.get("date", ""))
                    return f"{when}  \u00b7  once, {d:%a %d %b}"
                except ValueError:
                    return f"{when}  \u00b7  once"
            return f"{when}  \u00b7  {r['repeat']}"
        self._rebuild(self.custom_list,
                      [(r["text"], desc(r), lambda _=False, i=i: self.edit_custom(i),
                        lambda _=False, i=i: self.remove_custom(i)) for i, r in enumerate(self.custom)],
                      "No reminders yet", self.c_editing)

    def edit_custom(self, i):
        r = self.custom[i]
        self.c_editing = i
        self.c_text.setText(r["text"])
        h, m = map(int, r["time"].split(":"))
        self.c_time.setTime(QTime(h, m))
        self.c_repeat.setCurrentText(r["repeat"])
        self.c_add.setText("Save changes")
        self.c_cancel.show()
        self.c_text.setFocus()
        self.refresh_custom()

    def cancel_custom_edit(self):
        self.c_editing = None
        self.c_text.clear()
        self.c_add.setText("Add")
        self.c_cancel.hide()
        self.refresh_custom()

    def add_custom(self):
        t = self.c_time.time()
        r = {"time": f"{t.hour():02d}:{t.minute():02d}",
             "text": self.c_text.text().strip() or "Reminder", "repeat": self.c_repeat.currentText()}
        if r["repeat"] == "once":
            old = self.custom[self.c_editing] if self.c_editing is not None else {}
            now = dt.datetime.now()
            at = dt.time(t.hour(), t.minute())
            day = now.date() if at > now.time() else now.date() + dt.timedelta(days=1)
            if old.get("repeat") == "once" and old.get("date", "") > now.date().isoformat():
                day = dt.date.fromisoformat(old["date"])         # keep a future date
            r["date"] = day.isoformat()
        if self.c_editing is not None and 0 <= self.c_editing < len(self.custom):
            self.custom[self.c_editing] = r
        else:
            self.custom.append(r)
        self.custom.sort(key=lambda x: (x.get("date", ""), x["time"]))
        self.cancel_custom_edit()

    def remove_custom(self, i):
        if 0 <= i < len(self.custom):
            del self.custom[i]
            if self.c_editing is not None:
                self.cancel_custom_edit()
            self.refresh_custom()

    # -- meetings added by hand
    def refresh_meetings(self):
        def desc(m):
            try:
                d = dt.date.fromisoformat(m["date"])
                day = "Today" if d == dt.date.today() else f"{d:%a %d %b}"
            except ValueError:
                day = m["date"]
            span = _t12(m["time"]) + (f" \u2013 {_t12(m['end'])}" if m.get("end") else "")
            return f"{day}, {span}" + ("  \u00b7  has a join link" if m.get("link") else "")
        self._rebuild(self.meeting_list,
                      [(m["title"], desc(m), lambda _=False, i=i: self.edit_meeting(i),
                        lambda _=False, i=i: self.remove_meeting(i)) for i, m in enumerate(self.meetings)],
                      "No meetings added", self.m_editing)

    def edit_meeting(self, i):
        m = self.meetings[i]
        self.m_editing = i
        self.m_title.setText(m["title"])
        self.m_link.setText(m.get("link", ""))
        try:
            d = dt.date.fromisoformat(m["date"])
            self.m_date.setDate(QDate(d.year, d.month, d.day))
        except ValueError:
            pass
        h, mi = map(int, m["time"].split(":"))
        self.m_time.blockSignals(True)
        self.m_time.setTime(QTime(h, mi))
        self.m_time.blockSignals(False)
        self._m_prev_start = QTime(h, mi)
        if m.get("end"):
            eh, em = map(int, m["end"].split(":"))
            self.m_end.setTime(QTime(eh, em))
        else:
            self.m_end.setTime(QTime(h, mi).addSecs(30 * 60))
        self.m_add.setText("Save changes")
        self.m_cancel.show()
        self.m_title.setFocus()
        self.refresh_meetings()

    def cancel_meeting_edit(self):
        self.m_editing = None
        self.m_title.clear()
        self.m_link.clear()
        self.m_error.hide()
        self.m_add.setText("Add")
        self.m_cancel.hide()
        self.refresh_meetings()

    def _keep_end_after_start(self, t):
        """Moving the start keeps the meeting length (30 min by default)."""
        prev = getattr(self, "_m_prev_start", QTime(15, 0))
        length = prev.secsTo(self.m_end.time())
        if length <= 0:
            length = 30 * 60
        self.m_end.setTime(t.addSecs(length))
        self._m_prev_start = t

    def add_meeting(self):
        d, t, e = self.m_date.date(), self.m_time.time(), self.m_end.time()
        if e <= t:
            self.m_error.setText("The meeting has to end after it starts.")
            self.m_error.show()
            return
        self.m_error.hide()
        m = {"date": f"{d.year():04d}-{d.month():02d}-{d.day():02d}",
             "time": f"{t.hour():02d}:{t.minute():02d}",
             "end": f"{e.hour():02d}:{e.minute():02d}",
             "title": self.m_title.text().strip() or "Meeting",
             "link": self.m_link.text().strip()}
        if self.m_editing is not None and 0 <= self.m_editing < len(self.meetings):
            self.meetings[self.m_editing] = m
        else:
            self.meetings.append(m)
        self.meetings.sort(key=lambda x: (x["date"], x["time"]))
        self.cancel_meeting_edit()

    def remove_meeting(self, i):
        if 0 <= i < len(self.meetings):
            del self.meetings[i]
            if self.m_editing is not None:
                self.cancel_meeting_edit()
            self.refresh_meetings()

    # -- notes
    def page_notes(self):
        w, lay = self._page()
        lay.addWidget(_label("Notes you jot down with Ctrl+Alt+N (anything without a time). "
                             "Newest first. Changes are kept when you click Save.", "rdesc", wrap=True))
        self.notes = [dict(n) for n in self.st["notes"]]
        self.notes_seen = {(n.get("at"), n.get("text")) for n in self.notes}
        rows = self._group(lay, "My notes")
        self.note_list = QVBoxLayout()
        self.note_list.setSpacing(4)
        rows.addLayout(self.note_list)
        add = QFrame()
        add.setObjectName("srow")
        ah = QHBoxLayout(add)
        ah.setContentsMargins(14, 10, 14, 10)
        ah.setSpacing(8)
        self.n_text = QLineEdit()
        self.n_text.setPlaceholderText("Write a note\u2026")
        self.n_text.returnPressed.connect(self.add_note)
        self.n_add = QPushButton("Add")
        self.n_add.setObjectName("primary")
        self.n_add.clicked.connect(self.add_note)
        self.n_cancel = QPushButton("Cancel")
        self.n_cancel.clicked.connect(self.cancel_note_edit)
        self.n_cancel.hide()
        self.n_editing = None
        ah.addWidget(self.n_text, 1)
        ah.addWidget(self.n_cancel)
        ah.addWidget(self.n_add)
        rows.addWidget(add)
        lay.addStretch(1)
        self.refresh_notes()
        return w

    def refresh_notes(self):
        def desc(n):
            try:
                at = dt.datetime.fromisoformat(n["at"])
                day = "Today" if at.date() == dt.date.today() else f"{at:%a %d %b}"
                return f"{day}, {fmt12(at)}"
            except (KeyError, ValueError):
                return ""
        self._rebuild(self.note_list,
                      [(n["text"], desc(n), lambda _=False, i=i: self.edit_note(i),
                        lambda _=False, i=i: self.remove_note(i)) for i, n in enumerate(self.notes)],
                      "No notes yet", self.n_editing)

    def edit_note(self, i):
        self.n_editing = i
        self.n_text.setText(self.notes[i]["text"])
        self.n_add.setText("Save changes")
        self.n_cancel.show()
        self.n_text.setFocus()
        self.refresh_notes()

    def cancel_note_edit(self):
        self.n_editing = None
        self.n_text.clear()
        self.n_add.setText("Add")
        self.n_cancel.hide()
        self.refresh_notes()

    def add_note(self):
        text = self.n_text.text().strip()
        if not text:
            return
        if self.n_editing is not None and 0 <= self.n_editing < len(self.notes):
            self.notes[self.n_editing] = dict(self.notes[self.n_editing], text=text)
        else:
            self.notes.insert(0, {"text": text, "at": dt.datetime.now().isoformat(timespec="minutes")})
        self.cancel_note_edit()

    def remove_note(self, i):
        if 0 <= i < len(self.notes):
            del self.notes[i]
            if self.n_editing is not None:
                self.cancel_note_edit()
            self.refresh_notes()

    # ---- save -------------------------------------------------------------------
    def save(self):
        st = self.st
        if self.work_start.time() >= self.work_end.time():
            QMessageBox.warning(self, "Bugsy", "Work hours must end after they start.")
            return
        kind = self.style_box.currentData()
        path = self.avatar_path.text().strip()
        if kind == "model" and path and not avatar3d.is_model_file(path):
            QMessageBox.warning(self, "Bugsy", "Choose a .glb, .gltf, .obj or .ply file for a 3D model.")
            return

        names = [n.strip()[:20] for n in self.names.text().split(",")]
        st["names"] = [n for n in names if n] or ["Bugsy"]
        st["pet_count"] = self.count.value()
        st["first_skin"] = self.skin.currentData()
        st["scale"] = round(self.scale[1].value() / 100, 2)
        st["speed"] = round(self.speed[1].value() / 100, 2)
        st["owner_name"] = self.owner.text().strip()[:30]
        st["chatty"] = self.chatty.isChecked()
        st["follow_cursor"] = self.follow.isChecked()
        st["hide_on_fullscreen"] = self.fullscreen.isChecked()
        st["sound"] = self.sound.isChecked()
        st["feeling_signs"] = self.signs.isChecked()
        st["theme"] = self.theme_box.currentData()
        st["personality"] = self.persona.currentData()
        st["voice"] = self.voice_on.isChecked()
        st["voice_lang"] = self.voice_lang.currentData() or voice.DEFAULT_LANG
        st["voice_key"] = self.voice_pick.currentData() or ""
        st["voice_rate"] = self.voice_rate[1].value()
        st["voice_volume"] = self.voice_volume[1].value()
        st["autostart"] = self.auto.isChecked()
        autostart.set_enabled(st["autostart"])

        if kind in ("default", "bug"):
            st["avatar_style"] = kind
        else:
            st["avatar_style"] = "default" if not path else ("3d" if kind == "model" else kind)
        st["avatar_path"] = path
        st["avatar_remove_bg"] = self.remove_bg.isChecked()
        st["avatar_front_yaw"] = self.front.currentData()
        st["avatar_ai_depth"] = self.ai.isChecked()

        ws, we = self.work_start.time(), self.work_end.time()
        st["work_start"] = f"{ws.hour():02d}:{ws.minute():02d}"
        st["work_end"] = f"{we.hour():02d}:{we.minute():02d}"
        st["work_days"] = [i for i, b in enumerate(self.day_buttons) if b.isChecked()]
        st["focus_minutes"] = self.focus_min.value()
        st["custom_reminders"] = self.custom
        st["meetings"] = self.meetings
        # notes: keep your edits, plus any jotted with Ctrl+Alt+N while this window was open
        fresh = [n for n in st["notes"] if (n.get("at"), n.get("text")) not in self.notes_seen]
        st["notes"] = (fresh + self.notes)[:200]
        st["pipelines_on"] = self.ci_on.isChecked()
        st["gitlab_url"] = self.gl_url.text().strip() or "https://gitlab.com"
        st["gitlab_token"] = secret.protect(self.gl_token.text().strip())
        st["gitlab_projects"] = self.gl_projects
        st["gitlab_username"] = self.gl_user.text().strip()
        st["pipelines_only_mine"] = self.ci_mine.isChecked()
        st["pipelines_notify_success"] = self.ci_success.isChecked()
        st["pipelines_notify_start"] = self.ci_start.isChecked()
        st["pipelines_interval"] = self.ci_interval.value()
        st["outlook"] = self.outlook.isChecked()
        st["outlook_links"] = self.links.isChecked()
        st["meeting_lead_min"] = self.lead.value()

        st.save()
        self.app.apply_settings()
        self.close()

    def closeEvent(self, e):
        style.MODE = self.st["theme"]          # undo an unsaved preview
        self.timer.stop()
        self.app.settings_window = None
        super().closeEvent(e)


def _build_preview(path, style_key, remove_bg, front, ai):
    """Worker thread: returns (PIL frames, note)."""
    if style_key == "3d":
        sp = avatar3d.TurningSprite(path, 1.6, remove_bg, front, ai)
        note = "Real 3D model: turns all the way round." if sp.is_model else (
            "3D with AI depth." if ai and depth.ready() else "3D with the balloon shape.")
        return sp.preview_frames(), note
    sp = avatar.FlatSprite(path, 1.6, remove_bg)
    return sp.preview_frames(), "Flat picture: it mirrors to face where it walks."


def _t12(hhmm):
    try:
        return fmt12(parse_hhmm(hhmm))
    except ValueError:
        return hhmm


def _provider_badge(name, colour, size):
    lab = QLabel()
    lab.setPixmap(_provider_icon(name, colour, size, True))
    lab.setFixedSize(size, size)
    return lab


def _provider_icon(name, colour, size, ready):
    """A simple coloured tile with the provider's initials (not the brand logo)."""
    from PySide6.QtGui import QColor, QFont, QPainter
    codes = {"GitLab": "GL", "GitHub": "GH", "Bitbucket": "BB", "Azure DevOps": "AZ",
             "Jenkins": "JK", "IBM RTC / EWM": "RTC"}
    letters = codes.get(name) or "".join(w[0] for w in name.split()[:2]).upper()
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(colour)
    if not ready:
        c.setAlpha(110)
    p.setPen(Qt.NoPen)
    p.setBrush(c)
    p.drawRoundedRect(0, 0, size, size, size * 0.24, size * 0.24)
    f = QFont("Segoe UI")
    f.setBold(True)
    f.setPixelSize(int(size * {1: 0.46, 2: 0.36}.get(len(letters), 0.28)))
    p.setFont(f)
    p.setPen(QColor(255, 255, 255, 255 if ready else 200))
    p.drawText(pm.rect(), Qt.AlignCenter, letters)
    p.end()
    return pm
