"""Spoken reminders with the voices built into Windows, offline.

Two Windows voice systems are used:
  * the modern one (Windows.Media.SpeechSynthesis, "OneCore"): the voices you add in
    Windows Settings > Time & language > Speech, including English (India): Heera and Ravi;
  * the classic one (System.Speech, "Desktop" voices such as David and Zira), as a fallback.

No Python package needed: each line is spoken by a hidden PowerShell process.
The text goes in through an environment variable, never into the command line,
so nothing in a meeting title can change what runs. One line at a time.
"""
import logging
import os
import queue
import subprocess
import sys
import threading
from dataclasses import dataclass

IS_WIN = sys.platform == "win32"
_NO_WINDOW = 0x08000000          # CREATE_NO_WINDOW

LANGUAGES = {
    "en-IN": "English (India)", "en-US": "English (United States)",
    "en-GB": "English (United Kingdom)", "en-AU": "English (Australia)",
    "en-CA": "English (Canada)", "hi-IN": "Hindi (India)", "ta-IN": "Tamil (India)",
    "te-IN": "Telugu (India)", "kn-IN": "Kannada (India)", "mr-IN": "Marathi (India)",
    "de-DE": "German", "fr-FR": "French", "es-ES": "Spanish", "ja-JP": "Japanese",
}
DEFAULT_LANG = "en-IN"

_WINRT = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime]
"""

_LIST = _WINRT + r"""
try {
  [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | ForEach-Object {
    "onecore|$($_.Id)|$($_.DisplayName)|$($_.Language)|$($_.Gender)" }
} catch {}
Add-Type -AssemblyName System.Speech
(New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices() |
  Where-Object { $_.Enabled } | ForEach-Object {
    "sapi|$($_.VoiceInfo.Name)|$($_.VoiceInfo.Name)|$($_.VoiceInfo.Culture.Name)|$($_.VoiceInfo.Gender)" }
"""

_SPEAK_ONECORE = _WINRT + r"""
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
  $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
$s = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
$all = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices
$v = $all | Where-Object { $_.Id -eq $env:BUGSY_VOICE_ID } | Select-Object -First 1
if (-not $v -and $env:BUGSY_LANG) { $v = $all | Where-Object { $_.Language -eq $env:BUGSY_LANG } | Select-Object -First 1 }
if ($v) { $s.Voice = $v }
try { $s.Options.SpeakingRate = [double]$env:BUGSY_RATE_X; $s.Options.AudioVolume = [double]$env:BUGSY_VOLUME_X } catch {}
$task = $asTask.MakeGenericMethod([Windows.Media.SpeechSynthesis.SpeechSynthesisStream]).Invoke($null, @($s.SynthesizeTextToStreamAsync($env:BUGSY_SAY)))
$null = $task.Wait(-1)
$path = Join-Path $env:TEMP ("bugsy_say_" + [guid]::NewGuid().ToString() + ".wav")
$out = [System.IO.File]::Create($path)
[System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($task.Result).CopyTo($out)
$out.Close()
(New-Object System.Media.SoundPlayer $path).PlaySync()
Remove-Item $path -ErrorAction SilentlyContinue
"""

_SPEAK_SAPI = r"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
if ($env:BUGSY_VOICE_ID) { try { $s.SelectVoice($env:BUGSY_VOICE_ID) } catch {} }
elseif ($env:BUGSY_LANG) {
  $v = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -eq $env:BUGSY_LANG } | Select-Object -First 1
  if ($v) { $s.SelectVoice($v.VoiceInfo.Name) } }
$s.Rate = [int]$env:BUGSY_RATE
$s.Volume = [int]$env:BUGSY_VOLUME
$s.Speak($env:BUGSY_SAY)
"""


@dataclass
class VoiceInfo:
    engine: str      # onecore | sapi
    id: str
    name: str        # plain name: "Heera"
    lang: str        # "en-IN"
    gender: str      # "Female" | "Male" | ""

    @property
    def label(self):
        return f"{self.name} \u00b7 {self.gender}" if self.gender else self.name

    @property
    def key(self):
        return f"{self.engine}|{self.id}"


def plain_name(display):
    """'Microsoft Heera Desktop - English (India)' -> 'Heera'."""
    name = display.split(" - ")[0]
    for word in ("Microsoft ", " Desktop", " Mobile", " Online", " (Natural)"):
        name = name.replace(word, "")
    return name.strip() or display


def language_name(code):
    return LANGUAGES.get(code, code)


def parse_voices(text):
    """Lines from the list script -> voices, one per name and language (modern ones first)."""
    seen, out = set(), []
    for line in text.splitlines():
        parts = line.strip().split("|")
        if len(parts) != 5:
            continue
        engine, vid, display, lang, gender = parts
        gender = {"0": "", "1": "Male", "2": "Female"}.get(gender, gender)
        gender = gender if gender in ("Male", "Female") else ""
        v = VoiceInfo(engine, vid, plain_name(display), lang, gender)
        dedupe = (v.name.lower(), v.lang.lower())
        if dedupe in seen:
            continue
        seen.add(dedupe)
        out.append(v)
    out.sort(key=lambda v: (v.engine != "onecore", v.name))
    return out


def available():
    return IS_WIN


def _powershell(script, env=None, timeout=90):
    return subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
         "-Command", script],
        env=env, capture_output=True, text=True, timeout=timeout,
        creationflags=_NO_WINDOW if IS_WIN else 0)


def list_voices():
    """All installed voices (slow: call from a worker thread)."""
    if not IS_WIN:
        return []
    try:
        return parse_voices(_powershell(_LIST, timeout=30).stdout)
    except Exception:
        logging.exception("Could not list voices")
        return []


def open_speech_settings():
    if IS_WIN:
        try:
            os.startfile("ms-settings:speech")
        except Exception:
            logging.exception("Could not open speech settings")


class Voice:
    def __init__(self, settings):
        """settings: callable -> (enabled, voice key "engine|id" or "", language, rate -5..5, volume 0..100)."""
        self.settings = settings
        self._q = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="voice", daemon=True)
        self._thread.start()

    def say(self, text, force=False, override=None):
        """override: settings tuple to use for this line only (Test voice)."""
        enabled = self.settings()[0]
        if IS_WIN and text and (enabled or force) and self._q.qsize() < 3:
            self._q.put((text, override))

    def _run(self):
        while True:
            item = self._q.get()
            if item is None:
                return
            text, override = item
            _, key, lang, rate, volume = override or self.settings()
            engine, _, vid = (key or "").partition("|")
            env = dict(os.environ, BUGSY_SAY=text[:400], BUGSY_LANG=lang or "",
                       BUGSY_RATE=str(int(rate) * 2), BUGSY_VOLUME=str(int(volume)),
                       BUGSY_RATE_X=f"{1.12 ** int(rate):.3f}", BUGSY_VOLUME_X=f"{int(volume) / 100:.2f}")
            try:
                if engine != "sapi":
                    env["BUGSY_VOICE_ID"] = vid if engine == "onecore" else ""
                    r = _powershell(_SPEAK_ONECORE, env=env)
                    if r.returncode == 0:
                        continue
                    logging.info("Modern voice failed, using the classic one: %s", r.stderr[-300:])
                    env["BUGSY_VOICE_ID"] = ""
                else:
                    env["BUGSY_VOICE_ID"] = vid
                _powershell(_SPEAK_SAPI, env=env)
            except Exception:
                logging.exception("Speaking failed")

    def stop(self):
        self._q.put(None)
