"""Special projects, 4th mode «Серии по 10»: enter in probe series of 10; plus → next series right away,
minus → pause (longer the worse the series). Pauses and series per day are tuned on history for max PO profit."""
import asyncio
import time
from datetime import datetime
from itertools import product
from zoneinfo import ZoneInfo

from db import db, get_settings, iso

LEN = 10
TREND_N = 30
PAUSE_LOSS = [0, 5, 10, 15, 30, 45, 60, 90, 120, 180, 240]
PAUSE_WIN = [0, 5, 15, 30]
MAX_DAY = [1, 2, 3, 4, 6, 8, 12, 0]
DEFAULT = {"auto": True, "max_day": 0, "pause_loss": 30, "pause_win": 0}


def outcomes(r: dict):
    """(as trader, reversed) P/L of one trade: real result + mirrored virtual, or the virtual result of a skipped one."""
    if r.get("status") == "closed" and r.get("mirror"):
        real, mir = r.get("profit") or 0, r["mirror"]["profit"]
        return (mir, real) if r.get("reversed") else (real, mir)
    v = r.get("virtual")
    if v and v.get("trader") is not None:
        return v["trader"], v["reverse"]
    return None


def pick(rows: list, thr, pre_ms: int) -> str:
    """Direction rule that earned most on the last 30 trades: as trader / reversed / auto by delay."""
    tot = {"copy": 0.0, "rev": 0.0, "auto": 0.0}
    for r in rows[-TREND_N:]:
        o = outcomes(r)
        if not o:
            continue
        tot["copy"] += o[0]
        tot["rev"] += o[1]
        tot["auto"] += o[1] if thr is not None and (r.get("latency_ms") or 0) >= thr else o[0]
    best = max(tot, key=tot.get)
    if best == "auto":
        return "rev" if thr is not None and pre_ms >= thr else "copy"
    return best


def pause_for(pnl: float, unit: float, base: float) -> float:
    """Minutes to wait after a losing series: base × (1 + 3 × how bad, 0…1)."""
    bad = min(1.0, max(0.0, -pnl / max(unit * LEN, 1e-9)))
    return base * (1 + 3 * bad)


def prepare_rows(rows: list, tz: str, thr=None) -> list:
    """Per usable trade once: time, local day, both outcomes, the direction rule's side and the stake."""
    z, hist, out = ZoneInfo(tz), [], []
    for r in rows:
        o = outcomes(r)
        if not o:
            continue
        t = datetime.fromisoformat(r["opened_at"]).timestamp()
        side = pick(hist, thr, r.get("latency_ms") or 0)
        hist.append(r)
        unit = abs(r.get("amount") or (r.get("virtual") or {}).get("amount") or 1)
        out.append((t, datetime.fromtimestamp(t, z).date(), o[1] if side == "rev" else o[0], unit))
    return out


def simulate(prep: list, pause_loss: float, pause_win: float, max_day: int) -> dict:
    bal = peak = dd = pnl = 0.0
    n = taken = series = today = 0
    until, day = 0.0, None
    for t, d, x, unit in prep:
        if d != day:
            day, today = d, 0
        if t < until:
            continue
        if n == 0:
            if max_day and today >= max_day:
                continue
            today += 1
            series += 1
        bal += x
        pnl += x
        n += 1
        taken += 1
        peak = max(peak, bal)
        dd = max(dd, peak - bal)
        if n >= LEN:
            until = t + 60 * (pause_win if pnl > 0 else pause_for(pnl, unit, pause_loss))
            n, pnl = 0, 0.0
    return {"profit": round(bal, 2), "dd": round(dd, 2), "trades": taken, "series": series}


def tune(rows: list, tz: str, thr=None):
    prep = prepare_rows(rows, tz, thr)
    if len(prep) < 3 * LEN:
        return None
    days = max(1, len({d for _, d, _, _ in prep}))
    best = None
    for pl, pw, md in product(PAUSE_LOSS, PAUSE_WIN, MAX_DAY):
        r = simulate(prep, pl, pw, md)
        key = (r["profit"], -r["dd"])
        if not best or key > best[0]:
            best = (key, {"pause_loss": pl, "pause_win": pw, "max_day": md, **r, "series_per_day": round(r["series"] / days, 1)})
    base = simulate(prep, 0, 0, 0)
    return {**best[1], "base_profit": base["profit"], "n": len(prep), "days": days, "at": iso()}


def cfg(p: dict) -> dict:
    return {**DEFAULT, **(p.get("series") or {})}


def _today(tz: str) -> str:
    return datetime.now(ZoneInfo(tz)).date().isoformat()


async def _state(uid: str, pid: str):
    fresh = await db.projects.find_one({"id": pid}, {"_id": 0, "series": 1, "series_state": 1}) or {}
    tz = (await get_settings(uid))["signal_tz"]
    st = dict(fresh.get("series_state") or {})
    if st.get("day") != _today(tz):
        st.update(day=_today(tz), today=0)
    return cfg(fresh), st, tz


async def gate(uid: str, p: dict) -> str | None:
    """Reason to sit this trade out (pause after a losing series / daily series limit), or None to enter."""
    c, st, tz = await _state(uid, p["id"])
    if st.get("paused_until") and st["paused_until"] > time.time():
        return f"Серии: пауза до {datetime.fromtimestamp(st['paused_until'], ZoneInfo(tz)).strftime('%H:%M')} после минусовой серии"
    if st.get("n", 0) + st.get("open", 0) >= LEN:
        return "Серии: серия из 10 уже набрана — жду закрытия сделок"
    if not st.get("n") and not st.get("open") and c["max_day"] and st.get("today", 0) >= c["max_day"]:
        return f"Серии: лимит {c['max_day']} серий в сутки исчерпан"
    return None


async def opened(uid: str, p: dict) -> None:
    """Order placed: a new series starts if none is running."""
    c, st, tz = await _state(uid, p["id"])
    if not st.get("n") and not st.get("open"):
        st.update(today=st.get("today", 0) + 1, pnl=0.0, n=0, started=time.time())
    st["open"] = st.get("open", 0) + 1
    await db.projects.update_one({"id": p["id"]}, {"$set": {"series_state": st}})


async def on_close(p: dict, profit: float, amount: float) -> None:
    fresh = await db.projects.find_one({"id": p["id"]}, {"_id": 0, "series": 1, "series_state": 1}) or {}
    c, st = cfg(fresh), dict(fresh.get("series_state") or {})
    st["open"] = max(0, st.get("open", 1) - 1)
    st["n"] = st.get("n", 0) + 1
    st["pnl"] = round(st.get("pnl", 0) + (profit or 0), 2)
    if st["n"] >= LEN:
        mins = c["pause_win"] if st["pnl"] > 0 else pause_for(st["pnl"], amount or 1, c["pause_loss"])
        log = (st.get("log") or [])[-49:] + [{"at": iso(), "pnl": st["pnl"], "pause_min": round(mins, 1)}]
        st.update(n=0, pnl=0.0, paused_until=time.time() + mins * 60 if mins else None, log=log)
    await db.projects.update_one({"id": p["id"]}, {"$set": {"series_state": st}})


async def on_error(p: dict) -> None:
    await db.projects.update_one({"id": p["id"], "series_state.open": {"$gt": 0}}, {"$inc": {"series_state.open": -1}})


async def virtual(po, trade_id: str, asset: str, trader_dir: str, exp: int, amount: float, payout: float) -> None:
    """Trade skipped by the series gate: record what as-trader and reversed would have made (PO ticks) — feeds the tuning."""
    import delay
    try:
        t0 = time.time()
        p0 = await delay.price_near(po, asset, t0, 20)
        await asyncio.sleep(exp + 1)
        p1 = await delay.price_near(po, asset, t0 + exp, 30)
        if not (p0 and p1) or p0 == p1:
            return
        win = (p1 > p0) == (trader_dir == "call")
        a, pay = amount or 1, (payout or 80) / 100
        await db.trades.update_one({"id": trade_id}, {"$set": {"virtual": {"trader": round(a * pay if win else -a, 2), "reverse": round(-a if win else a * pay, 2), "amount": a}}})
    except Exception:
        pass


def view(p: dict) -> dict:
    st = p.get("series_state") or {}
    log = st.get("log") or []
    neg = [x["pause_min"] for x in log if x["pnl"] <= 0]
    pos = [x["pause_min"] for x in log if x["pnl"] > 0]
    days = len({x["at"][:10] for x in log}) or 1
    return {**cfg(p), "rec": p.get("series_rec"), "state": {k: st.get(k) for k in ("n", "pnl", "today", "paused_until")},
            "fact": {"series": len(log), "per_day": round(len(log) / days, 1), "pause_neg_avg": round(sum(neg) / len(neg), 1) if neg else None,
                     "pause_pos_avg": round(sum(pos) / len(pos), 1) if pos else None, "last": log[-5:]}}


async def autotune(uid: str, pid: str = None) -> None:
    from special import _thr_cache
    tz = (await get_settings(uid))["signal_tz"]
    for p in await db.projects.find({"user_id": uid, **({"id": pid} if pid else {})}, {"_id": 0, "id": 1, "series": 1}).to_list(50):
        rows = await db.trades.find({"user_id": uid, "project_id": p["id"]}, {"_id": 0}).sort("opened_at", 1).to_list(5000)
        rec = await asyncio.to_thread(tune, rows, tz, _thr_cache.get(p["id"]))
        upd = {"series_rec": rec}
        if rec and cfg(p)["auto"]:
            upd["series"] = {**cfg(p), "pause_loss": rec["pause_loss"], "pause_win": rec["pause_win"], "max_day": rec["max_day"]}
        await db.projects.update_one({"id": p["id"]}, {"$set": upd})
