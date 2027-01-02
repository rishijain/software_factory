#!/usr/bin/env python3
"""Screenshot one page of the app running in this sandbox, into the screenshots folder.

usage: python3 screenshot.py <name> <url> [width]

<url> must be in this sandbox (http://localhost..., http://127.0.0.1... or file://...).
The orchestrator copies this file into the builder's sandbox.
"""
import os
import re
import subprocess
import sys
import tempfile

OUT = "/tmp/factory/screenshots"


def main():
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    name, url = sys.argv[1:3]
    width = int(sys.argv[3]) if len(sys.argv) == 4 else 1280
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", name):
        sys.exit("name must be a short lowercase slug, e.g. about-page")
    if not re.match(r"^(file://|http://(localhost|127\.0\.0\.1)(:\d+)?(/|$))", url):
        sys.exit("only pages in this sandbox can be captured")
    os.makedirs(OUT, exist_ok=True)
    out = os.path.join(OUT, name + ".png")
    if os.path.exists(out):
        os.remove(out)
    with tempfile.TemporaryDirectory() as profile:
        try:
            subprocess.run(["chromium", "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                            f"--user-data-dir={profile}", f"--window-size={width},800",
                            "--virtual-time-budget=5000", f"--screenshot={out}", url],
                           capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            pass  # Chrome can linger after writing the file
    if not os.path.isfile(out):
        sys.exit("Chrome did not produce a screenshot; is the app running at that address?")
    print(out)


if __name__ == "__main__":
    main()
