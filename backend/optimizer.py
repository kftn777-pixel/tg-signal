from itertools import product
from datetime import datetime
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field
from typing import Optional
from db import db, get_settings, update_settings
from auth import get_current_user

router = APIRouter(prefix="/api/optimizer")

START = 50000.0
GRID = {
    "pct": [0.5, 1, 2, 3, 5],
    "mult": [1.0, 1.5, 2.0, 2.2, 2.5],
    "steps": [0, 1, 2, 3, 4],
    "stop": [5, 10, 20, 30],
    "streak": [3, 4, 5, 6, 8],
}


BLOCK_H = [1, 2, 4, 8, 12, 24]


def _ts(x) -> float:
    return datetime.fromisoformat(x).timestamp()


def simulate(outs: list, payout: float, pct: float, mult: float, steps: int, stop: float, streak_lim: int, block_h=None) -> dict:
    bal, peak, dd, step, streak, day, day_pnl, halted, n = START, START, 0.0, 0, 0, None, 0.0, False, 0
    day_start, until = START, 0.0
    for d, res, *rest in outs:
        ts = _ts(rest[0]) if block_h and rest else None
        if d != day:
            day, day_pnl, halted, day_start = d, 0.0, False, bal
            if not ts:
                streak = 0
        if ts and ts < until:
            continue
        if halted or bal < 1:
            continue
        stake = min(bal, bal * pct / 100 * (mult ** step if mult > 1 else 1))
        n += 1
        if res == "win":
            pnl, step, streak = stake * payout, 0, 0
        elif res == "loss":
            pnl, streak = -stake, streak + 1
            step = step + 1 if mult > 1 and step < steps else 0
        else:
            pnl = 0.0
        bal += pnl
        day_pnl += pnl
        peak = max(peak, bal)
        dd = max(dd, (peak - bal) / peak * 100)
        if day_pnl <= -day_start * stop / 100:
            halted = True
        if streak >= streak_lim:
            if ts:
                until, streak = ts + block_h * 3600, 0
            else:
                halted = True
    return {"profit": round(bal - START, 2), "roi": round((bal - START) / START * 100, 2), "max_dd": round(dd, 2), "trades": n}


def max_loss_streak(outs: list) -> int:
    best = cur = 0
    for _, r, *_ in outs:
        cur = cur + 1 if r == "loss" else 0
        best = max(best, cur)
    return best


def optimize(outs: list, payout: float):
    best = None
    short = len(outs) < 30
    for pct, mult, steps, stop, streak in product(*GRID.values()):
        if mult == 1.0 and steps:
            continue
        if short and (pct > 2 or mult > 2.0 or steps > 2):
            continue
        r = simulate(outs, payout, pct, mult, steps, stop, streak)
        if r["max_dd"] > 35:
            continue
        score = r["profit"] / (1 + r["max_dd"] / 10)
        if not best or score > best[0]:
            best = (score, {"pct": pct, "mult": mult, "steps": steps, "stop": stop, "streak": streak}, r)
    return tune_block(outs, payout, best) if best else None


def tune_block(outs: list, payout: float, best: tuple) -> tuple:
    """Pick how many hours to block all channels after the loss streak, for the best found parameters."""
    _, p, _ = best
    top = None
    for h in BLOCK_H:
        r = simulate(outs, payout, p["pct"], p["mult"], p["steps"], p["stop"], p["streak"], h)
        score = r["profit"] / (1 + r["max_dd"] / 10)
        if r["max_dd"] <= 35 and (not top or score > top[0]):
            top = (score, {**p, "block_h": h}, r)
    return top or (best[0], {**p, "block_h": 24}, best[2])


async def channel_outcomes(chan_id) -> tuple:
    rows = await db.trades.find({"kind": "virtual", "strategy": "fixed", "channel_id": chan_id, "status": "closed"},
                                {"_id": 0, "opened_at": 1, "asset": 1, "direction": 1, "result": 1, "payout": 1, "overlap": 1}).sort("opened_at", 1).to_list(20000)
    seen, outs, pays, overlaps = set(), [], [], 0
    for r in rows:
        key = (r["opened_at"][:18], r["asset"], r["direction"])
        if key in seen:
            continue
        seen.add(key)
        outs.append((r["opened_at"][:10], r["result"], r["opened_at"], bool(r.get("overlap"))))
        pays.append(r.get("payout") or 85)
        overlaps += 1 if r.get("overlap") else 0
    return outs, (sum(pays) / len(pays) / 100 if pays else 0.85), overlaps


AD_WR = [0, 30, 35, 40, 45, 50, 55]
AD_N = [10, 15, 20, 30, 40, 50]


def disable_pnl(outs: list, payout: float, wr: float, n: int) -> list:
    """(ts, pnl) of $1 fixed trades a channel takes until its rolling WR over the last n signals drops below wr (then it is switched off)."""
    out, last = [], []
    for _, res, *rest in outs:
        if res not in ("win", "loss"):
            continue
        out.append((rest[0] if rest else "", payout if res == "win" else -1.0))
        if len(rest) > 1 and rest[1]:
            continue
        last.append(res == "win")
        if wr and len(last) >= n and sum(last[-n:]) / n * 100 < wr:
            break
    return out


def stability(pnls: list) -> dict:
    """Profit, max drawdown and straightness (R²) of the equity curve."""
    eq, bal, peak, dd = [], 0.0, 0.0, 0.0
    for _, x in sorted(pnls, key=lambda t: t[0]):
        bal += x
        peak = max(peak, bal)
        dd = max(dd, peak - bal)
        eq.append(bal)
    k = len(eq)
    if k < 3:
        return {"profit": round(bal, 2), "dd": round(dd, 2), "r2": 0.0, "trades": k, "score": 0.0}
    mx, my = (k - 1) / 2, sum(eq) / k
    sxy = sum((i - mx) * (y - my) for i, y in enumerate(eq))
    sxx = sum((i - mx) ** 2 for i in range(k))
    syy = sum((y - my) ** 2 for y in eq) or 1e-9
    r2 = (sxy * sxy / (sxx * syy)) if sxy > 0 else 0.0
    score = bal * r2 / (1 + dd) if bal > 0 else bal / (1 + dd)
    return {"profit": round(bal, 2), "dd": round(dd, 2), "r2": round(r2, 3), "trades": k, "score": score}


def tune_disable(chans: list) -> Optional[dict]:
    """chans = [(outs, payout)]; best (wr, n) for the most stable combined profit growth. None when history < 30."""
    if sum(sum(o[1] in ("win", "loss") for o in outs) for outs, _ in chans) < 30:
        return None
    base = stability([x for outs, pay in chans for x in disable_pnl(outs, pay, 0, 1)])
    best = None
    for wr, n in product(AD_WR, AD_N):
        if wr == 0 and n != AD_N[0]:
            continue
        r = stability([x for outs, pay in chans for x in disable_pnl(outs, pay, wr, n)])
        if not best or r["score"] > best["score"] + 1e-9:
            best = {**r, "wr": wr, "n": n}
    best["base_profit"], best["base_dd"], best["base_r2"] = base["profit"], base["dd"], base["r2"]
    return best


def to_preset(p: dict, uses_overlaps: bool) -> dict:
    mg = p["mult"] > 1 and p["steps"] > 0
    preset = {"percent": p["pct"], "mg_multiplier": p["mult"] if mg else 2.0, "max_loss_streak": p["streak"], "daily_stop_pct": p["stop"], "loss_block_hours": p.get("block_h", 24)}
    if mg and uses_overlaps:
        preset.update(strategy="percent", max_overlaps=p["steps"])
    elif mg:
        preset.update(strategy="martingale", mg_base_pct=p["pct"], mg_max_steps=p["steps"], max_overlaps=0)
    else:
        preset.update(strategy="percent", max_overlaps=0)
    return preset


@router.get("")
async def recommendations(u: dict = Depends(get_current_user)):
    s = await get_settings(u["user_id"])
    out = []
    for ch in s["tg_channels"] + s.get("yt_channels", []) + s.get("own_channels", []):
        outs, payout, overlaps = await channel_outcomes(ch["id"])
        decided = [o for o in outs if o[1] in ("win", "loss")]
        wins = sum(1 for o in decided if o[1] == "win")
        item = {"channel_id": ch["id"], "title": ch["title"], "kind": "youtube" if str(ch["id"]).startswith("yt:") else "own" if str(ch["id"]).startswith("own:") else "telegram",
                "history": len(outs), "winrate": round(wins / len(decided) * 100, 1) if decided else 0.0,
                "max_loss_streak": max_loss_streak(outs), "payout": round(payout * 100), "preset": ch.get("preset"),
                "preset_enabled": bool(ch.get("preset_enabled")), "recommendation": None, "short_history": len(outs) < 30}
        if len(decided) >= 5:
            best = optimize(outs, payout)
            if best:
                _, p, r = best
                item["recommendation"] = {"params": p, "result": r, "preset": to_preset(p, overlaps > 0)}
                ad = tune_disable([(outs, payout)])
                if ad:
                    item["recommendation"]["disable"] = ad
                    item["recommendation"]["preset"].update(auto_disable_wr=ad["wr"], auto_disable_min=ad["n"])
            item["baseline"] = simulate(outs, payout, 1, 1.0, 0, 100, 10 ** 6)
        out.append(item)
    return out


class ApplyIn(BaseModel):
    channel_id: str
    enabled: bool
    preset: Optional[dict] = None


@router.post("/apply")
async def apply(body: ApplyIn, u: dict = Depends(get_current_user)):
    uid = u["user_id"]
    s = await get_settings(uid)
    found = False
    for key in ("tg_channels", "yt_channels", "own_channels"):
        for c in s.get(key, []):
            if str(c["id"]) == body.channel_id:
                found = True
                c["preset_enabled"] = body.enabled
                if body.preset is not None:
                    allowed = {"strategy", "percent", "mg_multiplier", "mg_max_steps", "mg_base_pct", "max_overlaps", "max_loss_streak", "daily_stop_pct", "loss_block_hours", "auto_disable_wr", "auto_disable_min"}
                    c["preset"] = {k: v for k, v in body.preset.items() if k in allowed}
    if not found:
        raise HTTPException(404, "Канал не найден")
    await update_settings(uid, {"tg_channels": s["tg_channels"], "yt_channels": s.get("yt_channels", []), "own_channels": s.get("own_channels", [])})
    return {"ok": True}


async def autotune(uid: str) -> dict:
    """Recompute auto-disable (WR %, last N) from history: global value + per-channel value inside enabled presets."""
    import asyncio
    from db import iso
    s = await get_settings(uid)
    chans, per = [], {}
    for ch in s["tg_channels"] + s.get("yt_channels", []) + s.get("own_channels", []):
        outs, payout, _ = await channel_outcomes(ch["id"])
        chans.append((outs, payout))
        per[str(ch["id"])] = (outs, payout)
    best = await asyncio.to_thread(tune_disable, chans)
    upd = {"auto_disable_tuned_at": iso()}
    if best:
        best = {k: v for k, v in best.items() if k != "score"}
        upd["auto_disable_rec"] = {**best, "at": iso()}
        if not s.get("auto_disable_manual"):
            upd["auto_disable_wr"], upd["auto_disable_min"] = best["wr"], best["n"]
    changed = False
    for key in ("tg_channels", "yt_channels", "own_channels"):
        for c in s.get(key, []):
            if c.get("preset_enabled") and c.get("preset") and not s.get("auto_disable_manual"):
                ad = await asyncio.to_thread(tune_disable, [per[str(c["id"])]])
                if ad:
                    c["preset"].update(auto_disable_wr=ad["wr"], auto_disable_min=ad["n"])
                    changed = True
    if changed:
        upd["tg_channels"], upd["yt_channels"], upd["own_channels"] = s["tg_channels"], s.get("yt_channels", []), s.get("own_channels", [])
    await update_settings(uid, upd)
    try:
        from special import autotune_payout
        import series
        await autotune_payout(uid)
        await series.autotune(uid)
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("payout tune: %s", e)
    return upd.get("auto_disable_rec") or {}


class AutotuneIn(BaseModel):
    manual: Optional[bool] = None


@router.post("/autotune")
async def autotune_now(body: AutotuneIn = AutotuneIn(), u: dict = Depends(get_current_user)):
    if body.manual is not None:
        await update_settings(u["user_id"], {"auto_disable_manual": body.manual})
    rec = await autotune(u["user_id"])
    s = await get_settings(u["user_id"])
    return {"rec": rec, "auto_disable_wr": s["auto_disable_wr"], "auto_disable_min": s["auto_disable_min"], "manual": bool(s.get("auto_disable_manual"))}


async def autotune_loop() -> None:
    import asyncio
    import logging
    from datetime import timedelta
    from db import iso, now
    while True:
        try:
            cutoff = iso(now() - timedelta(hours=1))
            async for d in db.settings.find({"$or": [{"auto_disable_tuned_at": {"$lt": cutoff}}, {"auto_disable_tuned_at": {"$exists": False}}]}, {"_id": 1}):
                await autotune(d["_id"])
        except Exception as e:
            logging.getLogger(__name__).warning("autotune loop: %s", e)
        await asyncio.sleep(300)
