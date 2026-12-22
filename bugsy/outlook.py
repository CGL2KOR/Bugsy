"""Today's meetings from the classic Outlook desktop app (needs: pip install pywin32).

Runs in a background thread so a slow Outlook never freezes the bugs.
New Outlook (the web-based app) has no COM interface; use manual meetings there.
"""
import datetime as dt
import logging
import re
import threading

LINK_RE = re.compile(
    r"https://teams\.microsoft\.com/l/meetup-join/[^\s<>\"']+"
    r"|https://[\w.-]*zoom\.us/j/[^\s<>\"']+"
    r"|https://meet\.google\.com/[a-z0-9-]+"
    r"|https://[\w.-]*webex\.com/[^\s<>\"']+",
    re.IGNORECASE,
)
CANCELLED = {5, 7}       # olMeetingCanceled, olMeetingReceivedAndCanceled
REFRESH_S = 300


def available():
    try:
        import win32com.client  # noqa: F401
        return True
    except Exception:
        return False


def _as_local(value):
    # pywin32 labels Outlook's local times as UTC; the wall-clock fields are what we want
    return dt.datetime(value.year, value.month, value.day, value.hour, value.minute)


def read_today(include_links=True):
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    try:
        outlook = win32com.client.Dispatch("Outlook.Application")
        items = outlook.GetNamespace("MAPI").GetDefaultFolder(9).Items   # 9 = calendar
        items.Sort("[Start]")
        items.IncludeRecurrences = True
        day0 = dt.datetime.combine(dt.date.today(), dt.time())
        day1 = day0 + dt.timedelta(days=1)
        try:
            items = items.Restrict(
                f"[Start] >= '{day0:%m/%d/%Y %I:%M %p}' AND [Start] < '{day1:%m/%d/%Y %I:%M %p}'")
        except Exception:
            logging.info("Outlook Restrict failed; scanning the calendar instead")

        found, scanned = [], 0
        item = items.GetFirst()
        while item is not None and scanned < 3000:
            scanned += 1
            try:
                start = _as_local(item.Start)
                if start >= day1:
                    break
                if start >= day0 and getattr(item, "MeetingStatus", 0) not in CANCELLED \
                        and not getattr(item, "AllDayEvent", False):
                    link = None
                    if include_links:
                        text = f"{item.Location or ''}\n{(item.Body or '')[:20000]}"
                        match = LINK_RE.search(text)
                        link = match.group(0) if match else None
                    found.append({"id": f"ol-{item.EntryID[-16:]}-{start:%Y%m%d%H%M}",
                                  "start": start, "title": item.Subject or "Meeting",
                                  "end": _as_local(item.End), "link": link,
                                  "busy": int(getattr(item, "BusyStatus", 2))})
            except Exception:
                pass
            item = items.GetNext()
        return found
    finally:
        pythoncom.CoUninitialize()


class OutlookWatcher:
    def __init__(self, include_links=True):
        self.include_links = include_links
        self.meetings = []
        self.status = "Not checked yet"
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread = threading.Thread(target=self._run, name="outlook", daemon=True)
        self._thread.start()

    def refresh_now(self):
        self._wake.set()

    def snapshot(self):
        with self._lock:
            return list(self.meetings), self.status

    def _run(self):
        while not self._stop.is_set():
            try:
                meetings = read_today(self.include_links)
                status = f"Found {len(meetings)} meeting(s) today in Outlook"
            except Exception as e:
                logging.info("Outlook read failed: %s", e)
                meetings, status = [], "Could not read Outlook (is the classic Outlook app installed?)"
            with self._lock:
                self.meetings, self.status = meetings, status
            self._wake.wait(REFRESH_S)
            self._wake.clear()

    def stop(self):
        self._stop.set()
        self._wake.set()
