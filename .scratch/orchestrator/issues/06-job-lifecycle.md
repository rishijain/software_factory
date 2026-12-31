# The life of a job

Label: wayfinder:grilling
Status: resolved
Blocked by: 

## Question

Which states does a job go through; what happens on a failed, hung or crashed step and after a restart; when does it stop for a human and does it free its slot; where is job state kept and who may write it?

## Answer

Agreed with the engineer. Nothing here has been tried yet.

- **States:** `queued` (waiting for a free slot), `spec`, `build`, `review`, `approval`, `needs-human`, `ready` (waiting for the engineer to merge), then `merged`, `closed` or `rejected`. Only the last three are final. There is no `failed` state.
- **Job state:** one `job.json` per job, written only by the orchestrator. The dashboard sends it requests instead of editing files.
- **Failed step** (crash, time limit, no report): retried once with a fresh session, then `needs-human` with the reason. There the engineer gets **Retry** or **Reject**, not **Approve**. Time limits are configurable, starting at 60 minutes for the builder and 20 for other steps. A usage limit is not a failure.
- **Restart:** jobs carry on by themselves and redo only the interrupted step; finished work, such as completed reviews, is kept. An interrupted builder continues in its sandbox with its partial changes. A step interrupted twice counts as failed, so it can't loop.
- **Waiting for the engineer:** a `needs-human` job gives up its slot and goes ahead of new backlog items once answered. It still holds its track.
- **Sandboxes:** removed whenever a job stops running (`needs-human`, `ready` or final). The orchestrator first saves the work out, including a failed builder's half-finished changes. Retry and rework start a new sandbox and builder from the branch and the job's files. The saved work is untrusted output, as before.

Amended by [Usage limits and spending caps](10-limits-and-budget.md): during a limit wait sandboxes are removed and work resumes from the saved work, and the interruption doesn't count. A run that hits its API spending cap goes to `needs-human` without the automatic retry.

Amended by [Controlling and watching the orchestrator](08-control-and-visibility.md): the engineer can stop a running job, which moves it to `needs-human` with **Retry** or **Reject**, and can reject any unfinished job. Interruptions from the `stop` command or from sleep don't count towards "interrupted twice".
