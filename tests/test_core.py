"""Run:  python -m unittest discover tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))

from bugsy.needs import Needs                 # noqa: E402
from bugsy.physics import Body                # noqa: E402
from bugsy.world import World                 # noqa: E402
from bugsy import phrases                     # noqa: E402


class FakeApi:
    """One 1920x1040 work area; windows are given as (hwnd, l, t, r, b)."""

    def __init__(self, windows=(), covered=()):
        self.windows = list(windows)
        self.covered = set(covered)

    def list_windows(self, own):
        return list(self.windows)

    def virtual_screen(self):
        return 0, 0, 1920, 1080

    def work_area(self, x, y):
        return 0, 0, 1920, 1040

    def top_window_at(self, x, y):
        for hwnd, l, t, r, b in self.windows:
            if l <= x <= r and t <= y <= b:
                return None if hwnd in self.covered else hwnd
        return None

    def window_title(self, hwnd):
        return "notes.txt - Notepad"


def make_world(**kw):
    w = World(FakeApi(**kw))
    w.refresh()
    return w


def drop(body, world, frames=200):
    for _ in range(frames):
        if body.step_air(world):
            return True
    return False


class PhysicsTests(unittest.TestCase):
    def test_lands_on_floor(self):
        b = Body(500, 100, 84, 76)
        self.assertTrue(drop(b, make_world()))
        self.assertEqual((b.on, b.y), ("floor", 1040))

    def test_lands_on_window_top(self):
        b = Body(500, 100, 84, 76)
        self.assertTrue(drop(b, make_world(windows=[(7, 300, 400, 900, 800)])))
        self.assertEqual((b.on, b.y), (7, 400))

    def test_covered_ledge_is_skipped(self):
        b = Body(500, 100, 84, 76)
        drop(b, make_world(windows=[(7, 300, 400, 900, 800)], covered=[7]))
        self.assertEqual(b.on, "floor")

    def test_rides_with_moving_window_and_falls_off_when_gone(self):
        api = FakeApi(windows=[(7, 300, 400, 900, 800)])
        world = World(api)
        world.refresh()
        b = Body(500, 100, 84, 76)
        drop(b, world)
        api.windows = [(7, 350, 420, 950, 820)]
        world.refresh()
        self.assertIsNotNone(b.support(world))
        self.assertEqual((b.x, b.y), (550, 420))
        api.windows = []
        world.refresh()
        self.assertIsNone(b.support(world))
        self.assertEqual(b.state, "air")

    def test_maximised_window_is_not_a_ledge(self):
        b = Body(500, 100, 84, 76)
        drop(b, make_world(windows=[(7, 0, 0, 1920, 1040)]))
        self.assertEqual(b.on, "floor")

    def test_walls_keep_body_on_screen(self):
        b = Body(100, 300, 84, 76)
        b.fall(vx=-40)
        drop(b, make_world())
        self.assertGreaterEqual(b.x, 42)


class NeedsTests(unittest.TestCase):
    def test_hunger_grows_and_feeding_helps(self):
        n = Needs(hunger=0)
        n.tick(60 * 60)                # one hour
        self.assertAlmostEqual(n.hunger, 90, delta=1)
        self.assertEqual(n.mood, "hungry")
        n.feed()
        self.assertLess(n.hunger, 50)

    def test_sleep_restores_energy(self):
        n = Needs(energy=10)
        self.assertEqual(n.mood, "sleepy")
        n.tick(10 * 60, sleeping=True)
        self.assertGreater(n.energy, 60)

    def test_values_stay_in_range(self):
        n = Needs(100, 0, 0)
        n.tick(10 ** 6)
        self.assertEqual((n.hunger, n.energy, n.happiness), (100, 0, 0))

    def test_round_trip(self):
        n = Needs(12.34, 56.78, 90.12)
        self.assertEqual(Needs.from_dict(n.to_dict()).to_dict(), n.to_dict())


class PhraseTests(unittest.TestCase):
    def test_short_title(self):
        self.assertEqual(phrases.short_title("notes.txt - Notepad"), "Notepad")
        self.assertTrue(len(phrases.short_title("x" * 40)) <= 18)

    def test_format(self):
        self.assertIn("Notepad", phrases.say("landed_window", title="a - Notepad"))


if __name__ == "__main__":
    unittest.main()


class ClimbingTests(unittest.TestCase):
    def test_screen_wall_and_ceiling_support(self):
        world = make_world()
        b = Body(0, 500, 60, 80)
        b.attach_wall(0, 500, -1, "screen")
        self.assertEqual(b.wall_support(world), (0, 1040))
        b.attach_wall(1920, 500, 1, "screen")
        b.wall_support(world)
        self.assertEqual(b.x, 1920)
        b.attach_ceiling(700, 0)
        self.assertEqual(b.ceiling_support(world), (0, 1920))

    def test_window_side_rides_with_window_and_falls_when_closed(self):
        api = FakeApi(windows=[(7, 300, 400, 900, 800)])
        world = World(api)
        world.refresh()
        b = Body(0, 0, 60, 80)
        b.attach_wall(900, 500, -1, 7, anchor_y=400)
        self.assertEqual(b.wall_support(world), (400, 800))
        api.windows = [(7, 350, 420, 950, 820)]
        world.refresh()
        b.wall_support(world)
        self.assertEqual((b.x, b.y), (950, 520))
        api.windows = []
        world.refresh()
        self.assertIsNone(b.wall_support(world))
        self.assertEqual(b.state, "air")

    def test_hanging_follows_corner(self):
        api = FakeApi(windows=[(7, 300, 400, 900, 800)])
        world = World(api)
        world.refresh()
        b = Body(0, 0, 60, 80)
        b.hang_from(900, 400, 7, -1, 400)
        api.windows = [(7, 310, 410, 910, 810)]
        world.refresh()
        self.assertTrue(b.hang_support(world))
        self.assertEqual((b.x, b.y), (910, 410))


class TimeFormatTests(unittest.TestCase):
    def test_twelve_hour(self):
        import datetime as dt
        from bugsy.reminders import fmt12, parse_hhmm
        self.assertEqual(parse_hhmm("5:30 PM"), dt.time(17, 30))
        self.assertEqual(parse_hhmm("12:05 am"), dt.time(0, 5))
        self.assertEqual(parse_hhmm("17:30"), dt.time(17, 30))
        self.assertEqual(fmt12(dt.time(0, 5)), "12:05 AM")
        self.assertEqual(fmt12(dt.time(13, 0)), "1:00 PM")
        with self.assertRaises(ValueError):
            parse_hhmm("13:00 PM")


class EmotionTests(unittest.TestCase):
    def test_stronger_feeling_wins_and_fades(self):
        from bugsy.emotions import Feelings
        f = Feelings(fps=10)
        self.assertTrue(f.feel("scared", 1))
        self.assertFalse(f.feel("bored"))            # weaker one does not interrupt
        self.assertTrue(f.feel("bored", force=True))
        for _ in range(60):
            f.tick()
        self.assertIsNone(f.active)
