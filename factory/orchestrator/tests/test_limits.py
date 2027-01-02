"""Usage limits and spending caps. What a real limit looks like when it ends a run has not been seen yet, so
the runs that end on one are made up, after the `rate_limit_event` lines real runs do write."""
import json
import threading
import time
import unittest
import unittest.mock

from test_orchestrator import ESCALATE, FactoryCase
from test_queue import Builders, until
from test_real_agents import Ready, StandIn

import agents
import cli
import dashboard
import fakes
import limits
import sandboxes
import sbx
import settings

JOB = "001-add-a-thing"
WEEK = 7 * 24 * 3600


class Waits(FactoryCase):
    def setUp(self):
        super().setUp()
        self.provider = fakes.FakeSandboxes()
        self.agents = fakes.FakeAgents()
        self.start()

    def start(self):
        self.runner = cli.build_runner(self.home, self.agents, self.provider)

    def job(self, job_id=JOB):
        return self.runner.store.load(job_id)

    def roles(self):
        return [role for role, _, _ in self.agents.calls]

    def run_next(self, **script):
        self.agents.calls = []
        self.agents.script = {role.replace("_", "-"): results for role, results in script.items()}
        self.assertTrue(self.runner.run_next())
        return self.job()

    def reset(self):
        """As if the limit has reset."""
        (self.home / "limits.json").unlink()

    def test_a_usage_limit_saves_the_work_and_resumes_after_the_reset(self):
        def half_done():
            (self.agents.calls[-1][1].path / "half.txt").write_text("half\n")
            raise limits.LimitReached(time.time() + WEEK)

        job = self.run_next(builder=[half_done])
        self.assertEqual(("queued", "build", None), (job["stage"], job["next"], job["reason"]))
        self.assertIn("usage limit", job["note"])
        self.assertIn("half.txt", self.file(job, "change.patch"))
        self.assertFalse(self.agents.calls[-1][1].path.exists())  # the sandbox is removed
        self.assertNotIn("crashes", job)

        self.queue(f"- [x] [app] Add a thing → {JOB}", "- [ ] [app] Another")
        self.start()  # the wait outlasts a restart
        self.assertFalse(self.runner.run_next())
        state = dashboard.state(self.home, self.runner.running)
        self.assertGreater(state["limit"]["until"], time.time() + WEEK - 60)
        self.assertEqual("waiting for a limit to reset", state["waiting"][0]["why"])

        self.reset()
        self.assertEqual("ready", self.run_next()["stage"])
        self.assertEqual("builder", self.roles()[0])  # the spec is not written again

    def test_finished_reviews_are_kept(self):
        def others_done():
            until(lambda: list(self.job()["reviews"].values()).count("PASS") == 3)
            raise limits.LimitReached(time.time() + 600)

        job = self.run_next(reviewer_ui=[others_done])
        self.assertEqual(("queued", "review"), (job["stage"], job["next"]))
        self.reset()
        self.assertEqual("ready", self.run_next()["stage"])
        self.assertEqual(["reviewer-ui", "approver"], self.roles())

    def test_a_limit_ends_what_other_jobs_have_running(self):
        self.queue("- [ ] [app] One", "- [ ] [app] Two")
        builders = Builders()
        self.runner = cli.build_runner(self.home, builders, self.provider)
        self.assertTrue(self.runner.start_next())
        self.assertTrue(self.runner.start_next())
        until(lambda: len(builders.building) == 2)
        builders.cut_off = True  # as a builder dies whose sandbox is closed
        with self.runner._lock:
            first = next(iter(self.runner.slots))
        self.runner._limit_reached(limits.LimitReached(time.time() + 600), {"id": first})
        builders.go.set()
        until(lambda: not self.runner.running())
        self.assertEqual({("queued", "build")}, {(j["stage"], j["next"]) for j in self.runner.store.all()})

    def test_paid_usage_found_by_one_job_ends_the_others(self):
        self.queue("- [ ] [app] One", "- [ ] [app] Two")

        class Paid(Builders):
            def run(this, role, sandbox, inputs):
                result = super().run(role, sandbox, inputs)
                if role == "builder" and inputs["job"]["title"] == "One":
                    self.runner.limits.hit(time.time() + 600)  # as the real caller does on such a run
                    this.cut_off = True
                return result

        paid = Paid()
        self.runner = cli.build_runner(self.home, paid, self.provider)
        self.assertTrue(self.runner.start_next())
        self.assertTrue(self.runner.start_next())
        until(lambda: len(paid.building) == 2)
        cut = []
        with unittest.mock.patch.object(fakes.FakeSandbox, "close", lambda box: cut.append(box)):
            paid.go.set()
            until(lambda: not self.runner.running())
        self.assertTrue(cut)
        self.assertEqual({"queued"}, {job["stage"] for job in self.runner.store.all()})

    def test_after_a_warning_no_new_job_starts_but_jobs_carry_on(self):
        self.run_next(approver=[ESCALATE])
        self.queue(f"- [x] [app] Add a thing → {JOB}", "- [ ] [app] Another")
        self.runner.limits.warn(time.time() + 600)
        self.runner.decide(JOB, "request-changes", "more")
        self.assertEqual("ready", self.run_next()["stage"])
        self.assertFalse(self.runner.run_next())
        self.assertIsNotNone(dashboard.state(self.home, self.runner.running)["limit_near"])
        self.reset()
        self.assertTrue(self.runner.run_next())

    def test_publishing_carries_on_during_a_wait(self):
        self.run_next(approver=[ESCALATE])
        self.runner.limits.hit(time.time() + 600)
        self.runner.decide(JOB, "approve")
        self.assertEqual("ready", self.run_next()["stage"])
        self.assertEqual([], self.roles())

    def test_a_run_that_hits_its_cap_goes_to_the_engineer_at_once(self):
        job = self.run_next(builder=[agents.RunCapReached("builder reached the cap")])
        self.assertEqual(("needs-human", "spending-cap"), (job["stage"], job["reason"]))
        self.assertEqual(["spec-writer", "builder"], self.roles())
        self.runner.decide(JOB, "retry")
        self.assertEqual("ready", self.run_next()["stage"])


def event(status="allowed", resets=None, **more):
    return {"type": "rate_limit_event",
            "rate_limit_info": {"status": status, "resetsAt": resets or int(time.time()) + 600,
                                "rateLimitType": "five_hour", "isUsingOverage": False, **more}}


def result(is_error=False, **more):
    return {"type": "result", "is_error": is_error, **more}


def output(*events):
    return "\n".join(map(json.dumps, events)).encode()


class Said(StandIn):
    """A stand-in whose runs can end with any output."""

    def __init__(self, root):
        super().__init__(root)
        self.ends = {}  # role -> [(events, exit code)]
        self.extra = {}  # role -> events added to a run that succeeds

    def claude(self, name, command, env, here):
        role = command[command.index("--agent") + 1]
        if self.ends.get(role):
            events, code = self.ends[role].pop(0)
            self.calls.append({"role": role, "box": name, "command": command})
            if code:
                failure = sbx.SbxError(f"claude failed with exit {code}")
                failure.output = output(*events)
                raise failure
            return output(*events)
        said = super().claude(name, command, env, here)
        return said + b"\n" + output(*self.extra.pop(role)) if role in self.extra else said


class RealRuns(FactoryCase):
    def setUp(self):
        super().setUp()
        (self.home / "projects" / "app.toml").write_text('services = []\njob_hosts = []\n')
        (self.home / "policy.md").write_text("policy\n")
        self.sbx = Said(self.home.parent / "boxes")
        self.sbx.root.mkdir()

    def start(self, **config):
        (self.home / "config.json").write_text(json.dumps(config))
        loaded = settings.load(self.home)
        self.runner = cli.build_runner(self.home, agents.RealAgents(self.home, loaded),
                                       sandboxes.SbxSandboxes(self.home, self.sbx, "6g"), templates=Ready())

    def run_next(self):
        self.assertTrue(self.runner.run_next())
        return self.runner.store.all()[-1]

    def budgets(self):
        return [float(c["command"][c["command"].index("--max-budget-usd") + 1]) for c in self.sbx.calls]

    def test_a_run_ended_by_a_limit_is_recorded_and_waits_for_the_reset(self):
        resets = int(time.time()) + WEEK
        self.sbx.ends["spec-writer"] = [([event("rejected", resets),
                                          result(True, api_error_status=429, result="no")], 1)]
        self.start()
        job = self.run_next()
        self.assertEqual("queued", job["stage"], job["note"])
        self.assertEqual(resets, self.runner.limits.waiting()[1])
        self.assertEqual({}, self.sbx.boxes)
        self.assertEqual(1, len(self.sbx.calls))  # not retried, and no other credential tried
        recorded = json.loads((self.home / "limit-runs.jsonl").read_text())
        self.assertEqual("spec-writer", recorded["role"])

    def test_the_text_of_a_limit_is_enough_but_a_throttle_is_not_a_limit(self):
        text = output(result(True, result="You've hit your weekly limit · resets Monday"))
        self.assertIn("rejected", limits.signals(text))
        throttle = result(True, api_error_status=429,
                          result="Server is temporarily limiting requests (not your usage limit)")
        self.assertEqual({}, limits.signals(output(throttle)))
        self.assertIsNotNone(limits.worth_recording(output(throttle)))

    def test_a_reset_time_from_a_sandbox_is_not_taken_at_its_word(self):
        for given in (10 ** 12, -5, "soon", float("inf")):
            until_ = limits.signals(output(event("rejected", given), result(True)))["rejected"]
            self.assertTrue(time.time() < until_ <= time.time() + limits.LONGEST_WAIT + 1, given)

    def test_a_warning_and_a_start_on_paid_usage(self):
        self.sbx.extra["spec-writer"] = [event("allowed_warning"), result(structured_output={"report": "s"})]
        self.sbx.extra["builder"] = [event(isUsingOverage=True),
                                     result(structured_output={"report": "b", "not_this_change": ""})]
        self.start()
        job = self.run_next()
        self.assertIsNotNone(self.runner.limits.warning())
        self.assertEqual(("queued", "review"), (job["stage"], job["next"]), job["note"])  # the build is kept
        self.assertEqual(["spec-writer", "builder"], [c["role"] for c in self.sbx.calls])

    def test_the_daily_limit_waits_until_it_is_raised(self):
        self.sbx.extra["spec-writer"] = [result(structured_output={"report": "s"}, total_cost_usd=5.0)]
        self.start(credential="api_key", daily_usd_limit=5, run_usd_limit=2)
        job = self.run_next()
        self.assertEqual(("queued", "build"), (job["stage"], job["next"]), job["note"])
        self.assertIn("daily spending limit of $5.00", job["note"])
        self.assertEqual([2.0], self.budgets())
        self.assertFalse(self.runner.run_next())
        (self.home / "config.json").write_text(
            '{"credential": "api_key", "daily_usd_limit": 100, "run_usd_limit": 2}')
        self.assertIsNone(self.runner.limits.waiting())
        self.assertEqual("ready", self.run_next()["stage"])

    def test_a_run_is_never_given_more_than_the_day_has_left(self):
        over = result(True, subtype="error_max_budget_usd", total_cost_usd=0.5)
        self.sbx.ends["spec-writer"] = [([over], 1)]
        self.start(credential="api_key", daily_usd_limit=0.5, run_usd_limit=2)
        job = self.run_next()
        self.assertEqual([0.5], self.budgets())
        self.assertEqual("queued", job["stage"], job["note"])  # the day's limit, not the run's

    def test_a_run_at_its_own_cap_is_not_retried(self):
        over = result(True, subtype="error_max_budget_usd", total_cost_usd=2.01)
        self.sbx.ends["spec-writer"] = [([over], 1)]
        self.start(credential="api_key", daily_usd_limit=50, run_usd_limit=2)
        job = self.run_next()
        self.assertEqual(("needs-human", "spending-cap"), (job["stage"], job["reason"]), job["note"])
        self.assertEqual(1, len(self.sbx.calls))


class Money(FactoryCase):
    def limits(self):
        (self.home / "config.json").write_text(
            '{"credential": "api_key", "daily_usd_limit": 5, "run_usd_limit": 3}')
        return limits.Limits(self.home, settings.load(self.home))

    def test_runs_at_once_share_what_is_left(self):
        money = self.limits()
        never = lambda: False
        first, second = money.reserve(never), money.reserve(never)
        self.assertEqual((3, 2), (first[1], second[1]))
        third = []
        waiting = threading.Thread(target=lambda: third.append(money.reserve(never)), daemon=True)
        waiting.start()
        time.sleep(0.2)
        self.assertEqual([], third)
        money.settle(first[0], 1.0)
        waiting.join(5)
        self.assertEqual(2, third[0][1])
        self.assertIsNone(money.reserve(lambda: True))

    def test_a_run_with_no_known_cost_counts_as_all_it_was_given(self):
        money = self.limits()
        money.settle(money.reserve(lambda: False)[0])
        money.reserve(lambda: False)  # and the orchestrator dies
        self.limits().settle_left_over()
        self.assertIsNotNone(money.waiting())
        with self.assertRaises(limits.LimitReached):
            money.reserve(lambda: False)


if __name__ == "__main__":
    unittest.main()
