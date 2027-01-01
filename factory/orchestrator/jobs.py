"""Job running: ordinary code decides every step, and is the only writer of job.json."""
import concurrent.futures
import contextlib
import datetime
import json
import logging
import os
import re

import agents as calling
import templates

log = logging.getLogger("orchestrator")


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def write(path, data):
    """Replace a file in one go, so that a reader never sees half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data if isinstance(data, bytes) else data.encode())
    os.replace(temporary, path)


class NeedsHuman(Exception):
    pass


class JobStore:
    def __init__(self, home, on_save=None):
        self.root = home / "jobs"
        self.on_save = on_save

    def folder(self, job_id):
        return self.root / job_id

    def all(self):
        found = []
        for path in sorted(self.root.glob("*/job.json")):
            with contextlib.suppress(ValueError, OSError):
                job = json.loads(path.read_text(encoding="utf-8"))
                job.setdefault("note", "")
                found.append(job)
        return found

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
        write(self.folder(job["id"]) / "job.json", json.dumps(job, indent=2))
        if self.on_save:
            self.on_save(job)


class Runner:
    def __init__(self, home, settings, source, agents, sandboxes, publisher, on_save=None, templates=None):
        self.settings = settings
        self.source = source
        self.agents = agents
        self.sandboxes = sandboxes
        self.publisher = publisher
        self.templates = templates  # none with fake sandboxes
        self.store = JobStore(home, on_save)
        self.current = None  # the id of the job being run now

    # ---- taking work ----
    def run_next(self):
        """Turn one queued item into a job and drive it until it stops. False if there is none."""
        item, template = self._next_item()
        if not item:
            return False
        job_id = self.current = self.store.claim_id(item.text)
        job = {"id": job_id, "project": item.project, "title": item.text, "feature": item.text,
               "source": {"type": item.origin}, "branch": f"factory/{job_id}", "base_commit": None,
               "stage": "queued", "round": 0, "round_limit": self.settings.max_rounds,
               "reviews": dict.fromkeys(calling.REVIEWERS, "pending"), "history": [], "decision": None,
               "note": "", "created": now()}
        if template:
            job["template"] = template
        self.store.save(job)
        if not self.source.taken(item, job_id):  # the line changed under us: no job after all
            (self.store.folder(job_id) / "job.json").unlink()
            self.store.folder(job_id).rmdir()
            return True
        self.run_job(job)
        return True

    def _next_item(self):
        """The first queued item whose project is not held, and the template to run it on."""
        held = set()
        for item in self.source.usable():
            if not self.templates:
                return item, None
            if item.project not in held:
                try:
                    return item, self.templates.ensure(item.project)
                except templates.Held:
                    held.add(item.project)
        return None, None

    # ---- the life of one job ----
    def run_job(self, job):
        log.info("%s: started", job["id"])
        try:
            self._drive(job)
        except NeedsHuman as reason:
            self._move(job, "needs-human", note=str(reason))
        except Exception as error:  # never leave a job looking as if it were still running
            log.exception("%s: failed", job["id"])
            self._move(job, "needs-human", note=str(error))
        log.info("%s: %s %s", job["id"], job["stage"], job["note"])

    def _move(self, job, stage, **changes):
        job.update(stage=stage, **changes)
        self.store.save(job)

    def _step(self, name, work):
        """One piece of work that succeeds, or is retried once with a fresh session."""
        try:
            return work()
        except Exception as first:
            log.warning("%s failed, retrying: %s", name, first)
        try:
            return work()
        except Exception as error:
            raise NeedsHuman(f"{name} failed twice: {error}")

    def _drive(self, job):
        folder = self.store.folder(job["id"])
        clone, job["base_commit"] = self._step("preparing the clone",
                                               lambda: self.publisher.prepare(job["project"]))
        with self._sandbox(clone, job) as builder:
            self._move(job, "spec")
            spec = self._step("spec", lambda: self._call("spec-writer", builder, job))["report"]
            write(folder / "spec.md", spec)
            built, reviews = "", {}
            while True:
                self._move(job, "build", round=job["round"] + 1,
                           reviews=dict.fromkeys(calling.REVIEWERS, "pending"))
                report = self._step("build", lambda: self._call(
                    "builder", builder, job, spec=spec, reviews=reviews))["report"]
                built += f"## Round {job['round']}\n\n{report}\n"
                write(folder / "build.md", built)
                patch = builder.staged_patch()
                write(folder / "change.patch", patch)  # work is saved out of the sandbox
                self._save_screenshots(folder, builder.screenshots())
                builder.stop()  # one running sandbox per job
                reviews = self._review(job, clone, patch, spec=spec, build=built)
                if all(verdict == "PASS" for verdict in job["reviews"].values()):
                    break
                if job["round"] >= job["round_limit"]:
                    raise NeedsHuman("review rounds used up")
                job["history"].append(dict(job["reviews"]))
        self._approve(job, clone, patch, spec=spec, build=built, reviews=reviews)

    def _save_screenshots(self, folder, found):
        """Make the job's screenshots what the builder's are now."""
        shots = folder / "screenshots"
        for old in shots.glob("*.png"):
            if old.name not in found:
                old.unlink()
        for name, data in found.items():
            write(shots / name, data)

    def _review(self, job, clone, patch, **inputs):
        """The four reviewers in parallel, sharing one fresh sandbox."""
        self._move(job, "review")
        round_folder = self.store.folder(job["id"]) / f"round-{job['round']}"
        reviews = {}
        with self._sandbox(clone, job, patch) as sandbox:
            with concurrent.futures.ThreadPoolExecutor(len(calling.REVIEWERS)) as pool:
                try:
                    running = {
                        pool.submit(self._step, f"{kind} review",
                                    lambda kind=kind, facts=dict(job): self._call(f"reviewer-{kind}", sandbox, facts,
                                                                                  **inputs)): kind
                        for kind in calling.REVIEWERS}
                    failed = None
                    for done in concurrent.futures.as_completed(running):  # only this thread writes
                        kind = running[done]
                        try:
                            review = done.result()
                        except NeedsHuman as error:
                            failed = error  # let the others finish: their reviews are kept
                            continue
                        reviews[kind] = review_text(review)
                        write(round_folder / f"review-{kind}.md", reviews[kind])
                        job["reviews"][kind] = review["verdict"]
                        self.store.save(job)
                except BaseException:  # `stop`: end the agents, or the pool would wait for them
                    sandbox.close()
                    raise
        if failed:
            raise failed
        return reviews

    def _approve(self, job, clone, patch, **inputs):
        self._move(job, "approval")
        with self._sandbox(clone, job, patch) as sandbox:
            decision = self._step("approval", lambda: self._call("approver", sandbox, job, **inputs))
        write(self.store.folder(job["id"]) / "decision.md", decision_text(decision))
        job["decision"] = decision["decision"]
        if decision["decision"] == "ESCALATE":
            raise NeedsHuman(decision["for_human"] or "the approver escalated")
        subject = (decision["commit_message"].strip().splitlines() or [job["title"]])[0]
        self._step("publishing", lambda: self.publisher.publish(job, patch, subject))
        self._move(job, "ready", note=f"committed to {job['branch']}; push or merge it yourself")

    def _call(self, role, sandbox, job, **inputs):
        return calling.call(self.agents, role, sandbox, {"job": dict(job), **inputs})

    @contextlib.contextmanager
    def _sandbox(self, clone, job, patch=None):
        """A sandbox that lasts as long as the block, carrying the staged change if there is one."""
        def create():
            sandbox = self.sandboxes.create(clone, job)
            try:
                sandbox.apply(patch)
            except Exception:
                sandbox.remove()
                raise
            return sandbox

        sandbox = self._step("creating a sandbox", create)
        try:
            yield sandbox
        finally:
            sandbox.remove()


def review_text(review):
    findings = "".join(f"{n}. [{f['severity']}] `{f['location']}`: {f['problem']} Fix: {f['fix']}\n"
                       for n, f in enumerate(review["findings"], 1))
    verified = "".join(f"- {line}\n" for line in review["verified"])
    return f"VERDICT: {review['verdict']}\n\n## Findings\n{findings}\n## Verified\n{verified}"


def decision_text(decision):
    why = "".join(f"- {line}\n" for line in decision["why"])
    human = f"\n## For the human\n{decision['for_human']}\n" if decision["decision"] == "ESCALATE" else ""
    return f"{decision['decision']}\n\n## Why\n{why}{human}\n## Commit message\n{decision['commit_message']}\n"
