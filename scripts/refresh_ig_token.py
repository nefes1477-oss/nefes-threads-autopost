"""Refresh the long-lived Instagram token (60 days; needs to be >= 24 h old).
The new token goes to GITHUB_OUTPUT and is masked in logs."""
import json, os, sys, urllib.error, urllib.parse, urllib.request

q = urllib.parse.urlencode({"grant_type": "ig_refresh_token", "access_token": os.environ["IG_TOKEN"]})
try:
    with urllib.request.urlopen("https://graph.instagram.com/refresh_access_token?" + q, timeout=60) as r:
        data = json.load(r)
except urllib.error.HTTPError as e:
    print(f"Refresh failed {e.code}: {e.read().decode(errors='replace')}", file=sys.stderr)
    sys.exit(1)
new = data["access_token"]
print(f"::add-mask::{new}")
print(f"Valid for {int(data.get('expires_in', 0)) // 86400} days", file=sys.stderr)
with open(os.environ["GITHUB_OUTPUT"], "a") as f:
    f.write(f"token={new}\n")
