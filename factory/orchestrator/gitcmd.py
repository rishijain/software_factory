"""Running git. Hooks are never run."""
import os
import subprocess


class GitError(RuntimeError):
    pass


def git(cwd, *args, stdin=None, env=None):
    """Run git in `cwd` and return its standard output as bytes."""
    done = subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", *args], cwd=cwd, input=stdin, capture_output=True, timeout=600,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0", **(env or {})})
    if done.returncode:
        raise GitError(f"git {args[0]}: {done.stderr.decode(errors='replace').strip()[-600:]}")
    return done.stdout


def text(cwd, *args, **kwargs):
    return git(cwd, *args, **kwargs).decode().strip()


def github_origin(path):
    try:
        return "github.com" in text(path, "config", "--get", "remote.origin.url")
    except GitError:
        return False
