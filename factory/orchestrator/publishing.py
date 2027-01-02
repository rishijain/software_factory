"""Publishing, from the orchestrator's own clones.

A project on GitHub is cloned from GitHub and published as a pull request; no git runs in the engineer's
working copy. Without GitHub, the factory/ branch is added to the engineer's repo, and only the merge is left.
Nothing is ever merged into a base branch or force-pushed.
"""
import os
import re
import tempfile
import threading
from pathlib import Path

import approvals
import gitcmd
import github as hub
import guards
import sandboxes
import source


class PublishError(RuntimeError):
    pass


_clones = threading.Lock()  # jobs of one project share a clone, and git can't fetch into it twice at once


def origin_url(path):
    """The URL of a repo's origin, read from its settings file so that no git runs there. None if it has none."""
    try:
        text = (Path(path) / ".git" / "config").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    url, ours = None, False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            ours = line == '[remote "origin"]'
        elif ours and (match := re.match(r"url\s*=\s*(.+)", line)):
            url = match[1].strip().strip('"')
    return url


def github_repo(facts):
    """owner/repo of a registered project that is on GitHub, else None."""
    url = origin_url(facts["path"])
    repo = hub.slug(url) or facts.get("github")
    if not repo and url and "github.com" in url:
        raise PublishError("can't tell which GitHub repository this is: set \"github\" in factory/projects.json")
    return repo or None


def section(text, heading):
    match = re.search(rf"^## {heading}\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return match[1].strip() if match else ""


def red_list(names):
    """Check names for GitHub's markdown, as code so that none of it is read as anything else."""
    return "".join(f"- `{name.replace('`', '')}`\n" for name in names)


class Publisher:
    def __init__(self, home, github=None):
        self.home = home
        self.github = github  # none: pull requests are never opened, as with fake agents

    def prepare(self, project):
        """Bring the orchestrator's clone up to date. Returns its path and the base commit."""
        with _clones:
            return self._prepare(source.projects(self.home)[project], project)

    def _remote(self, facts):
        """(URL, git settings) to reach a GitHub project's repository, or (None, ()) for any other."""
        repo = github_repo(facts)
        if not repo:
            return None, ()
        url = (self.github.remote if self.github else hub.remote)(repo, origin_url(facts["path"]))
        # lets git use gh's sign-in over HTTPS
        settings = ("credential.helper=!gh auth git-credential",) if url.startswith("https://github.com/") else ()
        return url, settings

    def _prepare(self, facts, project):
        clone = self.home / "clones" / project
        url, settings = self._remote(facts)
        if not clone.is_dir():
            clone.parent.mkdir(exist_ok=True)
            how = () if url else ("--no-hardlinks",)
            gitcmd.git(clone.parent, "clone", "-q", *how, url or facts["path"], project, config=settings)
        gitcmd.git(clone, "remote", "set-url", "origin", url or facts["path"])
        gitcmd.git(clone, "fetch", "-q", "--prune", "origin", config=settings)
        return clone, gitcmd.text(clone, "rev-parse", f"origin/{facts.get('base_branch', 'main')}^{{commit}}")

    def repo(self, project):
        """owner/repo if CI results can be read for this project, else None."""
        return github_repo(source.projects(self.home)[project]) if self.github else None

    def rebase(self, clone, base, patch, onto):
        """The change made on `base`, as a patch on `onto`, and the files where the two conflict.

        A conflicting file is in the patch with git's conflict markers, for the builder to settle.
        """
        with _clones:
            if not patch:
                return b"", []
            ours = gitcmd.text(clone, "commit-tree", self._tree(clone, base, patch), "-p", base, "-m", "the change")
            try:
                merged = gitcmd.git(clone, "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z",
                                    f"--merge-base={base}", onto, ours)
            except gitcmd.GitError as error:
                if error.status != 1:  # 1: merged, with conflicts
                    raise
                merged = error.output
            tree, *conflicted = [part.decode(errors="replace") for part in merged.split(b"\0") if part]
            return gitcmd.git(clone, "diff-tree", "-p", *sandboxes.PATCH[2:], onto, tree), conflicted

    def diff(self, clone, base, commit):
        """What a track has changed from `base` to `commit`, as a patch."""
        with _clones:
            return gitcmd.git(clone, "diff-tree", "-p", *sandboxes.PATCH[2:], base, commit)

    def free_branch(self, clone, name):
        """`name`, or the first of name-2, name-3, … that holds nothing yet, here or on the remote."""
        with _clones:
            branch, number = name, 1
            while gitcmd.text(clone, "for-each-ref", f"refs/heads/{branch}", f"refs/remotes/origin/{branch}"):
                number += 1
                branch = f"{name}-{number}"
            return branch

    def _tree(self, clone, base, patch):
        with tempfile.TemporaryDirectory() as scratch:  # a private index: nothing is checked out
            env = {"GIT_INDEX_FILE": os.path.join(scratch, "index")}
            gitcmd.git(clone, "read-tree", base, env=env)
            gitcmd.git(clone, "apply", "--cached", "--binary", "--whitespace=nowarn", stdin=patch, env=env)
            return gitcmd.text(clone, "write-tree", env=env)

    def publish(self, job, patch, message, track=None):
        """Returns what to record on the job. A job published before gets a new commit on top of that one.
        `track`, for a job of one: {"name", "title", "done": its jobs on this branch, "left": subtasks to come}.

        If its pull request is over already, nothing is pushed and only "pr_state" comes back.
        Safe to run again after a failure part way.
        """
        facts = source.projects(self.home)[job["project"]]
        repo = github_repo(facts)
        if repo and not self.github:
            raise PublishError("fake agents and sandboxes don't publish to GitHub")
        if job.get("pr_url"):
            state = self.github.state(job["pr_url"])
            if state != "open":
                return {"pr_state": state}
        with _clones:
            clone, commit = self._commit(job, patch, message)
            branch = f"refs/heads/{job['branch']}"
            # Never forced: a branch that holds something else is left as it is, and publishing fails.
            if repo:
                url, settings = self._remote(facts)
                gitcmd.git(clone, "push", "-q", url, f"{branch}:{branch}", config=settings)
            else:
                gitcmd.git(facts["path"], "fetch", "--no-tags", str(clone), f"{branch}:{branch}")
        if not repo:
            return {"commit": commit}
        url, warning = self._pull_request(repo, facts, job, message, track)
        # which failing base checks the pull request's text names, so that later ones can be added
        named = {} if job.get("pr_url") else {"named_red": job.get("base_red", [])}
        return {"commit": commit, "pr_url": url, "pr_warning": warning, **named}

    def _commit(self, job, patch, message):
        clone = self.home / "clones" / job["project"]
        if not patch:
            if job.get("commit") and job["commit"] == job["base_commit"]:
                return clone, job["commit"]  # a rework on top of its track that found nothing to change
            raise PublishError("there is no change to commit")
        clone, branch = self.home / "clones" / job["project"], f"refs/heads/{job['branch']}"
        if guards.inspect(clone, job["base_commit"], patch).ci:
            raise PublishError("the change touches CI config, which the factory never pushes")
        tree = self._tree(clone, job["base_commit"], patch)
        parents = [job.get("commit") or job["base_commit"]]
        if job.get("commit"):
            try:
                gitcmd.git(clone, "merge-base", "--is-ancestor", job["base_commit"], job["commit"])
            except gitcmd.GitError:  # moved onto a newer base: a merge commit, so that nothing is forced
                parents.append(job["base_commit"])
            else:
                if tree == gitcmd.text(clone, "rev-parse", f"{job['commit']}^{{tree}}"):
                    return clone, job["commit"]  # published already: nothing to add
        try:  # made by an attempt that failed later on: use it again, or the push would not be a fast-forward
            made = gitcmd.text(clone, "rev-parse", "--verify", "-q", f"{branch}^{{commit}}")
            if gitcmd.text(clone, "rev-parse", f"{made}^{{tree}}", f"{made}^@").split() == [tree, *parents]:
                return clone, made
        except gitcmd.GitError:
            pass
        commit = gitcmd.text(clone, "commit-tree", tree, *(x for parent in parents for x in ("-p", parent)),
                             "-m", message)
        gitcmd.git(clone, "update-ref", branch, commit)
        return clone, commit

    def _pull_request(self, repo, facts, job, title, track=None):
        """The url of the job's pull request, opening it if there is none, and a warning about screenshots
        or, for a track, about its description."""
        folder = self.home / "jobs" / job["id"]
        shots = sorted((folder / "screenshots").glob("*.png"))
        url = job.get("pr_url")
        warning = None
        if url:
            said = f"Screenshots: {job['id']}." if track else "Screenshots after the latest changes."
            warning = self.github.comment(url, said, shots) if shots else None
        else:
            url = self.github.find(repo, job["branch"])
            if url and not track:
                return url, None
        if url:
            if track:
                warning = self.github.edit(url, self._track_body(job, track)) or warning
            return url, warning
        if track:
            title, body = track["title"], self._track_body(job, track)
        else:
            body = (f"Factory job `{job['id']}` ({job.get('decision') or 'ready'}).\n\n"
                    f"## Request\n{job.get('feature', '')}\n\n## Review notes\n{self._why(job)}\n")
        approved = approvals.Approvals(self.home).record(job["project"])
        if approved and approved["not_run"]:
            body += f"\n## Tests not run (they need a real key)\n{red_list(approved['not_run'])}"
        if job.get("base_red"):
            body += f"\n## Already failing on the base branch\n{red_list(job['base_red'])}"
        return self.github.create(repo, facts.get("base_branch", "main"), job["branch"], title, body, shots)

    def _why(self, job):
        decision = self.home / "jobs" / job["id"] / "decision.md"
        return section(decision.read_text(encoding="utf-8"), "Why") if decision.is_file() else ""

    def _track_body(self, job, track):
        left, done = track["left"], track["done"]
        todo = f"**In progress: {left} subtask(s) still to come. Don't merge yet.**\n\n" if left else ""
        return (f"Factory track `{track['name']}`: {track['title']}\n\n{todo}## Subtasks done\n"
                + "".join(f"- `{one['id']}` ({one.get('decision') or 'ready'}): {one.get('feature', '')}\n"
                          for one in done)
                + "".join(f"\n## Review notes: {one['id']}\n{self._why(one)}\n" for one in done))

    def merged(self, job):
        """For a project without GitHub: whether the job's commit is in the base branch."""
        clone, base = self.prepare(job["project"])
        try:
            gitcmd.git(clone, "merge-base", "--is-ancestor", job["commit"], base)
        except gitcmd.GitError:
            return False
        return True
