"""Chart helpers: per-channel split of the equity line and favourable hours / weekdays from history."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ACTIVE = timedelta(minutes=30)
MAX_SPLIT = 60  # long overlaps re-join every 60 trades so branches stay readable
DAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


def _dt(x: str) -> datetime:
    return datetime.fromisoformat(x)


def tags(r: dict, tz: ZoneInfo) -> dict:
    t = _dt(r.get("opened_at") or r["closed_at"]).astimezone(tz)
    return {"h": t.hour, "wd": t.weekday()}


def time_stats(rows: list, tz_name: str) -> dict:
    """Win rate by hour of day and by weekday (signal time zone) — basis for green / red background shading."""
    tz = ZoneInfo(tz_name)
    hours, days, tot = {}, {}, [0, 0]
    for r in rows:
        if r.get("result") not in ("win", "loss"):
            continue
        g = tags(r, tz)
        w = r["result"] == "win"
        for d, k in ((hours, g["h"]), (days, g["wd"])):
            c = d.setdefault(k, [0, 0])
            c[0] += w
            c[1] += 1
        tot[0] += w
        tot[1] += 1
    fmt = lambda d: {str(k): {"n": v[1], "wr": round(v[0] / v[1] * 100, 1)} for k, v in sorted(d.items())}  # noqa: E731
    return {"hours": fmt(hours), "days": fmt(days), "overall": round(tot[0] / tot[1] * 100, 1) if tot[1] else None, "n": tot[1], "tz": tz_name, "day_names": DAYS}


def channel_split(rows: list, titles: dict) -> tuple:
    """rows: closed fixed virtual trades in close order. While ≥2 channels trade within 30 min of each other the
    balance line splits: each channel line = balance at split + its own P/L since; when only one stays active the
    lines rejoin at the summed balance. Returns ({trade_id: {vals, pre, end}}, {key: title})."""
    keys, names, out = {}, {}, {}
    last, split, total = {}, None, None
    for r in rows:
        if r.get("balance_after") is None:
            continue
        ch = str(r.get("channel_id"))
        if ch not in keys:
            keys[ch] = f"c{len(keys)}"
            names[keys[ch]] = titles.get(ch) or r.get("channel") or ch
        prev = total if total is not None else r["balance_after"] - (r.get("profit") or 0)
        total = r["balance_after"]
        t = _dt(r.get("opened_at") or r["closed_at"])
        last[ch] = t
        active = {c for c, ts in last.items() if t - ts <= ACTIVE}
        if split is None:
            if len(active) < 2:
                continue
            split = {"base": prev, "delta": {c: 0.0 for c in active}, "k": 0}
            split["delta"][ch] += r.get("profit") or 0
            out[r["id"]] = {"pre": {keys[c]: round(prev, 2) for c in active}, "end": False,
                            "vals": {keys[c]: round(prev + d, 2) for c, d in split["delta"].items()}}
            continue
        for c in active:
            split["delta"].setdefault(c, prev - split["base"])
        split["delta"][ch] += r.get("profit") or 0
        split["k"] += 1
        if len(active) <= 1 or split["k"] >= MAX_SPLIT:
            out[r["id"]] = {"pre": None, "end": True, "vals": {keys[c]: round(total, 2) for c in split["delta"]}}
            split = None
        else:
            out[r["id"]] = {"pre": None, "end": False, "vals": {keys[c]: round(split["base"] + d, 2) for c, d in split["delta"].items()}}
    return out, names
