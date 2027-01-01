"""When the engineer is told something, and what. How it reaches them is the host's work.

Notes and check names may come from agents or CI, so they are cut short and stripped of control characters.
"""
import logging
import re
import time

import agents as calling

log = logging.getLogger("orchestrator")

LONGEST = 250  # characters; a notification shows no more
REMIND_SECONDS = 6 * 3600  # how often the same thing that stops the whole factory is said again
# A sign-in that has run out, as `gh`, git and `sbx` put it. Only the Claude one has been seen for real.
SIGN_INS = {
    "GitHub": re.compile(r"\Agh .*?(gh auth login|Bad credentials|HTTP 401)"
                         r"|Authentication failed for 'https://github\.com/", re.S),
    "Docker": re.compile(r"\Asbx (?!exec ).*?(sbx login|not (logged|signed) in|unauthenticated)", re.S | re.I),
}


class Alerts:
    """`send(title, message)` reaches the engineer. Without one, alerts are only logged."""

    def __init__(self, send=None):
        self.send = send
        self._said = {}  # what is stuck -> when that was last said

    def _tell(self, title, message):
        message = " ".join("".join(c if c.isprintable() else " " for c in message).split())
        if len(message) > LONGEST:
            message = message[:LONGEST - 1] + "…"
        log.info("alert: %s: %s", title, message)
        if self.send:
            self.send(title, message)

    def job(self, job):
        """Called before each save of a job. Says once that it needs the engineer, or is ready; job["told"]
        keeps that across restarts. A pull request is ready once CI passes, or there is none."""
        stage = job.get("stage")
        if stage not in ("needs-human", "ready"):
            job.pop("told", None)
            return
        if job.get("told") == stage:
            return
        if stage == "ready" and job.get("pr_url") \
                and (job.get("ci") or {}).get("state") not in ("passed", "accepted", "none"):
            return
        job["told"] = stage
        title = "Factory: ready" if stage == "ready" else "Factory: needs you"
        red = job.get("base_red") if stage == "needs-human" else None  # a ready note names them already
        also = f" (already failing on the base: {', '.join(red)})" if red else ""
        self._tell(title, f"{job['id']} ({job.get('project')}): {job.get('note', '')}{also}")

    def stuck(self, what, message):
        """Something stops the whole factory. Said once, and again only much later."""
        if time.monotonic() - self._said.get(what, float("-inf")) >= REMIND_SECONDS:
            self._said[what] = time.monotonic()
            self._tell("Factory: stuck", message)

    def failure(self, error):
        """Look at something that failed for a sign-in that has run out, which would fail all other work too."""
        if isinstance(error, calling.SignInFailed):
            self.stuck("Claude", f"Claude refused the sign-in. Save a new token or key. {error}")
            return
        for service, said in SIGN_INS.items():
            if said.search(str(error)):
                self.stuck(service, f"the {service} sign-in no longer works: {error}")

    def red_base(self, project, checks):
        self._tell("Factory: red base", f"{project}: its base branch fails {', '.join(checks)}")

    def build_failed(self, project, note):
        self._tell("Factory: template failed", f"{project} is held: {note}")
