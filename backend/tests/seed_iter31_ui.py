# iter31 UI seed: `python seed_iter31_ui.py add|del` — 60 TEST_ virtual trades on voicetest1 YT channel
import asyncio, sys, uuid
from datetime import datetime, timedelta, timezone
sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")
from db import db

UID, CH = "user_7164cb0d225f", "yt:UCfiwzLy-8yKzIbsmZTzxDgw"


async def main(mode):
    if mode == "del":
        r = await db.trades.delete_many({"id": {"$regex": "^TEST_iter31ui_"}, "user_id": UID})
        print("deleted", r.deleted_count)
        return
    t0 = datetime(2025, 6, 1, 8, tzinfo=timezone.utc)
    docs = []
    for i in range(60):
        res = ("win" if i % 4 else "loss") if i < 30 else ("loss" if i % 4 else "win")
        docs.append({"id": f"TEST_iter31ui_{uuid.uuid4().hex[:8]}", "user_id": UID, "kind": "virtual", "strategy": "fixed", "channel_id": CH,
                     "channel": "TEST_", "status": "closed", "opened_at": (t0 + timedelta(minutes=7 * i)).isoformat(), "asset": "EURUSD",
                     "direction": "call", "result": res, "payout": 85, "amount": 1, "profit": 0.85 if res == "win" else -1.0})
    await db.trades.insert_many(docs)
    print("inserted", len(docs))

asyncio.run(main(sys.argv[1]))
