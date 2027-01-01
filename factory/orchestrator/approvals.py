"""Project approval: the engineer's consent to a project's declaration and to what its CI exposes.

factory/approvals/<project>.json holds exactly what was approved; jobs use that, not the .toml on disk.
<project>.ci.json holds the base branch's CI as last read. What CI exposes is worked out here, by code, so that
no agent decides what the engineer is shown.
"""
import hashlib
import json
import re

import declarations
import gitcmd
import guards
import jobs
import source

TRIGGERS = ("push", "pull_request", "pull_request_target", "pull_request_review", "pull_request_review_comment",
            "create", "workflow_run", "merge_group", "issue_comment", "check_run", "check_suite", "status")
SECRET = re.compile(r"\bsecrets\s*(?:\.\s*([A-Za-z_][A-Za-z0-9_-]*)|\[\s*['\"]([^'\"]+)['\"]\s*\])", re.I)
DEPLOY = re.compile(r"deploy|prod|release|publish|kamal|capistrano|heroku|aws|gcp|azure|ssh|kube|registry|docker",
                    re.I)


class ApprovalError(ValueError):
    pass


# ---- what CI exposes ----
def _is_workflow(path):
    """CI config that decides what runs, not everything under .github/."""
    parts = path.casefold().split("/")
    return guards._is_ci(path) and (parts[0] != ".github" or parts[1:2] in (["workflows"], ["actions"]))


def ci_files(clone, commit):
    """{path: mode and blob} of the CI config at a commit."""
    entries = guards._entries(gitcmd.git(clone, "ls-tree", "-r", "-z", "--full-tree", commit), sha_field=2)
    return {path: " ".join(entry) for path, entry in sorted(entries.items()) if _is_workflow(path)}


def _block(lines, key):
    """(inline value, indented lines under it) for each `key:` line."""
    for number, line in enumerate(lines):
        match = re.match(rf"^(\s*)(?:- )?['\"]?{key}['\"]?\s*:\s*(.*)$", line)
        if not match:
            continue
        under = []
        for other in lines[number + 1:]:
            if len(other) - len(other.lstrip()) <= len(match[1]):
                break
            under.append(other)
        yield match[2].strip(), under


def _one_line(value, under):
    return value or ", ".join(line.strip() for line in under)


def _workflow(path, text):
    """What one GitHub Actions workflow gets, as lines for the engineer."""
    lines = [line.rstrip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    start = next((number for number, line in enumerate(lines) if re.match(r"['\"]?on['\"]?\s*:", line)), len(lines))
    on = next(_block(lines[start:], "on"), ("", []))  # the top-level one, not a key of that name further in
    if on[0]:
        events = re.findall(r"[a-z_]+", " ".join([on[0], *on[1]]))
    else:
        indent = min((len(line) - len(line.lstrip()) for line in on[1]), default=0)
        events = [found[1] for line in on[1]
                  if len(line) - len(line.lstrip()) == indent and (found := re.match(r"\s*(?:- )?([a-z_]+)", line))]
    reached = [event for event in events if event in TRIGGERS]
    secrets = sorted({a or b for line in lines for a, b in SECRET.findall(line)} - {"GITHUB_TOKEN"})
    everything = any(re.search(r"secrets\s*:\s*inherit|toJSON\s*\(\s*secrets\s*\)", line, re.I) for line in lines)
    environments = sorted({found for value, under in _block(lines, "environment")
                           if (found := _one_line(value, under))})
    permissions = sorted({_one_line(value, under) for value, under in _block(lines, "permissions")})

    if not events:
        runs = "could not read what triggers it: read it yourself"
    elif reached:
        runs = f"runs for factory/ branches or their pull requests ({', '.join(reached)}; branch filters not checked)"
    else:
        runs = f"not triggered by a factory/ branch ({', '.join(events)})"
    said = [f"{path}: {runs}",
            f"  secrets: {'ALL of them' if everything else ', '.join(secrets) or 'none named'}",
            f"  token permissions: {'; '.join(permissions) or 'the repository default (check it on GitHub)'}"]
    if environments:
        said.append(f"  environments: {', '.join(environments)}")
    if any("self-hosted" in line for line in lines):
        said.append("  runs on a self-hosted runner")
    risky = everything or any(DEPLOY.search(name) for name in [*secrets, *environments]) \
        or (secrets and DEPLOY.search(path))
    if risky and (reached or not events):
        said.append("  WARNING: this looks like deploy or production access for a factory/ branch. Fix it first.")
    return said


def exposure(clone, files):
    said = []
    for path, entry in files.items():
        folded = path.casefold()
        if folded.startswith(".github/workflows/") and folded.endswith((".yml", ".yaml")):
            text = gitcmd.git(clone, "cat-file", "blob", entry.split()[1]).decode(errors="replace")
            said += _workflow(path, text)
        elif not folded.startswith(".github/"):
            said.append(f"{path}: not analysed. Its secrets are set in that service: check them there.")
    if not said:
        return ["No CI workflows on the base branch."]
    return said + ["Code on a factory/ branch runs inside any workflow it triggers, with that workflow's access."]


# ---- the approval ----
class Approvals:
    def __init__(self, home, publisher=None):
        self.home, self.publisher = home, publisher
        self.folder = home / "approvals"

    def _load(self, name):
        try:
            return json.loads((self.folder / name).read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return None

    def _save(self, name, data):
        jobs.write(self.folder / name, json.dumps(data, indent=2))

    def projects(self):
        """The registered projects that have a declaration to approve, or had one approved."""
        return [name for name in source.projects(self.home)
                if not name.startswith("_") and (self.toml(name) is not None or self.record(name))]

    def toml(self, project):
        try:
            return (self.home / "projects" / f"{project}.toml").read_bytes().decode(errors="replace")
        except OSError:
            return None

    def record(self, project):
        return self._load(f"{project}.json")

    def declaration(self, project):
        """The approved declaration's text, or None."""
        found = self.record(project)
        return found and found["toml"]

    def seen(self, project):
        return self._load(f"{project}.ci.json")

    def read_ci(self, project):
        """Read the CI config on the base branch as it is now."""
        clone, commit = self.publisher.prepare(project)
        files = ci_files(clone, commit)
        found = {"files": files, "exposure": exposure(clone, files), "commit": commit}
        if found != self.seen(project):
            self._save(f"{project}.ci.json", found)
        return found

    def ci_changed(self, project):
        """Whether the base branch's CI is no longer what was approved."""
        found, record = self.read_ci(project), self.record(project)
        return not record or found["files"] != record["ci"]

    def lapsed(self, project):
        """None if the approval holds, else "new", "declaration" or "ci"."""
        record, seen = self.record(project), self.seen(project)
        if not record:
            return "new"
        if self.toml(project) != record["toml"]:
            return "declaration"
        if seen and seen["files"] != record["ci"]:
            return "ci"
        return None

    def holds(self, project):
        """Whether new jobs must wait. A CI change alone stops jobs only before they push."""
        return self.lapsed(project) in ("new", "declaration")

    def proposal(self, project):
        """What the engineer is asked to approve now. "digest" says which version of it they saw."""
        toml, seen, record = self.toml(project), self.seen(project), self.record(project)
        problem = None
        if toml is None:
            problem = f"there is no factory/projects/{project}.toml"
        else:
            try:
                declarations.parse(toml, f"projects/{project}.toml")
            except declarations.DeclarationError as error:
                problem = str(error)
        if not seen:
            problem = problem or "its CI has not been read yet"
        digest = hashlib.sha256(json.dumps([toml, seen and seen["files"]]).encode()).hexdigest()
        return {"project": project, "lapsed": self.lapsed(project), "digest": digest, "toml": toml,
                "approved_toml": record and record["toml"], "exposure": seen["exposure"] if seen else [],
                "problem": problem, "verified": record and record["verified"],
                "not_run": record["not_run"] if record else []}

    def approve(self, project, digest):
        """Store exactly what the engineer was shown, or refuse if it has changed since."""
        found = self.proposal(project)
        if found["problem"]:
            raise ApprovalError(found["problem"])
        if digest != found["digest"]:
            raise ApprovalError("it has changed since you opened it: read it again")
        if not found["lapsed"]:
            return
        record, seen = self.record(project), self.seen(project)
        same = record and record["toml"] == found["toml"]  # then the commands need no checking again
        self._save(f"{project}.json", {
            "toml": found["toml"], "ci": seen["files"], "exposure": seen["exposure"], "approved": jobs.now(),
            "verified": record["verified"] if same else None, "not_run": record["not_run"] if same else []})

    def to_verify(self):
        """The projects whose approved commands have not been tried."""
        return [name for name in self.projects()
                if (record := self.record(name)) and not record["verified"] and record["toml"] == self.toml(name)]

    def verified(self, project, toml, ok, report, not_run=()):
        record = self.record(project)
        if record and record["toml"] == toml:  # else another version was approved meanwhile
            record.update(verified={"ok": ok, "report": report, "at": jobs.now()}, not_run=list(not_run))
            self._save(f"{project}.json", record)

    def verify_again(self, project):
        record = self.record(project)
        if record:
            record["verified"] = None
            self._save(f"{project}.json", record)
