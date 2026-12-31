# When a backlog item is picked up

Label: wayfinder:grilling
Status: resolved
Assignee: rishijain
Blocked by: 

## Question

Does every unchecked line start as soon as there is a free slot, or does the engineer mark items as ready? What about order, editing the backlog while jobs run, unusable lines, pausing intake, and a cap on jobs per day?

## Answer

Agreed with the engineer. Nothing here has been tried yet.

- **Two files:** `factory/backlog.md` is the engineer's notes; the orchestrator never reads or writes it. The engineer moves lines into `factory/queue.md` to hand them over. Marking ready lines inside `backlog.md` was the alternative; two files avoids a new marker and keeps the engineer and orchestrator out of each other's file.
- **Ready:** every unchecked line in `queue.md` can start, with no further mark, once the file has been unchanged for 30 seconds.
- **When a line becomes a job:** only when a slot is free for it. Until then it is plain text that can be reworded, reordered or deleted. `queued` covers only existing jobs waiting to get a slot back.
- **Order:** existing jobs waiting for a slot (answered, CI rework, requested changes, retry), then queue lines top to bottom. A line whose track is busy is skipped without holding up those below. No priority labels.
- **Tracks:** a parent moves to `queue.md` with its subtasks; ones that aren't ready stay in the backlog. Later subtasks go under the same parent, keeping its `→ track` mark. After the PR merges they need a new parent.
- **Editing while jobs run:** editing or deleting a line that has become a job changes nothing; jobs are stopped from the dashboard. A line with the same project and text as an unfinished job is skipped and reported, so a stale editor buffer can't start it twice.
- **Unusable lines** (unknown project, not set up, near-misses such as `- [] [app] …`): the file is left alone, the dashboard shows why, and the line is picked up once fixed.
- **Pause:** a dashboard switch stops new queue lines only. Running jobs, rework and answers carry on. It survives a restart.
- **No daily job cap:** spend is left to "Usage limits and spending caps".

## Comments

Amended by [Pull requests, tracks and CI rework](09-publishing-and-ci.md): if a track's PR is merged while it still has unfinished subtasks, they carry on into a new PR under the same parent. A new parent is needed only once all of them are done and merged.
