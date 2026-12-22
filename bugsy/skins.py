"""Colour schemes. pattern: spots | stripes | none | stars."""

SKINS = {
    "ladybug": dict(label="Ladybug", shell="#e8463a", edge="#7a1f18", shine="#ff9d8f",
                    pattern="spots", mark="#2b1d1a"),
    "bee": dict(label="Bumblebee", shell="#ffc531", edge="#9a6a00", shine="#ffe8a3",
                pattern="stripes", mark="#2b1d1a"),
    "emerald": dict(label="Emerald beetle", shell="#2fbf71", edge="#136b3d", shine="#a6f2c9",
                    pattern="none", mark="#136b3d"),
    "midnight": dict(label="Midnight beetle", shell="#5b5fe8", edge="#26288a", shine="#c3c5ff",
                     pattern="stars", mark="#fff3b0"),
}

INK = "#2b1d1a"        # legs, head
CHEEK = "#ff8fa3"
EYE = "white"


def get(name):
    return SKINS.get(name, SKINS["ladybug"])
