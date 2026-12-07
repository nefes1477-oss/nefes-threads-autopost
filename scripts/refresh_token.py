"""Keep the Threads token long-lived.

If THREADS_APP_SECRET is set, first try to exchange a short-lived token (1 h)
for a long-lived one (60 days). Otherwise, or if the token is already
long-lived, refresh it (resets the 60 days; needs the token to be >= 24 h old).
The new token goes to GITHUB_OUTPUT and is masked in logs.
"""
import json, os, sys, urllib.error, urllib.parse, urllib.request

BASE = "https://graph.threads.com"
token = os.environ["THREADS_TOKEN"]
secret = os.environ.get("THREADS_APP_SECRET", "")


def get(path, params):
    url = f"{BASE}/{path}?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{path} {e.code}: {e.read().decode(errors='replace')}") from None


data = None
if secret:
    try:
        data = get("access_token", {"grant_type": "th_exchange_token",
                                    "client_secret": secret, "access_token": token})
        print("Exchanged short-lived token for a long-lived one", file=sys.stderr)
    except RuntimeError as e:
        print(f"Exchange skipped: {e}", file=sys.stderr)
if data is None:
    try:
        data = get("refresh_access_token", {"grant_type": "th_refresh_token", "access_token": token})
        print("Refreshed long-lived token", file=sys.stderr)
    except RuntimeError as e:
        print(f"Refresh failed: {e}", file=sys.stderr)
        sys.exit(1)

new = data["access_token"]
print(f"::add-mask::{new}")
print(f"Valid for {int(data.get('expires_in', 0)) // 86400} days", file=sys.stderr)
with open(os.environ["GITHUB_OUTPUT"], "a") as f:
    f.write(f"token={new}\n")
