"""Publishing and what happens to published work, with a fake GitHub and real throwaway git repos."""
import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from test_orchestrator import ESCALATE, FactoryCase

import cli
import fakes
import gitcmd
import github
import jobs
import publishing

JOB = "001-add-a-thing"
BRANCH = f"factory/{JOB}"
PNG = b"\x89PNG\r\n\x1a\n made up"


class Published(FactoryCase):
    def runner_with(self, hub=None, **script):
        self.agents = fakes.FakeAgents({role.replace("_", "-"): results for role, results in script.items()})
        self.runner = cli.build_runner(self.home, self.agents, fakes.FakeSandboxes(), github=hub)
        return self.runner

    def run_next(self):
        self.assertTrue(self.runner.run_next())
        return self.job()

    def job(self):
        return self.runner.store.load(JOB)


class GitHubCase(Published):
    """A job of a project on GitHub. No tests of its own, so that other files can build on it."""

    def setUp(self):
        super().setUp()
        self.remote = self.home.parent / "github.git"
        gitcmd.git(self.home.parent, "clone", "-q", "--bare", str(self.repo), str(self.remote))
        gitcmd.git(self.repo, "remote", "add", "origin", "git@github.com:me/app.git")
        self.hub = fakes.FakeGitHub(self.remote)
        self.runner_with(self.hub)

    def pushed(self, revision=BRANCH):
        return gitcmd.text(self.remote, "rev-parse", revision)

    def pull(self):
        pull, = self.hub.pulls.values()
        return pull


class OnGitHub(GitHubCase):
    def test_queue_line_to_pull_request_to_merged(self):
        job = self.run_next()
        self.assertEqual(("ready", "pull request open; merge it on GitHub"), (job["stage"], job["note"]))
        self.assertEqual("https://github.com/me/app/pull/1", job["pr_url"])
        self.assertEqual(job["commit"], self.pushed())
        pull = self.pull()
        self.assertEqual(("me/app", "main", BRANCH, f"Fake change for {JOB}"),
                         (pull["repo"], pull["base"], pull["branch"], pull["title"]))
        for part in (f"Factory job `{JOB}` (APPROVE)", "## Request\nAdd a thing", "## Review notes\n- fake approval"):
            self.assertIn(part, pull["body"])
        self.assertEqual(("request-changes", "reject"), jobs.choices(job, False))
        self.runner.watch()
        self.assertEqual("ready", self.job()["stage"])
        pull["state"] = "merged"
        self.runner.watch()
        self.assertEqual("merged", self.job()["stage"])

    def test_closed_without_merging(self):
        self.run_next()
        self.pull()["state"] = "closed"
        self.runner.watch()
        self.assertEqual(("closed", ()), (self.job()["stage"], jobs.choices(self.job(), False)))

    def test_no_git_runs_in_the_engineers_working_copy(self):
        run = subprocess.run
        commands = []

        def record(command, **options):
            if command[0] == "git":
                commands.append((str(options.get("cwd")), command))
            return run(command, **options)

        with mock.patch.object(gitcmd.subprocess, "run", record):
            self.run_next()
            self.runner.decide(JOB, "request-changes", "More")
            self.run_next()
            self.runner.watch()
        self.assertTrue(commands)
        for cwd, command in commands:
            self.assertNotIn(str(self.repo), " ".join([cwd, *map(str, command)]))

    def test_the_base_is_githubs_not_the_engineers(self):
        gitcmd.git(self.repo, "commit", "-q", "--allow-empty", "-m", "not pushed")
        job = self.run_next()
        self.assertEqual(self.pushed("main"), job["base_commit"])
        self.assertEqual("", gitcmd.text(self.repo, "branch", "--list", "factory/*"))

    def test_screenshots_and_requested_changes(self):
        shots = self.home / "jobs" / JOB / "screenshots"

        def take():
            self.agents.calls[-1][1].screenshots = lambda: {"about-page.png": PNG}

        self.runner_with(self.hub, builder=[take, take])
        first = self.run_next()
        self.assertTrue((shots / "about-page.png").is_file())
        self.assertEqual(["about-page.png"], self.pull()["shots"])
        self.runner.decide(JOB, "request-changes", "More")
        job = self.run_next()
        self.assertEqual("ready", job["stage"], job["note"])
        self.assertEqual(first["commit"], self.pushed(f"{BRANCH}^"))
        self.assertEqual([("Screenshots after the latest changes.", ["about-page.png"])], self.pull()["comments"])

    def test_one_failure_is_retried(self):
        self.hub.failures = [github.GitHubError("502")]
        job = self.run_next()
        self.assertEqual("ready", job["stage"], job["note"])
        self.assertEqual(1, len(self.hub.pulls))

    def test_two_failures_need_a_human_and_retry_only_publishes(self):
        self.hub.failures = [github.GitHubError("502"), github.GitHubError("502")]
        job = self.run_next()
        self.assertEqual(("needs-human", "publishing"), (job["stage"], job["reason"]), job["note"])
        pushed = self.pushed()  # the push had worked
        self.runner.decide(JOB, "retry")
        self.agents.calls = []
        job = self.run_next()
        self.assertEqual(("ready", pushed), (job["stage"], job["commit"]), job["note"])
        self.assertEqual([], self.agents.calls)

    def test_a_branch_on_github_is_never_overwritten(self):
        gitcmd.git(self.repo, "commit", "-q", "--allow-empty", "-m", "theirs")
        gitcmd.git(self.repo, "push", "-q", str(self.remote), f"HEAD:refs/heads/{BRANCH}")
        before = self.pushed()
        job = self.run_next()
        self.assertEqual(("needs-human", "publishing"), (job["stage"], job["reason"]))
        self.assertEqual(before, self.pushed())
        self.assertEqual({}, self.hub.pulls)

    def test_reject_closes_the_pull_request(self):
        self.run_next()
        self.runner.decide(JOB, "reject")
        self.runner.watch()
        self.assertEqual("closed", self.pull()["state"])
        self.assertEqual("rejected", self.job()["stage"])
        self.pull()["state"] = "open"  # reopened by the engineer: left alone
        self.runner.watch()
        self.assertEqual("open", self.pull()["state"])

    def test_merged_before_the_changes_could_be_published(self):
        first = self.run_next()["commit"]
        self.runner.decide(JOB, "request-changes", "More")
        self.pull()["state"] = "merged"
        job = self.run_next()
        self.assertEqual("merged", job["stage"], job["note"])
        self.assertEqual(first, self.pushed())

    def test_the_registry_can_name_the_repository(self):
        gitcmd.git(self.repo, "remote", "remove", "origin")
        (self.home / "projects.json").write_text(json.dumps(
            {"app": {"path": str(self.repo), "github": "me/app", "base_branch": "main"}}))
        self.assertEqual("ready", self.run_next()["stage"])
        self.assertEqual("me/app", self.pull()["repo"])

    def test_nothing_is_published_to_github_without_a_github(self):
        self.runner_with(None)
        publisher = self.runner.publisher
        with mock.patch.object(publisher, "_remote", return_value=(str(self.remote), ())):
            job = self.run_next()
        self.assertEqual(("needs-human", "publishing"), (job["stage"], job["reason"]))
        self.assertEqual("", gitcmd.text(self.remote, "branch", "--list", "factory/*"))


class WithoutGitHub(Published):
    def setUp(self):
        super().setUp()
        self.runner_with()

    def test_a_merge_is_noticed_from_the_base_branch(self):
        self.run_next()
        self.runner.watch()
        self.assertEqual("ready", self.job()["stage"])
        gitcmd.git(self.repo, "merge", "-q", "--no-ff", "-m", "merge", BRANCH)
        self.runner.watch()
        self.assertEqual("merged", self.job()["stage"])

    def test_mark_merged_covers_a_squash(self):
        self.run_next()
        gitcmd.git(self.repo, "merge", "-q", "--squash", BRANCH)
        gitcmd.git(self.repo, "commit", "-q", "-m", "squashed")
        self.runner.watch()
        self.assertEqual("ready", self.job()["stage"])
        self.assertIn("mark-merged", jobs.choices(self.job(), False))
        self.runner.decide(JOB, "mark-merged")
        self.assertEqual("merged", self.job()["stage"])

    def test_nothing_to_mark_before_publishing(self):
        self.runner_with(approver=[ESCALATE])
        self.run_next()
        with self.assertRaises(jobs.Refused):
            self.runner.decide(JOB, "mark-merged")


class Gh(unittest.TestCase):
    URL = "https://github.com/me/app/pull/7"

    def create(self, *results):
        with mock.patch.object(github, "_gh", side_effect=results) as gh:
            made = github.GitHub().create("me/app", "main", "factory/x", "t", "b", [Path("/s/about-page.png")])
        return made, [call.args for call in gh.call_args_list]

    def test_screenshots_are_attached(self):
        made, calls = self.create(self.URL)
        self.assertEqual((self.URL, None), made)
        self.assertEqual(("--attach", "/s/about-page.png#about page"), calls[0][-2:])

    def test_a_failed_upload_never_blocks(self):
        (url, warning), calls = self.create(github.GitHubError("upload", self.URL))
        self.assertEqual((self.URL, 1), (url, len(calls)))
        self.assertIn("some screenshots", warning)
        (url, warning), calls = self.create(github.GitHubError("upload"), self.URL)
        self.assertEqual(self.URL, url)
        self.assertNotIn("--attach", calls[1])

    def test_addresses(self):
        for url in ("git@github.com:me/app.git", "https://github.com/me/app", "ssh://git@github.com/me/app.git"):
            self.assertEqual("me/app", github.slug(url), url)
        self.assertIsNone(github.slug("https://example.com/me/app"))
        self.assertEqual("https://github.com/me/app.git",
                         github.remote("me/app", "https://user:token@github.com/me/app.git"))
        self.assertEqual("https://github.com/me/app.git", github.remote("me/app", "git@github.com:fork/app.git"))

    def test_the_origin_is_read_without_git(self):
        import tempfile
        with tempfile.TemporaryDirectory() as scratch:
            (Path(scratch) / ".git").mkdir()
            (Path(scratch) / ".git" / "config").write_text(
                '[remote "up"]\n\turl = a\n[remote "origin"]\n\turl = git@github.com:me/app.git\n[branch "main"]\n')
            self.assertEqual("git@github.com:me/app.git", publishing.origin_url(scratch))


if __name__ == "__main__":
    unittest.main()
