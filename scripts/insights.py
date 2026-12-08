"""Collect reactions to our Threads posts: metrics per post and new comments.

Reads only, never publishes. Env: THREADS_TOKEN, optional DAYS (default 7),
OUT (default insights.json). Needs permissions threads_manage_insights (metrics)
and threads_read_replies (comments); if one is missing, the output says so and
the rest still works.
"""
import json, os, sys, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

API = "https://graph.threads.com/v1.0"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOKEN = os.environ.get("THREADS_TOKEN", "")
DAYS = int(os.environ.get("DAYS", "7"))
OUT = os.environ.get("OUT", os.path.join(ROOT, "insights.json"))
METRICS = "views,likes,replies,reposts,quotes,shares"


def get(path, **params):
    params["access_token"] = TOKEN
    url = f"{API}/{path}?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        try:
            msg = json.loads(body)["error"]["message"]
        except Exception:
            msg = body[:300]
        raise RuntimeError(f"{e.code}: {msg}") from None


def paged(path, limit_pages=5, **params):
    items, after = [], None
    for _ in range(limit_pages):
        if after:
            params["after"] = after
        data = get(path, **params)
        items += data.get("data", [])
        after = data.get("paging", {}).get("cursors", {}).get("after")
        if not after or not data.get("paging", {}).get("next"):
            break
    return items


def main():
    if not TOKEN:
        print("THREADS_TOKEN is not set", file=sys.stderr)
        return 1
    me = get("me", fields="id,username")
    since = datetime.now(timezone.utc) - timedelta(days=DAYS)
    out = {"collected_at": datetime.now(timezone.utc).isoformat(), "username": me.get("username"),
           "days": DAYS, "problems": [], "account": {}, "posts": []}

    try:
        acc = get(f"{me['id']}/threads_insights", metric="followers_count,likes,replies,reposts,quotes")
        for m in acc.get("data", []):
            out["account"][m["name"]] = (m.get("total_value") or {}).get("value")
    except RuntimeError as e:
        out["problems"].append(f"account insights: {e}")

    posts = paged("me/threads", fields="id,text,timestamp,permalink,media_type,is_quote_post",
                  since=int(since.timestamp()), limit=50)
    queue_ids = {}
    try:
        with open(os.path.join(ROOT, "published.json"), encoding="utf-8") as f:
            queue_ids = {v["media_id"]: k for k, v in json.load(f).items()}
    except OSError:
        pass

    metrics_err = replies_err = None
    for p in posts:
        item = {"id": p["id"], "queue_id": queue_ids.get(p["id"]), "timestamp": p.get("timestamp"),
                "media_type": p.get("media_type"), "permalink": p.get("permalink"),
                "text": p.get("text", ""), "metrics": {}, "comments": []}
        if not metrics_err:
            try:
                for m in get(f"{p['id']}/insights", metric=METRICS).get("data", []):
                    vals = m.get("values") or [{}]
                    item["metrics"][m["name"]] = (m.get("total_value") or {}).get("value", vals[0].get("value"))
            except RuntimeError as e:
                metrics_err = str(e)
        if not replies_err:
            try:
                for r in paged(f"{p['id']}/conversation", limit_pages=3,
                               fields="id,text,username,timestamp,replied_to,is_reply_owned_by_me,hide_status",
                               reverse="false"):
                    if r.get("hide_status") in ("HIDDEN", "COVERED"):
                        continue
                    item["comments"].append({
                        "id": r["id"], "username": r.get("username"), "text": r.get("text", ""),
                        "timestamp": r.get("timestamp"), "mine": bool(r.get("is_reply_owned_by_me")),
                        "replied_to": (r.get("replied_to") or {}).get("id")})
            except RuntimeError as e:
                replies_err = str(e)
        out["posts"].append(item)
    if metrics_err:
        out["problems"].append(f"post metrics (need threads_manage_insights): {metrics_err}")
    if replies_err:
        out["problems"].append(f"comments (need threads_read_replies): {replies_err}")

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    # Short summary for the Actions log: numbers only, no comment texts
    print(f"@{out['username']}: {len(out['posts'])} posts in last {DAYS} days")
    for k, v in out["account"].items():
        print(f"  account {k}: {v}")
    for p in out["posts"]:
        m = p["metrics"]
        print(f"  {p['timestamp'][:16]} views={m.get('views')} likes={m.get('likes')} "
              f"replies={m.get('replies')} comments_read={len(p['comments'])}")
    for pr in out["problems"]:
        print("PROBLEM", pr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
