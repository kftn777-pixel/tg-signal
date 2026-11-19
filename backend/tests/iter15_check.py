import os, asyncio, sys
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")
from motor.motor_asyncio import AsyncIOMotorClient
db = AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
U = "user_7164cb0d225f"


async def main():
    since = "2026-11-19T17:47:00"
    async for s in db.signals.find({"user_id": U, "received_at": {"$gte": since}}, {"_id": 0, "id": 1, "text": 1, "status": 1, "note": 1, "source": 1}):
        print("SIG", s)
        t = await db.trades.find_one({"signal_id": s["id"]}, {"_id": 0, "status": 1, "asset": 1, "result": 1, "virtual": 1, "mode": 1})
        print("   TRADE", t)
    print("--- customer case (admin) ---")
    async for s in db.signals.find({"user_id": "user_d867dfde2593", "text": {"$regex": "brat", "$options": "i"}}, {"_id": 0, "text": 1, "status": 1, "note": 1, "channel": 1, "parsed": 1, "received_at": 1}):
        print(s)
    if "--clean" in sys.argv:
        r = await db.signals.delete_many({"user_id": U, "received_at": {"$gte": since}, "text": {"$in": ["bay ili sell brat", "TEST_brat", "EUR/USD вверх 1 мин"]}})
        print("deleted", r.deleted_count)

asyncio.run(main())
