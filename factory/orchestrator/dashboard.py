"""The dashboard: served by the orchestrator, to this machine only. It changes no files itself: the
engineer's decisions, and the pause switch, are sent to job running.

Job documents are written by agents, so they are only ever served as plain text, and the page puts
everything on screen as text.
"""
import json
import os
import re
import shlex
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import approvals as approving
import guards
import jobs
import limits
import settings
import source
import templates
import tracks

ADDRESS = "127.0.0.1"
PAGE = Path(__file__).parent / "dashboard"
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}
DOCUMENT = re.compile(r"spec\.md|build\.md|decision\.md|rework\.md|base-red\.md|ci-failure\.md|"
                      r"round-\d+/review-(security|ux|ui|code)\.md")
DOCUMENT_URL = re.compile(r"/api/jobs/(\d+-[a-z0-9-]+)/files/(.+)")
SCREENSHOT_URL = re.compile(r"/api/jobs/(\d+-[a-z0-9-]+)/screenshots/([^/]+)")
LOG_URL = re.compile(r"/api/templates/([A-Za-z0-9_][A-Za-z0-9_.-]*)/log")
DECISION_URL = re.compile(r"/api/jobs/(\d+-[a-z0-9-]+)/(approve|request-changes|retry|reject|stop|mark-merged)")
PAUSE_URL = re.compile(r"/api/(pause|resume)")
PROJECT_URL = re.compile(r"/api/projects/([A-Za-z0-9_][A-Za-z0-9_.-]*)")
APPROVE_URL = re.compile(PROJECT_URL.pattern + "/approve")
LAPSED = {"new": "not approved yet", "declaration": "its declaration changed: new jobs wait",
          "ci": "its CI workflows changed: jobs stop before pushing"}
LARGEST_DOCUMENT = 500_000
LARGEST_REQUEST = 20_000
WORKING = ("queued", "spec", "build", "review", "approval")
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; "
                               "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
}


def port_is_free(port):
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((ADDRESS, port))
        except OSError:
            return False
    return True


def url(port):
    return f"http://localhost:{port}"


def _projects(approvals, running):
    """The projects that want the engineer, or are having their commands verified."""
    found = []
    for name in approvals.projects():
        lapsed, record = approvals.lapsed(name), approvals.record(name)
        verified = record and record["verified"]
        if lapsed:
            status, note = "approval", LAPSED[lapsed]
        elif f"verify-{name}" in running:
            status, note = "verifying", "its commands are being verified"
        elif not verified:
            status, note = "verifying", "its commands are waiting to be verified"
        elif not verified["ok"]:
            status, note = "unverified", f"its commands could not be verified: {verified['report']}"
        else:
            continue
        found.append({"project": name, "status": status, "note": note, "held": approvals.holds(name)})
    return found


def state(home, active, approvals=None):
    """Everything the page shows. `active` returns the ids of the jobs being run right now."""
    before = active()
    store = jobs.JobStore(home)
    found, problem = store.all(), None
    running = before | active()  # a job that started or finished while reading is not "interrupted"
    try:
        registry = source.projects(home)
        queue = source.QueueSource(home)
        waiting, settled = queue.pending(jobs.unfinished(found), tracks.states(found)), queue.settled()
    except (OSError, ValueError, KeyError, TypeError) as error:
        registry, waiting, settled, problem = {}, [], True, f"Can't read the queue or projects.json: {error}"
    built = {name: one for name, one in templates.states(home).items()
             if name in registry and one.get("status") in ("building", "failed")}
    paused = jobs.paused(home)
    setups = []
    if approvals:
        try:
            setups = _projects(approvals, running)
        except (OSError, ValueError, KeyError, TypeError) as error:
            problem = problem or f"Can't read the project approvals: {error}"
    held = {one["project"] for one in setups if one["held"]}
    limit, near = None, None
    try:
        limited = limits.Limits(home, settings.load(home))
        found_limit, near = limited.waiting(), limited.warning()
        limit = found_limit and {"why": found_limit[0], "until": found_limit[1]}
    except (settings.SettingsError, OSError) as error:
        problem = problem or str(error)
    return {"jobs": [_job(store.folder(job["id"]), job, registry, running) for job in found],
            "projects": setups,
            "waiting": [{"line": line, "why": why or ("its project needs your approval" if project in held else
                                                      _wait(built.get(project), paused, settled, limit, near))}
                        for line, project, why in waiting],
            "paused": paused, "limit": limit, "limit_near": None if limit else near,
            "red_bases": [{"project": name, "checks": one["checks"]}
                          for name, one in jobs.red_bases(home).items() if name in registry],
            "templates": [{"project": name, "status": one["status"], "note": one.get("note", "")}
                          for name, one in built.items()],
            "problem": problem}


def _wait(template, paused, settled, limit, near):
    if paused:
        return "new queue lines are paused"
    if limit:
        return "waiting for a limit to reset"
    if near:
        return "a usage limit is near: starts once it resets"
    if not template:
        if not settled:
            return f"starts once the queue has been unchanged for {source.QUIET_SECONDS} seconds"
        return "waiting for a free slot"
    if template["status"] == "building":
        return "its project's template is being built"
    return "project held: its template could not be built"


def _job(folder, job, registry, running):
    stage, rounds = job.get("stage"), [*job.get("history", [])]
    if job.get("round", 0) > len(rounds):
        rounds.append(job.get("reviews", {}))
    interrupted = stage in WORKING and job["id"] not in running and not job.get("answered")
    note = job.get("note", "")
    if interrupted:
        note = "Stopped partway. It carries on when the orchestrator runs again."
    names = ["spec.md", "build.md"] + [f"round-{n}/review-{kind}.md" for n in range(1, job.get("round", 0) + 1)
                                       for kind in ("security", "ux", "ui", "code")] \
        + ["decision.md", "rework.md", "base-red.md", "ci-failure.md"]
    return {**{key: job.get(key) for key in ("id", "project", "title", "round", "round_limit", "decision",
                                              "branch", "track", "updated", "pr_url")},
            "stage": stage, "note": note, "base_red": job.get("base_red") or [],
            "conflict": bool(job.get("conflict")) and stage not in jobs.FINAL, "interrupted": interrupted, "rounds": rounds,
            "files": [name for name in names if (folder / name).is_file()],
            "screenshots": sorted(path.name for path in (folder / "screenshots").glob("*.png")
                                  if guards.SCREENSHOT_NAME.fullmatch(path.name)),
            "actions": list(jobs.choices(job, job["id"] in running)),
            "next_steps": _next_steps(job, registry)}


def _next_steps(job, registry):
    if job.get("stage") == "needs-human":
        return "Read the reason, the reviews and the decision, then choose below."
    if job.get("stage") == "ready" and job.get("pr_url"):
        return "Merge the pull request on GitHub. The job ends by itself when it is merged or closed."
    path = (registry.get(job.get("project")) or {}).get("path")
    if job.get("stage") == "ready" and path and job.get("branch"):
        return (f"The change is committed to {job['branch']}. Nothing was merged. To merge it:\n"
                f"git -C {shlex.quote(path)} merge {shlex.quote(job['branch'])}\n"
                f"The merge is noticed by itself. After a squash merge, choose Mark merged.")
    return None


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        # Refuse other host names, so that a web page elsewhere can't read this through DNS tricks.
        port = self.server.server_address[1]
        if self.headers.get("Host") not in (f"localhost:{port}", f"{ADDRESS}:{port}"):
            return self._send(403, "local requests only")
        path = self.path.split("?")[0]
        document, build = DOCUMENT_URL.fullmatch(path), LOG_URL.fullmatch(path)
        if path in ASSETS:
            name, kind = ASSETS[path]
            self._send(200, (PAGE / name).read_bytes(), kind)
        elif path == "/api/state":
            found = state(self.server.home, self.server.active, self.server.approvals)
            self._send(200, json.dumps(found), "application/json")
        elif self.server.approvals and (project := PROJECT_URL.fullmatch(path)):
            if project[1] not in self.server.approvals.projects():
                return self._send(404, "no such project")
            notes = self.server.home / "projects" / f"{project[1]}.md"
            proposal = self.server.approvals.proposal(project[1])
            proposal["project_md"] = notes.read_text(encoding="utf-8", errors="replace") if notes.is_file() else ""
            self._send(200, json.dumps(proposal), "application/json")
        elif document and DOCUMENT.fullmatch(document[2]):
            try:
                with open(self.server.home / "jobs" / document[1] / document[2], "rb") as file:
                    self._send(200, file.read(LARGEST_DOCUMENT))
            except OSError:
                self._send(404, "no such file")
        elif (shot := SCREENSHOT_URL.fullmatch(path)) and guards.SCREENSHOT_NAME.fullmatch(shot[2]):
            try:
                with open(self.server.home / "jobs" / shot[1] / "screenshots" / shot[2], "rb") as file:
                    self._send(200, file.read(guards.LARGEST_SCREENSHOT), "image/png")
            except OSError:
                self._send(404, "no such file")
        elif build:
            try:
                with open(self.server.home / "templates" / f"{build[1]}.log", "rb") as file:
                    file.seek(max(0, file.seek(0, os.SEEK_END) - LARGEST_DOCUMENT))  # the end is what matters
                    self._send(200, file.read(LARGEST_DOCUMENT))
            except OSError:
                self._send(404, "no such file")
        else:
            self._send(404, "not found")

    def do_POST(self):
        # Only this page may decide. Another site's page can't send this origin, nor JSON without asking first.
        port = self.server.server_address[1]
        host = self.headers.get("Host")
        if host not in (f"localhost:{port}", f"{ADDRESS}:{port}") or self.headers.get("Origin") != f"http://{host}" \
                or self.headers.get("Content-Type") != "application/json":
            return self._send(403, "only the dashboard's own page may do this")
        decision, pause = DECISION_URL.fullmatch(self.path), PAUSE_URL.fullmatch(self.path)
        approval = APPROVE_URL.fullmatch(self.path)
        if not (decision and self.server.decide) and not (pause and self.server.pause) \
                and not (approval and self.server.approve):
            return self._send(404, "not found")
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 <= length <= LARGEST_REQUEST:
                return self._send(413, "the note is too long")
            body = json.loads(self.rfile.read(length) or b"{}")
            note, digest = body.get("note", ""), body.get("digest", "")
            if not isinstance(note, str) or not isinstance(digest, str):
                raise ValueError("the note must be text")
        except (ValueError, AttributeError):
            return self._send(400, "bad request")
        try:
            if pause:
                self.server.pause(pause[1] == "pause")
            elif approval:
                self.server.approve(approval[1], digest)
            else:
                self.server.decide(decision[1], decision[2], note)
        except jobs.Refused as why:
            return self._send(409, str(why))
        except OSError as error:
            return self._send(500, f"could not save that: {error}")
        self._send(200, "done")

    def _send(self, status, body, kind="text/plain"):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(status)
        for name, value in HEADERS.items():
            self.send_header(name, value)
        self.send_header("Content-Type", kind if kind.startswith("image/") else f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass  # the page asks every two seconds


def serve(home, port, active, decide=None, pause=None, approvals=None, approve=None):
    """Start serving in the background and return the server."""
    server = ThreadingHTTPServer((ADDRESS, port), Handler)
    server.home, server.active, server.decide, server.pause = home, active, decide, pause
    server.approvals, server.approve = approvals, approve
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
