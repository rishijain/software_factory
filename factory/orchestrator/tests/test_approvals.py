"""Project setup and approval, with fake agents and sandboxes."""
import json
import unittest
import urllib.error
import urllib.request

from test_orchestrator import FactoryCase
from test_real_agents import RealParts

import approvals
import cli
import dashboard
import fakes
import gitcmd
import jobs
import onboarding
import sandboxes
import settings

OLD = 'job_hosts = ["rubygems.org:443"]\n'
NEW = 'job_hosts = ["rubygems.org:443", "example.org:443"]\n'
WORKFLOW = """name: CI
on:
  pull_request:
  push:
    branches: [main]
permissions:
  contents: read
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - run: bin/test
"""
DEPLOY = """on: [push]
jobs:
  ship:
    environment: production
    runs-on: self-hosted
    steps:
      - run: bin/deploy
        env:
          TOKEN: ${{ secrets.DEPLOY_TOKEN }}
          # ${{ secrets.COMMENTED_OUT }}
"""


class ApprovalCase(FactoryCase):
    def setUp(self):
        super().setUp()
        (self.home / "projects" / "app.toml").write_text(OLD)
        self.commit(".github/workflows/ci.yml", WORKFLOW)

    def commit(self, path, text):
        (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / path).write_text(text)
        gitcmd.git(self.repo, "add", "-A")
        gitcmd.git(self.repo, "commit", "-q", "-m", path)

    def build(self, **script):
        self.agents = fakes.FakeAgents({role.replace("_", "-"): results for role, results in script.items()})
        self.runner = cli.build_runner(self.home, self.agents, fakes.FakeSandboxes(), approve=True)
        self.approvals = self.runner.approvals
        return self.runner

    def approve(self):
        self.approvals.read_ci("app")
        self.runner.approve("app", self.approvals.proposal("app")["digest"])

    def job(self):
        return self.runner.store.all()[-1]


class Approval(ApprovalCase):
    def test_new_jobs_wait_for_approval_which_stores_what_was_shown(self):
        self.build()
        self.assertFalse(self.runner.run_next())
        self.approve()
        record = self.approvals.record("app")
        self.assertEqual(OLD, record["toml"])
        self.assertEqual([".github/workflows/ci.yml"], list(record["ci"]))
        self.assertTrue(self.runner.run_next())
        self.assertEqual(("ready", OLD), (self.job()["stage"], self.job()["declaration"]))

    def test_a_version_the_engineer_has_not_seen_is_refused(self):
        self.build()
        self.approvals.read_ci("app")
        digest = self.approvals.proposal("app")["digest"]
        (self.home / "projects" / "app.toml").write_text(NEW)
        with self.assertRaisesRegex(jobs.Refused, "changed since"):
            self.runner.approve("app", digest)
        self.assertIsNone(self.approvals.record("app"))

    def test_an_invalid_declaration_cannot_be_approved(self):
        (self.home / "projects" / "app.toml").write_text('job_hosts = ["*.com:443"]\n')
        self.build()
        with self.assertRaisesRegex(jobs.Refused, "not a host"):
            self.approve()

    def test_after_a_declaration_change_new_jobs_wait_and_running_ones_keep_theirs(self):
        def change():
            (self.home / "projects" / "app.toml").write_text(NEW)

        self.build(spec_writer=[change])
        self.approve()
        self.assertTrue(self.runner.run_next())
        self.assertEqual(("ready", OLD), (self.job()["stage"], self.job()["declaration"]))
        self.queue("- [ ] [app] Another")
        self.assertFalse(self.runner.run_next())
        self.assertEqual("declaration", self.approvals.lapsed("app"))
        # a job answered meanwhile carries on with the approved version
        self.runner.decide(self.job()["id"], "request-changes", "More")
        self.assertTrue(self.runner.run_next())
        self.assertEqual(OLD, self.job()["declaration"])
        self.approve()
        self.assertTrue(self.runner.run_next())
        self.assertEqual(("Another", NEW), (self.job()["title"], self.job()["declaration"]))

    def test_after_a_ci_change_nothing_is_pushed_until_approved_again(self):
        self.build(spec_writer=[lambda: self.commit(".github/workflows/ci.yml", WORKFLOW + "# more\n")])
        self.approve()
        self.runner.run_next()
        job = self.job()
        self.assertEqual(("needs-human", "ci-changed"), (job["stage"], job["reason"]), job["note"])
        self.assertEqual("", gitcmd.text(self.repo, "branch", "--list", "factory/*"))
        self.assertEqual("ci", self.approvals.lapsed("app"))
        self.assertFalse(self.approvals.holds("app"))
        self.approve()
        self.runner.decide(job["id"], "retry")
        self.runner.run_next()
        job = self.job()
        self.assertEqual("ready", job["stage"], job["note"])
        # on the latest base, so that the branch has the approved workflows
        self.assertEqual("", gitcmd.text(self.repo, "diff", "main", job["branch"], "--", ".github"))

    def test_other_files_under_github_do_not_lapse_the_approval(self):
        self.build()
        self.approve()
        self.commit(".github/CODEOWNERS", "* @someone\n")
        self.assertFalse(self.approvals.ci_changed("app"))

    def test_what_ci_exposes(self):
        self.commit(".github/workflows/deploy.yml", DEPLOY)
        self.commit(".circleci/config.yml", "version: 2\n")
        self.build()
        said = "\n".join(self.approvals.read_ci("app")["exposure"])
        self.assertIn("ci.yml: runs for factory/ branches or their pull requests (pull_request, push", said)
        self.assertIn("token permissions: contents: read", said)
        self.assertIn("secrets: DEPLOY_TOKEN", said)
        self.assertNotIn("COMMENTED_OUT", said)
        self.assertIn("environments: production", said)
        self.assertIn("self-hosted", said)
        self.assertEqual(1, said.count("WARNING"))
        self.assertIn(".circleci/config.yml: not analysed", said)

    def test_inherited_secrets_and_other_triggers(self):
        said = "\n".join(approvals._workflow("w.yml", "on:\n  schedule:\n    - cron: '0 0 * * *'\njobs:\n  a:\n"
                                             "    uses: o/r/.github/workflows/x.yml@v1\n    secrets: inherit\n"))
        self.assertIn("not triggered by a factory/ branch (schedule)", said)
        self.assertIn("secrets: ALL of them", said)


class Verification(ApprovalCase):
    RESULT = {"project_md": "# app\n\n`bin/test` # verified\n", "toml": "", "unknowns": ["lint fails"],
              "not_run": ["test/payments_test.rb: needs a Stripe key"]}

    def test_commands_are_verified_after_approval_and_once(self):
        self.build(repo_scout=[self.RESULT])
        self.assertFalse(self.runner.verify_next())
        self.approve()
        self.assertTrue(self.runner.verify_next())
        self.assertIn("# verified", (self.home / "projects" / "app.md").read_text())
        record = self.approvals.record("app")
        self.assertEqual((True, self.RESULT["not_run"]), (record["verified"]["ok"], record["not_run"]))
        self.assertEqual(OLD, (self.home / "projects" / "app.toml").read_text())
        self.assertFalse(self.runner.verify_next())
        self.assertEqual(set(), self.runner.running())

    def test_a_verification_that_fails_is_recorded(self):
        self.build(repo_scout=[RuntimeError("no"), RuntimeError("still no")])
        self.approve()
        self.runner.verify_next()
        self.assertFalse(self.approvals.record("app")["verified"]["ok"])
        self.assertFalse(self.runner.verify_next())


class Init(ApprovalCase):
    def test_init_registers_proposes_and_leaves_approval_to_the_engineer(self):
        (self.home / "projects.json").write_text(json.dumps({"_comment": "c", "example-app": {"path": "/x"}}))
        (self.home / "projects" / "app.toml").unlink()
        self.build()
        found = onboarding.propose(self.home, "app", self.repo, self.agents, self.runner.sandboxes,
                                   self.runner.publisher, self.approvals)
        self.assertEqual({"path": str(self.repo), "base_branch": "main"}, found["facts"])
        self.assertEqual(["_comment", "app"], list(json.loads((self.home / "projects.json").read_text())))
        self.assertIn("fake scout", (self.home / "projects" / "app.md").read_text())
        self.assertEqual("new", self.approvals.lapsed("app"))
        self.assertTrue(self.approvals.proposal("app")["exposure"])
        self.assertEqual(b"propose\n", self.agents.calls[-1][2]["files"]["mode.txt"])
        self.assertFalse(self.agents.calls[-1][1].path.exists())

    def test_a_proposal_with_a_bad_declaration_is_not_kept(self):
        bad = {"project_md": "# app", "toml": 'job_hosts = ["api.anthropic.com:443"]', "unknowns": [], "not_run": []}
        self.build(repo_scout=[bad, bad])
        with self.assertRaisesRegex(onboarding.InitError, "failed twice"):
            onboarding.propose(self.home, "app", None, self.agents, self.runner.sandboxes, self.runner.publisher,
                               self.approvals)
        self.assertEqual(OLD, (self.home / "projects" / "app.toml").read_text())


class Page(ApprovalCase):
    def setUp(self):
        super().setUp()
        self.build()
        self.approvals.read_ci("app")
        server = dashboard.serve(self.home, 0, self.runner.running, approvals=self.approvals,
                                 approve=self.runner.approve)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.origin = f"http://127.0.0.1:{server.server_address[1]}"

    def get(self, path):
        with urllib.request.urlopen(self.origin + path) as response:
            return json.load(response)

    def post(self, path, body):
        request = urllib.request.Request(self.origin + path, json.dumps(body).encode(),
                                         {"Origin": self.origin, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request) as response:
                return response.status
        except urllib.error.HTTPError as error:
            with error:
                return error.code

    def test_the_engineer_sees_and_approves_a_project(self):
        state = self.get("/api/state")
        self.assertEqual("approval", state["projects"][0]["status"])
        self.assertEqual("its project needs your approval", state["waiting"][0]["why"])
        shown = self.get("/api/projects/app")
        self.assertEqual(OLD, shown["toml"])
        self.assertIn("ci.yml", shown["exposure"][0])
        self.assertEqual(409, self.post("/api/projects/app/approve", {"digest": "stale"}))
        self.assertEqual(200, self.post("/api/projects/app/approve", {"digest": shown["digest"]}))
        self.assertEqual("its commands are waiting to be verified", self.get("/api/state")["projects"][0]["note"])


class Scout(RealParts):
    """The scout through the real agent-calling and sandbox code."""

    def test_the_scout_runs_in_a_sandbox_that_reaches_only_claude(self):
        self.sbx.scripts["repo-scout"] = [{"project_md": "# app", "toml": OLD, "unknowns": [], "not_run": []}]
        (self.home / "projects" / "_template.toml").write_text(OLD)
        runner = cli.build_runner(self.home, cli.agents.RealAgents(self.home, settings.load(self.home)),
                                  sandboxes.SbxSandboxes(self.home, self.sbx, "6g"), approve=True)
        boxes = []
        create = self.sbx.create
        self.sbx.create = lambda name, *a, **k: (create(name, *a, **k), boxes.append(self.sbx.boxes[name]))
        onboarding.propose(self.home, "app", None, runner.agents, runner.sandboxes, runner.publisher,
                           runner.approvals, base_template=lambda: "factory-base:abc")
        self.assertEqual([("factory-base:abc", ["api.anthropic.com:443"])],
                         [(box["template"], box["hosts"]) for box in boxes])
        call, = self.calls("repo-scout")
        self.assertEqual({"mode.txt", "template.toml", "project.md", "project.toml"}, set(call["inputs"]))
        self.assertTrue(list((self.home / "approvals" / "logs" / "app").glob("repo-scout-*.jsonl")))
        self.assertEqual({}, self.sbx.boxes)


del RealParts  # its own tests run from its own file

if __name__ == "__main__":
    unittest.main()
