"""«Сигнал заранее» для спецпроектов и YouTube: трейдер объявляет время + направление + экспирацию (голосом или на экране)
→ спецпроект входит ровно в объявленную минуту; YouTube заранее готовит пару к этой минуте (вход всё равно по экрану)."""
import asyncio
import logging
import time
from collections import deque
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from db import db, get_settings, iso

log = logging.getLogger("ahead_live")
CTX: dict = {}
PLANNED: dict = {}
LEAD = 0.25


SEEN: dict = {}


def fresh_text(key: str, text: str) -> bool:
    """Screen announcements stay visible for many frames — read each text once per 10 min."""
    t, k = time.time(), (key, " ".join(text.lower().split()))
    if t - SEEN.get(k, 0) < 600:
        return False
    SEEN[k] = t
    return True


def ctx_text(key: str) -> str:
    return "\n".join(CTX.get(key, []))


def ctx_add(key: str, text: str) -> None:
    CTX.setdefault(key, deque(maxlen=8)).append(f"[{time.strftime('%H:%M:%S', time.gmtime())} UTC] {text[:300]}")


def entry_ts(hhmm: str, tz: str) -> float | None:
    """Epoch of the announced minute (today, or tomorrow just after midnight); None if not within the next 30 min."""
    now = datetime.now(ZoneInfo(tz))
    h, m = map(int, hhmm.split(":")[:2])
    t = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if (t - now).total_seconds() < -43200:
        t += timedelta(days=1)
    d = (t - now).total_seconds()
    return t.timestamp() if -2 <= d <= 1800 else None


def _key(scope: str, asset, direction: str, ts: float) -> tuple:
    return scope, asset, direction, int(ts // 60)


def planned_match(scope: str, asset: str, direction: str, within: float = 90) -> bool:
    """True when the screen shows a trade we already entered from the announcement (no double entry)."""
    t = time.time()
    return any(k[0] == scope and k[2] == direction and (k[1] in (None, asset)) and abs(v - t) < within for k, v in PLANNED.items())


async def _log(uid: str, scope: str, title: str, sp: dict, at: float, source: str, status: str, note: str) -> str:
    import uuid
    sid = str(uuid.uuid4())
    await db.signals.insert_one({"id": sid, "user_id": uid, "text": f"[заранее · {source}] {sp.get('asset') or ''} {sp['direction']} {sp['time']} {sp.get('expiry', 60)}с",
                                 "channel": title, "channel_id": scope, "source": "ahead", "origin": source, "ahead": True,
                                 "received_at": iso(), "status": status, "note": note,
                                 "parsed": {"is_signal": True, "asset": sp.get("asset"), "direction": sp["direction"], "expiry_seconds": sp.get("expiry", 60),
                                            "entry_time": sp["time"], "entry_ts": at}})
    return sid


async def _read(uid: str, key: str, text: str, tz: str):
    import ahead
    ctx = ctx_text(key)
    ctx_add(key, text)
    sp = await ahead.parse(text, ctx, tz)
    if not sp or sp.get("type") != "open" or sp.get("direction") not in ("call", "put") or not sp.get("time"):
        return None
    return sp


async def special_text(uid: str, p: dict, text: str, source: str, last_asset: tuple | None) -> dict | None:
    """Voice transcript / on-screen announcement of a special-project trader → scheduled copy at the announced minute."""
    s = await get_settings(uid)
    sp = await _read(uid, f"proj:{p['id']}", text, s["signal_tz"])
    if not sp:
        return None
    asset, otc = (sp["asset"], sp.get("otc", False)) if sp.get("asset") else (last_asset or (None, False))
    if not asset:
        await _log(uid, f"proj:{p['id']}", p["name"], sp, 0, source, "ignored", "Заранее: пара не названа и не видна на экране")
        return None
    return await schedule_special(uid, p, {**sp, "asset": asset, "otc": otc}, source)


async def schedule_special(uid: str, p: dict, sp: dict, source: str) -> dict | None:
    s = await get_settings(uid)
    at = entry_ts(sp["time"], s["signal_tz"])
    k = _key(f"proj:{p['id']}", sp["asset"], sp["direction"], at or 0)
    if not at or k in PLANNED:
        return None
    PLANNED[k] = at
    note = f"Заранее ({'голос' if source == 'voice' else 'экран'}): вход ровно в {sp['time']}:00, {sp.get('expiry', 60)} с"
    await _log(uid, f"proj:{p['id']}", p["name"], sp, at, source, "scheduled", note)
    asyncio.create_task(_fire_special(uid, p["id"], sp, at))
    return {"time": sp["time"], "asset": sp["asset"], "direction": sp["direction"], "expiry": sp.get("expiry", 60)}


async def _fire_special(uid: str, pid: str, sp: dict, at: float) -> None:
    import special
    await asyncio.sleep(max(0, at - time.time() - LEAD))
    p = await db.projects.find_one({"id": pid, "user_id": uid}, {"_id": 0})
    if not p or not p.get("enabled") or not p.get("ahead"):
        return
    t = {"asset": sp["asset"], "otc": bool(sp.get("otc")), "direction": sp["direction"], "amount": None,
         "expiry": int(sp.get("expiry") or 60), "ahead": True}
    await special.copy_trade(uid, p, t, time.time(), special._trader_bal.get(pid))


async def yt_text(uid: str, ch: dict, text: str, source: str) -> dict | None:
    """YouTube: announced trade → preparation timed to the announced minute; entry still needs the trader's screen."""
    s = await get_settings(uid)
    sp = await _read(uid, f"yt:{ch['id']}", text, s["signal_tz"])
    if not sp:
        return None
    at = entry_ts(sp["time"], s["signal_tz"])
    k = _key(f"yt:{ch['id']}", sp.get("asset"), sp["direction"], at or 0)
    if not at or k in PLANNED:
        return None
    PLANNED[k] = at
    await _log(uid, ch["id"], ch.get("title") or ch["id"], sp, at, source, "prepared",
               f"Заранее ({'голос' if source == 'voice' else 'экран'}): готовлю {sp.get('asset') or 'текущую пару'} к {sp['time']}:00 — вход по экрану трейдера")
    asyncio.create_task(_fire_yt(uid, ch, sp, at))
    return sp


async def _fire_yt(uid: str, ch: dict, sp: dict, at: float) -> None:
    import prep
    from engine import alias_asset
    await asyncio.sleep(max(0, at - time.time() - 5))
    a = alias_asset(sp["asset"]) if sp.get("asset") else None
    sess = None if a else await db.channel_sessions.find_one({"user_id": uid, "channel_key": str(ch.get("merge_with") or ch["id"])}, {"_id": 0})
    if not a and sess:
        a, sp["otc"] = sess.get("asset"), sess.get("otc")
    if not a:
        return
    prep.prepare(uid, ch["id"], a, a + ("_otc" if sp.get("otc") else ""), sp["direction"], int(sp.get("expiry") or 60), "ahead",
                 f"заранее {sp['time']}")


def gc() -> None:
    t = time.time()
    for k in [k for k, v in PLANNED.items() if t - v > 600]:
        PLANNED.pop(k, None)
    for k in [k for k, v in SEEN.items() if t - v > 600]:
        SEEN.pop(k, None)
