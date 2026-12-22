"""Pipeline watcher against a small fake GitLab API (no network needed)."""
import datetime as dt
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))

from bugsy import pipelines, secret  # noqa: E402

STATE = {"pipelines": [], "jobs": {}}
TOKEN = "glpat-test"
FINE = "glpat-fine-grained"         # like a fine-grained token with only CI/CD > Pipeline: Read


class FakeGitLab(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        tok = self.headers.get("PRIVATE-TOKEN")
        if tok not in (TOKEN, FINE):
            return self._send(401, {"message": "401 Unauthorized"})
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/api/v4/user":
            if tok == FINE:
                return self._send(403, {"message": "403 Forbidden"})
            return self._send(200, {"username": "alex", "name": "Alex"})
        if u.path == "/api/v4/projects":
            if tok == FINE:
                return self._send(403, {"message": "403 Forbidden"})
            return self._send(200, [{"path_with_namespace": "team/app"},
                                    {"path_with_namespace": "team/lib"}])
        if u.path == "/api/v4/projects/team%2Fapp/pipelines":
            rows = STATE["pipelines"]
            if "username" in q:
                rows = [r for r in rows if r["user"]["username"] == q["username"][0]]
            return self._send(200, sorted(rows, key=lambda r: -r["id"]))
        if u.path.startswith("/api/v4/projects/team%2Fapp/pipelines/") and u.path.endswith("/jobs"):
            pid = int(u.path.split("/")[-2])
            return self._send(200, STATE["jobs"].get(pid, []))
        return self._send(404, {"message": "404 Not found"})


def pipe(pid, ref, status, user="alex"):
    return {"id": pid, "ref": ref, "status": status, "web_url": f"https://gl/p/{pid}",
            "user": {"username": user}}


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), FakeGitLab)
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        STATE["pipelines"], STATE["jobs"] = [], {}

    def test_newest_per_branch_with_filter(self):
        STATE["pipelines"] = [pipe(1, "main", "failed"), pipe(2, "main", "success"),
                              pipe(3, "feature/x", "failed"), pipe(4, "release/1.0", "running")]
        api = pipelines.GitLab(self.url, TOKEN)
        runs = {r.ref: (r.id, r.status) for r in api.latest_runs("team/app", "main, release/*")}
        self.assertEqual(runs, {"main": (2, "success"), "release/1.0": (4, "running")})

    def test_find_and_check_projects(self):
        found, msg = pipelines.find_projects(self.url, TOKEN)
        self.assertEqual(found, ["team/app", "team/lib"])
        found, msg = pipelines.find_projects(self.url, FINE)
        self.assertEqual(found, [])
        self.assertIn("Paste a project link", msg)
        STATE["pipelines"] = [pipe(1, "main", "success")]
        self.assertEqual(pipelines.check_project(self.url, FINE, "team/app"), (True, "1 branch(es)"))
        ok, text = pipelines.check_project(self.url, TOKEN, "team/nope")
        self.assertFalse(ok)
        self.assertIn("not found", text)

    def test_bad_token_and_bad_project(self):
        ok, msg, _ = pipelines.test_connection(self.url, "wrong")
        self.assertFalse(ok)
        self.assertIn("not accepted", msg)
        ok, msg, _ = pipelines.test_connection(self.url, TOKEN, "team/other")
        self.assertFalse(ok)
        self.assertIn("not found", msg)
        ok, msg, user = pipelines.test_connection(self.url, TOKEN, "team/app")
        self.assertTrue(ok)
        self.assertIn("Alex", msg)
        self.assertEqual(user, "alex")

    def test_fine_grained_token_without_profile_access(self):
        STATE["pipelines"] = [pipe(1, "main", "success")]
        ok, msg, user = pipelines.test_connection(self.url, FINE, "team/app")
        self.assertTrue(ok)
        self.assertIn("1 branch", msg)
        self.assertIn("username", msg)
        self.assertEqual(user, "")
        ok, msg, _ = pipelines.test_connection(self.url, FINE)
        self.assertTrue(ok)
        self.assertIn("Add a project", msg)

    def _watcher(self, token, **cfg_extra):
        cfg = {"url": self.url, "token": token, "projects": [{"project": "team/app", "branches": "main"}],
               "only_mine": True, "notify_success": False, "interval": 3600}
        cfg.update(cfg_extra)
        w = pipelines.Watcher.__new__(pipelines.Watcher)
        w.cfg, w.tracker, w.runs, w.status = cfg, pipelines.Tracker(), [], ""
        w.events, w._lock = __import__("queue").Queue(), threading.Lock()
        return w

    def test_only_mine_with_typed_username(self):
        w = self._watcher(FINE, username="alex")
        STATE["pipelines"] = [pipe(1, "main", "success")]
        w.poll_once()
        STATE["pipelines"].append(pipe(2, "main", "failed", user="someone-else"))
        w.poll_once()
        self.assertTrue(w.events.empty())               # not mine
        STATE["pipelines"].append(pipe(3, "main", "failed"))
        w.poll_once()
        self.assertEqual(w.events.get_nowait().kind, "failed")

    def test_only_mine_without_username_still_watches(self):
        w = self._watcher(FINE)
        STATE["pipelines"] = [pipe(1, "main", "success")]
        w.poll_once()
        self.assertIn("username", w.status)
        STATE["pipelines"].append(pipe(2, "main", "failed", user="someone-else"))
        w.poll_once()
        self.assertEqual(w.events.get_nowait().kind, "failed")

    def test_failed_then_fixed_events(self):
        cfg = {"url": self.url, "token": TOKEN, "projects": [{"project": "team/app", "branches": "main"}],
               "only_mine": True, "notify_success": False, "interval": 3600}
        w = pipelines.Watcher.__new__(pipelines.Watcher)       # no background thread
        w.cfg, w.tracker, w.runs, w.status = cfg, pipelines.Tracker(), [], ""
        w.events, w._lock = __import__("queue").Queue(), threading.Lock()

        STATE["pipelines"] = [pipe(1, "main", "success")]
        w.poll_once()                                          # first look: no alarm
        self.assertTrue(w.events.empty())

        STATE["pipelines"].append(pipe(2, "main", "running"))
        w.poll_once()
        self.assertTrue(w.events.empty())

        STATE["pipelines"][-1] = pipe(2, "main", "failed")
        STATE["jobs"][2] = [{"name": "unit-tests", "web_url": "https://gl/j/99"}]
        w.poll_once()
        ev = w.events.get_nowait()
        self.assertEqual(ev.kind, "failed")
        self.assertIn("failed at unit-tests", ev.text)
        self.assertEqual(ev.link, "https://gl/j/99")

        w.poll_once()                                          # same state: no repeat
        self.assertTrue(w.events.empty())

        STATE["pipelines"].append(pipe(3, "main", "success"))
        w.poll_once()
        ev = w.events.get_nowait()
        self.assertEqual(ev.kind, "fixed")
        self.assertIn("green again", ev.text)

        STATE["pipelines"].append(pipe(4, "main", "failed", user="someone-else"))
        w.poll_once()                                          # only my pipelines
        self.assertTrue(w.events.empty())

    def test_token_round_trip(self):
        stored = secret.protect("glpat-abc")
        self.assertNotIn("glpat-abc", stored)
        self.assertEqual(secret.unprotect(stored), "glpat-abc")
        self.assertEqual(secret.unprotect(""), "")


if __name__ == "__main__":
    unittest.main()


class StartEventTests(unittest.TestCase):
    def run_of(self, pid, status, ref="main"):
        return pipelines.Run("team/app", ref, pid, status, f"https://gl/p/{pid}", "alex")

    def test_started_and_scheduled_are_announced_once(self):
        t = pipelines.Tracker()
        t.update([self.run_of(1, "success")], notify_start=True)          # first look: quiet
        ev = t.update([self.run_of(2, "pending")], notify_start=True)
        self.assertEqual([e.kind for e in ev], ["started"])
        self.assertIn("started by alex", ev[0].text)
        self.assertEqual(t.update([self.run_of(2, "running")], notify_start=True), [])   # same pipeline
        ev = t.update([self.run_of(2, "failed")], notify_start=True)
        self.assertEqual([e.kind for e in ev], ["failed"])
        ev = t.update([self.run_of(3, "scheduled")], notify_start=True)
        self.assertEqual([e.kind for e in ev], ["scheduled"])
        ev = t.update([self.run_of(3, "running")], notify_start=True)
        self.assertEqual([e.kind for e in ev], ["started"])

    def test_start_notices_can_be_turned_off(self):
        t = pipelines.Tracker()
        t.update([self.run_of(1, "success")])
        self.assertEqual(t.update([self.run_of(2, "running")], notify_start=False), [])


class ProjectHelperTests(unittest.TestCase):
    def test_normalize_links(self):
        n = pipelines.normalize_project
        self.assertEqual(n("https://gitlab.example.com/team/sub/app/-/pipelines?page=2"), "team/sub/app")
        self.assertEqual(n("https://git.example.org/team/app.git"), "team/app")
        self.assertEqual(n(" team/app/ "), "team/app")
        self.assertEqual(n("1234"), "1234")
        self.assertEqual(n(""), "")


class FirstSightTests(unittest.TestCase):
    """Adding a project (or a branch appearing) must not replay its old pipelines."""

    def run_(self, ref, pid, status, age_h):
        t = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=age_h)).isoformat()
        return pipelines.Run("team/app", ref, pid, status, "u", "me", updated=t)

    def test_old_runs_of_a_new_project_are_silent(self):
        tr = pipelines.Tracker()
        tr.update([], True, True)                                 # primed with nothing
        ev = tr.update([self.run_("master", 1, "failed", 900), self.run_("test", 2, "success", 2000)],
                       True, True)
        self.assertEqual(ev, [])

    def test_fresh_run_on_a_new_branch_is_reported(self):
        tr = pipelines.Tracker()
        tr.update([], True, True)
        ev = tr.update([self.run_("feature", 3, "failed", 0.1)], True, True)
        self.assertEqual([e.kind for e in ev], ["failed"])

    def test_known_branch_still_reports(self):
        tr = pipelines.Tracker()
        tr.update([self.run_("master", 1, "success", 900)], True, True)
        ev = tr.update([self.run_("master", 2, "failed", 900)], True, True)   # new id, even if dated
        self.assertEqual([e.kind for e in ev], ["failed"])
