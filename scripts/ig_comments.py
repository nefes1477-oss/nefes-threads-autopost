"""Keyword funnel for Instagram comments (official Instagram API with Instagram Login).

For each rule in instagram/funnel.json: read new comments under the listed posts,
and when a comment contains a keyword, reply to the comment and send one private
reply (DM) to the commenter. Meta allows one private reply per comment, within
7 days of the comment.

Env: IG_TOKEN (secret). MODE=check only prints who we are and recent posts.
The first run for a post only remembers its existing comments, so old comments
never get a reply. Logs show counts and ids only (the repo is public).
"""
import json, os, random, re, sys, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

API = "https://graph.instagram.com"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "instagram", "funnel.json")
STATE = os.path.join(ROOT, "instagram", "state.json")
MAX_SEEN = 5000
MAX_ACTIONS_PER_RUN = 20

token = os.environ.get("IG_TOKEN", "")


def call(method, path, params=None, body=None):
    params = dict(params or {})
    url = f"{API}/{path}"
    headers = {"Authorization": f"Bearer {token}"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    elif method == "POST":
        data = urllib.parse.urlencode(params).encode()
        params = {}
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Instagram API {e.code}: {e.read().decode(errors='replace')}") from None


def pages(path, params, limit_pages=5):
    params = dict(params)
    for _ in range(limit_pages):
        data = call("GET", path, params)
        yield from data.get("data", [])
        after = data.get("paging", {}).get("cursors", {}).get("after")
        if not after or not data.get("paging", {}).get("next"):
            return
        params["after"] = after


def shortcode(url):
    m = re.search(r"instagram\.com/(?:[^/]+/)?(?:p|reel|reels|tv)/([^/?#]+)", url)
    return m.group(1) if m else None


def words(text):
    return re.findall(r"\w+", (text or "").lower())


def matches(text, keywords):
    w = words(text)
    joined = " ".join(w)
    for k in keywords:
        kw = " ".join(words(k))
        if kw and re.search(rf"(?<!\w){re.escape(kw)}(?!\w)", joined):
            return True
    return False


def load(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    if not token:
        print("IG_TOKEN secret is not set yet, nothing to do")
        return
    me = call("GET", "me", {"fields": "user_id,username"})
    print(f"Connected as @{me.get('username')}")
    media = list(pages("me/media", {"fields": "id,permalink,timestamp", "limit": 50}, 2))

    if os.environ.get("MODE") == "check":
        print(f"Recent posts visible to the bot: {len(media)}")
        for m in media[:10]:
            print(" ", m.get("timestamp"), m.get("permalink"))
        return

    cfg = load(CONFIG, {})
    if not cfg.get("enabled"):
        print("Funnel is off (enabled: false in instagram/funnel.json)")
        return
    live = bool(cfg.get("live")) and os.environ.get("DRY_RUN") != "1"
    print("LIVE mode" if live else "DRY RUN: nothing will be sent")

    by_code = {shortcode(m.get("permalink", "")): m["id"] for m in media}
    state = load(STATE, {"seen": [], "primed": []})
    seen = set(state.get("seen", []))
    primed = set(state.get("primed", []))
    own = (me.get("username") or "").lower()
    now = datetime.now(timezone.utc)
    actions = 0

    for rule in cfg.get("rules", []):
        for url in rule.get("posts", []):
            mid = by_code.get(shortcode(url))
            if not mid:
                print(f"[{rule.get('name')}] post not found among recent posts: {url}")
                continue
            comments = list(pages(f"{mid}/comments", {"fields": "id,text,timestamp,username", "limit": 50}))
            if mid not in primed:
                seen.update(c["id"] for c in comments)
                primed.add(mid)
                print(f"[{rule.get('name')}] first run for post {mid}: remembered {len(comments)} old comments")
                continue
            for c in comments:
                if c["id"] in seen or (c.get("username") or "").lower() == own:
                    continue
                ts = datetime.strptime(c["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
                if now - ts > timedelta(days=7) or not matches(c.get("text"), rule.get("keywords", [])):
                    seen.add(c["id"])
                    continue
                if actions >= MAX_ACTIONS_PER_RUN:
                    break
                actions += 1
                reply = random.choice(rule.get("comment_replies") or [""])
                if not live:
                    print(f"[{rule.get('name')}] would reply to comment {c['id']} and send DM")
                    seen.add(c["id"])
                    continue
                try:
                    call("POST", "me/messages", body={"recipient": {"comment_id": c["id"]},
                                                      "message": {"text": rule["dm"]}})
                    print(f"[{rule.get('name')}] DM sent for comment {c['id']}")
                    if reply:
                        call("POST", f"{c['id']}/replies", {"message": reply})
                        print(f"[{rule.get('name')}] replied to comment {c['id']}")
                except RuntimeError as e:
                    print(f"[{rule.get('name')}] comment {c['id']} failed: {e}")
                seen.add(c["id"])

    state = {"primed": sorted(primed), "seen": sorted(seen)[-MAX_SEEN:]}
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1)
    print(f"Done, actions this run: {actions}")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        print(e)
        sys.exit(1)
