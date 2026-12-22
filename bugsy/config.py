"""Settings and saved state, kept as JSON in %APPDATA%\\Bugsy."""
import copy
import datetime as dt
import json
import logging
import os

APP_NAME = "Bugsy"
FPS = 40

SKIN_ORDER = ["ladybug", "bee", "emerald", "midnight"]

DEFAULTS = {
    "pet_count": 1,
    "names": ["Bugsy", "Buzz", "Jade", "Nyx"],
    "first_skin": "ladybug",
    "scale": 1.0,
    "speed": 1.0,
    "owner_name": "",
    "chatty": True,
    "hide_on_fullscreen": True,
    "follow_cursor": False,
    "autostart": False,
    # avatar (first pet)
    "avatar_style": "default",      # default (robot) | flat | 3d | bug   (a model file is 3D)
    "avatar_path": "",
    "avatar_remove_bg": True,
    "avatar_ai_depth": True,
    "avatar_front_yaw": 0,          # turn a model file so its face looks at you
    # reminders
    "work_start": "09:00",
    "work_end": "18:30",
    "work_days": [0, 1, 2, 3, 4],   # Monday = 0
    "water_minutes": 0,             # water reminders were removed
    "break_minutes": 0,             # stretch reminders were removed
    "tea_times": "",                # tea reminders were removed
    "lunch_time": "",                # lunch reminders were removed
    "personality": "cheerful",      # cheerful | grumpy | calm | hyper
    "friendship": 0,                # grows with petting, feeding and daily visits
    "friend_day": "",
    "friend_today": 0,
    "last_touch_day": "",
    "spots": {},                    # app name -> times you dropped Bugsy on it
    "collection": [],               # small things Bugsy found: [{"icon", "name", "date"}]
    "found_day": "",
    "notes": [],                    # quick-capture notes, newest first: [{"text", "at"}]
    "custom_reminders": [],         # [{"time": "17:30", "text": "...", "repeat": "daily|weekdays|once", "date": "YYYY-MM-DD"}]
    "meetings": [],                 # [{"date": "YYYY-MM-DD", "time": "15:00", "title": "...", "link": "..."}]
    "outlook": True,
    "outlook_links": True,
    "meeting_lead_min": 5,
    "focus_minutes": 25,
    "dnd": False,
    "sound": True,
    "voice": True,                  # speak reminders and meeting reminders
    "voice_lang": "en-IN",          # one language: voices are picked from it
    "voice_key": "",                # "engine|id" of the chosen voice; "" = first voice of the language
    "voice_rate": 0,                # -10 .. 10
    "voice_volume": 100,            # 0 .. 100
    "theme": "system",              # "system" (follow Windows), "light" or "dark"
    "feeling_signs": True,          # show the little signs above the head
    # CI pipelines (GitLab today; more providers later)
    "pipelines_on": True,
    "gitlab_url": "https://gitlab.com",
    "gitlab_token": "",             # encrypted with Windows DPAPI (see secret.py)
    "gitlab_username": "",          # for "only pipelines I started" (filled in automatically when possible)
    "gitlab_projects": [],          # [{"project": "group/app", "branches": "main, release/*"}]
    "pipelines_only_mine": True,
    "pipelines_notify_success": True,
    "pipelines_notify_start": True,   # also when a pipeline starts running or is scheduled
    "pipelines_interval": 90,       # seconds
    # saved state
    "settings_version": 5,
    "first_seen": None,
    "stats": {"fed": 0, "petted": 0, "thrown": 0},
    "today": {"date": None, "water": 0, "stretch": 0, "tea": 0, "focus": 0, "meetings": 0},
    "pets": [],                     # [{"hunger":..,"energy":..,"happiness":..}]
}


def data_dir():
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    path = os.path.join(base, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


class Store:
    def __init__(self, path=None):
        self.path = path or os.path.join(data_dir(), "settings.json")
        self.data = copy.deepcopy(DEFAULTS)
        self.load()
        if not self.data.get("first_seen"):
            self.data["first_seen"] = dt.date.today().isoformat()

    def load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                saved = json.load(f)
            for k, v in saved.items():
                if k in self.data:
                    self.data[k] = v
            if saved.get("voice_name") and not saved.get("voice_key"):
                self.data["voice_key"] = "sapi|" + saved["voice_name"]
            if saved.get("settings_version", 1) < 2:
                # v2: the robot replaced the bugs as the default look
                if self.data["avatar_style"] == "bug":
                    self.data["avatar_style"] = "default"
                self.data["settings_version"] = 2
            if saved.get("settings_version", 1) < 3:
                # v3: pipeline watching is on once a token is saved, and passed builds are told
                self.data["pipelines_on"] = True
                self.data["pipelines_notify_success"] = True
                self.data["settings_version"] = 3
            if saved.get("settings_version", 1) < 4:
                self.data["water_minutes"] = 0          # v4: no water reminders
                self.data["settings_version"] = 4
            if saved.get("settings_version", 1) < 5:
                # v5: only meetings and your own reminders
                self.data.update(break_minutes=0, tea_times="", lunch_time="", settings_version=5)
        except FileNotFoundError:
            pass
        except Exception:
            logging.exception("Could not read settings; using defaults")

    def save(self):
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2)
            os.replace(tmp, self.path)
        except Exception:
            logging.exception("Could not save settings")

    def __getitem__(self, k):
        return self.data[k]

    def __setitem__(self, k, v):
        self.data[k] = v

    def bump(self, stat):
        self.data["stats"][stat] = self.data["stats"].get(stat, 0) + 1

    def today(self):
        """Today's counters, reset at midnight."""
        day = dt.date.today().isoformat()
        t = self.data.get("today") or {}
        if t.get("date") != day:
            t = {"date": day, "water": 0, "stretch": 0, "tea": 0, "focus": 0, "meetings": 0}
            self.data["today"] = t
        return t

    def bump_today(self, key):
        t = self.today()
        t[key] = t.get(key, 0) + 1

    def days_together(self):
        try:
            first = dt.date.fromisoformat(self.data["first_seen"])
        except Exception:
            return 1
        return (dt.date.today() - first).days + 1

    def skin_for(self, i):
        start = SKIN_ORDER.index(self.data["first_skin"]) if self.data["first_skin"] in SKIN_ORDER else 0
        return SKIN_ORDER[(start + i) % len(SKIN_ORDER)]

    def name_for(self, i):
        names = self.data["names"]
        return names[i] if i < len(names) and names[i] else f"Bug {i + 1}"
