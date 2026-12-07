"""Refresh the long-lived Threads token (valid 60 days) and print it for gh secret set."""
import json, os, sys, urllib.parse, urllib.request

token = os.environ["THREADS_TOKEN"]
q = urllib.parse.urlencode({"grant_type": "th_refresh_token", "access_token": token})
with urllib.request.urlopen("https://graph.threads.com/refresh_access_token?" + q, timeout=60) as r:
    data = json.load(r)
new = data["access_token"]
print(f"::add-mask::{new}")
days = int(data.get("expires_in", 0)) // 86400
print(f"Token refreshed, valid for {days} days", file=sys.stderr)
with open(os.environ["GITHUB_OUTPUT"], "a") as f:
    f.write(f"token={new}\n")
