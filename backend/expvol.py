"""Special projects: skip short-expiry entries when, by the project's own history, that expiry at that pair volatility
(Bollinger width terciles: low/mid/high) mostly lost. Plus an optional manual minimum expiry."""
from db import db

EXP_B = [(30, "≤30с"), (60, "≤1м"), (180, "≤3м"), (10 ** 9, ">3м")]
SHORT_MAX = 180
MIN_N, MAX_WR = 8, 45.0
LV = ["low", "mid", "high"]
LV_RU = {"low": "низкой", "mid": "средней", "high": "высокой"}


def exp_bucket(sec) -> str:
    return next(lbl for lim, lbl in EXP_B if (sec or 0) <= lim)


def levels(bbws: list) -> tuple:
    v = sorted(bbws)
    if len(v) < 9:
        return None
    return v[len(v) // 3], v[2 * len(v) // 3]


def vol_level(bbw, cuts) -> str | None:
    if bbw is None or not cuts:
        return None
    return "low" if bbw < cuts[0] else "mid" if bbw < cuts[1] else "high"


async def table(uid: str, pid: str) -> dict:
    rows = await db.trades.find({"user_id": uid, "project_id": pid, "result": {"$in": ["win", "loss"]}, "vol.bbw": {"$ne": None}},
                                {"_id": 0, "expiry_seconds": 1, "vol": 1, "result": 1}).sort("opened_at", -1).to_list(3000)
    cuts = levels([r["vol"]["bbw"] for r in rows])
    cells = {}
    for r in rows:
        lv = vol_level(r["vol"]["bbw"], cuts)
        if not lv:
            continue
        c = cells.setdefault(f"{exp_bucket(r.get('expiry_seconds'))}|{lv}", {"n": 0, "w": 0})
        c["n"] += 1
        c["w"] += r["result"] == "win"
    for k, c in cells.items():
        c["wr"] = round(c["w"] / c["n"] * 100, 1)
        short = k.split("|")[0] != EXP_B[-1][1]
        c["danger"] = short and c["n"] >= MIN_N and c["wr"] < MAX_WR
    return {"cuts": cuts, "cells": cells, "trades": len(rows), "buckets": [b for _, b in EXP_B], "levels": LV, "min_n": MIN_N, "max_wr": MAX_WR}


async def gate(uid: str, p: dict, exp: int, vol) -> str | None:
    """Reason to skip, or None."""
    bbw = (vol or {}).get("bbw")
    tb = None
    lv = None
    if p.get("exp_auto", True) or (p.get("exp_min_s") and p.get("exp_min_vol", "any") != "any"):
        tb = await table(uid, p["id"])
        lv = vol_level(bbw, tb["cuts"])
    m = int(p.get("exp_min_s") or 0)
    if m and exp < m and (p.get("exp_min_vol", "any") == "any" or (lv and LV.index(lv) >= LV.index(p["exp_min_vol"]))):
        return f"Пропуск: экспирация {exp}с короче заданного минимума {m}с" + ("" if p.get("exp_min_vol", "any") == "any" else f" при {LV_RU[lv]} волатильности")
    if p.get("exp_auto", True) and tb and lv:
        c = tb["cells"].get(f"{exp_bucket(exp)}|{lv}")
        if c and c["danger"]:
            return f"Пропуск: экспирация {exp_bucket(exp)} при {LV_RU[lv]} волатильности — по истории WR {c['wr']}% ({c['n']} сд.)"
    return None
