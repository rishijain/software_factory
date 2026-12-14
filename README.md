# Software factory

A Claude Code loop that works across separate project repos: feature → spec → build → 4 parallel reviews → approver → ready for the engineer.

This repo is the **home**. It holds the agents, the policy and the job state, but none of the project code.
Each project stays its own git repo (history intact); the factory registers it and works in git worktrees of it.

## Layout
```
.claude/ (agents, skill)
factory/
  policy.md               git policy + scope rule (shared by all projects)
  projects.json           registry: name -> { path, github owner/repo, base_branch }
  projects/<project>.md   per-project facts: stack, verified commands, conventions, review focus
  config.json  backlog.md  jobs/<id>/job.json  dashboard.html
  claim-id.sh  ids/<nnn>  claims job numbers, so parallel sessions never share one
  worktrees/<id>/         (gitignored) a checkout of the project repo on branch factory/<id>
~/projects/<project>/     your repos, wherever they are; only referenced by absolute path
```

## Use
Open Claude Code in this repo. For each project, once:
```
/factory init <project> /absolute/path/to/repo
```
`repo-scout` reads that repo, registers it in `factory/projects.json` and fills in
`factory/projects/<project>.md`. Review what it wrote. Then run `/factory <project> <feature>`, or add
`- [ ] [<project>] <feature>` lines to `factory/backlog.md` and run `/factory next`.

Jobs from different projects can run in parallel sessions. Job ids are global; the branch is `factory/<id>`
in the project's repo. The engineer commits, pushes (to the project's own `origin`) and opens the PR.
Agents never edit `.github/`; each project keeps its own CI.

Dashboard: `cd factory && python3 -m http.server 8765`, open http://localhost:8765/dashboard.html
(filter by project in the header).

## Toward GitHub
Each `job.json` records `repo` and `source` (`local` now, `github` + issue number later), so intake can
become a second adapter beside `backlog.md`: `gh issue list --repo <owner/repo> --label factory` for each
registered project. The planned shape is reusable workflows in this repo and a ~10-line caller workflow in each
project repo, with a GitHub App for cross-repo access. The pipeline is a single entry point (not one workflow per stage).
