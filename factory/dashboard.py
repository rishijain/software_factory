#!/usr/bin/env python3
"""Serve the dashboard and take the human's decision on a job.

usage: python3 factory/dashboard.py [port]     (default 8765, this machine only)

Approve, hold, resume and reject only edit that job's job.json. Request changes starts
Claude Code in the background to run `/factory rework`; its final report (or error) goes to
jobs/<id>/rework-run.log. A job that is ready and has a GitHub origin gets a pull request
(open_pr.py). Nothing here merges.
"""
import datetime, json, os, re, shlex, shutil, subprocess, sys, threading, time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from open_pr import open_pr

HERE = os.path.dirname(os.path.abspath(__file__))
JOB_ID = re.compile(r"^\d{3,}-[A-Za-z0-9-]+$")
RUNS = {}  # job id -> (claude process, the job's round when it started)
LOCK = threading.Lock()  # one decision at a time, so a double click can't start two runs


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def job_path(root, job_id, *parts):
    return os.path.join(root, "jobs", job_id, *parts)


def run_states(root):
    """Reworks that haven't taken hold: "starting", or "failed" if claude quit without starting a round."""
    states = {}
    for job_id, (process, round_before) in list(RUNS.items()):
        try:
            job = json.loads(read(job_path(root, job_id, "job.json")))
        except ValueError:
            continue  # being rewritten; the next poll will see it
        if job.get("round") == round_before and job.get("stage") == "needs-human":
            states[job_id] = "starting" if process.poll() is None else "failed"
    return states


def rework(root, job_id, note):
    """Start `/factory rework` in a new headless Claude Code session."""
    job = json.loads(read(job_path(root, job_id, "job.json")))
    note = " ".join(str(note).split())
    if job.get("stage") != "needs-human":
        raise ValueError(f"{job_id} is not waiting for a human (stage: {job.get('stage')})")
    if run_states(root).get(job_id) == "starting":
        raise ValueError(f"a rework of {job_id} is already starting")
    if not note or len(note) > 2000:
        raise ValueError("write what should change, in 2000 characters or fewer")
    claude = shutil.which("claude")
    if not claude:
        raise ValueError("can't find the claude command on the PATH of the dashboard server")
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")}
    with open(job_path(root, job_id, "rework-run.log"), "w") as log:
        # An argument list, not a shell, so the note is only ever text.
        process = subprocess.Popen(
            [claude, "-p", f"/factory rework {job_id} {note}", "--permission-mode", "auto"],
            cwd=os.path.dirname(root), env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True)  # Ctrl+C on the dashboard leaves the run going
    RUNS[job_id] = (process, job.get("round"))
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
    job["updated"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(job, f, indent=2)
    os.replace(path + ".tmp", path)
    return job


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
            if job.get("stage") == "ready" and not job.get("pr_url") and not job.get("pr_error"):
                try_pr(root, job_id)
        time.sleep(5)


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
    steps = [f"git -C {q(worktree)} commit -m {q(commit_message(root, job))}"]
    if "origin" in remotes:
        steps += [f"git -C {q(worktree)} push -u origin factory/{job_id}",
                  f"# open a PR into {base}; after it merges:",
                  f"git -C {q(repo)} worktree remove {q(worktree)}"]
    else:
        steps += [f"git -C {q(repo)} worktree remove {q(worktree)}",
                  f"# no origin remote, so merge locally (with {base} checked out)",
                  f"git -C {q(repo)} merge factory/{job_id}"]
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
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
