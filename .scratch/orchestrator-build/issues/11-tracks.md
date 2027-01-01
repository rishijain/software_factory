# 11: Tracks: subtasks on one branch and PR

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** A parent with subtasks in the queue runs them one at a time, each building on the last, published as one change.

**Blocked by:** 08 (Full queue rules and three slots); 09 (Publish to GitHub)

**Status:** ready-for-agent

- [ ] The parent and subtask format, including `→ track`, matches today's
- [ ] A track takes one job at a time and is held while one is in `needs-human`
- [ ] Later subtasks are added to the same PR, and nothing relies on the PR being a draft
- [ ] If the PR is merged early, the remaining subtasks carry on from the updated base into a new PR
- [ ] A subtask already committed to a shared PR cannot be rejected
