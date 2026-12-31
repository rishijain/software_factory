# How agents are confined

Label: wayfinder:grilling
Status: resolved
Blocked by: 01, 02

## Question

Which confinement does the first version use, and what exactly may an agent reach (network, files, test services)?

## Answer

Agreed with the engineer. Nothing here has been tried yet.

- **Threat:** an agent may be actively hostile. It can't reach the engineer's files, SSH keys, GitHub login, or the Claude credential it runs on.
- **Inside:** every agent, test run and screenshot; Linux only at first. Postgres, Redis and SQL databases run inside too.
- **Tool:** Docker Sandboxes (`sbx`), provided [the confined-run test](12-prove-confined-run.md) passes; otherwise revisit.
- **Network:** only Claude (including web search), package registries and approved sites. The Mac, the dashboard and the home network are unreachable.
- **Code:** agents work on a clone inside the sandbox; the orchestrator fetches the result out.
- **Lifetime:** the builder keeps one sandbox while the job is running. Reviewers and the approver get a fresh one each round. All are destroyed when the job stops running (amended, see Comments).
- **Access:** each project's services and approved sites are listed in factory files agents can't edit. The repo scout proposes them, the engineer approves.
- **Output:** everything leaving a sandbox is untrusted. The orchestrator takes only code changes and the agents' reports and screenshots, never Git settings or hooks, and refuses changes to `.github/`.

## Comments

From the research, to settle here: agents must not be able to reach the dashboard on localhost (they could approve their own job); git worktrees make agents write into the main repo's `.git`, where `open_pr.py` later runs git on the host; and Colima mounts the home folder writable by default.

Amended by [The life of a job](06-job-lifecycle.md): under "Lifetime", the builder no longer keeps one sandbox for the whole job. Sandboxes are removed whenever a job stops running, and a new one is made if it resumes.

Amended by [Prove a confined agent runs](12-prove-confined-run.md): `sbx` passed. Sandboxes use the `shell` agent with the Claude Code image and a `setup-token` token, never `/login`, which gave a sandbox the use of the whole account.
