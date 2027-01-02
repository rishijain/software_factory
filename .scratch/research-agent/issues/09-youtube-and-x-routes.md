# Which routes to YouTube and X may the agent use

Label: wayfinder:grilling
Status: open
Blocked by: 

## Question

Both sites' terms forbid automated access, and X threads depend on a third party that learns every post asked for. Does the research agent use these routes, or only official ones plus text the engineer pastes? See [the findings](../research/01-reading-youtube-and-x.md).

## Comments

2027-01-02, not yet decided:

- The engineer suggests Grok's API for X: its X Search tool has `x_thread_fetch`, "one post with its parent posts and replies" ([docs](https://docs.x.ai/developers/tools/x-search)). $5 per 1,000 posts fetched plus model tokens; needs an xAI API key, not an X login.
- It can't be called directly: the model chooses. Ask for the post, then check in code that `x_thread_fetch` was used.
- Not documented: whether a post's link works, whether every reply comes back, how old a thread can be, whether the exact post text is returned.
- Trial before relying on it: fetch a thread the engineer knows and compare.
- The key should stay outside the sandbox, for example by having the orchestrator make the call.
- Using it would change "free and public sources only" on the map.
- Also raised: the engineer is willing to provide X credentials (a login session risks the account; the official API is paid).

First trial, 2027-01-02 ([script](../assets/09/try_grok_thread.py)), on a post a few hours old:

- A post's link works: `x_thread_fetch` was called with its ID.
- It returned 4 posts: the main one and 3 of 142 replies.
- The fetched result is encrypted in the response, so only Grok's retelling is available. Text not yet compared with X.
- Cost $0.05 (4 posts, about 11,000 tokens).
- Not yet tried: getting all replies by search, an author's multi-post thread, an old post.

Second trial, same post, with `--all-replies`:

- 154 posts from 119 authors: the 4 from the thread fetch and 150 from 26 keyword searches. More than the 142 replies reported earlier, on a post still getting replies. Grok says some may still be missing.
- Cost $1.95: 202 posts fetched (more than were listed) and about 533,000 tokens.
- One run that finds many replies, not proof that it finds all of them. Exact text still not compared with X.
