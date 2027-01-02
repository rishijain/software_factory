"""CI watching and rework, with a fake GitHub and real throwaway git repos."""
import json
import unittest
from unittest import mock

from test_publishing import BRANCH, JOB, GitHubCase

import ci
import dashboard
import github
import gitcmd
import jobs

LINK = "https://github.com/me/app/actions/runs/1/job/2"


def check(name, bucket, link=LINK):
    return {"name": name, "bucket": bucket, "link": link}


class Watched(GitHubCase):
    def setUp(self):
        super().setUp()
        self.runner.ci_grace_seconds = self.runner.base_seconds = 0
        self.base = gitcmd.text(self.remote, "rev-parse", "main")
        self.hub.logs = {LINK: "1 test failed"}

    def ready(self, **script):
        if script:
            self.runner_with(self.hub, **script)
            self.runner.ci_grace_seconds = self.runner.base_seconds = 0
        job = self.run_next()
        self.assertEqual("ready", job["stage"], job["note"])
        return job

    def results(self, *checks, commit=None):
        self.hub.results[commit or self.job()["commit"]] = list(checks)

    def watch(self):
        self.runner.watch()
        return self.job()

    def builds(self):
        return [inputs for role, _, inputs in self.agents.calls if role == "builder"]

    def change_something(self, text="fixed"):
        """A builder step that does change the code."""
        def write():
            sandbox = self.agents.calls[-1][1]
            (sandbox.path / "fix.txt").write_text(f"{text}\n")
            gitcmd.git(sandbox.path, "add", "-A")
            return None
        return write


class Fixing(Watched):
    def test_passing_ci_is_recorded(self):
        self.ready()
        self.results(check("test", "pending"))
        self.assertIn("CI is running", self.watch()["note"])
        self.results(check("test", "pass"))
        job = self.watch()
        self.assertEqual(("ready", "passed"), (job["stage"], job["ci"]["state"]))
        updated = job["updated"]
        self.assertEqual(updated, self.watch()["updated"])

    def test_no_checks_listed_yet_is_not_no_ci(self):
        self.ready()
        self.runner.ci_grace_seconds = 3600
        self.assertEqual("pending", self.watch()["ci"]["state"])
        self.runner.ci_grace_seconds = 0
        self.assertEqual("none", self.watch()["ci"]["state"])

    def test_a_failure_goes_back_to_the_builder_and_is_pushed_on_top(self):
        first = self.ready(builder=[as_usual, self.change_something()])["commit"]
        self.results(check("test", "fail"), check("lint", "pending"))
        self.assertEqual("ready", self.watch()["stage"])  # every failure has to be in
        self.results(check("test", "fail"), check("lint", "pass"))
        job = self.watch()
        self.assertEqual(("queued", 1, True), (job["stage"], job["ci_fixes"], job["fixing"]), job["note"])
        report = self.file(job, "ci-failure.md")
        self.assertIn("## test", report)
        self.assertIn("1 test failed", report)
        job = self.run_next()
        self.assertEqual("ready", job["stage"], job["note"])
        self.assertEqual(first, self.pushed(f"{BRANCH}^"))
        self.assertEqual(job["commit"], self.pushed())

    def test_passing_ci_starts_the_count_of_fixes_again(self):
        self.ready(builder=[as_usual, self.change_something()])
        self.results(check("test", "fail"))
        self.assertEqual(1, self.watch()["ci_fixes"])
        self.run_next()
        self.results(check("test", "pass"))
        self.assertEqual(0, self.watch()["ci_fixes"])

    def test_at_most_max_ci_fixes_and_request_changes_starts_over(self):
        self.ready(builder=[as_usual] + [self.change_something(n) for n in "abc"])
        for fix in (1, 2):
            self.results(check("test", "fail"))
            self.assertEqual(fix, self.watch()["ci_fixes"])
            self.run_next()
        self.results(check("test", "fail"))
        job = self.watch()
        self.assertEqual(("needs-human", "ci-failing"), (job["stage"], job["reason"]), job["note"])
        self.assertIn("after 2 automatic fixes", job["note"])
        self.runner.decide(JOB, "request-changes", "Try this")
        self.assertEqual(0, self.job()["ci_fixes"])
        self.assertFalse((self.home / "jobs" / JOB / "ci-failure.md").exists())

    def test_not_this_changes_fault(self):
        first = self.ready()["commit"]
        self.results(check("test", "fail"))
        self.watch()
        self.agents.script["builder"] = [{"report": "r", "not_this_change": "a new advisory"}]
        job = self.run_next()
        self.assertEqual(("needs-human", "not-this-change"), (job["stage"], job["reason"]), job["note"])
        self.assertIn("a new advisory", job["note"])
        self.assertEqual(first, self.pushed())
        # Approving publishes nothing new, and that failure is not fixed again.
        self.runner.decide(JOB, "approve")
        job = self.run_next()
        self.assertEqual(("ready", first), (job["stage"], job["commit"]), job["note"])
        job = self.watch()
        self.assertEqual(("ready", "accepted"), (job["stage"], job["ci"]["state"]))
        self.assertEqual(first, self.pushed())

    def test_a_fix_that_changes_nothing_needs_a_human(self):
        self.ready()
        self.results(check("test", "fail"))
        self.watch()
        job = self.run_next()  # the fake builder writes the same file for the same round only
        self.assertEqual("ready", job["stage"], job["note"])
        self.results(check("test", "fail"))
        self.watch()
        same = (self.home / "jobs" / JOB / "change.patch").read_bytes()

        def undo():
            sandbox = self.agents.calls[-1][1]
            gitcmd.git(sandbox.path, "reset", "-q", "--hard", job["base_commit"])
            gitcmd.git(sandbox.path, "apply", "--index", stdin=same)

        self.agents.script["builder"] = [undo]
        job = self.run_next()
        self.assertEqual(("needs-human", "ci-failing"), (job["stage"], job["reason"]), job["note"])
        self.assertIn("changed nothing", job["note"])

    def test_no_log_to_read_needs_a_human(self):
        self.ready()
        self.results(check("deploy-preview", "fail", "https://ci.example/1"))
        job = self.watch()
        self.assertEqual(("needs-human", "ci-failing"), (job["stage"], job["reason"]))
        self.assertIn("deploy-preview", job["note"])

    def test_a_log_that_cannot_be_read_just_now_is_tried_again(self):
        self.ready()
        self.results(check("test", "fail"))
        self.hub.logs[LINK] = github.GitHubError("502")
        self.assertEqual("ready", self.watch()["stage"])
        self.hub.logs[LINK] = "boom"
        self.assertEqual("queued", self.watch()["stage"])

    def test_request_changes_ignores_the_running_result(self):
        self.ready()
        self.results(check("test", "pending"))
        self.watch()
        self.runner.decide(JOB, "request-changes", "More")
        self.results(check("test", "fail"))
        self.assertEqual("queued", self.watch()["stage"])
        self.assertEqual(0, self.job()["ci_fixes"])


class RedBase(Watched):
    def setUp(self):
        super().setUp()
        self.results(check("scan", "fail"), check("test", "pass"), commit=self.base)

    def test_red_checks_are_named_and_given_to_the_agents(self):
        job = self.ready()
        self.assertEqual(["scan"], job["base_red"])
        self.assertIn("## Already failing on the base branch\n- `scan`", self.pull()["body"])
        self.assertIn("- scan", self.file(job, "base-red.md"))
        self.assertEqual(["scan"], self.builds()[0]["job"]["base_red"])
        self.assertEqual({"app": {"commit": self.base, "checks": ["scan"]}}, jobs.red_bases(self.home))
        state = dashboard.state(self.home, set)
        self.assertEqual([{"project": "app", "checks": ["scan"]}], state["red_bases"])
        self.assertEqual(["scan"], state["jobs"][0]["base_red"])

    def test_only_what_the_change_broke_is_fixed(self):
        self.ready()
        self.results(check("scan", "fail"), check("test", "pass"))
        job = self.watch()
        self.assertEqual(("ready", "passed"), (job["stage"], job["ci"]["state"]), job["note"])
        self.assertIn("already failing on the base: scan", job["note"])
        self.results(check("scan", "fail"), check("only-on-prs", "fail"))  # no base result: to be fixed
        job = self.watch()
        self.assertEqual("queued", job["stage"], job["note"])
        self.assertNotIn("## scan", self.file(job, "ci-failure.md"))
        self.assertIn("## only-on-prs", self.file(job, "ci-failure.md"))

    def test_a_running_base_is_waited_for(self):
        self.results(check("scan", "pending"), commit=self.base)
        self.ready()
        self.results(check("scan", "fail"))
        job = self.watch()
        self.assertEqual(("ready", "waiting-base"), (job["stage"], job["ci"]["state"]), job["note"])
        self.results(check("scan", "fail"), commit=self.base)
        job = self.watch()
        self.assertEqual(("ready", "passed"), (job["stage"], job["ci"]["state"]), job["note"])
        # found after the pull request was written, so it is added to it, once
        self.watch()
        self.assertEqual(1, len(self.pull()["comments"]))
        self.assertIn("`scan`", self.pull()["comments"][0][0])

    def test_a_green_base_unmarks_the_project(self):
        self.ready()
        self.watch()
        self.assertIn("app", jobs.red_bases(self.home))
        self.results(check("scan", "pass"), commit=self.base)
        self.watch()
        self.assertEqual({}, jobs.red_bases(self.home))


class Merged(Watched):
    def test_merging_stops_a_waiting_rework(self):
        self.ready()
        self.results(check("test", "fail"))
        self.watch()
        self.pull()["state"] = "merged"
        self.assertEqual("merged", self.watch()["stage"])
        self.assertFalse(self.runner.run_next())

    def test_merging_stops_a_running_rework(self):
        first = self.ready()["commit"]
        self.results(check("test", "fail"))
        self.watch()

        def merge_meanwhile():
            self.pull()["state"] = "merged"
            self.runner.watch()

        self.agents.script["builder"] = [merge_meanwhile]
        self.agents.calls = []
        job = self.run_next()
        self.assertEqual("merged", job["stage"], job["note"])
        self.assertEqual(first, self.pushed())
        self.assertEqual(["builder"], [role for role, _, _ in self.agents.calls])


class Conflict(Watched):
    def move_base(self, name, text):
        gitcmd.git(self.repo, "pull", "-q", str(self.remote), "main")
        (self.repo / name).write_text(text)
        gitcmd.git(self.repo, "add", "-A")
        gitcmd.git(self.repo, "commit", "-q", "-m", "theirs")
        gitcmd.git(self.repo, "push", "-q", str(self.remote), "main")
        return gitcmd.text(self.remote, "rev-parse", "main")

    def test_shown_and_left_alone(self):
        first = self.ready()["commit"]
        self.pull()["conflicting"] = True
        job = self.watch()
        self.assertEqual(("ready", True), (job["stage"], job["conflict"]))
        self.assertIn("conflicts with the base branch", job["note"])
        self.assertEqual(first, self.pushed())

    def test_request_changes_brings_in_the_latest_base(self):
        first = self.ready()["commit"]
        latest = self.move_base(f"factory-fake-{JOB}.txt", "theirs\n")
        self.pull()["conflicting"] = True
        self.watch()
        seen = []

        def settle():
            sandbox = self.agents.calls[-1][1]
            seen.append((sandbox.base_commit, (sandbox.path / f"factory-fake-{JOB}.txt").read_text()))
            (sandbox.path / f"factory-fake-{JOB}.txt").write_text("both\n")
            gitcmd.git(sandbox.path, "add", "-A")

        self.agents.script["builder"] = [settle]
        self.runner.decide(JOB, "request-changes", "Resolve it")
        job = self.run_next()
        self.assertEqual(("ready", latest, False), (job["stage"], job["base_commit"], job["conflict"]), job["note"])
        # the fake builder wrote its own text over the file before `settle` ran; the markers are in the patch
        self.assertEqual(latest, seen[0][0])
        self.assertIn(f"factory-fake-{JOB}.txt", self.file(job, "rework.md"))
        self.assertEqual([first, latest], self.pushed(f"{BRANCH}^@").split())
        self.assertEqual("both", gitcmd.text(self.remote, "show", f"{BRANCH}:factory-fake-{JOB}.txt"))

    def test_the_conflict_is_marked_in_the_change(self):
        self.ready()
        publisher = self.runner.publisher
        latest = self.move_base(f"factory-fake-{JOB}.txt", "theirs\n")
        clone, _ = publisher.prepare("app")
        patch = (self.home / "jobs" / JOB / "change.patch").read_bytes()
        moved, conflicted = publisher.rebase(clone, self.base, patch, latest)
        self.assertEqual([f"factory-fake-{JOB}.txt"], conflicted)
        for part in (b"+<<<<<<<", b"+>>>>>>>", b"Made by the fake builder"):
            self.assertIn(part, moved)


class Reading(unittest.TestCase):
    def test_overall(self):
        self.assertIsNone(ci.overall([]))
        self.assertEqual("pending", ci.overall([check("a", "fail"), check("b", "pending")]))
        self.assertEqual("fail", ci.overall([check("a", "fail"), check("b", "cancel")]))
        self.assertEqual("pass", ci.overall([check("a", "pass"), check("b", "skip")]))

    def test_check_runs_and_statuses_of_one_commit(self):
        runs = [{"name": "test", "status": "completed", "conclusion": "timed_out", "html_url": LINK},
                {"name": "lint", "status": "queued", "conclusion": None, "html_url": None}]
        states = [{"context": "deploy", "state": "error", "target_url": None}]
        output = ["\n".join(map(json.dumps, runs)), "\n".join(map(json.dumps, states))]
        with mock.patch.object(github, "_gh", side_effect=output) as gh:
            found = github.GitHub().checks("me/app", "abc")
        self.assertEqual([("test", "fail"), ("lint", "pending"), ("deploy", "fail")],
                         [(one["name"], one["bucket"]) for one in found])
        self.assertIn("repos/me/app/commits/abc/check-runs", gh.call_args_list[0].args[2])

    def test_only_actions_jobs_have_a_log(self):
        with mock.patch.object(github, "_gh", return_value="log") as gh:
            self.assertEqual("log", github.GitHub().failed_log(LINK))
            self.assertIsNone(github.GitHub().failed_log("https://ci.example/1"))
        self.assertEqual(("run", "view", "--repo", "me/app", "--job", "2", "--log-failed"), gh.call_args.args)


def as_usual():
    """A builder step left as the fake does it."""


if __name__ == "__main__":
    unittest.main()
