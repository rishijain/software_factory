#!/usr/bin/env python3
"""Backlog intake, and tracks: a parent task's subtasks share one branch and worktree.

usage: python3 factory/track.py next            claim the next backlog item and print its job
       python3 factory/track.py reopen <job-id>  reserve the track again before reworking a job

backlog.md:
  - [ ] [app] Checkout            a parent; "→ track checkout" is added when first claimed
    - [ ] add cart page           each subtask is its own job, one at a time, one commit each
  - [ ] [app] fix login typo      no subtasks: a job with its own branch, as before

finish() is what open_pr.py runs for a track's job: commit it and push it straight away. The first push
opens one pull request (a draft), later subtasks are added to it, and it is marked ready after the last
one. Nothing here merges.
"""
import contextlib, datetime, fcntl, glob, json, os, re, subprocess, sys

from open_pr import github_repo, project_of, read, run, screenshots, section, with_screenshots

HERE = os.path.dirname(os.path.abspath(__file__))
ITEM = re.compile(r"^(\s*)- \[([ xX])\] (.*)$")
MARK = re.compile(r"\s*→ track ([a-z][a-z0-9-]*)\s*$")
TAG = re.compile(r"^\[([^\]]+)\]\s*(.*)$")


@contextlib.contextmanager
def locked(root):
    """One claim, rework reservation or track commit at a time, across sessions and the dashboard."""
    with open(os.path.join(root, "backlog.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def save(path, text):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(path + ".tmp", path)


def job_file(root, job_id):
    return os.path.join(root, "jobs", job_id, "job.json")


def load_job(root, job_id):
    return json.loads(read(job_file(root, job_id)))


def save_job(root, job):
    job["updated"] = now()
    save(job_file(root, job["id"]), json.dumps(job, indent=2))


def all_jobs(root):
    found = []
    for job_id in sorted(os.listdir(os.path.join(root, "jobs"))):
        try:
            found.append(load_job(root, job_id))
        except (ValueError, OSError):
            pass  # not a job folder, or being written
    return found


def jobs_of(root, name):
    return [j for j in all_jobs(root) if j.get("track") == name]


def worktree_of(root, name):
    return os.path.join(os.path.dirname(root), "factory", "worktrees", name)


def dirty(worktree):
    return os.path.isdir(worktree) and bool(run(["git", "status", "--porcelain"], worktree))


def holder(root, name, but=None):
    """The job that still occupies the track's worktree, if any."""
    for job in jobs_of(root, name):
        done = job.get("stage") == "rejected" or (job.get("stage") == "ready" and job.get("committed"))
        if job["id"] != but and not done:
            return job
    return None


def pr_job(root, name):
    """The one job that carries the track's pull request, so CI is watched once."""
    return next((j for j in jobs_of(root, name) if j.get("pr_url")), None)


def merged(root, name):
    """Asks GitHub, or uses the dashboard's last CI check if GitHub can't be reached."""
    job = pr_job(root, name)
    if not job:
        return False
    try:
        return run(["gh", "pr", "view", job["pr_url"], "--json", "state", "--jq", ".state"], root) == "MERGED"
    except (RuntimeError, OSError, subprocess.TimeoutExpired):
        pass
    try:
        state = json.loads(read(os.path.join(root, "jobs", job["id"], "ci.json")))
    except ValueError:
        return False
    return state.get("pr_state") == "MERGED"


# ---- backlog ----
def parse(lines):
    """Top-level items, each with the subtasks indented under it."""
    items, parent = [], None
    for number, line in enumerate(lines):
        match = ITEM.match(line)
        if match and not match[1]:
            tag, mark = TAG.match(match[3].strip()), MARK.search(match[3])
            project, text = (tag[1], tag[2]) if tag else (None, match[3].strip())
            parent = {"line": number, "done": match[2] != " ", "project": project, "title": MARK.sub("", text).strip(),
                      "track": mark[1] if mark else None, "subtasks": []}
            items.append(parent)
        elif match and parent:
            parent["subtasks"].append({"line": number, "done": match[2] != " ", "title": match[3].strip()})
        elif line.strip() and not line[0].isspace():
            parent = None
    return items


def check_off(line, suffix=""):
    return re.sub(r"- \[ \]", "- [x]", line, count=1).rstrip() + suffix


def slug(title):
    return "-".join(re.findall(r"[a-z0-9]+", title.lower())[:4]) or "task"


def new_track_name(root, title, repo):
    base = slug(title)
    if not base[0].isalpha():
        base = f"t-{base}"  # job ids start with a number; track names never do
    used = {j.get("track") for j in all_jobs(root)}
    name, n = base, 1
    while name in used or os.path.exists(worktree_of(root, name)) or subprocess.run(
            ["git", "-C", repo, "rev-parse", "-q", "--verify", f"refs/heads/factory/{name}"],
            capture_output=True).returncode == 0:
        n += 1
        name = f"{base}-{n}"
    return name


def add_worktree(root, project, branch, worktree):
    repo, base = project["path"], project.get("base_branch", "main")
    run(["git", "worktree", "prune"], repo)
    if subprocess.run(["git", "-C", repo, "rev-parse", "-q", "--verify", f"refs/heads/{branch}"],
                      capture_output=True).returncode == 0:
        run(["git", "worktree", "add", "-q", worktree, branch], repo)
    elif github_repo(repo):
        run(["git", "fetch", "-q", "origin", base], repo)
        run(["git", "worktree", "add", "-q", "--no-track", "-b", branch, worktree, f"origin/{base}"], repo)
    else:
        run(["git", "worktree", "add", "-q", "-b", branch, worktree, base], repo)


def unusable(root, name, projects):
    """Why a project can't take jobs, or None."""
    facts = read(os.path.join(root, "projects", f"{name}.md"))
    if not name or name.startswith("_") or name not in projects:
        return "no registered project: start the line with [<project>]"
    if not facts or "TEMPLATE:" in facts:
        return f"run /factory init {name} first"
    return None


def claim_next(root):
    """Claim the first backlog item that can start: create its job and worktree, then mark the backlog."""
    skipped = []
    with locked(root):
        path = os.path.join(root, "backlog.md")
        lines = read(path).split("\n")
        projects = json.loads(read(os.path.join(root, "projects.json")))
        rounds = json.loads(read(os.path.join(root, "config.json"))).get("max_rounds", 2)
        for item in parse(lines):
            if item["subtasks"]:
                task = next((s for s in item["subtasks"] if not s["done"]), None)
            else:
                task = None if item["done"] else item
            if not task:
                continue
            why = unusable(root, item["project"], projects)
            name = item["track"]
            if not why and name:
                waiting = holder(root, name)
                if waiting:
                    why = f"track {name} is waiting for {waiting['id']} ({waiting.get('stage')})"
                elif merged(root, name):
                    why = f"track {name} is already merged: put new subtasks under a new parent"
                elif dirty(worktree_of(root, name)):
                    why = f"track {name} has uncommitted changes in {worktree_of(root, name)}"
            if why:
                skipped.append(f"{task['title']}: {why}")
                continue
            project = projects[item["project"]]
            if item["subtasks"] and not name:
                name = new_track_name(root, item["title"], project["path"])
            claim = subprocess.run(["sh", os.path.join(root, "claim-id.sh"), slug(task["title"])],
                                   capture_output=True, text=True, check=True)
            job_id = claim.stdout.strip()
            folder = name or job_id
            try:
                if not os.path.isdir(worktree_of(root, folder)):
                    add_worktree(root, project, f"factory/{folder}", worktree_of(root, folder))
            except RuntimeError:
                os.rmdir(os.path.join(root, "jobs", job_id))
                raise
            job = {"id": job_id, "project": item["project"], "title": task["title"], "feature": task["title"],
                   "source": {"type": "local"}, "repo": project.get("github"), "branch": f"factory/{folder}",
                   "worktree": f"factory/worktrees/{folder}", "builder": f"builder-{job_id}", "stage": "spec",
                   "round": 0, "round_limit": rounds,
                   "reviews": dict.fromkeys(("security", "ux", "ui", "code"), "pending"),
                   "history": [], "decision": None, "note": "", "created": now()}
            if item["subtasks"]:
                job.update(track=name, parent=item["title"], committed=False, commits=[])
                if not item["track"]:
                    lines[item["line"]] = f"{lines[item['line']].rstrip()} → track {name}"
            lines[task["line"]] = check_off(lines[task["line"]], f" → {job_id}")
            save_job(root, job)
            save(path, "\n".join(lines))
            return {"job": job, "skipped": skipped}
    return {"job": None, "skipped": skipped}


def reopen(root, job_id):
    """Reserve the track's worktree for a rework. Does nothing for a job without a track."""
    with locked(root):
        job = load_job(root, job_id)
        name = job.get("track")
        if not name:
            return job
        other = holder(root, name, but=job_id)
        if other:
            raise ValueError(f"track {name} is busy with {other['id']} ({other.get('stage')}); rework {job_id} after it")
        if merged(root, name):
            raise ValueError(f"track {name} is already merged: add a new task instead")
        if job.get("committed") and dirty(worktree_of(root, name)):
            raise ValueError(f"track {name} has uncommitted changes in {worktree_of(root, name)}")
        job.update(stage="build", decision=None, committed=False)
        save_job(root, job)
        return job


# ---- finishing ----
def parent_item(root, name):
    return next((i for i in parse(read(os.path.join(root, "backlog.md")).split("\n")) if i["track"] == name), None)


def remaining(root, name):
    """How many subtasks are still to be done: not yet claimed, or claimed and not finished."""
    item = parent_item(root, name)
    unclaimed = sum(not s["done"] for s in item["subtasks"]) if item else 0
    unfinished = sum(not (j.get("stage") == "rejected" or (j.get("stage") == "ready" and j.get("committed")))
                     for j in jobs_of(root, name))
    return unclaimed + unfinished


def mark_parent(root, name):
    item = parent_item(root, name)
    if item and not item["done"]:
        path = os.path.join(root, "backlog.md")
        lines = read(path).split("\n")
        lines[item["line"]] = check_off(lines[item["line"]])
        save(path, "\n".join(lines))


def decision_of(root, job_id):
    return read(os.path.join(root, "jobs", job_id, "decision.md"))


def commit(root, job, worktree):
    if not run(["git", "diff", "--cached", "--name-only"], worktree):
        if not job.get("commits"):
            raise RuntimeError("nothing is staged, so there is nothing to commit")
        return
    lines = section(decision_of(root, job["id"]), "Commit message").splitlines()
    run(["git", "commit", "-q", "-m", (lines or [""])[0].strip("` ") or job.get("title") or job["id"]], worktree)
    job["pushed"] = False
    job.setdefault("commits", []).append(run(["git", "rev-parse", "HEAD"], worktree))


def pr_body(root, name, left):
    done = [j for j in jobs_of(root, name) if j.get("commits") and j.get("stage") != "rejected"]
    todo = f"**In progress: {left} subtask(s) still to come. Don't merge yet.**\n\n" if left else ""
    return (f"Factory track `{name}`: {done[-1]['parent']}\n\n{todo}## Subtasks done\n"
            + "".join(f"- `{j['id']}` ({j.get('decision') or 'ready'}): {j.get('feature', '')}\n" for j in done)
            + "".join(f"\n## Review notes: {j['id']}\n{section(decision_of(root, j['id']), 'Why')}\n" for j in done))


def create_pr(root, job, project, worktree, left):
    """The url of the branch's open pull request, creating it if needed: a draft while subtasks remain."""
    repo_slug, branch = github_repo(project["path"]), job["branch"]
    url = run(["gh", "pr", "list", "--repo", repo_slug, "--head", branch, "--state", "open",
               "--json", "url", "--jq", ".[0].url // \"\""], worktree)
    if url:
        return url, None
    args = ["gh", "pr", "create", "--repo", repo_slug, "--base", project.get("base_branch", "main"),
            "--head", branch, "--title", job["parent"], "--body", pr_body(root, job["track"], left)]
    attach = screenshots(os.path.join(root, "jobs", job["id"]))
    try:
        output, warning = with_screenshots(args + (["--draft"] if left else []), attach, worktree)
    except RuntimeError as e:
        if not left or "draft" not in str(e).lower():
            raise
        output, warning = with_screenshots(args, attach, worktree)  # this repo can't have drafts
    return output.splitlines()[-1], warning


def move_ci(root, old, new):
    """Keep the count of automatic CI fixes when the pull request moves to a later job."""
    try:
        state = json.loads(read(os.path.join(root, "jobs", old, "ci.json")))
    except ValueError:
        state = {}
    state.pop("state", None)  # the last result was for the old commit
    save(os.path.join(root, "jobs", new, "ci.json"), json.dumps(state, indent=2))


def push(root, name, job_id, project, worktree, left):
    """Push the track's new commits. The pull request moves to the job that pushed last,
    so a CI failure is reworked there."""
    owner = pr_job(root, name)
    unpushed = [j for j in jobs_of(root, name) if j.get("commits") and not j.get("pushed")]
    if owner and not unpushed:  # never push again by itself: the branch may be merged and deleted
        return
    if not unpushed:
        unpushed = [j for j in jobs_of(root, name) if j.get("commits")]
    if not unpushed:
        return  # every subtask was rejected
    if owner and merged(root, name):
        raise RuntimeError(f"the pull request is already merged; the newer commits are only on factory/{name}")
    job = next((j for j in unpushed if j["id"] == job_id), unpushed[-1])
    with open(os.path.join(root, "jobs", job["id"], "pr.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # the dashboard shows "creating pull request"
        run(["git", "push", "-q", "-u", "origin", job["branch"]], worktree)
        url, warning = (owner["pr_url"], None) if owner else create_pr(root, job, project, worktree, left)
        for other in unpushed:
            if other["id"] != job["id"]:
                other["pushed"] = True
                other.pop("pr_error", None)
                save_job(root, other)
        if owner:
            try:
                run(["gh", "pr", "edit", url, "--body", pr_body(root, name, left)], worktree)
                attach = screenshots(os.path.join(root, "jobs", job["id"]))
                if attach:
                    _, warning = with_screenshots(["gh", "pr", "comment", url, "--body", f"Screenshots: {job['id']}"],
                                                  attach, worktree, retry_without=False)
            except RuntimeError as e:
                warning = f"its description was not updated: {e}"
            move_ci(root, owner["id"], job["id"])
            if owner["id"] != job["id"]:
                old = load_job(root, owner["id"])
                old.pop("pr_url")
                old.pop("pr_waiting", None)
                save_job(root, old)
        job = load_job(root, job["id"])
        job.update(pr_url=url, pushed=True, pr_waiting=bool(left) or bool(owner and owner.get("pr_waiting")))
        job.pop("pr_error", None)
        if warning:
            job["pr_warning"] = warning
        save_job(root, job)


def publish(root, name, left, worktree):
    """Take the pull request out of draft once no subtask is left."""
    owner = pr_job(root, name)
    if not owner or left or not owner.get("pr_waiting"):
        return
    try:
        run(["gh", "pr", "ready", owner["pr_url"]], worktree)
    except RuntimeError as e:
        if "already" not in str(e).lower():
            raise
    run(["gh", "pr", "edit", owner["pr_url"], "--body", pr_body(root, name, 0)], worktree)
    owner["pr_waiting"] = False
    save_job(root, owner)


def note_for(root, job, left, github):
    name, owner = job["track"], pr_job(root, job["track"])
    todo = f"; {left} subtask(s) still to do" if left else ""
    if not github:
        return f"committed to factory/{name}{todo or '; push or merge it yourself'}"
    if not owner:
        return f"committed to factory/{name}{todo}"
    number = owner["pr_url"].split("/")[-1]
    if owner["id"] != job["id"]:
        return f"in pull request #{number} with the rest of its track{todo}"
    note = f"pushed to pull request #{number}{todo}" if left else "PR open, merge it on GitHub"
    return f"{note}; {job['pr_warning']}" if job.get("pr_warning") else note


def finish(root, job_id):
    """For a ready job in a track. Returns the pull request's url, or None while there is none."""
    with locked(root):
        job = load_job(root, job_id)
        if job.get("stage") != "ready":
            return None
        name = job["track"]
        project, worktree = project_of(root, job), worktree_of(root, name)
        github, error = bool(github_repo(project["path"])), None
        try:
            if not job.get("committed"):
                commit(root, job, worktree)
                job["committed"] = True
                job.pop("pr_error", None)
                save_job(root, job)
            left = remaining(root, name)
            if github:
                push(root, name, job_id, project, worktree, left)
                publish(root, name, left, worktree)
            if not left:
                mark_parent(root, name)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
            left, error = remaining(root, name), str(e)
        job = load_job(root, job_id)
        before = json.dumps(job, sort_keys=True)
        if error:
            job["pr_error"] = error
        else:
            job.pop("pr_error", None)
            job["note"] = note_for(root, job, left, github)
        if json.dumps(job, sort_keys=True) != before:  # the dashboard calls this every few seconds
            save_job(root, job)
        if error:
            raise RuntimeError(error)
        owner = pr_job(root, name)
        return owner["pr_url"] if owner else None


if __name__ == "__main__":
    args = sys.argv[1:]
    try:
        if args == ["next"]:
            print(json.dumps(claim_next(HERE), indent=2))
        elif len(args) == 2 and args[0] == "reopen" and os.path.isfile(job_file(HERE, args[1])):
            reopen(HERE, args[1])
            print("ok")
        else:
            sys.exit("usage: python3 factory/track.py next | reopen <job-id>")
    except (RuntimeError, ValueError, OSError, subprocess.CalledProcessError) as e:
        sys.exit(str(e))
