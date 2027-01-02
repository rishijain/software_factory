"""Sandboxes: where agents work.

A sandbox provider has `create(clone, job) -> Sandbox`, a private checkout at the job's base commit. For what an
orchestrator that crashed left behind it has `recover(clone, job, name) -> Sandbox or None`, and `sweep(keep)`,
which removes the rest.
"""
import contextlib
import io
import logging
import secrets
import tarfile
import threading
import types
from pathlib import Path

import declarations
import gitcmd
import guards
import sbx as sandbox_cli

log = logging.getLogger("orchestrator")

CLAUDE_HOST = "api.anthropic.com"
SOURCE = "/run/sandbox/source"  # where `sbx create --clone` mounts the repo it copies, read-only
SCRATCH = "/tmp/factory"  # in the sandbox, outside the clone
SCREENSHOTS = f"{SCRATCH}/screenshots"
# The same patch whatever the sandbox's own Git settings say.
PATCH = ("diff", "--cached", "--binary", "--no-ext-diff", "--no-textconv", "--no-renames", "--no-color",
         "--src-prefix=a/", "--dst-prefix=b/")


class Sandbox:
    """A private checkout at the job's base commit. Work leaves it only as a binary patch."""

    def __init__(self, path, base_commit):
        self.path = Path(path)
        self.base_commit = base_commit
        self.name = str(path)  # what `recover` is given
        self.keep = False  # its work could not be saved: don't remove it

    closed = False  # whether `close` has ended it

    def staged_patch(self):
        return self.git(*PATCH, self.base_commit)

    def git(self, *args, **options):
        return gitcmd.git(self.path, *args, **options)

    def apply(self, patch):
        if patch:
            self.git("apply", "--index", "--binary", "--whitespace=nowarn", stdin=patch)

    def use_base(self, paths):
        """Put these files on disk as the base commit has them. What is staged stays staged."""
        if paths:
            self.git("--literal-pathspecs", "restore", f"--source={self.base_commit}", "--worktree", "--", *paths)

    def salvage(self):
        """The patch of everything changed so far, staged or not, even after `close`."""
        self.git("add", "-A")
        return self.staged_patch()

    def stop(self):
        """Stop it between steps. It keeps its files, and starts again when next used."""

    def close(self):
        """Stop it for good: whatever runs in it ends, and nothing more can start."""

    def screenshots(self):
        """{file name: PNG bytes} of what the builder captured."""
        return {}

    def remove(self):
        raise NotImplementedError


class SbxSandbox(Sandbox):
    """A Docker Sandbox holding a clone of the orchestrator's clone, at the same path as on the Mac."""

    def __init__(self, commands, name, clone, base_commit, declaration, record=None):
        super().__init__(clone, base_commit)
        self.commands, self.name, self.declaration = commands, name, declaration
        self.record = record  # the file saying it may exist
        self.sessions = {}  # role -> the Claude session to resume
        self.interruptions = 0  # how many times a step's time limit has stopped it
        self._running, self._closed = False, False
        self._lock = threading.Lock()  # the reviewers share a sandbox

    @property
    def closed(self):
        return self._closed

    def start(self):
        """Make sure it is running with its services, which a stop ends."""
        with self._lock:
            if self._closed:
                raise sandbox_cli.SbxError("the sandbox has been closed")
            if not self._running:
                self.commands.start_services(self.name, self.declaration.services)
                self._running = True

    def read(self, *command, **options):
        self.start()
        return self.commands.read(self.name, *command, **options)

    def git(self, *args, **options):
        return self.read("git", "-C", self.path, "-c", "core.hooksPath=/dev/null", *args, **options)

    def put(self, folder, files):
        """Replace a folder in the sandbox with these files ({relative path: bytes})."""
        packed = io.BytesIO()
        with tarfile.open(fileobj=packed, mode="w") as tar:
            for name, data in files.items():
                entry = tarfile.TarInfo(name)
                entry.size, entry.mode = len(data), 0o644
                tar.addfile(entry, io.BytesIO(data))
        self.read("sh", "-c", 'rm -rf "$1" && mkdir -p "$1" && tar -x -C "$1"', "sh", folder,
                  stdin=packed.getvalue())

    def salvage(self):
        self._closed = False
        self.git("add", "-A")
        return self.staged_patch()

    def screenshots(self):
        # Regular files only: a link must not be followed. Read through exec, so no file lands on the Mac by itself.
        listed = self.read("sh", "-c", 'mkdir -p "$1" && find "$1" -maxdepth 1 -type f -printf "%s %f\\0"',
                           "sh", SCREENSHOTS).decode(errors="replace")
        found = {}
        for entry in sorted(filter(None, listed.split("\0"))):
            size, _, name = entry.partition(" ")
            # The listing is the sandbox's word, so what is read is checked again.
            if (guards.SCREENSHOT_NAME.fullmatch(name) and size.isdigit() and int(size) <= guards.LARGEST_SCREENSHOT
                    and len(found) < guards.MOST_SCREENSHOTS):
                data = self.read("head", "-c", guards.LARGEST_SCREENSHOT + 1, f"{SCREENSHOTS}/{name}",
                                 limit=guards.LARGEST_SCREENSHOT + 1)
                if guards.is_screenshot(name, data):
                    found[name] = data
                    continue
            log.warning("%s: left behind a screenshot with a bad name, size, number or content: %r", self.name,
                        name[:100])
        return found

    def stop(self):
        with self._lock:
            self._running = False
            self.commands.stop(self.name)

    def interrupt(self):
        """A step ran out of time. Killing `sbx exec` leaves the agent running, so the sandbox is stopped."""
        self.interruptions += 1
        with contextlib.suppress(sandbox_cli.SbxError):
            self.stop()

    def close(self):
        self._closed = True
        with contextlib.suppress(sandbox_cli.SbxError):
            self.stop()

    def remove(self):
        try:
            self.commands.remove(self.name)
        except sandbox_cli.SbxError as error:
            log.warning("could not remove %s: %s", self.name, error)
        else:
            if self.record:
                self.record.unlink(missing_ok=True)


class SbxSandboxes:
    def __init__(self, home, commands, memory):
        self.home, self.commands, self.memory = home, commands, memory
        self.records = home / "sandboxes"  # a file for each that may exist, written before it is made

    def create(self, clone, job):
        approved, project = job.get("declaration"), job["project"]
        declaration = (declarations.load(self.home, project) if approved is None
                       else declarations.parse(approved, f"projects/{project}.toml"))
        name = f"factory-job-{job['id'].split('-')[0]}-{secrets.token_hex(4)}"
        self.records.mkdir(exist_ok=True)
        (self.records / name).touch()
        sandbox = SbxSandbox(self.commands, name, clone, job["base_commit"], declaration, self.records / name)
        try:
            self.commands.create(name, job["template"], self.memory, clone=str(clone))
            self.commands.allow(name, [*declaration.job_hosts, f"{CLAUDE_HOST}:443"])
            # The base commit may only be a remote branch of the orchestrator's clone.
            # Not from `origin`: in the sandbox that is the project's GitHub URL, which it can't reach.
            sandbox.git("fetch", "-q", SOURCE, "+refs/remotes/origin/*:refs/remotes/factory/*")
            sandbox.git("checkout", "-q", "--detach", job["base_commit"])
        except BaseException:  # `stop` too: no sandbox is left behind
            sandbox.remove()
            raise
        return sandbox

    def recover(self, clone, job, name):
        """A sandbox left from before, to save its work from. Its services are not needed for that."""
        if not (self.records / name).is_file():
            return None
        nothing = types.SimpleNamespace(services=(), env={}, job_hosts=())
        return SbxSandbox(self.commands, name, clone, job["base_commit"], nothing, self.records / name)

    def sweep(self, keep=()):
        """Remove the sandboxes this factory made and did not get to remove."""
        records = [path for path in self.records.glob("factory-job-*") if path.name not in keep]
        if not records:
            return
        try:
            existing = set(self.commands.names())
        except sandbox_cli.SbxError as error:
            log.warning("could not look for leftover sandboxes: %s", error)
            return
        for record in records:
            if record.name in existing:
                SbxSandbox(self.commands, record.name, self.home, None, None, record).remove()
            else:
                record.unlink(missing_ok=True)
