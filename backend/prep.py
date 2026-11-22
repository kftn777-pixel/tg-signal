"""YouTube: voice / chat / learned phrases only PREPARE a trade; it is opened when the trader's new trade appears on screen."""
import asyncio
import re
import time
from collections import Counter, defaultdict, deque

from pymongo import UpdateOne

from db import db

PREP: dict = {}
RECENT: dict = defaultdict(lambda: deque(maxlen=60))
_LEARNED: dict = {}
WINDOW = 90
_N = 0
STOP = {"и", "в", "на", "не", "что", "это", "а", "я", "ну", "вот", "так", "как", "по", "с", "у", "мы", "вы", "он", "то", "да", "the", "a", "to", "and"}


def grams(text: str) -> set:
    w = [x for x in re.findall(r"[a-zа-яё0-9]+", text.lower()) if len(x) > 1]
    out = set()
    for n in (2, 3):
        for i in range(len(w) - n + 1):
            g = w[i:i + n]
            if not all(x in STOP for x in g):
                out.add(" ".join(g))
    return out


async def prewarm(uid: str, po_asset: str) -> None:
    from hub import po_for
    po = po_for(uid)
    if not po.connected or not po_asset:
        return
    try:
        await asyncio.wait_for(asyncio.gather(po.payout(po_asset), po.last_price(po_asset)), 5)
    except Exception:
        pass


def prepare(uid: str, cid: str, asset, po_asset, direction, expiry, origin: str, phrase: str = None) -> dict:
    x = {"asset": asset, "po_asset": po_asset, "direction": direction, "expiry": expiry, "ts": time.time(), "origin": origin, "phrase": phrase}
    PREP[(uid, str(cid))] = x
    asyncio.create_task(prewarm(uid, po_asset))
    return x


def confirm(uid: str, cid: str, direction: str):
    """Pending preparation for this channel (≤120 s old); returned and cleared when the screen confirms."""
    x = PREP.get((uid, str(cid)))
    if not x or time.time() - x["ts"] > 120:
        return None
    PREP.pop((uid, str(cid)), None)
    return {**x, "lead_s": round(time.time() - x["ts"], 1), "same_dir": x.get("direction") in (None, direction)}


def current(uid: str, cid: str):
    x = PREP.get((uid, str(cid)))
    return {**x, "age_s": round(time.time() - x["ts"], 1)} if x and time.time() - x["ts"] <= 120 else None


async def _learned(uid: str, cid: str) -> list:
    k = (uid, str(cid))
    t, rows = _LEARNED.get(k, (0, []))
    if time.time() - t > 300:
        rows = await db.phrases.find({"user_id": uid, "channel_id": str(cid), "hits": {"$gte": 3}}, {"_id": 0}).to_list(500)
        rows = [r for r in rows if r["hits"] / max(r.get("seen", 1), 1) >= 0.25]
        _LEARNED[k] = (time.time(), rows)
    return rows


async def observe(uid: str, cid: str, text: str) -> None:
    """Every voice chunk: count phrases, remember them for 90 s, and prepare when a learned pre-trade phrase is heard."""
    g = grams(text)
    if not g:
        return
    RECENT[(uid, str(cid))].append((time.time(), g))
    global _N
    _N += 1
    if _N % 500 == 0:
        await db.phrases.delete_many({"user_id": uid, "channel_id": str(cid), "hits": {"$exists": False}, "seen": {"$lt": 3}})
    await db.phrases.bulk_write([UpdateOne({"user_id": uid, "channel_id": str(cid), "phrase": p}, {"$inc": {"seen": 1}}, upsert=True) for p in g], ordered=False)
    hit = [r for r in await _learned(uid, cid) if r["phrase"] in g]
    if not hit:
        return
    best = max(hit, key=lambda r: r["hits"] / max(r["seen"], 1))
    c, pt = best.get("dir_call", 0), best.get("dir_put", 0)
    direction = "call" if c > pt * 1.5 else "put" if pt > c * 1.5 else None
    sess = await db.channel_sessions.find_one({"user_id": uid, "channel_key": str(cid)}, {"_id": 0, "asset": 1, "otc": 1}) or {}
    a = sess.get("asset")
    po_asset = (a + ("_otc" if sess.get("otc") else "")) if a else None
    if not current(uid, cid):
        prepare(uid, cid, a, po_asset, direction, None, "phrase", best["phrase"])


async def on_confirm(uid: str, cid: str, direction: str) -> None:
    """Screen showed a new trade: phrases heard in the previous 90 s get a hit (and the trade direction)."""
    t = time.time()
    g = Counter()
    for ts, gs in RECENT[(uid, str(cid))]:
        if t - ts <= WINDOW:
            g.update(gs)
    if not g:
        return
    d = "dir_call" if direction == "call" else "dir_put"
    await db.phrases.bulk_write([UpdateOne({"user_id": uid, "channel_id": str(cid), "phrase": p}, {"$inc": {"hits": 1, d: 1}}, upsert=True) for p in set(g)], ordered=False)
    _LEARNED.pop((uid, str(cid)), None)


async def top(uid: str, cid: str, limit: int = 30) -> list:
    rows = await db.phrases.find({"user_id": uid, "channel_id": str(cid), "hits": {"$gte": 2}}, {"_id": 0, "user_id": 0}).to_list(3000)
    for r in rows:
        r["precision"] = round(r["hits"] / max(r.get("seen", 1), 1) * 100, 1)
        r["active"] = r["hits"] >= 3 and r["precision"] >= 25
    return sorted(rows, key=lambda r: (-r["active"], -r["precision"], -r["hits"]))[:limit]
