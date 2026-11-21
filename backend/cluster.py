"""Single-leader cluster mode: production runs 2 backend pods, but Telegram/Pocket Option sessions and in-memory
state (voice buffers, video baselines, PO sockets) must live in ONE process. One pod holds a Mongo lease and runs all
workers; the other pod transparently proxies every /api request to the leader."""
import asyncio
import logging
import socket
import uuid
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import Request
from starlette.responses import Response

from db import db

log = logging.getLogger("cluster")
INSTANCE = uuid.uuid4().hex[:12]
PORT = 8001
LEASE_S = 25
state = {"leader": False, "leader_addr": None, "since": None}
_hooks = {"start": None, "stop": None}
_http = httpx.AsyncClient(timeout=httpx.Timeout(120, connect=3))
HOP = {"host", "content-length", "transfer-encoding", "connection", "keep-alive", "x-cluster-hop", "content-encoding"}


def my_addr() -> str:
    try:
        ip = socket.gethostbyname(socket.gethostname())
    except Exception:
        ip = "127.0.0.1"
    return f"http://{ip}:{PORT}"


async def _try_lease() -> bool:
    now = datetime.now(timezone.utc)
    doc = {"holder": INSTANCE, "addr": my_addr(), "expires": now + timedelta(seconds=LEASE_S), "renewed": now}
    r = await db.cluster.update_one({"_id": "leader", "$or": [{"holder": INSTANCE}, {"expires": {"$lt": now}}]}, {"$set": doc})
    if r.matched_count:
        return True
    try:
        await db.cluster.insert_one({"_id": "leader", **doc})
        return True
    except Exception:
        cur = await db.cluster.find_one({"_id": "leader"})
        state["leader_addr"] = cur and cur.get("addr")
        return False


async def lease_loop(on_start, on_stop) -> None:
    _hooks.update(start=on_start, stop=on_stop)
    while True:
        try:
            got = await _try_lease()
        except Exception as e:
            log.warning("lease: %s", e)
            got = state["leader"]
        if got and not state["leader"]:
            state.update(leader=True, since=datetime.now(timezone.utc), leader_addr=None)
            log.warning("cluster: %s became LEADER (%s)", INSTANCE, my_addr())
            from elog import event
            await event(None, "server", "info", f"Сервер {INSTANCE} стал главным — запускаю Telegram, Pocket Option и фоновые задачи")
            await on_start()
        elif not got and state["leader"]:
            state["leader"] = False
            log.warning("cluster: %s lost leadership", INSTANCE)
            await on_stop()
        await asyncio.sleep(8)


async def proxy_middleware(request: Request, call_next):
    path = request.url.path
    if state["leader"] or not path.startswith("/api") or path.startswith("/api/logs/cluster") or request.headers.get("x-cluster-hop") \
            or not state["leader_addr"]:
        return await call_next(request)
    url = f"{state['leader_addr']}{path}" + (f"?{request.url.query}" if request.url.query else "")
    headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP}
    headers["x-cluster-hop"] = INSTANCE
    try:
        r = await _http.request(request.method, url, headers=headers, content=await request.body())
    except Exception as e:
        log.warning("proxy to leader failed (%s): %s — serving locally", url, e)
        return await call_next(request)
    out = Response(content=r.content, status_code=r.status_code)
    for k, v in r.headers.multi_items():
        if k.lower() not in HOP:
            out.headers.append(k, v)
    return out


def info() -> dict:
    return {"instance": INSTANCE, "addr": my_addr(), **{k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in state.items()}}
