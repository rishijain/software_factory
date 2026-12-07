# Software factory

A Claude Code loop: feature → spec → build → 4 parallel reviews → approver → ready for the engineer.

## Install into a project
```sh
cp -R .claude/agents .claude/skills /path/to/project/.claude/
cp -R factory /path/to/project/
```
Then edit `factory/repo.md` (stack, test commands, conventions), set `base_branch` in `factory/board.json`,
add `factory/worktrees/` to `.gitignore`, and run `/factory <feature>` in Claude Code.
`reviewer-ui.md` and `reviewer-code.md` have Rails / Bootstrap 5 specifics: adapt them per project.

Dashboard: `cd factory && python3 -m http.server 8765`, open http://localhost:8765/dashboard.html.
