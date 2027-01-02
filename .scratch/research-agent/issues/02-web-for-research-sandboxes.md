# Giving only research sandboxes the web

Label: wayfinder:research
Status: resolved
Blocked by: 

## Question

Can Docker Sandboxes (sbx) let one sandbox reach any website while others keep their closed network, and with what still blocked (the Mac, localhost dashboard, home network)? Do Claude Code's WebSearch and WebFetch tools work in a sandbox on a setup-token subscription token, and what network access does each need?

## Answer

By the docs, one sandbox can be opened to the web while the others stay closed. Allowing every host is not enough to keep the Mac and home network out, so it needs deny rules, and SSH agent forwarding turned off or only ports 80 and 443 allowed. WebFetch needs the open rule; WebSearch needs only Claude. Nothing was tried with an open sandbox or a setup-token.

Findings: [research](../research/02-web-for-research-sandboxes.md)
