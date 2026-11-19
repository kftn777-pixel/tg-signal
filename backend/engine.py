import asyncio
import uuid
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pymongo import ReturnDocument
from db import db, get_settings, update_settings, now, iso, STRATEGIES
from signal_parser import parse_signal
from po_client import po
import prices

log = logging.getLogger("engine")


def calc_amount(strategy: str, s: dict, balance: float, mg_step: int) -> float:
    if strategy == "fixed":
        a = s["fixed_amount"]
    elif strategy == "percent":
        a = balance * s["percent"] / 100
    else:
        a = s["mg_base"] * (s["mg_multiplier"] ** mg_step)
    return round(min(max(1.0, a), balance), 2)


def next_mg_step(step: int, result: str, max_steps: int) -> int:
    if result == "win":
        return 0
    if result == "loss":
        return 0 if step + 1 > max_steps else step + 1
    return step


def outcome(direction: str, open_p: float, close_p: float) -> str:
    if close_p == open_p:
        return "draw"
    up = close_p > open_p
    return "win" if (up and direction == "call") or (not up and direction == "put") else "loss"


async def set_signal(sig_id: str, **fields) -> None:
    await db.signals.update_one({"id": sig_id}, {"$set": fields})


async def wait_entry(entry_time, tz: str):
    """Returns None when ready, or a skip reason."""
    if not entry_time:
        return None
    try:
        hh, mm = [int(x) for x in str(entry_time).split(":")[:2]]
    except ValueError:
        return None
    local_now = datetime.now(ZoneInfo(tz))
    target = local_now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    delta = (target - local_now).total_seconds()
    if delta < -60:
        target += timedelta(days=1)
        delta = (target - local_now).total_seconds()
    if delta > 3600:
        return f"время входа {entry_time} слишком далеко или уже прошло"
    if delta > 0:
        await asyncio.sleep(delta)
    return None


async def process_signal(text: str, channel: str, source: str = "telegram") -> dict:
    sig = {"id": str(uuid.uuid4()), "text": text, "channel": channel, "source": source,
           "received_at": iso(), "status": "parsing", "parsed": None, "note": ""}
    await db.signals.insert_one(dict(sig))
    try:
        parsed = await parse_signal(text)
    except Exception as e:
        log.exception("parse failed")
        await set_signal(sig["id"], status="error", note=f"Ошибка распознавания: {e}")
        return {**sig, "status": "error", "note": f"Ошибка распознавания: {e}"}
    if not parsed["is_signal"]:
        await set_signal(sig["id"], status="ignored", parsed=parsed, note="Не сигнал")
        return {**sig, "status": "ignored", "parsed": parsed}
    s = await get_settings()
    parsed["expiry_seconds"] = parsed["expiry_seconds"] or s["default_expiry"]
    parsed["po_asset"] = parsed["asset"] + ("_otc" if parsed["otc"] else "")
    st = "waiting" if parsed.get("entry_time") else "executing"
    await set_signal(sig["id"], status=st, parsed=parsed)
    asyncio.create_task(execute(sig["id"], parsed))
    return {**sig, "status": st, "parsed": parsed}


async def execute(sig_id: str, p: dict) -> None:
    s = await get_settings()
    skip = await wait_entry(p.get("entry_time"), s["signal_tz"])
    if skip:
        await set_signal(sig_id, status="skipped", note=skip)
        return
    await set_signal(sig_id, status="executing")
    results = await asyncio.gather(run_virtual(sig_id, p, s), run_real(sig_id, p, s), return_exceptions=True)
    notes = [str(r) for r in results if r]
    await set_signal(sig_id, status="done", note="; ".join(notes))


async def run_virtual(sig_id: str, p: dict, s: dict):
    open_p, src = await prices.get_price(p["po_asset"], p["asset"])
    if open_p is None:
        return f"Виртуально: нет цены для {p['asset']}"
    payout = await prices.get_payout(p["po_asset"], s["virtual_payout"])
    trades = []
    for st in STRATEGIES:
        acc = await db.virtual_accounts.find_one({"strategy": st}, {"_id": 0})
        amount = calc_amount(st, s, acc["balance"], acc["mg_step"])
        if amount < 1:
            continue
        t = {"id": str(uuid.uuid4()), "signal_id": sig_id, "kind": "virtual", "strategy": st,
             "asset": p["po_asset"], "direction": p["direction"], "expiry": p["expiry_seconds"],
             "amount": amount, "payout": payout, "mg_step": acc["mg_step"] if st == "martingale" else None,
             "open_price": open_p, "close_price": None, "price_source": src, "status": "open",
             "result": None, "profit": None, "balance_after": None, "opened_at": iso(), "closed_at": None}
        await db.trades.insert_one(dict(t))
        trades.append(t)
    await asyncio.sleep(p["expiry_seconds"])
    close_p, _ = await prices.get_price(p["po_asset"], p["asset"])
    for t in trades:
        if close_p is None:
            await db.trades.update_one({"id": t["id"]}, {"$set": {"status": "error", "closed_at": iso()}})
            continue
        res = outcome(t["direction"], open_p, close_p)
        profit = round(t["amount"] * payout / 100, 2) if res == "win" else (-t["amount"] if res == "loss" else 0.0)
        acc = await db.virtual_accounts.find_one({"strategy": t["strategy"]}, {"_id": 0})
        new_step = next_mg_step(acc["mg_step"], res, s["mg_max_steps"])
        acc = await db.virtual_accounts.find_one_and_update(
            {"strategy": t["strategy"]}, {"$inc": {"balance": profit}, "$set": {"mg_step": new_step}},
            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
        await db.trades.update_one({"id": t["id"]}, {"$set": {
            "close_price": close_p, "status": "closed", "result": res, "profit": profit,
            "balance_after": round(acc["balance"], 2), "closed_at": iso()}})
    return None


async def daily_guard(s: dict):
    start = now().replace(hour=0, minute=0, second=0, microsecond=0)
    q = {"kind": "pocket", "opened_at": {"$gte": iso(start)}}
    if await db.trades.count_documents(q) >= s["max_trades_per_day"]:
        return "достигнут дневной лимит сделок"
    agg = await db.trades.aggregate([{"$match": {**q, "status": "closed"}},
                                     {"$group": {"_id": None, "p": {"$sum": "$profit"}}}]).to_list(1)
    if agg and agg[0]["p"] <= -s["max_daily_loss"]:
        return "достигнут дневной лимит убытка"
    return None


async def run_real(sig_id: str, p: dict, s: dict):
    if not s["auto_trade"]:
        return "Pocket Option: автоторговля выключена"
    if not po.connected:
        return "Pocket Option: не подключен"
    guard = await daily_guard(s)
    if guard:
        return f"Pocket Option: {guard}"
    balance = await po.balance()
    step = s.get("real_mg_step", 0)
    amount = calc_amount(s["strategy"], s, balance, step)
    if amount < 1:
        return "Pocket Option: недостаточно средств"
    t = {"id": str(uuid.uuid4()), "signal_id": sig_id, "kind": "pocket", "strategy": s["strategy"],
         "account": po.account, "asset": p["po_asset"], "direction": p["direction"], "expiry": p["expiry_seconds"],
         "amount": amount, "mg_step": step if s["strategy"] == "martingale" else None, "status": "open",
         "result": None, "profit": None, "po_trade_id": None, "error": None, "opened_at": iso(), "closed_at": None}
    await db.trades.insert_one(dict(t))
    try:
        trade_id = await po.place(p["po_asset"], p["direction"], amount, p["expiry_seconds"])
    except Exception as e:
        await db.trades.update_one({"id": t["id"]}, {"$set": {"status": "error", "error": str(e), "closed_at": iso()}})
        return f"Pocket Option: ошибка ставки — {e}"
    await db.trades.update_one({"id": t["id"]}, {"$set": {"po_trade_id": trade_id}})
    try:
        r = await po.check_win(trade_id, p["expiry_seconds"] + 90)
    except Exception as e:
        await db.trades.update_one({"id": t["id"]}, {"$set": {"status": "error", "error": str(e), "closed_at": iso()}})
        return f"Pocket Option: результат не получен — {e}"
    profit = round(float(r.get("profit", 0)), 2)
    res = r.get("result") or ("win" if profit > 0 else "loss" if profit < 0 else "draw")
    await db.trades.update_one({"id": t["id"]}, {"$set": {
        "status": "closed", "result": res, "profit": profit, "closed_at": iso()}})
    if s["strategy"] == "martingale":
        await update_settings({"real_mg_step": next_mg_step(step, res, s["mg_max_steps"])})
    return None


async def cleanup_interrupted() -> None:
    await db.trades.update_many({"status": "open"}, {"$set": {"status": "error", "error": "прервано перезапуском сервера", "closed_at": iso()}})
    await db.signals.update_many({"status": {"$in": ["parsing", "waiting", "executing"]}},
                                 {"$set": {"status": "error", "note": "прервано перезапуском сервера"}})
