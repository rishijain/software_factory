# 07: Guards on sandbox output

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** A hostile agent cannot get anything out of its sandbox except a code change, reports and screenshots, and a change the engineer must see is stopped in code.

**Blocked by:** 05 (A job runs in real sandboxes with real agents); 06 (Review rounds and the engineer's decisions)

**Status:** ready-for-agent

- [ ] A change to CI config is never pushed or approved; the engineer can only Request changes or Reject
- [ ] Patch paths must stay inside the project; reports and screenshots have size limits; screenshot names are short slugs
- [ ] No Git settings or hooks are taken from a sandbox and no Git hooks are run
- [ ] Reviewers and approver get the base branch's `CLAUDE.md` and `.claude/`, and a change to either sends the job to the engineer
- [ ] Each guard has a test with hostile input
