"""Сверка сделок с историей реальных свечей Pocket Option: каждой закрытой сделке ставим знак ✓ (свеча подтверждает итог) / ✗ (расходится)."""
import asyncio
import logging
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends

from auth import get_current_user
from db import db, iso, now

log = logging.getLogger("candlecheck")
router = APIRouter(prefix="/api/candle-check")
KINDS = ["pocket", "virtual", "special"]
BATCH = 400


def _start(opened: str) -> tuple:
    t = datetime.fromisoformat(opened).timestamp()
    sec = t % 60
    if sec <= 3:
        return int(t - sec), True
    if sec >= 57:
        return int(t - sec + 60), True
    return int(t - sec), False


def _sym(t: dict, sig: dict | None) -> str | None:
    a = ((sig or {}).get("parsed") or {}).get("po_asset") or t.get("asset")
    if not a or len(a.replace("_otc", "").lstrip("#")) < 3:
        return None
    return a


async def check_user(uid: str, days: int = 7) -> dict:
    import recon
    q = {"user_id": uid, "kind": {"$in": KINDS}, "status": "closed", "result": {"$in": ["win", "loss", "draw"]},
         "candle_check": {"$exists": False}, "opened_at": {"$gte": iso(now() - timedelta(days=days)), "$lte": iso(now() - timedelta(minutes=3))}}
    rows = await db.trades.find(q, {"_id": 0, "id": 1, "signal_id": 1, "asset": 1, "direction": 1, "expiry": 1, "expiry_seconds": 1,
                                    "opened_at": 1, "result": 1, "kind": 1}).sort("opened_at", -1).to_list(BATCH)
    if not rows:
        return {"checked": 0, "left": 0}
    try:
        po, src = await recon.candle_po(uid)
    except Exception as e:
        po, src, err = None, "cache", str(e)[:160]
    else:
        err = None
    sigs = {s["id"]: s for s in await db.signals.find({"id": {"$in": [r["signal_id"] for r in rows if r.get("signal_id")]}},
                                                      {"_id": 0, "id": 1, "parsed": 1, "candle": 1}).to_list(BATCH)}
    by = {}
    for r in rows:
        a = _sym(r, sigs.get(r.get("signal_id")))
        if a:
            by.setdefault(a, []).append(r)
        else:
            await db.trades.update_one({"id": r["id"]}, {"$set": {"candle_check": {"res": None, "why": "пара не из Pocket Option"}}})
    n = 0
    for a, rs in by.items():
        spans = [(_start(r["opened_at"]), int(r.get("expiry") or r.get("expiry_seconds") or 60)) for r in rs]
        t0, t1 = min(x[0][0] for x in spans), max(x[0][0] + x[1] for x in spans)
        if po:
            cs = await recon.candles(po, a, t0, t1)
        else:
            cs = {c["ts"]: (c["o"], c["c"]) async for c in db.po_candles.find({"asset": a, "ts": {"$gte": t0, "$lte": t1}}, {"_id": 0})}
        for r, ((st, exact), exp) in zip(rs, spans):
            res, op, cl = recon.candle_result(cs, r["direction"], st, exp)
            if res is None and (not po or time_old(r) < 3600):
                continue
            chk = {"res": res, "open": op, "close": cl, "agree": (res == r["result"]) if res else None, "exact": exact and exp % 60 == 0,
                   "src": src, "at": iso(), **({} if res else {"why": "нет свечей PO за эту минуту"})}
            await db.trades.update_one({"id": r["id"]}, {"$set": {"candle_check": chk}})
            if r.get("signal_id") and res:
                sg = sigs.get(r["signal_id"]) or {}
                if not sg.get("candle") or r["kind"] == "pocket":
                    await db.signals.update_one({"id": r["signal_id"]}, {"$set": {"candle": {"res": res, "agree": chk["agree"], "exact": chk["exact"], "kind": r["kind"]}}})
                    sigs.setdefault(r["signal_id"], {})["candle"] = True
            n += 1
    return {"checked": n, "src": src, **({"note": f"проверено по сохранённым свечам; {err}"} if err else {})}


def time_old(r: dict) -> float:
    return (now() - datetime.fromisoformat(r["opened_at"])).total_seconds()


async def loop() -> None:
    while True:
        await asyncio.sleep(90)
        try:
            for uid in await db.trades.distinct("user_id", {"opened_at": {"$gte": iso(now() - timedelta(days=1))}}):
                if not await __import__("focus").paused(uid):
                    await check_user(uid)
        except Exception as e:
            log.warning("candle check: %s", e)


@router.post("/run")
async def run(u: dict = Depends(get_current_user)):
    return await check_user(u["user_id"], days=30)


@router.get("/summary")
async def summary(days: int = 7, channel_id: str | None = None, u: dict = Depends(get_current_user)):
    q = {"user_id": u["user_id"], "candle_check.res": {"$ne": None},
         "opened_at": {"$gte": iso(now() - timedelta(days=days))}}
    if channel_id is not None:
        from journal import _cid
        q["channel_id"] = _cid(channel_id)
    out = {}
    async for r in db.trades.find(q, {"_id": 0, "kind": 1, "candle_check": 1}):
        k = out.setdefault(r["kind"], {"checked": 0, "agree": 0})
        k["checked"] += 1
        k["agree"] += bool(r["candle_check"].get("agree"))
    for k in out.values():
        k["rate"] = round(k["agree"] / k["checked"] * 100, 1) if k["checked"] else None
    return out

