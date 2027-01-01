"""Publishing, from the orchestrator's own clones. This one is for projects without GitHub."""
import os
import tempfile
import threading

import gitcmd
import guards
import source


class PublishError(RuntimeError):
    pass


_clones = threading.Lock()  # jobs of one project share a clone, and git can't fetch into it twice at once


class LocalPublisher:
    """Commits the change in the orchestrator's clone and adds the factory/ branch to the engineer's repo."""

    def __init__(self, home):
        self.home = home

    def prepare(self, project):
        """Bring the orchestrator's clone up to date. Returns its path and the base commit."""
        with _clones:
            return self._prepare(project)

    def _prepare(self, project):
        facts = source.projects(self.home)[project]
        clone = self.home / "clones" / project
        if not clone.is_dir():
            clone.parent.mkdir(exist_ok=True)
            gitcmd.git(clone.parent, "clone", "-q", "--no-hardlinks", facts["path"], project)
        gitcmd.git(clone, "fetch", "-q", "--prune", "origin")
        return clone, gitcmd.text(clone, "rev-parse", f"origin/{facts.get('base_branch', 'main')}^{{commit}}")

    def publish(self, job, patch, message):
        """Returns the commit. A job published before gets a new commit on top of that one."""
        with _clones:
            return self._publish(job, patch, message)

    def _publish(self, job, patch, message):
        facts = source.projects(self.home)[job["project"]]
        if gitcmd.github_origin(facts["path"]):
            raise PublishError("publishing to GitHub is not built yet (ticket 09)")
        if not patch:
            raise PublishError("there is no change to commit")
        clone, branch = self.home / "clones" / job["project"], f"refs/heads/{job['branch']}"
        if guards.inspect(clone, job["base_commit"], patch).ci:
            raise PublishError("the change touches CI config, which the factory never pushes")
        with tempfile.TemporaryDirectory() as scratch:  # a private index: nothing is checked out
            env = {"GIT_INDEX_FILE": os.path.join(scratch, "index")}
            gitcmd.git(clone, "read-tree", job["base_commit"], env=env)
            gitcmd.git(clone, "apply", "--cached", "--binary", "--whitespace=nowarn", stdin=patch, env=env)
            tree = gitcmd.text(clone, "write-tree", env=env)
        commit = gitcmd.text(clone, "commit-tree", tree, "-p", job.get("commit") or job["base_commit"],
                              "-m", message)
        gitcmd.git(clone, "update-ref", branch, commit)
        # Never forced: an existing branch of the engineer's is left as it is, and publishing fails.
        gitcmd.git(facts["path"], "fetch", "--no-tags", str(clone), f"{branch}:{branch}")
        return commit
