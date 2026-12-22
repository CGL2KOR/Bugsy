import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from bugsy.capture import parse  # noqa: E402

NOW = dt.datetime(2026, 12, 21, 13, 10)          # a Monday, 1:10 PM


def p(line):
    kind, when, text = parse(line, NOW)
    return kind, (when.strftime("%a %H:%M") if when else None), text


class CaptureTests(unittest.TestCase):
    def test_times(self):
        self.assertEqual(p("call Raj at 4 pm"), ("reminder", "Mon 16:00", "Call Raj"))
        self.assertEqual(p("call Raj at 4pm"), ("reminder", "Mon 16:00", "Call Raj"))
        self.assertEqual(p("call Raj at 4"), ("reminder", "Mon 16:00", "Call Raj"))
        self.assertEqual(p("standup 16:30"), ("reminder", "Mon 16:30", "Standup"))
        self.assertEqual(p("review at 11"), ("reminder", "Mon 23:00", "Review"))
        self.assertEqual(p("check build at 10:30 am"), ("reminder", "Tue 10:30", "Check build"))

    def test_relative(self):
        self.assertEqual(p("remind me to deploy in 20 min"), ("reminder", "Mon 13:30", "Deploy"))
        self.assertEqual(p("stretch in an hour"), ("reminder", "Mon 14:10", "Stretch"))
        self.assertEqual(p("in 2 hours send report"), ("reminder", "Mon 15:10", "Send report"))

    def test_days(self):
        self.assertEqual(p("standup notes tomorrow 9:30"), ("reminder", "Tue 09:30", "Standup notes"))
        self.assertEqual(p("pay bill on friday at 11am"), ("reminder", "Fri 11:00", "Pay bill"))
        self.assertEqual(p("renew licence tomorrow"), ("reminder", "Tue 09:00", "Renew licence"))
        self.assertEqual(p("demo on mon at 3 pm"), ("reminder", "Mon 15:00", "Demo"))

    def test_notes(self):
        self.assertEqual(p("deploy notes for v2.3"), ("note", None, "Deploy notes for v2.3"))
        self.assertEqual(p("note: at 4 pm the build broke"), ("note", None, "At 4 pm the build broke"))
        self.assertEqual(p("   "), (None, None, ""))


if __name__ == "__main__":
    unittest.main()
