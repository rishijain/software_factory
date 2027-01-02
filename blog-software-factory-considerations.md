# Building a software factory: things to think about

*Draft. A "software factory" here means agents that take a feature from a backlog, spec it, build it, review it and hand a human a pull request.*

## Who is in charge of the loop?

- An agent session as orchestrator is the quickest way to start. But someone has to open a session and kick off each run, and three jobs in parallel means three tabs.
- To run unattended, you need something that picks up work by itself.
- Decide who chooses the next step:
  - **A model:** less to build, but steps can be skipped or improvised.
  - **Ordinary code:** more to build, but the steps are fixed, a job can resume after a crash, and it moves to a server more easily.
- One approach: code runs the loop, and the model only does each agent's work, one session per agent.

## Where does work come from?

- Start with the simplest backlog you'll actually use, even a Markdown file.
- Leave room for a second source, such as GitHub issues.
- Does every new item start immediately, or do you mark it ready first?
- What if someone edits the backlog while jobs are running?
- Related tasks may need to run one at a time and share a branch and pull request.

## Where does it run?

- Your own machine is the easy start: the repos are already there.
- A server or GitHub Actions keeps working when your laptop is off, but changes how you handle credentials.
- On a laptop, think about sleep, reboots and starting at login.

## Security

- Unattended agents run shell commands with nobody watching. Assume a bad command or a malicious dependency will happen at some point.
- Decide what an agent must never reach: your files, SSH keys, GitHub login.
- Claude Code's Bash sandbox covers shell commands only, and Anthropic says it [isn't a security boundary](https://code.claude.com/docs/en/sandboxing). For real isolation, look at a container or VM.
- Check your tool's defaults. Colima, for example, [mounts your home folder into the VM as writable](https://github.com/abiosoft/colima/blob/main/embedded/defaults/colima.yaml).
- Hooks are not a wall either. By default, a Claude Code hook that crashes or times out [lets the call through](https://code.claude.com/docs/en/hooks).
- Watch for side doors:
  - **Git:** if an agent can write to your repo's `.git`, it can plant a hook that runs later, outside the sandbox, when you commit or push.
  - **Your own dashboard:** an agent that can reach it on localhost might approve its own work.
  - **Allowed network hosts:** anything the agent can reach is a way for data to leave.
- Keep publishing (push, pull request) outside the sandbox, so agents never need GitHub credentials.
- Tests and UI screenshots have to work inside the sandbox too, so each project needs to declare its toolchain.

## Subscription or API key?

*Based on pages read on 31 December 2026. Terms change, so check them yourself. This isn't legal advice.*

- Running `claude -p` or the Agent SDK on a subscription is technically supported and draws on your plan's limits.
- But the [Consumer Terms](https://www.anthropic.com/legal/consumer-terms) bar automated access except by API key or where Anthropic explicitly permits it. I found nothing that clearly says a home-built orchestrator is permitted.
- Anthropic does document subscription tokens for its [GitHub Actions](https://code.claude.com/docs/en/github-actions) integration, including scheduled runs. That is close to a home-built orchestrator, but not the same thing.
- An API key is the clear route, billed per token.
- If other people can trigger runs or benefit from them, use an API key.
- Some plans include monthly API credits, so check yours.
- A stray `ANTHROPIC_API_KEY` in the environment overrides your subscription login.
- Think about where the credential lives. Inside a plain container, the agent can read it.
- `--bare` mode ignores subscription login, and the docs say it [will become the default for `-p`](https://code.claude.com/docs/en/headless). Pin your version.

## How many jobs at once?

- Pick a limit and make it configurable. We chose 3 as a starting default.
- Count agents, not just jobs: 3 jobs each running 4 reviewers is 12 agents.
- Anthropic suggests about [1 GiB RAM and 1 CPU per agent](https://code.claude.com/docs/en/agent-sdk/hosting) as a starting point.
- Pro and Max plans have five-hour and weekly limits, shared with your own interactive use. I found no published cap on concurrent sessions.
- Plan for hitting a limit: stop starting new work, note the reset time, resume later.
- Consider a cap on jobs per day, so the factory doesn't eat your whole allowance.

## When things go wrong

- What happens when a step fails, hangs or crashes? How often do you retry?
- Set turn limits and timeouts.
- How many build and review rounds before a human is asked?
- A job waiting for a human shouldn't block the others.
- Check that the expected output exists, even when the agent reports success.
- When CI fails on a pull request, does the factory fix it, and how many times?
- What if CI was already failing on the main branch before the factory touched anything?

## Keeping a human in control

- How do you find out a job needs you?
- You should be able to approve, reject, request changes and stop a job.
- Decide what the factory may never do. Merging into the main branch is a good candidate.

## Before you build

- List your riskiest assumptions and test them first. A good one: can an agent run inside your sandbox, on your chosen credential, with the things it shouldn't reach actually unreachable?
- Plan how to test the orchestrator without spending model usage.
- Plan the switch from your current workflow, including jobs already in flight.

## Our decisions so far

*As of 1 January 2027. We are still planning and the factory isn't built. We have tested three things: whether a confined agent can run at all (see [We tested it](#we-tested-it)), whether a real Rails app runs inside the sandbox (see [We tested a real app](#we-tested-a-real-app)), and whether three jobs can run at once (see [We tested three jobs at once](#we-tested-three-jobs-at-once)).*

### Starting point

The factory already works inside a Claude Code session: a feature is specced, built, reviewed by four agents in parallel (security, UX, UI, code), checked by an approver and turned into a pull request. What it lacks is anything that starts a job on its own. We want a long-running program on a Mac that picks up work from a backlog and runs each job to the end. Before building it, we are agreeing a spec, one decision at a time.

### The basics we settled first

| Question | Decision | For | Against |
| - | - | - | - |
| Where does work come from? | A Markdown file first; GitHub issues later | Simple, nothing to set up | A second source has to be designed for now |
| Where does it run? | On the Mac; a server or GitHub Actions in version 2 | Repos are already there | Stops when the Mac is off or asleep |
| Who decides the next step? | Ordinary code; Claude only does each agent's work | Steps are fixed and can't be improvised | More to build |
| How many jobs at once? | 3 by default, configurable | Work doesn't queue behind one job | Uses up limits and memory faster |
| What happens to today's behaviour? | Keep shared branches for subtasks, automatic pull requests, CI rework and dashboard approvals | Nothing is lost in the move | The first version is bigger |

### What language?

We chose **Python**.

| Option | For | Against |
| - | - | - |
| Python | The dashboard, pull request, CI and track code is already Python, so it can be reused or moved over gradually | |
| TypeScript | The Agent SDK supports it too | Means rewriting that code, or running two languages |

### How do we call the agents?

The Claude Agent SDK and headless `claude -p` can both do the job. Either way, each agent gets its own session, so our code runs the reviewers in parallel, resumes the builder and reads the verdicts.

Our research first pointed to the Python SDK. Then we decided to put every agent in a sandbox, which changed the question: the orchestrator is on the Mac, the agent is behind a wall, so how does one tell the other to start, and hear back?

| Option | For | Against |
| - | - | - |
| `claude -p` run inside the sandbox from outside (`sbx exec`) | Little to build; none of our code runs inside the sandbox | We parse the output ourselves; `-p` defaults are set to change, so the version must be pinned |
| Agent SDK on the Mac | Typed results and usage-limit events | It expects to start Claude on the same machine, so it needs a wrapper to reach into the sandbox |
| Agent SDK inside the sandbox | Typed results, no wrapper | Our own program goes into every sandbox, where a hostile agent could tamper with it |

This one we weren't sure about. We chose **`claude -p`, provisionally**: a real test run has to show that it works, and if it fails we reopen the question. To keep that cheap, all the agent-calling code will sit in one place. *It later passed the test.*

The lesson: a decision made early (confinement) can overturn a recommendation researched before it. And it's fine to choose provisionally, as long as you write down what would change your mind.

### Which models?

All eight agents stay on **Sonnet**, as they are today, with the model set in each agent's file.

- **For:** moving from a session to code is enough change at once; usage stays lower if you share a subscription with your own work; upgrading one agent is a one-line edit.
- **Against:** the agents that act as gates, such as the security reviewer and approver, might do better on a stronger model. We haven't measured it.

### Subscription or API key?

The first research answer was cautious: the terms bar automated access except by API key or where Anthropic explicitly permits it, and nothing we found named a home-built orchestrator. But plenty of people run Claude Code on a subscription in GitHub Actions, so we checked that too. Anthropic's own [docs](https://code.claude.com/docs/en/github-actions) cover it: `claude setup-token` makes a one-year token, it works on Pro, Max, Ultra, Team and Enterprise, and scheduled runs are included.

That lowers the worry without removing it. No page we read says a self-written orchestrator is permitted, or forbidden.

| Option | For | Against |
| - | - | - |
| Subscription only | Already paid for; least to build | No way out if the rules or your usage change |
| API key only | Clearly permitted | Billed per token; we haven't measured what a job costs |
| Either, chosen by a setting | Switching is a settings change | Two paths to build and test |

We chose **both, with the subscription as the default**. We're on Pro, which has no monthly API credits, so an API key would be extra money.

- **The risk we accepted:** Anthropic says it can enforce its limits without notice, and the account at risk is the one we also use for our own work. We decided not to ask Anthropic first.
- **What that rests on:** only our own work, only we add to the queue, and the unmodified `claude` program. If others can trigger runs, use an API key.
- **A catch:** in GitHub Actions the token sits where Claude runs. Our agents must never be able to read it, so it has to stay outside the sandbox. We still have to test that. *We did: see [We tested it](#we-tested-it).*

### How do we confine the agents?

We started by asking what the threat is, because everything else follows from it.

**Is an agent just clumsy, or possibly hostile?** Possibly hostile. It runs unattended and reads text we didn't write: dependencies, repo files, CI logs. It must not reach our files, SSH keys, GitHub login or even the Claude credential it runs on.

**What can confine it?**

| Option | For | Against |
| - | - | - |
| Claude Code's Bash sandbox | Nothing extra to install; tests run natively | Covers shell commands only; Anthropic says it isn't a security boundary |
| Separate macOS user | Tests run natively | Network isn't restricted; the agent can read its credential |
| Plain container | Simple and portable to Linux | Shares a kernel; the credential sits inside with the agent |
| Our own VM | Its own kernel; full control | We build the network and credential protection ourselves |
| Docker Sandboxes | Its own kernel; documented to keep a subscription token outside; runs its own Docker | Needs a Docker sign-in; the key claims are untested |

We chose **Docker Sandboxes**, on condition that a real test run proves it. (It did, though not with the setup we expected.) Local use appears to be [free for individuals](https://lizard.build/blog/docker-sandboxes), though we haven't confirmed that on Docker's pricing page.

**Should reviewers and test runs be confined too, or only the builder?** Everything. They all read the repo, and tests run its code. One rule is also easier to check.

**Do agents need the web?** Yes, for research. This was the question that took longest, because "block the network" sounds like "no research". It doesn't have to be: Claude's web search runs on Anthropic's side, so it works from a closed sandbox.

| Option | For | Against |
| - | - | - |
| Web search plus approved sites | Few ways for code to leak | Agents can't open any page they like |
| Open internet, local machine and network blocked | Full research | A hijacked agent could send your code anywhere |
| A separate research agent with no code | Full research, little to leak | More to build; the builder has to ask it |

We chose **web search plus approved sites**.

**Will tests still work?** We need Postgres, Redis and SQL databases, so they run inside the sandbox and agents never touch the ones on the Mac. The price: Linux only at first, so no Xcode or other macOS-only projects. *We later narrowed the first version to Rails with Postgres: see [What does each project declare?](#what-does-each-project-declare)*

**How does code get in and out?** The agent works on its own clone, and the orchestrator fetches the result. With a shared git worktree, an agent could write into the real repo's `.git` and plant a hook that later runs on the Mac. The price: untracked files such as `.env` aren't there, so tests need made-up settings.

**How long does a sandbox live?** At first we said the builder keeps one for the whole job, and everything is destroyed when the job ends. Reviewers and the approver get a fresh one every round, so a hijacked builder can't tamper with their tools. The price is setup time and reinstalling dependencies. We later changed the builder's part of this (see below).

**Who grants access?** Each project's services and approved sites are listed in files agents can't edit. An agent proposes them and a human approves, so no agent can widen its own access.

**Can we trust what comes out?** No. The orchestrator takes only code changes, reports and screenshots, never Git settings or hooks, and refuses changes to CI config.

### What is the life of a job?

Today a job can be in spec, build, review, approval, waiting for a human, ready or rejected. Nothing says what happens when a step dies halfway. For an unattended program, that is most of the design.

**Which states?** We added three: queued (waiting for a free slot), merged and closed. "Ready" now clearly means "waiting for you to merge".

We decided against a separate "failed" state: a failed job waits for a human, with the reason attached. For: one place to look for work that needs you. Against: one state now means two things, a judgement call and a breakdown, so the buttons have to differ.

**Who writes job state?** Today the Claude session, the dashboard and a backlog script all write it. We chose one JSON file per job, written only by the orchestrator. The dashboard asks it to make changes.

- **For:** no race between writers, and no database to run.
- **Against:** the dashboard can no longer change anything by itself.

**What if a step fails?** An agent can crash, run too long, or finish without writing its report. We retry once with a fresh session, then ask a human. Time limits start at 60 minutes for the builder and 20 for other steps.

- **For:** a one-off failure sorts itself out without anyone noticing.
- **Against:** a real problem costs two runs before you hear about it.

The catch we nearly missed: a job stuck on a crash should offer **Retry** or **Reject**, not **Approve**. Approving a job whose builder crashed could publish half-finished work. Hitting a usage limit doesn't count as a failure.

**What happens after a restart?** Jobs carry on by themselves and redo only the interrupted step. If two of four reviews were done, only the other two run again. A step interrupted twice counts as failed.

- **For:** a reboot needs no attention, and finished work isn't paid for twice.
- **Against:** the orchestrator has to record progress step by step, and half-done builder work needs care.

**Does a job waiting for you block others?** No. It gives up its slot and goes ahead of new items once you answer. Otherwise three stuck jobs would stop the whole factory. Related tasks that share a branch still wait for it.

**Should a waiting job keep its sandbox?** The first proposal was to remove the sandbox when a job is ready for merge, but keep it while the job waits for a human. Then came the question: why keep it at all? There was no strong reason.

| Option | For | Against |
| - | - | - |
| Keep it while waiting | The builder remembers its session; dependencies stay installed | Takes up disk for days; two rules to build |
| Remove it whenever the job stops running | One rule; nothing piles up | A new builder starts from the files, and sets everything up again |

We chose **remove it**. Rebuilding from the branch and the job's files has to work anyway, in case a sandbox is lost. The condition: the work is saved out first, including a failed builder's half-finished changes.

The lesson: ask of each thing you keep, "what breaks if we don't?"

### When is a feature picked up?

Today, one command takes the first unchecked line of `backlog.md`. A program that runs by itself needs a clearer rule, or a half-formed idea gets built the moment you jot it down.

**How does the factory know a feature is ready?** Our first proposal was that every unchecked line starts. That was rejected: a backlog is also where you park ideas, so there has to be a deliberate hand-over.

| Option | For | Against |
| - | - | - |
| Every unchecked line in the backlog starts | No extra step | No place for ideas that aren't ready |
| Mark ready lines in the backlog (say `- [>]`) | One character; one file | A new marker to learn; you and the program edit the same file |
| A second file, `queue.md`, that you move lines into | No new syntax; your notes stay yours | You move lines between two files |

We chose **two files**. `backlog.md` is for notes, and the factory never reads or writes it. Moving a line to `queue.md` is the go-ahead. That also settled our words: the **backlog** is what you've noted, the **queue** is what you've handed over.

Every unchecked line in the queue can start, once the file has been unchanged for 30 seconds.

- **For:** a line you're still typing isn't picked up.
- **Against:** a short delay, and pausing mid-sentence for longer than that would still get through.

**When does a line become a job?** Only when a slot is free for it.

- **For:** until then it's plain text you can reword, reorder or delete.
- **Against:** a waiting feature has no job yet, only a line in a file.

**What goes first?** Jobs already started (answered questions, CI rework, requested changes, retries), then queue lines from top to bottom. A line that has to wait for a related task doesn't hold up the ones below it.

- **For:** started work finishes first, and you reprioritise by moving lines.
- **Against:** no priority labels, and a run of rework can delay new features.

**What about related tasks?** Subtasks sit under a parent and share a branch and pull request. The parent moves to the queue with the subtasks that are ready; the rest stay in the backlog and can follow later, under the same parent. Once all of them are done and merged, new work needs a new parent. If the pull request is merged while some are unfinished, they carry on into a new one.

**What if you edit the file while jobs are running?** Editing or deleting a line that has become a job changes nothing: you stop a job from the dashboard. The trap is that the factory ticks lines in the same file. Save an out-of-date editor tab and a line can come unticked. So a line matching an unfinished job is skipped and reported, not started twice.

**What about a line it can't use?** An unknown project, or a typo like `- [] [app]`, is left as it is. The dashboard says why, and the line is picked up once fixed. Today such typos are silently ignored.

**Can you pause it?** A dashboard switch stops new features only. Running jobs, rework and your answers carry on, and the pause survives a restart.

**Should there be a daily limit on jobs?** No. A job count is a poor stand-in for spend, so we'll limit usage directly instead.

The lesson: if both you and a program write to the same file, expect them to collide.

### What happens at a usage limit, and what caps spending?

**Can the factory see how much of the plan is left?** From the docs, apparently not reliably (our test later showed otherwise). The docs don't promise unattended `claude -p` runs a usage percentage or an early warning. A rule like "always leave me 30%" may be impossible. Hitting the limit is reported, with a reset time.

**What happens at the limit?** The whole factory waits and carries on by itself after the reset, even if the weekly limit means days. Unfinished work is saved and sandboxes are removed. It doesn't count as a failure.

- **For:** nothing to restart by hand, and no work marked as failed for a reason that isn't its fault.
- **Against:** every job stands still, and after a weekly limit that can be a long time.

**How many jobs at once?** A job is several Claude sessions, and three jobs can mean twelve reviewers at once on Pro. The proposal was to drop the default to 1 on a subscription. We kept **3**, and will lower it if we hit limits often.

| Option | For | Against |
| - | - | - |
| 1 job | Uses the allowance slowly while we learn what a job costs | Features queue behind each other |
| 3 jobs | More work done at once | Limits may arrive sooner |

**How do we keep room for our own work?** If Claude warns that a limit is close, no new jobs start and running ones finish.

| Option | For | Against |
| - | - | - |
| Stop on a warning | Follows real usage | The warning may never reach an unattended run |
| Fixed cap, say two new jobs per five hours | Needs no signal | A guess until we know what a job costs |

We chose the **warning**, with a real test to see whether it arrives. If it doesn't, our protections are lowering the job count and pausing the queue. *The warning does arrive with a `setup-token` sign-in.*

**Can it spend money on its own?** No. It never switches to an API key when the subscription runs out, and usage credits stay off.

- **For:** no surprise bill.
- **Against:** work stops when it could have carried on.

**And on an API key?** It refuses to run without a daily dollar limit, and waits when the limit is reached. Each agent run has its own cap too. A run that hits it goes to a human with no automatic retry, because a retry would probably spend the same again. Claude Code's cost figure is an estimate, so set a spend limit in the Claude Console as well.

The lesson: check what you can measure before you design rules around it.

### How do you control and watch it?

A program that runs by itself still needs a way to be started, stopped and heard from.

**Should it start when you log in?** The proposal was yes, so that nobody has to remember to start it. We chose a **manual start**: one command, after which it runs in the background and restarts itself if it crashes.

| Option | For | Against |
| - | - | - |
| Start at login | Queued work runs without you thinking about it | It runs, and uses your allowance, whether or not you meant it to |
| Start by hand | Nothing runs unless you asked for it | After a reboot, nothing happens until you remember |

**What if it keeps crashing?** After 3 crashes in 10 minutes it sends a notification and stays off.

- **For:** it can't loop on a broken step and use up your limit.
- **Against:** a passing problem that lasts a few minutes leaves it off until you notice.

**One program or two?** One: the orchestrator also serves the dashboard.

- **For:** one thing to run, and the dashboard's requests go straight to the program that writes job state.
- **Against:** when the orchestrator is off, so is the dashboard. The terminal needs a `status` command.

**What does `stop` do to running jobs?** It stops them at once, saves their work, and redoes the interrupted steps at the next start, without counting a failure.

| Option | For | Against |
| - | - | - |
| Stop at once | Takes effect now; same recovery as after a restart | Some model usage is paid for twice |
| Let running steps finish | Nothing is repeated | A build can take up to an hour |

**What about a sleeping Mac?** The factory keeps a plugged-in Mac awake while a job is running, and lets it sleep otherwise. If it sleeps anyway (lid closed, on battery), the interrupted step is redone on wake and isn't held against the job.

- **For:** an idle factory doesn't keep your Mac awake, and closing the lid doesn't turn good jobs into failed ones.
- **Against:** work pauses whenever the Mac does. The real fix is a server, which is version 2.

**Where do you give orders?** Only on the dashboard. The terminal has `start`, `stop` and `status`.

- **For:** one place to approve work, so less to build and keep safe.
- **Against:** you can't act on a job from the terminal.

**Which buttons does a job get?**

- **Approve** and **Request changes**, as today. Request changes now works on a job that's ready to merge too, since the command that did that is going away.
- **Stop** a running job. It then waits for you, marked "stopped by you".
- **Retry** a stopped or failed job, with an optional note such as "use the existing date library". You often stop a job because it's heading the wrong way, and a plain retry could repeat the mistake.
- **Reject** any unfinished job.

We removed **Hold**. A job waiting for you already takes no slot, so holding it changed nothing about what runs. What you lose is a visible "seen it, not now" marker.

**How do you find out it needs you?** A Mac notification when a job needs you or is ready to merge, or when the whole factory is stuck, for example because its sign-in expired.

- **For:** no outside service to set up or trust with your job details.
- **Against:** you hear nothing when you're away from the Mac. Phone alerts are for version 2.

The lesson: decide how a person stops the thing, and hears from it, as carefully as how it runs.

### Who publishes, and who watches CI?

Today two things share the job: a script opens the pull request, and the dashboard checks CI. We gave both to the orchestrator alone, working from its own clone of each project with Git hooks off.

- **For:** one owner of job state, and no Git command runs in your own working copy.
- **Against:** the existing scripts are replaced, not reused. That weakens one of our reasons for choosing Python: we expected to carry this code over, and now we carry over its behaviour.

**The one exception:** a project without GitHub gets its branch added to your repo, so all that's left is the merge.

**Should pushing wait for your approval?** This was the uncomfortable one. CI runs the agent's code as soon as it is pushed, before you have read it, so the sandbox doesn't protect whatever your CI can reach.

| Option | For | Against |
| - | - | - |
| Push only after you approve | Nothing unreviewed runs in CI | No automatic CI fixes; every job waits for you |
| Push automatically | CI results and fixes arrive without you | Agent-written code runs with your CI's access |

We chose **push automatically**, with a condition: the factory reports what each project's workflows expose to its branches (secrets, token permissions), and you approve the project once. Projects with deploy or production secrets in pull request workflows should be fixed first.

**When is a job "ready"?** Only once it is published, and you're told only after CI passes. CI gets two automatic fixes before a human is asked. Asking for changes on a ready job adds new commits, without a force-push.

The lesson: a sandbox stops at the point where you hand the code to another machine that runs it.

### How much room to leave for later?

We wanted GitHub issues and another host to be possible without building either.

- **Issues:** the code that reads the queue file is kept apart from the code that runs jobs. Later, only a label *you* added will start a job, because collaborators and issue templates can add labels too.
- **Host:** we prepare for a Linux server only, by keeping the Mac-only parts (notifications, staying awake, starting) together.
- **GitHub Actions:** still wanted eventually, but we design nothing for it now.

| Option | For | Against |
| - | - | - |
| Design for a server and GitHub Actions | Either move would be cheap | Actions has no long-running program, local state or dashboard, so it would shape most of version 1 |
| Design for a server only | Costs little now | Moving to Actions may take real rework |

We chose **server only**, with no plugin system or unused settings.

### We tested it

Everything about confinement came from documentation. Before writing the spec we ran a real agent in Docker Sandboxes, on a Mac, against a throwaway repo with a fake secret in it. This is one test of one version (`sbx` 0.57.0), so check it yourself.

**The first sign-in we tried was a serious hole.** We used the documented route for a subscription: the built-in Claude sandbox and `/login`. The real token did stay outside; the files inside held only placeholders. But the sandbox's proxy added the real token to **any** request sent to Anthropic. From inside, read-only requests returned the account profile, connectors, cloud triggers, uploaded files and the list of Claude Code sessions, including ones on our own Mac. We didn't try writing to a session.

"The agent can't read the credential" and "the agent can't use the credential" are different promises.

**The fix:** a `claude setup-token` token, which can run the model and was refused on every account request we tried.

| Sign-in | For | Against |
| - | - | - |
| `/login` | The documented, easy path | A sandbox gets the use of your whole account |
| `setup-token` | Model use only | Needs a custom secret and a plain sandbox; the built-in Claude one said "Not logged in" |

Code inside can still use your model allowance. It just can't do anything else with your account.

A mistake worth repeating: when storing the token as a custom secret, the "placeholder" is the value the sandbox gets to see. Put the real token there by accident and you have handed it straight to the agent. We did, and caught it before creating a sandbox.

**What passed:**

- Claude runs unattended, returns a machine-readable verdict and resumes a session.
- Your files and SSH keys aren't there, and unlisted sites and the local network are blocked.
- Web search works from the closed sandbox.
- Postgres, Redis and a browser screenshot work inside.
- Finished commits and unfinished changes can be got out, and a new sandbox can carry on from them.
- The usage warning we doubted does arrive, with how much is used and when it resets.

**What surprised us:**

- Killing the command that started an agent leaves the agent running. You have to stop the sandbox.
- A clone-mode sandbox can still read the source repo, untracked `.env` included. Clone from a copy that has no secrets.
- Screenshots needed a browser download from a very broad Google storage host. It is better to build the browser into the sandbox image.

**Not tested:** the API key path, and what happens when a usage limit actually stops a run.

The lesson: test your security claims from the inside, by trying to do the thing that shouldn't be possible.

### What does each project declare?

A closed sandbox starts with no gems, no database and no way to download them. Each project has to say what it needs, and someone has to agree to it.

**Which projects first?** **Rails**. The base image holds Ruby tooling, Postgres, Node, Chromium and a pinned Claude Code. Redis, SQLite and MySQL wait until a project needs them.

- **For:** one stack to get right, instead of a general answer for every language.
- **Against:** an app that needs Redis or MySQL has to wait.

Chromium stays because of screenshots. Without it the builder can't show what a UI change looks like, and browser tests can't run.

**How is the environment built?** Each sandbox needs the right Ruby and all the gems, and reviewers get a fresh sandbox every round. So it is set up once per project and saved as a **template** that new sandboxes start from.

| Option | For | Against |
| - | - | - |
| Install everything in each new sandbox | Always current; nothing to maintain | Slow, on every job and every review round |
| One image with every project's toolchain | One thing to build | Grows with each project |
| A shared base plus a saved template per project | Sandboxes start ready | Templates take disk space and have to be rebuilt when lockfiles change |

We chose **base plus template**. A job installs only what's missing, such as a gem the builder has just added.

**What is allowed while a template is built?** `bundle install` downloads other people's code, and some gems run it as they install. It also needs more internet access than a job does, for example to download Ruby. So building a template and running a job are kept apart:

| | Building the template | Running a job |
| - | - | - |
| AI agent inside | No | Yes |
| Claude token usable | No | Yes |
| Internet access | Wider | Narrow |
| Which `Gemfile` | The one on `main` | The job's own branch |

- **For:** an agent never gets the wider access, and a suspicious gem added on a job's branch is never installed with it.
- **Against:** two sets of allowed hosts to maintain, and third-party code still runs during the build, with more of the internet in reach.

**Where is it written down?** The project notes agents read are prose. What the orchestrator enforces (setup commands, services, allowed hosts, made-up settings) goes in a separate `.toml` file per project, which agents can't edit.

- **For:** code never has to work out a security setting from a paragraph.
- **Against:** two files per project that can drift apart.

**What is open by default?** Only Claude, which includes web search. Every package registry and site is listed per project. An agent proposes the list from the project's files, so the cost is one approval.

**What about real secrets?** None go inside. Tests that need a real key, such as a payment provider's test key, are skipped and reported as not run.

- **For:** there is nothing for a hostile agent to steal.
- **Against:** those paths are only tested in CI, after the code is pushed.

**Who inspects a new project?** An agent we call the repo scout reads the repo and runs its tests to work out the commands. Today it does that directly on the Mac, which broke our own rule that every agent runs in a sandbox. It moves inside, and works in two passes: read and propose, then verify once you've approved.

**How do you approve, and what if things change?** On the dashboard, you approve the `.toml` file and what the project's CI exposes to the factory's branches. The orchestrator stores exactly what you approved.

- If the `.toml` file changes, new jobs wait for a fresh approval. Running jobs keep the old version.
- If the CI workflows change, jobs carry on but stop before pushing and ask you.

**For:** a changed file can't quietly widen access. **Against:** even a harmless edit needs another click.

**What if a template won't build?** Say you have two apps, `shop` and `blog`, and one of `shop`'s gems won't install. `blog` carries on. `shop`'s features stay in the queue, you get a notification, and they start once it's fixed. The alternative was to start them anyway and retry each failure by hand.

When we decided this, none of it had been tried. Our first sandbox test covered Postgres and a screenshot, not Ruby, gems or saved templates, so we tested a real Rails app next.

The lesson: apply your rules to your own setup steps too. The agent that prepares the sandbox is also an agent.

### We tested a real app

We built a base image and a template for one of our own apps (Rails 8.1, Ruby 3.4, Postgres) on Apple silicon. This is one app and one version of each tool.

**It works.** The tests, the linter, a headless browser test and a screenshot all ran with only Claude reachable. The saved template kept Ruby, the gems and the database setup, and brought no credential or wider network rule with it.

| | Time to build | Disk |
| - | - | - |
| Base image | 102 seconds | 4.8 GB |
| Project template | 113 seconds | 0.6 GB more |
| A job's sandbox | 6 seconds | about 0.2 GB |

**What needed fixing:**

- Ubuntu's Chromium package didn't work in the sandbox. We use Google's Chrome for Testing build instead.
- We had to pin Chrome to version 157. With 158 and 159, every system test failed during cleanup. The sandbox wasn't the cause.
- The Ruby browser-testing gem ships no driver manager for arm64 Linux, so the base image holds a stand-in.
- A template saves disk, not running programs, so Postgres has to be started in every new sandbox.
- One of the app's scripts checks RubyGems for a newer scanner version, so a Rails job needs RubyGems allowed, not only Claude.

**A trap for anything automated:** the command CI uses to run the tests printed `bin/rails aborted!` and still exited successfully. Neither the text nor the exit code tells the whole story by itself.

**Not tested:** a Claude call from this template, rebuilding it after a lockfile change, and three sandboxes at once. *The first and last were tested later: see [We tested three jobs at once](#we-tested-three-jobs-at-once).*

The lesson: a test with a throwaway repo proves the idea; a real app finds the version problems.

### What if CI is already failing before the factory starts?

The test turned up something we hadn't designed for: a CI job in that app was already failing on `main`. We had agreed that the factory gets two automatic attempts to fix a failing pull request. Every job would have spent them on a problem it didn't cause, perhaps upgrading unrelated gems along the way, and then asked for help.

**How does it know what was already broken?**

| Option | For | Against |
| - | - | - |
| Read GitHub's CI results for the commit the job started from | Costs no model usage; same environment as the pull request's checks | Only works where there is GitHub CI |
| Run the checks itself in a sandbox | Works without CI | Extra time on every job, and a different environment from CI |

We chose **GitHub's results**. If they are still running, the factory waits.

**What must a job fix?** Only checks that pass on the starting commit and fail on the pull request. A check with no earlier result, such as one that only runs on pull requests, counts as the job's to fix.

- **For:** a job stays on its feature.
- **Against:** checks are compared by name, so a new problem inside an already failing check goes unnoticed. Ours was one job with two security scans: the first failed, so the second never ran.

**Is the job still "ready"?** Yes, with the failing checks named. The alternative, asking a human every time, would stop every job in the project until `main` was fixed.

**What about failures that are nobody's fault?** A check can pass on `main` and fail on the pull request because a security advisory was published in between, or a test is flaky. The fixing agent may say "my change didn't cause this" and stop. A human gets the explanation, and no unrelated code is changed.

**Do the other agents need to know?** Yes. The builder and reviewers get the list of already failing checks, so a reviewer doesn't send work back over one.

**Should the factory get `main` fixed?** This is where we changed our minds twice.

| Option | For | Against |
| - | - | - |
| Only tell the human | Nothing new to build beyond a notification and a dashboard mark | The fix is easy to put off |
| Add a fix task to the backlog | A ready-made task to move to the queue | Breaks the rule that the factory never writes to your files |
| Open a GitHub issue | No shared file to collide over | More to design: repeats, closing, linking it to the fix |
| Queue the fix itself | `main` gets fixed with no effort | The factory would be giving itself work |

Queuing it ourselves was ruled out, because only a human queues work. We first asked for a backlog task, then thought an issue might be easier, and then dropped both. We chose to **only tell the human**: one notification and a mark on the dashboard, while jobs carry on. Suggesting a fix automatically is noted for version 2.

One thing to know: if you queue the fix yourself and the check still fails, the factory won't rework it automatically. You see the warning and ask for changes.

The lesson: check what "broken" looked like before the agent arrived, and it is fine to leave a nice feature for later.

### How do agents get their files?

Today every agent reads and writes the job's folder directly. From inside a sandbox, that folder doesn't exist.

We chose to have the orchestrator **copy each step's inputs in and its report out**. Verdicts such as `PASS` or `APPROVE` come back as structured data, not as the first line of a file. The prompts stay in their agent files, edited to match.

- **For:** an agent sees only what its step needs, and can't touch job state.
- **Against:** the orchestrator has to know every step's inputs and outputs, and all the agent files need editing.

### Which rules should code enforce?

"Never touch CI config" was only a sentence in a prompt. Once you assume an agent may be hostile, a sentence isn't a control. And there is a quieter route: a builder could edit `CLAUDE.md` or `.claude/` to steer its own reviewers.

| Rule | For | Against |
| - | - | - |
| A change to CI config is never pushed, and can't be approved | No button press can send agent-written workflows to CI | A feature that needs a CI change needs you to make it |
| Reviewers and the approver follow the instructions on `main`; changing them needs your approval | The builder can't rewrite its reviewers' instructions | An honest docs update also stops for you |

We chose **to enforce both in code**.

The lesson: go through your prompts, find every "never", and ask what happens if the agent ignores it.

### How do we switch over?

The first idea was to keep the old commands until the new system had taken one real job to a merged pull request, then remove them all. We chose something simpler: **build on a new branch** and remove the old code there.

- **For:** `main` keeps a working factory, and the new branch isn't cluttered with code it doesn't need.
- **Against:** a fix made to the old factory in the meantime has to be carried across or dropped.

There turned out to be no jobs in flight, so there was nothing to move. Of the old commands, only the one that sets up a project stays.

A catch: files Git doesn't track don't belong to any branch. A new branch doesn't separate them, and deleting them can't be undone. We left our old experiments where they are and put the new code in its own folder.

### How do we test it without spending model usage?

| Level | What it uses | For | Against |
| - | - | - | - |
| Everyday tests | A fake agent, sandbox and GitHub | Free and repeatable; covers failures, restarts and limit waits | Only as true as the fakes |
| On request | Real sandboxes, no Claude calls | Catches sandbox problems | Slower, and needs the Mac setup |
| Before merging | One real job on a throwaway repo, run by hand | Shows the whole thing working | Uses the allowance, and one run proves little |

We chose **all three**.

### What do we leave untested?

We won't test the API key path any time soon, and decided not to hold the first version up for it. It stays in the plan as an option, and nobody should read that as "it works".

We also can't trigger a real usage limit on demand, so we haven't seen what one looks like when it ends a run.

### We tested three jobs at once

The default of 3 jobs rested on something we had never tried. We started three sandboxes together from the Rails template, on a Mac with 10 CPUs and 24 GB, with only Claude reachable. In each, Claude ran the tests and the linter and returned the numbers.

- **It worked:** 25 tests and no failures in each, with each job done in 27 seconds.
- **Usage:** the five-hour window went from 7% to 8%.

**Two defaults we had to change:**

- Each sandbox may take **half the machine's memory** unless told otherwise. That is 12 GB each here, more than the Mac has across three. We set 6 GB.
- The sandbox tool **links its shared skills folder into every sandbox** unless you turn it off.

This was a light load. It doesn't show that three long builds fit in memory, or that three real jobs stay within a Pro plan.

The lesson: check your tool's defaults, and be exact about what a test did not show.

### Still open

No design questions are open. What remains is to write the decisions up as a spec and agree it. These still have to be built or checked along the way:

- Pin the Claude Code version in the sandbox.
- Rebuild a template when a lockfile changes.
- See what a real usage limit looks like.
- Measure memory and usage with three real jobs.
