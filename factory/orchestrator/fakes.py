"""Stand-ins for agents and sandboxes, so the whole job life can run without Claude or Docker."""
import shutil
import tempfile

import gitcmd
from sandboxes import Sandbox

_PASS = {"verdict": "PASS", "findings": [], "verified": ["fake review"]}


class FakeSandbox(Sandbox):
    def remove(self):
        shutil.rmtree(self.path, ignore_errors=True)


class FakeSandboxes:
    """Plain local clones. Nothing is confined, which is fine only because no real agent runs in them."""

    def create(self, clone, job):
        base_commit = job["base_commit"]
        path = tempfile.mkdtemp(prefix="factory-fake-")
        gitcmd.git(path, "clone", "-q", "--no-hardlinks", str(clone), ".")
        gitcmd.git(path, "checkout", "-q", "--detach", base_commit)
        return FakeSandbox(path, base_commit)


class FakeAgents:
    """Succeeds at everything, unless `script` gives a role a list of results to return in turn.

    A scripted result that is an exception is raised, and one that is a function is called for the result.
    """

    def __init__(self, script=None):
        self.script = {role: list(results) for role, results in (script or {}).items()}
        self.calls = []

    def run(self, role, sandbox, inputs):
        self.calls.append((role, sandbox, inputs))
        if role == "builder":
            job = inputs["job"]
            (sandbox.path / f"factory-fake-{job['id']}.txt").write_text(
                f"Made by the fake builder, round {job['round']}: {job['feature']}\n", encoding="utf-8")
            gitcmd.git(sandbox.path, "add", "-A")
        if self.script.get(role):
            result = self.script[role].pop(0)
            if isinstance(result, Exception):
                raise result
            if not callable(result):
                return result
            result()
        if role.startswith("reviewer-"):
            return _PASS
        if role == "approver":
            return {"decision": "APPROVE", "why": ["fake approval"], "for_human": "",
                    "commit_message": f"Fake change for {inputs['job']['id']}"}
        return {"report": f"# {inputs['job']['title']}\n\nWritten by the fake {role}.\n"}
