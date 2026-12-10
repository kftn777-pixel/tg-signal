import asyncio
import ownsig


def test_run_history_survives_null_history_and_releases_busy(monkeypatch):
    sets = []

    class Col:
        async def find_one(self, *a, **k):
            return {"id": "s", "rules": {"direction": "put"}, "history": None, "timeframes": [300]}

        async def update_one(self, q, upd, **k):
            sets.append(upd["$set"])

    class DB:
        own_signals = Col()
        own_candles = Col()

    class PO:
        connected = True

    async def no_assets(po):
        return []

    monkeypatch.setattr(ownsig, "db", DB())
    monkeypatch.setattr(ownsig, "_assets", no_assets)
    import hub
    monkeypatch.setattr(hub, "po_for", lambda uid: PO())
    asyncio.run(ownsig.run_history("u", "s"))
    assert sets[0]["history"]["running"] is True  # whole object, not "history.running" on null
    assert sets[-1]["history"]["running"] is False
    assert ("u", "s") not in ownsig._hist_busy
