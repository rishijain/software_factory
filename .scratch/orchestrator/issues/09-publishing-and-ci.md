# Pull requests, tracks and CI rework under the orchestrator

Label: wayfinder:grilling
Status: resolved
Assignee: rishijain
Blocked by: 05, 06

## Question

Are track.py, open_pr.py and ci.py reused or replaced, and which process now owns publishing and CI watching (today partly the dashboard)?

## Answer

Agreed with the engineer. Nothing here has been tried yet.

- **Code:** `track.py`, `open_pr.py` and `ci.py` are replaced by parts of the orchestrator that keep their behaviour (track names, PR text, screenshots, CI log reports). `claim-id.sh` goes.
- **Owner:** the orchestrator alone publishes and watches CI.
- **Clones:** it keeps its own clone of each project, with Git hooks off, and runs no git in the engineer's working copy. The one exception: for a project without GitHub it commits and adds the `factory/` branch to the engineer's repo, so only the merge is left.
- **Publishing:** a job is `ready` only once published. A failure is retried once, then `needs-human` with Retry (publishing only) or Reject. The Retry PR button goes.
- **CI:** the "ready" notification waits until CI passes, or there is none. 2 automatic fixes, then `needs-human`.
- **Request changes on `ready`:** the running CI result is ignored, fixes are pushed as new commits (no force-push) and the fix count restarts. Merging that PR anyway stops the rework.
- **Draft PRs:** the engineer doesn't care whether a PR is a draft. Nothing relies on it, so only the dashboard and PR text warn against merging early.
- **Reject:** closes a job's own PR. Not offered for a subtask already committed to a shared PR; use Request changes.
- **Track merged early:** the remaining subtasks carry on from the updated base branch and are published in a new PR.
- **Merges without GitHub:** noticed when the branch is in the base branch, with a **Mark merged** button for squash merges.
- **Conflicts:** shown and notified only; Request changes sends the job back with the latest base branch.
- **CI exposure:** pushing stays automatic, although CI runs agent-written code before the engineer sees it. The repo scout reports what each project's workflows expose to `factory/` branches, and the engineer approves the project once. Projects with deploy or production secrets in PR workflows should be fixed first.

## Comments

From the confinement research: publishing runs git on the host over what the agent touched, so hooks or config planted by an agent could run outside confinement.

From "How agents are confined": agents work on a clone inside the sandbox, so shared worktrees go. Publishing starts from changes fetched out and treated as untrusted.

From "Controlling and watching the orchestrator": the orchestrator and dashboard are one program. Request changes works on `ready` jobs, so settle what that does to an open PR and a running CI check. Today's dashboard also has a Retry PR button.
