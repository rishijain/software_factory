"""Restarting and recovery: after `stop`, after a crash and after the Mac slept."""
import json
import os
import signal
import socket
import subprocess
import sys
import time
import unittest
from unittest import mock

from test_orchestrator import PROGRAM, FactoryCase

import cli
import fakes
import gitcmd
import host
import jobs
import sandboxes
import sbx

JOB = "001-add-a-thing"
FAKE_FILE = f"factory-fake-{JOB}.txt"


class Crash(BaseException):
    """The process dying: no step handles it, and nothing is cleaned up."""


class Recovery(FactoryCase):
    def setUp(self):
        super().setUp()
        self.provider = fakes.FakeSandboxes()
        self.agents = fakes.FakeAgents()
        self.start()

    def start(self):
        """As a newly started orchestrator."""
        self.runner = cli.build_runner(self.home, self.agents, self.provider)

    def job(self):
        return self.runner.store.load(JOB)

    def roles(self):
        return [role for role, _, _ in self.agents.calls]

    def run_next(self, **script):
        self.agents.calls = []
        self.agents.script = {role.replace("_", "-"): results for role, results in script.items()}
        self.assertTrue(self.runner.run_next())
        return self.job()

    def crash_at(self, role, before=lambda: None):
        """Run until `role`, then die there, leaving job.json and the sandbox as they are."""
        def die():
            before()
            raise Crash

        with mock.patch.object(jobs.Runner, "_salvage"), mock.patch.object(fakes.FakeSandbox, "remove"), \
                self.assertRaises(Crash):
            self.run_next(**{role.replace("-", "_"): [die]})
        self.start()

    def leftover(self):
        return sandboxes.Path(self.job()["builder"])

    def test_half_finished_work_is_saved_after_a_crash_and_carried_on_from(self):
        self.crash_at("builder", lambda: self.agents.calls[-1][1].git("add", "-A"))
        left = self.leftover()
        (left / "unstaged.txt").write_text("half\n")
        self.runner.recover(crashed=True)
        job = self.job()
        self.assertEqual(("queued", "build"), (job["stage"], job["next"]), job["note"])
        patch = self.file(job, "change.patch")
        self.assertIn("unstaged.txt", patch)
        self.assertIn(FAKE_FILE, patch)
        seen = []
        job = self.run_next(builder=[lambda: seen.append((self.agents.calls[-1][1].path / "unstaged.txt").exists())])
        self.assertEqual("ready", job["stage"], job["note"])
        self.assertEqual([True], seen)  # the new sandbox has it
        self.assertEqual("builder", self.roles()[0])  # the spec is not written again

    def test_finished_reviews_are_kept(self):
        def others_done():
            for _ in range(500):
                reviews = self.job()["reviews"]
                if [kind for kind, verdict in reviews.items() if verdict == "pending"] == ["ui"]:
                    return
                time.sleep(0.01)

        self.crash_at("reviewer-ui", others_done)
        self.runner.recover(crashed=True)
        self.assertEqual("ready", self.run_next()["stage"])
        self.assertEqual(["reviewer-ui", "approver"], self.roles())

    def test_a_step_interrupted_twice_by_crashes_has_failed(self):
        for _ in range(2):
            self.crash_at("approver")
            self.runner.recover(crashed=True)
        job = self.job()
        self.assertEqual(("needs-human", "failed"), (job["stage"], job["reason"]))
        self.assertIn("approval was interrupted twice", job["note"])
        self.runner.decide(JOB, "retry")
        self.assertNotIn("crashes", self.job())
        self.assertEqual("ready", self.run_next()["stage"])

    def test_interruptions_that_were_asked_for_do_not_count(self):
        for _ in range(3):
            self.crash_at("approver")  # as `stop` leaves it, but recovered knowing it was asked for
            self.runner.recover(crashed=False)
            self.assertEqual("queued", self.job()["stage"])
        self.assertNotIn("crashes", self.job())

    def test_stop_saves_half_finished_work(self):
        def stop():
            self.runner._stopping = True
            (self.agents.calls[-1][1].path / "unstaged.txt").write_text("half\n")
            raise sbx.SbxError("the sandbox was stopped")

        self.run_next(builder=[stop])
        self.assertEqual("build", self.job()["stage"])
        self.assertIn("unstaged.txt", self.file(self.job(), "change.patch"))
        self.start()
        self.runner.recover(crashed=False)
        self.assertEqual("ready", self.run_next()["stage"])

    def test_a_decision_to_stop_outlasts_a_crash(self):
        for action, stage in (("stop", "needs-human"), ("reject", "rejected")):
            with self.subTest(action):
                self.queue(f"- [ ] [app] Thing to {action}")
                self.agents.calls = []
                with mock.patch.object(jobs.Runner, "_halting"), mock.patch.object(jobs.Runner, "_salvage"):
                    def decide_and_die():
                        self.runner.decide(self.agents.calls[-1][2]["job"]["id"], action)
                        raise Crash

                    self.agents.script = {"builder": [decide_and_die]}
                    with self.assertRaises(Crash):
                        self.runner.run_next()
                self.start()
                self.runner.recover(crashed=True)
                self.assertEqual(stage, self.runner.store.all()[-1]["stage"])

    def test_a_line_not_yet_marked_does_not_run_twice(self):
        with mock.patch.object(self.runner.source, "taken", return_value=True):  # it died before writing
            self.assertTrue(self.runner.claim())
        self.start()
        self.runner.recover(crashed=True)
        self.assertIn(f"→ {JOB}", (self.home / "queue.md").read_text())

    def test_sleep_does_not_count_against_a_step(self):
        slept = iter([True, True, True, False, False])
        with mock.patch.object(host, "slept_since", lambda before: next(slept)):
            failures = [RuntimeError("the connection dropped")] * 4
            job = self.run_next(spec_writer=failures)
        self.assertEqual("ready", job["stage"], job["note"])

    def test_sleep_is_told_from_the_two_clocks(self):
        wall, awake = host.clocks()
        self.assertFalse(host.slept_since((wall, awake)))
        self.assertTrue(host.slept_since((wall - 3600, awake)))

    def test_a_half_finished_ci_fix_is_not_taken_for_no_fix(self):
        job = self.run_next()
        job.update(stage="queued", next="build", fixing=True, round=2, round_limit=3, answered=jobs.now(),
                   reviews=dict.fromkeys(job["reviews"], "pending"))
        self.runner.store.save(job)

        def fix_then_die():
            sandbox = self.agents.calls[-1][1]
            (sandbox.path / "fix.txt").write_text("fixed\n")
            raise Crash

        with mock.patch.object(fakes.FakeSandbox, "remove"), mock.patch.object(jobs.Runner, "_salvage"), \
                self.assertRaises(Crash):
            self.run_next(builder=[fix_then_die])
        self.start()
        self.runner.recover(crashed=True)
        job = self.run_next()  # the fake builder adds nothing new this time
        self.assertEqual("ready", job["stage"], job["note"])
        self.assertIn("fix.txt", gitcmd.text(self.repo, "ls-tree", "--name-only", job["branch"]))


class Supervision(FactoryCase):
    """The real processes."""

    def command(self, *args):
        return subprocess.run([sys.executable, str(PROGRAM), *args, "--home", str(self.home)],
                              capture_output=True, text=True, timeout=150)

    def setUp(self):
        super().setUp()
        (self.home / "queue.md").unlink()
        (self.home / "config.json").write_text(json.dumps({"dashboard_port": free_port()}))
        self.addCleanup(self.command, "stop")

    def worker(self, supervisor, but=None):
        for _ in range(100):
            found = subprocess.run(["pgrep", "-P", str(supervisor)], capture_output=True, text=True).stdout.split()
            if found and int(found[0]) != but and (self.home / "unclean").exists():
                return int(found[0])
            time.sleep(0.1)
        self.fail("no worker")

    def test_restarts_after_a_crash_and_gives_up_after_three(self):
        self.command("start", "--fake")
        supervisor, worker = host.running_pid(self.home), None
        for _ in range(3):
            worker = self.worker(supervisor, worker)
            time.sleep(0.5)
            os.kill(worker, signal.SIGKILL)
        for _ in range(100):
            if not host.running_pid(self.home):
                break
            time.sleep(0.1)
        out = self.command("status").stdout
        self.assertIn("not running", out)
        self.assertIn("crashed 3 times in 10 minutes", out)
        self.assertIn("SIGKILL", out)
        self.command("start", "--fake")
        self.assertNotIn("crashed", self.command("status").stdout)

    def test_stop_is_not_a_crash(self):
        self.command("start", "--fake")
        self.worker(host.running_pid(self.home))
        self.assertEqual("stopped", self.command("stop").stdout.strip())
        self.assertFalse((self.home / "unclean").exists())
        self.assertIsNone(host.gave_up(self.home))

    def test_the_worker_stops_if_its_supervisor_is_killed(self):
        self.command("start", "--fake")
        supervisor = host.running_pid(self.home)
        self.worker(supervisor)
        time.sleep(0.5)
        os.kill(supervisor, signal.SIGKILL)
        for _ in range(100):
            if not host.running_pid(self.home):
                break
            time.sleep(0.1)
        self.assertIsNone(host.running_pid(self.home))


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


if __name__ == "__main__":
    unittest.main()
