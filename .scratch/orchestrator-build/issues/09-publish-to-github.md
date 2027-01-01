# 09: Publish to GitHub

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** An approved job for a GitHub project becomes a pull request with screenshots, opened by the orchestrator from its own clone, and the job ends when the PR is merged or closed.

**Blocked by:** 06 (Review rounds and the engineer's decisions); 07 (Guards on sandbox output)

**Status:** ready-for-agent

- [ ] Branch names, PR text and screenshots are as today; pushing is automatic and nothing merges
- [ ] No git runs in the engineer's working copy for a GitHub project
- [ ] A job becomes `ready` only once published; a publishing failure is retried once, then `needs-human`
- [ ] `merged` and `closed` are noticed; without GitHub, a merge is noticed from the base branch and Mark merged covers squashes
- [ ] The job life is tested with a fake GitHub
