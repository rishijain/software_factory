# 11: Tracks: subtasks on one branch and PR

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** A parent with subtasks in the queue runs them one at a time, each building on the last, published as one change.

**Blocked by:** 08 (Full queue rules and three slots); 09 (Publish to GitHub)

**Status:** resolved

- [x] The parent and subtask format, including `→ track`, matches today's
- [x] A track takes one job at a time and is held while one is in `needs-human`
- [x] Later subtasks are added to the same PR, and nothing relies on the PR being a draft
- [x] If the PR is merged early, the remaining subtasks carry on from the updated base into a new PR
- [x] A subtask already committed to a shared PR cannot be rejected

## Answer

Built 2027-01-01. Tested with fake agents and a fake GitHub on real throwaway repos; not tried against GitHub or
with real agents (ticket 17).

Choices made where the spec said nothing:

- CI and conflicts are followed only on the newest published subtask, and it carries the automatic fix count on.
- A later subtask's CI is compared with the base branch commit the track started from, not with the subtask under it.
- Request changes on an earlier subtask builds only the fix, on top of the newest commit.
- A conflict with the base brings the whole track's change onto it, as a merge commit.
- After an early merge the new pull request is on a new branch (`factory/<track>-2`). A subtask being built then is
  moved over; if that conflicts it goes back to the builder for another round.
- A pull request closed without merging holds the rest of its track: put them under a new parent.
- Mark merged on a subtask also marks the ones under it.
