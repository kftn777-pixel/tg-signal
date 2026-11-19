# Seed a TEST_ user for iteration 14 UI checks (cookies box w/o voice, ERR badge in session journal). Usage: seed | clean <uid>
import os, sys, uuid, asyncio, json, requests
sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv
load_dotenv("/app/frontend/.env"); load_dotenv("/app/backend/.env")
from db import db, iso  # noqa
BASE = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
CH = {"id": "yt:UCNye-wNBqNL5ZzHSJj3l8Bg", "title": "TEST_AlJazeera", "url": "https://www.youtube.com/@aljazeeraenglish", "real": False, "voice": False}


async def seed():
    s = requests.Session()
    email = f"test_ui_{uuid.uuid4().hex[:6]}@example.com"
    r = s.post(f"{BASE}/api/auth/register", json={"email": email, "password": "testpass123", "name": "TEST_ui14"}); r.raise_for_status()
    uid = r.json()["user_id"]
    s.put(f"{BASE}/api/youtube/channels", json={"channels": [CH]}).raise_for_status()
    s.put(f"{BASE}/api/youtube/cookies", json={"cookies": "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t1999999999\tSID\tTESTV\n"}).raise_for_status()
    lid, sid = str(uuid.uuid4()), str(uuid.uuid4())
    await db.session_log.insert_one({"id": lid, "user_id": uid, "channel_key": CH["id"], "channel_id": CH["id"], "title": CH["title"],
                                     "asset": "EURUSD", "otc": False, "started_at": iso(), "ended_at": None, "end_reason": None})
    await db.signals.insert_one({"id": sid, "user_id": uid, "session_id": lid, "text": "открыл покупку 1 мин", "channel": CH["title"],
                                 "channel_id": CH["id"], "source": "youtube", "received_at": iso(), "status": "error", "origin": "voice",
                                 "note": "interrupted by restart", "parsed": {"is_signal": True, "asset": "EURUSD", "direction": "call"}})
    await db.trades.insert_one({"id": str(uuid.uuid4()), "user_id": uid, "signal_id": sid, "kind": "virtual", "strategy": "fixed",
                                "status": "error", "result": None, "profit": None, "channel_id": CH["id"], "opened_at": iso()})
    print(json.dumps({"uid": uid, "email": email, "signal_id": sid}))


async def clean(uid):
    for col in ("signals", "trades", "virtual_accounts", "channel_sessions", "session_log", "user_sessions", "dialects"):
        await db[col].delete_many({"user_id": uid})
    await db.settings.delete_one({"_id": uid}); await db.users.delete_one({"user_id": uid})
    print("cleaned", uid)

asyncio.run(seed() if sys.argv[1] == "seed" else clean(sys.argv[2]))
