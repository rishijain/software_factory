# Room for GitHub issues and a V2 host

Label: wayfinder:grilling
Status: resolved
Assignee: rishijain
Blocked by: 05, 06

## Question

What boundaries must the first version have so that GitHub issue intake and a server or GitHub Actions host can be added without a rewrite?

## Answer

Agreed with the engineer. Nothing here has been tried yet.

- **How much now:** clear boundaries only, one implementation behind each. No plugin system, settings or unused code for a later version.
- **Work sources:** the part that reads `factory/queue.md` is separate from the part that runs jobs. A source hands over work (project, text, subtasks, where it came from) and is told when it becomes a job; `job.json` records the source. Nothing outside it may rely on `queue.md` existing: a GitHub Actions version would take work purely from GitHub and have no such file.
- **Issue trigger (for later):** only a label the engineer added themselves starts a job. Labels added by collaborators or issue templates don't.
- **Linux server:** the move to prepare for. Mac-only parts (notifications, keeping the Mac awake, starting and restarting) sit together in one place. The dashboard stays local-only with no login, reached on a server through an SSH tunnel.
- **Projects without GitHub:** they work on the Mac only.
- **GitHub Actions:** wanted eventually, but nothing is designed for it now, and moving there may take rework.

Moving lines from `backlog.md` to `queue.md` stays manual, as agreed in [When a backlog item is picked up](07-pickup-rules.md).
