"""Спецпроект «ИИ-торговля»: самообучающийся наивный Байес по истории проекта. Признаки: задержка (с учётом пинга),
σ пары, экспирация, направление (зелёная/красная), выплата, час и день, частота смены направления и размах колебаний
на окне робота (скриншот), пинг до Pocket Option. Решение: как у трейдера, разворот или пауза."""
import asyncio
import math
import time
from collections import deque
from datetime import datetime
from statistics import mean, pstdev
from zoneinfo import ZoneInfo

import expvol
from db import db, get_settings, iso

MIN_N, MARGIN, TTL, SHRINK = 30, 0.03, 60, 0.6
DAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
NAMES = {"lat": "задержка", "vol": "σ пары", "exp": "экспирация", "dir": "направление", "pay": "выплата", "hour": "час", "day": "день",
         "flips": "смены направления", "swing": "размах колебаний", "ping": "пинг", "jit": "стабильность пинга"}
HOSTS = {"demo": "demo-api-eu.po.market", "real": "api-eu.po.market"}
_cache: dict = {}
_ping: dict = {}
_pinger: dict = {}


def _bk(v, cuts, names):
    return next((n for c, n in zip(cuts, names) if v < c), names[-1])


def outcome(r: dict):
    """(P/L как у трейдера, P/L разворота) or None."""
    if r.get("status") == "closed" and r.get("result") in ("win", "loss"):
        real, mir = r.get("profit") or 0, (r.get("mirror") or {}).get("profit")
        if mir is None:
            return None
        return (mir, real) if r.get("reversed") else (real, mir)
    v = r.get("virtual")
    if r.get("status") == "skipped" and v and v.get("trader") is not None:
        return v["trader"], v["reverse"]
    return None


def feats(r: dict, tz, cuts) -> dict:
    f = {"exp": expvol.exp_bucket(r.get("expiry_seconds")),
         "dir": "зелёная (вверх)" if r.get("trader_direction") == "call" else "красная (вниз)"}
    if r.get("latency_ms") is not None:
        f["lat"] = _bk(r["latency_ms"] / 1000, [3, 6, 10], ["<3с", "3–6с", "6–10с", "≥10с"])
    lv = expvol.vol_level((r.get("vol") or {}).get("bbw"), cuts)
    if lv:
        f["vol"] = {"low": "низкая", "mid": "средняя", "high": "высокая"}[lv]
    if r.get("payout"):
        f["pay"] = _bk(float(r["payout"]), [75, 85, 90], ["<75%", "75–85%", "85–90%", "≥90%"])
    if r.get("opened_at"):
        dt = datetime.fromisoformat(r["opened_at"]).astimezone(tz)
        f["hour"], f["day"] = f"{dt.hour:02d}:00", DAYS[dt.weekday()]
    ch = r.get("chart") or {}
    if isinstance(ch.get("flips"), (int, float)):
        f["flips"] = _bk(ch["flips"], [3, 6], ["0–2", "3–5", "6+"])
    if isinstance(ch.get("swing"), (int, float)):
        f["swing"] = _bk(ch["swing"], [0.25, 0.5], ["малый", "средний", "большой"])
    pg = r.get("ping") or {}
    if pg.get("avg") is not None:
        f["ping"] = _bk(pg["avg"], [80, 200], ["<80мс", "80–200мс", "≥200мс"])
        f["jit"] = _bk(pg.get("jitter") or 0, [20, 60], ["стабильный", "колеблется", "скачет"])
    return f


class NB:
    def __init__(self):
        self.c, self.W, self.L = {}, 0, 0

    def add(self, f: dict, win: bool) -> None:
        self.W += win
        self.L += not win
        for k, v in f.items():
            self.c.setdefault(k, {}).setdefault(v, [0, 0])[0 if win else 1] += 1

    def prob(self, f: dict):
        if self.W + self.L < MIN_N:
            return None, []
        lo, parts = 0.0, []
        for k, v in f.items():
            w, l = self.c.get(k, {}).get(v, [0, 0])
            if not w + l:
                continue
            kk = len(self.c.get(k, {})) + 1
            d = math.log((w + 1) / (self.W + kk)) - math.log((l + 1) / (self.L + kk))
            lo += d
            parts.append((k, v, d, w + l))
        lo = max(-4, min(4, math.log((self.W + 1) / (self.L + 1)) + SHRINK * lo))
        parts.sort(key=lambda x: -abs(x[2]))
        return 1 / (1 + math.exp(-lo)), parts


def decide(pc, pay) -> tuple:
    be = 100 / (100 + float(pay or 80))
    if pc is None:
        return "learn", be
    return ("copy" if pc >= be + MARGIN else "rev" if 1 - pc >= be + MARGIN else "pause"), be


def walk(rows: list, tz) -> dict:
    """Walk-forward: каждая сделка оценивается моделью, обученной только на предыдущих — честная линия ИИ."""
    rows = sorted(rows, key=lambda r: r.get("opened_at") or "")
    cuts = expvol.levels([r["vol"]["bbw"] for r in rows if (r.get("vol") or {}).get("bbw") is not None])
    nb, pl_by, st = NB(), {}, {"n": 0, "ai_pl": 0.0, "copy_pl": 0.0, "taken": 0, "wins": 0, "pauses": 0, "rev": 0}
    for r in rows:
        o = outcome(r)
        if not o:
            continue
        f = feats(r, tz, cuts)
        pc, _ = nb.prob(f)
        d, _ = decide(pc, r.get("payout"))
        pl = o[0] if d in ("copy", "learn") else o[1] if d == "rev" else 0.0
        pl_by[r["id"]] = pl
        st["n"] += 1
        st["ai_pl"] += pl
        st["copy_pl"] += o[0]
        if d == "pause":
            st["pauses"] += 1
        elif d != "learn":
            st["taken"] += 1
            st["wins"] += pl > 0
            st["rev"] += d == "rev"
        nb.add(f, o[0] > 0)
    st.update(ai_pl=round(st["ai_pl"], 2), copy_pl=round(st["copy_pl"], 2), wr=round(st["wins"] / st["taken"] * 100, 1) if st["taken"] else None)
    return {"nb": nb, "cuts": cuts, "pl": pl_by, "stats": st}


async def _rows(uid: str, pid: str) -> list:
    return await db.trades.find({"user_id": uid, "project_id": pid, "$or": [{"status": "closed"}, {"status": "skipped", "virtual": {"$ne": None}}]},
                                {"_id": 0}).sort("opened_at", -1).to_list(5000)


async def model(uid: str, pid: str, fresh: bool = False) -> dict:
    hit = _cache.get(pid)
    if hit and not fresh and time.time() - hit[0] < TTL:
        return hit[1]
    tz = ZoneInfo((await get_settings(uid))["signal_tz"])
    m = {**walk(await _rows(uid, pid), tz), "tz": tz}
    _cache[pid] = (time.time(), m)
    return m


async def _loop(pid: str, host: str) -> None:
    buf = _ping.setdefault(pid, deque(maxlen=300))
    while time.time() - _pinger[pid]["seen"] < 120:
        t0 = time.perf_counter()
        try:
            _, w = await asyncio.wait_for(asyncio.open_connection(host, 443), 3)
            ms = (time.perf_counter() - t0) * 1000
            w.close()
        except Exception:
            ms = 3000.0
        buf.append((time.time(), round(ms, 1)))
        await asyncio.sleep(max(0.0, 1 - (time.perf_counter() - t0)))
    _pinger.pop(pid, None)


def touch(pid: str, account: str) -> None:
    """Пинг до Pocket Option каждую секунду, пока идут кадры эфира / открыт блок ИИ (стоп через 2 мин тишины)."""
    st = _pinger.get(pid)
    if st:
        st["seen"] = time.time()
    else:
        _pinger[pid] = {"seen": time.time()}
        _pinger[pid]["task"] = asyncio.create_task(_loop(pid, HOSTS.get(account, HOSTS["demo"])))


def ping_now(pid: str, sec: int = 5) -> dict | None:
    xs = [ms for ts, ms in _ping.get(pid, []) if time.time() - ts <= sec]
    if not xs:
        return None
    return {"avg": round(mean(xs), 1), "jitter": round(pstdev(xs), 1), "last": xs[-1], "n": len(xs), "lost": sum(x >= 3000 for x in xs)}


async def gate(uid: str, p: dict, t: dict, captured: float, exp: int, vol, pay) -> tuple:
    m = await model(uid, p["id"])
    pg = ping_now(p["id"])
    est = int((time.time() - captured) * 1000 + 2 * ((pg or {}).get("avg") or 0))
    f = feats({"latency_ms": est, "vol": vol, "expiry_seconds": exp, "trader_direction": t["direction"], "payout": pay,
               "opened_at": iso(), "chart": t.get("chart"), "ping": pg}, m["tz"], m["cuts"])
    pc, parts = m["nb"].prob(f)
    d, be = decide(pc, pay)
    info = {"decision": d, "p_copy": None if pc is None else round(pc * 100, 1), "p_rev": None if pc is None else round((1 - pc) * 100, 1),
            "be": round(be * 100, 1), "n": m["nb"].W + m["nb"].L, "est_latency_ms": est, "feats": f,
            "why": [{"f": NAMES[k], "v": v, "w": round(dd, 2), "n": n} for k, v, dd, n in parts[:4]]}
    return d, info, pg


def _table(nb: NB) -> list:
    out = []
    for k, vals in nb.c.items():
        for v, (w, l) in vals.items():
            if w + l >= 5:
                out.append({"f": NAMES[k], "v": v, "n": w + l, "wr": round(w / (w + l) * 100, 1)})
    base = nb.W / (nb.W + nb.L) * 100 if nb.W + nb.L else 50
    out.sort(key=lambda x: -abs(x["wr"] - base) * math.sqrt(x["n"]))
    return out[:14]


async def view(uid: str, p: dict) -> dict:
    touch(p["id"], p.get("account", "demo"))
    m = await model(uid, p["id"])
    nb = m["nb"]
    last = await db.trades.find({"user_id": uid, "project_id": p["id"], "ai": {"$ne": None}}, {"_id": 0, "id": 1, "asset": 1, "opened_at": 1, "ai": 1, "status": 1, "result": 1, "profit": 1}) \
        .sort("opened_at", -1).to_list(8)
    return {"ready": nb.W + nb.L >= MIN_N, "n": nb.W + nb.L, "min_n": MIN_N, "base_wr": round(nb.W / (nb.W + nb.L) * 100, 1) if nb.W + nb.L else None,
            "stats": m["stats"], "table": _table(nb), "ping": ping_now(p["id"]), "ping_60": ping_now(p["id"], 60), "last": last}
