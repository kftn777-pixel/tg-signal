import time
from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, Query, HTTPException
from db import db, get_settings, now, iso
from auth import get_current_user

router = APIRouter(prefix="/api")
IDLE_MIN = 90


def _cid(raw: str):
    if str(raw).startswith("yt:"):
        return raw
    try:
        return int(raw)
    except ValueError:
        raise HTTPException(400, "Неверный идентификатор канала")


async def _trades_by_signal(uid: str, ids: list) -> dict:
    out = {}
    async for t in db.trades.find({"user_id": uid, "signal_id": {"$in": ids}, "$or": [{"kind": "pocket"}, {"strategy": "fixed"}]},
                                  {"_id": 0, "signal_id": 1, "kind": 1, "result": 1, "profit": 1, "status": 1, "amount": 1}):
        out.setdefault(t["signal_id"], {})[t["kind"]] = t
    return out


def _kind(sig: dict) -> str:
    p = sig.get("parsed") or {}
    if p.get("report"):
        return "report"
    if p.get("is_signal"):
        return "trade"
    return ((p.get("session") or {}).get("type")) or "other"


@router.get("/sessions")
async def sessions(limit: int = Query(15, ge=1, le=100), channel_id: Optional[str] = None, u: dict = Depends(get_current_user)):
    uid = u["user_id"]
    q = {"user_id": uid, **({"channel_key": channel_id} if channel_id else {})}
    logs = await db.session_log.find(q, {"_id": 0}).sort("started_at", -1).limit(limit).to_list(limit)
    sigs = await db.signals.find({"user_id": uid, "session_id": {"$in": [x["id"] for x in logs]}},
                                 {"_id": 0, "id": 1, "session_id": 1, "received_at": 1, "text": 1, "parsed": 1, "status": 1,
                                  "note": 1, "origin": 1, "trader_result": 1}).sort("received_at", 1).to_list(5000)
    trades = await _trades_by_signal(uid, [x["id"] for x in sigs])
    out = []
    for lg in logs:
        evs = []
        for sg in (x for x in sigs if x["session_id"] == lg["id"]):
            p, tr = sg.get("parsed") or {}, trades.get(sg["id"], {})
            v, po = tr.get("virtual") or {}, tr.get("pocket") or {}
            evs.append({"id": sg["id"], "time": sg["received_at"], "kind": _kind(sg), "text": sg["text"][:140], "status": sg["status"],
                        "note": sg.get("note"), "origin": sg.get("origin") or "text", "direction": p.get("direction"),
                        "overlap": (p.get("overlap") or {}).get("depth", 0), "result": v.get("result"), "profit": v.get("profit"),
                        "trade_status": v.get("status") or ("error" if sg["status"] == "error" else None),
                        "pocket_result": po.get("result"), "pocket_profit": po.get("profit"), "trader_result": sg.get("trader_result")})
        tds = [e for e in evs if e["kind"] == "trade" and e["trade_status"] != "error"]
        last = evs[-1]["time"] if evs else lg["started_at"]
        ended, reason = lg.get("ended_at"), lg.get("end_reason")
        if not ended and datetime.fromisoformat(last) < now() - timedelta(minutes=IDLE_MIN):
            ended, reason = last, "тишина в канале"
        pv = round(sum(e["profit"] or 0 for e in tds), 2)
        out.append({**lg, "ended_at": ended, "end_reason": reason, "active": not ended, "events": evs,
                    "summary": {"trades": len(tds), "wins": sum(e["result"] == "win" for e in tds), "losses": sum(e["result"] == "loss" for e in tds),
                                "overlaps": sum(1 for e in tds if e["overlap"]), "series": sum(1 for e in tds if not e["overlap"]),
                                "profit": pv, "pocket_profit": round(sum(e["pocket_profit"] or 0 for e in tds), 2),
                                "result": "плюс" if pv > 0 else "минус" if pv < 0 else "ноль"}})
    return out


@router.get("/compare")
async def compare(days: int = Query(30, ge=1, le=365), u: dict = Depends(get_current_user)):
    uid = u["user_id"]
    sigs = await db.signals.find({"user_id": uid, "trader_result": {"$exists": True}, "received_at": {"$gte": iso(now() - timedelta(days=days))}},
                                 {"_id": 0, "id": 1, "channel": 1, "channel_id": 1, "received_at": 1, "parsed": 1, "trader_result": 1}
                                 ).sort("received_at", -1).to_list(3000)
    trades = await _trades_by_signal(uid, [x["id"] for x in sigs])
    by, rows = {}, []
    for sg in sigs:
        tr, p = sg["trader_result"], sg.get("parsed") or {}
        bot = ((trades.get(sg["id"]) or {}).get("virtual") or {}).get("result")
        depth = (p.get("overlap") or {}).get("depth", 0)
        match = None if bot not in ("win", "loss") else bot == tr["result"] and (tr.get("stage") is None or tr["stage"] == depth)
        rows.append({"time": sg["received_at"], "channel": sg["channel"], "channel_id": sg["channel_id"], "asset": p.get("asset"),
                     "direction": p.get("direction"), "depth": depth, "trader": tr["result"], "stage": tr.get("stage"),
                     "trader_text": tr.get("text"), "bot": bot,
                     "pocket": ((trades.get(sg["id"]) or {}).get("pocket") or {}).get("result"), "match": match})
        c = by.setdefault(sg["channel_id"], {"channel_id": sg["channel_id"], "title": sg["channel"], "reports": 0, "matched": 0,
                                             "mismatched": 0, "pending": 0, "trader_wins": 0, "bot_wins": 0})
        c["reports"] += 1
        c["trader_wins"] += tr["result"] == "win"
        c["bot_wins"] += bot == "win"
        c["matched" if match else "pending" if match is None else "mismatched"] += 1
    chans = []
    for c in by.values():
        decided = c["matched"] + c["mismatched"]
        chans.append({**c, "match_rate": round(c["matched"] / decided * 100, 1) if decided else None,
                      "trader_wr": round(c["trader_wins"] / c["reports"] * 100, 1),
                      "bot_wr": round(c["bot_wins"] / decided * 100, 1) if decided else None})
    return {"channels": chans, "mismatches": [r for r in rows if r["match"] is False][:30], "recent": rows[:30]}


_act: dict = {}


async def activity(cid, tz: str) -> dict:
    hit = _act.get((cid, tz))
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    rows = await db.signals.find({"channel_id": cid, "received_at": {"$gte": iso(now() - timedelta(days=14))},
                                  "$or": [{"parsed.is_signal": True}, {"parsed.session.type": "pair"}]},
                                 {"_id": 0, "received_at": 1, "user_id": 1}).to_list(20000)
    z = ZoneInfo(tz)
    hist, hdays, days, seen = [0] * 24, [set() for _ in range(24)], set(), set()
    for r in rows:
        d = datetime.fromisoformat(r["received_at"]).astimezone(z)
        k = d.strftime("%Y%m%d%H%M")
        if k in seen:
            continue
        seen.add(k)
        hist[d.hour] += 1
        hdays[d.hour].add(d.date())
        days.add(d.date())
    need = 2 if len(days) >= 3 else 1
    res = {"hist": hist, "active_hours": [h for h in range(24) if len(hdays[h]) >= need], "days": len(days), "signals": len(seen)}
    _act[(cid, tz)] = (time.time(), res)
    return res


async def session_live(uid: str, ch: dict) -> bool:
    sess = await db.channel_sessions.find_one({"user_id": uid, "channel_key": str(ch.get("merge_with") or ch["id"])}, {"_id": 0, "asset": 1, "updated_at": 1})
    return bool(sess and sess.get("asset") and sess.get("updated_at") and datetime.fromisoformat(sess["updated_at"]) > now() - timedelta(minutes=30))


async def schedule_block(uid: str, ch: dict, s: dict):
    mode = ch.get("schedule") or "always"
    if mode == "always":
        return None
    hour = datetime.now(ZoneInfo(s["signal_tz"])).hour
    if mode == "custom":
        return None if hour in (ch.get("hours") or []) else "вне выбранных часов торговли канала"
    act = await activity(ch["id"], s["signal_tz"])
    if act["signals"] < 5 or hour in act["active_hours"] or await session_live(uid, ch):
        return None
    return "канал сейчас вне своего обычного времени торговли"


@router.get("/channels/activity")
async def channel_activity(channel_id: str, u: dict = Depends(get_current_user)):
    s = await get_settings(u["user_id"])
    cid = _cid(channel_id)
    ch = next((c for c in s["tg_channels"] + s.get("yt_channels", []) if c["id"] == cid), None) or {"id": cid}
    act = await activity(cid, s["signal_tz"])
    block = await schedule_block(u["user_id"], ch, s)
    return {**act, "schedule": ch.get("schedule") or "always", "hours": ch.get("hours") or [], "tz": s["signal_tz"],
            "session_live": await session_live(u["user_id"], ch), "trading_now": block is None, "reason": block}
