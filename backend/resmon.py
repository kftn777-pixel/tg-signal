"""Монитор ресурсов: CPU/RAM/диск/сеть/задержка цикла/Mongo/пинг PO каждые 15 с → история 7 дней + рекомендация VPS."""
import asyncio
import logging
import math
import os
import socket
import sys
import threading
import time
import traceback
from datetime import datetime, timedelta, timezone

import psutil
from fastapi import APIRouter, Depends

from auth import require_admin
from db import db

log = logging.getLogger("resmon")
router = APIRouter(prefix="/api/resources")
EVERY = 15
HOST = socket.gethostname()
_lag = {"max": 0.0}
_prev: dict = {}
_dbsize = {"at": 0, "v": None}


def _read(p):
    try:
        with open(p) as f:
            return f.read().strip()
    except OSError:
        return None


def cpu_limit() -> float:
    v = _read("/sys/fs/cgroup/cpu.max")
    if v and not v.startswith("max"):
        q, per = v.split()
        return round(int(q) / int(per), 2)
    return float(psutil.cpu_count() or 1)


def mem_limit() -> int:
    v = _read("/sys/fs/cgroup/memory.max")
    return int(v) if v and v.isdigit() else psutil.virtual_memory().total


def cpu_usec():
    v = _read("/sys/fs/cgroup/cpu.stat")
    if v:
        for ln in v.splitlines():
            if ln.startswith("usage_usec"):
                return int(ln.split()[1])
    return None


def mem_used() -> int:
    v = _read("/sys/fs/cgroup/memory.current")
    return int(v) if v and v.isdigit() else psutil.virtual_memory().used


_beat = {"t": time.monotonic()}


def _stack(fr) -> list:
    if not fr:
        return []
    return [f"{os.path.basename(f.filename)}:{f.lineno} {f.name}" for f in traceback.extract_stack(fr)][-8:]
STALLS: list = []


def _watchdog(main_id: int) -> None:
    """Separate thread: when the server loop stops answering for >1 s, record what code is blocking it."""
    caught = False
    while True:
        time.sleep(0.5)
        stale = time.monotonic() - _beat["t"]
        if stale > 1.0 and not caught:
            frames = sys._current_frames()
            stack = _stack(frames.get(main_id))
            where = stack[-1] if stack else "?"
            if "select" in where:
                busy = [st for tid, f in frames.items() if tid not in (main_id, threading.get_ident()) for st in [_stack(f)] if st and not any(w in st[-1] for w in ("wait", "select", "sleep", "_worker", "acquire", "recv", "poll"))]
                where = f"поток-сосед занял процессор: {busy[0][-1]}" if busy else "поток-сосед занял процессор (расчёт в фоне)"
                stack = busy[0] if busy else stack
            STALLS.append({"at": datetime.now(timezone.utc).isoformat(), "stack": stack, "where": where, "ms": None})
            del STALLS[:-30]
            caught = True
            log.warning("server loop blocked >1s: %s | %s", where, " <- ".join(reversed(stack[-4:])))
        elif stale <= 1.0 and caught:
            STALLS[-1]["ms"] = round(_beat.get("last_stall", 0))
            caught = False


async def lag_probe() -> None:
    threading.Thread(target=_watchdog, args=(threading.main_thread().ident,), daemon=True).start()
    while True:
        t0 = time.perf_counter()
        await asyncio.sleep(0.25)
        d = (time.perf_counter() - t0 - 0.25) * 1000
        _beat["t"] = time.monotonic()
        if d > 1000:
            _beat["last_stall"] = d
        _lag["max"] = max(_lag["max"], d)


async def _po_ping() -> float | None:
    from aitrade import HOSTS
    t0 = time.perf_counter()
    try:
        _, w = await asyncio.wait_for(asyncio.open_connection(HOSTS["real"], 443), 3)
        w.close()
        return round((time.perf_counter() - t0) * 1000, 1)
    except Exception:
        return None


async def _db_size():
    if time.time() - _dbsize["at"] > 600:
        try:
            st = await db.command("dbStats")
            _dbsize.update(at=time.time(), v={"data": st.get("dataSize", 0), "storage": st.get("storageSize", 0), "index": st.get("indexSize", 0)})
        except Exception:
            _dbsize["at"] = time.time()
    return _dbsize["v"]


async def sample() -> dict:
    t, us = time.time(), cpu_usec()
    lim = cpu_limit()
    if us is not None and _prev.get("us") is not None:
        cores = (us - _prev["us"]) / 1e6 / max(0.001, t - _prev["t"])
    else:
        cores = psutil.cpu_percent() / 100 * (psutil.cpu_count() or 1)
    net = psutil.net_io_counters()
    rx = (net.bytes_recv - _prev["rx"]) / (t - _prev["t"]) if "rx" in _prev else 0
    tx = (net.bytes_sent - _prev["tx"]) / (t - _prev["t"]) if "tx" in _prev else 0
    _prev.update(t=t, us=us, rx=net.bytes_recv, tx=net.bytes_sent)
    m0 = time.perf_counter()
    try:
        await db.command("ping")
        mongo = round((time.perf_counter() - m0) * 1000, 1)
    except Exception:
        mongo = None
    proc = psutil.Process()
    du = psutil.disk_usage("/app" if os.path.exists("/app") else "/")
    lag, _lag["max"] = round(_lag["max"], 1), 0.0
    return {"ts": datetime.now(timezone.utc), "host": HOST, "cpu_cores": round(cores, 3), "cpu_limit": lim,
            "cpu_pct": round(cores / lim * 100, 1) if lim else None, "mem": mem_used(), "mem_limit": mem_limit(),
            "rss": proc.memory_info().rss, "disk_used": du.used, "disk_total": du.total, "rx_bps": round(rx), "tx_bps": round(tx),
            "lag_ms": lag, "mongo_ms": mongo, "po_ms": await _po_ping(), "tasks": len(asyncio.all_tasks()),
            "threads": proc.num_threads(), "db": await _db_size()}


async def loop() -> None:
    try:
        await db.res_samples.create_index("ts", expireAfterSeconds=7 * 86400)
        await db.res_samples.create_index([("host", 1), ("ts", 1)])
    except Exception as e:
        log.warning("resmon index: %s", e)
    asyncio.create_task(lag_probe())
    await sample()
    while True:
        await asyncio.sleep(EVERY)
        try:
            await db.res_samples.insert_one(await sample())
        except Exception as e:
            log.warning("resmon sample: %s", e)


def _pct(xs, q):
    xs = sorted(x for x in xs if x is not None)
    return xs[min(len(xs) - 1, int(len(xs) * q))] if xs else None


async def _rows(hours: float) -> list:
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    return await db.res_samples.find({"ts": {"$gte": since}}, {"_id": 0}).sort("ts", 1).to_list(200000)


@router.get("/history")
async def history(hours: float = 24, _: dict = Depends(require_admin)):
    rows = await _rows(min(max(hours, 0.25), 168))
    if not rows:
        return {"points": [], "hosts": []}
    span = (rows[-1]["ts"] - rows[0]["ts"]).total_seconds() or 1
    step = max(EVERY, math.ceil(span / 300))
    buckets: dict = {}
    for r in rows:
        k = int(r["ts"].timestamp()) // step * step
        buckets.setdefault(k, []).append(r)
    pts = []
    for k, rs in sorted(buckets.items()):
        avg = lambda f: round(sum(r[f] or 0 for r in rs) / len(rs), 2)  # noqa: E731
        mx = lambda f: max((r[f] for r in rs if r.get(f) is not None), default=None)  # noqa: E731
        pts.append({"t": k, "cpu": avg("cpu_pct"), "cpu_max": mx("cpu_pct"), "cores": avg("cpu_cores"),
                    "mem_mb": round(avg("mem") / 2**20), "mem_pct": round(avg("mem") / max(1, rs[0]["mem_limit"]) * 100, 1),
                    "lag": mx("lag_ms"), "mongo": mx("mongo_ms"), "po": mx("po_ms"),
                    "net_kbps": round((avg("rx_bps") + avg("tx_bps")) * 8 / 1000, 1), "tasks": round(avg("tasks"))})
    return {"points": pts, "step_s": step, "hosts": sorted({r["host"] for r in rows})}


@router.get("/now")
async def current(_: dict = Depends(require_admin)):
    out = []
    for h in await db.res_samples.distinct("host", {"ts": {"$gte": datetime.now(timezone.utc) - timedelta(minutes=5)}}):
        r = await db.res_samples.find_one({"host": h}, {"_id": 0}, sort=[("ts", -1)])
        out.append({**r, "ts": r["ts"].isoformat()})
    return out


@router.get("/stalls")
async def stalls(_: dict = Depends(require_admin)):
    return {"host": HOST, "items": list(reversed(STALLS))}


SIZES_GB = [2, 4, 8, 16, 32, 64]


def recommend_from(rows: list) -> dict:
    cores = [r["cpu_cores"] for r in rows]
    mem = [r["mem"] for r in rows]
    lag = [r.get("lag_ms") for r in rows]
    net = [((r.get("rx_bps") or 0) + (r.get("tx_bps") or 0)) * 8 / 1e6 for r in rows]
    dbs = next((r["db"] for r in reversed(rows) if r.get("db")), None) or {"storage": 0, "index": 0, "data": 0}
    hosts = len({r["host"] for r in rows}) or 1
    c95, cmax = _pct(cores, 0.95) or 0, max(cores) * 1.0
    m_peak = max(mem) / 2**30
    l95, lmax = _pct(lag, 0.95) or 0, max((x for x in lag if x is not None), default=0)
    db_gb = (dbs["storage"] + dbs["index"]) / 2**30
    vcpu = max(2, math.ceil(c95 * 2 * hosts), math.ceil(cmax * 1.3 * hosts)) + 1
    ram_need = m_peak * 1.5 * hosts + min(db_gb, 4) + dbs["index"] / 2**30 + 1.0
    ram = next((s for s in SIZES_GB if s >= ram_need), SIZES_GB[-1])
    disk = max(40, math.ceil((db_gb * 3 + 20) / 10) * 10)
    mbps = max(100, math.ceil(_pct(net, 0.99) or 0) * 3)
    po = [r.get("po_ms") for r in rows if r.get("po_ms")]
    notes = []
    po_st = sum(any("po_client" in x or "asynchronous.py" in x for x in st["stack"] + [st["where"]]) for st in STALLS)
    if po_st:
        notes.append(f"{po_st} из {len(STALLS)} замираний сервера — подключение к Pocket Option с устаревшим SSID (библиотека PO держит процессор ~10 с). Это не лечится мощнее VPS: обновите SSID; повторные попытки теперь не чаще раза в 15 мин")
    if l95 > 50 and po_st < len(STALLS):
        notes.append(f"Задержка цикла сервера p95 {round(l95)} мс (пик {round(lmax)} мс) — нужна высокая частота ядра (≥3.5 ГГц), выделенные vCPU, не «shared»")
    if c95 > 0.8 * (rows[-1]["cpu_limit"] or 1):
        notes.append("CPU сейчас почти упирается в лимит — именно это даёт лаги при бэктестах и разборе кадров")
    if po and _pct(po, 0.5) > 60:
        notes.append(f"Пинг до Pocket Option медиана {round(_pct(po, 0.5))} мс — берите VPS в Европе (Франкфурт / Амстердам), ближе к серверам PO")
    notes.append("Один процесс бэкенда (без второй реплики) — так Telegram не теряет соединение")
    notes.append("MongoDB на том же VPS, диск только NVMe SSD; Ubuntu 22.04/24.04 LTS")
    return {"vcpu": vcpu, "ram_gb": ram, "disk_gb": disk, "net_mbps": mbps, "location": "Европа: Франкфурт или Амстердам",
            "now": {"cpu_cores_p95": round(c95, 2), "cpu_cores_max": round(cmax, 2), "cpu_limit": rows[-1]["cpu_limit"],
                    "mem_peak_gb": round(m_peak, 2), "mem_limit_gb": round(rows[-1]["mem_limit"] / 2**30, 1),
                    "lag_p95_ms": round(l95, 1), "lag_max_ms": round(lmax, 1), "db_gb": round(db_gb, 2), "hosts": hosts,
                    "po_ping_ms": round(_pct(po, 0.5), 1) if po else None, "net_p99_mbps": round(_pct(net, 0.99) or 0, 2)},
            "notes": notes, "samples": len(rows)}


@router.get("/recommend")
async def recommend(hours: float = 168, _: dict = Depends(require_admin)):
    rows = await _rows(min(max(hours, 1), 168))
    if len(rows) < 4:
        return {"samples": len(rows), "notes": ["Мало данных — подождите несколько минут, монитор собирает замеры каждые 15 с"]}
    return recommend_from(rows)
