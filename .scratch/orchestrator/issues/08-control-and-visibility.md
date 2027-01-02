# Controlling and watching the orchestrator

Label: wayfinder:grilling
Status: resolved
Assignee: rishijain
Blocked by: 06

## Question

How does the engineer start and stop it, stop one job, learn that a job needs them, and approve or request changes? Does it start at login, and what happens when the Mac sleeps?

## Answer

Agreed with the engineer. Nothing here has been tried yet.

- **Starting:** one command starts it, in the background. It does not start at login, so after a reboot nothing runs until the engineer starts it.
- **Terminal:** `start`, `stop` and `status` only. Job decisions are made on the dashboard.
- **One program:** the orchestrator also serves the dashboard.
- **Crashes:** it restarts itself. After 3 crashes in 10 minutes it sends a notification and stays off until started again.
- **Stop:** `stop` halts running steps at once and saves their work. The next `start` redoes them, without counting a failure.
- **Sleep:** it keeps a plugged-in Mac awake while a job is running and lets it sleep otherwise. A step interrupted by sleep is redone on wake, without counting a failure or against its time limit.
- **Controls:**
  - Approve and Request changes stay. Request changes also works on `ready` jobs.
  - Stop on a running job moves it to `needs-human`, marked "stopped by you".
  - Retry on a stopped or failed job takes an optional note for the agent.
  - Reject works on any unfinished job.
  - Hold is removed: a `needs-human` job already waits without holding a slot.
- **Alerts:** Mac notifications when a job becomes `needs-human` or `ready`, or when the whole factory is stuck (for example, an expired sign-in). Phone alerts are left for V2.

## Comments

From "The life of a job": the dashboard sends requests to the orchestrator and no longer edits job files. A job whose step failed offers Retry or Reject.

From "Usage limits and spending caps": the dashboard shows a limit wait, why and until when. The engineer can raise the daily dollar limit to end that wait.
