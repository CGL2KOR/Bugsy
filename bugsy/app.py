"""The application: a Qt timer drives every pet, snack, bubble and reminder."""
import datetime as dt
import logging
import random
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QCursor, QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from . import avatar3d, outlook, phrases, pipelines, renderer, secret, style, voice, winapi
from .config import FPS, Store
from .food import Food
from .needs import Needs
from .pet import Pet
from .reminders import Alert, Scheduler, fmt12, manual_meetings
from .tray import Tray
from .world import World

MAX_FOOD = 6
SNOOZE_MIN = 10
HOTKEYS = {1: ("B", "toggle_hidden"), 2: ("N", "quick_capture")}    # Ctrl+Alt+key


class HotkeyWindow(QWidget):
    """An invisible window that receives the global Ctrl+Alt shortcuts."""

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.registered = []
        hwnd = winapi.root_hwnd(self)
        for hid, (key, _) in HOTKEYS.items():
            if hwnd and winapi.register_hotkey(hwnd, hid, key):
                self.registered.append(hid)
            elif hwnd:
                logging.info("Ctrl+Alt+%s is already used by another app", key)

    def nativeEvent(self, event_type, message):
        try:
            hid = winapi.hotkey_id_from_msg(message)
            if hid in HOTKEYS:
                getattr(self.app, HOTKEYS[hid][1])()
                return True, 0
        except Exception:
            logging.exception("Hotkey handling failed")
        return False, 0

    def release(self):
        hwnd = winapi.root_hwnd(self)
        for hid in self.registered:
            winapi.unregister_hotkey(hwnd, hid)


def beep():
    try:
        import winsound
        winsound.MessageBeep(winsound.MB_ICONASTERISK)
    except Exception:
        QApplication.beep()


class App:
    def __init__(self, qapp):
        self.qapp = qapp
        qapp.setQuitOnLastWindowClosed(False)
        qapp.setWindowIcon(QIcon(avatar3d.icon_pixmap(64)))
        self.store = Store()
        style.MODE = self.store["theme"]
        self.world = World()
        self.workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix="bugsy")
        self.pets, self.foods = [], []
        self.frame = 0
        self.user_hidden = False
        self.fullscreen_hidden = False
        self.settings_window = None
        self.scheduler = Scheduler(self.store)
        from .character import Character
        self.character = Character(self)
        self.focus_until = None
        self.watcher = None
        self.ci = None
        self._menu = None
        self._sprites = {}
        st = self.store
        self.voice = voice.Voice(lambda: (st["voice"], st["voice_key"], st["voice_lang"],
                                          st["voice_rate"], st["voice_volume"]))
        self.start_outlook()
        self.start_pipelines()

        self.spawn_pets()
        self.tray = Tray(self)
        self.hotkeys = HotkeyWindow(self)
        self.summary_done = None
        QTimer.singleShot(1500, self.greet)
        self.timer = QTimer()
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start(int(1000 / FPS))

    # ---- pets ---------------------------------------------------------------
    def pet_scale(self):
        screen = QGuiApplication.primaryScreen()
        dpi = screen.logicalDotsPerInch() / 96.0 if screen else 1.0
        return self.store["scale"] * max(1.0, dpi)

    def base_sprite(self, skin):
        """The look a pet starts with: the robot, or a bug if chosen. Shared between pets."""
        scale = self.pet_scale()
        if self.store["avatar_style"] == "bug":
            return renderer.BugSprite(skin, scale)
        key = ("robot", scale)
        if key not in self._sprites:
            folder = avatar3d.default_pack_folder()
            try:
                self._sprites[key] = avatar3d.load_pack(folder, scale) if folder else None
            except Exception:
                logging.exception("Could not load the default robot")
                self._sprites[key] = None
        return self._sprites[key] or renderer.BugSprite(skin, scale)

    def spawn_pets(self):
        saved = self.store["pets"]
        for i in range(self.store["pet_count"]):
            needs = Needs.from_dict(saved[i] if i < len(saved) else None)
            self.pets.append(Pet(self, i, self.store.name_for(i), self.store.skin_for(i), needs))
        self.update_own_handles()

    def clear_pets(self):
        self.save_state()
        for p in self.pets:
            p.destroy()
        self.pets = []

    def apply_settings(self):
        """Rebuild pets so size, count, names, avatar and looks take effect."""
        style.MODE = self.store["theme"]
        self._sprites = {}
        self.clear_pets()
        self.spawn_pets()
        self.start_outlook()
        self.start_pipelines()
        if self.user_hidden or self.fullscreen_hidden:
            for p in self.pets:
                p.hide()

    def start_outlook(self):
        wanted = self.store["outlook"] and outlook.available()
        if wanted and not self.watcher:
            self.watcher = outlook.OutlookWatcher(self.store["outlook_links"])
        elif not wanted and self.watcher:
            self.watcher.stop()
            self.watcher = None
        elif self.watcher:
            self.watcher.include_links = self.store["outlook_links"]
            self.watcher.refresh_now()

    # ---- CI pipelines ------------------------------------------------------------
    def pipeline_config(self):
        st = self.store
        return {"url": st["gitlab_url"], "token": secret.unprotect(st["gitlab_token"]),
                "projects": [p for p in st["gitlab_projects"] if p.get("project")],
                "only_mine": st["pipelines_only_mine"],
                "username": st["gitlab_username"],
                "notify_success": st["pipelines_notify_success"],
                "notify_start": st["pipelines_notify_start"],
                "interval": st["pipelines_interval"]}

    def start_pipelines(self):
        if self.ci:
            self.ci.stop()
            self.ci = None
        cfg = self.pipeline_config()
        if self.store["pipelines_on"] and cfg["token"] and cfg["projects"]:
            self.ci = pipelines.Watcher(cfg)

    def pipeline_status(self):
        """(level, text): level is "off", "warn" or "ok"."""
        st = self.store
        if not st["pipelines_on"]:
            return "off", "Pipeline alerts are off."
        if not secret.unprotect(st["gitlab_token"]):
            return "warn", "Add your GitLab access token below."
        if not [p for p in st["gitlab_projects"] if p.get("project")]:
            return "warn", "No projects yet, so nothing to watch. Add one below."
        if not self.ci:
            return "warn", "Save to start watching."
        text = self.ci.snapshot()[1]
        return ("ok" if text.startswith(("Watching", "Starting")) else "warn"), text

    def check_pipelines(self):
        if not self.ci:
            return
        while not self.ci.events.empty():
            ev = self.ci.events.get_nowait()
            kind = {"failed": "build_failed", "fixed": "build_fixed", "started": "build_started",
                    "scheduled": "build_scheduled"}.get(ev.kind, "build_passed")
            self.deliver(Alert(f"ci-{ev.run.project}-{ev.run.id}-{ev.kind}", kind, ev.text, ev.link))
            self.character.on_build(kind)

    def outlook_status(self):
        if not self.store["outlook"]:
            return "Outlook calendar is turned off."
        if not outlook.available():
            return "Install pywin32 to read Outlook:  pip install pywin32"
        return self.watcher.snapshot()[1] if self.watcher else "Starting\u2026"

    def update_own_handles(self):
        own = set()
        for p in self.pets:
            own.update(h for h in p.handles() if h)
        for f in self.foods:
            h = winapi.root_hwnd(f)
            if h:
                own.add(h)
        self.world.own = frozenset(own)

    def greet(self):
        if self.pets:
            n = len(self.todays_meetings())
            extra = f" You have {n} meeting{'s' if n != 1 else ''} today." if n else ""
            self.pets[0].say("idle", text=phrases.greeting(self.store["owner_name"]) + extra)

    # ---- quiet modes ----------------------------------------------------------
    def focus_left(self):
        if self.focus_until and time.time() < self.focus_until:
            return int((self.focus_until - time.time()) // 60) + 1
        return 0

    def quiet(self):
        return bool(self.store["dnd"] or self.focus_left())

    def toggle_focus(self):
        if self.focus_left():
            self.focus_until = None
            self.deliver(Alert("focus-stop", "focus", "Focus session stopped. Nice work!"))
        else:
            minutes = self.store["focus_minutes"] or 25
            self.focus_until = time.time() + minutes * 60
            self.deliver(Alert("focus-start", "focus",
                               f"Focus mode on for {minutes} minutes. I'll keep quiet!"))

    def toggle_dnd(self):
        self._set("dnd", not self.store["dnd"])

    def check_focus_end(self):
        if self.focus_until and time.time() >= self.focus_until:
            self.focus_until = None
            self.store.bump_today("focus")
            self.deliver(Alert(f"focus-{time.time():.0f}", "focus",
                               "Focus session done! Take a 5-minute break."))

    # ---- reminders -------------------------------------------------------------
    def todays_meetings(self):
        found = manual_meetings(self.store["meetings"], dt.date.today())
        if self.watcher:
            found += self.watcher.snapshot()[0]
        return sorted(found, key=lambda m: m["start"])

    def check_summary(self):
        """Once a work day, at the end of work hours: a wrap-up card of the day."""
        now = dt.datetime.now()
        today = now.date()
        if self.summary_done == today or not self.scheduler.is_work_day(now):
            return
        try:
            from .reminders import parse_hhmm
            end = dt.datetime.combine(today, parse_hhmm(self.store["work_end"]))
        except ValueError:
            return
        if end <= now < end + dt.timedelta(minutes=10):
            self.summary_done = today
            self.deliver(Alert(f"summary-{today}", "summary", self.summary_text()))

    def summary_text(self):
        t = self.store.today()
        lines = [f"Meetings joined: {t.get('meetings', 0)}", f"Focus sessions: {t.get('focus', 0)}",
                 f"Reminders: {t.get('custom', 0)}"]
        cheer = "Nice work today!"
        return "\n".join(lines) + "\n\n" + cheer + " See you tomorrow."

    def tooltip(self):
        now = dt.datetime.now()
        nxt = next((m for m in self.todays_meetings() if m["start"] >= now), None)
        parts = ["Bugsy"]
        if nxt:
            mins = int((nxt["start"] - now).total_seconds() // 60)
            when = f"in {mins} min" if mins < 60 else f"at {fmt12(nxt['start'])}"
            parts.append(f"Next: {nxt['title'][:40]} {when}")
        if self.ci:
            runs = self.ci.snapshot()[0]
            failed = sum(r.status == "failed" for r in runs)
            running = sum(r.status in pipelines.RUNNING for r in runs)
            if runs:
                parts.append(f"Pipelines: {failed} failed, {running} running, "
                             f"{len(runs) - failed - running} other")
        if self.focus_left():
            parts.append(f"Focus: {self.focus_left()} min left")
        parts.append("Ctrl+Alt+B: hide / show   Ctrl+Alt+N: quick add")
        return "\n".join(parts)

    def check_reminders(self):
        alerts = self.scheduler.due(dt.datetime.now(), self.todays_meetings(),
                                    focus=bool(self.focus_left()), dnd=self.store["dnd"])
        for a in alerts:
            self.deliver(a)

    def deliver(self, alert):
        if not self.pets:
            return
        free = [p for p in self.pets if not p.card.sticky] or self.pets
        pet = random.choice(free)

        def done(counter):
            return lambda: self._done(counter, pet)

        def snooze():
            self.scheduler.snooze(alert, dt.datetime.now(), SNOOZE_MIN)

        k = alert.kind
        if k == "water":
            actions = [("Snooze", snooze, False), ("I drank it!", done("water"), True)]
        elif k in ("stretch", "tea"):
            actions = [("Snooze", snooze, False), ("Done", done(k), True)]
        elif k == "meeting" and alert.link:
            join = lambda: (webbrowser.open(alert.link), self._done("meetings", pet))  # noqa: E731
            actions = [("Snooze", snooze, False), ("Join now", join, True)]
        elif k in ("focus", "summary"):
            actions = [("OK", None, True)]
        elif k in ("build_started", "build_scheduled"):
            actions = [("Open", lambda: webbrowser.open(alert.link), True)]
        elif k.startswith("build_"):
            label = "Open job" if k == "build_failed" else "Open"
            actions = [("Later" if k == "build_failed" else "Nice!", None, False),
                       (label, lambda: webbrowser.open(alert.link), True)]
        elif k == "custom":
            actions = [("Snooze", snooze, False), ("Done", done("custom"), True)]
        else:
            actions = [("Snooze", snooze, False), ("Got it", None, True)]
        quick = k in ("build_started", "build_scheduled")
        if quick and any(p.card.sticky for p in self.pets):
            return                       # never push a start notice over a real reminder
        pet.alert(k, alert.text, actions, seconds=12 if quick else 90)
        if quick:
            pet.emote("curious" if k == "build_started" else "happy", chance=0.0, force=True)
        if k == "build_failed":
            pet.emote("sad", chance=0.0, force=True, seconds=5)
        elif k in ("build_fixed", "build_passed"):
            pet.emote("proud", chance=0.0, force=True)
        if self.store["sound"] and k not in ("focus", "summary", "build_fixed", "build_passed",
                                             "build_started", "build_scheduled"):
            beep()
        if k not in ("focus", "summary") and not k.startswith("build_"):
            self.voice.say(self.spoken(alert))
        logging.info("Reminder: %s", alert.text)

    def spoken(self, alert):
        """What the robot says out loud for a reminder."""
        name = self.store["owner_name"]
        hey = f"Hey {name}, " if name else "Hey, "
        lines = {
            "water": "time for a glass of water.",
            "stretch": "time to stand up and stretch.",
            "tea": "it's tea time. Take a short break.",
            "lunch": "it's lunch time. Go eat something good.",
        }
        if alert.kind == "meeting":
            import re
            text = alert.text.replace(", in ", ". It starts in ").replace(", starting now", ". It's starting now")
            text = re.sub(r"\b(\d+) min\b", lambda m: m.group(1) + (" minute" if m.group(1) == "1" else " minutes"), text)
            return hey + "meeting reminder. " + text + "."
        if alert.kind == "custom":
            return hey + "reminder: " + alert.text
        return hey + lines.get(alert.kind, alert.text)

    def _done(self, counter, pet):
        self.store.bump_today(counter)
        self.character.on_done()
        pet.add_hearts(2)
        pet.emote("proud", chance=0.5, force=True)
        pet.needs.cheer(3)
        self.store.save()

    def log_water(self):
        self.store.bump_today("water")
        if self.pets:
            p = self.pets[0]
            p.add_hearts(2)
            n = self.store.today()["water"]
            p.say("idle", text=f"{n} glass{'es' if n != 1 else ''} of water today. Nice!")

    # ---- commands --------------------------------------------------------------
    def feed(self):
        if len(self.foods) >= MAX_FOOD:
            return
        x, y = winapi.cursor_pos()
        vl, vt, vr, vb = self.world.bounds()
        if not (vl <= x <= vr and vt <= y <= vb):
            x, y = (vl + vr) / 2, vt + 40
        self.foods.append(Food(x, y, self.pet_scale()))
        self.update_own_handles()

    # ---- quick capture ----------------------------------------------------------
    def quick_capture(self):
        from . import capture
        win = getattr(self, "capture_window", None)
        try:
            if win is not None and win.isVisible():
                win.open()
                return
        except RuntimeError:          # already deleted
            pass
        self.capture_window = capture.make_window(self)
        self.capture_window.open()

    def save_capture(self, kind, when, text):
        from .reminders import fmt12
        st = self.store
        today = dt.date.today().isoformat()
        if kind == "reminder":
            keep = [r for r in st["custom_reminders"]
                    if r.get("repeat") != "once" or r.get("date", "") >= today]   # drop old one-offs
            keep.append({"time": f"{when:%H:%M}", "text": text, "repeat": "once",
                         "date": when.date().isoformat()})
            keep.sort(key=lambda r: (r.get("date", ""), r["time"]))
            st["custom_reminders"] = keep
            day = "" if when.date() == dt.date.today() else (
                " tomorrow" if when.date() == dt.date.today() + dt.timedelta(days=1) else f" on {when:%a %d %b}")
            msg = f"Got it! I'll remind you{day} at {fmt12(when)}."
        else:
            st["notes"] = ([{"text": text, "at": dt.datetime.now().isoformat(timespec="minutes")}]
                           + list(st["notes"]))[:200]
            msg = "Noted! Find it under Notes in my menu."
        st.save()
        if self.pets:
            self.pets[0].say("idle", text=msg)

    def copy_note(self, text):
        QGuiApplication.clipboard().setText(text)
        if self.pets:
            self.pets[0].say("idle", text="Copied to the clipboard.")

    def clear_notes(self):
        self.store["notes"] = []
        self.store.save()

    def toggle_hidden(self):
        self.user_hidden = not self.user_hidden
        self._apply_visibility()

    def _apply_visibility(self):
        hide = self.user_hidden or self.fullscreen_hidden
        for p in self.pets:
            if hide and not p.hidden:
                p.hide()
            elif not hide and p.hidden:
                p.show()
        for f in self.foods:
            f.setVisible(not hide)

    def open_settings(self, tab=0):
        from .settings_window import SettingsWindow
        if self.settings_window:
            self.settings_window.tabs.setCurrentIndex(tab)
            self.settings_window.raise_()
            self.settings_window.activateWindow()
            return
        self.settings_window = SettingsWindow(self, tab)
        self.settings_window.show()

    def show_menu(self, pet=None):
        pet = pet or (self.pets[0] if self.pets else None)
        m = QMenu()
        m.setStyleSheet(style.menu_qss())
        m.setAttribute(Qt.WA_TranslucentBackground)
        m.setWindowFlags(m.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)

        def act(menu, text, cb=None, enabled=True, checked=None):
            a = QAction(text, menu)
            a.setEnabled(enabled)
            if checked is not None:
                a.setCheckable(True)
                a.setChecked(checked)
            if cb:
                a.triggered.connect(lambda *_: cb())
            menu.addAction(a)
            return a

        if pet:
            n = pet.needs
            act(m, f"{pet.name}  \u00b7  feeling {pet.feel.label(n.mood)}", enabled=False)
            act(m, f"Hunger {n.hunger:.0f}   Energy {n.energy:.0f}   Joy {n.happiness:.0f}",
                enabled=False)
            m.addSeparator()

        today = self.store.today()
        left = self.focus_left()
        act(m, f"\U0001F3AF  Stop focus ({left} min left)" if left else
            f"\U0001F3AF  Start focus ({self.store['focus_minutes']} min)", self.toggle_focus)
        act(m, "\U0001F515  Do not disturb", self.toggle_dnd, checked=bool(self.store["dnd"]))
        if self.character.in_meeting:
            cm = self.character.current_meeting
            act(m, "\U0001F3A7  In a meeting" + (f": {cm['title'][:30]}" if cm else ""), enabled=False)
            act(m, "      Leave meeting mode", self.character.leave_meeting_mode)
            m.addSeparator()
        act(m, "\u270F\ufe0f  Quick add\u2026   Ctrl+Alt+N", self.quick_capture)
        demo = m.addMenu("\U0001F9EA  Try a reaction")
        demo.setStyleSheet(style.menu_qss())
        for key, label in (("failed", "Build failed"), ("passed", "Build passed"),
                           ("running", "Build running (20 s)"), ("meeting", "Meeting (20 s)"),
                           ("coffee", "Morning coffee"), ("stretch", "Long session, stretch"),
                           ("curious", "New window"), ("find", "Find something"),
                           ("sulk", "Sulk"), ("late", "Working late")):
            act(demo, label, lambda k=key: self.character.demo(k))
        notes = m.addMenu(f"\U0001F4DD  Notes ({len(self.store['notes'])})")
        notes.setStyleSheet(style.menu_qss())
        if not self.store["notes"]:
            act(notes, "No notes yet. Press Ctrl+Alt+N to add one.", enabled=False)
        for n in self.store["notes"][:12]:
            label = n["text"] if len(n["text"]) <= 60 else n["text"][:57] + "\u2026"
            act(notes, label, lambda t=n["text"]: self.copy_note(t))
        if self.store["notes"]:
            notes.addSeparator()
            act(notes, "Click a note to copy it", enabled=False)
            act(notes, "Clear all notes", self.clear_notes)
        act(notes, "Manage notes\u2026", lambda: self.open_settings(6))
        meet = m.addMenu("\U0001F4C5  Today's meetings")
        meet.setStyleSheet(style.menu_qss())
        upcoming = [x for x in self.todays_meetings() if x["start"] >= dt.datetime.now()
                    - dt.timedelta(minutes=10)][:6]
        for x in upcoming:
            label = f"{fmt12(x['start'])}   {x['title'][:42]}"
            if x.get("link"):
                act(meet, label + "   (join)", lambda u=x["link"]: webbrowser.open(u))
            else:
                act(meet, label, enabled=False)
        if not upcoming:
            act(meet, "No more meetings today", enabled=False)
        meet.addSeparator()
        act(meet, "Add a meeting\u2026", lambda: self.open_settings(3))
        act(m, "\U0001F514  Add a reminder\u2026", lambda: self.open_settings(2))
        ci = m.addMenu("\U0001F527  Pipelines")
        ci.setStyleSheet(style.menu_qss())
        runs = self.ci.snapshot()[0] if self.ci else []
        dots = {"failed": "\U0001F534", "success": "\U0001F7E2"}
        for r in sorted(runs, key=lambda r: (r.status != "failed", r.project, r.ref))[:10]:
            dot = dots.get(r.status, "\U0001F7E1" if r.status in pipelines.RUNNING else "\u26AA")
            act(ci, f"{dot}  {r.project.split('/')[-1]} \u00b7 {r.ref}   {r.status}",
                lambda u=r.url: webbrowser.open(u))
        if not runs:
            act(ci, self.pipeline_status()[1], enabled=False)
        ci.addSeparator()
        if self.ci:
            act(ci, "\u21BB  Check now", self.ci.refresh_now)
        act(ci, "Pipeline settings\u2026", lambda: self.open_settings(4))
        m.addSeparator()

        if pet:
            act(m, "Feed (drops a snack)", self.feed)
            act(m, "Pet", pet.pet)
            act(m, "Jump", pet.jump)
            act(m, "Wake up" if pet.mode == "sleep" else "Go to sleep", pet.toggle_sleep)
            m.addSeparator()
        act(m, "Follow my cursor", lambda: self._set("follow_cursor", not self.store["follow_cursor"]),
            checked=bool(self.store["follow_cursor"]))
        act(m, ("Show" if self.user_hidden else "Hide") + "   (Ctrl+Alt+B)", self.toggle_hidden)
        act(m, "\U0001F4CA  Today's wrap-up", lambda: self.deliver(
            Alert("summary-now", "summary", self.summary_text())))
        act(m, "Settings\u2026", self.open_settings)
        m.addSeparator()
        act(m, "Exit Bugsy", self.quit)
        self._menu = m
        m.popup(QCursor.pos())

    def _set(self, key, value):
        self.store[key] = value
        self.store.save()

    # ---- social ---------------------------------------------------------------
    def check_meetings(self):
        for i, a in enumerate(self.pets):
            for b in self.pets[i + 1:]:
                if (a.body.state == b.body.state == "ground" and a.body.on == b.body.on
                        and a.mode not in ("climb", "hang") and b.mode not in ("climb", "hang")
                        and not a.meet_cooldown and not b.meet_cooldown
                        and a.mode not in ("sleep", "eat", "seek")
                        and b.mode not in ("sleep", "eat", "seek")
                        and abs(a.body.x - b.body.x) < (a.sprite.iw + b.sprite.iw) * 0.45):
                    for me, other in ((a, b), (b, a)):
                        me.friend = other
                        me.d = 1 if other.body.x > me.body.x else -1
                        me.set_mode("meet", FPS * 2)
                        me.meet_cooldown = FPS * 60
                        me.needs.cheer(5)
                        me.add_hearts(2)
                        me.feel.feel("love", force=True)
                    random.choice((a, b)).say("meet", chance=0.8)

    def save_state(self):
        if self.pets:
            self.store["pets"] = [p.needs.to_dict() for p in self.pets]
        self.store.save()

    # ---- main loop --------------------------------------------------------------
    def tick(self):
        try:
            self.frame += 1
            if self.frame % 5 == 0:
                self.world.refresh()
            if self.frame % 20 == 0:
                self.update_own_handles()
                if self.store["hide_on_fullscreen"]:
                    fs = winapi.foreground_is_fullscreen(self.world.own)
                    if fs != self.fullscreen_hidden:
                        self.fullscreen_hidden = fs
                        self._apply_visibility()
            if self.frame % 80 == 0:
                for p in self.pets:
                    if not p.hidden:
                        p.win.raise_()

            for p in self.pets:
                p.tick(self.world)
            for f in self.foods:
                f.tick(self.world)
            if any(not f.alive for f in self.foods):
                for f in self.foods:
                    if not f.alive:
                        f.close()
                        f.deleteLater()
                self.foods = [f for f in self.foods if f.alive]

            if self.frame % FPS == 0:
                self.check_meetings()
                self.check_reminders()
                self.check_focus_end()
                self.check_summary()
                self.check_pipelines()
                self.character.tick()
                if self.tray.icon and self.frame % (FPS * 15) == 0:
                    self.tray.icon.setToolTip(self.tooltip())
            if self.frame % (FPS * 30) == 0:
                self.save_state()
        except Exception:
            logging.exception("Error in main loop")

    def quit(self):
        try:
            self.save_state()
        finally:
            self.timer.stop()
            if self.watcher:
                self.watcher.stop()
            self.voice.stop()
            if self.ci:
                self.ci.stop()
            self.hotkeys.release()
            self.tray.stop()
            self.workers.shutdown(wait=False, cancel_futures=True)
            self.qapp.quit()
