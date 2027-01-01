"""Tracks: a parent's subtasks, one at a time, on one branch and pull request."""
import json
import unittest

from test_publishing import GitHubCase, Published
from test_ci import check
from test_orchestrator import ESCALATE

import gitcmd
import jobs
import source
import tracks

FIRST, SECOND, THIRD = "001-add-cart", "002-add-order", "003-add-payment"
BRANCH = "factory/checkout"
PARENT = "- [ ] [app] Checkout"
SUBTASKS = ("  - [ ] add cart", "  - [ ] add order")


class Track:
    """What both kinds of project need. Mixed into a TestCase."""

    def job(self, job_id=FIRST):
        return self.runner.store.load(job_id)

    def take(self, job_id):
        self.assertTrue(self.runner.run_next())
        job = self.job(job_id)
        self.assertEqual("ready", job["stage"], job["note"])
        return job

    def text(self):
        return (self.home / "queue.md").read_text()

    def whys(self):
        found = self.runner.store.all()
        return [why for _, _, why in source.QueueSource(self.home).pending(jobs.unfinished(found),
                                                                          tracks.states(found))]

    def show(self, revision, repo):
        return gitcmd.text(repo, "ls-tree", "--name-only", revision).split()


class OnGitHub(Track, GitHubCase):
    def setUp(self):
        super().setUp()
        self.queue(PARENT, *SUBTASKS)

    def merge(self, pull, squash=True):
        """Merge a pull request's branch into main, as GitHub would."""
        tree = gitcmd.text(self.remote, "rev-parse", f"{pull['branch']}^{{tree}}")
        commit = gitcmd.text(self.remote, "commit-tree", tree, "-p", "main", "-m", "merged")
        gitcmd.git(self.remote, "update-ref", "refs/heads/main", commit)
        pull["state"] = "merged"

    def test_subtasks_build_on_each_other_in_one_pull_request(self):
        first = self.take(FIRST)
        self.assertEqual(("checkout", "Checkout", BRANCH), (first["track"], first["parent"], first["branch"]))
        self.assertEqual(f"# Queue\n\n{PARENT} → track checkout\n  - [x] add cart → {FIRST}\n  - [ ] add order\n",
                         self.text())
        pull = self.pull()
        self.assertEqual("Checkout", pull["title"])
        self.assertIn("1 subtask(s) still to come", pull["body"])
        self.assertIn("1 subtask(s) still to do", first["note"])

        second = self.take(SECOND)
        self.assertEqual((first["commit"], BRANCH, first["pr_url"]),
                         (second["base_commit"], second["branch"], second["pr_url"]))
        self.assertEqual(first["commit"], self.pushed(f"{BRANCH}^"))
        self.assertEqual(second["commit"], self.pushed(BRANCH))
        self.assertIs(pull, self.pull())  # still the only one
        self.assertNotIn("still to come", pull["body"])
        for job_id in (FIRST, SECOND):
            self.assertIn(f"## Review notes: {job_id}", pull["body"])
        self.assertIn("with the rest of its track", self.job(FIRST)["note"])
        self.assertIn("- [x] [app] Checkout → track checkout\n", self.text())
        self.assertEqual(("request-changes",), jobs.choices(second, False))
        with self.assertRaises(jobs.Refused):
            self.runner.decide(FIRST, "reject")

        pull["state"] = "merged"
        self.runner.watch()
        self.assertEqual(["merged", "merged"], [self.job(j)["stage"] for j in (FIRST, SECOND)])
        self.queue(self.text().split("\n", 2)[2].rstrip() + "\n  - [ ] more")
        self.assertFalse(self.runner.run_next())
        self.assertIn("put new subtasks under a new parent", self.whys()[0])

    def test_one_at_a_time_and_held_while_one_needs_a_human(self):
        self.runner_with(self.hub, approver=[ESCALATE])
        self.queue(PARENT, *SUBTASKS, "- [ ] [app] other")
        self.assertTrue(self.runner.run_next())
        self.assertEqual("needs-human", self.job()["stage"])
        self.assertEqual("reject", jobs.choices(self.job(), False)[-1])  # nothing is committed yet
        self.assertIn(f"track checkout is waiting for {FIRST} (needs-human)", self.whys()[0])
        self.assertTrue(self.runner.run_next())
        self.assertEqual("other", self.runner.store.all()[-1]["title"])  # lines below carry on
        self.assertFalse(self.runner.run_next())
        self.runner.decide(FIRST, "reject")
        self.assertTrue(self.runner.run_next())
        self.assertEqual("003-add-order", self.runner.store.all()[-1]["id"])

    def test_only_one_job_of_a_track_has_a_slot(self):
        self.assertEqual(FIRST, self.runner.claim()["id"])
        self.assertIsNone(self.runner.claim())

    def test_merged_early_the_rest_go_into_a_new_pull_request(self):
        first = self.take(FIRST)
        self.merge(self.pull())
        self.runner.watch()
        second = self.take(SECOND)
        self.assertEqual((self.pushed("main"), f"{BRANCH}-2"), (second["base_commit"], second["branch"]))
        self.assertNotEqual(first["pr_url"], second["pr_url"])
        self.assertEqual(2, len(self.hub.pulls))
        self.assertEqual(first["commit"], self.pushed(BRANCH))

    def test_merged_while_the_next_one_is_being_made(self):
        self.take(FIRST)

        def merge():
            self.merge(self.pull())

        self.agents.script["approver"] = [lambda: merge()]
        second = self.take(SECOND)
        self.assertEqual(f"{BRANCH}-2", second["branch"])
        self.assertEqual(self.pushed("main"), self.pushed(f"{BRANCH}-2^"))
        self.assertIn(f"factory-fake-{SECOND}.txt", self.show(f"{BRANCH}-2", self.remote))

    def test_closed_without_merging_holds_the_rest(self):
        self.take(FIRST)
        self.pull()["state"] = "closed"
        self.runner.watch()
        self.assertFalse(self.runner.run_next())
        self.assertIn("closed without merging", self.whys()[0])

    def test_changes_to_an_earlier_subtask_go_on_top(self):
        self.take(FIRST)
        second = self.take(SECOND)

        def fix():
            sandbox = self.agents.calls[-1][1]
            (sandbox.path / "fix.txt").write_text("fixed\n")
            gitcmd.git(sandbox.path, "add", "-A")

        self.agents.script["builder"] = [fix]
        self.runner.decide(FIRST, "request-changes", "More")
        first = self.take(FIRST)
        self.assertEqual(second["commit"], self.pushed(f"{BRANCH}^"))
        self.assertEqual(first["commit"], self.pushed(BRANCH))
        self.assertIn(f"factory-fake-{SECOND}.txt", self.show(BRANCH, self.remote))
        self.assertIn("with the rest of its track", self.job(SECOND)["note"])

    def test_requested_changes_wait_while_the_next_one_has_the_track(self):
        self.take(FIRST)
        self.assertEqual(SECOND, self.runner.claim()["id"])
        self.runner.decide(FIRST, "request-changes", "More")
        self.assertIsNone(self.runner.claim())
        self.runner.run_job(self.job(SECOND))
        self.runner.slots.clear()
        self.assertEqual(FIRST, self.runner.claim()["id"])

    def test_a_conflict_after_an_early_merge_goes_back_to_the_builder(self):
        self.take(FIRST)

        def write(text):
            def step():
                sandbox = self.agents.calls[-1][1]
                (sandbox.path / "shared.txt").write_text(text)
                gitcmd.git(sandbox.path, "add", "-A")
            return step

        def merge_something_else():
            self.merge(self.pull())
            gitcmd.git(self.repo, "pull", "-q", str(self.remote), "main")
            (self.repo / "shared.txt").write_text("theirs\n")
            gitcmd.git(self.repo, "add", "-A")
            gitcmd.git(self.repo, "commit", "-q", "-m", "theirs")
            gitcmd.git(self.repo, "push", "-q", str(self.remote), "main")

        self.agents.script.update(builder=[write("ours\n"), write("both\n")], approver=[merge_something_else])
        second = self.take(SECOND)
        self.assertEqual((2, f"{BRANCH}-2"), (second["round"], second["branch"]))
        self.assertIn("shared.txt", self.file(second, "rework.md"))
        self.assertEqual("both", gitcmd.text(self.remote, "show", f"{BRANCH}-2:shared.txt"))

    def test_ci_is_followed_on_the_newest_and_compared_with_the_base_branch(self):
        self.runner.ci_grace_seconds = self.runner.base_seconds = 0
        base = self.pushed("main")
        first = self.take(FIRST)
        second = self.take(SECOND)
        self.hub.logs = {check("test", "fail")["link"]: "1 test failed"}
        # what the earlier subtask broke is not "already red on the base"
        self.hub.results = {base: [check("test", "pass")], first["commit"]: [check("test", "fail")],
                            second["commit"]: [check("test", "fail")]}
        self.runner.watch()
        self.assertEqual("ready", self.job(FIRST)["stage"])
        job = self.job(SECOND)
        self.assertEqual(("queued", 1, []), (job["stage"], job["ci_fixes"], job["base_red"]), job["note"])

    def test_a_conflict_with_the_base_keeps_the_earlier_subtasks(self):
        self.take(FIRST)
        self.take(SECOND)
        tree_of = gitcmd.text(self.repo, "rev-parse", "main")
        gitcmd.git(self.repo, "commit", "-q", "--allow-empty", "-m", "unrelated")
        (self.repo / "newer.txt").write_text("newer\n")
        gitcmd.git(self.repo, "add", "newer.txt")
        gitcmd.git(self.repo, "commit", "-q", "-m", "newer")
        gitcmd.git(self.repo, "push", "-q", str(self.remote), "main")
        self.assertNotEqual(tree_of, self.pushed("main"))
        self.pull()["conflicting"] = True
        self.runner.watch()
        self.runner.decide(SECOND, "request-changes", "Update it")
        self.take(SECOND)
        names = self.show(BRANCH, self.remote)
        for name in ("newer.txt", f"factory-fake-{FIRST}.txt", f"factory-fake-{SECOND}.txt"):
            self.assertIn(name, names)


class WithoutGitHub(Track, Published):
    def setUp(self):
        super().setUp()
        self.runner_with()
        self.queue(PARENT, *SUBTASKS, "  - [ ] add payment")

    def test_one_branch_then_a_new_one_after_a_merge(self):
        first = self.take(FIRST)
        second = self.take(SECOND)
        self.assertEqual(first["commit"], gitcmd.text(self.repo, "rev-parse", f"{BRANCH}^"))
        gitcmd.git(self.repo, "merge", "-q", "--no-ff", "-m", "merge", BRANCH)
        third = self.take(THIRD)  # before anything has noticed the merge
        self.assertEqual(f"{BRANCH}-2", third["branch"])
        self.assertEqual(second["commit"], gitcmd.text(self.repo, "rev-parse", f"{BRANCH}"))
        self.runner.watch()
        self.assertEqual(["merged", "merged", "ready"], [self.job(j)["stage"] for j in (FIRST, SECOND, THIRD)])

    def test_mark_merged_takes_what_is_below(self):
        self.take(FIRST)
        self.take(SECOND)
        self.runner.decide(SECOND, "mark-merged")
        self.assertEqual(["merged", "merged"], [self.job(j)["stage"] for j in (FIRST, SECOND)])


class Lines(Track, Published):
    def setUp(self):
        super().setUp()
        self.runner_with()

    def test_names_are_distinct_and_the_queue_keeps_its_line_endings(self):
        self.assertEqual("t-2-factor-login", tracks.new_name("2 factor login", set()))
        self.assertEqual("checkout-2", tracks.new_name("Checkout", {"checkout"}))
        (self.home / "queue.md").write_bytes(b"- [ ] [app] A\r\n  - [ ] same\r\n- [ ] [app] B\r\n  - [ ] same\r\n")
        self.leave_alone()
        self.assertTrue(self.runner.run_next())
        self.assertTrue(self.runner.run_next())
        self.assertEqual(b"- [x] [app] A \xe2\x86\x92 track a\r\n  - [x] same \xe2\x86\x92 001-same\r\n"
                         b"- [x] [app] B \xe2\x86\x92 track b\r\n  - [x] same \xe2\x86\x92 002-same\r\n",
                         (self.home / "queue.md").read_bytes())

    def test_unusable_parents_and_subtasks_are_reported(self):
        self.queue("- [ ] Checkout", "  - [ ] a", "- [ ] [app] Other", "  - [] b", "  - [ ] c")
        self.assertEqual(["no project: write it as - [ ] [<project>] <parent>",
                          "not read as a subtask: write it as - [ ] <feature>, indented", None], self.whys())


if __name__ == "__main__":
    unittest.main()
