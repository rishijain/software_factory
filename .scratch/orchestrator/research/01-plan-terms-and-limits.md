# Can unattended runs use the Claude subscription

Research for [ticket 01](../issues/01-plan-terms-and-limits.md). All pages were fetched live on 2026-12-31. This is a reading of published text, not legal advice. In quotations, links have been removed and nothing else changed unless marked with "...".

## Short answer

| Question | Answer |
| - | - |
| May a program on the engineer's Mac run agents on the subscription? | The mechanism is documented and supported for `claude -p` and the Agent SDK. Whether the terms cover a self-written orchestrator running several agents around the clock is **not stated anywhere**. |
| Unambiguous route | An API key from the Claude Console (Commercial Terms). |
| Several at once? | I found no published cap on concurrent sessions for subscriptions. All sessions draw on the same usage windows. |
| Credential | `/login` credential in the macOS Keychain, or a one-year `CLAUDE_CODE_OAUTH_TOKEN` from `claude setup-token`. |
| How limits appear | Error text, `rate_limit_event` / `RateLimitEvent`, `api_retry` events, HTTP 429 status on the result. |

## 1. What the terms say

### Consumer Terms (Free, Pro, Max, Ultra)

[Consumer Terms of Service](https://www.anthropic.com/legal/consumer-terms), effective October 8, 2025. Under "Use of our Services", you may not:

> Except when you are accessing our Services via an Anthropic API Key or where we otherwise explicitly permit it, to access the Services through automated or non-human means, whether through a bot, script, or otherwise.

> You may not share your Account login information, Anthropic API key, or Account credentials with anyone else. You also may not make your Account available to anyone else.

So automation on a subscription is allowed only where Anthropic "explicitly" permits it.

### Claude Code "Legal and compliance"

[code.claude.com/docs/en/legal-and-compliance](https://code.claude.com/docs/en/legal-and-compliance):

> Advertised usage limits for Pro, Max, and Ultra plans assume ordinary, individual usage of Claude Code and the Agent SDK.

> **OAuth authentication** is intended exclusively for purchasers of Claude Free, Pro, Max, Ultra, Team, and Enterprise subscription plans and is designed to support ordinary use of Claude Code and other native Anthropic applications.

> **Developers** building products or services that interact with Claude's capabilities, including those using the Agent SDK, should use API key authentication through Claude Console or a supported cloud provider. Anthropic does not permit third-party developers to offer Claude.ai login into their own applications, or to route requests through Free, Pro, Max, or Ultra plan credentials on behalf of their users.

> Nor does it prevent an end user from signing in to the unmodified Claude Code binary with their own Claude subscription, including where a platform hosts Claude Code ...

> Anthropic reserves the right to take measures to enforce these restrictions and may do so without prior notice.

The same page says running Claude Code "in your products or services" requires the Commercial Terms, that the binary must not be modified, and that each end user must authenticate with their own credential.

### Help Center

[Log in to your Claude account](https://support.claude.com/en/articles/13189465-logging-in-to-your-claude-account):

> the usage included in these plans is designed to support ordinary use of native Anthropic applications, including the Claude web, desktop, and mobile applications and Claude Code.

> The preferred way to access Anthropic services using third-party software, tools, or services (“third-party tools”), including open-source projects, is through API key authentication ... Anthropic may at its discretion allow paid subscribers who have enabled usage credits to use certain third-party tools to access Anthropic services included in paid subscription plans, but reserves the right to draw use of such third-party tools from usage credits rather than subscription limits.

> If you’re building a product, application, or tool for others, use API key authentication ...

[Use the Claude Agent SDK with your Claude plan](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan):

> **Update October 7, 2026:** ... when you’re signed in with your Claude plan, the Claude Agent SDK and `claude -p` still draw from your subscription limits.

> **Update June 15, 2026:** We’ve paused the previously-announced changes to Claude Agent SDK usage. For now, nothing has changed: Claude Agent SDK, `claude -p`, and third-party app usage still draw from your subscription limits.

Note "For now" and "paused": Anthropic announced a change to this billing once and could bring one back. Many secondary articles still describe the paused June 2026 change as live.

### Usage Policy

[Usage Policy](https://www.anthropic.com/legal/aup), effective December 8, 2026:

> Agentic use cases must comply with the Usage Policy. Users are responsible for ensuring that agents they build or deploy, including actions those agents take through tools, browsers, or connected systems, comply with this Usage Policy.

It also prohibits:

> Resell, proxy, or otherwise provide access to Claude through unauthorized means, including services that route requests through consumer subscriptions or misrepresent the product or client being used

> Intentionally bypass or interfere with capabilities, restrictions, or guardrails established within our products ...

I found no rule in it against agents running unattended or in parallel.

### Team and Enterprise

These plans fall under the [Commercial Terms](https://www.anthropic.com/legal/commercial-terms) (effective June 17, 2025), according to the [legal page](https://code.claude.com/docs/en/legal-and-compliance). I found no automated-access clause in them like the consumer one. The OAuth "ordinary use" wording above still names Team and Enterprise. An organization's admin may impose further restrictions.

## 2. Where automation is explicitly supported

These are the best candidates for the "explicitly permit" exception. None of them says it is one.

- [`claude setup-token`](https://code.claude.com/docs/en/authentication#generate-a-long-lived-token): "For CI pipelines, scripts, or other environments where interactive browser login isn't available, generate a one-year OAuth token". It "authenticates with your Claude subscription".
- [`claude -p`](https://code.claude.com/docs/en/headless) is documented for scripted use, and the Help Center says it draws on subscription limits.
- [Claude Code GitHub Actions](https://code.claude.com/docs/en/github-actions) accepts a subscription token.
- [Agent view](https://code.claude.com/docs/en/agent-view#limitations) supports many background sessions on your machine: "running ten agents in parallel uses quota roughly ten times as fast as running one."
- [Cloud scheduled tasks](https://code.claude.com/docs/en/routines#usage-and-limits) run unattended on subscription usage.

## 3. What is unclear

1. **Is a personal orchestrator "ordinary, individual usage"?** The term is not defined. No number of agents, hours per day, or runs per week is given.
2. **Agent SDK with your own subscription.** The legal page says developers using the Agent SDK "should use API key authentication", while the Help Center says SDK use on a plan login draws from plan limits, and the legal page's limits sentence mentions "ordinary, individual usage of Claude Code and the Agent SDK". The [SDK overview](https://code.claude.com/docs/en/agent-sdk/overview) forbids something narrower: "Unless previously approved, Anthropic does not allow third party developers to offer claude.ai login or rate limits for their products". My reading: that targets products for other people, not an engineer's own tool. Anthropic does not say so.
3. **Is a self-written orchestrator a "third-party tool"?** The Help Center does not define it. One that launches the unmodified `claude` binary and does not handle tokens is the closest fit to what the legal page allows. An open-source orchestrator that others run is closer to the restricted case.
4. **Enforcement.** Anthropic reserves the right to act without notice. The consumer terms also allow it to suspend access for a breach, with no refund.

To settle 1 to 3, ask Anthropic. The legal page points to [contact sales](https://www.anthropic.com/contact-sales) "For questions about permitted authentication methods for your use case".

## 4. Which credential the program uses

[Precedence](https://code.claude.com/docs/en/authentication#authentication-precedence) (abridged): cloud provider variables, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_API_KEY`, `apiKeyHelper`, `CLAUDE_CODE_OAUTH_TOKEN`, profile credentials, then the `/login` subscription credential.

Practical points for a long-running Mac program:

- A stray `ANTHROPIC_API_KEY` wins over the subscription and, with `-p`, "the key is always used when present". The program should set or unset it deliberately in the child environment.
- The `/login` credential is in the Keychain and [expires](https://code.claude.com/docs/en/authentication#renew-an-expiring-login). Using Claude Code does not extend it, and background sessions stop progressing after expiry. `claude auth status --text` shows the end date.
- `CLAUDE_CODE_OAUTH_TOKEN` lasts one year and takes precedence over the Keychain. It cannot use Remote Control or claude.ai connectors.
- [`--bare`](https://code.claude.com/docs/en/headless#start-faster-with-bare-mode) does not use the subscription login or the OAuth token. The docs say it "will become the default for `-p` in a future release". This is a real risk for a subscription-based design: pin the CLI version or watch the changelog.
- A `claude -p` started from inside an agent's Bash command or hook [does not inherit](https://code.claude.com/docs/en/env-vars) `CLAUDE_CODE_OAUTH_TOKEN`.

## 5. How usage limits work and how the program sees them

### The limits

[Use Claude Code with your Pro, Max, or Ultra plan](https://support.claude.com/en/articles/11145838-using-claude-code-with-your-pro-or-max-plan):

> Pro and Max plans have a five-hour session limit and a weekly limit. Ultra plans have a weekly limit, and verified Ultra accounts don't have a five-hour session limit.

> Max and Ultra plans also have a separate weekly limit for Fable. These limits are shared across Claude and Claude Code

The engineer's own interactive work therefore competes with the factory. Anthropic [may also apply other limits](https://support.claude.com/en/articles/11049741-what-is-the-max-plan) "at our discretion". I found no published token or message figures for the windows, so capacity has to be measured.

[Usage credits](https://support.claude.com/en/articles/12429409-manage-usage-credits-for-paid-claude-plans), if turned on, keep work going at pay-as-you-go prices after a window is used up. For an unattended factory, leave them off or set a spend limit.

### Signals available to the program

| Signal | Detail | Source |
| - | - | - |
| Message text | `You've hit your session limit · resets 3:45pm` (also weekly, Opus, Sonnet) | [Error reference](https://code.claude.com/docs/en/errors#youve-hit-your-session-limit) |
| Python SDK `RateLimitEvent` | `status` (`allowed`, `allowed_warning`, `rejected`), `resets_at`, `rate_limit_type` (`five_hour`, `seven_day`, ...), `utilization` | [Python reference](https://code.claude.com/docs/en/agent-sdk/python#ratelimitevent) |
| TypeScript `rate_limit_event` | `status`, `resetsAt`, `utilization`; `errorCode: "credits_required"` | [TypeScript reference](https://code.claude.com/docs/en/agent-sdk/typescript#sdkratelimitevent) |
| Result message | `is_error`, `api_error_status`; assistant error `rate_limit` | [TypeScript reference](https://code.claude.com/docs/en/agent-sdk/typescript) |
| `stream-json` `system/api_retry` | `error` category; `usage_limit.resets_at` only while waiting with the watchdog set | [Headless](https://code.claude.com/docs/en/headless#handle-api-retries) |
| Exit code | Non-zero when the run fails; no code specific to limits is documented | [Headless](https://code.claude.com/docs/en/headless) |
| Usage report | `/usage` result carries `rate_limits` rows (experimental). `null` if the token lacks `user:profile` scope | [TypeScript reference](https://code.claude.com/docs/en/agent-sdk/typescript#sdkusagereport) |

Not verified: whether a `setup-token` token has the `user:profile` scope that the usage report needs. Test it.

### Waiting for a reset

- [`CLAUDE_CODE_RETRY_WATCHDOG=1`](https://code.claude.com/docs/en/errors#tune-retry-behavior) is for unattended sessions. It keeps retrying 429 and 529 errors, and waits for plan limit resets. `CLAUDE_CODE_RETRY_WATCHDOG_MAX_USAGE_LIMIT_WAIT_MS` (v2.1.301 or later) caps the wait. It stops on spend limits and exhausted credits.
- The automatic "continue after reset" offered to interactive sessions should not be relied on. [Workflow runs do not pause](https://code.claude.com/docs/en/workflows#when-a-run-hits-your-usage-limit) at a limit under `claude -p`, the Agent SDK, or background sessions; the affected agents fail.
- A design that records `resets_at`, stops starting new agents, and resumes sessions later does not depend on any of this.

### A different error that looks similar

`Server is temporarily limiting requests (not your usage limit)` is a [server throttle](https://code.claude.com/docs/en/errors#server-is-temporarily-limiting-requests), and a 529 [does not count against quota](https://code.claude.com/docs/en/errors#api-error-repeated-529-overloaded-errors). For 429 errors the docs advise reducing concurrency.

## 6. What changes with an API key

- **Terms.** The [Commercial Terms](https://www.anthropic.com/legal/commercial-terms) apply, and the consumer automation clause excepts API key access.
- **Billing.** Per token at API rates.
- **Limits.** [Per organization](https://platform.claude.com/docs/en/api/rate-limits): requests, input tokens, and output tokens per minute per model, plus a monthly spend cap ($500 Start, $1,000 Build, $200,000 Scale). Organizations may start in a lower Evaluation tier. 429 responses usually carry `retry-after`; the monthly tier cap's 429 does not.
- **Monthly API credits.** [Max ($100), Ultra ($200), and Team plans](https://support.claude.com/en/articles/17154008-monthly-api-credits-for-max-ultra-and-team-plans) include credits, claimed by linking a Console organization. Pro does not. They cover "`claude -p` and the Claude Agent SDK when you run them yourself with an API key from your linked Claude Console organization". They do not roll over, and when they run out requests stop unless credits are bought. Runs started by the GitHub Action, IDE extension, or desktop app are not covered. This gives a Max or Ultra user a clean-terms budget for part of the factory at no extra cost.

## 7. What changes for V2 (server or GitHub Actions)

### Own server

- If it serves only the engineer: the same uncertainty as on the Mac, with a `setup-token` credential. Protect the token like a password.
- If it runs work for other people, or is offered to them: use API keys. One person's subscription may not be shared, and developers may not route requests through plan credentials for users or "collect, store, or intermediate Claude.ai credentials or session tokens" ([legal page](https://code.claude.com/docs/en/legal-and-compliance)).
- [Hosting guide](https://code.claude.com/docs/en/agent-sdk/hosting): one subprocess per session; "1 GiB RAM, 5 GiB disk, and 1 CPU per agent is a reasonable starting point". It assumes API key authentication.

### GitHub Actions

- [Both credentials are supported](https://code.claude.com/docs/en/github-actions): `ANTHROPIC_API_KEY`, or `CLAUDE_CODE_OAUTH_TOKEN` "available on Pro, Max, Ultra, Team, and Enterprise plans".
- For shared repositories the docs advise: "Avoid an OAuth token, which is tied to the subscription of the person who ran `claude setup-token`."
- By default, issue and pull request events require a triggering user with write access, and bot actors are rejected. This matters when the backlog comes from GitHub issues: a program that triggers on another bot's issues must list it in `allowed_bots`.
- Actions minutes are a separate GitHub cost (GitHub's terms and concurrency limits were not researched).

### Hosted alternatives

[Cloud scheduled tasks](https://code.claude.com/docs/en/routines) (research preview) run on subscription usage with per-hour run limits. [Managed Agents](https://platform.claude.com/docs/en/managed-agents/overview) is the API-billed hosted option (not researched in depth).

## Suggested decision

My recommendation, not something the sources state:

1. Make the credential a configuration setting from the start, so subscription and API key are interchangeable.
2. For V1, run the unmodified `claude` binary (directly or through the Agent SDK) on the engineer's own login, for their own work only, with a low default concurrency, and pause on limit signals. Accept the uncertainty in section 3 knowingly, or ask Anthropic first.
3. Require an API key for V2 whenever anyone besides the engineer can trigger or benefit from runs.
