# Write and agree the spec

Label: wayfinder:grilling
Status: resolved
Assignee: rishijain
Blocked by: 07, 08, 09, 10, 11, 12, 15, 16, 17, 18

## Question

Assemble the decisions into a spec, graduate or rule out whatever is still unspecified, and agree it with the engineer.

## Answer

Agreed with the engineer on 2027-01-01: [the spec](../spec.md) is ready to build. What is still untested is listed in its section 13. Nothing was left to graduate or rule out.

## Comments

Grilling so far (2027-01-01):

- **Switching over:** the orchestrator is built on a new branch, and older code it doesn't need is removed there.
- **API key:** it will not be tested any time soon. The engineer says to treat it as done: the spec does not hold completion on it, and records it as untested.
- **Agent files:** the orchestrator copies each step's inputs into the sandbox and its report out. Verdicts come back as structured data. Prompts stay in `.claude/agents/`, edited for this.
- **Enforced by code:** a change to CI config is never pushed and the job can't be approved. Reviewers and the approver follow the base branch's `CLAUDE.md` and `.claude/`; a change to those needs the engineer's approval.
- **Where the code goes:** `factory/orchestrator/`. The old untracked `orchestrator/` and `docs/` stay where they are.
- **Old code:** on the new branch only `/factory init` remains of the old commands; `main` keeps the working factory until the branch is merged.
- **Testing:** fake agent, sandbox and GitHub tests of the whole job life; real-sandbox tests without Claude calls, run on request; one real job on a throwaway repo before merging.
- **Before agreeing:** run [three sandboxes at once](18-prove-three-at-once.md).

The test is done and passed. Every question raised in grilling is answered; what remains is to write the spec from the closed tickets and these comments, and agree it.

Draft written: [spec.md](../spec.md). Waiting on the engineer for the sandboxes in a review round, where the token is stored, and agreement to the whole draft.

Answered (2027-01-01): the four reviewers share one fresh sandbox per round; the token stays a global `sbx` secret, since the engineer uses `sbx` only for the factory (this replaces the per-sandbox advice in [the template test](16-prove-rails-template.md)). Still to do: the engineer agrees the whole draft.
