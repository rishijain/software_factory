#!/usr/bin/env python3
"""Commit, push and open a pull request for a job that is ready to merge. Never merges.

usage: python3 factory/open_pr.py <job-id>

Screenshots in jobs/<id>/screenshots/ are attached to the pull request.
Does nothing unless the job's stage is "ready" and the project's origin is on github.com.
A job in a track (a parent task's subtask) is handled by track.finish(): it is committed, and
pushed at once; the track has one pull request, opened after its first subtask.

Safe to run again: it reuses the open PR and pushes any newly staged changes to it.
The result is saved in job.json as "pr_url", or "pr_error" if it failed.
"""
import fcntl, glob, json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))


def run(args, cwd):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1")
    done = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, timeout=120)
    if done.returncode:
        error = RuntimeError(f"{' '.join(args[:3])}: {(done.stderr or done.stdout).strip()[-600:]}")
        error.stdout = done.stdout.strip()
        raise error
    return done.stdout.strip()


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def section(text, heading):
    match = re.search(rf"^## {heading}\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return match.group(1).strip() if match else ""


def project_of(root, job):
    return json.loads(read(os.path.join(root, "projects.json")))[job["project"]]


def github_repo(path):
    """owner/repo if the project's origin is on GitHub, else None."""
    url = subprocess.run(["git", "-C", path, "config", "--get", "remote.origin.url"],
                         capture_output=True, text=True).stdout.strip()
    match = re.match(r"^(?:https://(?:[^@/]+@)?|git@|ssh://git@)github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", url)
    return match.group(1) if match else None


def screenshots(folder):
    """--attach arguments for the job's screenshots (gh takes at most 50)."""
    shots = sorted(glob.glob(os.path.join(folder, "screenshots", "*.png")))[:50]
    return [a for path in shots for a in ("--attach", f"{path}#{os.path.basename(path)[:-4].replace('-', ' ')}")]


def with_screenshots(args, attach, cwd, retry_without=True):
    """Run a gh command with attachments. Returns (output, warning); a failed upload never blocks the PR."""
    if not attach:
        return run(args, cwd), None
    try:
        return run(args + attach, cwd), None
    except RuntimeError as e:
        done = getattr(e, "stdout", "")
        if "/pull/" in done:  # gh made it, but some uploads failed
            return done, f"some screenshots were not uploaded: {e}"
        return run(args, cwd) if retry_without else "", f"screenshots were not uploaded: {e}"


def open_pr(root, job_id):
    """Returns the PR url, or None when there is nothing to do."""
    folder = os.path.join(root, "jobs", job_id)
    path = os.path.join(folder, "job.json")
    if json.loads(read(path)).get("track"):
        import track  # it imports from this file
        return track.finish(root, job_id)
    # Checked before locking, so a held pr.lock always means a PR is being opened or updated.
    if not github_repo(project_of(root, json.loads(read(path)))["path"]):
        return None
    with open(os.path.join(folder, "pr.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # the factory and the dashboard may both get here
        job = json.loads(read(path))
        if job.get("stage") != "ready":
            return None
        project = project_of(root, job)
        repo, base = project["path"], project.get("base_branch", "main")
        slug = github_repo(repo)
        try:
            worktree = os.path.join(os.path.dirname(root), "factory", "worktrees", job_id)
            branch = f"factory/{job_id}"
            decision = read(os.path.join(folder, "decision.md"))
            title = (section(decision, "Commit message").splitlines() or [""])[0].strip("` ") or job.get("title") or job_id
            attach, warning = screenshots(folder), None
            committed = bool(run(["git", "diff", "--cached", "--name-only"], worktree))
            if committed:
                run(["git", "commit", "-q", "-m", title], worktree)
            run(["git", "push", "-q", "-u", "origin", branch], worktree)
            if committed:  # the last CI result was for the old commit
                try:
                    with open(os.path.join(folder, "ci.json"), encoding="utf-8") as f:
                        old = json.load(f)
                    old.pop("state", None)
                    with open(os.path.join(folder, "ci.json"), "w", encoding="utf-8") as f:
                        json.dump(old, f, indent=2)
                except (OSError, ValueError):
                    pass
            url = run(["gh", "pr", "list", "--repo", slug, "--head", branch, "--state", "open",
                       "--json", "url", "--jq", ".[0].url // \"\""], worktree)
            if url and committed and attach:
                _, warning = with_screenshots(["gh", "pr", "comment", url, "--body", "Screenshots after the latest changes."],
                                              attach, worktree, retry_without=False)
            elif not url:
                body = (f"Factory job `{job_id}` ({job.get('decision') or 'ready'}).\n\n"
                        f"## Request\n{job.get('feature', '')}\n\n## Review notes\n{section(decision, 'Why')}\n")
                output, warning = with_screenshots(["gh", "pr", "create", "--repo", slug, "--base", base, "--head", branch,
                                                    "--title", title, "--body", body], attach, worktree)
                url = output.splitlines()[-1]
            job = json.loads(read(path))
            job.update(pr_url=url, note="PR open, merge it on GitHub")
            job.pop("pr_error", None)
            if warning:
                job["note"] = f"PR open; {warning}"
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
            job = json.loads(read(path))
            job["pr_error"] = str(e)
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(job, f, indent=2)
        os.replace(path + ".tmp", path)
        if job.get("pr_error"):
            raise RuntimeError(job["pr_error"])
        return job["pr_url"]


if __name__ == "__main__":
    if len(sys.argv) != 2 or not os.path.isfile(os.path.join(HERE, "jobs", sys.argv[1], "job.json")):
        sys.exit("usage: python3 factory/open_pr.py <job-id>")
    try:
        print(open_pr(HERE, sys.argv[1]) or "no PR: see the job's note; it isn't ready, its track isn't done, or there is no GitHub origin")
    except RuntimeError as e:
        sys.exit(f"PR not opened: {e}")
