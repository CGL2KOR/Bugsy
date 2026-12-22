"""Hunger, energy and happiness, all 0..100. Rates are per minute of real time."""

HUNGER_PER_MIN = 1.5        # empty -> starving in about an hour
ENERGY_DRAIN_PER_MIN = 1.0  # awake
ENERGY_GAIN_PER_MIN = 6.0   # asleep
HAPPY_DRIFT_PER_MIN = 0.3
HAPPY_HUNGRY_PER_MIN = 1.0  # extra loss while hungry


def _clamp(v):
    return max(0.0, min(100.0, v))


class Needs:
    def __init__(self, hunger=20.0, energy=80.0, happiness=70.0):
        self.hunger, self.energy, self.happiness = float(hunger), float(energy), float(happiness)

    def tick(self, seconds, sleeping=False):
        m = seconds / 60.0
        self.hunger = _clamp(self.hunger + HUNGER_PER_MIN * m)
        if sleeping:
            self.energy = _clamp(self.energy + ENERGY_GAIN_PER_MIN * m)
        else:
            self.energy = _clamp(self.energy - ENERGY_DRAIN_PER_MIN * m)
        loss = HAPPY_DRIFT_PER_MIN + (HAPPY_HUNGRY_PER_MIN if self.hunger > 70 else 0)
        self.happiness = _clamp(self.happiness - loss * m)

    def feed(self):
        self.hunger = _clamp(self.hunger - 45)
        self.happiness = _clamp(self.happiness + 10)

    def pet(self):
        self.happiness = _clamp(self.happiness + 6)

    def cheer(self, amount=5):
        self.happiness = _clamp(self.happiness + amount)

    @property
    def mood(self):
        if self.energy < 20:
            return "sleepy"
        if self.hunger > 70:
            return "hungry"
        if self.happiness < 30:
            return "sad"
        if self.happiness > 75:
            return "happy"
        return "ok"

    def to_dict(self):
        return {"hunger": round(self.hunger, 1), "energy": round(self.energy, 1),
                "happiness": round(self.happiness, 1)}

    @classmethod
    def from_dict(cls, d):
        d = d or {}
        return cls(d.get("hunger", 20), d.get("energy", 80), d.get("happiness", 70))
