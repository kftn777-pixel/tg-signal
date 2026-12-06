"""Возраст модели, процент обученности и независимость модели от канала."""
import asyncio
from datetime import datetime, timedelta, timezone

import chmodel


class _Rows:
    def __init__(self, rows): self.rows = rows
    def sort(self, *a, **k): return self
    async def to_list(self, n): return self.rows[:n]


class _Signals:
    def __init__(self, rows): self.rows = rows
    def find(self, *a, **k): return _Rows(self.rows)


def test_age_days_counts_from_creation():
    created = (datetime.now(timezone.utc) - timedelta(days=9, hours=2)).isoformat()
    assert chmodel._age_days(created) == 9
    assert chmodel._age_days(None) is None


def test_quality_counts_wrong_and_fixed(monkeypatch):
    rows = [
        {"parsed": {"is_signal": True, "asset": "EURUSD", "direction": "call"},
         "ai_check": {"is_signal": True, "asset": "EURUSD", "direction": "call"}},
        {"parsed": {"is_signal": True, "asset": "EURUSD", "direction": "put"},
         "ai_check": {"is_signal": True, "asset": "EURUSD", "direction": "call"}},
        {"parsed": {"is_signal": False}, "ai_check": {"is_signal": False}},
        {"parsed": {"is_signal": True, "asset": "GBPUSD", "direction": "call"},
         "ai_check": {"is_signal": True, "asset": "GBPUSD", "direction": "call"}, "fix": "это отчёт"},
    ]

    class FakeDB:
        signals = _Signals(rows)

    monkeypatch.setattr(chmodel, "db", FakeDB())
    pct, judged = asyncio.run(chmodel._quality("u", "1"))
    assert judged == 4 and pct == 50


def test_creation_date_is_set_once(monkeypatch):
    calls = []

    async def fake_channel(uid, cid):
        return {"id": 1, "title": "GOODTRADE"}, "telegram"

    async def fake_limits(uid, cid):
        return 2048, 30

    class Coll:
        async def update_one(self, q, upd, upsert=False):
            calls.append(upd)

    class FakeDB:
        ch_memory = Coll()

    monkeypatch.setattr(chmodel, "_channel_and_kind", fake_channel)
    monkeypatch.setattr(chmodel, "limits", fake_limits)
    monkeypatch.setattr(chmodel, "db", FakeDB())
    asyncio.run(chmodel._save_model("u", "1", {"style": "s", "learned_at": "x"}))
    assert "created_at" in calls[0]["$setOnInsert"]
    assert "created_at" not in calls[0]["$set"]
    assert calls[0]["$set"]["kb"] == 2048 and calls[0]["$set"]["title"] == "GOODTRADE"


def test_model_view_survives_channel_removal():
    m = {"channel_id": "1", "title": "GOODTRADE", "style": "s", "examples": [], "created_at": "2026-11-01T00:00:00+00:00"}
    v = chmodel._view("1", m, {}, 64, 30, 80, 10)
    assert v["attached"] is False and v["title"] == "GOODTRADE" and v["trained_pct"] == 80
