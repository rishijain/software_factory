"""The real sandbox and agent-calling code, with a stand-in for the `sbx` command.

The stand-in runs each command on this machine, moves /tmp/factory to a folder of its own, and answers
`claude` with a scripted result.
"""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_orchestrator import CHANGES, ESCALATE, FactoryCase

import cli
import gitcmd
import sandboxes
import sbx
import settings
import templates

PNG = b"\x89PNG\r\n\x1a\nnot really"


SOURCE = "/run/sandbox/source"


class StandIn:
    def __init__(self, root):
        self.root = Path(root)
        self.boxes, self.calls, self.log, self.scripts = {}, [], [], {}
        self.allowed, self.secrets = [], {"CLAUDE_CODE_OAUTH_TOKEN"}

    def hosts_allowed_by_default(self):
        return self.allowed

    def has_secret(self, env, host):
        return env in self.secrets

    def create(self, name, template, memory, clone=None, log=None):
        box = self.root / name
        box.mkdir()
        gitcmd.git(box, "clone", "-q", "--no-hardlinks", clone, "repo")
        # As with real sbx: `origin` in the sandbox is the repo's own origin, which may not be reachable
        # from inside. The repo itself is mounted at sandboxes.SOURCE.
        gitcmd.git(box / "repo", "remote", "set-url", "origin", "https://unreachable.invalid/app.git")
        self.boxes[name] = {"clone": clone, "template": template, "hosts": [], "running": True}

    def allow(self, name, hosts, log=None):
        self.boxes[name]["hosts"] += hosts

    def start_services(self, name, services, log=None):
        self.log.append(("start", name, tuple(services)))
        self.boxes[name]["running"] = True

    def stop(self, name):
        self.log.append(("stop", name))
        self.boxes[name]["running"] = False

    def remove(self, name, log=None):
        self.log.append(("remove", name))
        self.boxes.pop(name, None)
        shutil.rmtree(self.root / name, ignore_errors=True)

    def read(self, name, *command, stdin=b"", env=None, workdir=None, timeout=0, limit=0):
        box = self.boxes[name]
        here = lambda text: str(text).replace(sandboxes.SCRATCH, str(self.root / name / "scratch")) \
            .replace(box["clone"], str(self.root / name / "repo")).replace(SOURCE, box["clone"])
        if "claude" in command:
            return self.claude(name, list(command), env, here)
        if command[0] == "find" or "find " in " ".join(map(str, command[:3])):  # macOS find has no -printf
            folder = Path(here(command[-1]))
            folder.mkdir(parents=True, exist_ok=True)
            return b"".join(f"{f.stat().st_size} {f.name}\0".encode() for f in folder.iterdir()
                            if f.is_file() and not f.is_symlink())
        done = subprocess.run([here(part) for part in command], input=stdin, capture_output=True)
        if done.returncode:
            raise sbx.SbxError(done.stderr.decode())
        return done.stdout

    def claude(self, name, command, env, here):
        flag = lambda wanted: command[command.index(wanted) + 1]
        role = flag("--agent")
        scratch = Path(here(sandboxes.SCRATCH))
        call = {"role": role, "box": name, "command": command, "env": env,
                "inputs": {f.relative_to(scratch / role).as_posix(): f.read_bytes()
                           for f in (scratch / role).rglob("*") if f.is_file()},
                "diff": gitcmd.text(here(self.boxes[name]["clone"]), "diff", "--cached", "--name-only"),
                "running": [each for each, box in self.boxes.items() if box["running"]]}
        self.calls.append(call)
        if self.scripts.get(role):
            scripted = self.scripts[role].pop(0)
            if isinstance(scripted, Exception):
                raise scripted
            if callable(scripted):
                scripted = scripted()
        else:
            scripted = None
        if role == "builder":
            repo = Path(here(self.boxes[name]["clone"]))
            (repo / "made.bin").write_bytes(b"\0\1binary" + str(len(self.calls)).encode())
            gitcmd.git(repo, "add", "-A")
            shots = scratch / "screenshots"
            (shots / "home-page.png").write_bytes(PNG)
            (shots / "Bad Name.png").write_bytes(PNG)
            if not (shots / "link.png").is_symlink():
                (shots / "link.png").symlink_to("/etc/hosts")
        structured = scripted or (
            {"verdict": "PASS", "findings": [], "verified": ["read it"]} if role.startswith("reviewer-") else
            {"decision": "APPROVE", "why": ["fine"], "for_human": "", "commit_message": "Do it"}
            if role == "approver" else {"report": f"from {role}", "not_this_change": ""})
        events = [{"type": "system"}, {"type": "result", "is_error": False, "session_id": f"s{len(self.calls)}",
                                       "structured_output": structured}]
        if structured == "no-result":
            del events[-1]["structured_output"]
        return "\n".join(map(json.dumps, events)).encode()


class Ready(templates.Templates):
    def __init__(self):
        pass

    def ensure(self, project):
        return "factory-p-app:abc"


class RealParts(FactoryCase):
    def setUp(self):
        super().setUp()
        (self.home / "projects" / "app.toml").write_text(
            'services = ["postgres"]\njob_hosts = ["rubygems.org:443"]\n[env]\nRAILS_ENV = "test"\n')
        (self.home / "policy.md").write_text("policy\n")
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.sbx = StandIn(scratch.name)

    def run_job(self):
        loaded = settings.load(self.home)
        runner = self.runner = cli.build_runner(self.home, cli.agents.RealAgents(self.home, loaded),
                                  sandboxes.SbxSandboxes(self.home, self.sbx, "6g"), templates=Ready())
        self.created = []
        create = self.sbx.create
        self.sbx.create = lambda name, *a, **k: (create(name, *a, **k),
                                                 self.created.append((name, self.sbx.boxes[name])))
        self.assertTrue(runner.run_next())
        return runner.store.all()[-1]

    def calls(self, role):
        return [call for call in self.sbx.calls if call["role"] == role]

    def test_a_job_reaches_ready(self):
        self.sbx.scripts["reviewer-code"] = [CHANGES]
        job = self.run_job()
        self.assertEqual(("ready", 2), (job["stage"], job["round"]), job["note"])
        # builder, two rounds of reviewers, approver
        self.assertEqual(4, len(self.created))
        for name, box in self.created:
            self.assertEqual("factory-p-app:abc", box["template"])
            self.assertEqual(["rubygems.org:443", "api.anthropic.com:443"], box["hosts"])
        self.assertEqual({}, self.sbx.boxes)
        self.assertTrue(all(len(call["running"]) == 1 for call in self.sbx.calls))

        first, second = self.calls("builder")
        self.assertEqual(first["box"], second["box"])
        self.assertNotIn("--resume", first["command"])
        self.assertEqual("s2", second["command"][second["command"].index("--resume") + 1])
        self.assertIn(("start", first["box"], ("postgres",)), self.sbx.log[self.sbx.log.index(("stop", first["box"])):])
        self.assertEqual({"RAILS_ENV": "test"}, first["env"])
        self.assertIn(b"from spec-writer", first["inputs"]["spec.md"])
        self.assertIn(b"VERDICT: CHANGES", second["inputs"]["round-1/review-code.md"])
        self.assertIn("screenshot.py", first["inputs"])

        for call in self.calls("reviewer-ui") + self.calls("approver"):
            self.assertEqual("made.bin", call["diff"])
            self.assertEqual(PNG, call["inputs"]["screenshots/home-page.png"])
        self.assertNotIn("round-2/review-code.md", self.calls("reviewer-ui")[1]["inputs"])
        self.assertIn("round-2/review-code.md", self.calls("approver")[0]["inputs"])

        command = self.calls("reviewer-code")[0]["command"]
        definition = json.loads(command[command.index("--agents") + 1])["reviewer-code"]
        self.assertIn("StructuredOutput", definition["tools"])
        self.assertEqual("Read,Grep,Glob,Bash,Write", command[command.index("--tools") + 1])
        self.assertIn("--strict-mcp-config", command)
        self.assertIn("ANTHROPIC_API_KEY", command)  # unset, on the subscription
        self.assertEqual(["home-page.png"],
                         [f.name for f in (self.home / "jobs" / job["id"] / "screenshots").iterdir()])

    def test_stop_saves_the_builders_unstaged_work(self):
        def build_then_be_stopped():
            repo = self.sbx.root / self.sbx.calls[-1]["box"] / "repo"
            (repo / "half.txt").write_text("half done\n")
            self.runner.decide("001-add-a-thing", "stop")
            raise sbx.SbxError("killed")

        self.sbx.scripts["builder"] = [build_then_be_stopped]
        job = self.run_job()
        self.assertEqual("stopped", job["reason"], job["note"])
        self.assertIn("half.txt", (self.home / "jobs" / job["id"] / "change.patch").read_text())
        self.assertEqual({}, self.sbx.boxes)

    def test_escalation(self):
        self.sbx.scripts["approver"] = [ESCALATE]
        self.assertEqual("needs-human", self.run_job()["stage"])

    def test_no_structured_result_is_retried_with_a_fresh_session_then_needs_a_human(self):
        self.sbx.scripts["reviewer-code"] = [CHANGES]
        self.sbx.scripts["builder"] = [None, "no-result", "no-result"]
        job = self.run_job()
        self.assertEqual("needs-human", job["stage"])
        self.assertIn("build failed twice: builder returned no usable result", job["note"])
        _, resumed, fresh = self.calls("builder")
        self.assertIn("--resume", resumed["command"])
        self.assertNotIn("--resume", fresh["command"])

    def test_a_time_limit_stops_the_sandbox(self):
        self.sbx.scripts["spec-writer"] = [sbx.SbxTimeout("slow"), sbx.SbxTimeout("slow")]
        job = self.run_job()
        self.assertIn("spec failed twice: spec-writer took more than 20 minutes", job["note"])
        name = self.calls("spec-writer")[0]["box"]
        self.assertEqual(2, self.sbx.log.count(("stop", name)))

    def test_a_reviewer_stopped_by_anothers_time_limit_is_not_charged(self):
        loaded = settings.load(self.home)
        agents = cli.agents.RealAgents(self.home, loaded)
        box = sandboxes.SbxSandbox(self.sbx, "b", self.repo, gitcmd.text(self.repo, "rev-parse", "HEAD"),
                                   cli.sandboxes.declarations.load(self.home, "app"))
        outcomes = [sbx.SbxError("killed"), sbx.SbxError("killed"), {"ok": 1}]

        def run(*args):
            outcome = outcomes.pop(0)
            if isinstance(outcome, Exception):
                box.interruptions += 1
                raise outcome
            return outcome

        agents._run = run
        self.assertEqual({"ok": 1}, agents.run("reviewer-ux", box, {"job": {}}))

    def test_a_closed_sandbox_cannot_start_again(self):
        self.sbx.boxes["b"] = {"running": True}
        box = sandboxes.SbxSandbox(self.sbx, "b", self.repo, "x", None)
        box.close()
        with self.assertRaises(sbx.SbxError):
            box.read("true")

    def test_start_refuses_an_open_network_or_a_missing_credential(self):
        self.assertIsNone(cli.refusal(self.home, self.sbx))
        self.sbx.allowed = ["**"]
        self.assertIn("deny-all", cli.refusal(self.home, self.sbx))
        self.sbx.allowed, self.sbx.secrets = [], set()
        self.assertIn("set-custom", cli.refusal(self.home, self.sbx))
        (self.home / "config.json").write_text('{"credential": "api_key"}')
        self.assertIn("daily_usd_limit", cli.refusal(self.home, self.sbx))


if __name__ == "__main__":
    unittest.main()
