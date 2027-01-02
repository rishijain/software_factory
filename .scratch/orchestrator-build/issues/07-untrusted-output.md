# 07: Guards on sandbox output

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** A hostile agent cannot get anything out of its sandbox except a code change, reports and screenshots, and a change the engineer must see is stopped in code.

**Blocked by:** 05 (A job runs in real sandboxes with real agents); 06 (Review rounds and the engineer's decisions)

**Status:** resolved

- [x] A change to CI config is never pushed or approved; the engineer can only Request changes or Reject
- [x] Patch paths must stay inside the project; reports and screenshots have size limits; screenshot names are short slugs
- [x] No Git settings or hooks are taken from a sandbox and no Git hooks are run
- [x] Reviewers and approver get the base branch's `CLAUDE.md` and `.claude/`, and a change to either sends the job to the engineer
- [x] Each guard has a test with hostile input

## Answer

Built 2027-01-01. Tested with hostile input against fake sandboxes and the stand-in for `sbx`; not run in a real
sandbox or with real agents.

- A change is judged by applying its patch to a private index, never by reading the patch text.
- CI config stops the job right after the build, before any review is paid for.
- For a changed `CLAUDE.md` or `.claude/`, the reviews and the approver still run; then the job waits for you.
- Beyond the spec: files that the base `CLAUDE.md` brings in (`@file`, symlinks) count as instructions too, and
  nested `CLAUDE.md`, `.claude/` and `CLAUDE.local.md` are covered.
- Limits: patch 20 MB, one report 200,000 characters, output of one sandbox command 100 MB.
