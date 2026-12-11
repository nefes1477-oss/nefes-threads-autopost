"""Publish one reply to a comment on Threads. Used only for replies Egor approved.

Env: THREADS_TOKEN, REPLY_TO (comment id), TEXT. Needs threads_manage_replies.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from publish import call, wait_ready

token, reply_to, text = os.environ["THREADS_TOKEN"], os.environ["REPLY_TO"], os.environ["TEXT"].strip()
if not text or len(text) > 500:
    sys.exit("TEXT must be 1-500 chars")
# Do not double-answer: if we (Egor or the agent) already replied to this comment, stop.
existing = call("GET", f"{reply_to}/replies", {"access_token": token,
                "fields": "id,is_reply_owned_by_me"}).get("data", [])
if os.environ.get("FORCE") != "1" and any(r.get("is_reply_owned_by_me") for r in existing):
    print("Skipped: this comment already has our reply")
    sys.exit(0)
cid = call("POST", "me/threads", {"access_token": token, "media_type": "TEXT",
                                  "text": text, "reply_to_id": reply_to})["id"]
wait_ready(cid, token)
res = call("POST", "me/threads_publish", {"creation_id": cid, "access_token": token})
print("Replied:", res["id"])
