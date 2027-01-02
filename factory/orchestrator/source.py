"""The source: where the engineer hands work over. Here, factory/queue.md.

Nothing outside this file knows about the queue's format:
  - [ ] [app] fix a typo          one job
  - [ ] [app] Checkout            a parent; "→ track checkout" is added when its first subtask is taken
    - [ ] add cart page           each subtask is a job of that track
"""
import dataclasses
import json
import os
import re
import time

ITEM = re.compile(r"^- \[ \] (.*)$")
SUBTASK = re.compile(r"^\s+- \[([ xX])\] (.*)$")
MARK = re.compile(r"\s*→ track ([a-z][a-z0-9-]*)\s*$")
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
    parent: str = None  # the title of the task it is a subtask of
    track: str = None  # the parent's track, if it has been given one
    origin: str = "queue"


def projects(home):
    return json.loads((home / "projects.json").read_text(encoding="utf-8"))


def key(project, text, parent=None):
    """What makes two pieces of work the same."""
    return project, " ".join(str(text).split()), " ".join(str(parent or "").split())


@dataclasses.dataclass
class Block:
    """A line at the left margin with the indented lines under it. Numbers are positions in the file."""
    number: int  # of the head; None for indented lines that come before any
    head: str
    under: list  # (number, line)

    def __post_init__(self):
        match = ITEM.match(self.head) or DONE.match(self.head) and re.match(r"^- \[[xX]\]\s*(.*)$", self.head)
        text = match[1].strip() if match else ""
        mark, self.done = MARK.search(text), bool(DONE.match(self.head))
        self.track = mark[1] if mark else None
        tag = TAG.match(MARK.sub("", text))
        self.project, self.title = (tag[1], tag[2].strip()) if tag else (None, MARK.sub("", text).strip())
        self.subtasks = [(number, line, found[1] != " ", found[2].strip())
                         for number, line in self.under if (found := SUBTASK.match(line)) and found[2].strip()]
        # Only a task has subtasks. A checked line has them only if it was a track's parent; else it was one job.
        if not match or self.done and not self.track:
            self.subtasks = []


def blocks(lines):
    found = [(None, "", [])]
    for number, line in enumerate(lines):
        line = line.rstrip()
        if not line:
            continue
        if line[0].isspace():
            found[-1][2].append((number, line))
        else:
            found.append((number, line, []))
    return [Block(*one) for one in found]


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

    def usable(self, unfinished=None, tracks=None):
        """The lines that can start now, top to bottom. `tracks` is tracks.states()."""
        if not self.settled():
            return []
        return [item for item, _, why in self._unchecked(unfinished or {}, tracks or {}) if item and not why]

    def pending(self, unfinished=None, tracks=None):
        """Every line not yet taken, with its project and why it can't start (None if it only has to wait)."""
        return [(line, item.project if item else None, why)
                for item, line, why in self._unchecked(unfinished or {}, tracks or {})]

    def _unchecked(self, unfinished, tracks):
        first = set()  # the tracks that already have their next subtask
        for block in blocks(self._lines()):
            if block.subtasks:
                yield from self._subtasks(block, unfinished, tracks, first)
                continue
            head = block.head
            if block.number is None or not (ITEM.match(head) or DONE.match(head) or NEAR_MISS.match(head)):
                for _, line in block.under:
                    near = ITEM.match(line.lstrip()) or NEAR_MISS.match(line.lstrip())
                    if near and not DONE.match(line.lstrip()):
                        yield None, line.strip(), "indented with no task above it: start it at the left margin"
            match = ITEM.match(head)
            if not match:
                if NEAR_MISS.match(head) and not DONE.match(head):
                    yield None, head, "not read as a task: write it as - [ ] [<project>] <feature>"
                continue
            tag = TAG.match(match[1].strip())
            if not tag:
                why = "no project: write it as - [ ] [<project>] <feature>"
            else:
                why = self._not_set_up(tag[1]) or self._same(unfinished, tag[1], tag[2])
            item = None if why else Item(project=tag[1], text=tag[2].strip(), line=head)
            yield item, head.strip(), why

    def _subtasks(self, block, unfinished, tracks, first):
        """A parent's unchecked subtasks. Only the first that can be taken is next."""
        open_ = [(line, text) for _, line, done, text in block.subtasks if not done]
        if not open_:
            return
        why = "no project: write it as - [ ] [<project>] <parent>" if not block.project \
            else self._not_set_up(block.project)
        if why:
            yield None, block.head.strip(), why
            return
        for _, line in block.under:
            if NEAR_MISS.match(line.lstrip()) and not SUBTASK.match(line):
                yield None, line.strip(), "not read as a subtask: write it as - [ ] <feature>, indented"
        # a parent not yet named is its own track
        track = (block.project, block.track) if block.track else (None, block.number)
        state, held = tracks.get(track, (None, None))
        if state == "done" and not block.done:
            held = None  # merged part way: the rest carry on
        for line, text in open_:
            why = self._same(unfinished, block.project, text, block.title)
            item = None
            if not why:
                why = "starts after the subtask above it" if track in first else held
                first.add(track)
                item = Item(project=block.project, text=text, line=line, parent=block.title, track=block.track)
            yield item, line.strip(), why

    def _same(self, unfinished, project, text, parent=None):
        same = unfinished.get(key(project, text, parent))
        return f"skipped: the same as {same}, which is not finished" if same else None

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
        return None

    def taken(self, item, job_id, track=None):
        """Mark the line as a job, and name its parent's track. False if the engineer has changed the queue
        meanwhile."""
        theirs = self._changed()
        if theirs is None or not self.settled():
            return False
        lines = self._lines()
        for block in blocks(lines):
            if item.parent is None:
                found = block.number if block.head == item.line else None
            elif (block.project, block.title) == (item.project, item.parent) and block.track == item.track:
                found = next((number for number, line, done, _ in block.subtasks
                              if line == item.line and not done), None)
            else:
                found = None
            if found is None:
                continue
            _edit(lines, found, lambda line: f"{line.replace('- [ ]', '- [x]', 1)} → {job_id}")
            if track and not block.track:
                _edit(lines, block.number, lambda line: f"{line} → track {track}")
            self._rewrite(lines, theirs)
            return True
        return False

    def mentions(self, job_id):
        """Whether a line has been marked as this job."""
        return any(line.rstrip().endswith(f"→ {job_id}") or f"→ {job_id} " in line for line in self._lines())

    def marks(self):
        """The track names the queue mentions."""
        return {block.track for block in blocks(self._lines()) if block.track}

    def remaining(self, project, track):
        """How many of a track's subtasks have not been taken."""
        return sum(not done for block in blocks(self._lines()) if (block.project, block.track) == (project, track)
                   for _, _, done, _ in block.subtasks)

    def complete(self, project, track):
        """Check off a track's parent once every subtask is taken, unless the queue is being edited."""
        theirs = self._changed()
        if theirs is None or not self.settled():
            return
        lines = self._lines()
        for block in blocks(lines):
            if (block.project, block.track) == (project, track) and not block.done and block.subtasks \
                    and all(done for _, _, done, _ in block.subtasks):
                _edit(lines, block.number, lambda line: line.replace("- [ ]", "- [x]", 1))
                self._rewrite(lines, theirs)
                return

    def _rewrite(self, lines, theirs):
        temporary = self.path.with_suffix(".tmp")
        with open(temporary, "w", encoding="utf-8", newline="") as queue:
            queue.write("\n".join(lines))
        left = os.stat(temporary)
        os.replace(temporary, self.path)
        _marked[self.path] = ((left.st_ino, left.st_mtime_ns, left.st_size), theirs)


def _edit(lines, number, change):
    end = "\r" if lines[number].endswith("\r") else ""
    lines[number] = change(lines[number].rstrip()) + end
