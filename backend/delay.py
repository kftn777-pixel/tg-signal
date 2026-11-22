"""Delay between the trader's entry (seen on screen) and ours on Pocket Option, and its real effect on each trade."""
import asyncio
import logging
import time
from datetime import datetime, timezone

from db import db

log = logging.getLogger("delay")


def _sec(t) -> float:
    return t / 1000 if t > 1e11 else float(t)


async def price_near(po, asset: str, ts: float, window: int = 120):
    ticks = await asyncio.wait_for(po.client.ticks(asset, window), 8)
    if not ticks:
        return None
    t, p = min(ticks, key=lambda x: abs(_sec(x[0]) - ts))
    return float(p) if abs(_sec(t) - ts) <= 5 else None


def trader_ts(captured: float, t: dict) -> float:
    """When the trader opened: frame time minus what already ran of the expiry (if the countdown was readable)."""
    left, exp = t.get("left"), t.get("expiry")
    if isinstance(left, (int, float)) and exp and 0 < left <= exp:
        return captured - (exp - left)
    return captured


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


async def track(po, trade_id: str, asset: str, direction: str, t_trader: float, t_ours: float, expiry: int, screen_open=None) -> None:
    """Hypothetical copy at the trader's exact moment: entry price at t_trader, exit at t_trader + expiry."""
    d = {"trader_ts": _iso(t_trader), "lag_s": round(t_ours - t_trader, 2)}
    try:
        p0 = float(screen_open) if screen_open else await price_near(po, asset, t_trader)
        wait = t_trader + expiry - time.time()
        if wait > 0:
            await asyncio.sleep(wait + 1)
        p1 = await price_near(po, asset, t_trader + expiry, 60)
        d.update(trader_open=p0, trader_close=p1)
        if p0 and p1:
            d["hyp_result"] = "draw" if p0 == p1 else ("win" if (p1 > p0) == (direction == "call") else "loss")
    except Exception as e:
        d["error"] = str(e)[:120]
        log.info("delay track %s: %s", asset, e)
    await db.trades.update_one({"id": trade_id}, {"$set": {"delay": d}})


def impact(r: dict):
    """Our real P/L minus what the same stake would have made entering at the trader's moment."""
    d = r.get("delay") or {}
    if r.get("status") != "closed" or not d.get("hyp_result") or r.get("amount") is None:
        return None
    pay = float(r.get("payout") or 80) / 100
    hyp = r["amount"] * pay if d["hyp_result"] == "win" else -r["amount"] if d["hyp_result"] == "loss" else 0.0
    return round((r.get("profit") or 0) - hyp, 2)


def summary(rows: list) -> dict:
    lags = [r["delay"]["lag_s"] for r in rows if (r.get("delay") or {}).get("lag_s") is not None]
    done = [r for r in rows if impact(r) is not None]
    return {"n": len(lags), "lag_avg": round(sum(lags) / len(lags), 1) if lags else None, "lag_max": round(max(lags), 1) if lags else None,
            "compared": len(done), "lost": sum(r["delay"]["hyp_result"] == "win" and r["result"] == "loss" for r in done),
            "saved": sum(r["delay"]["hyp_result"] == "loss" and r["result"] == "win" for r in done),
            "impact": round(sum(impact(r) for r in done), 2)}
