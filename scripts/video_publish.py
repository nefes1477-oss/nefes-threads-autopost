"""Publish approved videos from video/queue.json.

Targets (per item "platforms"):
  instagram_trial  Instagram Trial Reel (shown to non-followers only; it reaches
                   the profile only if Egor graduates it by hand in the app)
  youtube          YouTube Short (uploaded via YouTube Data API)

Separate from the Threads publisher on purpose (publish.py is not touched).
Env: IG_TOKEN, YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN, optional
DRY_RUN=1, TZ_NAME, YT_PRIVACY (public|unlisted|private, default public).
An item is due when it has no "hold", has a real video_url and caption, and
publish_at (local time) <= now. Each platform is logged separately in
video/published.json so a failure on one platform is retried next run
without reposting to the other.
"""
import json, os, sys, tempfile, time, urllib.parse, urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUEUE = os.path.join(ROOT, "video", "queue.json")
DONE = os.path.join(ROOT, "video", "published.json")
TZ = ZoneInfo(os.environ.get("TZ_NAME", "Europe/Warsaw"))
DRY = os.environ.get("DRY_RUN") == "1"
IG_USER_ID = os.environ.get("IG_USER_ID", "17841478285619464")  # nefes_noir


def ig_base():
    """Facebook-login tokens (EAA...) use graph.facebook.com and the IG user id;
    Instagram-login tokens (IG...) use graph.instagram.com and "me"."""
    if os.environ.get("IG_TOKEN", "").startswith("EAA"):
        return "https://graph.facebook.com/v23.0", IG_USER_ID
    return "https://graph.instagram.com/v23.0", "me"
MAX_PER_RUN = 1
# GitHub runs the schedule hours late sometimes. A late video must not go out at night,
# and a very old one must not surface out of nowhere or block the queue.
ON_TIME = timedelta(hours=1)
AWAKE = range(8, 24)  # local hours when a late video may still go out
MAX_LATE = timedelta(hours=float(os.environ.get("MAX_LATE_HOURS", "48")))


def http(method, url, params=None, data=None, headers=None):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            body = r.read()
            return json.loads(body) if body else {}, r.headers
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {url.split('?')[0]} -> {e.code}: {e.read().decode(errors='replace')}") from None


def load(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------- Instagram Trial Reel ----------
def ig_trial_reel(item):
    token = os.environ["IG_TOKEN"]
    api, uid = ig_base()
    params = {
        "media_type": "REELS",
        "video_url": item["video_url"],
        "caption": item["caption"],
        **({"location_id": item["location_id"]} if item.get("location_id") else {}),
        "trial_params": json.dumps({"graduation_strategy": item.get("graduation", "MANUAL")}),
        "access_token": token,
    }
    cid = http("POST", f"{api}/{uid}/media", data=urllib.parse.urlencode(params).encode())[0]["id"]
    for _ in range(60):  # video processing can take a few minutes
        time.sleep(10)
        st = http("GET", f"{api}/{cid}", {"fields": "status_code,status", "access_token": token})[0]
        if st.get("status_code") == "FINISHED":
            break
        if st.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram container failed: {st}")
    else:
        raise RuntimeError("Instagram container not ready after 10 min")
    res = http("POST", f"{api}/{uid}/media_publish",
               data=urllib.parse.urlencode({"creation_id": cid, "access_token": token}).encode())[0]
    media_id = res["id"]
    if item.get("first_comment"):
        try:  # own first comment (CTA keyword, price details); failure must not repeat the post
            http("POST", f"{api}/{media_id}/comments",
                 data=urllib.parse.urlencode({"message": item["first_comment"], "access_token": token}).encode())
            print(f"First comment posted on {media_id}")
        except Exception as e:
            print(f"WARN first comment failed for {media_id}: {e}", file=sys.stderr)
    return media_id


# ---------- YouTube Short ----------
def yt_access_token():
    data = urllib.parse.urlencode({
        "client_id": os.environ["YT_CLIENT_ID"],
        "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"],
        "grant_type": "refresh_token",
    }).encode()
    return http("POST", "https://oauth2.googleapis.com/token", data=data)[0]["access_token"]


def youtube_short(item):
    tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False).name
    urllib.request.urlretrieve(item["video_url"], tmp)
    size = os.path.getsize(tmp)
    title = (item.get("youtube_title") or item["caption"].split("\n")[0])[:90]
    if "#shorts" not in title.lower():
        title = (title + " #Shorts")[:100]
    meta = {
        "snippet": {"title": title, "description": item["caption"][:4900], "categoryId": "26"},
        "status": {"privacyStatus": os.environ.get("YT_PRIVACY", "public"),
                   "selfDeclaredMadeForKids": False},
    }
    token = yt_access_token()
    _, headers = http(
        "POST",
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        data=json.dumps(meta).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8",
                 "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)})
    with open(tmp, "rb") as f:
        res = http("PUT", headers["Location"], data=f.read(),
                   headers={"Authorization": f"Bearer {token}", "Content-Type": "video/mp4"})[0]
    os.unlink(tmp)
    return res["id"]


TARGETS = {"instagram_trial": ("IG_TOKEN", ig_trial_reel),
           "youtube": ("YT_REFRESH_TOKEN", youtube_short)}


def ready(item):
    return (not item.get("hold")
            and item.get("video_url", "").startswith("https://")
            and item.get("caption") and item["caption"] != "CAPTION_NEEDED")


def due(item, now):
    at = datetime.fromisoformat(item["publish_at"]).replace(tzinfo=TZ)
    late = now - at
    if late < timedelta(0):
        return False
    if late > MAX_LATE:
        print(f"TOO LATE {item['id']}: scheduled {item['publish_at']}, set a new publish_at to post it")
        return False
    return late <= ON_TIME or now.hour in AWAKE


def check():
    api, uid = ig_base()
    r = http("GET", f"{api}/{uid}", {"fields": "username,media_count", "access_token": os.environ["IG_TOKEN"]})[0]
    print("Instagram connected:", r)
    return 0


def comment_for(item_id):
    """One-off: post the queue item's first_comment under an already published Reel."""
    item = next(i for i in load(QUEUE, []) if i["id"] == item_id)
    media = load(DONE, {})[item_id]["instagram_trial"]["id"]
    token = os.environ["IG_TOKEN"]; api, _ = ig_base()
    r = http("POST", f"{api}/{media}/comments",
             data=urllib.parse.urlencode({"message": item["first_comment"], "access_token": token}).encode())[0]
    print("Comment posted:", r)
    return 0


METRICS = ["views", "reach", "likes", "comments", "saved", "shares",
           "total_interactions", "ig_reels_avg_watch_time", "ig_reels_video_view_total_time"]


def metrics():
    """Print insights for every published Instagram Reel (one metric per call,
    so an unsupported metric does not break the rest)."""
    token = os.environ["IG_TOKEN"]; api, _ = ig_base()
    for item_id, log in load(DONE, {}).items():
        media = log.get("instagram_trial", {}).get("id")
        if not media:
            continue
        out = {}
        try:
            out.update(http("GET", f"{api}/{media}", {"fields": "like_count,comments_count",
                                                      "access_token": token})[0])
        except RuntimeError as e:
            out["fields_error"] = str(e)[-300:]
        first_err = None
        for m in METRICS:
            try:
                r = http("GET", f"{api}/{media}/insights", {"metric": m, "access_token": token})[0]
                d = r.get("data") or [{}]
                v = d[0].get("values") or [{}]
                out[m] = v[0].get("value", d[0].get("total_value", {}).get("value"))
            except RuntimeError as e:
                out[m] = "n/a"
                first_err = first_err or str(e)[-400:]
        if first_err:
            print("INSIGHTS ERROR", item_id, first_err)
        print("METRICS", item_id, json.dumps(out, ensure_ascii=False))
    return 0


def main():
    if os.environ.get("METRICS") == "1":
        return metrics()
    if os.environ.get("CHECK") == "1":
        return check()
    if os.environ.get("COMMENT_FOR"):
        return comment_for(os.environ["COMMENT_FOR"])
    queue = load(QUEUE, [])
    done = load(DONE, {})
    now = datetime.now(TZ)
    errors, handled = 0, 0
    for item in sorted(queue, key=lambda i: i["publish_at"]):
        if handled >= MAX_PER_RUN:
            break
        log = done.get(item["id"], {})
        todo = [p for p in item.get("platforms", []) if p not in log]
        if not todo or not ready(item) or not due(item, now):
            continue
        done[item["id"]] = log
        handled += 1
        for plat in todo:
            secret, fn = TARGETS[plat]
            if DRY:
                print(f"DRY RUN would post {item['id']} to {plat}")
                continue
            if not os.environ.get(secret):
                print(f"SKIP {item['id']} {plat}: secret {secret} is not set")
                continue
            try:
                mid = fn(item)
                log[plat] = {"id": mid, "published_at": datetime.now(TZ).isoformat()}
                print(f"Published {item['id']} to {plat} -> {mid}")
            except Exception as e:
                errors += 1
                print(f"ERROR {item['id']} {plat}: {e}", file=sys.stderr)
    done = {k: v for k, v in done.items() if v}
    with open(DONE, "w", encoding="utf-8") as f:
        json.dump(done, f, ensure_ascii=False, indent=2)
    if not handled:
        print("Nothing due.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
