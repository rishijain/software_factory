"""The source: where the engineer hands work over. Here, factory/queue.md.

Nothing outside this file knows about the queue's format. Tracks are ticket 11.
"""
import dataclasses
import json
import os
import re
import time

import gitcmd

ITEM = re.compile(r"^- \[ \] (.*)$")
SUBTASK = re.compile(r"^\s+- \[[ xX]\] ")
TAG = re.compile(r"^\[([^\]]+)\]\s*(\S.*)$")
DONE = re.compile(r"^- \[[xX]\](\s|$)")
# Looks meant as an item: an empty box however it is written, or a list line starting with brackets that isn't a link.
NEAR_MISS = re.compile(r"^(?:(?:[-*+]|\d+[.)])\s*)?\[\s*\]|^(?:[-*+]|\d+[.)])\s*\[[^\]]*\](?!\()")
QUIET_SECONDS = 30  # how long the queue must be left alone before its lines are taken
# Our own marking of a line is not the engineer's change: path -> (the file we left, when theirs was).
_marked = {}


@dataclasses.dataclass(frozen=True)
class Item:
    project: str
    text: str
    line: str
    subtasks: tuple = ()
    origin: str = "queue"


def projects(home):
    return json.loads((home / "projects.json").read_text(encoding="utf-8"))


def key(project, text):
    """What makes two pieces of work the same."""
    return project, " ".join(str(text).split())


class QueueSource:
    """`unfinished` is {key(project, text): job id} for the jobs that are not over, which can't be taken again."""

    def __init__(self, home, quiet_seconds=QUIET_SECONDS):
        self.home = home
        self.path = home / "queue.md"
        self.quiet_seconds = quiet_seconds

    def _lines(self):
        try:
            # newline="" so that marking a line leaves every other byte as the engineer wrote it
            with open(self.path, encoding="utf-8", newline="") as queue:
                return queue.read().split("\n")
        except FileNotFoundError:
            return []

    def _changed(self):
        """When the engineer last changed the queue, or None if there is none."""
        try:
            found = os.stat(self.path)
        except FileNotFoundError:
            return None
        left, theirs = _marked.get(self.path, (None, None))
        return theirs if left == (found.st_ino, found.st_mtime_ns, found.st_size) else found.st_mtime

    def settled(self):
        """Whether the queue has been left alone long enough, so that no line is taken half written."""
        changed = self._changed()
        return changed is None or time.time() - changed >= self.quiet_seconds

    def usable(self, unfinished=None):
        """The lines that can start now, top to bottom."""
        if not self.settled():
            return []
        return [item for item, _, why in self._unchecked(unfinished or {}) if not why]

    def pending(self, unfinished=None):
        """Every line not yet taken, with its project and why it can't start (None if it only has to wait)."""
        return [(line, item.project if item else None, why) for item, line, why in self._unchecked(unfinished or {})]

    def _unchecked(self, unfinished):
        lines = self._lines()
        parent = False  # whether an indented line would be a subtask of an item above
        for number, line in enumerate(lines):
            line = line.rstrip()
            if not line:
                continue
            indented = line[0].isspace()
            if indented and parent:
                continue  # a subtask, or a note under an item
            match, near = ITEM.match(line), NEAR_MISS.match(line.lstrip())
            if not indented:
                parent = bool(match or near or DONE.match(line))
            if indented:
                if ITEM.match(line.lstrip()) or (near and not DONE.match(line.lstrip())):
                    yield None, line.strip(), "indented with no task above it: start it at the left margin"
                continue
            if not match:
                if near and not DONE.match(line):
                    yield None, line, "not read as a task: write it as - [ ] [<project>] <feature>"
                continue
            tag = TAG.match(match[1].strip())
            if number + 1 < len(lines) and SUBTASK.match(lines[number + 1]):
                why = "tasks with subtasks are not built yet (ticket 11)"
            elif not tag:
                why = "no project: write it as - [ ] [<project>] <feature>"
            else:
                why = self._not_set_up(tag[1])
                same = unfinished.get(key(tag[1], tag[2]))
                if not why and same:
                    why = f"skipped: the same as {same}, which is not finished"
            item = None if why else Item(project=tag[1], text=tag[2].strip(), line=line)
            yield item, line.strip(), why

    def _not_set_up(self, name):
        registry = projects(self.home)
        if name.startswith("_") or name not in registry:
            return f"unknown project {name!r}"
        try:
            facts = (self.home / "projects" / f"{name}.md").read_text(encoding="utf-8")
        except FileNotFoundError:
            facts = "TEMPLATE:"
        if "TEMPLATE:" in facts or not os.path.isdir(os.path.join(registry[name]["path"], ".git")):
            return f"not set up: run /factory init {name}"
        if gitcmd.github_origin(registry[name]["path"]):
            return "publishing to GitHub is not built yet (ticket 09)"
        return None

    def taken(self, item, job_id):
        """Mark the line as a job. False if the engineer has changed the queue meanwhile."""
        theirs = self._changed()
        if theirs is None or not self.settled():
            return False
        lines = self._lines()
        for number, line in enumerate(lines):
            if line.rstrip() == item.line:
                end = "\r" if line.endswith("\r") else ""
                lines[number] = f"{item.line.replace('- [ ]', '- [x]', 1)} → {job_id}{end}"
                temporary = self.path.with_suffix(".tmp")
                with open(temporary, "w", encoding="utf-8", newline="") as queue:
                    queue.write("\n".join(lines))
                left = os.stat(temporary)
                os.replace(temporary, self.path)
                _marked[self.path] = ((left.st_ino, left.st_mtime_ns, left.st_size), theirs)
                return True
        return False
