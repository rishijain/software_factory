# Reading YouTube and X without a login

Date: 2027-01-02. Ticket: `../issues/01-reading-youtube-and-x.md`.

Labels: **[tried]** I ran it on 2027-01-02. **[doc]** a source says so; I did not run it. **[inferred]** my reasoning from those.

## Short answer

| What | Route that worked | Reliability | Terms |
| --- | --- | --- | --- |
| YouTube channel video list | `yt-dlp --flat-playlist` | Good. Dates and views are approximate | Forbidden (automated access) |
| Exact date, views, description | `yt-dlp` per video, or the watch page HTML | Good at low volume | Same |
| Latest 15 uploads | Channel RSS feed | Good, 15 only | Same, and robots-disallowed |
| Transcript | `yt-dlp` captions, or `youtube-transcript-api` | 20/20 and 3/3 here; blocked from many cloud IPs | Same |
| One X post | `publish.x.com/oembed` (official) | Good; long posts are cut off | Published interface, but robots-disallowed |
| X thread | Only a third party: `api.fxtwitter.com/2/thread/{id}` | Worked; no guarantee | Third party; X forbids scraping |

Both sites forbid what the tools do, so "it works" and "it is allowed" are different answers. That choice is the engineer's.

## How this was tested, and what was not

- Run from the Mac (macOS 26.6), **not from a Linux sandbox**. No login, cookies, keys or proxy.
- Downloaded into a fresh temporary directory: `yt-dlp` 2026.12.12 (`yt-dlp_macos`) and `youtube-transcript-api` 1.2.6 (in a virtualenv, Python 3.9). The Mac's existing Node 22 was used where noted.
- Volume was small: one channel listing (156 videos), 20 videos' captions, a handful of X requests. Nothing here shows behaviour at higher volume or over weeks.
- **[inferred]** A Docker Sandbox sends outbound TCP through a host proxy (see `../../orchestrator/research/02-confinement-options.md`, citing [Docker isolation](https://docs.docker.com/sandboxes/security/isolation/)), so the sites should see the Mac's IP address. A factory on a cloud server would not get these results. Whether the proxy changes anything (for example the TLS fingerprint) is untested.
- **[doc]** Sandboxes block outbound traffic unless a rule allows the destination ([Docker defaults](https://docs.docker.com/sandboxes/security/defaults/)), so research sandboxes need a wider rule.
- **[doc]** Linux builds of `yt-dlp` exist for glibc and musl ([README](https://github.com/yt-dlp/yt-dlp/blob/master/README.md)).

## YouTube

### Channel video list
- **[tried]** `yt-dlp --flat-playlist --extractor-args youtubetab:approximate_date <channel>/videos` returned id, title, duration, approximate date and rounded views. All 156 ids of `@3blue1brown` took about 11 s.
- **[tried]** The flat list has **no descriptions**. One of the first 5 had no view count. Dates were off by up to 10 days (listed 2026-12-02, actual 2026-11-22); views were rounded (1,300,000 against 1,320,248).
- **[tried]** RSS (`/feeds/videos.xml?channel_id=...`) returned 200 with 15 entries, including exact publish times and descriptions. YouTube's [robots.txt](https://www.youtube.com/robots.txt) disallows it.

### One video's metadata
- **[tried]** `yt-dlp --skip-download` gave upload date, views, likes and full description.
- **[tried]** A plain `curl` of the watch page returned 200 with `shortDescription`, `viewCount` and `publishDate` in the HTML.
- **[tried]** [oEmbed](https://www.youtube.com/oembed) (`/oembed?url=...&format=json`) gave title, author and thumbnail; the part I read had no date, views or description.

### Transcripts
- **[tried]** `yt-dlp --skip-download --write-subs --write-auto-subs --sub-langs 'en-orig,en' --sub-format json3`: 20 of 20 videos produced a caption file. 15 also had an `en-orig` (original automatic) track.
- **[tried]** `youtube-transcript-api`: 3 of 3 fetched, two manual and one auto-generated.
- **[tried]** Captions and metadata worked with no JavaScript runtime, with a warning that this is deprecated. **[doc]** Full YouTube support needs one (Deno by default; Node with `--js-runtimes`) ([README](https://github.com/yt-dlp/yt-dlp/blob/master/README.md)).
- All test videos were English, popular and from one channel. A video with no captions at all was not tested; there would be nothing to read without downloading audio and transcribing it (also untested).
- **[doc]** The official [captions.download](https://developers.google.com/youtube/v3/docs/captions/download) needs OAuth and permission to edit the video, so it cannot read other people's transcripts. The [Data API](https://developers.google.com/youtube/v3/getting-started) for metadata needs a Google account and API key (10,000 units a day by default), which the ticket rules out.

### What breaks it
- **[doc]** "YouTube has started blocking most IPs that are known to belong to cloud providers"; the library uses an undocumented API that can stop working, and its cookie login is currently broken ([youtube-transcript-api README](https://github.com/jdepoix/youtube-transcript-api/blob/master/README.md)).
- **[doc]** Guest limit of about 300 videos an hour; 5 to 10 s between downloads advised ([yt-dlp wiki, Extractors](https://github.com/yt-dlp/yt-dlp/wiki/Extractors)).
- **[doc]** Some player clients need "PO tokens" (for `web`, also for subtitles), else requests may get 403 or a blocked IP ([PO Token guide](https://github.com/yt-dlp/yt-dlp/wiki/PO-Token-Guide)). Not hit here.
- **[doc]** "Sign in to confirm you're not a bot" is still reported by users ([yt-dlp issue 18300](https://github.com/yt-dlp/yt-dlp/issues/18300), seen only through a search summary). Not hit here.
- `yt-dlp` needs regular updates as YouTube changes **[inferred]**.

### Terms
- [Terms of Service](https://www.youtube.com/t/terms) (dated 2022-01-05): no access "using any automated means (such as robots, botnets or scrapers)" except public search engines or with written permission; no downloading of content except as the service authorizes; no circumventing features that restrict copying.
- [Developer Policies](https://developers.google.com/youtube/terms/developer-policies) (bind API clients): no scraping, and no undocumented APIs without permission.
- [robots.txt](https://www.youtube.com/robots.txt) disallows `/api/`, `/youtubei/`, `/feeds/videos.xml` and `/timedtext_video` for all general agents.

## X / Twitter

### What worked
- **[tried]** `https://publish.x.com/oembed?url=<post url>` returned 200 with the post's text (as embed HTML), author and date, for two posts. **[doc]** No authentication and not rate limited; `hide_thread` only controls the parent shown in an embed ([oEmbed API](https://docs.x.com/x-for-websites/oembed-api)). It returns one post, not a thread.
- **[tried]** oEmbed **truncates long posts**: a 329-character post (length as FxTwitter reported it) came back as 302 characters ending in an ellipsis.
- **[tried]** `https://api.fxtwitter.com/2/thread/{id}` returned an 8-post self-thread in full, given either its first or its fourth post. For a single post it returned that post with full JSON. For a reply to someone else's account it returned both posts.
- **[tried]** `https://api.fxtwitter.com/2/profile/{handle}/statuses` returned 18 posts for `NASA` (asked for 60) and 404 for `NASAWebb`.
- **[doc]** FxTwitter is an independent project; its API is limited to 1,000 requests a minute per IP and it suggests self-hosting for more ([API docs](https://docs.fxembed.com/api/introduction/)). I found no uptime promise or terms there. Its [robots.txt](https://api.fxtwitter.com/robots.txt) says crawlers should not crawl API endpoints. Every post asked for is disclosed to that service. How it reads X, and whether self-hosting needs X accounts, I did not check.
- Long threads, threads with deleted posts, protected accounts, X Articles and images or video were not tested.

### What did not work
- **[tried]** `https://x.com/jack/status/20` fetched logged out with `curl`: 200, but the post text was not in the HTML. A real headless browser was not tried.
- **[tried]** The embed endpoint `cdn.syndication.twimg.com/tweet-result` returned **403** on every variant (computed token, with feature flags, browser-like User-Agent), although Vercel's [react-tweet](https://github.com/vercel/react-tweet/blob/main/packages/react-tweet/src/api/fetch-tweet.ts) is built on it. I don't know why.
- **[tried]** The profile embed `syndication.twitter.com/srv/timeline-profile/screen-name/NASA` returned **429** on the first request.
- Guest-token and internal GraphQL routes: not tried. They are the kind of limit X's terms forbid working around.
- **[doc]** The official X API has no free tier on its pricing page: $0.005 per post read, needs a payment card ([pricing](https://docs.x.com/x-api/getting-started/pricing)). Ruled out by the ticket.

### Terms
- [Terms of Service](https://x.com/en/tos), version effective 2026-10-09, for users outside the EU and UK: access only through "currently available, published interfaces"; "crawling or scraping the Services in any form, for any purpose without our prior written consent is expressly prohibited"; no circumventing technical limits. Liquidated damages of $15,000 per 1,000,000 posts apply above 1,000,000 posts in 24 hours. A version effective 2027-01-17 is on the same page and keeps these clauses.
- [robots.txt](https://x.com/robots.txt): `User-agent: *` / `Disallow: /`. The syndication hosts also disallow everything, and `publish.x.com` disallows `/oembed`.

## For the spec

- **[inferred]** YouTube: `yt-dlp` covers all three needs (list, metadata, transcript) with one tool. Keep volume low, use exact per-video data rather than the flat list's dates, and treat a block as "couldn't read".
- **[inferred]** X: plan on oEmbed for one post and say when it is cut off. Reading a thread depends on a third party that may vanish; if that is not acceptable, the engineer pastes the thread into the issue file, as the map already allows.
- Before relying on either, run the same commands once inside a real research sandbox.
