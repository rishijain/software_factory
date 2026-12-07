# Software factory

A Claude Code loop: feature → spec → build → 4 parallel reviews → approver → ready for the engineer.

## Install into a project
```sh
cp -R .claude/agents .claude/skills /path/to/project/.claude/
cp -R factory /path/to/project/
```
Then run `/factory init` in Claude Code. The `repo-scout` agent inspects the repo, fills in
`factory/repo.md` (stack, verified test/lint commands, conventions, review focus), sets `base_branch`
in `factory/board.json` and adds `factory/worktrees/` to `.gitignore`. Review what it wrote, then run
`/factory <feature>`.
The agents are stack-agnostic. Everything project-specific (framework, design system, authorization
library, scanners) lives in the "Review focus" sections of `factory/repo.md`.

Dashboard: `cd factory && python3 -m http.server 8765`, open http://localhost:8765/dashboard.html.
