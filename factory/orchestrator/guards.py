"""What may come out of a sandbox. Agents are assumed to be hostile, so this is decided in code.

A change is judged by what applying its patch to a private index gives, never by reading the patch text.
"""
import dataclasses
import os
import posixpath
import re
import tempfile

import gitcmd

LARGEST_PATCH = 20_000_000
LARGEST_SCREENSHOT, MOST_SCREENSHOTS = 5_000_000, 20
SCREENSHOT_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,60}\.png")
PNG = b"\x89PNG\r\n\x1a\n"

# Compared without regard to case.
CI_FOLDERS = {".github", ".gitlab", ".circleci", ".buildkite", ".forgejo", ".gitea", ".semaphore", ".teamcity",
              ".woodpecker"}
CI_FILES = re.compile(r"\.gitlab-ci.*\.ya?ml|\.travis\.yml|\.?appveyor\.yml|azure-pipelines.*\.ya?ml|jenkinsfile|"
                      r"\.drone\.ya?ml|\.woodpecker\.ya?ml|bitbucket-pipelines\.yml|buildspec.*\.ya?ml|"
                      r"cloudbuild.*\.(ya?ml|json)|\.cirrus\.yml|codemagic\.yaml")
INSTRUCTION_FILES = {"claude.md", "claude.local.md"}
IMPORT = re.compile(r"(?<![\w`])@([\w.~/-]+)")  # `@file` in a CLAUDE.md brings that file in

LINK, SUBMODULE = "120000", "160000"


class Unsafe(ValueError):
    """A change that must not leave its sandbox, with why."""


@dataclasses.dataclass(frozen=True)
class Change:
    paths: tuple = ()
    ci: tuple = ()  # CI config it touches
    agent_files: tuple = ()  # what instructs Claude in this project, and it touches


def inspect(clone, base_commit, patch):
    """What a patch changes in the project, or raise Unsafe."""
    if not patch:
        return Change()
    if len(patch) > LARGEST_PATCH:
        raise Unsafe(f"the change is over {LARGEST_PATCH // 1_000_000} MB")
    with tempfile.TemporaryDirectory() as scratch:
        env = {"GIT_INDEX_FILE": os.path.join(scratch, "index")}
        gitcmd.git(clone, "read-tree", base_commit, env=env)
        try:  # git itself refuses paths with `..` or `.git` in them
            gitcmd.git(clone, "apply", "--cached", "--binary", "--whitespace=nowarn", stdin=patch, env=env)
        except gitcmd.GitError as error:
            raise Unsafe(f"the change can't be applied inside the project: {error}")
        raw = gitcmd.git(clone, "diff", "--cached", "--raw", "-z", "--no-renames", "--no-abbrev", base_commit,
                         env=env).split(b"\0")
        after = _entries(gitcmd.git(clone, "ls-files", "-s", "-z", env=env), sha_field=1)
    before = _entries(gitcmd.git(clone, "ls-tree", "-r", "-z", "--full-tree", base_commit), sha_field=2)

    changed = []
    for head, name in zip(raw[::2], raw[1::2]):
        path, mode = os.fsdecode(name), head.split()[1].decode()
        parts = path.split("/")
        if path.startswith("/") or any(part in ("", ".", "..") or part.casefold() == ".git" for part in parts):
            raise Unsafe(f"a path leaves the project: {path!r}")
        if mode == SUBMODULE or parts[-1].casefold() == ".gitmodules":
            raise Unsafe(f"it changes Git's submodule settings: {path!r}")
        changed.append(path)
    _check_links(clone, before, after)

    instructions = _instructions(clone, before)
    return Change(
        paths=tuple(changed),
        ci=tuple(path for path in changed if _is_ci(path)),
        agent_files=tuple(path for path in changed if _is_instruction(path)
                          or any(path == one or path.startswith(f"{one}/") for one in instructions)))


def _entries(listing, sha_field):
    """{path: (mode, blob)} from `ls-files -s -z` or `ls-tree -r -z`."""
    found = {}
    for record in filter(None, listing.split(b"\0")):
        head, name = record.split(b"\t", 1)
        fields = head.decode().split()
        found[os.fsdecode(name)] = (fields[0], fields[sha_field])
    return found


def _blob(clone, sha):
    return os.fsdecode(gitcmd.git(clone, "cat-file", "blob", sha))


def _is_ci(path):
    parts = path.casefold().split("/")
    return parts[0] in CI_FOLDERS or bool(CI_FILES.fullmatch(parts[-1]))


def _is_instruction(path):
    parts = path.casefold().split("/")
    return ".claude" in parts or parts[-1] in INSTRUCTION_FILES


def _check_links(clone, before, after):
    """No symlink may lead out of the project. One the base branch already has is the project's own affair."""
    targets = {}

    def links(tree):
        found = {}
        for path, (mode, sha) in tree.items():
            if mode == LINK:
                if sha not in targets:
                    targets[sha] = _blob(clone, sha)
                found[path] = targets[sha]
        return found

    old, new = links(before), links(after)
    for path in new:
        if _leads_out(path, new) and not (before.get(path) == after[path] and _leads_out(path, old)):
            raise Unsafe(f"a symlink leads out of the project: {path!r}")


def _leads_out(path, links):
    """Follow a symlink as the filesystem would, through any other symlinks on the way."""
    done, todo, hops = path.split("/")[:-1], links[path].split("/"), 0
    if links[path].startswith("/"):
        return True
    while todo:
        part = todo.pop(0)
        if part in ("", "."):
            continue
        if part == "..":
            if not done:
                return True
            done.pop()
            continue
        if part.casefold() == ".git":
            return True
        done.append(part)
        target = links.get("/".join(done))
        if target is not None:
            hops += 1
            if hops > 40 or target.startswith("/"):
                return True
            done.pop()
            todo = target.split("/") + todo
    return False


def _instructions(clone, tree):
    """Files outside CLAUDE.md and .claude/ that those bring in, by symlink or `@file`, on the base branch."""
    found = set()
    todo = [path for path in tree if _is_instruction(path)]
    while todo:
        path = todo.pop()
        mode, sha = tree[path]
        if mode == LINK:
            named = [_blob(clone, sha)]
        elif path.casefold().endswith(".md"):
            named = [name.rstrip(".") for name in IMPORT.findall(_blob(clone, sha))]
        else:
            continue
        for name in named:
            other = posixpath.normpath(posixpath.join(posixpath.dirname(path), name))
            if other in found or other == "." or other.startswith(("/", "..", "~")):
                continue
            found.add(other)
            todo += [each for each in tree if each == other or each.startswith(f"{other}/")]
    return found


def is_screenshot(name, data):
    return bool(SCREENSHOT_NAME.fullmatch(name)) and len(data) <= LARGEST_SCREENSHOT and data.startswith(PNG)
