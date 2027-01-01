# 09: Publish to GitHub

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** An approved job for a GitHub project becomes a pull request with screenshots, opened by the orchestrator from its own clone, and the job ends when the PR is merged or closed.

**Blocked by:** 06 (Review rounds and the engineer's decisions); 07 (Guards on sandbox output)

**Status:** resolved

- [x] Branch names, PR text and screenshots are as today; pushing is automatic and nothing merges
- [x] No git runs in the engineer's working copy for a GitHub project
- [x] A job becomes `ready` only once published; a publishing failure is retried once, then `needs-human`
- [x] `merged` and `closed` are noticed; without GitHub, a merge is noticed from the base branch and Mark merged covers squashes
- [x] The job life is tested with a fake GitHub

## Answer

Built 2027-01-01. Tested with a fake GitHub (a local bare repo for pushes), including that no git command names
the engineer's working copy. Nothing has been pushed to GitHub and no real pull request has been opened: `gh pr
create`, uploads and cloning with `gh`'s sign-in are untried until ticket 17.

- A project is on GitHub if its `origin` (read from `.git/config`, without running git) or `projects.json` says so.
- Publishing again after a partial failure reuses the commit, so the push stays a fast-forward.
- Rejecting a job closes its pull request within 30 seconds. The branch is left.
- A pull request merged or closed before requested changes are published ends the job; nothing more is pushed.
- With `start --fake`, nothing is pushed to GitHub and no pull request is opened.

Left for later tickets:

- **10:** CI is not watched. A job already running when its PR is merged carries on until it tries to publish.
- **11:** tracks.
