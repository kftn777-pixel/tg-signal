"""Внутренняя шина событий: мгновенная доставка сигналов в интерфейс (SSE).

Подписчики — открытые вкладки пользователя. Событие кладётся в очередь каждой
вкладки; переполненная очередь отбрасывается, чтобы обработка сигнала никогда
не ждала интерфейс.
"""
import asyncio
import json

_subs: dict = {}


def subscribe(uid: str) -> asyncio.Queue:
    q = asyncio.Queue(maxsize=200)
    _subs.setdefault(uid, set()).add(q)
    return q


def unsubscribe(uid: str, q) -> None:
    subs = _subs.get(uid)
    if not subs:
        return
    subs.discard(q)
    if not subs:
        _subs.pop(uid, None)


def publish(uid: str, event: dict) -> None:
    for q in list(_subs.get(uid, ())):
        try:
            q.put_nowait(event)
        except asyncio.QueueFull:
            pass


def sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
