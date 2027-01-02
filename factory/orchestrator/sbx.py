"""The `sbx` (Docker Sandboxes) command. Everything that runs it goes through here."""
import contextlib
import json
import os
import shlex
import subprocess
import tempfile
import threading
import time

STOCK_IMAGE = "docker/sandbox-templates:claude-code"
POSTGRES_START = ["sudo", "pg_ctlcluster", "18", "main", "start"]
SHORT, LONG = 600, 3600  # seconds
MOST_OUTPUT = 100_000_000  # bytes from one command in a sandbox


class SbxError(RuntimeError):
    pass


class SbxTimeout(SbxError):
    pass


class SbxTooMuch(SbxError):
    pass


def _bounded(command, stdin, timeout, limit):
    """Run a command, ending it if it writes more than `limit` bytes: what is in a sandbox is not to be trusted
    to stop. Returns (exit code, stdout, stderr)."""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=out, stderr=err) as process:
            end = time.monotonic() + timeout

            def too_much():
                return sum(os.fstat(file.fileno()).st_size for file in (out, err)) > limit

            def feed():
                with contextlib.suppress(OSError):  # it ended without reading it all
                    with process.stdin as pipe:
                        pipe.write(stdin)

            # Not `communicate`: called again after a timeout, it can stop sending the input.
            feeder = threading.Thread(target=feed, daemon=True)
            feeder.start()
            try:
                while True:
                    try:
                        process.wait(min(0.2, max(0, end - time.monotonic())))
                        break
                    except subprocess.TimeoutExpired:
                        if too_much():
                            raise SbxTooMuch(f"wrote more than {limit} bytes")
                        if time.monotonic() >= end:
                            raise
                if too_much():
                    raise SbxTooMuch(f"wrote more than {limit} bytes")
            finally:
                process.kill()  # nothing to do if it has ended
                feeder.join(5)
        out.seek(0)
        err.seek(0)
        return process.returncode, out.read(), err.read()


class Sbx:
    def __init__(self, program="sbx"):
        self.program = program

    def run(self, *args, log=None, timeout=SHORT):
        """Run one command. With `log`, its output goes there as it happens; otherwise it is returned."""
        command = [self.program, "--no-input", *map(str, args)]
        if log:
            log.write(f"$ sbx {shlex.join(command[2:])}\n")
            log.flush()
        try:
            done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=log or subprocess.PIPE,
                                  stderr=subprocess.STDOUT, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise SbxError(f"sbx {args[0]} took more than {timeout} seconds")
        except OSError as error:
            raise SbxError(f"can't run sbx: {error}")
        output = "" if log else done.stdout.decode(errors="replace")
        if done.returncode:
            raise SbxError(f"sbx {args[0]} failed with exit {done.returncode}" + (f": {output[-600:]}" if output else ""))
        return output

    def read(self, name, *command, stdin=b"", env=None, workdir=None, timeout=SHORT, limit=MOST_OUTPUT):
        """Run a command in a sandbox and return its standard output as it is, errors kept apart."""
        options = [*(["-w", str(workdir)] if workdir else []),
                   *(x for k, v in (env or {}).items() for x in ("-e", f"{k}={v}"))]
        full = [self.program, "--no-input", "exec", "-i", *options, name, *map(str, command)]
        try:
            code, out, err = _bounded(full, stdin, timeout, limit)
        except subprocess.TimeoutExpired:
            raise SbxTimeout(f"took more than {timeout // 60} minutes")
        except OSError as error:
            raise SbxError(f"can't run sbx: {error}")
        if code:
            said = (err or out).decode(errors="replace").strip()[-600:]
            failure = SbxError(f"{command[0]} failed in the sandbox with exit {code}: {said}")
            failure.output = out
            raise failure
        return out

    def _listing(self, *args):
        """The JSON a command prints. Errors go elsewhere, so that a warning can't spoil it."""
        try:
            done = subprocess.run([self.program, "--no-input", *args, "--json"], stdin=subprocess.DEVNULL,
                                  capture_output=True, timeout=SHORT, check=True)
            return json.loads(done.stdout)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            raise SbxError(f"can't read `sbx {' '.join(args)}`: {error}")

    def hosts_allowed_by_default(self):
        """What every sandbox may reach before it is given any rule of its own."""
        return [host for rule in self._listing("policy", "ls").get("rules") or []
                if rule.get("scope") == "global" and rule.get("decision") == "allow"
                and str(rule.get("resource_type", "")).startswith("network") and rule.get("status") == "active"
                for host in rule.get("resources") or []]

    def has_secret(self, env, host):
        """Whether a global custom secret is saved. Only sbx ever sees its value."""
        return any(secret.get("scope") == "global" and secret.get("env") == env and host in secret.get("targets", [])
                   for secret in self._listing("secret", "ls", "-g").get("custom_secrets") or [])

    def stop(self, name):
        self.run("stop", name)

    def names(self):
        """The names of the sandboxes there are."""
        return self.run("ls", "-q").split()

    def templates(self):
        """The saved templates, as name:tag."""
        listed = self.run("template", "ls", "--json")
        try:
            found = json.loads(listed[listed.index("["):])
            return {f"{t['repository'].removeprefix('docker.io/library/')}:{t['tag']}" for t in found}
        except (ValueError, KeyError, TypeError) as error:
            raise SbxError(f"can't read `sbx template ls`: {error}")

    def create(self, name, template, memory, clone=None, log=None):
        """A new sandbox with no network rules of its own. With `clone`, it holds a copy of that repo."""
        self.run("create", "--name", name, "-t", template, "--pull", "missing" if template == STOCK_IMAGE else "never",
                 "-m", memory, "--skills", "off", *(["--clone"] if clone else []), "shell",
                 *([clone] if clone else []), log=log, timeout=LONG)

    def allow(self, name, hosts, log=None):
        for host in hosts:
            self.run("policy", "allow", "network", "--sandbox", name, host, log=log)

    def copy(self, source, name, target, log=None):
        self.run("cp", source, f"{name}:{target}", log=log)

    def execute(self, name, *command, user=None, env=None, log=None, timeout=LONG):
        options = [*(["-u", user] if user else []), *(x for k, v in (env or {}).items() for x in ("-e", f"{k}={v}"))]
        return self.run("exec", *options, name, *command, log=log, timeout=timeout)

    def start_services(self, name, services, log=None):
        """A template saves disk only, so this is needed in every new or restarted sandbox."""
        if "postgres" in services:
            self.execute(name, *POSTGRES_START, log=log, timeout=SHORT)

    def save(self, name, tag, log=None):
        self.run("stop", name, log=log)
        self.run("template", "save", name, tag, log=log, timeout=LONG)

    def remove(self, name, log=None):
        self.run("rm", "--force", name, log=log)

    def remove_template(self, tag, log=None):
        self.run("template", "rm", "--force", tag, log=log)
