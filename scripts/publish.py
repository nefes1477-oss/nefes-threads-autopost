"""Publish due posts from queue.json to Threads via the official Threads API.

Env: THREADS_TOKEN (secret), GITHUB_REPOSITORY, optional DRY_RUN=1, TZ_NAME.
A post is due when its publish_at (local time, TZ_NAME) is <= now and it is not
in published.json. At most MAX_PER_RUN posts are published per run.
"""
import json, os, sys, time, urllib.parse, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

API = "https://graph.threads.com/v1.0"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUEUE = os.path.join(ROOT, "queue.json")
DONE = os.path.join(ROOT, "published.json")
TZ = ZoneInfo(os.environ.get("TZ_NAME", "Europe/Warsaw"))
MAX_PER_RUN = 1
DRY = os.environ.get("DRY_RUN") == "1"


def call(method, path, params):
    data = urllib.parse.urlencode(params).encode()
    url = f"{API}/{path}"
    if method == "GET":
        req = urllib.request.Request(url + "?" + data.decode())
    else:
        req = urllib.request.Request(url, data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        raise RuntimeError(f"Threads API {e.code}: {body}") from None


def load(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def image_url(rel):
    repo = os.environ["GITHUB_REPOSITORY"]
    branch = os.environ.get("GITHUB_REF_NAME", "main")
    return f"https://raw.githubusercontent.com/{repo}/{branch}/" + urllib.parse.quote(rel)


def publish(post, token):
    params = {"access_token": token, "text": post["text"]}
    if post.get("image"):
        params.update(media_type="IMAGE", image_url=image_url(post["image"]))
    else:
        params["media_type"] = "TEXT"
    cid = call("POST", "me/threads", params)["id"]
    # Wait until the container is processed (Meta recommends ~30 s).
    for _ in range(12):
        time.sleep(10)
        st = call("GET", cid, {"fields": "status,error_message", "access_token": token})
        if st.get("status") == "FINISHED":
            break
        if st.get("status") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Container {cid} failed: {st}")
    res = call("POST", "me/threads_publish", {"creation_id": cid, "access_token": token})
    return res["id"]


def main():
    queue = load(QUEUE, [])
    done = load(DONE, {})
    now = datetime.now(TZ)
    errors = 0
    due = [p for p in queue if p["id"] not in done and p.get("image") != "PHOTO_NEEDED"
           and not p.get("hold")
           and datetime.fromisoformat(p["publish_at"]).replace(tzinfo=TZ) <= now]
    due.sort(key=lambda p: p["publish_at"])
    for p in queue:
        if len(p["text"]) > 500:
            print(f"WARN {p['id']}: text longer than 500 chars")
    if not due:
        print("Nothing due.")
        return 0
    token = os.environ.get("THREADS_TOKEN", "")
    if not token and not DRY:
        print("THREADS_TOKEN is not set", file=sys.stderr)
        return 1
    for post in due[:MAX_PER_RUN]:
        if DRY:
            print(f"DRY RUN would publish {post['id']}: {post['text'][:60]!r}")
            continue
        try:
            media_id = publish(post, token)
            done[post["id"]] = {"media_id": media_id, "published_at": now.isoformat()}
            print(f"Published {post['id']} -> {media_id}")
        except Exception as e:  # keep going; the failure shows in the Actions log
            errors += 1
            print(f"ERROR {post['id']}: {e}", file=sys.stderr)
    with open(DONE, "w", encoding="utf-8") as f:
        json.dump(done, f, ensure_ascii=False, indent=2)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
