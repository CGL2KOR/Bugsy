"""Voice list parsing and plain names (the speaking itself needs Windows)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))

from bugsy import voice  # noqa: E402

SAMPLE = """onecore|HKLM\\Tokens\\MSTTS_V110_enIN_HeeraM|Microsoft Heera|en-IN|Female
onecore|HKLM\\Tokens\\MSTTS_V110_enIN_RaviM|Microsoft Ravi|en-IN|Male
onecore|HKLM\\Tokens\\MSTTS_V110_enUS_ZiraM|Microsoft Zira|en-US|Female
onecore|HKLM\\Tokens\\MSTTS_V110_enUS_DavidM|Microsoft David|en-US|Male
sapi|Microsoft David Desktop|Microsoft David Desktop|en-US|Male
sapi|Microsoft Zira Desktop|Microsoft Zira Desktop|en-US|Female
garbage line
"""


class VoiceTests(unittest.TestCase):
    def test_plain_names(self):
        self.assertEqual(voice.plain_name("Microsoft Zira Desktop"), "Zira")
        self.assertEqual(voice.plain_name("Microsoft Heera Desktop - English (India)"), "Heera")
        self.assertEqual(voice.language_name("en-IN"), "English (India)")

    def test_parse_dedupes_and_prefers_modern(self):
        vs = voice.parse_voices(SAMPLE)
        self.assertEqual(len(vs), 4)
        self.assertTrue(all(v.engine == "onecore" for v in vs))
        india = [v.label for v in vs if v.lang == "en-IN"]
        self.assertEqual(india, ["Heera \u00b7 Female", "Ravi \u00b7 Male"])

    def test_classic_only(self):
        vs = voice.parse_voices("sapi|Microsoft Zira Desktop|Microsoft Zira Desktop|en-US|Female")
        self.assertEqual((vs[0].name, vs[0].key), ("Zira", "sapi|Microsoft Zira Desktop"))


if __name__ == "__main__":
    unittest.main()
