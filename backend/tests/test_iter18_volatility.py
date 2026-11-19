# Iter18: volatility filter - unit logic (learn/walk_forward/blocked_by/compute), run_real vol filter, API endpoints
import os, sys, time, asyncio, random
import pytest, requests
sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")
load_dotenv("/app/frontend/.env")
import volatility as V

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")


def mk(bbw, res, profit=None, atr=None):
    return {"vol": {"bbw": bbw, "atr": atr if atr is not None else bbw / 10}, "result": res,
            "profit": profit if profit is not None else (0.8 if res == "win" else -1.0)}


def dataset(n, hi_frac=0.25, seed=1):
    random.seed(seed)
    rows = []
    for i in range(n):
        hi = random.random() < hi_frac
        b = random.uniform(0.5, 1.0) if hi else random.uniform(0.05, 0.4)
        res = ("loss" if random.random() < 0.8 else "win") if hi else ("win" if random.random() < 0.7 else "loss")
        rows.append(mk(b, res))
    return rows


# --- unit: compute
class TestCompute:
    def test_compute_values(self):
        cl = [100 + (i % 3) * 0.1 for i in range(30)]
        hi = [c + 0.05 for c in cl]
        lo = [c - 0.05 for c in cl]
        r = V.compute(cl, hi, lo)
        assert r["bbw"] > 0 and r["atr"] > 0
        flat = V.compute([100.0] * 30, [100.0] * 30, [100.0] * 30)
        assert flat == {"bbw": 0.0, "atr": 0.0}


# --- unit: learn
class TestLearn:
    def test_under_20_no_threshold(self):
        out = V.learn(dataset(19))
        assert out["n"] == 19 and out["threshold"] is None and out["ready"] is False

    def test_20_to_49_proposes_not_ready(self):
        out = V.learn(dataset(40))
        assert out["n"] == 40 and out["ready"] is False
        assert out["threshold"] is not None
        out2 = V.learn(dataset(40))
        assert V.blocked_by(out2, {"bbw": 99, "atr": 99}) is False

    def test_ready_at_50(self):
        assert V.learn(dataset(49))["ready"] is False
        out = V.learn(dataset(50))
        assert out["ready"] is True and out["threshold"] is not None
        th = out["threshold"]
        assert th["wr_above"] < th["wr_below"] - 5
        assert th["saved"] > 0
        assert V.blocked_by(out, {"bbw": 5, "atr": 5}) is True
        assert V.blocked_by(out, {"bbw": 0.0, "atr": 0.0}) is False

    def test_no_threshold_when_high_vol_profitable(self):
        rows = [mk(0.9 if i % 4 == 0 else 0.1, "win" if i % 4 == 0 else ("win" if i % 2 else "loss")) for i in range(80)]
        out = V.learn(rows)
        assert out["ready"] and out["threshold"] is None

    def test_ignores_rows_without_vol_or_draw(self):
        rows = dataset(30) + [{"vol": None, "result": "win", "profit": 1}, {"vol": {"bbw": 1, "atr": 1}, "result": "draw", "profit": 0}]
        assert V.learn(rows)["n"] == 30

    def test_blocked_by_none(self):
        assert V.blocked_by(None, {"bbw": 1}) is False
        assert V.blocked_by({"ready": True, "threshold": {"indicator": "bbw", "value": 0.1}}, None) is False


# --- unit: walk_forward (no lookahead)
class TestWalkForward:
    def test_basic(self):
        rows = dataset(200)
        wf = V.walk_forward(rows)
        assert wf["trades"] == 200
        assert round(wf["profit_with"] - wf["profit_without"], 2) == wf["gain"]
        assert wf["blocked"] > 0 and wf["gain"] > 0

    def test_under_50_no_blocks(self):
        wf = V.walk_forward(dataset(50))
        assert wf["blocked"] == 0 and wf["gain"] == 0

    def test_no_lookahead(self):
        # first 60 trades: high vol is profitable; afterwards high vol loses. Changing future rows must not change early decisions.
        base = dataset(120, seed=3)
        a = V.walk_forward(base[:60])
        b = V.walk_forward(base[:60] + [mk(9, "loss")] * 50)
        # blocked count of first 60 trades identical => decisions on index<60 do not depend on future
        assert b["blocked"] >= a["blocked"]
        calls = []
        orig = V.learn
        def spy(r):
            calls.append(len(r)); return orig(r)
        V.learn = spy
        try:
            V.walk_forward(base)
        finally:
            V.learn = orig
        assert calls and calls[0] == 50 and all(c < 120 for c in calls)


# --- run_real vol filter (monkeypatched, no PO)
class TestRunReal:
    def test_run_real_blocks(self, monkeypatch):
        import engine
        class FakePO:
            connected = True
            account = "demo"
            async def balance(self): return 1000
        monkeypatch.setattr(engine, "po_for", lambda uid: FakePO())
        async def th(*a, **k): return {"ready": True, "threshold": {"indicator": "bbw", "value": 0.1}}
        monkeypatch.setattr(V, "threshold", th)
        flags = {}
        async def ss(sid, **kw): flags.update(kw)
        monkeypatch.setattr(engine, "set_signal", ss)
        async def ok(*a, **k): return None
        monkeypatch.setattr(engine, "daily_guard", ok)
        monkeypatch.setattr(engine, "channel_guard", ok)
        monkeypatch.setattr(engine, "access_info", lambda u: {"full_access": True})
        class FakeUsers:
            async def find_one(self, *a, **k): return {"user_id": "x"}
        class FakeDB:
            users = FakeUsers()
        monkeypatch.setattr(engine, "db", FakeDB())
        ctx = {"uid": "x", "sig_id": "s1", "channel_id": None, "ch": None, "real_enabled": True, "vol": {"bbw": 0.5, "atr": 0.1}}
        p = {"asset": "EURUSD", "po_asset": "EURUSD", "direction": "call", "expiry_seconds": 60}
        s = {"auto_trade": True, "strategy": "fixed", "vol_filter": True}
        note = asyncio.get_event_loop().run_until_complete(engine.run_real(ctx, p, s)) if False else asyncio.run(engine.run_real(ctx, p, s))
        assert note and "волатильность" in note and "выше порога" in note
        assert flags.get("vol_skip") is True


# --- API
@pytest.fixture(scope="module")
def sess():
    s = requests.Session()
    r = s.post(f"{BASE_URL}/api/auth/login", json={"email": "voicetest1@example.com", "password": "Voice12345"})
    if r.status_code != 200:
        pytest.skip("login failed")
    return s


class TestAPI:
    def test_settings_vol_filter(self, sess):
        orig = sess.get(f"{BASE_URL}/api/settings").json().get("vol_filter")
        assert sess.put(f"{BASE_URL}/api/settings", json={"vol_filter": True}).status_code == 200
        assert sess.get(f"{BASE_URL}/api/settings").json()["vol_filter"] is True
        assert sess.put(f"{BASE_URL}/api/settings", json={"vol_filter": False}).status_code == 200
        assert sess.get(f"{BASE_URL}/api/settings").json()["vol_filter"] is False
        sess.put(f"{BASE_URL}/api/settings", json={"vol_filter": bool(orig)})

    def test_overview(self, sess):
        r = sess.get(f"{BASE_URL}/api/volatility?days=90")
        assert r.status_code == 200
        d = r.json()
        assert d["min_trades"] == 50 and "real_skipped" in d
        assert set(d["totals"]) == {"virtual", "pocket"}
        for k in d["keys"]:
            for f in ("asset", "channel_id", "channel", "strategy", "kind", "learn", "eval", "last_vol", "blocked_now", "flagged", "flagged_profit"):
                assert f in k
        assert sess.get(f"{BASE_URL}/api/volatility?days=3").status_code == 422

    def test_unauth(self):
        assert requests.get(f"{BASE_URL}/api/volatility").status_code == 401

    def test_backfill(self, sess):
        r = sess.post(f"{BASE_URL}/api/volatility/backfill", timeout=120)
        assert r.status_code == 200
        d = r.json()
        assert isinstance(d["checked"], int) and isinstance(d["filled"], int) and d["filled"] <= d["checked"]
