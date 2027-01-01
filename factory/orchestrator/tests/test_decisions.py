"""Review rounds and the engineer's decisions, with fake agents and sandboxes."""
import json
import unittest
import urllib.error
import urllib.request

from test_orchestrator import CHANGES, ESCALATE, FactoryCase

import cli
import dashboard
import fakes
import gitcmd
import jobs

BRANCH = "factory/001-add-a-thing"


class Decisions(FactoryCase):
    def setUp(self):
        super().setUp()
        self.agents = fakes.FakeAgents()
        self.runner = cli.build_runner(self.home, self.agents, fakes.FakeSandboxes())

    def script(self, **script):
        self.agents.script = {role.replace("_", "-"): results for role, results in script.items()}

    def run_next(self):
        self.agents.calls = []
        self.assertTrue(self.runner.run_next())
        return self.job()

    def job(self):
        return self.runner.store.load("001-add-a-thing")

    def roles(self):
        return [role for role, _, _ in self.agents.calls]

    def decide(self, action, note=""):
        self.runner.decide("001-add-a-thing", action, note)

    def rounds_used_up(self):
        self.script(reviewer_code=[CHANGES, CHANGES])
        job = self.run_next()
        self.assertEqual(("needs-human", "rounds"), (job["stage"], job["reason"]), job["note"])

    def test_approve_publishes_without_more_agents(self):
        self.rounds_used_up()
        self.decide("approve")
        self.assertEqual("queued", self.job()["stage"])
        job = self.run_next()
        self.assertEqual(("ready", "APPROVE (human)"), (job["stage"], job["decision"]), job["note"])
        self.assertEqual([], self.roles())
        self.assertIn("factory-fake", gitcmd.text(self.repo, "show", "--stat", BRANCH))

    def test_an_escalation_is_approved_with_the_approvers_message(self):
        self.script(approver=[ESCALATE])
        self.assertEqual("escalated", self.run_next()["reason"])
        self.decide("approve")
        self.run_next()
        self.assertEqual("x", gitcmd.text(self.repo, "log", "-1", "--format=%s", BRANCH))

    def test_request_changes_starts_more_rounds(self):
        self.rounds_used_up()
        with self.assertRaises(jobs.Refused):
            self.decide("request-changes", "  ")
        self.decide("request-changes", "Use a table")
        job = self.run_next()
        self.assertEqual(("ready", 3, 4), (job["stage"], job["round"], job["round_limit"]), job["note"])
        self.assertEqual(2, len(job["history"]))
        self.assertIn("Use a table", self.file(job, "rework.md"))
        builder = self.agents.calls[0][2]
        self.assertIn("VERDICT: CHANGES", builder["reviews"]["code"])
        self.assertIn("## Round 1", self.file(job, "build.md"))
        self.assertIn("## Round 3", self.file(job, "build.md"))

    def test_changes_to_a_ready_job_are_a_new_commit_on_top(self):
        first = self.run_next()["commit"]
        self.decide("request-changes", "More")
        job = self.run_next()
        self.assertEqual("ready", job["stage"], job["note"])
        self.assertEqual(first, gitcmd.text(self.repo, "rev-parse", f"{BRANCH}^"))
        self.assertIn("round 2", gitcmd.text(self.repo, "show", f"{BRANCH}:factory-fake-001-add-a-thing.txt"))

    def test_a_failed_build_keeps_its_half_finished_work_for_the_retry(self):
        self.script(builder=[RuntimeError("one"), RuntimeError("two")])
        job = self.run_next()
        self.assertEqual("failed", job["reason"])
        self.assertIn("factory-fake", self.file(job, "change.patch"))
        self.decide("retry", "Mind the gap")
        seen = []
        self.script(builder=[lambda: seen.append(self.agents.calls[-1][2]["job"]["round"])])
        job = self.run_next()
        self.assertEqual("ready", job["stage"], job["note"])
        self.assertEqual("builder", self.roles()[0])  # the spec is not written again
        self.assertEqual([1], seen)

    def test_retry_runs_only_the_reviews_that_are_missing(self):
        self.script(reviewer_ui=[RuntimeError("one"), RuntimeError("two")])
        self.run_next()
        self.decide("retry")
        self.assertEqual("ready", self.run_next()["stage"])
        self.assertEqual(["reviewer-ui", "approver"], self.roles())

    def test_retry_after_publishing_failed(self):
        gitcmd.git(self.repo, "branch", "factory")  # a branch in the way of factory/...
        job = self.run_next()
        self.assertEqual("publishing", job["reason"], job["note"])
        gitcmd.git(self.repo, "branch", "-D", "factory")
        self.decide("retry")
        self.assertEqual("ready", self.run_next()["stage"])
        self.assertEqual([], self.roles())

    def test_answered_jobs_go_before_new_lines(self):
        self.rounds_used_up()
        self.queue("- [ ] [app] Another")
        self.decide("approve")
        self.run_next()
        self.assertEqual("ready", self.job()["stage"])
        self.assertIn("- [ ] [app] Another", (self.home / "queue.md").read_text())

    def test_reject(self):
        self.rounds_used_up()
        self.decide("approve")
        self.decide("reject")  # while it waits for a slot
        self.assertEqual("rejected", self.job()["stage"])
        self.assertFalse(self.runner.run_next())
        for action in ("reject", "approve", "retry", "stop", "request-changes"):
            with self.assertRaises(jobs.Refused):
                self.decide(action, "x")

    def test_stop_a_running_job(self):
        self.script(builder=[lambda: self.decide("stop")])
        job = self.run_next()
        self.assertEqual(("needs-human", "stopped", "stopped by you"), (job["stage"], job["reason"], job["note"]))
        self.assertEqual(["spec-writer", "builder"], self.roles())
        self.assertIn("factory-fake", self.file(job, "change.patch"))
        self.assertFalse(self.agents.calls[-1][1].path.exists())
        self.decide("retry")
        self.assertEqual("ready", self.run_next()["stage"])

    def test_reject_a_running_job(self):
        self.script(approver=[lambda: self.decide("reject")])
        job = self.run_next()
        self.assertEqual("rejected", job["stage"])
        self.assertEqual("", gitcmd.text(self.repo, "branch", "--list", "factory/*"))

    def test_the_choices_for_each_reason(self):
        expected = {"escalated": {"approve", "request-changes", "reject"},
                    "rounds": {"approve", "request-changes", "reject"},
                    "ci-failing": {"approve", "request-changes", "reject"},
                    "not-this-change": {"approve", "request-changes", "reject"},
                    "agent-files": {"approve", "request-changes", "reject"},
                    "failed": {"retry", "reject"}, "publishing": {"retry", "reject"},
                    "spending-cap": {"retry", "reject"}, "stopped": {"retry", "reject"},
                    "ci-config": {"request-changes", "reject"}}
        for reason, offered in expected.items():
            self.assertEqual(offered, set(jobs.choices({"stage": "needs-human", "reason": reason}, False)), reason)
        self.assertEqual(("request-changes", "reject"), jobs.choices({"stage": "ready"}, False))
        self.assertEqual(("stop", "reject"), jobs.choices({"stage": "build"}, True))
        for stage in ("merged", "closed", "rejected"):
            self.assertEqual((), jobs.choices({"stage": stage}, False))

    def test_the_dashboard_takes_decisions_only_from_its_own_page(self):
        self.rounds_used_up()
        server = dashboard.serve(self.home, 0, self.runner.running, self.runner.decide, self.runner.pause)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        here = f"127.0.0.1:{server.server_address[1]}"

        def post(action, body=b"{}", origin=f"http://{here}", kind="application/json"):
            request = urllib.request.Request(f"http://{here}/api/jobs/001-add-a-thing/{action}", data=body,
                                             headers={"Origin": origin, "Content-Type": kind})
            try:
                with urllib.request.urlopen(request) as response:
                    return response.status
            except urllib.error.HTTPError as error:
                with error:
                    return error.code

        with urllib.request.urlopen(f"http://{here}/api/state") as response:
            self.assertEqual(["approve", "request-changes", "reject"], json.load(response)["jobs"][0]["actions"])
        self.assertEqual(403, post("approve", origin="http://attacker.example"))
        self.assertEqual(403, post("approve", kind="text/plain"))
        self.assertEqual(409, post("retry"))
        self.assertEqual(409, post("request-changes"))
        self.assertEqual(400, post("request-changes", b"[1]"))
        self.assertEqual("needs-human", self.job()["stage"])
        self.assertEqual(200, post("request-changes", b'{"note": "again"}'))
        with urllib.request.urlopen(f"http://{here}/api/state") as response:
            job = json.load(response)["jobs"][0]
        self.assertEqual(("queued", False), (job["stage"], job["interrupted"]))


if __name__ == "__main__":
    unittest.main()
