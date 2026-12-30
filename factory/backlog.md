# Backlog

Queue of features for `/factory next`. It takes the first unchecked line, marks it `- [x] … → <job-id>` and runs it through the loop.

Add one feature per line, starting at the left margin, in the form `- [ ] [<project>] <feature>`,
using a project name registered in `factory/projects.json`. It gets its own branch and pull request.

For related work, indent subtasks under a parent. They share one branch and worktree, run one at a
time with a commit each, and share one pull request, opened after the first. `→ track <name>` is added for
you. Subtasks don't take a `[<project>]`, and there is only one level:

    - [ ] [<project>] <parent title>
      - [ ] <subtask>
      - [ ] <subtask>
