import asyncio
import engine

MSG = "Если сделка зайдёт, в 10:15 ещё раз продадим, если сделка не зайдёт, в 10:15 перекрытие покупка"


def test_late_plan_message_skips_current_and_runs_plan(monkeypatch):
    calls, plans = [], []

    async def fake_trade(uid, sig, sess, key, direction, overlap, minute, s, ch, expiry=None, trade=True, late=0, fire_at=None):
        calls.append({"direction": direction, "trade": trade, "fire_at": fire_at})
        return {**sig, "status": "executing" if trade else "skipped"}

    async def fake_plan(*a, **k):
        plans.append(a)

    class Col:
        async def find_one(self, *a, **k):
            return {"asset": "AUDCHF", "otc": True, "executed": {}, "step": 0}

        async def find_one_and_update(self, *a, **k):
            return {"gen": 1, "last_minute": "10:14", "last_direction": "put"}

        async def update_one(self, *a, **k):
            return None

    class DB:
        channel_sessions = Col()

    async def noop(*a, **k):
        return None

    monkeypatch.setattr(engine, "session_trade", fake_trade)
    monkeypatch.setattr(engine, "run_plan_candle", fake_plan)
    monkeypatch.setattr(engine, "db", DB())
    monkeypatch.setattr(engine, "set_signal", noop)
    monkeypatch.setattr(engine, "_late_s", lambda s, t: 22.0)

    class T:
        def strftime(self, f):
            return "10:14" if f == "%H:%M" else "20261210"
    monkeypatch.setattr(engine, "msk_now", lambda s: T())

    from session_parser import parse_session
    sp = parse_session(MSG)
    sig = {"id": "s1", "source": "telegram", "channel_id": 1, "channel": "GT"}
    ch = {"parse_mode": "session", "candle_sync": True}

    async def run():
        r = await engine.handle_session("u", sig, sp, {"max_overlaps": 3}, ch)
        await asyncio.sleep(0.01)
        return r

    res = asyncio.run(run())
    assert res["status"] == "skipped"
    assert len(calls) == 1 and calls[0]["trade"] is False  # no 2nd late entry on top of the plan
    assert len(plans) == 1  # plan decides at the candle close
