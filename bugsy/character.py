"""Bugsy's character: daily routine, build drama, meeting manners, friendship,
curiosity, a favourite spot, a collection of small finds, festival hats.

The App calls Character.tick() once a second; pets call the on_* hooks.
"""
import datetime as dt
import random

from . import phrases, winapi
from .reminders import parse_hhmm

ITEMS = [
    ("\U0001F529", "a shiny bolt"), ("\u2699\ufe0f", "a tiny gear"), ("\U0001F50B", "a battery"),
    ("\U0001F4A1", "a light bulb"), ("\U0001F9F2", "a magnet"), ("\U0001F511", "an old key"),
    ("\U0001FA99", "a lucky coin"), ("\U0001F48E", "a blue gem"), ("\U0001F33C", "a little flower"),
    ("\U0001F342", "a maple leaf"), ("\U0001FAB6", "a feather"), ("\U0001F41A", "a seashell"),
    ("\U0001F3B2", "a dice"), ("\U0001F9E9", "a puzzle piece"), ("\U0001F4CE", "a paperclip"),
    ("\U0001F58D\ufe0f", "a crayon"), ("\U0001F36C", "a sweet"), ("\U0001F95C", "a peanut"),
    ("\U0001F31F", "a star"), ("\U0001F388", "a balloon"), ("\U0001F9F8", "a teddy"),
    ("\U0001F4BE", "a floppy disk"), ("\U0001F5B1\ufe0f", "a mouse ball"), ("\U0001F4CC", "a pin"),
    ("\U0001F9F5", "some thread"), ("\U0001FAA8", "a smooth pebble"), ("\U0001F340", "a four-leaf clover"),
    ("\U0001F36A", "a cookie crumb"), ("\U0001F3B5", "a music note"), ("\U0001F680", "a toy rocket"),
]

LEVELS = [(0, "New friend"), (30, "Buddy"), (120, "Good friend"), (400, "Best friend")]

# Diwali (Lakshmi Puja) dates; the lamp shows a day either side.
DIWALI = {2026: (11, 8), 2027: (10, 29), 2028: (10, 17), 2029: (11, 5), 2030: (10, 26)}

SULK_DAYS = 3                # away this long and Bugsy sulks until petted
LONG_SESSION_S = 50 * 60     # typing this long without a pause earns a nudge


def friendship_level(points):
    idx = 0
    for i, (need, _) in enumerate(LEVELS):
        if points >= need:
            idx = i
    nxt = LEVELS[idx + 1][0] if idx + 1 < len(LEVELS) else None
    return idx, LEVELS[idx][1], nxt


def special_day(today, first_seen=None):
    """-> (hat, lamp, reason) for festivals and Bugsy's birthday."""
    hat = lamp = None
    reason = ""
    md = (today.month, today.day)
    if md in ((12, 31), (1, 1)):
        hat, reason = "party", "Happy New Year!"
    elif (12, 24) <= md <= (12, 26):
        hat, reason = "santa", "Merry Christmas!"
    d = DIWALI.get(today.year)
    if d and abs((today - dt.date(today.year, *d)).days) <= 1:
        lamp, reason = "diya", "Happy Diwali!"
    if first_seen:
        try:
            born = dt.date.fromisoformat(first_seen)
            if (born.month, born.day) == md and today.year > born.year:
                hat, reason = "party", f"It's my birthday! {today.year - born.year} year(s) together!"
        except ValueError:
            pass
    return hat, lamp, reason


class Character:
    def __init__(self, app):
        self.app = app
        self.windows_seen = None
        self.curious_cooldown = 60
        self.build_cooldown = 0
        self.active_streak = 0
        self.in_meeting = False
        self.find_at = dt.datetime.now() + dt.timedelta(minutes=random.uniform(20, 180))
        self.sulking = False
        self.test_meeting_until = None
        self.demo_running_until = None
        self.current_meeting = None
        self.skipped_meetings = set()
        self.done = set()            # once-a-day events, keyed "kind-date"
        st = app.store
        last = st["last_touch_day"]
        if last:
            try:
                gap = (dt.date.today() - dt.date.fromisoformat(last)).days
                self.sulking = gap >= SULK_DAYS
            except ValueError:
                pass
        self.greeted = False

    # ---- helpers ----------------------------------------------------------------
    @property
    def personality(self):
        key = self.app.store["personality"]
        return key if key in phrases.PERSONALITIES else "cheerful"

    def traits(self):
        _, talk, speed, jump = phrases.PERSONALITIES[self.personality]
        return talk, speed, jump

    def pet(self):
        pets = [p for p in self.app.pets if not p.hidden]
        return pets[0] if pets else None

    def speak(self, kind, important=False, pet=None, **fmt):
        pet = pet or self.pet()
        if not pet:
            return False
        if not important and (self.app.quiet() or not self.app.store["chatty"]):
            return False
        text = phrases.say(kind, name=pet.name, owner=self.app.store["owner_name"],
                           personality=self.personality, **fmt)
        pet.say(kind, text=text)
        return True

    def user_busy(self):
        """In a meeting, or working steadily for 5+ minutes: no random chatter."""
        return self.in_meeting or self.active_streak > 300

    def add_friendship(self, points, reason=""):
        st = self.app.store
        today = dt.date.today().isoformat()
        if st["friend_day"] != today:
            st["friend_day"], st["friend_today"] = today, 0
        if st["friend_today"] >= 25:       # a daily cap so it grows over weeks
            return
        st["friend_today"] += points
        before = friendship_level(st["friendship"])[0]
        st["friendship"] += points
        st["last_touch_day"] = today
        after = friendship_level(st["friendship"])[0]
        if after > before:
            p = self.pet()
            if p:
                p.add_hearts(6)
                p.say("love", text=f"We're {LEVELS[after][1].lower()}s now! \u2764\ufe0f")

    def once(self, key):
        k = f"{key}-{dt.date.today()}"
        if k in self.done:
            return False
        self.done.add(k)
        return True

    # ---- hooks from the pets and the app ------------------------------------------
    def on_petted(self, pet):
        self.add_friendship(1)
        if self.sulking:
            self.sulking = False
            pet.add_hearts(5)
            pet.emote("love", force=True, talk=False)
            self.speak("unsulk", important=True, pet=pet)

    def on_fed(self):
        self.add_friendship(2)

    def on_done(self):
        self.add_friendship(1)

    def on_build(self, kind):
        p = self.pet()
        if not p:
            return
        talk = kind != "build_started" or random.random() < 0.6
        if kind == "build_failed":
            p.emote("angry" if self.personality == "grumpy" else "sad", force=True, talk=False)
            p.facepalm = p.t + 40 * 3
            if talk:
                self.speak("build_failed", important=True)
        elif kind in ("build_passed", "build_fixed"):
            p.emote("excited", force=True, talk=False)
            p.add_hearts(4)
            for q in self.app.pets:
                q.jump()
            self.speak("build_passed", important=True)
        elif kind == "build_started" and talk:
            self.speak("build_running")

    def on_landed(self, pet, title, dropped_by_user):
        if not title:
            return
        app_name = phrases.short_title(title, 40)
        spots = self.app.store["spots"]
        if dropped_by_user:
            spots[app_name] = spots.get(app_name, 0) + 1
            if len(spots) > 30:                   # keep the top ones
                for k in sorted(spots, key=spots.get)[:len(spots) - 30]:
                    del spots[k]
        fav = self.favourite()
        if fav and app_name == fav and random.random() < 0.5:
            pet.emote("happy", talk=False)
            pet.set_mode("idle", 40 * random.uniform(20, 40))     # stays a while
            self.speak("fav_spot", important=True, pet=pet, title=title)
            return True
        return False

    def favourite(self):
        spots = self.app.store["spots"]
        if not spots:
            return None
        name = max(spots, key=spots.get)
        return name if spots[name] >= 3 else None

    # ---- once a second ----------------------------------------------------------------
    def tick(self):
        now = dt.datetime.now()
        p = self.pet()
        if not p:
            return
        if not self.greeted and p.t > 40 * 4:
            self.greeted = True
            if self.sulking:
                p.emote("sad", force=True, talk=False)
                self.speak("sulk", important=True)
            elif now.hour < 11 and self.once("morning"):
                p.prop, p.prop_until = "coffee", p.t + 40 * 60 * 8
                self.speak("morning")
            else:
                lvl = friendship_level(self.app.store["friendship"])[0]
                self.speak(f"greet_{lvl}")
            self.add_friendship(3)
        self.tick_activity(p)
        self.tick_meetings(now, p)
        self.tick_routine(now, p)
        self.tick_builds(p)
        self.tick_curiosity(p)
        self.tick_finds(now, p)
        talk, speed, jump = self.traits()
        if jump > 1 and not self.in_meeting and random.random() < 0.004 * jump and p.body.state == "ground":
            p.jump()

    def tick_activity(self, p):
        idle = winapi.idle_seconds()
        if idle < 5:
            self.active_streak += 1
        elif idle >= 60 and self.active_streak > LONG_SESSION_S:
            self.stretch_break(p)
            self.active_streak = 0
        elif idle >= 30:
            self.active_streak = 0                          # a real pause resets the session

    def stretch_break(self, p):
        p.emote("sleepy", force=True, talk=False)          # big stretch and yawn
        p.jump()
        self.speak("coding_break", important=True)

    def tick_meetings(self, now, p):
        current = None
        for m in self.app.todays_meetings():
            if not self.counts_as_meeting(m) or m.get("id") in self.skipped_meetings:
                continue
            end = m.get("end") or m["start"] + dt.timedelta(minutes=30)
            if m["start"] <= now < end:
                current = m
                break
        self.current_meeting = current
        if self.test_meeting_until:
            current = current or (now < self.test_meeting_until)
            if now >= self.test_meeting_until:
                self.test_meeting_until = None
        if current and not self.in_meeting:
            self.meeting_started()
        elif not current and self.in_meeting:
            self.meeting_ended(p)

    @staticmethod
    def counts_as_meeting(m):
        """Real meetings only: not free / out-of-office time, and not day-long blocks."""
        if m.get("busy", 2) not in (1, 2):          # 0 free, 1 tentative, 2 busy, 3 away, 4 elsewhere
            return False
        end = m.get("end") or m["start"] + dt.timedelta(minutes=30)
        return (end - m["start"]) <= dt.timedelta(hours=4)

    def leave_meeting_mode(self):
        if self.current_meeting:
            self.skipped_meetings.add(self.current_meeting.get("id"))
        self.test_meeting_until = None
        p = self.pet()
        if self.in_meeting and p:
            self.meeting_ended(p)

    def meeting_started(self):
        self.in_meeting = True
        for i, q in enumerate(self.app.pets):
            q.headphones = True
            self.park(q, i)

    def park(self, q, i):
        """Out of the way for the meeting: the bottom-right corner of its screen."""
        if q.hidden or q.body.state == "drag":
            return
        left, top, right, bottom = self.app.world.work_area(q.body.x, q.body.y)
        w = q.sprite.iw
        q.body.x = float(right - w * 0.6 - i * w * 0.9 - 6)
        q.body.land("floor", bottom)
        q.d = -1                                            # facing into the screen
        q.set_mode("idle", 40 * 60 * 60)
        q.place()

    def meeting_ended(self, p):
        self.in_meeting = False
        for q in self.app.pets:
            q.headphones = False
            q.set_mode("idle", 40)
            q.jump()                                        # a little wave
        p.emote("happy", talk=False)
        self.speak("meeting_back", important=True)

    def tick_routine(self, now, p):
        st = self.app.store
        hm = now.hour * 60 + now.minute
        work_day = self.app.scheduler.is_work_day(now)
        if work_day and 13 * 60 + 40 <= hm < 14 * 60 + 30 and not self.in_meeting \
                and random.random() < 0.003 and self.once("nap"):
            p.set_mode("sleep", 40 * 60 * 3)
            self.speak("lunch_nap")
        try:
            end = parse_hhmm(st["work_end"])
            end_m = end.hour * 60 + end.minute
        except ValueError:
            end_m = 18 * 60 + 30
        if work_day and end_m <= hm < end_m + 15 and self.once("bye"):
            p.jump()
            p.emote("happy", talk=False)
            self.speak("evening_bye")
        if now.hour >= 21 and winapi.idle_seconds() < 30 and self.once(f"late{now.hour}"):
            p.emote("sleepy", force=True, talk=False)
            self.speak("late_night", important=True)

    def tick_builds(self, p):
        ci = self.app.ci
        demo = self.demo_running_until is not None and dt.datetime.now() < self.demo_running_until
        if not ci and not demo:
            p.nervous = False
            return
        from .pipelines import RUNNING
        running = (ci is not None and any(r.status in RUNNING for r in ci.snapshot()[0])) or (
            self.demo_running_until is not None and dt.datetime.now() < self.demo_running_until)
        p.nervous = running
        if running:
            self.build_cooldown -= 1
            if self.build_cooldown <= 0 and p.body.state == "ground" and p.mode not in ("sleep", "eat"):
                self.build_cooldown = random.randint(25, 60)
                p.d = -p.d
                p.set_mode("walk", 40 * random.uniform(1.0, 2.0))       # pacing
                if random.random() < 0.35:
                    self.speak("build_running")

    def tick_curiosity(self, p):
        world = self.app.world
        ids = {w[0] for w in world.windows}
        if self.windows_seen is None:
            self.windows_seen = ids
            return
        new = [w for w in world.windows if w[0] not in self.windows_seen]
        self.windows_seen = ids
        self.curious_cooldown -= 1
        if not new or self.curious_cooldown > 0 or self.in_meeting:
            return
        hwnd, left, top, right, bottom = new[0]
        title = world.title(hwnd)
        if not title or right - left < 300 or random.random() > 0.5:
            return
        self.curious_cooldown = 180
        if p.body.state == "ground":
            p.d = 1 if (left + right) / 2 > p.body.x else -1
            p.set_mode("walk", 40 * 3)
        p.emote("curious", force=True, talk=False)
        self.speak("new_window", important=True, title=title)

    def tick_finds(self, now, p):
        if now < self.find_at:
            return
        st = self.app.store
        today = now.date().isoformat()
        self.find_at = now + dt.timedelta(hours=random.uniform(3, 6))
        if st["found_day"] == today or not self.app.scheduler.in_work_hours(now):
            return
        self.find_something(p)

    def find_something(self, p):
        st = self.app.store
        today = dt.date.today().isoformat()
        owned = {c["name"] for c in st["collection"]}
        fresh = [i for i in ITEMS if i[1] not in owned] or ITEMS
        icon, name = random.choice(fresh)
        st["collection"] = list(st["collection"]) + [{"icon": icon, "name": name, "date": today}]
        st["found_day"] = today
        st.save()
        p.add_hearts(3)
        p.emote("excited", force=True, talk=False)
        self.speak("found_item", important=True, item=name)

    # ---- "Try a reaction" menu ---------------------------------------------------------
    def demo(self, what):
        p = self.pet()
        if not p:
            return
        now = dt.datetime.now()
        if what == "failed":
            self.on_build("build_failed")
        elif what == "passed":
            self.on_build("build_passed")
        elif what == "running":
            self.demo_running_until = now + dt.timedelta(seconds=20)
            self.speak("build_running", important=True)
        elif what == "meeting":
            self.test_meeting_until = now + dt.timedelta(seconds=20)
            self.meeting_started()
            p.say("idle", text="Meeting mode for 20 seconds. Shh...")
        elif what == "coffee":
            p.prop, p.prop_until = "coffee", p.t + 40 * 60
            self.speak("morning", important=True)
        elif what == "stretch":
            self.stretch_break(p)
        elif what == "find":
            self.find_something(p)
        elif what == "sulk":
            self.sulking = True
            p.emote("sad", force=True, talk=False)
            self.speak("sulk", important=True)
            p.say("sulk", text="Hmph. (Pet me to make up.)")
        elif what == "curious":
            self.speak("new_window", important=True, title="Notepad++")
            p.emote("curious", force=True, talk=False)
        elif what == "late":
            p.emote("sleepy", force=True, talk=False)
            self.speak("late_night", important=True)

    # ---- for drawing -----------------------------------------------------------------
    def today_props(self):
        return special_day(dt.date.today(), self.app.store["first_seen"])
