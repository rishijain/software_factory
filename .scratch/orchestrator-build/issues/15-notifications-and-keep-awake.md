# 15: Mac notifications and keep-awake

**Spec:** [the orchestrator spec](../../orchestrator/spec.md)

**What to build:** The engineer is told when something needs them without watching the dashboard, and a plugged-in Mac stays awake while work runs.

**Blocked by:** 10 (CI watching and rework)

**Status:** resolved

- [x] Notifications for a job becoming `needs-human` or `ready`, a stuck factory (such as an expired sign-in), a failed template build and a newly red base
- [x] The `ready` notification waits until CI passes or there is none
- [x] The Mac is kept awake only while plugged in and a job is running
- [x] Everything Mac-only is in the host part

## Answer

Built 2027-01-01. Tested with fakes. On the engineer's Mac, `host.notify` and `KeepAwake` were run once by hand:
`caffeinate` registered and released its sleep assertion, but the Mac was on battery, so staying awake on mains
power was not observed. Nobody has confirmed that the notification appeared.

- What says something is in `alerts.py`; `osascript` and `caffeinate` are in `host.py`. `start --fake` uses neither.
- An expired Claude sign-in is recognised by a 401 / "Failed to authenticate" result, seen with a made-up token
  outside a sandbox. The `gh` and `sbx` sign-in messages are guesses and have not been seen.
- A stuck factory is only announced: it goes on taking queue lines, and their jobs end in `needs-human`.
- A `ready` pull request whose CI is cancelled sends nothing, as it has neither passed nor got no CI.
