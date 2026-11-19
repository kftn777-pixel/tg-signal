# Iter18: manual check - test signal stores vol on trades (run: python tests/iter18_signal_vol_check.py)
import os, time, requests, asyncio
from dotenv import load_dotenv
load_dotenv("/app/backend/.env"); load_dotenv("/app/frontend/.env")
from motor.motor_asyncio import AsyncIOMotorClient
B = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
s = requests.Session()
assert s.post(f"{B}/api/auth/login", json={"email": "voicetest1@example.com", "password": "Voice12345"}).status_code == 200
r = s.post(f"{B}/api/signals/test", json={"text": "EUR/USD вверх 1 мин"})
print(r.status_code, r.text[:400])
j = r.json()
sid = j.get("id") or (j.get("signal") or {}).get("id") or (j[0].get("id") if isinstance(j, list) else None)
print("sid", sid)
time.sleep(8)
async def main():
    db = AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    q = {"signal_id": sid} if sid else {}
    rows = await db.trades.find(q, {"_id": 0, "id": 1, "kind": 1, "strategy": 1, "asset": 1, "vol": 1, "vol_blocked": 1, "status": 1}).sort("opened_at", -1).to_list(10)
    for x in rows: print(x)
    sig = await db.signals.find_one({"id": sid}, {"_id": 0, "status": 1, "note": 1, "vol_skip": 1})
    print("signal", sig)
asyncio.run(main())
