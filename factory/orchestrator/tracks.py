"""Tracks: a parent task's subtasks run one at a time, each on top of the last, and are published as one change.

A job of a track has job["track"] (its name) and job["parent"]. Here jobs are only looked at.
job["holding"] marks the one job a track is busy with, from getting a slot until it is published or over.
job["pushed"] is when it was last published, which orders what is on the track's branch.
"""
import re

FINAL = ("merged", "closed", "rejected")


def jobs_of(found, project, name):
    return [job for job in found if (job.get("project"), job.get("track")) == (project, name)]


def holder(found, project, name, but=None):
    """The job the track is busy with, if any."""
    return next((job for job in jobs_of(found, project, name)
                 if job["id"] != but and job.get("holding") and job.get("stage") not in FINAL), None)


def published(found, project, name):
    """The track's published jobs, oldest first."""
    return sorted((job for job in jobs_of(found, project, name)
                   if job.get("pushed") and job.get("stage") != "rejected"), key=lambda job: job["pushed"])


def last_published(found, project, name):
    """The job whose commit is the newest on the track, and whose pull request is the track's."""
    return (published(found, project, name) or [None])[-1]


def states(found):
    """{(project, name): (state, why)} for the tracks whose next subtask can't just start.

    "done" holds only if the queue shows no subtask was left over: the source decides that.
    """
    held = {}
    for project, name in {(job.get("project"), job["track"]) for job in found if job.get("track")}:
        mine = jobs_of(found, project, name)
        busy = holder(found, project, name) or next(
            (job for job in mine if job.get("stage") == "queued" and job.get("answered")), None)
        last = last_published(found, project, name)
        if busy:
            held[project, name] = "busy", f"track {name} is waiting for {busy['id']} ({busy.get('stage')})"
        elif last and last.get("stage") == "closed":
            held[project, name] = ("closed", f"track {name}'s pull request was closed without merging: "
                                             "put what is left under a new parent")
        elif last and last.get("stage") == "merged" and all(job.get("stage") in FINAL for job in mine):
            held[project, name] = "done", f"track {name} is done and merged: put new subtasks under a new parent"
    return held


def new_name(title, used):
    """A name for a new track, from its parent's title. Job ids start with a number; track names never do."""
    base = "-".join(re.findall(r"[a-z0-9]+", title.lower())[:4])[:40] or "task"
    if not base[0].isalpha():
        base = f"t-{base}"
    name, number = base, 1
    while name in used:
        number += 1
        name = f"{base}-{number}"
    return name
