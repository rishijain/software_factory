# Software factory

A Claude Code loop for a monorepo: feature → spec → build → 4 parallel reviews → approver → ready for the engineer.

## Layout
```
.claude/ (agents, skill)
factory/
  policy.md               git policy + project-scope rule (shared by all projects)
  projects/<project>.md   per-project facts: stack, verified commands, conventions, review focus
  config.json  backlog.md  jobs/<id>/job.json  dashboard.html
projects/<project>/       the code; a job only ever changes files in its own project folder
```

## Install into a monorepo
```sh
cp -R .claude/agents .claude/skills /path/to/repo/.claude/
cp -R factory /path/to/repo/
```
Then, for each project, run `/factory init <project>` in Claude Code. The `repo-scout` agent inspects
`projects/<project>/`, fills in `factory/projects/<project>.md`, sets `base_branch` in
`factory/config.json` and adds `factory/worktrees/` to `.gitignore`. Review what it wrote, then run
`/factory <project> <feature>`, or add `- [ ] [<project>] <feature>` lines to `factory/backlog.md`
and run `/factory next`.

The agents are stack-agnostic. Everything project-specific (framework, design system, authorization
library, scanners) lives in the "Review focus" sections of the project file.

Branches are `factory/<project>/<job-id>`. Each project's CI lives in the repo-root `.github/workflows/`
as its own file, filtered with `paths: ['projects/<project>/**']`. Agents never edit `.github/`.

Dashboard: `cd factory && python3 -m http.server 8765`, open http://localhost:8765/dashboard.html
(filter by project in the header).
