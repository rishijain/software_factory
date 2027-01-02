"""GitHub, through `gh`: pull requests and CI results. Pushing is git's job (publishing.py).

fakes.FakeGitHub stands in for it in tests.
"""
import json
import os
import re
import subprocess

URL = re.compile(r"^(?:https://(?:[^@/]+@)?github\.com/|git@github\.com:|ssh://git@github\.com/|"
                 r"ssh://git@ssh\.github\.com:443/)([^/]+/[^/]+?)(?:\.git)?/?$")
PR_URL = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")
ACTIONS_JOB = re.compile(r"^https://github\.com/([^/]+/[^/]+)/actions/runs/\d+/job/(\d+)")


class GitHubError(RuntimeError):
    def __init__(self, message, output=""):
        super().__init__(message)
        self.output = output


def slug(url):
    """owner/repo of a GitHub remote URL, else None."""
    match = URL.match(url or "")
    return match[1] if match else None


def remote(repo, origin):
    """Where to clone from and push to: the engineer's way in if it is this repo, else HTTPS.

    A password or token in the URL is left out, as a sandbox can read the clone's settings.
    """
    if origin and (slug(origin) or "").lower() == repo.lower():
        return re.sub(r"^https://[^@/]+@", "https://", origin)
    return f"https://github.com/{repo}.git"


def _gh(*args):
    env = {**os.environ, "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1"}
    try:
        done = subprocess.run(["gh", *args], env=env, capture_output=True, text=True, timeout=300,
                              stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise GitHubError(f"gh {args[0]} {args[1]}: {error}")
    if done.returncode:
        raise GitHubError(f"gh {args[0]} {args[1]}: {(done.stderr or done.stdout).strip()[-600:]}",
                          done.stdout.strip())
    return done.stdout.strip()


def repo_of(pull_request_url):
    """owner/repo of a pull request's URL."""
    return "/".join(pull_request_url.split("/")[3:5])


def _bucket(status, conclusion):
    """A check run as "pass", "fail", "pending", "cancel" or "skip"."""
    if status != "completed":
        return "pending"
    if conclusion in ("success", "neutral"):
        return "pass"
    if conclusion in ("skipped", "stale"):
        return "skip"
    return "cancel" if conclusion == "cancelled" else "fail"


def _attach(shots):
    """--attach arguments for screenshot files (gh takes at most 50)."""
    return [arg for path in shots[:50] for arg in ("--attach", f"{path}#{path.stem.replace('-', ' ')}")]


class GitHub:
    remote = staticmethod(remote)

    def find(self, repo, branch):
        """The url of the branch's open pull request, or None."""
        return _gh("pr", "list", "--repo", repo, "--head", branch, "--state", "open",
                   "--json", "url", "--jq", '.[0].url // ""') or None

    def create(self, repo, base, branch, title, body, shots):
        """Returns (url, warning). A screenshot that can't be uploaded never blocks the pull request."""
        args = ("pr", "create", "--repo", repo, "--base", base, "--head", branch, "--title", title, "--body", body)
        warning = None
        try:
            output = _gh(*args, *_attach(shots))
        except GitHubError as error:
            if not shots:
                raise
            if PR_URL.search(error.output):  # gh made it, but some uploads failed
                output, warning = error.output, f"some screenshots were not uploaded: {error}"
            else:
                output, warning = _gh(*args), f"screenshots were not uploaded: {error}"
        found = PR_URL.findall(output)
        if not found:
            raise GitHubError(f"gh pr create gave no pull request address: {output[-300:]}")
        return found[-1], warning

    def comment(self, url, body, shots):
        """Add screenshots to an open pull request. Returns a warning if that did not work."""
        try:
            _gh("pr", "comment", url, "--body", body, *_attach(shots))
        except GitHubError as error:
            return f"screenshots were not uploaded: {error}"
        return None

    def edit(self, url, body):
        """Replace a pull request's description. Returns a warning if that did not work."""
        try:
            _gh("pr", "edit", url, "--body", body)
        except GitHubError as error:
            return f"its description was not updated: {error}"
        return None

    def state(self, url):
        """"open", "merged" or "closed"."""
        return _gh("pr", "view", url, "--json", "state", "--jq", ".state").lower()

    def close(self, url):
        _gh("pr", "close", url)

    def conflicting(self, url):
        """Whether the pull request conflicts with its base, or None while GitHub is still working that out."""
        found = _gh("pr", "view", url, "--json", "mergeable", "--jq", ".mergeable")
        return {"CONFLICTING": True, "MERGEABLE": False}.get(found)

    def checks(self, repo, commit):
        """The CI results for exactly this commit: [{"name", "bucket", "link"}]."""
        def listed(path, jq):
            output = _gh("api", "--paginate", f"repos/{repo}/commits/{commit}/{path}?per_page=100", "--jq", jq)
            return [json.loads(line) for line in output.splitlines() if line.strip()]

        runs = [{"name": run["name"], "bucket": _bucket(run["status"], run["conclusion"]),
                 "link": run["html_url"] or ""}
                for run in listed("check-runs", ".check_runs[] | {name, status, conclusion, html_url}")]
        # services that report a commit status, not a check run
        states = {"success": "pass", "pending": "pending"}
        return runs + [{"name": status["context"], "bucket": states.get(status["state"], "fail"),
                        "link": status["target_url"] or ""}
                       for status in listed("status", ".statuses[] | {context, state, target_url}")]

    def failed_log(self, link):
        """The log of a check's failed steps, or None if it is not a GitHub Actions job."""
        match = ACTIONS_JOB.match(link)
        return _gh("run", "view", "--repo", match[1], "--job", match[2], "--log-failed") if match else None
