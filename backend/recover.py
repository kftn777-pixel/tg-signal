"""Возврат каналов к реальным ставкам при восстановлении виртуального Win rate.

Раз в пару минут проверяет каналы, отключённые авто-защитой, и включает их обратно,
как только виртуальный WR за последние N сделок снова не ниже порога.
"""
import asyncio
import logging

from db import db, get_settings
from engine import auto_disable, effective

log = logging.getLogger("recover")

EVERY = 180


async def sweep() -> None:
    q = {"$or": [
        {"tg_channels": {"$elemMatch": {"real": False, "auto_disabled_at": {"$type": "string"}}}},
        {"yt_channels": {"$elemMatch": {"real": False, "auto_disabled_at": {"$type": "string"}}}},
    ]}
    async for raw in db.settings.find(q, {"_id": 0, "user_id": 1}):
        uid = raw["user_id"]
        s = await get_settings(uid)
        for key in ("tg_channels", "yt_channels"):
            for ch in s.get(key) or []:
                if ch.get("real", True) or not ch.get("auto_disabled_at"):
                    continue
                es = effective(s, ch)
                if s.get("auto_disable_manual"):
                    es = {**es, "auto_disable_wr": s["auto_disable_wr"], "auto_disable_min": s["auto_disable_min"]}
                if not es.get("auto_disable_wr"):
                    continue
                await auto_disable(uid, ch, es)


async def loop() -> None:
    await asyncio.sleep(90)
    while True:
        try:
            await sweep()
        except Exception as e:
            log.warning("recover: %s", e)
        await asyncio.sleep(EVERY)
