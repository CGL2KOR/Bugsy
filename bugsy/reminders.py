"""Reminder scheduling: water, stretch, tea, lunch, custom reminders and meetings.

Pure Python (no Tk), so it is unit tested. The app calls Scheduler.due(now, ...)
about once a second and shows every Alert it returns.
"""
import datetime as dt
from dataclasses import dataclass

FIXED_WINDOW = dt.timedelta(minutes=10)    # a 13:00 reminder still fires until 13:10
MEETING_GRACE = dt.timedelta(minutes=2)    # remind up to 2 min after a meeting started

TEXTS = {
    "water": "Time for a glass of water!",
    "stretch": "Stretch break! Stand up and move a little.",
    "tea": "Tea break! Step away for a few minutes.",
    "lunch": "Lunch time! Go eat something good.",
}


@dataclass
class Alert:
    key: str
    kind: str          # water | stretch | tea | lunch | custom | meeting | focus
    text: str
    link: str = None   # meeting join link


def parse_hhmm(text):
    """'9:05', '17:30', '5:30 PM' or '5:30pm' -> time. Raises ValueError on bad input."""
    t = str(text).strip().upper().replace(".", "")
    ampm = None
    for tag in ("AM", "PM"):
        if t.endswith(tag):
            ampm, t = tag, t[:-2].strip()
    h, m = t.split(":")
    h, m = int(h), int(m)
    if ampm:
        if not 1 <= h <= 12:
            raise ValueError(text)
        h = h % 12 + (12 if ampm == "PM" else 0)
    return dt.time(h, m)


def fmt12(t):
    """time or datetime -> '5:30 PM'."""
    return f"{t.hour % 12 or 12}:{t.minute:02d} {'AM' if t.hour < 12 else 'PM'}"


def parse_times(value):
    """'11:00 AM, 4:30 PM' or ['11:00', '16:30'] -> [time, time], skipping bad entries."""
    items = value.split(",") if isinstance(value, str) else (value or [])
    out = []
    for item in items:
        try:
            out.append(parse_hhmm(item))
        except (ValueError, TypeError):
            pass
    return out


class Scheduler:
    def __init__(self, cfg):
        """cfg: anything with [] access to the settings keys (the Store)."""
        self.cfg = cfg
        self.fired = set()
        self.last = {}           # interval kind -> datetime it last fired (or started counting)
        self.snoozed = []        # [(when, Alert)]

    # ---- helpers ---------------------------------------------------------
    def is_work_day(self, now):
        return now.weekday() in (self.cfg["work_days"] or [])

    def in_work_hours(self, now):
        if not self.is_work_day(now):
            return False
        try:
            start, end = parse_hhmm(self.cfg["work_start"]), parse_hhmm(self.cfg["work_end"])
        except ValueError:
            return True
        return start <= now.time() < end

    def snooze(self, alert, now, minutes=10):
        self.snoozed.append((now + dt.timedelta(minutes=minutes), alert))

    def _fixed(self, now, key, at, out, alert):
        """Fire once per key when now is within [at, at + window)."""
        when = dt.datetime.combine(now.date(), at)
        if when <= now < when + FIXED_WINDOW and key not in self.fired:
            self.fired.add(key)
            if alert is not None:
                out.append(alert)

    # ---- main --------------------------------------------------------------
    def due(self, now, meetings=(), focus=False, dnd=False):
        out = []
        today = now.date().isoformat()

        still = []
        for when, alert in self.snoozed:
            (out.append(alert) if now >= when else still.append((when, alert)))
        self.snoozed = still

        # Only your own reminders and meetings now: water, stretch, tea and lunch were removed.

        # custom reminders: they come through focus mode, not Do Not Disturb
        for i, r in enumerate(self.cfg["custom_reminders"] or []):
            try:
                at = parse_hhmm(r.get("time", ""))
            except ValueError:
                continue
            repeat = r.get("repeat", "daily")
            if repeat == "weekdays" and now.weekday() >= 5:
                continue
            if repeat == "once" and r.get("date") != today:
                continue
            key = f"custom-{i}-{today}-{at:%H%M}"
            self._fixed(now, key, at, out,
                        None if dnd else Alert(key, "custom", r.get("text") or "Reminder"))

        # meetings always come through
        lead = dt.timedelta(minutes=self.cfg["meeting_lead_min"] or 0)
        for m in meetings:
            start = m["start"]
            key = f"meeting-{m['id']}"
            if start - lead <= now < start + MEETING_GRACE and key not in self.fired:
                self.fired.add(key)
                mins = max(0, round((start - now).total_seconds() / 60))
                when = "starting now" if mins == 0 else f"in {mins} min"
                out.append(Alert(key, "meeting", f"{m['title']} at {fmt12(start)}, {when}",
                                 m.get("link")))

        if len(self.fired) > 500:      # forget old days
            self.fired = {k for k in self.fired if today in k or k.startswith("meeting-")}
        return out


def manual_meetings(entries, today):
    """Meetings typed into Settings -> the same shape the Outlook reader returns."""
    out = []
    for i, e in enumerate(entries or []):
        if e.get("date") != today.isoformat():
            continue
        try:
            at = parse_hhmm(e.get("time", ""))
        except ValueError:
            continue
        start = dt.datetime.combine(today, at)
        end = start + dt.timedelta(minutes=30)                 # older entries had no end
        try:
            e_at = parse_hhmm(e.get("end", ""))
            if e_at > at:
                end = dt.datetime.combine(today, e_at)
        except ValueError:
            pass
        out.append({"id": f"manual-{i}-{e['date']}-{at:%H%M}", "start": start, "end": end,
                    "title": e.get("title") or "Meeting", "link": e.get("link") or None})
    return out
