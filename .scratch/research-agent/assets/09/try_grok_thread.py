"""Trial for ticket 09: can Grok's X Search read one post with its replies?

    python3.12 try_grok_thread.py https://x.com/<user>/status/<id> [--all-replies]

Asks for the API key without showing it (or reads XAI_API_KEY). Each run costs money.
"""
import collections
import getpass
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.request

API = "https://api.grok.com/v1/responses"  # as the docs give it, 2027-01-02
MODEL = "grok-4.7"
ASK = """Use x_thread_fetch to fetch this post with its parent posts and replies: {url}
Then list every post you received, oldest first. For each give the author's handle, date, link and the
exact text, word for word. Do not summarise, translate, shorten or fill in anything. At the end, say how
many posts you received and whether any replies or text were missing or cut off."""
MORE = """
Then use x_keyword_search with the query conversation_id:{id} to find the other replies, searching again
until no new ones appear. List those too, in the same form."""


def main():
    everything = sys.argv[2:] == ["--all-replies"]
    if len(sys.argv) != (3 if everything else 2) or not re.match(r"https://(x|twitter)\.com/\w+/status/\d+", sys.argv[1]):
        sys.exit(__doc__)
    key = os.environ.get("XAI_API_KEY") or getpass.getpass("xAI API key (hidden): ")
    ask = ASK.format(url=sys.argv[1])
    if everything:
        ask += MORE.format(id=re.search(r"/status/(\d+)", sys.argv[1])[1])
    body = {"model": MODEL, "input": [{"role": "user", "content": ask}],
            "tools": [{"type": "x_search"}]}
    request = urllib.request.Request(API, json.dumps(body).encode(), {
        "Authorization": f"Bearer {key.strip()}", "Content-Type": "application/json",
        "User-Agent": "x-thread-trial"})
    print("Asking Grok; this can take a few minutes...")
    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            answer = json.load(response)
    except urllib.error.HTTPError as error:
        sys.exit(f"HTTP {error.code}: {error.read().decode(errors='replace')[:1000]}")
    except urllib.error.URLError as error:
        sys.exit(f"Could not reach {API}: {error.reason}")

    with tempfile.NamedTemporaryFile("w", prefix="grok-thread-", suffix=".json", delete=False) as saved:
        json.dump(answer, saved, indent=2)
    calls = collections.Counter()
    for item in answer.get("output", []):
        if item.get("type", "").endswith("_call"):
            calls[item.get("name") or item["type"]] += 1
        for part in item.get("content") or []:
            if part.get("type") == "output_text":
                print("\n" + part["text"])
    print("\nFunctions Grok called:", dict(calls) or "none")
    print("Used x_thread_fetch:", "yes" if "x_thread_fetch" in calls else "NO")
    print("Usage:", json.dumps(answer.get("usage"), indent=2))
    print("Full response:", saved.name)


if __name__ == "__main__":
    main()
