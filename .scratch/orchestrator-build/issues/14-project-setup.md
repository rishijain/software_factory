# 14: Project setup and project approval

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** `/factory init <project> <path>` has a sandboxed scout propose the declaration and project notes; the engineer approves them, with what CI exposes, on the dashboard.

**Blocked by:** 03 (Dashboard served by the orchestrator); 05 (A job runs in real sandboxes with real agents)

**Status:** resolved

- [x] The scout runs in a sandbox and proposes `<p>.toml` and `<p>.md`; after approval the commands are verified
- [x] What CI workflows expose to `factory/` branches is reported, including deploy or production secrets
- [x] Exactly what was approved is stored and used
- [x] After a `.toml` change new jobs wait and running ones keep the approved version; after a CI workflow change jobs stop before pushing and can be retried once approved again
- [x] Tests needing a real key are skipped and listed as not run

## Answer

Built 2027-01-01. Tested with fake agents and sandboxes, and the scout once through the real agent-calling code
with a stand-in `sbx`. The scout has not been run with real Claude or Docker Sandboxes, and the approval view was
not looked at in a browser.

- `python3.12 factory/orchestrator init <project> [path]` runs the scout; `/factory init` calls it. The worker
  verifies the commands, in a slot, after approval.
- The approval is `factory/approvals/<project>.json`. Jobs take the approved declaration each time they get a slot.
- What CI exposes is read by code from the workflow text, not by an agent. It does not check branch filters, and
  can't see GitHub's settings (default token permissions, environment and organisation secrets).
- After a CI change new jobs still start, and stop before pushing, as the spec says.
- A Retry after that moves the job onto the latest base, so its branch has the approved workflows. **Not
  covered:** a track's job, and a job that was under way when the change was approved before it reached
  publishing, keep the workflow files of their older base on their branch.
