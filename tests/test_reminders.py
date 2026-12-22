"""Run:  python -m unittest discover tests"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))

from bugsy.config import DEFAULTS                     # noqa: E402
from bugsy.reminders import Scheduler, manual_meetings, parse_times  # noqa: E402

MON = dt.datetime(2026, 12, 14)      # a Monday


def at(day, hhmm):
    h, m = map(int, hhmm.split(":"))
    return day.replace(hour=h, minute=m)


def cfg(**over):
    c = {k: v for k, v in DEFAULTS.items()}
    c.update(over)
    return c


def run(s, start, minutes, **kw):
    """Step minute by minute, collect alert kinds with times."""
    out, t = [], start
    for _ in range(minutes):
        out += [(f"{t:%H:%M}", a.kind, a) for a in s.due(t, **kw)]
        t += dt.timedelta(minutes=1)
    return out


class SchedulerTests(unittest.TestCase):
    def test_no_routine_reminders_even_if_old_settings_ask(self):
        s = Scheduler(cfg(water_minutes=45, break_minutes=45, tea_times="11:00, 16:30",
                          lunch_time="13:00"))
        self.assertEqual(run(s, at(MON, "08:00"), 12 * 60), [])

    def test_focus_mutes_routine_but_not_meetings_or_custom(self):
        meeting = [{"id": "x", "start": at(MON, "11:00"), "title": "Standup", "link": None}]
        s = Scheduler(cfg(custom_reminders=[{"time": "10:30", "text": "Call Raj", "repeat": "daily"}]))
        kinds = [k for _, k, _ in run(s, at(MON, "10:00"), 90, meetings=meeting, focus=True)]
        self.assertEqual(kinds, ["custom", "meeting"])

    def test_dnd_lets_only_meetings_through(self):
        meeting = [{"id": "x", "start": at(MON, "11:00"), "title": "Standup", "link": None}]
        s = Scheduler(cfg(custom_reminders=[{"time": "10:30", "text": "Call", "repeat": "daily"}]))
        got = run(s, at(MON, "10:00"), 90, meetings=meeting, dnd=True)
        self.assertEqual([k for _, k, _ in got], ["meeting"])
        self.assertEqual(got[0][0], "10:55")
        self.assertIn("in 5 min", got[0][2].text)

    def test_once_reminder_only_on_its_date(self):
        r = [{"time": "12:00", "text": "Pay bill", "repeat": "once", "date": "2026-12-15"}]
        s = Scheduler(cfg(water_minutes=0, break_minutes=0, tea_times="", lunch_time="",
                          custom_reminders=r))
        self.assertEqual(run(s, at(MON, "11:00"), 120), [])
        tue = MON + dt.timedelta(days=1)
        self.assertEqual([k for _, k, _ in run(s, at(tue, "11:00"), 120)], ["custom"])

    def test_snooze(self):
        s = Scheduler(cfg(custom_reminders=[{"time": "13:00", "text": "Lunch", "repeat": "daily"}]))
        first = s.due(at(MON, "13:00"))
        self.assertEqual(len(first), 1)
        s.snooze(first[0], at(MON, "13:00"), 10)
        got = run(s, at(MON, "13:01"), 15)
        self.assertEqual([(t, k) for t, k, _ in got], [("13:10", "custom")])

    def test_manual_meetings_and_parse(self):
        ms = manual_meetings([{"date": "2026-12-14", "time": "15:00", "title": "Review"},
                              {"date": "2026-12-15", "time": "15:00", "title": "Tomorrow"}], MON.date())
        self.assertEqual([m["title"] for m in ms], ["Review"])
        self.assertEqual(ms[0]["end"].strftime("%H:%M"), "15:30")          # no end -> 30 min
        ms = manual_meetings([{"date": "2026-12-14", "time": "15:00", "end": "16:15", "title": "Long"}],
                             MON.date())
        self.assertEqual(ms[0]["end"].strftime("%H:%M"), "16:15")
        self.assertEqual(len(parse_times("11:00, bad, 16:30")), 2)


class AvatarTests(unittest.TestCase):
    def test_background_removed_and_trimmed(self):
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            self.skipTest("Pillow not installed")
        import tempfile
        from bugsy import avatar
        img = Image.new("RGB", (200, 200), (255, 112, 112))      # coral background
        ImageDraw.Draw(img).ellipse((60, 40, 140, 180), fill=(30, 30, 30))
        path = os.path.join(tempfile.mkdtemp(), "a.png")
        img.save(path)
        out = avatar.prepare(path, 110, remove_bg=True)
        self.assertEqual(out.height, 110)
        self.assertLess(out.width, 85)                 # trimmed to the figure
        self.assertEqual(out.getpixel((0, 0))[3], 0)   # corner is transparent
        self.assertEqual(out.getpixel((out.width // 2, out.height // 2))[3], 255)


if __name__ == "__main__":
    unittest.main()


class Avatar3DTests(unittest.TestCase):
    def test_turning_frames_have_no_holes(self):
        try:
            import numpy as np
            from PIL import Image, ImageDraw
        except ImportError:
            self.skipTest("numpy / Pillow not installed")
        import tempfile
        os.environ["APPDATA"] = tempfile.mkdtemp()
        from bugsy import avatar3d
        img = Image.new("RGB", (160, 200), (255, 112, 112))
        ImageDraw.Draw(img).ellipse((30, 20, 130, 190), fill=(40, 90, 200))
        path = os.path.join(tempfile.mkdtemp(), "b.png")
        img.save(path)
        sp = avatar3d.TurningSprite(path, 0.8, use_ai=False)
        self.assertEqual(len(sp.frames), 15)
        for a in (-35, 0, 35):
            arr = np.asarray(sp.frames[a])
            solid = arr[:, :, 3] > 250
            rows = np.nonzero(solid.any(1))[0]
            mid = solid[rows[len(rows) // 2]]
            cols = np.nonzero(mid)[0]
            self.assertTrue(mid[cols[0]:cols[-1] + 1].all(), f"gap at {a} degrees")
        self.assertEqual(sp.nearest(100), 35)
        self.assertEqual(sp.nearest(-7), -5)
