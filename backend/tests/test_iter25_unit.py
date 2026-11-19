# Iteration 25 unit tests: spoken pair parsing, run_real closed-market skip/OTC fallback, video new_trades/is_overlap, manual()
import asyncio
import sys
import types
import pytest

sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv  # noqa: E402
load_dotenv("/app/backend/.env")

import voice  # noqa: E402
import engine  # noqa: E402


# --- voice.analyze spoken pairs ---
@pytest.mark.parametrize("text,asset,direction,expiry", [
    ("Clicks buy. Watches dollar IDR.", "USDIDR", "call", None),
    ("открываю покупку доллар рупия", "USDINR", "call", None),
    ("euro dollar buy one minute", "EURUSD", "call", 60),
    ("pound to yen buy", "GBPJPY", "call", None),
])
def test_spoken_pairs(text, asset, direction, expiry):
    d = voice.analyze(text, [])["detection"]
    assert d is not None, voice.analyze(text, [])
    assert d["asset"] == asset
    assert d["direction"] == direction
    if expiry:
        assert d["expiry"] == expiry


def test_dollar_dollar_none():
    d = voice.analyze("dollar dollar", [])["detection"]
    assert d is None or d.get("asset") is None


def test_cooldown_8():
    assert voice.COOLDOWN == 8


# --- engine.manual ---
def test_manual_priority_resolution():
    assert engine.manual({"priority": "manual"}, None) is True
    assert engine.manual({"priority": "signal"}, None) is False
    assert engine.manual({"priority": "signal"}, {"priority": "manual"}) is True
    assert engine.manual({"priority": "manual"}, {"priority": "signal"}) is False
    assert engine.manual({"priority": "manual"}, {"priority": ""}) is True
    assert engine.manual({}, None) is False


# --- run_real skip/OTC fallback with mocked PO ---
class FakePO:
    connected = True
    account = "demo"

    def __init__(self, errors):
        self.errors = errors
        self.calls = []

    async def balance(self):
        return 1000.0

    async def place(self, asset, direction, amount, expiry):
        self.calls.append(asset)
        err = self.errors.get(asset)
        if err:
            raise Exception(err)
        return "TID1"

    async def check_win(self, tid, timeout):
        return {"profit": 9.0, "result": "win"}


class FakeColl:
    def __init__(self):
        self.docs = {}

    async def insert_one(self, d):
        self.docs[d["id"]] = d

    async def update_one(self, q, u):
        d = self.docs.get(q.get("id"))
        if d:
            d.update(u.get("$set", {}))

    async def find_one(self, *a, **k):
        return None


def _run(po, po_asset, monkeypatch):
    trades = FakeColl()
    fake_db = types.SimpleNamespace(trades=trades, users=types.SimpleNamespace(find_one=lambda *a, **k: _af({"user_id": "u"})),
                                    signals=FakeColl())
    monkeypatch.setattr(engine, "db", fake_db)
    monkeypatch.setattr(engine, "po_for", lambda uid: po)
    monkeypatch.setattr(engine, "access_info", lambda u: {"full_access": True})

    async def no_guard(*a, **k):
        return None
    monkeypatch.setattr(engine, "daily_guard", no_guard)
    monkeypatch.setattr(engine, "channel_guard", no_guard)

    async def us(*a, **k):
        return None
    monkeypatch.setattr(engine, "update_settings", us)

    async def vol():
        return None
    s = {"auto_trade": True, "strategy": "fixed", "fixed_amount": 5, "vol_filter": False, "notify_pocket": False,
         "mg_max_steps": 3}
    p = {"po_asset": po_asset, "asset": po_asset.replace("_otc", ""), "direction": "call", "expiry_seconds": 60}

    async def go():
        ctx = {"uid": "u", "sig_id": "s", "channel_id": None, "ch": None, "channel": "t", "real_enabled": True, "mult": 1.0,
               "vol_task": asyncio.ensure_future(vol())}
        import volatility

        async def th(*a, **k):
            return None
        monkeypatch.setattr(volatility, "threshold", th)
        return await engine.run_real(ctx, p, s)
    note = asyncio.run(go())
    return note, list(trades.docs.values())


async def _af(v):
    return v


def test_market_closed_skipped(monkeypatch):
    po = FakePO({"EURUSD": "Asset EURUSD: market is closed"})
    note, trades = _run(po, "EURUSD", monkeypatch)
    assert note == "Pocket Option: EURUSD — рынок закрыт, сигнал пропущен"
    assert trades[0]["status"] == "skipped"


def test_not_active_skipped(monkeypatch):
    po = FakePO({"EURUSD_otc": "asset not active"})
    note, trades = _run(po, "EURUSD_otc", monkeypatch)
    assert "рынок закрыт, сигнал пропущен" in note
    assert trades[0]["status"] == "skipped"


def test_not_found_retries_otc(monkeypatch):
    po = FakePO({"USDIDR": "asset not found"})
    note, trades = _run(po, "USDIDR", monkeypatch)
    assert po.calls == ["USDIDR", "USDIDR_otc"]
    assert note is None
    assert trades[0]["asset"] == "USDIDR_otc"
    assert trades[0]["status"] == "closed"


def test_not_found_both_skipped(monkeypatch):
    po = FakePO({"USDXYZ": "asset not found", "USDXYZ_otc": "asset not found"})
    note, trades = _run(po, "USDXYZ", monkeypatch)
    assert note == "Pocket Option: USDXYZ — пары нет в Pocket Option, сигнал пропущен"
    assert trades[0]["status"] == "skipped"


# --- video.new_trades / is_overlap ---
def test_video_new_trades_baseline_and_growth():
    import video
    video.STATE.clear()
    t1 = {"asset": "EURUSD", "otc": True, "direction": "call", "amount": 25, "expiry": 30}
    t2 = {"asset": "GBPUSD", "otc": True, "direction": "put", "amount": 10, "expiry": 60}
    assert video.new_trades("u", "c", [t1]) == []
    assert video.new_trades("u", "c", [t1]) == []
    assert video.new_trades("u", "c", [t1, t2]) == [t2]
    assert video.state("u", "c")["frames"] == 3


def test_video_is_overlap_across_frames():
    """Overlap = bigger stake than previous one; must survive new_trades() between frames."""
    import video
    video.STATE.clear()
    a = {"asset": "EURUSD", "otc": True, "direction": "call", "amount": 10, "expiry": 60}
    b = {"asset": "EURUSD", "otc": True, "direction": "call", "amount": 25, "expiry": 60}
    video.new_trades("u", "c2", [])
    fresh = video.new_trades("u", "c2", [a])
    assert fresh == [a]
    assert video.is_overlap("u", "c2", 10) is False
    fresh = video.new_trades("u", "c2", [b])
    assert fresh == [b]
    assert video.is_overlap("u", "c2", 25) is True
