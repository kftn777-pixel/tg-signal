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


PORTS = (8001, 8080)
_good: dict = {}


def _ip() -> str:
    try:
        return socket.gethostbyname(socket.gethostname())
    except Exception:
        return "127.0.0.1"


def my_addr() -> str:
    return f"http://{_ip()}:{PORT}"


def my_addrs() -> list:
    ip = _ip()
    return [f"http://{ip}:{p}" for p in PORTS]


async def _try_lease() -> bool:
    now = datetime.now(timezone.utc)
    doc = {"holder": INSTANCE, "addr": my_addr(), "addrs": my_addrs(), "expires": now + timedelta(seconds=LEASE_S), "renewed": now}
    r = await db.cluster.update_one({"_id": "leader", "$or": [{"holder": INSTANCE}, {"expires": {"$lt": now}}]}, {"$set": doc})
    if r.matched_count:
        return True
    try:
        await db.cluster.insert_one({"_id": "leader", **doc})
        return True
    except Exception:
        cur = await db.cluster.find_one({"_id": "leader"})
        state["leader_addr"] = cur and cur.get("addr")
        state["leader_addrs"] = (cur or {}).get("addrs") or ([cur["addr"]] if cur and cur.get("addr") else [])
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


async def _forward(request: Request, body: bytes):
    """Try the leader's addresses (uvicorn :8001, then the pod nginx :8080), remembering the one that works."""
    addrs = state.get("leader_addrs") or [state["leader_addr"]]
    good = _good.get(state["leader_addr"])
    order = ([good] if good in addrs else []) + [a for a in addrs if a != good]
    path = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP}
    headers["x-cluster-hop"] = INSTANCE
    err = None
    for attempt in range(2):
        for a in order:
            try:
                r = await _http.request(request.method, a + path, headers=headers, content=body)
                _good[state["leader_addr"]] = a
                return r
            except httpx.ConnectError as e:
                err = e
            except Exception as e:
                err = e
                break
        await asyncio.sleep(0.4)
    raise err or RuntimeError("leader unreachable")


async def proxy_middleware(request: Request, call_next):
    path = request.url.path
    if state["leader"] or not path.startswith("/api") or path.startswith("/api/logs/cluster") or request.headers.get("x-cluster-hop") \
            or not state["leader_addr"]:
        return await call_next(request)
    try:
        r = await _forward(request, await request.body())
    except Exception as e:
        state["proxy_fail"] = state.get("proxy_fail", 0) + 1
        if state["proxy_fail"] % 50 == 1:
            log.warning("proxy to leader failed x%s (%s): %s", state["proxy_fail"], state.get("leader_addrs"), e)
        # Telegram / Pocket Option live only in the leader: never answer "disconnected" from here, ask the client to retry
        safe = isinstance(e, httpx.ConnectError) or request.method == "GET"
        return Response(content='{"detail":"Сервер переключается — повторите через пару секунд"}', status_code=503,
                        media_type="application/json", headers={"x-cluster-retry": "1" if safe else "0", "Retry-After": "1"})
    out = Response(content=r.content, status_code=r.status_code)
    for k, v in r.headers.multi_items():
        if k.lower() not in HOP:
            out.headers.append(k, v)
    return out


def info() -> dict:
    return {"instance": INSTANCE, "addr": my_addr(), **{k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in state.items()}}
