---
name: factory
description: Set up a project for the software factory. A sandboxed scout proposes what the project needs and the facts its agents read. Use only when the user types /factory.
argument-hint: "init <project> [path]"
disable-model-invocation: true
---
# /factory init <project> [path]

Set up one project, or refresh it. This is the only `/factory` command: the orchestrator
(`factory/orchestrator`) takes work from `factory/queue.md` and runs each job itself, and the engineer decides
about jobs on its dashboard. For anything but `init`, say that, point to `README.md`, and stop.

The repo scout runs in a sandbox, not as a subagent of yours: don't spawn it, and don't read the project's code
yourself. All paths are relative to the factory home, this repo.

1. Run `python3.12 factory/orchestrator init <project> [path]`, in the background: the first time it builds the
   base image, which can take a long while. It registers the project, and writes `factory/projects/<project>.md`
   and `<project>.toml`. Give `path` for a project not yet in `factory/projects.json`.
2. If it fails, show what it printed and stop.
3. Show the engineer both files and everything it printed: unknowns, tests not run and what CI exposes. If CI
   gives `factory/` branches deploy or production secrets, say that this should be fixed first.
4. Apply their corrections to the two files yourself. Do not commit.
5. Tell them to approve the project on the dashboard (`python3.12 factory/orchestrator start`). You can't
   approve it for them. The orchestrator verifies the commands after approval, and new jobs wait until then
   whenever the `.toml` differs from what was approved.
