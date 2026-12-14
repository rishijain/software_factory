#!/usr/bin/env python3
"""Screenshot one page of a job's running app into factory/jobs/<job-id>/screenshots/<name>.png.

usage: python3 factory/screenshot.py <job-id> <name> <url> [width]

<url> must be on this machine (http://localhost..., http://127.0.0.1... or file://...).
Uses headless Chrome or Chromium; set CHROME to its path if it isn't found.
"""
import os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def chrome():
    for candidate in (os.environ.get("CHROME"), "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                      shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("chromium-browser")):
        if candidate and os.path.exists(candidate):
            return candidate
    sys.exit("no Chrome or Chromium found; set CHROME to its path")


def main():
    if len(sys.argv) not in (4, 5):
        sys.exit(__doc__)
    job_id, name, url = sys.argv[1:4]
    width = int(sys.argv[4]) if len(sys.argv) == 5 else 1280
    job = os.path.join(HERE, "jobs", job_id)
    if not os.path.isfile(os.path.join(job, "job.json")):
        sys.exit(f"no such job: {job_id}")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", name):
        sys.exit("name must be a short lowercase slug, e.g. about-page")
    if not re.match(r"^(file://|http://(localhost|127\.0\.0\.1)(:\d+)?(/|$))", url):
        sys.exit("only pages on this machine can be captured")
    os.makedirs(os.path.join(job, "screenshots"), exist_ok=True)
    out = os.path.join(job, "screenshots", name + ".png")
    if os.path.exists(out):
        os.remove(out)
    with tempfile.TemporaryDirectory() as profile:
        try:
            subprocess.run([chrome(), "--headless", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={profile}",
                            f"--window-size={width},800", "--virtual-time-budget=5000", f"--screenshot={out}", url],
                           capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            pass  # Chrome can linger after writing the file
    if not os.path.isfile(out):
        sys.exit("Chrome did not produce a screenshot; is the app running at that address?")
    print(out)


if __name__ == "__main__":
    main()
