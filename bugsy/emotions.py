"""Feelings: short-lived emotions on top of the slower needs-based mood.

Each emotion has an on-screen sign (drawn by renderer.draw_emotion), body
language (applied in Pet.paint) and things to say (phrases.LINES).
"""
import random

# name: (label for the menu, default seconds, body language)
EMOTIONS = {
    "happy": ("happy", 4, "bounce"),
    "excited": ("excited", 3, "hop"),
    "love": ("in love", 4, "bounce"),
    "proud": ("proud", 3, "puff"),
    "surprised": ("surprised", 2, "jolt"),
    "curious": ("curious", 3, "tilt"),
    "scared": ("scared", 3, "tremble"),
    "dizzy": ("dizzy", 4, "wobble"),
    "angry": ("grumpy", 3, "shake"),
    "sad": ("sad", 5, "droop"),
    "bored": ("bored", 5, "droop"),
    "sleepy": ("sleepy", 5, "sway"),
    "hungry": ("hungry", 5, "droop"),
}

# the needs-based mood shows as a gentle background emotion now and then
MOOD_EMOTION = {"hungry": "hungry", "sleepy": "sleepy", "sad": "sad", "happy": "happy"}


class Feelings:
    def __init__(self, fps=40):
        self.fps = fps
        self.name = None
        self.frames = 0
        self.total = 1

    def feel(self, name, seconds=None, force=False):
        """Start an emotion. A stronger one already showing is not replaced unless forced."""
        if name not in EMOTIONS:
            return False
        if self.name and self.frames > 0 and not force and _rank(name) < _rank(self.name):
            return False
        secs = EMOTIONS[name][1] if seconds is None else seconds
        self.name, self.frames = name, int(secs * self.fps)
        self.total = max(1, self.frames)
        return True

    def tick(self):
        if self.frames > 0:
            self.frames -= 1
            if self.frames == 0:
                self.name = None

    @property
    def active(self):
        return self.name if self.frames > 0 else None

    @property
    def strength(self):
        """1.0 when it starts, fading to 0 at the end (for fade-outs)."""
        return min(1.0, self.frames / max(1, min(self.total, self.fps)))

    @property
    def body(self):
        return EMOTIONS[self.name][2] if self.active else None

    def label(self, mood):
        if self.active:
            return EMOTIONS[self.name][0]
        return mood

    @property
    def elapsed(self):
        """Seconds since the current emotion started."""
        return (self.total - self.frames) / self.fps if self.active else 0.0

    def maybe_from_mood(self, mood, chance=0.0005):
        """Now and then show the slow mood as a visible emotion."""
        name = MOOD_EMOTION.get(mood)
        if name and not self.active and random.random() < chance:
            self.feel(name)


_ORDER = ["bored", "sleepy", "curious", "happy", "hungry", "sad", "proud", "love",
          "excited", "surprised", "angry", "dizzy", "scared"]


def _rank(name):
    return _ORDER.index(name) if name in _ORDER else 0
