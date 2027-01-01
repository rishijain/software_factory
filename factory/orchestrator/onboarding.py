"""`init`: register a project, and have the repo scout, in a sandbox, propose its declaration and notes.

Nothing it proposes is used until the engineer approves it on the dashboard.
"""
import json
import re
from pathlib import Path

import agents as calling
import declarations
import gitcmd
import github as hub
import jobs
import publishing

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,60}")


class InitError(RuntimeError):
    pass


def default_branch(path):
    """Read from the repo's files, so that no git runs in the engineer's working copy."""
    for name, prefix in (("refs/remotes/origin/HEAD", "ref: refs/remotes/origin/"), ("HEAD", "ref: refs/heads/")):
        try:
            found = (path / ".git" / name).read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if found.startswith(prefix):
            return found.removeprefix(prefix)
    return "main"


def register(home, project, path=None):
    """Add or update the project's entry in projects.json."""
    if not NAME.fullmatch(project):
        raise InitError(f"{project!r} can't be a project name: use letters, digits, - _ and .")
    file = home / "projects.json"
    registry = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
    facts = dict(registry.get(project, {}))
    if path:
        facts["path"] = str(path.expanduser().resolve())
    if not facts.get("path"):
        raise InitError(f"{project} is not registered yet: give the path of its repository")
    repo = Path(facts["path"])
    if not (repo / ".git").is_dir():
        raise InitError(f"{repo} is not a git repository")
    facts.setdefault("base_branch", default_branch(repo))
    slug = hub.slug(publishing.origin_url(repo))
    if slug:
        facts.setdefault("github", slug)
    registry.pop("example-app", None)
    registry[project] = facts
    jobs.write(file, json.dumps(registry, indent=2) + "\n")
    return facts


def scout_job(home, project, job_id, base_commit, template, declaration=""):
    """What the scout's runs are given in place of a job."""
    return {"id": job_id, "project": project, "round": 0, "base_commit": base_commit, "template": template,
            "declaration": declaration, "logs": str(home / "approvals" / "logs" / project)}


def scout_files(home, project, mode):
    """The scout's inputs: the templates to follow, and what the project already has."""
    wanted = {"template.md": "_template.md", "template.toml": "_template.toml",
              "project.md": f"{project}.md", "project.toml": f"{project}.toml"}
    found = {name: (home / "projects" / file).read_bytes() for name, file in wanted.items()
             if (home / "projects" / file).is_file()}
    return {**found, "mode.txt": f"{mode}\n".encode()}


def check_notes(result):
    text = result["project_md"].strip()
    if not text or "TEMPLATE:" in text:
        raise calling.AgentError("the project notes are empty or still say TEMPLATE:")
    return text + "\n"


def propose(home, project, path, agents, sandboxes, publisher, approvals, base_template=lambda: None):
    """Returns the scout's result, with "facts". Writes <project>.md and <project>.toml."""
    facts = register(home, project, path)
    clone, commit = publisher.prepare(project)
    job = scout_job(home, project, f"scout-{project}", commit, base_template())
    failure = None
    for _ in range(2):  # like any step: once more with a fresh session
        sandbox = sandboxes.create(clone, job)
        try:
            result = calling.call(agents, "repo-scout", sandbox,
                                  {"job": job, "files": scout_files(home, project, "propose")})
            notes = check_notes(result)
            declarations.parse(result["toml"], f"projects/{project}.toml")
            break
        except (calling.AgentError, declarations.DeclarationError) as error:
            failure = error
        finally:
            sandbox.remove()
    else:
        raise InitError(f"the scout failed twice: {failure}")
    jobs.write(home / "projects" / f"{project}.md", notes)
    jobs.write(home / "projects" / f"{project}.toml", result["toml"])
    approvals.verify_again(project)
    approvals.read_ci(project)
    return {**result, "facts": facts}
