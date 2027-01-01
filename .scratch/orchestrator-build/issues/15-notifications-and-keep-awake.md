# 15: Mac notifications and keep-awake

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** The engineer is told when something needs them without watching the dashboard, and a plugged-in Mac stays awake while work runs.

**Blocked by:** 10 (CI watching and rework)

**Status:** ready-for-agent

- [ ] Notifications for a job becoming `needs-human` or `ready`, a stuck factory (such as an expired sign-in), a failed template build and a newly red base
- [ ] The `ready` notification waits until CI passes or there is none
- [ ] The Mac is kept awake only while plugged in and a job is running
- [ ] Everything Mac-only is in the host part
