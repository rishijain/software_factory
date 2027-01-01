"""Notifications and keep-awake. Nothing here reaches the real Mac."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_ci import Watched, check
from test_orchestrator import ESCALATE, FactoryCase

import agents
import alerts
import cli
import fakes
import github
import host
import sbx
import templates


def told(into):
    return lambda title, message: into.append((title, message))


class Jobs(FactoryCase):
    def run_told(self, **script):
        self.said = []
        runner = cli.build_runner(self.home, fakes.FakeAgents(script), fakes.FakeSandboxes(), notify=told(self.said))
        self.assertTrue(runner.run_next())
        return runner, runner.store.all()[-1]

    def titles(self):
        return [title for title, _ in self.said]

    def test_ready_without_github_is_told_once(self):
        runner, job = self.run_told()
        runner.watch()
        runner.store.save(runner.store.load(job["id"]))
        self.assertEqual(["Factory: ready"], self.titles())
        self.assertIn("001-add-a-thing (app): committed to", self.said[0][1])

    def test_needs_human_is_told_and_again_after_it_has_run_again(self):
        runner, job = self.run_told(approver=[ESCALATE, ESCALATE])
        self.assertEqual([("Factory: needs you", "001-add-a-thing (app): look at the schema")], self.said)
        runner.decide(job["id"], "request-changes", "smaller")
        self.assertEqual(1, len(self.said))
        runner.run_next()
        self.assertEqual(["Factory: needs you"] * 2, self.titles())

    def test_a_refused_sign_in_is_a_stuck_factory_said_once(self):
        refused = agents.SignInFailed("spec-writer: Failed to authenticate.")
        self.run_told(**{"spec-writer": [refused, refused]})
        self.assertEqual(["Factory: stuck", "Factory: needs you"], self.titles())


class PullRequests(Watched):
    def setUp(self):
        super().setUp()
        self.said = []
        self.runner.alerts.send = told(self.said)

    def test_ready_waits_for_ci_to_pass(self):
        self.ready()
        self.results(check("test", "pending"))
        self.watch()
        self.assertEqual([], self.said)
        self.results(check("test", "pass"))
        self.watch()
        self.watch()
        self.assertEqual(["Factory: ready"], [title for title, _ in self.said])
        self.assertIn("CI passed", self.said[0][1])

    def test_ready_with_no_ci(self):
        self.ready()
        self.watch()
        self.assertEqual(["Factory: ready"], [title for title, _ in self.said])

    def test_a_base_turning_red_is_told_once(self):
        self.ready()
        self.results(check("lint", "fail"), commit=self.base)
        self.results(check("lint", "fail"))
        self.watch()
        self.watch()
        self.assertEqual(1, [title for title, _ in self.said].count("Factory: red base"))
        self.assertIn("already failing on the base: lint",
                      next(message for title, message in self.said if title == "Factory: ready"))


class Words(unittest.TestCase):
    def setUp(self):
        self.said = []
        self.alerts = alerts.Alerts(told(self.said))

    def test_sign_ins_are_recognised(self):
        self.alerts.failure(github.GitHubError("gh pr view: HTTP 401: Bad credentials"))
        self.alerts.failure(sbx.SbxError("sbx create failed with exit 1: not signed in, run `sbx login`"))
        self.assertEqual(2, len(self.said))

    def test_other_failures_are_not_taken_for_one(self):
        self.alerts.failure(sbx.SbxError("claude failed in the sandbox with exit 1: run gh auth login"))
        self.alerts.failure(sbx.SbxError("sbx exec failed with exit 1: user not logged in"))
        self.alerts.failure(github.GitHubError("gh pr create: HTTP 502"))
        self.assertEqual([], self.said)

    def test_agent_text_is_made_safe_to_show(self):
        self.alerts.build_failed("app", "a\x1b[31m\n" + "b" * 1000)
        (_, message), = self.said
        self.assertTrue(message.isprintable())
        self.assertEqual(alerts.LONGEST, len(message))


class TemplateFailures(FactoryCase):
    def test_a_failed_build_is_told_once(self):
        said = []
        built = templates.Templates(self.home, mock.Mock(**{"prepare.side_effect": RuntimeError("no network")}),
                                    mock.Mock(), recheck_seconds=0)
        built.failed = lambda project, note: said.append((project, note))
        (self.home / "projects" / "app.toml").write_text("job_hosts = []\n")
        for _ in range(2):
            with self.assertRaises(templates.Held):
                built.ensure("app")
        self.assertEqual([("app", "no network")], said)


class Host(unittest.TestCase):
    def test_giving_up_after_crashes_is_told(self):
        said = []
        with tempfile.TemporaryDirectory() as home, mock.patch.object(host.signal, "signal"), \
                mock.patch.object(host.time, "sleep"):
            self.assertEqual(1, host.supervise(Path(home), [sys.executable, "-c", "raise SystemExit(3)"], told(said)))
        (title, message), = said
        self.assertEqual("Factory: stopped", title)
        self.assertIn("crashed 3 times", message)

    def test_words_are_arguments_not_script(self):
        with mock.patch.object(host.subprocess, "Popen") as started:
            host.notify("title", '" & do shell script "x')
        command = started.call_args.args[0]
        self.assertEqual(["--", "title", '" & do shell script "x'], command[-3:])

    def test_awake_only_while_on_and_only_on_mains_power(self):
        with mock.patch.object(host.subprocess, "Popen") as started:
            started.return_value.poll.return_value = None
            awake = host.KeepAwake()
            awake.set(False)
            started.assert_not_called()
            awake.set(True)
            awake.set(True)
            started.assert_called_once()
            self.assertEqual(["caffeinate", "-s", "-w"], started.call_args.args[0][:3])
            awake.set(False)
            started.return_value.terminate.assert_called_once()

    def test_a_mac_without_the_tools_carries_on(self):
        with mock.patch.object(host.subprocess, "Popen", side_effect=OSError("missing")):
            host.notify("a", "b")
            host.KeepAwake().set(True)


if __name__ == "__main__":
    unittest.main()
