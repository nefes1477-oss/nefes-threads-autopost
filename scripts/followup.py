"""Add a follow-up comment (site, Instagram, prices) under our own post 1-2 h after it went out.

A post gets a follow-up only if its queue.json item has a "followup" text.
State is kept in followups.json (separate from published.json, which publish.py owns).
Env: THREADS_TOKEN, optional DRY_RUN=1. Needs threads_manage_replies (same as reply.py).
"""
import hashlib, json, os, sys
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from publish import call, wait_ready, load, QUEUE, DONE, TZ, ROOT

STATE = os.path.join(ROOT, "followups.json")
DRY = os.environ.get("DRY_RUN") == "1"
MAX_PER_RUN = 2
VIRAL_VIEWS = int(os.environ.get("VIRAL_VIEWS", "2000"))  # talk/pain/useful post this popular gets a comment too
VIRAL_MAX_AGE_H = 72
SITE = "nefesnoir.netlify.app"
VIRAL_TEXTS = [
    "Пользуясь случаем, хотели бы показать наши работы: сайт nefesnoir.netlify.app, инстаграм instagram.com/nefes_noir\nЦены от 120 до 490 zł, до конца декабря минус 15% по промокоду NOIR15🤍",
    "Раз уж вы тут, покажем, чем мы занимаемся: nefesnoir.netlify.app и instagram.com/nefes_noir\nЦены от 120 до 490 zł, до конца декабря минус 15% по промокоду NOIR15)",
    "Пользуясь случаем: мы делаем духи руками, посмотреть можно тут: nefesnoir.netlify.app и instagram.com/nefes_noir\nОт 120 до 490 zł, по промокоду NOIR15 до конца декабря минус 15%😉",
]


def delay_minutes(post_id):
    # 60..120 minutes, different for every post so it does not look like a timer
    return 60 + int(hashlib.sha1(post_id.encode()).hexdigest(), 16) % 61


def existing_followup(media_id, text, token):
    """Id of our own comment under the post with the same text or the site link, else None."""
    params = {"fields": "id,text,is_reply_owned_by_me", "access_token": token}
    while True:
        page = call("GET", f"{media_id}/replies", params)
        for r in page.get("data", []):
            body = r.get("text") or ""
            if r.get("is_reply_owned_by_me") and (SITE in body or body.strip() == text):
                return r["id"]
        paging = page.get("paging") or {}
        after = (paging.get("cursors") or {}).get("after")
        if not paging.get("next") or not after:
            return None
        params["after"] = after


def main():
    queue, done, state = load(QUEUE, []), load(DONE, {}), load(STATE, {})
    now = datetime.now(TZ)
    due = []
    for p in queue:
        text = (p.get("followup") or "").strip()
        info = done.get(p["id"])
        if not text or not info or p["id"] in state:
            continue
        pub = datetime.fromisoformat(info["published_at"])
        if pub.tzinfo is None:  # entries edited by hand may lack a timezone
            pub = pub.replace(tzinfo=TZ)
        at = pub + timedelta(minutes=delay_minutes(p["id"]))
        if at <= now:
            due.append((at, p, text))
    token = os.environ.get("THREADS_TOKEN", "")
    # Popular non-promo posts: look at views, comment once if over the threshold
    for p in queue:
        info = done.get(p["id"])
        if (p.get("followup") or "").strip() or p.get("rubric") == "promo" or not info or p["id"] in state:
            continue
        pub = datetime.fromisoformat(info["published_at"])
        if pub.tzinfo is None:
            pub = pub.replace(tzinfo=TZ)
        age = now - pub
        if age > timedelta(hours=VIRAL_MAX_AGE_H) or age < timedelta(hours=2) or not token:
            continue
        try:
            for m in call("GET", f"{info['media_id']}/insights", {"metric": "views", "access_token": token}).get("data", []):
                views = (m.get("total_value") or {}).get("value", (m.get("values") or [{}])[0].get("value")) or 0
                if m["name"] == "views" and views >= VIRAL_VIEWS:
                    text = VIRAL_TEXTS[int(hashlib.sha1(p["id"].encode()).hexdigest(), 16) % len(VIRAL_TEXTS)]
                    print(f"{p['id']}: {views} views, over {VIRAL_VIEWS}")
                    due.append((now, p, text))
        except Exception as e:
            print(f"WARN views {p['id']}: {e}", file=sys.stderr)
    due.sort(key=lambda x: x[0])
    if not due:
        print("No follow-ups due.")
        return 0
    errors = 0
    for at, p, text in due[:MAX_PER_RUN]:
        if len(text) > 500:
            print(f"ERROR {p['id']}: follow-up longer than 500 chars", file=sys.stderr)
            errors += 1
            continue
        if DRY:
            print(f"DRY RUN follow-up under {p['id']} (due {at:%H:%M}): {text!r}")
            continue
        try:
            media = done[p["id"]]["media_id"]
            # followups.json can be stale (e.g. a failed push), so ask Threads itself before posting
            already = existing_followup(media, text, token)
            if already:
                state[p["id"]] = {"reply_id": already, "at": now.isoformat()}
                print(f"Skipped {p['id']}: follow-up is already there -> {already}")
                continue
            cid = call("POST", "me/threads", {"access_token": token, "media_type": "TEXT",
                                              "text": text, "reply_to_id": media})["id"]
            wait_ready(cid, token)
            rid = call("POST", "me/threads_publish", {"creation_id": cid, "access_token": token})["id"]
            state[p["id"]] = {"reply_id": rid, "at": now.isoformat()}
            print(f"Follow-up under {p['id']} -> {rid}")
        except Exception as e:
            errors += 1
            print(f"ERROR {p['id']}: {e}", file=sys.stderr)
            if "does not exist" in str(e) or "Unsupported" in str(e) or "deleted" in str(e).lower():
                state[p["id"]] = {"skipped": str(e)[:120], "at": now.isoformat()}
    if not DRY:
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
