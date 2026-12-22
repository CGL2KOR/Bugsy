"""CI pipeline watcher: tells you when a build fails, and when it is fixed.

Built around providers so more systems can plug in. Today: GitLab (gitlab.com
or a company server). GitHub, Bitbucket, Azure DevOps, Jenkins and IBM RTC are
listed in Settings as "coming soon".

Read-only: Bugsy only reads pipeline status, it never starts or changes builds,
so a token with the read_api scope is enough. Network calls follow the PC's
proxy settings and trust the Windows certificate store.
"""
import datetime as dt
import fnmatch
import json
import logging
import queue
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

FINISHED = {"success", "failed", "canceled", "skipped"}
RUNNING = {"created", "waiting_for_resource", "preparing", "pending", "running", "scheduled"}
ACTIVE = RUNNING - {"scheduled"}         # counts as "started"
FAST_POLL_S = 20                          # how often to check while something runs

PROVIDERS = [   # id, name, colour, ready
    ("gitlab", "GitLab", "#fc6d26", True),
    ("github", "GitHub", "#6e7681", False),
    ("bitbucket", "Bitbucket", "#2684ff", False),
    ("azure", "Azure DevOps", "#0078d4", False),
    ("jenkins", "Jenkins", "#d33833", False),
    ("rtc", "IBM RTC / EWM", "#0f62fe", False),
]


@dataclass
class Run:
    """The newest pipeline on one branch."""
    project: str
    ref: str
    id: int
    status: str
    url: str
    user: str = ""
    failed_job: str = ""
    failed_url: str = ""
    updated: str = ""          # ISO time GitLab last changed it


@dataclass
class Event:
    kind: str          # failed | fixed | success | started | scheduled
    run: Run

    @property
    def text(self):
        r = self.run
        name = r.project.split("/")[-1]
        if self.kind == "failed":
            where = f" at {r.failed_job}" if r.failed_job else ""
            return f"{name} \u00b7 {r.ref}: pipeline #{r.id} failed{where}."
        if self.kind == "fixed":
            return f"{name} \u00b7 {r.ref} is green again (pipeline #{r.id})."
        if self.kind == "started":
            by = f" by {r.user}" if r.user else ""
            return f"{name} \u00b7 {r.ref}: pipeline #{r.id} started{by}."
        if self.kind == "scheduled":
            return f"{name} \u00b7 {r.ref}: pipeline #{r.id} is scheduled."
        return f"{name} \u00b7 {r.ref}: pipeline #{r.id} passed."

    @property
    def link(self):
        return self.run.failed_url or self.run.url


class ApiError(Exception):
    def __init__(self, msg, code=None):
        super().__init__(msg)
        self.code = code


def _ssl_context():
    ctx = ssl.create_default_context()        # on Windows this loads the system certificate store
    try:
        import truststore                     # optional: full Windows trust, if installed
        ctx = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:
        pass
    return ctx


class GitLab:
    id = "gitlab"

    def __init__(self, url, token, timeout=20):
        self.url = (url or "https://gitlab.com").rstrip("/")
        self.token = token
        self.timeout = timeout
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler(),            # system / environment proxy settings
            urllib.request.HTTPSHandler(context=_ssl_context()))

    def _get(self, path, params=None):
        q = ("?" + urllib.parse.urlencode(params, doseq=True)) if params else ""
        req = urllib.request.Request(f"{self.url}/api/v4{path}{q}",
                                     headers={"PRIVATE-TOKEN": self.token, "User-Agent": "Bugsy"})
        try:
            with self.opener.open(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            msg = {401: "the token was not accepted", 403: "the token has no access",
                   404: "not found (check the project path)"}.get(e.code, f"HTTP {e.code}")
            raise ApiError(msg, e.code) from e
        except urllib.error.URLError as e:
            raise ApiError(f"cannot reach {self.url} ({e.reason})") from e

    @staticmethod
    def _pid(project):
        project = project.strip().strip("/")
        return project if project.isdigit() else urllib.parse.quote(project, safe="")

    def whoami(self):
        u = self._get("/user")
        return u.get("username", ""), u.get("name", "")

    def latest_runs(self, project, branch_filter="*", username=None):
        """Newest pipeline per branch matching the filter, e.g. 'main, release/*'."""
        params = {"per_page": 40, "order_by": "id", "sort": "desc"}
        if username:
            params["username"] = username
        rows = self._get(f"/projects/{self._pid(project)}/pipelines", params)
        patterns = [p.strip() for p in (branch_filter or "*").split(",") if p.strip()] or ["*"]
        newest = {}
        for row in rows:
            ref = row.get("ref", "")
            if ref in newest or not any(fnmatch.fnmatch(ref, p) for p in patterns):
                continue
            newest[ref] = Run(project, ref, int(row["id"]), row.get("status", ""),
                              row.get("web_url", ""),
                              (row.get("user") or {}).get("username", ""),
                              updated=row.get("updated_at") or row.get("created_at") or "")
        return list(newest.values())

    def my_projects(self, limit=100):
        """Projects you are a member of, most recently active first."""
        rows = self._get("/projects", {"membership": "true", "simple": "true", "archived": "false",
                                       "order_by": "last_activity_at", "per_page": limit})
        return [r.get("path_with_namespace", "") for r in rows if r.get("path_with_namespace")]

    def failed_job(self, project, pipeline_id):
        jobs = self._get(f"/projects/{self._pid(project)}/pipelines/{pipeline_id}/jobs",
                         {"scope[]": "failed", "per_page": 5})
        if jobs:
            return jobs[0].get("name", ""), jobs[0].get("web_url", "")
        return "", ""


def normalize_project(text):
    """Accept a pasted project link, 'group/sub/project' or a numeric ID."""
    t = (text or "").strip()
    if "://" in t:                                    # https://host/group/project/-/pipelines
        t = t.split("://", 1)[1]
        t = t.split("/", 1)[1] if "/" in t else ""
        t = t.split("/-/")[0].split("?")[0].split("#")[0]
    t = t.strip().strip("/")
    if t.endswith(".git"):
        t = t[:-4]
    return t


def check_project(url, token, project):
    """(ok, short text) for the projects list."""
    try:
        runs = GitLab(url, token).latest_runs(project)
    except ApiError as e:
        return False, str(e)
    return True, (f"{len(runs)} branch(es)" if runs else "no pipelines yet")


def find_projects(url, token):
    """(projects, message) for the 'Find my projects' button."""
    if not token:
        return [], "Enter your access token first."
    try:
        return GitLab(url, token).my_projects(), ""
    except ApiError as e:
        if e.code == 403:
            return [], ("Your token can't list projects. Paste a project link instead "
                        "(open the project in GitLab and copy the address).")
        return [], f"Could not list projects: {e}."


RECENT_S = 2 * 3600        # a branch seen for the first time is only reported if this fresh


def _age_seconds(iso):
    try:
        t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=dt.timezone.utc)
        return (dt.datetime.now(dt.timezone.utc) - t).total_seconds()
    except (ValueError, AttributeError):
        return None


class Tracker:
    """Turns successive snapshots into events. Pure logic, unit tested."""

    def __init__(self):
        self.last = {}         # (project, ref) -> (id, status)
        self.broken = set()    # (project, ref) whose last finished pipeline failed
        self.announced = set() # (project, pipeline id, "started" | "scheduled") already told
        self.primed = False

    def update(self, runs, notify_success=False, notify_start=False):
        events = []
        for run in runs:
            key = (run.project, run.ref)
            prev = self.last.get(key)
            self.last[key] = (run.id, run.status)
            if run.status not in FINISHED:
                kind = "scheduled" if run.status == "scheduled" else (
                    "started" if run.status in ACTIVE else None)
                tag = (run.project, run.id, kind)
                if kind and tag not in self.announced:
                    self.announced.add(tag)
                    if self.primed and notify_start and (prev is not None or (
                            (_age_seconds(run.updated) or 0) <= RECENT_S)):
                        events.append(Event(kind, run))
                continue
            if prev == (run.id, run.status):
                continue
            age = _age_seconds(run.updated)
            first_sight = prev is None and self.primed and (age is None or age > RECENT_S)
            if not self.primed or first_sight:    # first look at a branch: remember, do not alarm
                if run.status == "failed":
                    self.broken.add(key)
                continue
            if run.status == "failed":
                self.broken.add(key)
                events.append(Event("failed", run))
            elif run.status == "success":
                if key in self.broken:
                    self.broken.discard(key)
                    events.append(Event("fixed", run))
                elif notify_success:
                    events.append(Event("success", run))
        self.primed = True
        return events


class Watcher:
    """Polls in a background thread; the app reads `events` and `snapshot()`."""

    def __init__(self, cfg):
        """cfg: dict with url, token, projects [{project, branches}], only_mine, notify_success, interval."""
        self.cfg = cfg
        self.events = queue.Queue()
        self.runs = []
        self.status = "Starting\u2026"
        self.tracker = Tracker()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        threading.Thread(target=self._loop, name="pipelines", daemon=True).start()

    def snapshot(self):
        with self._lock:
            return list(self.runs), self.status

    def refresh_now(self):
        self._wake.set()

    def stop(self):
        self._stop.set()
        self._wake.set()

    def poll_once(self):
        cfg = self.cfg
        api = GitLab(cfg["url"], cfg["token"])
        username, errors = None, []
        if cfg.get("only_mine"):
            username = (cfg.get("username") or "").strip() or None
            if not username:
                try:
                    username = api.whoami()[0]
                except ApiError:
                    errors.append("enter your GitLab username to filter to your own pipelines "
                                  "(showing everyone's for now)")
        runs = []
        for p in cfg.get("projects", []):
            try:
                runs += api.latest_runs(p["project"], p.get("branches") or "*", username)
            except ApiError as e:
                errors.append(f"{p['project']}: {e}")
        for ev in self.tracker.update(runs, cfg.get("notify_success", False),
                                      cfg.get("notify_start", False)):
            if ev.kind == "failed":
                try:
                    ev.run.failed_job, ev.run.failed_url = api.failed_job(ev.run.project, ev.run.id)
                except ApiError:
                    pass
            self.events.put(ev)
        with self._lock:
            self.runs = runs
            self.status = ("; ".join(errors) if errors else
                           f"Watching {len(cfg.get('projects', []))} project(s), checked {time.strftime('%I:%M %p').lstrip('0')}")

    def _loop(self):
        while not self._stop.is_set():
            try:
                self.poll_once()
            except ApiError as e:
                with self._lock:
                    self.status = f"GitLab: {e}"
            except Exception as e:
                logging.exception("Pipeline check failed")
                with self._lock:
                    self.status = f"Pipeline check failed: {e}"
            wait = max(15, int(self.cfg.get("interval", 90)))
            with self._lock:
                if any(r.status in RUNNING for r in self.runs):
                    wait = min(wait, FAST_POLL_S)        # something is running: look sooner
            self._wake.wait(wait)
            self._wake.clear()


def test_connection(url, token, project=None):
    """For the Settings window: (ok, message, username or "").

    Works with fine-grained tokens that only have CI/CD > Pipeline: Read: reading
    your profile is optional, the real test is reading a project's pipelines.
    """
    if not token:
        return False, "Enter an access token first.", ""
    api = GitLab(url, token)
    username, name, note = "", "", ""
    try:
        username, name = api.whoami()
    except ApiError as e:
        if e.code == 401:
            return False, "Could not connect: the token was not accepted (expired or mistyped).", ""
        if e.code != 403:
            return False, f"Could not connect: {e}.", ""
        note = " (The token can't read your profile; that's fine, just type your GitLab username below.)"
    who = f"Connected as {name or username} ({username})." if username else "Token accepted."
    if not project:
        return True, who + " Add a project and test again to check pipeline access." + note, username
    try:
        runs = api.latest_runs(project)
        return True, f"{who} {project}: {len(runs)} branch(es) with pipelines.{note}", username
    except ApiError as e:
        return False, f"{who} But {project}: {e}.", username
