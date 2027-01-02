# Reading YouTube and X without a login

Label: wayfinder:research
Status: resolved
Blocked by: 

## Question

Without logins, paid services or real keys, and from a Linux sandbox, what can be read of a YouTube channel (video list, descriptions, dates, views), a video's transcript, and an X/Twitter thread? Which tools or routes work, how reliable are they, and what do the sites' terms say?

## Answer

YouTube's channel lists, video details and captions can be read without a login using `yt-dlp`. A single X post can be read through X's official oEmbed, cut off if long; a whole thread only through a third party, `api.fxtwitter.com`. Both sites' terms forbid automated access. Tried from the Mac, not from a sandbox.

Findings: [research](../research/01-reading-youtube-and-x.md)
