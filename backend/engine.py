import asyncio
import uuid
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pymongo import ReturnDocument
from db import db, get_settings, update_settings, now, iso, STRATEGIES
from signal_parser import parse_signal
from hub import po_for
from auth import access_info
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


def channel_meta(s: dict, chat_id):
    for c in s["tg_channels"]:
        if c["id"] == chat_id:
            return c
    return None


async def process_signal(uid: str, text: str, chat_id=None) -> dict:
    s = await get_settings(uid)
    ch = channel_meta(s, chat_id)
    title = ch["title"] if ch else ("Ручной тест" if chat_id is None else str(chat_id))
    sig = {"id": str(uuid.uuid4()), "user_id": uid, "text": text, "channel": title, "channel_id": chat_id,
           "source": "telegram" if chat_id is not None else "manual",
           "received_at": iso(), "status": "parsing", "parsed": None, "note": ""}
    await db.signals.insert_one(dict(sig))
    try:
        parsed = await parse_signal(text)
    except Exception as e:
        log.exception("parse failed")
        note = f"Ошибка распознавания: {e}"
        await set_signal(sig["id"], status="error", note=note)
        return {**sig, "status": "error", "note": note}

    if parsed.get("is_overlap"):
        since = iso(now() - timedelta(minutes=30))
        prev = await db.signals.find_one(
            {"user_id": uid, "channel_id": chat_id, "parsed.is_signal": True, "received_at": {"$gte": since}, "id": {"$ne": sig["id"]}},
            {"_id": 0}, sort=[("received_at", -1)])
        if not prev:
            await set_signal(sig["id"], status="ignored", parsed=parsed, note="Перекрытие: нет исходного сигнала за 30 мин")
            return {**sig, "status": "ignored", "parsed": parsed}
        mult = parsed.get("multiplier") or s["mg_multiplier"]
        p = {**prev["parsed"], "entry_time": None, "overlap": {"prev_signal_id": prev["id"], "multiplier": mult}}
        if parsed.get("expiry_seconds"):
            p["expiry_seconds"] = parsed["expiry_seconds"]
        await set_signal(sig["id"], status="executing", parsed=p)
        asyncio.create_task(execute(uid, sig["id"], p, ch))
        return {**sig, "status": "executing", "parsed": p}

    if not parsed["is_signal"]:
        await set_signal(sig["id"], status="ignored", parsed=parsed, note="Не сигнал")
        return {**sig, "status": "ignored", "parsed": parsed}
    parsed["expiry_seconds"] = parsed["expiry_seconds"] or s["default_expiry"]
    parsed["po_asset"] = parsed["asset"] + ("_otc" if parsed["otc"] else "")
    st = "waiting" if parsed.get("entry_time") else "executing"
    await set_signal(sig["id"], status=st, parsed=parsed)
    asyncio.create_task(execute(uid, sig["id"], parsed, ch))
    return {**sig, "status": st, "parsed": parsed}


async def execute(uid: str, sig_id: str, p: dict, ch) -> None:
    s = await get_settings(uid)
    skip = await wait_entry(p.get("entry_time"), s["signal_tz"])
    if skip:
        await set_signal(sig_id, status="skipped", note=skip)
        return
    await set_signal(sig_id, status="executing")
    ctx = {"uid": uid, "sig_id": sig_id, "channel_id": ch["id"] if ch else None,
           "channel": ch["title"] if ch else "Ручной тест", "real_enabled": ch.get("real", True) if ch else True}
    results = await asyncio.gather(run_virtual(ctx, p, s), run_real(ctx, p, s), return_exceptions=True)
    notes = [str(r) for r in results if r]
    await set_signal(sig_id, status="done", note="; ".join(notes))


def base_trade(ctx: dict, p: dict, kind: str, strategy: str, amount: float, mg_step) -> dict:
    return {"id": str(uuid.uuid4()), "user_id": ctx["uid"], "signal_id": ctx["sig_id"], "kind": kind,
            "channel_id": ctx["channel_id"], "channel": ctx["channel"], "strategy": strategy,
            "asset": p["po_asset"], "direction": p["direction"], "expiry": p["expiry_seconds"],
            "amount": amount, "mg_step": mg_step, "overlap": bool(p.get("overlap")),
            "status": "open", "result": None, "profit": None, "opened_at": iso(), "closed_at": None}


async def overlap_amount(uid: str, p: dict, kind: str, strategy, balance: float):
    q = {"user_id": uid, "signal_id": p["overlap"]["prev_signal_id"], "kind": kind}
    if strategy:
        q["strategy"] = strategy
    prev = await db.trades.find_one(q, {"_id": 0})
    if not prev:
        return None
    return round(min(prev["amount"] * p["overlap"]["multiplier"], balance), 2)


async def wait_source_trades(uid: str, p: dict, kind: str) -> None:
    for _ in range(15):
        if await db.trades.find_one({"user_id": uid, "signal_id": p["overlap"]["prev_signal_id"], "kind": kind}):
            return
        await asyncio.sleep(1)


async def run_virtual(ctx: dict, p: dict, s: dict):
    uid = ctx["uid"]
    po = po_for(uid)
    if p.get("overlap"):
        await wait_source_trades(uid, p, "virtual")
    open_p, src = await prices.get_price(po, p["po_asset"], p["asset"])
    if open_p is None:
        return f"Виртуально: нет цены для {p['asset']}"
    payout = await prices.get_payout(po, p["po_asset"], s["virtual_payout"])
    trades = []
    for st in STRATEGIES:
        acc = await db.virtual_accounts.find_one({"user_id": uid, "strategy": st}, {"_id": 0})
        if p.get("overlap"):
            amount = await overlap_amount(uid, p, "virtual", st, acc["balance"])
        else:
            amount = calc_amount(st, s, acc["balance"], acc["mg_step"])
        if not amount or amount < 1:
            continue
        t = {**base_trade(ctx, p, "virtual", st, amount, acc["mg_step"] if st == "martingale" else None),
             "payout": payout, "open_price": open_p, "close_price": None, "price_source": src, "balance_after": None}
        await db.trades.insert_one(dict(t))
        trades.append(t)
    if not trades:
        return "Виртуально: нет исходных ставок для перекрытия" if p.get("overlap") else None
    await asyncio.sleep(p["expiry_seconds"])
    close_p, _ = await prices.get_price(po, p["po_asset"], p["asset"])
    for t in trades:
        if close_p is None:
            await db.trades.update_one({"id": t["id"]}, {"$set": {"status": "error", "closed_at": iso()}})
            continue
        res = outcome(t["direction"], open_p, close_p)
        profit = round(t["amount"] * payout / 100, 2) if res == "win" else (-t["amount"] if res == "loss" else 0.0)
        upd = {"$inc": {"balance": profit}}
        if not t["overlap"]:
            acc = await db.virtual_accounts.find_one({"user_id": uid, "strategy": t["strategy"]}, {"_id": 0})
            upd["$set"] = {"mg_step": next_mg_step(acc["mg_step"], res, s["mg_max_steps"])}
        elif res == "win":
            upd["$set"] = {"mg_step": 0}
        acc = await db.virtual_accounts.find_one_and_update(
            {"user_id": uid, "strategy": t["strategy"]}, upd, projection={"_id": 0}, return_document=ReturnDocument.AFTER)
        await db.trades.update_one({"id": t["id"]}, {"$set": {
            "close_price": close_p, "status": "closed", "result": res, "profit": profit,
            "balance_after": round(acc["balance"], 2), "closed_at": iso()}})
    return None


async def daily_guard(uid: str, s: dict):
    start = now().replace(hour=0, minute=0, second=0, microsecond=0)
    q = {"user_id": uid, "kind": "pocket", "opened_at": {"$gte": iso(start)}}
    if await db.trades.count_documents(q) >= s["max_trades_per_day"]:
        return "достигнут дневной лимит сделок"
    agg = await db.trades.aggregate([{"$match": {**q, "status": "closed"}},
                                     {"$group": {"_id": None, "p": {"$sum": "$profit"}}}]).to_list(1)
    if agg and agg[0]["p"] <= -s["max_daily_loss"]:
        return "достигнут дневной лимит убытка"
    return None


async def run_real(ctx: dict, p: dict, s: dict):
    uid = ctx["uid"]
    po = po_for(uid)
    if not s["auto_trade"]:
        return "Pocket Option: автоторговля выключена"
    if not ctx["real_enabled"]:
        return "Pocket Option: ставки для этого канала выключены"
    user = await db.users.find_one({"user_id": uid}, {"_id": 0})
    if not access_info(user)["full_access"]:
        return "Pocket Option: нужна подписка"
    if not po.connected:
        return "Pocket Option: не подключен"
    guard = await daily_guard(uid, s)
    if guard:
        return f"Pocket Option: {guard}"
    if p.get("overlap"):
        await wait_source_trades(uid, p, "pocket")
    balance = await po.balance()
    step = s.get("real_mg_step", 0)
    if p.get("overlap"):
        amount = await overlap_amount(uid, p, "pocket", None, balance)
        if not amount:
            return "Pocket Option: нет исходной ставки для перекрытия"
    else:
        amount = calc_amount(s["strategy"], s, balance, step)
    if amount < 1:
        return "Pocket Option: недостаточно средств"
    t = {**base_trade(ctx, p, "pocket", s["strategy"], amount, step if s["strategy"] == "martingale" else None),
         "account": po.account, "po_trade_id": None, "error": None}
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
    await db.trades.update_one({"id": t["id"]}, {"$set": {"status": "closed", "result": res, "profit": profit, "closed_at": iso()}})
    if s["strategy"] == "martingale":
        if not p.get("overlap"):
            await update_settings(uid, {"real_mg_step": next_mg_step(step, res, s["mg_max_steps"])})
        elif res == "win":
            await update_settings(uid, {"real_mg_step": 0})
    return None


async def cleanup_interrupted() -> None:
    await db.trades.update_many({"status": "open"}, {"$set": {"status": "error", "error": "прервано перезапуском сервера", "closed_at": iso()}})
    await db.signals.update_many({"status": {"$in": ["parsing", "waiting", "executing"]}},
                                 {"$set": {"status": "error", "note": "прервано перезапуском сервера"}})
