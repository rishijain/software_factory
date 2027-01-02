"""Running git. Hooks are never run."""
import os
import subprocess


class GitError(RuntimeError):
    def __init__(self, message, status=None, output=b""):
        super().__init__(message)
        self.status, self.output = status, output


def git(cwd, *args, stdin=None, env=None, config=()):
    """Run git in `cwd` and return its standard output as bytes."""
    done = subprocess.run(
        ["git", *(x for one in ("core.hooksPath=/dev/null", *config) for x in ("-c", one)), *args], cwd=cwd, input=stdin, capture_output=True, timeout=600,
        env={"GIT_SSH_COMMAND": "ssh -o BatchMode=yes", **os.environ, "GIT_TERMINAL_PROMPT": "0", **(env or {})})
    if done.returncode:
        raise GitError(f"git {args[0]}: {done.stderr.decode(errors='replace').strip()[-600:]}", done.returncode,
                       done.stdout)
    return done.stdout


def text(cwd, *args, **kwargs):
    return git(cwd, *args, **kwargs).decode().strip()
