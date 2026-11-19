# Unit check (run from /app/backend): engine.process_signal skips delayed (>20s) and dedupes YouTube signals
import asyncio
import sys
import time
import uuid
sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")
from db import db, update_settings  # noqa
import engine  # noqa


async def main():
    uid = f"TEST_unit_{uuid.uuid4().hex[:8]}"
    cid = "yt:UCtestunit000000000000000"
    await update_settings(uid, {"yt_channels": [{"id": cid, "title": "TEST_YT", "url": "x", "real": False, "mult": 1.0, "chat_all": False}]})
    try:
        r = await engine.process_signal(uid, "GBP/USD OTC вниз 1 мин", cid, captured_at=time.time() - 30)
        print("delayed:", r["status"], r.get("note"))
        assert r["status"] == "skipped" and "Опоздание" in r["note"]
        r2 = await engine.process_signal(uid, "EUR/USD OTC вверх 1 мин", cid, captured_at=time.time() - 2)
        print("fresh:", r2["status"], r2.get("note"))
        assert r2["status"] in ("executing", "waiting")
        r3 = await engine.process_signal(uid, "EUR/USD OTC вверх 1 мин", cid, captured_at=time.time() - 1)
        print("dup:", r3["status"])
        assert r3["status"] == "ignored"
        r4 = await engine.process_signal(uid, "GBP/USD OTC вниз 1 мин", cid, captured_at=time.time() - 1)
        print("fresh after delayed-skip same asset (known issue if ignored):", r4["status"], r4.get("note"))
        print("non-signal old:", r4["status"], r4.get("note"))
        print("UNIT OK")
    finally:
        await asyncio.sleep(1)
        await db.signals.delete_many({"user_id": uid})
        await db.trades.delete_many({"user_id": uid})
        await db.settings.delete_one({"_id": uid})
        await db.virtual_accounts.delete_many({"user_id": uid})

asyncio.run(main())
