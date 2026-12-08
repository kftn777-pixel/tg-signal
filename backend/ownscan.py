"""Policy and persistent deduplication for the existing real-time market scanner."""
import asyncio
import time
import uuid
from datetime import timedelta
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from db import db, get_settings, iso, now


def history_allowed(d, combo):
    if not d.get("wr_filter", True):
        return True
    h = ((d.get("history") or {}).get("combos") or {}).get(combo, {})
    return h.get("n", 0) >= 5 and h.get("wr") is not None and h["wr"] > float(d.get("min_wr", 55))


async def publish_once(uid, d, asset, tf, candles, status):
    from ownsig import fire
    if not candles:
        return False
    candle_time = candles[-1].get("time")
    if candle_time is None:
        return False
    key = f"{uid}:{d['id']}:{asset}:{tf}:{int(candle_time)}"
    try:
        await db.own_fires.insert_one({"_id": key, "user_id": uid, "signal_id": d["id"], "at": iso(), "status": "claimed"})
    except DuplicateKeyError:
        return False
    try:
        await fire(uid, d, asset, tf, candles, status)
        await db.own_fires.update_one({"_id": key}, {"$set": {"status": "sent"}})
    except Exception:
        # Uncertain delivery is not retried automatically: it may already have entered the trade pipeline.
        await db.own_fires.update_one({"_id": key}, {"$set": {"status": "uncertain"}})
        raise
    return True


async def scan_user(uid, sigs):
    import ownsig
    import candle_rules as cr
    import focus
    from hub import po_for
    token = str(uuid.uuid4())
    stamp = iso()
    try:
        claim = await db.own_scan_locks.find_one_and_update(
            {"_id": uid, "$or": [{"until": {"$lte": stamp}}, {"until": {"$exists": False}}]},
            {"$set": {"until": iso(now() + timedelta(minutes=6)), "token": token}}, upsert=True,
            return_document=ReturnDocument.AFTER, projection={"_id": 0})
    except DuplicateKeyError:
        return
    if not claim:
        return
    try:
        due = []
        for d in sigs:
            if d.get("active") and (d.get("next_check_at") or "") <= stamp and not await focus.blocks(uid, ownsig._cid(d["id"])):
                due.append(d)
        if not due:
            return
        po = po_for(uid)
        for d in due:
            await db.own_signals.update_one({"user_id": uid, "id": d["id"]}, {"$set": {
                "last_checked_at": stamp, "next_check_at": iso(now() + timedelta(seconds=d.get("check_interval_sec", 60))),
                "scan": {"state": "checking", "at": stamp}}})
        if not po.connected:
            for d in due:
                await _status(uid, d, "waiting_connection", "Pocket Option не подключён — нет свечей")
            return
        assets = await ownsig._assets(po)
        data, errors = {}, []
        for tf in sorted({t for d in due for t in (d.get("timeframes") or ownsig.TFS)}):
            try:
                data[tf] = await ownsig._candles(po, assets, tf, 80)
            except Exception as e:
                errors.append(f"M{tf // 60}: {type(e).__name__}")
        for original in due:
            # Settings may have changed during slow candle downloads.
            d = await db.own_signals.find_one({"user_id": uid, "id": original["id"]}, {"_id": 0})
            if not d or not d.get("active") or await focus.blocks(uid, ownsig._cid(d["id"])):
                continue
            combos = await ownsig.combo_stats(uid, d["id"], d.get("history"))
            matches, filtered, sent, checked = 0, 0, 0, 0
            for tf in d.get("timeframes") or ownsig.TFS:
                for asset, candles in data.get(tf, {}).items():
                    checked += 1
                    if time.gmtime().tm_hour in (d["rules"].get("skip_hours_utc") or []):
                        continue
                    if not cr.match(candles, d["rules"]):
                        continue
                    matches += 1
                    combo = f"{asset}|{tf}"
                    if not history_allowed(d, combo):
                        filtered += 1
                        continue
                    # With history filtering enabled, a verified qualifying history is sufficient for PO eligibility.
                    status = "winner" if d.get("wr_filter", True) else combos.get(combo, {}).get("status", "explore")
                    sent += int(await publish_once(uid, d, asset, tf, candles, status))
            history = d.get("history") or {}
            waiting = d.get("wr_filter", True) and not history.get("combos")
            state = "waiting_history" if waiting else "sent" if sent else "filtered" if filtered else "no_match"
            note = "Нет проверенной истории: сигналы не отправляются" if waiting else ""
            if errors:
                state, note = "error", "Не все свечи получены: " + "; ".join(errors)
            elif not checked:
                state, note = "waiting_candles", "Нет закрытых свечей доступных пар"
            await _status(uid, d, state, note, checked=checked, matches=matches, filtered=filtered, sent=sent)
    except Exception as e:
        for d in locals().get("due", []):
            await _status(uid, d, "error", f"Ошибка проверки: {type(e).__name__}")
    finally:
        await db.own_scan_locks.update_one({"_id": uid, "token": token}, {"$set": {"until": iso()}})


async def _status(uid, d, state, note, **counts):
    await db.own_signals.update_one({"user_id": uid, "id": d["id"]}, {"$set": {
        "scan": {"state": state, "note": note, "at": iso(), **counts}}})