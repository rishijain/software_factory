# When checks already fail on the base branch

Label: wayfinder:grilling
Status: resolved
Assignee: rishijain
Blocked by: 

## Question

A project's checks can fail before the factory changes anything. `invoicemanagement` is one: its `scan_ruby` CI job fails on `main` (see [the template test](16-prove-rails-template.md)). Under the agreed CI rework, each of its jobs would likely spend both automatic fixes on failures it did not cause, possibly upgrading gems outside the feature, and end in `needs-human`.

Decide what the orchestrator does: whether it checks the base branch (in the sandbox or from CI results), which failures a job is expected to fix, what "ready" means while the base is red, and whether new failures without a code change (a fresh advisory) are treated differently.

## Answer

Agreed with the engineer. Nothing here has been tried yet.

- **Base result:** the orchestrator reads GitHub's CI results for the base commit the job branched from. It does not run the checks itself. Projects without GitHub have no CI step.
- **What a job fixes:** only checks that pass on the base and fail on its PR, compared by check name. A new problem inside an already red check is not caught.
- **Ready:** the job still becomes `ready`. The PR text, dashboard and notification name the checks that were already failing.
- **Not the job's fault:** the fixing agent may say its change did not cause a failure (new advisory, flaky test). The job goes to `needs-human` with the explanation, without changing code.
- **Red base:** one notification and a mark on the project in the dashboard; its jobs keep starting. The factory adds nothing to `queue.md` or `backlog.md` and opens no issue. Suggesting a fix job both ways was considered and left for V2.
- **Agents:** the builder and reviewers get the list of checks red on the base, and don't count those failures against the job.
- **No base result:** the orchestrator waits while the base commit's checks run. A check with no base result, such as one that runs only on PRs, is one the job is expected to fix.

A consequence: a job queued by the engineer to fix a red check gets no automatic rework if that check stays red. The engineer sees the warning and uses Request changes.
