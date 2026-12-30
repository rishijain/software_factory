#!/usr/bin/env python3
"""Serve the dashboard and take the human's decision on a job.

usage: python3 factory/dashboard.py [port]     (default 8765, this machine only)

Approve, hold, resume and reject only edit that job's job.json. Request changes starts
Claude Code in the background to run `/factory rework`; its final report (or error) goes to
jobs/<id>/rework-run.log. A job that is ready and has a GitHub origin gets a pull request
(open_pr.py). Its CI is then checked every 30 seconds (ci.py); a failure with a readable log
starts a rework by itself. Nothing here merges.
"""
import datetime, fcntl, json, os, re, shlex, shutil, subprocess, sys, threading, time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import ci
import track
from open_pr import open_pr, project_of

HERE = os.path.dirname(os.path.abspath(__file__))
JOB_ID = re.compile(r"^\d{3,}-[A-Za-z0-9-]+$")
RUNS = {}  # job id -> (claude process, the job's (round, stage) when it started)
LOCK = threading.Lock()  # one decision at a time, so a double click can't start two runs


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def job_path(root, job_id, *parts):
    return os.path.join(root, "jobs", job_id, *parts)


def opening_pr(root, job_id):
    """True while open_pr.py, run from here or by the factory, holds the job's lock."""
    try:
        with open(job_path(root, job_id, "pr.lock")) as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        pass
    return False


def run_states(root):
    """Background work by job: "pr" while its PR is being opened or updated. For a rework that
    hasn't taken hold, "starting", or "failed" if claude quit without starting a round."""
    states = {job_id: "pr" for job_id in os.listdir(os.path.join(root, "jobs")) if opening_pr(root, job_id)}
    for job_id, (process, before) in list(RUNS.items()):
        try:
            job = json.loads(read(job_path(root, job_id, "job.json")))
        except ValueError:
            continue  # being rewritten; the next poll will see it
        if (job.get("round"), job.get("stage")) == before:
            states[job_id] = "starting" if process.poll() is None else "failed"
    return states


def rework(root, job_id, note, stages=("needs-human",)):
    """Start `/factory rework` in a new headless Claude Code session."""
    job = json.loads(read(job_path(root, job_id, "job.json")))
    note = " ".join(str(note).split())
    if job.get("stage") not in stages:
        raise ValueError(f"{job_id} is not waiting for a human (stage: {job.get('stage')})")
    if run_states(root).get(job_id) == "starting":
        raise ValueError(f"a rework of {job_id} is already starting")
    if not note or len(note) > 2000:
        raise ValueError("write what should change, in 2000 characters or fewer")
    claude = shutil.which("claude")
    if not claude:
        raise ValueError("can't find the claude command on the PATH of the dashboard server")
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")}
    if job.get("track"):
        other = track.holder(root, job["track"], but=job_id)
        if other:
            raise ValueError(f"track {job['track']} is busy with {other['id']}; rework {job_id} after it")
    with open(job_path(root, job_id, "rework-run.log"), "w") as log:
        # An argument list, not a shell, so the note is only ever text.
        process = subprocess.Popen(
            [claude, "-p", f"/factory rework {job_id} {note}", "--permission-mode", "auto"],
            cwd=os.path.dirname(root), env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True)  # Ctrl+C on the dashboard leaves the run going
    RUNS[job_id] = (process, (job.get("round"), job.get("stage")))
    return job


def decide(root, job_id, action):
    """Apply one decision. Only a job that is waiting for a human can be decided."""
    path = job_path(root, job_id, "job.json")
    job = json.loads(read(path))
    if job.get("stage") != "needs-human":
        raise ValueError(f"{job_id} is not waiting for a human (stage: {job.get('stage')})")
    if run_states(root).get(job_id) == "starting":
        raise ValueError(f"a rework of {job_id} is starting")
    if action == "approve":
        job.update(stage="ready", decision="APPROVE (human)", note="approved by human", hold=False)
    elif action == "reject":
        job.update(stage="rejected", decision="REJECT (human)", note="rejected by human", hold=False)
    elif action in ("hold", "resume"):
        job["hold"] = action == "hold"
    else:
        raise ValueError("unknown action")
    save_job(path, job)
    return job


def save_job(path, job):
    job["updated"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(job, f, indent=2)
    os.replace(path + ".tmp", path)


def try_pr(root, job_id):
    try:
        open_pr(root, job_id)
    except (RuntimeError, ValueError, KeyError, OSError) as e:
        print(f"{job_id}: PR not opened: {e}", file=sys.stderr)  # also saved on the job


def watch_ready(root):
    """Open the PR for any ready job that has none, however it became ready."""
    while True:
        jobs = os.path.join(root, "jobs")
        for job_id in os.listdir(jobs):
            try:
                job = json.loads(read(job_path(root, job_id, "job.json")))
            except ValueError:
                continue
            # pr_waiting: a draft track PR, to be marked ready even if its last subtask was rejected
            waiting = not job.get("pr_url") or job.get("pr_waiting")
            if job.get("stage") == "ready" and waiting and not job.get("pr_error"):
                try_pr(root, job_id)
        time.sleep(5)


def check_ci(root, job_id):
    """Read CI for a ready job's PR. A failure with a log goes back to rework, up to max_ci_fixes times in a row."""
    path, folder = job_path(root, job_id, "job.json"), job_path(root, job_id)
    job = json.loads(read(path))
    if job.get("stage") != "ready" or not job.get("pr_url") or ci.load(folder).get("pr_state") in ("MERGED", "CLOSED"):
        return
    result = ci.check(folder, job["pr_url"], project_of(root, job)["path"])
    if not result["report"]:
        return
    limit = json.loads(read(os.path.join(root, "config.json"))).get("max_ci_fixes", 2)
    with LOCK:
        job = json.loads(read(path))
        if job.get("stage") != "ready" or run_states(root).get(job_id) in ("starting", "pr"):
            return
        if job.get("track") and track.holder(root, job["track"], but=job_id):
            return  # the worktree is in use; a later poll finds the same failure
        state = ci.load(folder)
        if state.get("fixes", 0) >= limit:
            job.update(stage="needs-human", note=f"CI still fails after {limit} automatic fixes")
            save_job(path, job)
        else:
            rework(root, job_id, f"CI failed on the pull request. Find the cause in factory/jobs/{job_id}/ci-failure.md "
                                 "and fix it.", stages=("ready",))
            state["fixes"] = state.get("fixes", 0) + 1
        state["fix_sha"] = result["sha"]
        ci.save(folder, state)


def watch_ci(root):
    while True:
        for job_id in os.listdir(os.path.join(root, "jobs")):
            if not JOB_ID.match(job_id):
                continue
            try:
                check_ci(root, job_id)
            except (RuntimeError, ValueError, KeyError, OSError, subprocess.TimeoutExpired) as e:
                print(f"{job_id}: CI not checked: {e}", file=sys.stderr)
        time.sleep(30)


def commit_message(root, job):
    lines = read(job_path(root, job["id"], "decision.md")).splitlines()
    for i, line in enumerate(lines):
        if line.strip() == "## Commit message":
            for text in lines[i + 1:]:
                if text.strip():
                    return text.strip().strip("`")
    return job.get("title") or job["id"]


def next_steps(root, job_id):
    """The shell commands the engineer runs after a job is ready or rejected."""
    job = json.loads(read(job_path(root, job_id, "job.json")))
    project = json.loads(read(os.path.join(root, "projects.json")))[job["project"]]
    repo, base = project["path"], project.get("base_branch", "main")
    worktree = os.path.join(os.path.dirname(root), "factory", "worktrees", job_id)
    q = shlex.quote
    name = job.get("track")
    if name:
        worktree = track.worktree_of(root, name)
    if name and job.get("stage") == "rejected":
        steps = ["# sets this subtask's changes aside (recoverable with git stash), so the track can continue",
                 f"git -C {q(worktree)} stash push -u -m {q('rejected ' + job_id)}"]
        if job.get("commits"):
            steps.append(f"# its earlier commits stay on factory/{name}: {' '.join(c[:9] for c in job['commits'])}")
        return "\n".join(steps)
    if name:
        if job.get("stage") != "rejected" and track.remaining(root, name):
            return f"# more subtasks are still to come on factory/{name}; don't merge or clean up yet"
        owner = track.pr_job(root, name)
        if owner:
            job = dict(job, pr_url=owner["pr_url"])
    if job.get("stage") == "rejected":
        return "\n".join([
            "# throws the job's changes away",
            f"git -C {q(repo)} worktree remove --force {q(worktree)}",
            f"git -C {q(repo)} branch -D factory/{job_id}",
        ])
    if job.get("pr_url"):
        return "\n".join([f"# after the PR is merged on GitHub",
                          f"git -C {q(repo)} worktree remove {q(worktree)}",
                          f"git -C {q(repo)} pull --ff-only"])
    remotes = subprocess.run(["git", "-C", repo, "remote"], capture_output=True, text=True).stdout.split()
    branch = f"factory/{name or job_id}"
    steps = [] if name else [f"git -C {q(worktree)} commit -m {q(commit_message(root, job))}"]
    if "origin" in remotes:
        steps += [f"git -C {q(worktree)} push -u origin {branch}",
                  f"# open a PR into {base}; after it merges:",
                  f"git -C {q(repo)} worktree remove {q(worktree)}"]
    else:
        steps += [f"git -C {q(repo)} worktree remove {q(worktree)}",
                  f"# no origin remote, so merge locally (with {base} checked out)",
                  f"git -C {q(repo)} merge {branch}"]
    return "\n".join(steps)


class Handler(SimpleHTTPRequestHandler):
    def reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        # Refuse other host names, so a web page can't reach this through DNS tricks.
        host = self.headers.get("Host", "").rsplit(":", 1)[0]
        return host in ("localhost", "127.0.0.1")

    def api(self, pattern):
        match = re.match(pattern, self.path)
        if match and JOB_ID.match(match.group(1)) and os.path.isfile(job_path(self.directory, match.group(1), "job.json")):
            return match
        self.reply(404, {"error": "no such job"})

    def do_GET(self):
        if not self.local():
            return self.reply(403, {"error": "local requests only"})
        if not self.path.startswith("/api/"):
            return super().do_GET()
        if self.path == "/api/runs":
            return self.reply(200, run_states(self.directory))
        if self.path == "/api/ci":
            jobs = os.path.join(self.directory, "jobs")
            return self.reply(200, {job_id: ci.load(os.path.join(jobs, job_id)) for job_id in os.listdir(jobs)})
        match = self.api(r"^/api/jobs/([^/]+)/next-steps$")
        if match:
            try:
                self.reply(200, {"commands": next_steps(self.directory, match.group(1))})
            except (ValueError, KeyError, OSError) as e:
                self.reply(500, {"error": f"can't work out the commands: {e}"})

    def do_POST(self):
        # Another site can't send this header without a preflight, which we never allow.
        if not self.local() or self.headers.get("X-Factory") != "dashboard":
            return self.reply(403, {"error": "forbidden"})
        match = self.api(r"^/api/jobs/([^/]+)/(approve|reject|hold|resume|rework|pr)$")
        if match:
            job_id, action = match.groups()
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if not 0 <= length <= 20000:
                    raise ValueError("request too large")
                body = self.rfile.read(length)
                with LOCK:
                    if action == "pr":
                        try_pr(self.directory, job_id)  # "Retry PR"
                        job = json.loads(read(job_path(self.directory, job_id, "job.json")))
                    elif action == "rework":
                        job = rework(self.directory, job_id, json.loads(body or b"{}").get("note", ""))
                    else:
                        job = decide(self.directory, job_id, action)
                self.reply(200, job)
            except (ValueError, AttributeError, OSError) as e:
                self.reply(409, {"error": str(e)})

    def log_message(self, fmt, *args):
        if self.command == "POST":
            super().log_message(fmt, *args)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    server = ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, directory=HERE))
    print(f"Dashboard: http://localhost:{port}/dashboard.html")
    threading.Thread(target=watch_ready, args=(HERE,), daemon=True).start()
    threading.Thread(target=watch_ci, args=(HERE,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
