"""The whole job life with a fake agent and fake sandbox, on real throwaway git repos."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

PROGRAM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROGRAM))

import cli  # noqa: E402
import dashboard  # noqa: E402
import fakes  # noqa: E402
import gitcmd  # noqa: E402
import settings  # noqa: E402

CHANGES = {"verdict": "CHANGES", "verified": [],
           "findings": [{"severity": "blocking", "location": "a:1", "problem": "p.", "fix": "f."}]}
ESCALATE = {"decision": "ESCALATE", "why": ["risk"], "for_human": "look at the schema", "commit_message": "x"}


class FactoryCase(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name).resolve()
        identity = {f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER")
                    for what, value in (("NAME", "t"), ("EMAIL", "t@example.invalid"))}
        patcher = mock.patch.dict(os.environ, {**identity, "GIT_CONFIG_GLOBAL": os.devnull})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.repo, self.home = root / "app", root / "factory"
        self.repo.mkdir()
        gitcmd.git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "README").write_text("app\n")
        gitcmd.git(self.repo, "add", "-A")
        gitcmd.git(self.repo, "commit", "-q", "-m", "start")
        (self.home / "projects").mkdir(parents=True)
        (self.home / "projects" / "app.md").write_text("# app\n")
        (self.home / "projects.json").write_text(json.dumps({"app": {"path": str(self.repo), "base_branch": "main"}}))
        self.queue("- [ ] [app] Add a thing")

    def queue(self, *lines):
        (self.home / "queue.md").write_text("# Queue\n\n" + "\n".join(lines) + "\n")
        self.leave_alone()

    def leave_alone(self):
        """As if the queue was last changed a while ago."""
        then = time.time() - 60
        os.utime(self.home / "queue.md", (then, then))

    def run_one(self, **script):
        self.agents = fakes.FakeAgents({role.replace("_", "-"): results for role, results in script.items()})
        runner = cli.build_runner(self.home, self.agents, fakes.FakeSandboxes())
        self.stages = []
        runner.store.on_save = lambda job: self.stages.append(job["stage"])
        self.assertTrue(runner.run_next())
        return runner.store.all()[-1]

    def file(self, job, name):
        return (self.home / "jobs" / job["id"] / name).read_text()


class JobLife(FactoryCase):
    def test_queue_line_to_ready_branch(self):
        job = self.run_one()
        self.assertEqual("001-add-a-thing", job["id"])
        self.assertEqual(["queued", "spec", "build", "review", "approval", "ready"],
                         list(dict.fromkeys(self.stages)))
        self.assertEqual({"type": "queue"}, job["source"])
        self.assertIn("- [x] [app] Add a thing → 001-add-a-thing", (self.home / "queue.md").read_text())
        for kind in ("security", "ux", "ui", "code"):
            self.assertTrue(self.file(job, f"round-1/review-{kind}.md").startswith("VERDICT: PASS\n"))
        self.assertTrue(self.file(job, "decision.md").startswith("APPROVE\n"))
        self.assertIn("factory-fake-001", gitcmd.text(self.repo, "show", "--stat", "factory/001-add-a-thing"))
        self.assertEqual("Fake change for 001-add-a-thing",
                         gitcmd.text(self.repo, "log", "-1", "--format=%s", "factory/001-add-a-thing"))

    def test_engineers_working_copy_is_untouched(self):
        (self.repo / "README").write_text("half-typed\n")
        head = gitcmd.text(self.repo, "rev-parse", "HEAD")
        self.run_one()
        self.assertEqual("half-typed\n", (self.repo / "README").read_text())
        self.assertEqual(head, gitcmd.text(self.repo, "rev-parse", "HEAD"))
        self.assertEqual("main", gitcmd.text(self.repo, "branch", "--show-current"))

    def test_sandboxes_per_step_and_the_staged_change(self):
        self.run_one()
        used = {role: sandbox.path for role, sandbox, _ in self.agents.calls}
        reviewers = {used[f"reviewer-{kind}"] for kind in ("security", "ux", "ui", "code")}
        self.assertEqual(1, len(reviewers))
        self.assertEqual(3, len(reviewers | {used["builder"], used["approver"]}))
        self.assertFalse(any(path.exists() for path in used.values()))

    def test_changes_goes_back_to_the_builder(self):
        job = self.run_one(reviewer_ux=[CHANGES])
        self.assertEqual(("ready", 2), (job["stage"], job["round"]))
        self.assertEqual("CHANGES", job["history"][0]["ux"])
        second_build = [inputs for role, _, inputs in self.agents.calls if role == "builder"][1]
        self.assertIn("VERDICT: CHANGES", second_build["reviews"]["ux"])

    def test_rounds_used_up(self):
        job = self.run_one(reviewer_code=[CHANGES, CHANGES])
        self.assertEqual(("needs-human", "review rounds used up"), (job["stage"], job["note"]))

    def test_escalation_publishes_nothing(self):
        job = self.run_one(approver=[ESCALATE])
        self.assertEqual(("needs-human", "look at the schema"), (job["stage"], job["note"]))
        self.assertEqual("", gitcmd.text(self.repo, "branch", "--list", "factory/*"))

    def test_a_failed_step_is_retried_once(self):
        self.assertEqual("ready", self.run_one(spec_writer=[RuntimeError("crash")])["stage"])

    def test_a_step_that_fails_twice_needs_a_human(self):
        job = self.run_one(reviewer_ui=[{"verdict": "MAYBE"}, {}])
        self.assertEqual("needs-human", job["stage"])
        self.assertIn("ui review failed twice", job["note"])
        self.assertEqual("PASS", job["reviews"]["code"])

    def test_an_existing_branch_is_never_overwritten(self):
        gitcmd.git(self.repo, "commit", "-q", "--allow-empty", "-m", "mine")
        gitcmd.git(self.repo, "branch", "factory/001-add-a-thing")
        gitcmd.git(self.repo, "reset", "-q", "--hard", "HEAD~1")
        before = gitcmd.text(self.repo, "rev-parse", "factory/001-add-a-thing")
        job = self.run_one()
        self.assertEqual("needs-human", job["stage"])
        self.assertIn("publishing failed twice", job["note"])
        self.assertIn("non-fast-forward", job["note"])
        self.assertEqual(before, gitcmd.text(self.repo, "rev-parse", "factory/001-add-a-thing"))


class Source(FactoryCase):
    def test_unusable_lines_are_left_and_reported(self):
        self.queue("- [ ] [nope] x", "- [ ] no tag", "- [ ] [app] parent", "  - [ ] child", "- [ ] [app] good")
        runner = cli.build_runner(self.home, fakes.FakeAgents(), fakes.FakeSandboxes())
        self.assertEqual(["child", "good"], [item.text for item in runner.source.usable()])
        self.assertEqual(2, len([why for _, _, why in runner.source.pending() if why]))

    def test_marking_keeps_the_rest_of_the_file(self):
        (self.home / "queue.md").write_bytes(b"note\r\n- [ ] [app] Add a thing\r\n- [x] old\r\n")
        self.leave_alone()
        self.run_one()
        self.assertEqual("note\r\n- [x] [app] Add a thing → 001-add-a-thing\r\n- [x] old\r\n".encode(),
                         (self.home / "queue.md").read_bytes())


class Settings(FactoryCase):
    def test_defaults_and_overrides(self):
        self.assertEqual(settings.Settings(), settings.load(self.home))
        (self.home / "config.json").write_text('{"max_rounds": 5}')
        self.assertEqual((5, 3, 8765), (lambda s: (s.max_rounds, s.jobs_at_once, s.dashboard_port))(
            settings.load(self.home)))

    def test_mistakes_are_refused(self):
        for bad in ('{"max_round": 1}', '{"max_rounds": 0}', '{"credential": "login"}', "[", "[]"):
            (self.home / "config.json").write_text(bad)
            with self.assertRaises(settings.SettingsError, msg=bad):
                settings.load(self.home)


class Dashboard(FactoryCase):
    def setUp(self):
        super().setUp()
        self.active = set()
        server = dashboard.serve(self.home, 0, lambda: set(self.active))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_address[1]

    def get(self, path, host=None, method="GET"):
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method)
        if host:
            request.add_header("Host", host)
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, response.headers, response.read().decode()
        except urllib.error.HTTPError as error:
            with error:
                return error.code, error.headers, error.read().decode()

    def state(self):
        return json.loads(self.get("/api/state")[2])

    def test_jobs_rounds_reasons_and_next_steps(self):
        self.run_one(reviewer_ux=[CHANGES])
        job, = self.state()["jobs"]
        self.assertEqual(("ready", 2), (job["stage"], job["round"]))
        self.assertEqual(["CHANGES", "PASS"], [verdicts["ux"] for verdicts in job["rounds"]])
        self.assertIn(f"git -C {self.repo} merge factory/001-add-a-thing", job["next_steps"])
        self.assertIn("round-2/review-ux.md", job["files"])

    def test_why_a_job_needs_a_human(self):
        self.run_one(approver=[ESCALATE])
        job, = self.state()["jobs"]
        self.assertEqual("look at the schema", job["note"])
        self.assertIn("decision", job["next_steps"])

    def test_queue_lines_not_started(self):
        self.queue("- [ ] [app] later", "- [ ] [nope] x")
        self.assertEqual(["waiting for a free slot", "unknown project 'nope'"],
                         [waiting["why"] for waiting in self.state()["waiting"]])

    def test_a_job_nobody_is_running_says_so(self):
        job = self.run_one()
        path = self.home / "jobs" / job["id"] / "job.json"
        path.write_text(json.dumps({**job, "stage": "build"}))
        self.assertTrue(self.state()["jobs"][0]["interrupted"])
        self.active = {job["id"]}
        self.assertFalse(self.state()["jobs"][0]["interrupted"])

    def test_agent_text_is_only_ever_plain_text(self):
        job = self.run_one(spec_writer=[{"report": "<script>alert(1)</script>"}])
        status, headers, body = self.get(f"/api/jobs/{job['id']}/files/spec.md")
        self.assertEqual((200, "text/plain; charset=utf-8", "nosniff"),
                         (status, headers["Content-Type"], headers["X-Content-Type-Options"]))
        self.assertIn("<script>", body)
        self.assertIn("script-src 'self';", self.get("/")[1]["Content-Security-Policy"])
        script = (PROGRAM / "dashboard" / "app.js").read_text()
        for unsafe in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
            self.assertNotIn(unsafe, script)

    def test_screenshots_are_listed_and_served(self):
        job = self.run_one()
        folder = self.home / "jobs" / job["id"] / "screenshots"
        folder.mkdir()
        (folder / "about-page.png").write_bytes(b"\x89PNG\r\n\x1a\nmade up")
        (folder / "Bad Name.png").write_bytes(b"x")
        self.assertEqual(["about-page.png"], self.state()["jobs"][0]["screenshots"])
        url = f"http://127.0.0.1:{self.port}/api/jobs/{job['id']}/screenshots/about-page.png"
        with urllib.request.urlopen(url) as response:
            self.assertEqual(("image/png", b"\x89PNG\r\n\x1a\nmade up"),
                             (response.headers["Content-Type"], response.read()))
        for name in ("missing.png", "../job.json", "Bad%20Name.png"):
            self.assertEqual(404, self.get(f"/api/jobs/{job['id']}/screenshots/{name}")[0], name)

    def test_only_the_page_and_job_documents_are_served(self):
        job = self.run_one()
        for path in (f"/api/jobs/{job['id']}/files/job.json", f"/api/jobs/{job['id']}/files/../../config.json",
                     "/api/jobs/../files/spec.md", "/projects.json", "/../cli.py"):
            self.assertEqual(404, self.get(path)[0], path)

    def test_only_this_machine_and_its_own_page(self):
        self.assertEqual(200, self.get("/", host=f"localhost:{self.port}")[0])
        self.assertEqual(403, self.get("/api/state", host=f"attacker.example:{self.port}")[0])
        self.assertEqual(403, self.get("/api/jobs/001-a/reject", method="POST")[0])
        self.assertEqual("127.0.0.1", dashboard.ADDRESS)


class Commands(FactoryCase):
    def setUp(self):
        super().setUp()
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        (self.home / "config.json").write_text(json.dumps({"dashboard_port": self.port}))

    def command(self, *args, python=sys.executable):
        return subprocess.run([python, str(PROGRAM), *args, "--home", str(self.home)],
                              capture_output=True, text=True, timeout=60)

    def test_start_status_stop(self):
        self.addCleanup(self.command, "stop")
        self.assertIn("not running", self.command("status").stdout)
        self.assertIn("started (pid", self.command("start", "--fake").stdout)
        self.assertIn("already running", self.command("start", "--fake").stdout)
        for _ in range(100):
            out = self.command("status").stdout
            if "  ready" in out:
                break
            time.sleep(0.1)
        self.assertIn("running (pid", out)
        self.assertIn("001-add-a-thing  ready", out)
        with urllib.request.urlopen(f"http://localhost:{self.port}/api/state") as response:
            self.assertEqual("ready", json.load(response)["jobs"][0]["stage"])
        self.assertEqual("stopped", self.command("stop").stdout.strip())
        self.assertIn("not running", self.command("status").stdout)

    def test_start_says_when_the_port_is_taken(self):
        with socket.socket() as other:
            other.bind(("127.0.0.1", self.port))
            other.listen()
            done = self.command("start", "--fake")
        self.assertEqual(1, done.returncode)
        self.assertIn("in use", done.stdout)

    @unittest.skipUnless(os.path.exists("/usr/bin/python3"), "no system Python")
    def test_old_python_is_refused(self):
        done = self.command("status", python="/usr/bin/python3")
        version = subprocess.run(["/usr/bin/python3", "-c", "import sys; print(sys.version_info >= (3, 11))"],
                                 capture_output=True, text=True).stdout.strip()
        if version == "True":
            self.skipTest("the system Python is new enough")
        self.assertEqual(1, done.returncode)
        self.assertIn("needs Python 3.11", done.stderr)


if __name__ == "__main__":
    unittest.main()
