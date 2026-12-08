"""Leader-local serialization: recovery and broker submission cannot cross each other."""
import asyncio

_locks = {}


def lock(uid):
    return _locks.setdefault(uid, asyncio.Lock())


class PlacementPaused(Exception):
    pass