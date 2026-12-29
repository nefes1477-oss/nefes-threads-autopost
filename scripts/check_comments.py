"""Free pre-check for auto-replies: is there any new comment without our answer?

Reads only, never publishes to Threads. When something new is waiting, starts the Claude
auto-reply task; otherwise Claude is not woken and no usage is spent.

Env: THREADS_TOKEN; CLAUDE_FIRE_TOKEN (API token of the scheduled task, optional) and FIRE_URL;
MARK=1: called by the scheduled task itself, so mark comments as handed over without starting it;
TEST_FIRE=1: start the task with "0 new comments" to test the token (it stops at once);
optional DAYS (default 3), DRY_RUN=1.
State is kept in comment_checks.json (comment ids only, no texts or names). The repo is public,
so the log has numbers only. Last line of the log is always "PENDING <n>".
"""
import json, os, re, sys, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from insights import ROOT, paged

STATE = os.path.join(ROOT, "comment_checks.json")
TZ = ZoneInfo("Europe/Warsaw")
HOURS = range(9, 23)             # start Claude only from 09:00 to 22:59 Warsaw
MIN_GAP = timedelta(hours=4)     # and at most once in 4 hours
LIVE_CHAT = timedelta(minutes=60)  # Egor may be chatting right now, do not step in
THANKS = {"спасибо", "спасибо большое", "большое спасибо", "спс", "пожалуйста", "дзякуй", "дякую",
          "дзякуй вялікі", "thanks", "thank you", "dzięki", "dziękuję"}


def when(ts):
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S%z")


def needs_no_answer(text):
    """Bare emoji, stickers and plain thanks: the reply rules skip them."""
    words = " ".join(re.findall(r"[^\W\d_]+", (text or "").lower()))
    return not words and "?" not in (text or "") or words in THANKS


def waiting(comments, now):
    """Ids of comments under one post that still wait for our answer."""
    by_id = {c["id"]: c for c in comments}
    parent = {c["id"]: (c.get("replied_to") or {}).get("id") for c in comments}
    mine = [c for c in comments if c.get("is_reply_owned_by_me")]
    answered = {parent[c["id"]] for c in mine}

    def chain(cid):
        seen = set()
        while parent.get(cid) in by_id and cid not in seen:
            seen.add(cid)
            cid = parent[cid]
        return cid

    live = {chain(c["id"]) for c in mine if now - when(c["timestamp"]) < LIVE_CHAT}
    return [c["id"] for c in comments
            if not c.get("is_reply_owned_by_me") and c["id"] not in answered
            and c.get("hide_status") not in ("HIDDEN", "COVERED")
            and not needs_no_answer(c.get("text")) and chain(c["id"]) not in live]


def fire(count):
    req = urllib.request.Request(
        os.environ["FIRE_URL"], method="POST",
        data=json.dumps({"text": f"GitHub pre-check: {count} new comments are waiting."}).encode(),
        headers={"Authorization": "Bearer " + os.environ["CLAUDE_FIRE_TOKEN"].strip(),
                 "anthropic-version": "2026-10-21", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            r.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{e.code}: {e.read().decode(errors='replace')[:300]}") from None


def main():
    if os.environ.get("TEST_FIRE") == "1":
        fire(0)
        print("Test: Claude auto-reply task started.")
        return 0
    if not os.environ.get("THREADS_TOKEN"):
        print("THREADS_TOKEN is not set", file=sys.stderr)
        return 1
    now = datetime.now(timezone.utc)
    try:
        with open(STATE, encoding="utf-8") as f:
            state = json.load(f)
    except FileNotFoundError:
        state = {}
    seen = set(state.get("seen", []))
    since = now - timedelta(days=int(os.environ.get("DAYS") or "3"))
    posts = paged("me/threads", fields="id", since=int(since.timestamp()), limit=50)
    pending, present, failed = [], set(), 0
    for p in posts:
        try:
            comments = paged(f"{p['id']}/conversation", reverse="true",  # newest first
                             fields="id,text,timestamp,replied_to,is_reply_owned_by_me,hide_status")
        except RuntimeError as e:
            failed += 1
            print(f"WARN {p['id']}: {e}", file=sys.stderr)
            continue
        present |= {c["id"] for c in comments}
        pending += [i for i in waiting(comments, now) if i not in seen]
    print(f"{len(posts)} posts, {len(present)} comments read, {failed} posts failed")
    if posts and failed == len(posts):
        return 1

    mark = os.environ.get("MARK") == "1"
    last = datetime.fromisoformat(state["handed_over_at"]) if state.get("handed_over_at") else None
    code = 0
    if not pending:
        print("Nothing new, Claude is not needed.")
    elif os.environ.get("DRY_RUN") == "1":
        print("DRY RUN: nothing started, nothing saved.")
    elif not mark and not os.environ.get("CLAUDE_FIRE_TOKEN"):
        print("CLAUDE_FIRE_TOKEN is not set: the scheduled task will pick these up.")
    elif not mark and now.astimezone(TZ).hour not in HOURS:
        print("Night in Warsaw, waiting for the morning.")
    elif not mark and last and now - last < MIN_GAP:
        print("Claude ran less than 4 hours ago, waiting.")
    else:
        try:
            if not mark:
                fire(len(pending))
                print("Claude auto-reply task started.")
            # If some posts could not be read, keep their old ids too
            kept = seen if failed else seen & present
            with open(STATE, "w", encoding="utf-8") as f:
                json.dump({"handed_over_at": now.isoformat(timespec="seconds"),
                           "seen": sorted(kept | set(pending))}, f, indent=1)
        except RuntimeError as e:
            print(f"ERROR could not start Claude: {e}", file=sys.stderr)
            code = 1
    print(f"PENDING {len(pending)}")
    return code


if __name__ == "__main__":
    sys.exit(main())
