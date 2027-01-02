"""Job running: ordinary code decides every step, and is the only writer of job.json."""
import concurrent.futures
import contextlib
import datetime
import hashlib
import json
import logging
import os
import re
import threading
import time

import agents as calling
import alerts as alerting
import approvals as approving
import ci
import github as hub
import guards
import host
import limits as limiting
import onboarding
import publishing
import source
import templates
import tracks

log = logging.getLogger("orchestrator")

FINAL = tracks.FINAL
# What the engineer may do with a job in needs-human, by why it is there.
CHOICES = {
    **dict.fromkeys(("escalated", "rounds", "ci-failing", "not-this-change", "agent-files"),
                    ("approve", "request-changes", "reject")),
    **dict.fromkeys(("failed", "publishing", "spending-cap", "stopped"), ("retry", "reject")),
    "ci-config": ("request-changes", "reject"),
    "ci-changed": ("retry", "reject"),
}
LONGEST_NOTE = 2000
LONGEST_SUBJECT = 200
LONGEST_REASON = 1000  # of why a builder says a CI failure is not its change's doing
CI_GRACE_SECONDS = 120  # GitHub takes a moment to list a pushed commit's checks
BASE_SECONDS = 300  # how often a base branch's own checks are looked at


def choices(job, running):
    """What the engineer may do with a job now. `running`: a slot is working on it."""
    found = _choices(job, running)
    if job.get("track") and job.get("commit"):  # it is in a branch that later subtasks build on
        return tuple(action for action in found if action != "reject")
    return found


def _choices(job, running):
    if job.get("stage") in FINAL:
        return ()
    if running:
        return ("stop", "reject")
    # published without GitHub, where a squash merge can't be noticed
    merged = ("mark-merged",) if job.get("commit") and not job.get("pr_url") else ()
    if job.get("stage") == "needs-human":
        return CHOICES.get(job.get("reason"), ("reject",)) + merged
    if job.get("stage") == "ready":
        return ("request-changes", "reject") + merged
    return ("reject",)


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def write(path, data):
    """Replace a file in one go, so that a reader never sees half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data if isinstance(data, bytes) else data.encode())
    os.replace(temporary, path)


class NeedsHuman(Exception):
    def __init__(self, note, reason="failed"):
        super().__init__(note)
        self.reason = reason


class Over(Exception):
    """The job's pull request was merged or closed while the job was being worked on."""

    def __init__(self, state):
        super().__init__(state)
        self.state = state


# How a job ends when its change is merged, or its pull request closed, by the engineer.
ENDED = {"merged": "merged", "closed": "its pull request was closed without merging"}


class Refused(ValueError):
    """A decision that can't be taken, with why, for the engineer."""


class Shutdown(BaseException):
    """The orchestrator is stopping. Not an Exception, so that no step's error handling swallows it."""


class Waiting(BaseException):
    """The job must wait for a limit to reset. Not an Exception, so that it is not taken for a failure."""


class Slot:
    """A place for one running job."""

    def __init__(self, template=None):
        self.template = template
        self.halt = None  # "stop" or "reject", asked for its job
        self.over = None  # "merged" or "closed", if its pull request became so
        self.live = set()  # its job's sandboxes
        self.cut_off = False  # its sandboxes were closed because a limit was reached


def unfinished(jobs):
    """{what a job is for: its id} for the jobs that are not over."""
    return {source.key(job.get("project"), job.get("feature", ""), job.get("parent")): job["id"]
            for job in jobs if job.get("stage") not in FINAL}


def red_bases(home):
    """{project: {"commit", "checks"}} for the base branches with failing checks."""
    try:
        return json.loads((home / "bases.json").read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}


def ready_note(job):
    """What there is to say about a ready job."""
    left = f"{job['left']} subtask(s) still to do" if job.get("left") else None
    if not job.get("pr_url"):
        return f"committed to {job['branch']}; {left or 'push or merge it yourself'}"
    said = [f"pull request open; {left}" if left else "pull request open; merge it on GitHub"]
    result = job.get("ci") or {}
    failed = ", ".join(result.get("failed", []))
    said.append({"pending": "CI is running", "waiting-base": "waiting for the base commit's CI",
                 "passed": "CI passed", "cancelled": "CI was cancelled", "none": "no CI",
                 "accepted": f"CI fails ({failed}), which you approved"}.get(result.get("state")))
    if job.get("base_red"):
        said.append(f"already failing on the base: {', '.join(job['base_red'])}")
    if job.get("conflict"):
        said.append("it conflicts with the base branch: Request changes to update it")
    note = "; ".join(filter(None, said))
    return note + (f" ({job['pr_warning']})" if job.get("pr_warning") else "")


def paused(home):
    """Whether the engineer has stopped new queue lines from starting. A file, so that a restart keeps it."""
    return (home / "paused").exists()


class JobStore:
    def __init__(self, home, on_save=None, alerts=None):
        self.root = home / "jobs"
        self.on_save = on_save
        self.alerts = alerts  # none for those who only read

    def folder(self, job_id):
        return self.root / job_id

    def all(self):
        return [job for path in sorted(self.root.glob("*/job.json")) if (job := self.load(path.parent.name))]

    def load(self, job_id):
        """The job, or None if there is no readable one."""
        try:
            job = json.loads((self.folder(job_id) / "job.json").read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return None
        job.setdefault("note", "")
        return job

    def claim_id(self, title):
        """The next number, across all projects, with a short name from the title."""
        self.root.mkdir(parents=True, exist_ok=True)
        numbers = [int(m[0]) for m in (re.match(r"\d+", p.name) for p in self.root.iterdir()) if m]
        slug = "-".join(re.findall(r"[a-z0-9]+", title.lower())[:4])[:40] or "task"
        job_id = f"{max(numbers, default=0) + 1:03d}-{slug}"
        self.folder(job_id).mkdir()
        return job_id

    def save(self, job):
        job["updated"] = now()
        if self.alerts:
            self.alerts.job(job)
        write(self.folder(job["id"]) / "job.json", json.dumps(job, indent=2))
        if self.on_save:
            self.on_save(job)


class Runner:
    def __init__(self, home, settings, queue, agents, sandboxes, publisher, on_save=None, templates=None, limits=None,
                 approvals=None, alerts=None):
        self.limits = limits or limiting.Limits(home, settings)
        self.home = home
        self.settings = settings
        self.source = queue
        self.agents = agents
        self.sandboxes = sandboxes
        self.publisher = publisher
        self.templates = templates  # none with fake sandboxes
        self.approvals = approvals  # none with fake agents: they reach nothing
        self._ci_looked = {}  # project -> when its CI config was last read
        self.alerts = alerts or alerting.Alerts()
        self.store = JobStore(home, on_save, self.alerts)
        if templates:
            templates.in_use = self._templates_in_use
            templates.failed = self.alerts.build_failed
        self.slots = {}  # job id -> Slot, for the jobs running now
        self._stopping = False
        self.ci_grace_seconds, self.base_seconds = CI_GRACE_SECONDS, BASE_SECONDS
        self._base_looked = {}  # project -> when its base branch's checks were last read
        self._lock = threading.RLock()  # decisions arrive on the dashboard's threads

    # ---- taking work ----
    def running(self):
        """The ids of the jobs being run now."""
        with self._lock:
            return set(self.slots)

    def _templates_in_use(self):
        with self._lock:
            return {slot.template for slot in self.slots.values() if slot.template}

    def run_next(self):
        """Drive one job until it stops, here and now. False if there is none to take."""
        job = self.claim()
        if job:
            self._work(job)
        return bool(job)

    def start_next(self):
        """If a slot is free, start a job in it, in the background. False if nothing was started."""
        if len(self.running()) >= self.settings.jobs_at_once:
            return False
        if self.start_verification():
            return True
        job = self.claim()
        if job:
            threading.Thread(target=self._work, args=(job,), name=job["id"], daemon=True).start()
        return bool(job)

    def claim(self):
        """Give a slot to a job that waits for one again, else to the next queue line. None if there is neither.

        For one caller at a time: only the dispatcher takes work.
        """
        return self._claim_answered() or self._claim_line()

    def _claim_line(self):
        if paused(self.home) or self.limits.waiting() or self.limits.warning():
            return None
        item, template, declaration = self._next_item()
        if not item:
            return None
        with self._lock:
            if paused(self.home):  # asked for while a template was being built
                return None
            track = None
            if item.parent is not None:
                used = {job.get("track") for job in self.store.all()} | self.source.marks()
                track = item.track or tracks.new_name(item.parent, used)
            job_id = self.store.claim_id(item.text)
            job = {"id": job_id, "project": item.project, "title": item.text, "feature": item.text,
                   "source": {"type": item.origin}, "branch": f"factory/{job_id}", "base_commit": None,
                   "stage": "queued", "next": "spec", "round": 0, "round_limit": self.settings.max_rounds,
                   "reviews": dict.fromkeys(calling.REVIEWERS, "pending"), "history": [], "decision": None,
                   "reason": None, "note": "", "created": now(), "holding": True}
            if track:
                job.update(track=track, parent=item.parent, branch=f"factory/{track}")
            if template:
                job["template"] = template
            if declaration is not None:
                job["declaration"] = declaration  # kept while it runs, whatever is approved meanwhile
            self.slots[job_id] = Slot(template)
            self.store.save(job)
        marked = False
        try:
            with self._lock:  # the queue is also written to check off finished tracks
                marked = self.source.taken(item, job_id, track)
        finally:
            if not marked:  # the line changed under us: no job after all
                with self._lock:
                    (self.store.folder(job_id) / "job.json").unlink()
                    self.store.folder(job_id).rmdir()
                    del self.slots[job_id]
        return job if marked else None

    def _claim_answered(self):
        """The job that has waited longest since the engineer answered it, now with a slot."""
        limited = self.limits.waiting()

        def waits(job):
            return job and job.get("stage") == "queued" and job.get("answered") and job["id"] not in self.slots \
                and (not limited or job["next"] == "publish")  # publishing needs no agent

        for job in sorted(filter(waits, self.store.all()), key=lambda job: job["answered"]):
            template, declaration = None, None
            if self.approvals:
                declaration = self.approvals.declaration(job["project"])
                if declaration is None:
                    continue
            # publishing needs no sandbox, unless the job has to move and may be built again
            if self.templates and (job["next"] != "publish" or (job.get("track") or job.get("rebase")) and not limited):
                try:
                    template = self._template(job["project"], declaration)
                except templates.Held:
                    continue
            with self._lock:
                job = self.store.load(job["id"])  # it may have been rejected meanwhile
                if not waits(job) or self._held_by_another(job):
                    continue
                job["holding"] = True
                self.slots[job["id"]] = Slot(template)
                job["answered"] = None
                if template:
                    job["template"] = template
                if declaration is not None:
                    job["declaration"] = declaration
                self.store.save(job)
            return job
        return None

    def _work(self, job):
        try:
            self.run_job(job)
        except Shutdown:
            log.info("%s: interrupted", job["id"])
        finally:
            with self._lock:
                self.slots.pop(job["id"], None)

    def shut_down(self, seconds=90):
        """End the running jobs' agents, save half-finished work and wait for their sandboxes to be removed. The
        jobs stay where they were."""
        self._stopping = True
        end = time.monotonic() + seconds
        while self.running() and time.monotonic() < end:
            # Under the lock, so that none is closed after a job has taken it back to save its work.
            with self._lock:
                live = [sandbox for slot in self.slots.values() for sandbox in slot.live]
                closing = [threading.Thread(target=sandbox.close, daemon=True) for sandbox in live]
                for thread in closing:
                    thread.start()
                for thread in closing:
                    thread.join(max(0, end - time.monotonic()))
            time.sleep(0.2)

    # ---- carrying on after the orchestrator stopped ----
    def recover(self, crashed):
        """Before any work is taken: make the jobs that were cut off wait for a slot again. `crashed`: nobody
        asked for that, so it counts against the steps that were under way."""
        self.limits.settle_left_over()
        kept = set()
        for job in self.store.all():
            halt = self.store.folder(job["id"]) / "halt"
            stage = job.get("stage")
            if stage in FINAL or stage in ("ready", "needs-human") or stage == "queued" and job.get("answered"):
                halt.unlink(missing_ok=True)
                continue
            if stage == "queued" and job.get("next") == "spec":
                self._finish_taking(job)
            if stage == "build" and job.get("builder"):
                kept.update(self._save_left_behind(job))
            since = job.get("updated") or now()
            asked = halt.read_text(encoding="utf-8") if halt.is_file() else None
            twice = self._count_interruption(job) if crashed and not asked else None
            if asked == "reject":
                job.update(stage="rejected", reason=None, note="rejected by you", decision="REJECT (human)")
            elif asked:
                job.update(stage="needs-human", reason="stopped", note="stopped by you")
            elif twice:
                job.update(stage="needs-human", reason="failed", note=f"{twice} was interrupted twice by a crash")
            else:
                self._queue_again(job, "to carry on where it stopped")
                job["answered"] = since  # ahead of what was answered afterwards
            self.store.save(job)
            halt.unlink(missing_ok=True)
            log.info("%s: %s %s", job["id"], job["stage"], job["note"])
        self.sandboxes.sweep(kept)

    def _count_interruption(self, job):
        """Count the steps that were under way. The first of them now interrupted twice, or None."""
        stage, following = job.get("stage"), job.get("next")
        if stage == "review":
            steps = [f"{kind} review" for kind, verdict in job["reviews"].items() if verdict == "pending"]
        elif stage == "approval":
            steps = ["publishing" if following == "publish" else "approval"]
        else:  # a build that finished has moved on; "queued" had not started a step
            steps = [stage] if stage in ("spec", "build") and following == stage else []
        counted = job.setdefault("crashes", {})
        for step in steps:
            key = f"{step}, round {job['round']}"
            counted[key] = counted.get(key, 0) + 1
        return next((step for step in steps if counted[f"{step}, round {job['round']}"] >= 2), None)

    def _finish_taking(self, job):
        """A crash may have fallen between making the job and marking its line, which would then run again."""
        if self.source.mentions(job["id"]):
            return
        wanted = source.key(job["project"], job["feature"], job.get("parent"))
        for item in self.source.usable():
            if source.key(item.project, item.text, item.parent) == wanted:
                self.source.taken(item, job["id"], job.get("track"))
                return

    def _save_left_behind(self, job):
        """Save the half-finished change from a builder's sandbox that a crash left. Returns the names of
        sandboxes to keep, as their work could not be saved."""
        clone = self.home / "clones" / job["project"]
        try:
            sandbox = self.sandboxes.recover(clone, job, job["builder"])
            if not sandbox:
                return ()
            sandbox.stop()  # the agent may still be running in it
        except Exception as error:
            log.warning("%s: could not reach its old sandbox %s: %s", job["id"], job["builder"], error)
            return (job["builder"],)
        if self._save_work(job, clone, sandbox):
            return ()
        log.warning("%s: sandbox %s is kept until the next start", job["id"], sandbox.name)
        return (sandbox.name,)

    def _template(self, project, declaration):
        if declaration is None:
            return self.templates.ensure(project)
        return self.templates.ensure(project, declaration)

    def _next_item(self):
        """The first queued item whose project is not held, the template to run it on, and the declaration."""
        held = set()
        found = self.store.all()
        for item in self.source.usable(unfinished(found), tracks.states(found)):
            declaration = None
            if self.approvals:
                if self.approvals.holds(item.project):
                    continue
                declaration = self.approvals.declaration(item.project)
            if not self.templates:
                return item, None, declaration
            if item.project not in held:
                try:
                    return item, self._template(item.project, declaration), declaration
                except templates.Held:
                    held.add(item.project)
        return None, None, None

    # ---- project setup ----
    def approve(self, project, digest):
        """The engineer's approval of a project, as they were shown it. Raises Refused."""
        with self._lock:
            if not self.approvals or project not in self.approvals.projects():
                raise Refused("there is no such project to approve")
            try:
                self.approvals.approve(project, digest)
            except approving.ApprovalError as error:
                raise Refused(str(error))
        log.info("%s: the engineer approved the project", project)

    def start_verification(self):
        """Try one approved project's commands, in a slot, in the background. False if there is none to try."""
        claimed = self._claim_verification()
        if claimed:
            threading.Thread(target=self._verify, args=claimed, name=claimed[0]["id"], daemon=True).start()
        return bool(claimed)

    def verify_next(self):
        """The same, here and now."""
        claimed = self._claim_verification()
        if claimed:
            self._verify(*claimed)
        return bool(claimed)

    def _claim_verification(self):
        if not self.approvals or self.limits.waiting() or self.limits.warning():
            return None
        for project in self.approvals.to_verify():
            job_id, declaration = f"verify-{project}", self.approvals.declaration(project)
            if job_id in self.running():
                continue
            try:
                template = self._template(project, declaration) if self.templates else None
                clone, commit = self.publisher.prepare(project)
            except templates.Held:
                continue  # shown with its build log; tried again once it builds
            except Exception as error:
                log.warning("%s: can't verify its commands yet: %s", project, error)
                self.alerts.failure(error)
                continue
            with self._lock:
                self.slots[job_id] = Slot(template)
            return onboarding.scout_job(self.home, project, job_id, commit, template, declaration), clone
        return None

    def _verify(self, job, clone):
        project = job["project"]

        def check():
            result = self._call("repo-scout", sandbox, job, files=onboarding.scout_files(self.home, project, "verify"))
            return result, onboarding.check_notes(result)

        try:
            with self._sandbox(clone, job, reviewing=False) as sandbox:
                result, notes = self._step(job, "verifying the commands", check, claude=True)
            with self._lock:
                write(self.home / "projects" / f"{project}.md", notes)
                self.approvals.verified(project, job["declaration"], True,
                                        "\n".join(result["unknowns"]), result["not_run"])
            log.info("%s: its commands were verified", project)
        except (Shutdown, Waiting):
            pass  # tried again later
        except Exception as error:
            self.alerts.failure(error)
            if not (self._stopping or self.slots[job["id"]].cut_off):
                log.warning("%s: could not verify its commands: %s", project, error)
                with self._lock:
                    self.approvals.verified(project, job["declaration"], False, str(error))
        finally:
            with self._lock:
                self.slots.pop(job["id"], None)

    # ---- the engineer's decisions ----
    def pause(self, on):
        """Stop new queue lines from starting, or let them again. Everything else carries on."""
        with self._lock:
            if on:
                write(self.home / "paused", now() + "\n")
            else:
                (self.home / "paused").unlink(missing_ok=True)
        log.info("the engineer %s new queue lines", "paused" if on else "resumed")

    def decide(self, job_id, action, note=""):
        """Apply one decision from the engineer, or raise Refused."""
        note = " ".join(str(note).split())
        with self._lock:
            job = self.store.load(job_id) if re.fullmatch(r"\d+-[a-z0-9-]+", job_id) else None
            if not job:
                raise Refused("there is no such job")
            slot = self.slots.get(job_id)
            running = slot is not None
            if action not in choices(job, running):
                raise Refused(f"{action!r} is not possible for this job now")
            if len(note) > LONGEST_NOTE:
                raise Refused(f"keep the note to {LONGEST_NOTE} characters")
            if action == "request-changes" and not note:
                raise Refused("write what should change")
            log.info("%s: the engineer chose %s", job_id, action)
            if running:  # the thread running it writes the outcome
                halting = slot.halt or slot.over
                slot.halt = "reject" if "reject" in (action, slot.halt) else "stop"
                write(self.store.folder(job_id) / "halt", slot.halt)  # kept if the orchestrator ends first
                if not halting:
                    threading.Thread(target=self._halting, args=(job_id, slot), daemon=True).start()
                return
            if action == "mark-merged":
                job.update(stage="merged", reason=None, note="marked as merged by you", answered=None)
                for other in self._below(job):  # the merge took what it was built on with it
                    self._record(other["id"], stage="merged", note=ENDED["merged"], reason=None, answered=None)
            elif action == "reject":
                job.update(stage="rejected", decision="REJECT (human)", note="rejected by you", answered=None)
            else:
                job.pop("crashes", None)
                if job.get("reason") == "ci-changed" and not job.get("track"):
                    job["rebase"] = True  # or the branch would still carry the old workflows
                if note and action in ("retry", "request-changes"):
                    self._add_note(job_id, note)
                if action == "approve":
                    if job.get("reason") in ("ci-failing", "not-this-change"):
                        job["ci_accepted"] = job.get("commit")  # this commit's failure is not to be fixed again
                    job.update(next="publish", decision="APPROVE (human)", fixing=False)
                    job.pop("fix_from", None)
                elif action == "request-changes":
                    # the running CI result no longer matters, and the automatic fixes start again
                    (self.store.folder(job_id) / "ci-failure.md").unlink(missing_ok=True)
                    job.update(ci=None, ci_fixes=0, ci_accepted=None, fixing=False,
                               rebase=bool(job.get("conflict")))
                    job.pop("fix_from", None)
                    self._send_back(job)
                job["holding"] = not self._held_by_another(job)  # else it waits for the track
                self._queue_again(job, action.replace("-", " "))
            self.store.save(job)

    def _send_back(self, job):
        """Start a further round of building and review."""
        self._end_round(job)
        job.update(next="build", round_limit=job["round"] + self.settings.max_rounds, decision=None, subject=None)
        self._new_round(job)

    def _queue_again(self, job, why):
        job.update(stage="queued", reason=None, note=f"waiting for a slot ({why})",
                   answered=datetime.datetime.now(datetime.timezone.utc).isoformat())

    def _add_note(self, job_id, note):
        path = self.store.folder(job_id) / "rework.md"
        before = path.read_text(encoding="utf-8") if path.is_file() else ""
        write(path, f"{before}## {now()}\n\n{note}\n\n")

    def _halting(self, job_id, slot):
        """Stop the job's sandboxes until it has ended. Again and again, as a call that was just
        being made can start a stopped sandbox."""
        while True:
            with self._lock:
                if self.slots.get(job_id) is not slot:
                    return
                for sandbox in slot.live:
                    sandbox.close()
            time.sleep(2)

    def _check_halt(self, job_id):
        if self._stopping:
            raise Shutdown
        if self.slots[job_id].over:
            raise Over(self.slots[job_id].over)
        if self.slots[job_id].halt:
            raise NeedsHuman("stopped by you", "stopped")

    # ---- what happens to published work ----
    def watch(self):
        """End the jobs whose change was merged or whose pull request was closed, close the pull requests
        of rejected ones, and follow CI and conflicts on the others."""
        self._complete_tracks()
        for job in self.store.all():
            try:
                if job["id"] in self.running():
                    self._look_at_running(job)
                else:
                    self._look_at(job)
            except Exception as error:  # looked at again next time
                log.warning("%s: could not check on its published change: %s", job["id"], error)
                self.alerts.failure(error)
        self._look_at_bases()
        self._look_at_ci_config()

    def _look_at_ci_config(self):
        """Read each project's CI config now and then, so that a change is put to the engineer."""
        if not self.approvals:
            return
        for project in self.approvals.projects():
            recently = time.monotonic() - self._ci_looked.get(project, float("-inf")) < self.base_seconds
            if recently and self.approvals.seen(project):
                continue
            self._ci_looked[project] = time.monotonic()
            try:
                self.approvals.read_ci(project)
            except Exception as error:
                log.warning("%s: could not read its CI config: %s", project, error)
                self.alerts.failure(error)

    def _look_at_running(self, job):
        """Merging or closing a pull request stops the work being done on it."""
        url, github = job.get("pr_url"), self.publisher.github
        if not url or not github or job.get("stage") in FINAL:
            return
        state = github.state(url)
        with self._lock:
            slot = self.slots.get(job["id"])
            if state not in ENDED or not slot or slot.over:
                return
            slot.over = state
            if not slot.halt:
                threading.Thread(target=self._halting, args=(job["id"], slot), daemon=True).start()

    def _look_at(self, job):
        url, github = job.get("pr_url"), self.publisher.github
        if url and not github:
            return
        if job.get("stage") == "rejected":
            if url and not job.get("pr_state"):
                state = github.state(url)
                if state == "open":
                    github.close(url)
                    state = "closed"
                self._record(job["id"], pr_state=state)
        elif job.get("stage") in FINAL:
            return
        elif url:
            state = github.state(url)
            if state in ENDED:
                self._record(job["id"], stage=state, note=ENDED[state], pr_state=state, reason=None, answered=None)
            elif job.get("stage") in ("ready", "needs-human") and not self._superseded(job):
                self._follow(job)
        elif job.get("commit") and self.publisher.merged(job):
            self._record(job["id"], stage="merged", note=ENDED["merged"], reason=None, answered=None)

    def _follow(self, job):
        """Record a published job's conflicts and CI result, and send it back if CI shows something to fix."""
        url, github = job["pr_url"], self.publisher.github
        conflict = github.conflicting(url)
        found = {} if conflict is None else {"conflict": conflict}
        if job["stage"] != "ready":
            if found and conflict != bool(job.get("conflict")):
                self._record(job["id"], **found)
            return
        repo = hub.repo_of(url)
        checks = github.checks(repo, job["commit"])
        published = datetime.datetime.fromisoformat(job.get("published") or job["updated"])
        waited = (datetime.datetime.now(datetime.timezone.utc) - published).total_seconds() >= self.ci_grace_seconds
        red, base_done = job.get("base_red", []), job.get("base_done", False)
        if not base_done:
            base = github.checks(repo, job.get("ci_base") or job["base_commit"])
            red, state = ci.names(base), ci.overall(base)
            base_done = state != "pending" and (state is not None or waited)
        found.update(base_red=red, base_done=base_done)

        state = ci.overall(checks)
        if state in (None, "pass") and not waited:
            state = "pending"  # more checks may still be listed
        failed = ci.names(checks)
        result, needs, report = "pending", None, None
        if state is None:
            result = "none"
        elif state in ("pass", "cancel"):
            result = "passed" if state == "pass" else "cancelled"
        elif state == "fail" and not base_done:
            result = "waiting-base"
        elif state == "fail":
            to_fix = [check for check in checks if check["bucket"] == "fail" and ci.names([check])[0] not in red]
            failed = ci.names(to_fix)
            if not to_fix:
                result = "passed"  # apart from what fails without the change
            elif job.get("ci_accepted") == job["commit"]:
                result = "accepted"
            elif job.get("ci_fixes", 0) >= self.settings.max_ci_fixes:
                result = "failed"
                needs = (f"CI still fails after {job.get('ci_fixes', 0)} automatic fixes: {', '.join(failed)}")
            else:
                result = "failed"
                report = ci.report(to_fix, github.failed_log)
                if not report:
                    needs = f"CI fails and has no log the factory can read: {', '.join(failed)}"
        if result == "passed":
            found["ci_fixes"] = 0  # the limit is on fixes in a row, also along a track
        found["ci"] = {"state": result, "failed": failed if result in ("failed", "accepted") else []}
        new_red = [name for name in red if name not in job.get("named_red", [])]
        if base_done and new_red:
            warning = github.comment(url, "Also failing on the base branch, so not this change's to fix:\n\n"
                                     + publishing.red_list(new_red), [])
            if not warning:
                found["named_red"] = red
        self._followed(job, found, needs, report)

    def _followed(self, seen, found, needs, report):
        """Apply what `_follow` found, unless the job has been decided or taken meanwhile."""
        with self._lock:
            job = self.store.load(seen["id"])
            if not job or job["id"] in self.slots or job.get("stage") != "ready" or job["commit"] != seen["commit"] \
                    or self._superseded(job):
                return
            before = dict(job)
            job.update(found)
            self._save_red(job)
            if report:
                write(self.store.folder(job["id"]) / "ci-failure.md", report)
                self._send_back(job)
                job["holding"] = True  # nothing is built on a broken change
                job.update(ci_fixes=job.get("ci_fixes", 0) + 1, fixing=True)
                job.pop("fix_from", None)
                self._queue_again(job, f"CI fix {job['ci_fixes']} of {self.settings.max_ci_fixes}: "
                                       f"{', '.join(job['ci']['failed'])}")
            elif needs:
                job.update(stage="needs-human", reason="ci-failing", note=needs, holding=True)
            else:
                job["note"] = ready_note(job)
            if job == before:
                return
            self.store.save(job)
        log.info("%s: %s %s", job["id"], job["stage"], job["note"])

    # ---- the base branch's own checks ----
    def _save_red(self, job):
        """Keep the job's list of checks red on its base where its agents are given it."""
        path = self.store.folder(job["id"]) / "base-red.md"
        if job.get("base_red"):
            write(path, ci.red_note(job["base_red"]))
        else:
            path.unlink(missing_ok=True)

    def _read_base(self, job, latest=None):
        """Learn what is red on the job's base so far, without waiting for checks still running.
        If that base is the base branch's latest commit, the project's mark is brought up to date."""
        if job.get("base_done"):
            return
        try:
            repo = self.publisher.repo(job["project"])
            if not repo:
                return
            base = job.get("ci_base") or job["base_commit"]  # a track's earlier subtasks are not the base
            checks = self.publisher.github.checks(repo, base)
        except Exception as error:  # looked at again before the next step, and once published
            log.warning("%s: could not read the base commit's CI: %s", job["id"], error)
            return
        if base == latest:
            self._mark_base(job["project"], latest, checks)
        job.update(base_red=ci.names(checks), base_done=ci.overall(checks) not in (None, "pending"))
        self._save_red(job)
        self.store.save(job)

    def _look_at_bases(self):
        """Mark the projects whose base branch is red, and unmark those that are green again."""
        if not self.publisher.github:
            return
        wanted = set(red_bases(self.home)) | {job["project"] for job in self.store.all()
                                              if job.get("stage") not in FINAL}
        for project in sorted(wanted):
            if time.monotonic() - self._base_looked.get(project, float("-inf")) < self.base_seconds:
                continue
            self._base_looked[project] = time.monotonic()
            try:
                repo = self.publisher.repo(project)
                if repo:
                    _, latest = self.publisher.prepare(project)
                    self._mark_base(project, latest, self.publisher.github.checks(repo, latest))
            except Exception as error:
                log.warning("%s: could not read its base branch's CI: %s", project, error)
                self.alerts.failure(error)

    def _mark_base(self, project, commit, checks):
        red, state = ci.names(checks), ci.overall(checks)
        with self._lock:
            marked = red_bases(self.home)
            before = dict(marked)
            if red:
                if project not in marked:
                    log.warning("%s: its base branch is red: %s", project, ", ".join(red))
                    self.alerts.red_base(project, red)
                marked[project] = {"commit": commit, "checks": red}
            elif state not in (None, "pending"):
                marked.pop(project, None)
            if marked != before:
                write(self.home / "bases.json", json.dumps(marked, indent=2))

    def _record(self, job_id, **changes):
        """Change a job that is not running, unless it has been ended or taken meanwhile."""
        with self._lock:
            job = self.store.load(job_id)
            if not job or job_id in self.slots or (job.get("stage") in FINAL and "stage" in changes):
                return
            job.update(changes)
            self.store.save(job)
        log.info("%s: %s %s", job_id, job["stage"], job["note"])

    # ---- tracks ----
    def _held_by_another(self, job):
        return bool(job.get("track")) and bool(
            tracks.holder(self.store.all(), job["project"], job["track"], but=job["id"]))

    def _superseded(self, job):
        """Whether CI and conflicts are no longer this job's to follow: a later one is on top of it, or one
        is being built to be."""
        if not job.get("track"):
            return False
        last = tracks.last_published(self.store.all(), job["project"], job["track"])
        return bool(last) and last["id"] != job["id"] or self._held_by_another(job)

    def _below(self, job):
        """The ready jobs whose commits this one's commit is built on."""
        if not job.get("track"):
            return []
        return [other for other in tracks.published(self.store.all(), job["project"], job["track"])
                if other["branch"] == job["branch"] and other["stage"] == "ready" and other["id"] != job["id"]
                and other["pushed"] < job.get("pushed", 0)]

    def _complete_tracks(self):
        try:
            found = self.store.all()
            for project, name in {(job["project"], job["track"]) for job in found if job.get("track")}:
                if not tracks.holder(found, project, name):
                    with self._lock:
                        self.source.complete(project, name)
        except Exception as error:  # the queue is only tidied
            log.warning("could not check off finished tracks: %s", error)

    def _state_of(self, job):
        """"open", "merged" or "closed": where a published job's change is."""
        if job.get("stage") in ("merged", "closed"):
            return job["stage"]
        if job.get("pr_url"):
            return self.publisher.github.state(job["pr_url"]) if self.publisher.github else "open"
        return "merged" if self.publisher.merged(job) else "open"

    def _place(self, job, clone, latest):
        """Put a track's job on top of what the track has published, or on the base branch if that has been
        merged. True if that left conflicts, and the job has been sent back to the builder to settle them."""
        folder = self.store.folder(job["id"])
        last = tracks.last_published(self.store.all(), job["project"], job["track"])
        state = self._state_of(last) if last else None
        conflicted = []
        if job.get("commit"):  # a rework
            if state == "open" and last["branch"] == job["branch"] and last["commit"] != job["commit"]:
                # others were published on top since: what it did is in there, so only the fix is its change
                (folder / "change.patch").unlink(missing_ok=True)
                self._move_base(job, last["commit"], last["ci_base"])
                job["commit"] = last["commit"]
            if job.get("rebase") and latest != job["ci_base"]:
                # the whole track goes onto the new base, not only this job's part of it
                write(folder / "change.patch", self.publisher.diff(clone, job["ci_base"], job["commit"]))
                job["base_commit"] = job["ci_base"]
        elif state == "closed":
            raise NeedsHuman("its track's pull request was closed without merging")
        elif not job["base_commit"]:
            if state == "open":
                job.update(base_commit=last["commit"], ci_base=last["ci_base"], branch=last["branch"],
                           ci_fixes=last.get("ci_fixes", 0), named_red=last.get("named_red", []))
            else:
                job.update(base_commit=latest, ci_base=latest,
                           branch=self.publisher.free_branch(clone, f"factory/{job['track']}"))
        elif state == "merged" and last["branch"] == job["branch"]:  # merged while this one was being made
            patch, conflicted = self.publisher.rebase(clone, job["base_commit"], saved_patch(folder), latest)
            branch = self.publisher.free_branch(clone, f"factory/{job['track']}")
            write(folder / "change.patch", patch)
            self._move_base(job, latest, latest)
            job.update(branch=branch, ci_fixes=0, named_red=[])
        sent_back = bool(conflicted) and job["next"] not in ("spec", "build")
        if conflicted:
            self._add_conflict_note(job, conflicted)
        if sent_back:
            self._send_back(job)
        self.store.save(job)
        return sent_back

    def _move_base(self, job, base, ci_base):
        job.update(base_commit=base, ci_base=ci_base, base_red=[], base_done=False)
        self._save_red(job)

    def _add_conflict_note(self, job, conflicted):
        self._add_note(job["id"], "The base branch has moved on, and the change is now on the latest one. "
                                  "Settle the conflicts marked in these files, keeping what both sides "
                                  f"meant to do: {named(conflicted)}")

    # ---- the life of one job ----
    def run_job(self, job):
        log.info("%s: started at %s", job["id"], job["next"])
        try:
            self._drive(job)
            job.update(ci=None, conflict=False, fixing=False, published=now())  # CI starts over
            outcome = {"stage": "ready", "reason": None, "note": ready_note(job), "holding": False}
        except Over as over:
            outcome = {"stage": over.state, "reason": None, "note": ENDED[over.state], "pr_state": over.state}
        except Waiting:
            outcome = self._waiting_outcome()
        except NeedsHuman as error:
            outcome = {"stage": "needs-human", "reason": error.reason, "note": str(error)}
        except Exception as error:  # never leave a job looking as if it were still running
            if self._stopping:
                raise Shutdown
            if self.slots[job["id"]].cut_off:  # its sandbox was closed under it
                outcome = self._waiting_outcome()
            else:
                log.exception("%s: failed", job["id"])
                outcome = {"stage": "needs-human", "reason": "failed", "note": str(error)}
        self._finish(job, outcome)
        log.info("%s: %s %s", job["id"], job["stage"], job["note"])
        if job.get("track") and job["stage"] == "ready":
            self._note_below(job)
        self._complete_tracks()

    def _waiting_outcome(self):
        found = self.limits.waiting()
        why = f"{found[0]}; carries on by itself after {limiting.clock(found[1])}" if found else "waiting for a slot"
        return {"stage": "queued", "reason": None, "note": why,
                "answered": datetime.datetime.now(datetime.timezone.utc).isoformat()}

    def _note_below(self, job):
        """The subtasks under this one are now followed through it."""
        where = f"pull request #{job['pr_url'].rsplit('/', 1)[-1]}" if job.get("pr_url") else job["branch"]
        for other in self._below(job):
            self._record(other["id"], ci=None, conflict=False, note=f"in {where} with the rest of its track")

    def _finish(self, job, outcome):
        """Record how the run ended and free the slot, in one go, so that no decision falls between."""
        with self._lock:
            halt, over = self.slots[job["id"]].halt, self.slots[job["id"]].over
            if over and halt != "reject":
                outcome = {"stage": over, "reason": None, "note": ENDED[over], "pr_state": over}
            elif halt == "reject":
                outcome = {"stage": "rejected", "reason": None, "note": "rejected by you",
                           "decision": "REJECT (human)"}
            elif halt and (outcome["reason"] == "failed" or outcome["stage"] == "queued"):
                outcome = {"stage": "needs-human", "reason": "stopped", "note": "stopped by you"}
            job.update(outcome)
            self.store.save(job)
            (self.store.folder(job["id"]) / "halt").unlink(missing_ok=True)
            del self.slots[job["id"]]

    def _move(self, job, stage, **changes):
        job.update(stage=stage, note="", **changes)
        self.store.save(job)

    def _check_limit(self):
        if self.limits.waiting():
            raise Waiting

    def _limit_reached(self, reached, job):
        """Record a usage limit, and end what runs in sandboxes. A daily spending limit ends nothing: each run
        was only given money that was there."""
        if reached.until:
            self.limits.hit(reached.until)
            self._cut_off(job)

    def _cut_off(self, job):
        """A usage limit is reached: end what the other jobs have running. `job`'s own run has already ended."""
        with self._lock:
            for job_id, slot in self.slots.items():
                if slot.live:
                    slot.cut_off = True
                    if job_id != job["id"]:  # its own are ended by the step failing
                        for sandbox in slot.live:
                            sandbox.close()

    def _step(self, job, name, work, reason="failed", claude=False):
        """One piece of work that succeeds, or is retried once with a fresh session. A failure that the Mac
        sleeping may have caused does not count. `claude`: it is part of running agents, which waits for limits."""
        failures = 0
        while True:
            self._check_halt(job["id"])
            if claude:
                self._check_limit()
            before = host.clocks()
            try:
                done = work()
                if claude and self.limits.usage_reached():  # a run went through, and found paid usage begun
                    self._cut_off(job)
                return done
            except NeedsHuman:
                raise  # trying again would not help
            except limiting.LimitReached as reached:
                self._limit_reached(reached, job)
                raise Waiting
            except calling.RunCapReached as error:
                raise NeedsHuman(f"{name}: {error}", "spending-cap")
            except Exception as error:
                self._check_halt(job["id"])  # it failed because it was stopped
                if claude:
                    self._check_limit()
                self.alerts.failure(error)
                if host.slept_since(before):
                    log.warning("%s was cut off by sleep, running it again: %s", name, error)
                    continue
                failures += 1
                if failures == 2:
                    raise NeedsHuman(f"{name} failed twice: {error}", reason)
                log.warning("%s failed, retrying: %s", name, error)

    def _drive(self, job):
        """Do the job's steps from job["next"] on, until it is published."""
        clone, latest = self._step(job, "preparing the clone", lambda: self.publisher.prepare(job["project"]))
        if job.get("track"):
            self._step(job, "finding its place on the track", lambda: self._place(job, clone, latest))
        else:
            job["base_commit"] = job["base_commit"] or latest
        if job.get("rebase"):
            self._step(job, "bringing the change onto the latest base", lambda: self._rebase(job, clone, latest))
        self._read_base(job, latest)
        while True:
            self._rounds(job, clone)
            if job["next"] == "approval":
                self._approve(job, clone)
            if self._publish(job, clone):
                return

    def _rounds(self, job, clone):
        """Write the spec, then build and review until every reviewer passes."""
        folder = self.store.folder(job["id"])
        with contextlib.ExitStack() as kept:  # the builder's sandbox lasts while there are rounds
            builder = None

            def the_builder():
                nonlocal builder
                if not builder:
                    builder = kept.enter_context(self._sandbox(clone, job, saved_patch(folder), reviewing=False))
                    job["builder"] = builder.name  # so that its work can be saved after a crash
                    self.store.save(job)
                return builder

            if job["next"] == "spec":
                sandbox = the_builder()
                self._move(job, "spec")
                spec = self._step(job, "spec", lambda: self._call("spec-writer", sandbox, job), claude=True)["report"]
                write(folder / "spec.md", spec)
                job.update(next="build", round=1)
            while job["next"] in ("build", "review"):
                if job["next"] == "build":
                    self._build(job, clone, the_builder())
                    builder.stop()  # one running sandbox per job
                self._review(job, clone)
                if all(verdict == "PASS" for verdict in job["reviews"].values()):
                    job["next"] = "approval"
                elif job["round"] >= job["round_limit"]:
                    raise NeedsHuman("review rounds used up" + also_changed(self._change(clone, job)), "rounds")
                else:
                    self._end_round(job)
                    job["next"] = "build"
                    self._new_round(job)

    def _rebase(self, job, clone, latest):
        """Move the job onto the latest base, leaving any conflicts in the change for the builder."""
        folder = self.store.folder(job["id"])
        if latest != job["base_commit"]:
            patch, conflicted = self.publisher.rebase(clone, job["base_commit"], saved_patch(folder), latest)
            if conflicted:
                self._add_conflict_note(job, conflicted)
            write(folder / "change.patch", patch)
            self._move_base(job, latest, latest if job.get("track") else None)
            if conflicted and job["next"] not in ("spec", "build"):
                self._send_back(job)
        job["rebase"] = False
        self.store.save(job)

    def _end_round(self, job):
        if len(job["history"]) < job["round"]:
            job["history"].append(dict(job["reviews"]))

    def _new_round(self, job):
        job.update(round=job["round"] + 1, reviews=dict.fromkeys(calling.REVIEWERS, "pending"))

    def _build(self, job, clone, sandbox):
        folder = self.store.folder(job["id"])
        if job.get("fixing") and "fix_from" not in job:  # what a CI fix has to change
            job["fix_from"] = digest(saved_patch(folder))
        self._move(job, "build")
        self._read_base(job)
        try:
            built = self._step(job, "build", lambda: self._call(
                "builder", sandbox, job, spec=read_text(folder / "spec.md"),
                reviews=saved_reviews(folder, job["round"] - 1)), claude=True)
            patch, shots = sandbox.staged_patch(), sandbox.screenshots()
        except BaseException:  # `stop` too
            self._salvage(job, clone, sandbox)
            raise
        report = built["report"]
        if job.get("fixing"):  # the first build of a CI fix
            self._check_ci_fix(job, built, patch)
            job["fixing"] = False
            job.pop("fix_from", None)
        change = self._keep_patch(clone, job, patch)  # work is saved out of the sandbox
        self._save_screenshots(folder, shots)
        self._add_build(job, report)
        refuse_ci(change)
        job["next"] = "review"
        self.store.save(job)

    def _add_build(self, job, report):
        path = self.store.folder(job["id"]) / "build.md"
        write(path, read_text(path) + f"## Round {job['round']}\n\n{report}\n")

    def _check_ci_fix(self, job, built, patch):
        """A failure that is not the change's doing, or a fix that fixes nothing, goes to the engineer."""
        why = " ".join(built["not_this_change"].split())[:LONGEST_REASON]
        unchanged = digest(patch) == job["fix_from"]
        if why or unchanged:
            self._add_build(job, built["report"])
        if why:
            raise NeedsHuman(f"CI failed, but not because of this change: {why}", "not-this-change")
        if unchanged:
            raise NeedsHuman("CI still fails, and the fix changed nothing", "ci-failing")

    def _keep_patch(self, clone, job, patch):
        """Save a change from a sandbox, unless it is one that must not come out."""
        try:
            change = guards.inspect(clone, job["base_commit"], patch)
        except guards.Unsafe as why:
            raise NeedsHuman(f"the change was refused: {why}")
        write(self.store.folder(job["id"]) / "change.patch", patch)
        return change

    def _change(self, clone, job):
        """What the saved change touches."""
        return guards.inspect(clone, job["base_commit"], saved_patch(self.store.folder(job["id"])))

    def _salvage(self, job, clone, sandbox):
        """Save what a builder that did not finish has done so far, as far as that can still be done."""
        with self._lock:
            self.slots[job["id"]].live.discard(sandbox)  # no longer to be stopped
        if not self._save_work(job, clone, sandbox) and self._stopping:
            sandbox.keep = True  # the next start tries again

    def _save_work(self, job, clone, sandbox):
        """False if the change and screenshots could not be got out of the sandbox."""
        try:
            patch = sandbox.salvage()
            try:
                self._keep_patch(clone, job, patch)
            except NeedsHuman as refused:  # it must not come out, and trying again would not change that
                log.warning("%s: %s", job["id"], refused)
            self._save_screenshots(self.store.folder(job["id"]), sandbox.screenshots())
        except Exception as error:
            log.warning("%s: could not save the unfinished work: %s", job["id"], error)
            return False
        return True

    def _save_screenshots(self, folder, found):
        """Make the job's screenshots what the builder's are now."""
        shots = folder / "screenshots"
        for old in shots.glob("*.png"):
            if old.name not in found:
                old.unlink()
        for name, data in list(found.items())[:guards.MOST_SCREENSHOTS]:
            if guards.is_screenshot(name, data):
                write(shots / name, data)
            else:
                log.warning("left behind a screenshot with a bad name, size or content: %r", name[:100])

    def _review(self, job, clone):
        """The reviewers still to report this round, in parallel, sharing one fresh sandbox."""
        self._move(job, "review")
        self._read_base(job)
        folder = self.store.folder(job["id"])
        round_folder = folder / f"round-{job['round']}"
        wanted = [kind for kind in calling.REVIEWERS if job["reviews"][kind] == "pending"]
        if not wanted:
            return
        inputs = {"spec": read_text(folder / "spec.md"), "build": read_text(folder / "build.md")}
        with self._sandbox(clone, job, saved_patch(folder)) as sandbox:
            with concurrent.futures.ThreadPoolExecutor(len(wanted)) as pool:
                try:
                    running = {
                        pool.submit(self._step, job, f"{kind} review",
                                    lambda kind=kind, facts=dict(job): self._call(f"reviewer-{kind}", sandbox, facts,
                                                                                  **inputs), claude=True): kind
                        for kind in wanted}
                    failed = None
                    for done in concurrent.futures.as_completed(running):  # only this thread writes
                        kind = running[done]
                        try:
                            review = done.result()
                        except (NeedsHuman, Shutdown, Waiting) as error:
                            failed = error  # let the others finish: their reviews are kept
                            continue
                        write(round_folder / f"review-{kind}.md", review_text(review))
                        job["reviews"][kind] = review["verdict"]
                        self.store.save(job)
                except BaseException:  # `stop`: end the agents, or the pool would wait for them
                    sandbox.close()
                    raise
        if failed:
            raise failed

    def _approve(self, job, clone):
        folder = self.store.folder(job["id"])
        self._move(job, "approval")
        with self._sandbox(clone, job, saved_patch(folder)) as sandbox:
            decision = self._step(job, "approval", lambda: self._call(
                "approver", sandbox, job, spec=read_text(folder / "spec.md"),
                build=read_text(folder / "build.md"), reviews=saved_reviews(folder, job["round"])), claude=True)
        write(folder / "decision.md", decision_text(decision))
        job["decision"] = decision["decision"]
        subject = (decision["commit_message"].strip().splitlines() or [""])[0]
        job["subject"] = "".join(c for c in subject if c.isprintable())[:LONGEST_SUBJECT] or None
        change = self._change(clone, job)
        if decision["decision"] == "ESCALATE":
            raise NeedsHuman((decision["for_human"] or "the approver escalated") + also_changed(change), "escalated")
        if change.agent_files:  # whatever the approver says
            raise NeedsHuman(f"it changes what instructs Claude here: {named(change.agent_files)}", "agent-files")
        job["next"] = "publish"

    def _publish(self, job, clone):
        """False if the job's track has moved under it, and there is more to do before it can be published."""
        self._move(job, "approval")
        if job.get("track") and self._step(job, "publishing", lambda: self._place(
                job, *self.publisher.prepare(job["project"])), "publishing"):
            return False
        refuse_ci(self._change(clone, job))  # never pushed, however the job got here
        if self.approvals and self._step(job, "publishing",
                                         lambda: self.approvals.ci_changed(job["project"]), "publishing"):
            raise NeedsHuman("CI workflows changed since you approved the project: approve it again on the "
                             "dashboard, then Retry", "ci-changed")
        patch = saved_patch(self.store.folder(job["id"]))
        done = self._step(job, "publishing", lambda: self._push(job, patch), "publishing")
        if done.get("pr_state") in ENDED:
            if job.get("track") and not job.get("commit"):
                return False  # the track was merged just now, without this job: it is placed again
            job.update(done)
            raise Over(job["pr_state"])
        job.update(done, pushed=time.time())
        return True

    def _push(self, job, patch):
        message = job.get("subject") or job["title"]
        if not job.get("track"):
            return self.publisher.publish(job, patch, message)
        found = self.store.all()
        before = tracks.published(found, job["project"], job["track"])
        last = before[-1] if before else None
        url = job.get("pr_url")
        if not url and last and last.get("pr_url") and self._state_of(last) == "open":
            url = last["pr_url"]  # later subtasks are added to the same pull request
        done = [other for other in before if other["branch"] == job["branch"]]
        if job["id"] not in [other["id"] for other in done]:
            done.append(job)
        job["left"] = self.source.remaining(job["project"], job["track"])
        track = {"name": job["track"], "title": job["parent"], "done": done, "left": job["left"]}
        return self.publisher.publish({**job, "pr_url": url}, patch, message, track)

    def _call(self, role, sandbox, job, **inputs):
        return calling.call(self.agents, role, sandbox, {"job": dict(job), **inputs})

    @contextlib.contextmanager
    def _sandbox(self, clone, job, patch=None, reviewing=True):
        """A sandbox that lasts as long as the block, carrying the staged change if there is one.

        A reviewing one has the base branch's CLAUDE.md and .claude/ on disk, whatever the change does to them.
        """
        change = guards.inspect(clone, job["base_commit"], patch)

        def create():
            sandbox = self.sandboxes.create(clone, job)
            try:
                sandbox.apply(patch)
                if reviewing:
                    sandbox.use_base(change.agent_files)
            except Exception:
                sandbox.remove()
                raise
            return sandbox

        sandbox = self._step(job, "creating a sandbox", create, claude=True)
        try:
            with self._lock:
                self.slots[job["id"]].live.add(sandbox)
            self._check_halt(job["id"])
            yield sandbox
        finally:
            with self._lock:
                self.slots[job["id"]].live.discard(sandbox)
            if not sandbox.keep:
                sandbox.remove()


def named(paths):
    shown = ", ".join(repr(path)[1:-1][:100] for path in paths[:5])
    return shown + (f" and {len(paths) - 5} more" if len(paths) > 5 else "")


def also_changed(change):
    return f". It also changes what instructs Claude here: {named(change.agent_files)}" if change.agent_files else ""


def refuse_ci(change):
    if change.ci:
        raise NeedsHuman(f"it changes CI config, which the factory never pushes: {named(change.ci)}", "ci-config")


def read_text(path):
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def digest(patch):
    return None if patch is None else hashlib.sha256(patch).hexdigest()


def saved_patch(folder):
    path = folder / "change.patch"
    return path.read_bytes() if path.is_file() else None


def saved_reviews(folder, round_number):
    return {kind: path.read_text(encoding="utf-8") for kind in calling.REVIEWERS
            if (path := folder / f"round-{round_number}" / f"review-{kind}.md").is_file()}


def review_text(review):
    findings = "".join(f"{n}. [{f['severity']}] `{f['location']}`: {f['problem']} Fix: {f['fix']}\n"
                       for n, f in enumerate(review["findings"], 1))
    verified = "".join(f"- {line}\n" for line in review["verified"])
    return f"VERDICT: {review['verdict']}\n\n## Findings\n{findings}\n## Verified\n{verified}"


def decision_text(decision):
    why = "".join(f"- {line}\n" for line in decision["why"])
    human = f"\n## For the human\n{decision['for_human']}\n" if decision["decision"] == "ESCALATE" else ""
    return f"{decision['decision']}\n\n## Why\n{why}{human}\n## Commit message\n{decision['commit_message']}\n"
