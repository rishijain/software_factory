"""Taking work: the queue's rules, the slots and the pause switch."""
import json
import os
import threading
import time
import unittest
import urllib.error
import urllib.request

from test_orchestrator import FactoryCase

import cli
import dashboard
import fakes
import gitcmd
import jobs
import source
import tracks


def until(condition, seconds=20):
    end = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > end:
            raise AssertionError("it did not happen")
        time.sleep(0.02)


class Builders(fakes.FakeAgents):
    """Builders wait to be let go, so that jobs can be held in their slots."""

    def __init__(self):
        super().__init__()
        self.go = threading.Event()
        self.building = set()
        self.cut_off = False  # whether a builder that is let go dies, as in a sandbox closed under it

    def run(self, role, sandbox, inputs):
        if role == "builder":
            self.building.add(inputs["job"]["title"])
            self.go.wait(20)
            if self.cut_off:
                raise RuntimeError("the sandbox was closed")
        return super().run(role, sandbox, inputs)


class QueueCase(FactoryCase):
    def runner(self, agents=None):
        return cli.build_runner(self.home, agents or fakes.FakeAgents(), fakes.FakeSandboxes())

    def stages(self):
        return {job["title"]: job["stage"] for job in jobs.JobStore(self.home).all()}

    def queue_text(self):
        return (self.home / "queue.md").read_text()

    def reasons(self):
        found = jobs.JobStore(self.home).all()
        return {line: why for line, _, why in source.QueueSource(self.home).pending(jobs.unfinished(found), tracks.states(found))}


class Rules(QueueCase):
    def test_a_line_is_taken_only_once_the_queue_has_been_left_alone(self):
        os.utime(self.home / "queue.md")
        runner = self.runner()
        self.assertFalse(runner.run_next())
        self.assertEqual({}, self.stages())
        then = time.time() - source.QUIET_SECONDS - 1
        os.utime(self.home / "queue.md", (then, then))
        self.assertTrue(runner.run_next())

    def test_taking_a_line_does_not_start_the_wait_again(self):
        self.queue("- [ ] [app] one", "- [ ] [app] two")
        runner = self.runner()
        self.assertTrue(runner.run_next())
        self.assertTrue(runner.run_next())

    def test_an_edit_after_marking_starts_the_wait_again(self):
        self.queue("- [ ] [app] one")
        runner = self.runner()
        runner.run_next()
        with open(self.home / "queue.md", "a") as queue:
            queue.write("- [ ] [app] two\n")
        self.assertFalse(runner.run_next())

    def test_an_answered_job_goes_before_the_queue(self):
        self.queue("- [ ] [app] one", "- [ ] [app] two")
        runner = self.runner()
        runner.run_next()
        runner.decide("001-one", "request-changes", "again")
        self.assertEqual("001-one", runner.claim()["id"])

    def test_a_blocked_line_does_not_block_those_below(self):
        self.queue("- [ ] [nope] x", "- [ ] [app] good")
        self.assertTrue(self.runner().run_next())
        self.assertEqual({"good": "ready"}, self.stages())
        self.assertIn("- [ ] [nope] x", self.queue_text())

    def test_a_duplicate_of_an_unfinished_job_is_skipped_until_that_one_is_over(self):
        self.queue("- [ ] [app] Add it", "- [ ] [app]   Add  it ")
        runner = self.runner()
        self.assertTrue(runner.run_next())
        self.assertFalse(runner.run_next())
        self.assertEqual(["skipped: the same as 001-add-it, which is not finished"], list(self.reasons().values()))
        runner.decide("001-add-it", "reject")
        self.assertTrue(runner.run_next())

    def test_editing_or_deleting_a_taken_line_changes_nothing(self):
        runner = self.runner()
        runner.run_next()
        before = runner.store.all()
        for text in (self.queue_text().replace("Add a thing", "Something else"), "# Queue\n"):
            (self.home / "queue.md").write_text(text)
            self.leave_alone()
            self.assertFalse(runner.run_next())
            self.assertEqual(before, runner.store.all())

    def test_near_misses_are_left_as_they_are_and_reported(self):
        misses = ["- [] [app] a", "-[ ] [app] b", "* [ ] [app] c", "[ ] [app] d", "- [app] e", "- [ ]f"]
        fine = ["", "Notes: [later]", "- a plain note", "- [a link](http://example.com)", "- [x] done → 001-done",
                "  - [ ] a subtask of the done one", "`- [x] … → <job-id>`."]
        self.queue(*misses, *fine, "text", "  - [ ] [app] adrift")
        before = self.queue_text()
        self.assertFalse(self.runner().run_next())
        self.assertEqual({*misses, "- [ ] [app] adrift"}, set(self.reasons()))
        self.assertTrue(all(self.reasons().values()))
        self.assertEqual(before, self.queue_text())

    def test_jobs_carry_on_without_a_queue_file(self):
        runner = self.runner()
        runner.run_next()
        (self.home / "queue.md").unlink()
        runner.decide("001-add-a-thing", "request-changes", "more")
        self.assertTrue(runner.run_next())
        self.assertFalse(runner.run_next())
        self.assertEqual({"Add a thing": "ready"}, self.stages())
        self.assertIsNone(dashboard.state(self.home, set)["problem"])


class Pause(QueueCase):
    def test_it_stops_new_lines_only_and_survives_a_restart(self):
        self.queue("- [ ] [app] one")
        runner = self.runner()
        runner.run_next()
        self.queue("- [ ] [app] two")
        runner.pause(True)
        runner.decide("001-one", "request-changes", "again")
        restarted = self.runner()
        self.assertTrue(restarted.run_next())  # the answered job
        self.assertFalse(restarted.run_next())
        self.assertEqual({"one": "ready"}, self.stages())
        shown = dashboard.state(self.home, set)
        self.assertTrue(shown["paused"])
        self.assertEqual("new queue lines are paused", shown["waiting"][0]["why"])
        restarted.pause(False)
        self.assertTrue(restarted.run_next())

    def test_the_dashboards_switch(self):
        runner = self.runner()
        server = dashboard.serve(self.home, 0, runner.running, runner.decide, runner.pause)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        address = f"localhost:{server.server_address[1]}"

        def post(path, origin=f"http://{address}"):
            request = urllib.request.Request(f"http://{address}{path}", b"{}", method="POST",
                                             headers={"Origin": origin, "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(request) as response:
                    return response.status
            except urllib.error.HTTPError as error:
                error.close()
                return error.code

        self.assertEqual(403, post("/api/pause", "http://elsewhere.example"))
        self.assertFalse(jobs.paused(self.home))
        self.assertEqual(200, post("/api/pause"))
        self.assertTrue(jobs.paused(self.home))
        self.assertEqual(200, post("/api/resume"))
        self.assertFalse(jobs.paused(self.home))


class Slots(QueueCase):
    def setUp(self):
        super().setUp()
        self.queue(*(f"- [ ] [app] {name}" for name in ("one", "two", "three", "four")))
        self.agents = Builders()
        self.addCleanup(self.agents.go.set)

    def fill(self, runner):
        while runner.start_next():
            pass

    def test_three_jobs_run_at_once_and_the_rest_stay_lines(self):
        runner = self.runner(self.agents)
        self.fill(runner)
        until(lambda: self.agents.building == {"one", "two", "three"})
        self.assertEqual(3, len(runner.running()))
        self.assertIn("- [ ] [app] four", self.queue_text())
        self.assertNotIn("four", self.stages())
        self.agents.go.set()
        until(lambda: not runner.running())
        self.fill(runner)
        until(lambda: not runner.running())
        self.assertEqual(dict.fromkeys(("one", "two", "three", "four"), "ready"), self.stages())
        self.assertEqual(4, len(gitcmd.text(self.repo, "branch", "--list", "factory/*").splitlines()))

    def test_the_number_of_slots_is_a_setting(self):
        (self.home / "config.json").write_text(json.dumps({"jobs_at_once": 1}))
        runner = self.runner(self.agents)
        self.fill(runner)
        self.assertEqual(1, len(runner.running()))
        self.agents.go.set()
        until(lambda: not runner.running())  # or it would still be writing as the folder is removed

    def test_stopping_one_job_leaves_the_others(self):
        runner = self.runner(self.agents)
        self.fill(runner)
        until(lambda: len(self.agents.building) == 3)
        runner.decide("002-two", "stop")
        self.agents.go.set()
        until(lambda: not runner.running())
        self.assertEqual({"one": "ready", "two": "needs-human", "three": "ready"}, self.stages())

    def test_shutting_down_ends_every_job_where_it_is(self):
        runner = self.runner(self.agents)
        self.fill(runner)
        until(lambda: len(self.agents.building) == 3)
        self.agents.cut_off = True
        threading.Timer(0.3, self.agents.go.set).start()
        runner.shut_down()
        self.assertEqual(set(), runner.running())
        self.assertEqual(dict.fromkeys(("one", "two", "three"), "build"), self.stages())


if __name__ == "__main__":
    unittest.main()
