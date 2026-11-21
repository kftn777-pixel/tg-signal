import asyncio, random, sys, uuid
sys.path.insert(0, '/app/backend')
from dotenv import load_dotenv; load_dotenv('/app/backend/.env')
from db import db, iso
import special
async def main():
    u = await db.users.find_one({"email": "voicetest1@example.com"}); uid = u["user_id"]
    pid = "TESTVOL-" + uuid.uuid4().hex[:6]
    await db.projects.insert_one({"id": pid, "user_id": uid, "name": "TEST vol", "url": "", "enabled": True, "min_stake": 1, "max_stake": 50, "daily_stop": 0, "account": "demo", "reverse_mode": "off", "created_at": iso()})
    random.seed(2)
    for i in range(60):
        b = random.uniform(0.02, 0.2); loss = random.random() < (0.75 if b > 0.12 else 0.35)
        await db.trades.insert_one({"id": str(uuid.uuid4()), "user_id": uid, "kind": "special", "project_id": pid, "asset": "EURUSD_otc", "direction": "call", "amount": 5, "expiry_seconds": 30,
            "status": "closed", "result": "loss" if loss else "win", "profit": -5 if loss else 4.5, "latency_ms": 2500, "opened_at": iso(), "vol": {"bbw": b, "atr": b / 3}})
    z = await special.vol_zone(uid, pid, "EURUSD_otc", {"bbw": 0.15, "atr": 0.05, "pctl": 50}); print("high", z)
    z = await special.vol_zone(uid, pid, "GBPUSD_otc", {"bbw": 0.03, "atr": 0.01, "pctl": 50}); print("low other pair", z)
    async for t in db.trades.find({"project_id": pid}):
        await db.trades.update_one({"_id": t["_id"]}, {"$set": {"vol": await special.vol_zone(uid, pid, t["asset"], t["vol"])}})
    print(pid)
asyncio.run(main())
