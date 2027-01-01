"""Sandboxes: where agents work. The real one (Docker Sandboxes) is ticket 05.

A sandbox provider has `create(clone, base_commit) -> Sandbox`.
"""
from pathlib import Path

import gitcmd


class Sandbox:
    """A private checkout at the job's base commit. Work leaves it only as a binary patch."""

    def __init__(self, path, base_commit):
        self.path = Path(path)
        self.base_commit = base_commit

    def staged_patch(self):
        return gitcmd.git(self.path, "diff", "--cached", "--binary", "--no-ext-diff", "--no-textconv",
                          self.base_commit)

    def apply(self, patch):
        if patch:
            gitcmd.git(self.path, "apply", "--index", "--binary", "--whitespace=nowarn", stdin=patch)

    def remove(self):
        raise NotImplementedError
