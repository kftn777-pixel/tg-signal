# Seed/cleanup UI data for iteration 34 (voicetest1 only). usage: python seed_iter34_ui.py seed|clean
import asyncio, sys, uuid, json, requests, os
sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv
load_dotenv("/app/frontend/.env"); load_dotenv("/app/backend/.env")
from db import db, get_settings, update_settings, iso
API = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") + "/api"
UID, YT, ST = "user_7164cb0d225f", "yt:UCfiwzLy-8yKzIbsmZTzxDgw", "/tmp/iter34_seed.json"

async def set_video(on):
    s = await get_settings(UID); ch = s["yt_channels"]
    for c in ch:
        if c["id"] == YT: c["video"] = on
    await update_settings(UID, {"yt_channels": ch})

async def seed():
    x = requests.Session(); x.post(f"{API}/auth/login", json={"email": "voicetest1@example.com", "password": "Voice12345"})
    pid = x.post(f"{API}/special/projects", json={"name": "TEST_iter34_ui", "enabled": False}).json()["id"]
    ids = []
    for lag, hyp, res in [(6.2, "win", "loss"), (3.1, "loss", "win")]:
        t = {"id": "TEST_ui_" + uuid.uuid4().hex[:8], "user_id": UID, "kind": "special", "project_id": pid, "status": "closed", "result": res,
             "profit": 9 if res == "win" else -10, "amount": 10, "payout": 90, "asset": "EURUSD_otc", "direction": "call", "opened_at": iso(), "closed_at": iso(),
             "latency_ms": 3000, "expiry_seconds": 60, "lat_parts": {"upload_ms": 600, "ai_ms": 2000, "checks_ms": 800, "order_ms": 700}, "delay": {"lag_s": lag, "hyp_result": hyp}}
        await db.trades.insert_one(t); ids.append(t["id"])
    pk = {"id": "TEST_ui_" + uuid.uuid4().hex[:8], "user_id": UID, "kind": "pocket", "status": "closed", "result": "loss", "profit": -10, "amount": 10, "payout": 85,
          "asset": "EURUSD_otc", "direction": "call", "channel": "TEST", "opened_at": iso(), "closed_at": iso(), "delay": {"lag_s": 4.0, "hyp_result": "win"}}
    await db.trades.insert_one(pk); ids.append(pk["id"])
    ph = ["test_ui сейчас заходим", "test_ui смотрим график"]
    await db.phrases.insert_one({"user_id": UID, "channel_id": YT, "phrase": ph[0], "seen": 5, "hits": 4, "dir_call": 4})
    await db.phrases.insert_one({"user_id": UID, "channel_id": YT, "phrase": ph[1], "seen": 30, "hits": 2, "dir_put": 2})
    s = await get_settings(UID)
    orig = [c for c in s["yt_channels"] if c["id"] == YT][0].get("video")
    await set_video(True)
    json.dump({"pid": pid, "ids": ids, "ph": ph, "orig": orig}, open(ST, "w")); print(pid, ids)

async def clean():
    d = json.load(open(ST))
    await db.trades.delete_many({"id": {"$in": d["ids"]}})
    await db.phrases.delete_many({"user_id": UID, "channel_id": YT, "phrase": {"$in": d["ph"]}})
    await set_video(d["orig"])
    x = requests.Session(); x.post(f"{API}/auth/login", json={"email": "voicetest1@example.com", "password": "Voice12345"})
    print(x.delete(f"{API}/special/projects/{d['pid']}").status_code)

asyncio.run(seed() if sys.argv[1] == "seed" else clean())
