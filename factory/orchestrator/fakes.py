"""Stand-ins for agents, sandboxes and GitHub, so the whole job life can run without Claude, Docker or a network."""
import shutil
import tempfile
from pathlib import Path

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

    def recover(self, clone, job, name):
        found = Path(name)
        ours = found.name.startswith("factory-fake-") and found.is_dir()
        return FakeSandbox(found, job["base_commit"]) if ours else None

    def sweep(self, keep=()):
        pass  # a folder in the temporary directory is left to the system


class FakeGitHub:
    """Pull requests kept in memory. `repository` is a local bare repo that takes the place of github.com's."""

    def __init__(self, repository):
        self.repository = str(repository)
        self.pulls = {}  # url -> what was given, its state and its comments
        self.failures = []  # exceptions for the next calls to `create`
        self.results = {}  # commit -> its checks; none for a commit not listed
        self.logs = {}  # a check's link -> its failed log, or an exception to raise

    def remote(self, repo, origin):
        return self.repository

    def find(self, repo, branch):
        return next((url for url, pull in self.pulls.items()
                     if (pull["repo"], pull["branch"], pull["state"]) == (repo, branch, "open")), None)

    def create(self, repo, base, branch, title, body, shots):
        if self.failures:
            raise self.failures.pop(0)
        url = f"https://github.com/{repo}/pull/{len(self.pulls) + 1}"
        self.pulls[url] = {"repo": repo, "base": base, "branch": branch, "title": title, "body": body,
                           "shots": [path.name for path in shots], "state": "open", "comments": []}
        return url, None

    def comment(self, url, body, shots):
        self.pulls[url]["comments"].append((body, [path.name for path in shots]))

    def edit(self, url, body):
        self.pulls[url]["body"] = body

    def state(self, url):
        return self.pulls[url]["state"]

    def conflicting(self, url):
        return self.pulls[url].get("conflicting", False)

    def checks(self, repo, commit):
        return list(self.results.get(commit, []))

    def failed_log(self, link):
        log = self.logs.get(link)
        if isinstance(log, Exception):
            raise log
        return log

    def close(self, url):
        self.pulls[url]["state"] = "closed"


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
        if role == "repo-scout":
            project = inputs["job"]["project"]
            return {"project_md": f"# {project}\n\nWritten by the fake scout.\n", "toml": 'job_hosts = []\n',
                    "unknowns": [], "not_run": []}
        if role.startswith("reviewer-"):
            return _PASS
        if role == "approver":
            return {"decision": "APPROVE", "why": ["fake approval"], "for_human": "",
                    "commit_message": f"Fake change for {inputs['job']['id']}"}
        report = {"report": f"# {inputs['job']['title']}\n\nWritten by the fake {role}.\n"}
        return {**report, "not_this_change": ""} if role == "builder" else report
