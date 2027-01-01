"""Images: the shared base, and each project's template on top of it.

A template's tag is a fingerprint of everything that goes into it, so a saved template with the right
tag is up to date and anything else gets built. What happened is kept in factory/templates/, for the
dashboard: <project>.json and <project>.log.
"""
import contextlib
import datetime
import fcntl
import hashlib
import json
import logging
import re
import shlex
import tempfile
import time
from pathlib import Path

import declarations
import gitcmd
import jobs
import sbx as sandbox_cli

log = logging.getLogger("orchestrator")

IMAGES = Path(__file__).parent / "images"
BASE_FILES = ("base.sh", "selenium-manager")
BASE_HOSTS = ("ports.ubuntu.com:80", "github.com:443", "storage.googleapis.com:443", "downloads.claude.ai:443")
INPUTS = ("Gemfile", "Gemfile.lock", ".ruby-version")  # all a template build sees of a project
RECHECK_SECONDS = 15  # how often a held project is looked at again


class Held(Exception):
    """The project's template can't be built, so its work can't start."""


def fingerprint(*parts):
    digest = hashlib.sha256()
    for part in parts:
        data = part if isinstance(part, bytes) else part.encode()
        digest.update(f"{len(data)}:".encode() + data)
    return digest.hexdigest()[:12]


def repository(project):
    """The project's template name. sbx names allow less than project names do."""
    slug = re.sub(r"[^a-z0-9]+", "-", project.lower()).strip("-")
    if slug != project:
        slug = f"{slug}-{fingerprint(project)[:6]}".lstrip("-")
    return f"factory-p-{slug}"


def setup_script(commands):
    """The project's setup commands, run as root where only its lockfiles are."""
    lines = ["set -euo pipefail", "export DEBIAN_FRONTEND=noninteractive", "apt-get update -q", "cd /tmp/setup"]
    for command in commands:
        lines += [f"echo {shlex.quote('+ ' + command)}", f"bash -euo pipefail -c {shlex.quote(command)} || exit 1"]
    lines += [
        # the sandbox user can then add gems during a job
        "for d in /usr/local/lib/ruby /usr/local/bin; do [ ! -d $d ] || chown -R agent:agent $d; done",
        "cd / && rm -rf /tmp/setup /tmp/setup.sh /tmp/ruby-build.* && apt-get clean"]
    return "\n".join(lines) + "\n"


def states(home):
    """What is known about each project's template."""
    found = {}
    for path in sorted((home / "templates").glob("*.json")):
        with contextlib.suppress(ValueError, OSError):
            found[path.stem] = json.loads(path.read_text(encoding="utf-8"))
    return found


class Templates:
    def __init__(self, home, publisher, sbx, memory="6g", recheck_seconds=RECHECK_SECONDS):
        self.home, self.publisher, self.sbx, self.memory = home, publisher, sbx, memory
        self.recheck_seconds = recheck_seconds
        self.folder = home / "templates"
        self._held = {}  # project -> (when last checked, why)
        self.in_use = lambda: ()  # tags that running jobs still start sandboxes from
        self.failed = lambda project, note: None  # told of each new failure to build

    def forget_failures(self):
        """A failed build is tried again when what goes into it changes, or at the next start."""
        for project, state in states(self.home).items():
            if state.get("status") != "ready":
                (self.folder / f"{project}.json").unlink()
        self._held.clear()

    def base(self):
        """The tag of the base image, building it first if needed."""
        self.folder.mkdir(exist_ok=True)
        tag = self._base_tag()
        with open(self.folder / "build.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if tag not in self.sbx.templates():
                with open(self.folder / "base.log", "w", encoding="utf-8") as output:
                    self._build_base(tag, output)
        return tag

    def _base_tag(self):
        return "factory-base:" + fingerprint(sandbox_cli.STOCK_IMAGE, *BASE_HOSTS,
                                             *((IMAGES / name).read_bytes() for name in BASE_FILES))

    def ensure(self, project, approved=None):
        """The tag of the project's up-to-date template, building it first if needed. Raises Held.
        `approved`: the approved declaration's text; without it, the file is used."""
        checked, why = self._held.get(project, (None, None))
        if checked is not None and time.monotonic() - checked < self.recheck_seconds:
            raise Held(why)
        try:
            tag = self._ensure(project, approved)
        except Held as held:
            self._held[project] = (time.monotonic(), str(held))
            raise
        self._held.pop(project, None)
        return tag

    def _ensure(self, project, approved):
        self.folder.mkdir(exist_ok=True)
        known, key = states(self.home).get(project, {}), None
        try:
            declaration = (declarations.load(self.home, project) if approved is None
                           else declarations.parse(approved, f"projects/{project}.toml"))
            inputs = self._inputs(project)
            base = self._base_tag()
            key = fingerprint(project, base, json.dumps([declaration.setup, declaration.setup_hosts]),
                              *(inputs[name] for name in INPUTS))
            if known.get("status") == "failed" and known.get("fingerprint") == key:
                raise Held(known["note"])
            tag = f"{repository(project)}:{key}"
            if tag not in self.sbx.templates():
                self._build(project, declaration, inputs, base, tag, key)
            elif known.get("status") != "ready" or known.get("tag") != tag:
                self._record(project, "ready", key, tag=tag)
            return tag
        except Held:
            raise
        except Exception as error:
            note = str(error)
            if (known.get("status"), known.get("fingerprint"), known.get("note")) != ("failed", key, note):
                log.warning("%s is held: %s", project, note)
                self.failed(project, note)
                # keep the build's output if it got that far
                started = states(self.home).get(project, {}).get("status") == "building"
                with open(self.folder / f"{project}.log", "a" if started else "w", encoding="utf-8") as output:
                    output.write(f"\nFAILED: {note}\n")
                self._record(project, "failed", key, note=note)
            raise Held(note)

    def _inputs(self, project):
        """The lockfiles as they are on the base branch, from the orchestrator's own clone."""
        clone, commit = self.publisher.prepare(project)
        inputs = {}
        for name in INPUTS:
            try:
                inputs[name] = gitcmd.git(clone, "cat-file", "blob", f"{commit}:{name}")
            except gitcmd.GitError:
                raise declarations.DeclarationError(f"the base branch has no {name}")
        return inputs

    def _record(self, project, status, key, **more):
        jobs.write(self.folder / f"{project}.json", json.dumps(
            {"status": status, "fingerprint": key, "note": "", "updated": jobs.now(), **more}, indent=2))

    # ---- building ----
    def _build(self, project, declaration, inputs, base, tag, key):
        with open(self.folder / "build.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)  # one build at a time, as they share sandbox names
            self._record(project, "building", key)
            log.info("%s: building its template", project)
            with open(self.folder / f"{project}.log", "w", encoding="utf-8") as output:
                if base not in self.sbx.templates():
                    self._build_base(base, output)
                name = repository(project).replace("factory-p-", "factory-build-p-")
                with self._build_sandbox(name, base, declaration.setup_hosts, output):
                    self.sbx.execute(name, "mkdir", "-p", "/tmp/setup", log=output)
                    with tempfile.TemporaryDirectory() as scratch:
                        for file, content in {**inputs, "setup.sh": setup_script(declaration.setup).encode()}.items():
                            path = Path(scratch) / file
                            path.write_bytes(content)
                            target = f"/tmp/{file}" if file == "setup.sh" else f"/tmp/setup/{file}"
                            self.sbx.copy(path, name, target, log=output)
                    self.sbx.execute(name, "bash", "/tmp/setup.sh", user="root", log=output)
                    self.sbx.save(name, tag, log=output)
                self._remove_older(tag, output)
                output.write(f"\nBuilt {tag} at {datetime.datetime.now():%H:%M on %d %b}\n")
            self._record(project, "ready", key, tag=tag)
            log.info("%s: template %s built", project, tag)

    def _build_base(self, tag, output):
        name = "factory-build-base"
        with self._build_sandbox(name, sandbox_cli.STOCK_IMAGE, BASE_HOSTS, output):
            for file in BASE_FILES:
                self.sbx.copy(IMAGES / file, name, f"/tmp/{file}", log=output)
            self.sbx.execute(name, "bash", "/tmp/base.sh", user="root", log=output)
            self.sbx.save(name, tag, log=output)
        self._remove_older(tag, output)

    @contextlib.contextmanager
    def _build_sandbox(self, name, template, hosts, output):
        """A sandbox with no repo and no agent, that can reach only `hosts` and is gone afterwards."""
        with contextlib.suppress(sandbox_cli.SbxError):
            self.sbx.remove(name)  # left over from a build that was cut off
        try:
            self.sbx.create(name, template, self.memory, log=output)
            self.sbx.allow(name, hosts, log=output)
            yield
        finally:
            try:
                self.sbx.remove(name, log=output)
            except sandbox_cli.SbxError as error:
                log.warning("could not remove %s: %s", name, error)

    def _remove_older(self, tag, output):
        """Drop earlier builds of the same thing. Only tags this program made."""
        name = tag.split(":")[0]
        for other in self.sbx.templates():
            if other != tag and other not in self.in_use() and re.fullmatch(re.escape(name) + r":[0-9a-f]{12}", other):
                try:
                    self.sbx.remove_template(other, log=output)
                except sandbox_cli.SbxError as error:
                    log.warning("could not remove template %s: %s", other, error)
