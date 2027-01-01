"""The source: where the engineer hands work over. Here, factory/queue.md.

Nothing outside this file knows about the queue's format. The 30-second quiet period and the rest of
the queue rules are ticket 08; tracks are ticket 11.
"""
import dataclasses
import json
import os
import re

import gitcmd

ITEM = re.compile(r"^- \[ \] (.*)$")
SUBTASK = re.compile(r"^\s+- \[[ xX]\] ")
TAG = re.compile(r"^\[([^\]]+)\]\s*(\S.*)$")


@dataclasses.dataclass(frozen=True)
class Item:
    project: str
    text: str
    line: str
    subtasks: tuple = ()
    origin: str = "queue"


def projects(home):
    return json.loads((home / "projects.json").read_text(encoding="utf-8"))


class QueueSource:
    def __init__(self, home):
        self.home = home
        self.path = home / "queue.md"
        self.skipped = []  # (line, why) for lines that cannot start

    def _lines(self):
        try:
            # newline="" so that marking a line leaves every other byte as the engineer wrote it
            with open(self.path, encoding="utf-8", newline="") as queue:
                return queue.read().split("\n")
        except FileNotFoundError:
            return []

    def usable(self):
        """The lines that can start, top to bottom. The others are noted in `skipped`."""
        self.skipped, found = [], []
        for item, line, why in self._unchecked():
            if why:
                self.skipped.append((line, why))
            else:
                found.append(item)
        return found

    def next_item(self):
        """The first line that can start, or None."""
        return next(iter(self.usable()), None)

    def pending(self):
        """Every line not yet taken, with its project and why it can't start (None if it only has to wait)."""
        return [(line, item.project if item else None, why) for item, line, why in self._unchecked()]

    def _unchecked(self):
        lines = self._lines()
        for number, line in enumerate(lines):
            match = ITEM.match(line.rstrip())
            if not match:
                continue
            tag = TAG.match(match[1].strip())
            if number + 1 < len(lines) and SUBTASK.match(lines[number + 1]):
                why = "tasks with subtasks are not built yet (ticket 11)"
            elif not tag:
                why = "no project: write it as - [ ] [<project>] <feature>"
            else:
                why = self._not_set_up(tag[1])
            item = None if why else Item(project=tag[1], text=tag[2].strip(), line=line.rstrip())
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
        """Mark the line as a job. False if the engineer has changed it meanwhile."""
        lines = self._lines()
        for number, line in enumerate(lines):
            if line.rstrip() == item.line:
                end = "\r" if line.endswith("\r") else ""
                lines[number] = f"{item.line.replace('- [ ]', '- [x]', 1)} → {job_id}{end}"
                temporary = self.path.with_suffix(".tmp")
                with open(temporary, "w", encoding="utf-8", newline="") as queue:
                    queue.write("\n".join(lines))
                os.replace(temporary, self.path)
                return True
        return False
