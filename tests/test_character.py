import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from bugsy import phrases  # noqa: E402
from bugsy.character import ITEMS, friendship_level, special_day  # noqa: E402


class CharacterTests(unittest.TestCase):
    def test_levels(self):
        self.assertEqual(friendship_level(0)[1], "New friend")
        self.assertEqual(friendship_level(30)[1], "Buddy")
        self.assertEqual(friendship_level(500), (3, "Best friend", None))
        self.assertEqual(friendship_level(100)[2], 120)

    def test_special_days(self):
        self.assertEqual(special_day(dt.date(2026, 12, 25))[0], "santa")
        self.assertEqual(special_day(dt.date(2026, 12, 31))[0], "party")
        self.assertEqual(special_day(dt.date(2026, 11, 8))[1], "diya")
        self.assertEqual(special_day(dt.date(2026, 11, 7))[1], "diya")
        self.assertEqual(special_day(dt.date(2026, 6, 3)), (None, None, ""))
        hat, _, why = special_day(dt.date(2027, 12, 14), "2026-12-14")
        self.assertEqual(hat, "party")
        self.assertIn("birthday", why)
        self.assertIsNone(special_day(dt.date(2026, 12, 14), "2026-12-14")[0])   # not on day one

    def test_personality_lines(self):
        for key in phrases.PERSONALITIES:
            for kind in ("idle", "build_failed", "build_passed", "found_item", "sulk", "greet_3"):
                line = phrases.say(kind, owner="Alex", personality=key, item="a gear", title="Code")
                self.assertTrue(line and "{" not in line, (key, kind, line))

    def test_items_unique(self):
        self.assertEqual(len({n for _, n in ITEMS}), len(ITEMS))


if __name__ == "__main__":
    unittest.main()


class MeetingFilterTests(unittest.TestCase):
    def m(self, h0, h1, busy=2):
        d = dt.datetime(2026, 12, 21)
        return {"start": d + dt.timedelta(hours=h0), "end": d + dt.timedelta(hours=h1), "busy": busy}

    def test_counts(self):
        from bugsy.character import Character
        c = Character.counts_as_meeting
        self.assertTrue(c(self.m(14, 15)))
        self.assertTrue(c(self.m(14, 15, busy=1)))          # tentative
        self.assertFalse(c(self.m(14, 15, busy=0)))         # free
        self.assertFalse(c(self.m(9, 18)))                  # day-long block
        self.assertFalse(c(self.m(14, 15, busy=3)))         # out of office
        self.assertTrue(c({"start": dt.datetime(2026, 12, 21, 14)}))   # hand-added, no end
