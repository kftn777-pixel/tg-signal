# Iteration 26: market volatility strip (/volatility/markets, /markets/history), red_skip setting,
# signal vol tagging + red-zone skip (API e2e + engine.execute unit), daily report 'Волатильность:' line
import os
import sys
import time
import uuid
import asyncio
import pytest
import requests

sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv  # noqa: E402
load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")

LOOP = asyncio.new_event_loop()
asyncio.set_event_loop(LOOP)


def run(c):
    return LOOP.run_until_complete(c)


from db import db, DEFAULT_SETTINGS  # noqa: E402
import volatility  # noqa: E402
import engine  # noqa: E402
import reports  # noqa: E402

UID = {}
KEYS = ["forex", "stocks", "crypto", "commodities", "indices"]


@pytest.fixture(scope="module")
def s():
    x = requests.Session()
    email = f"test_iter26_{uuid.uuid4().hex[:8]}@example.com"
    r = x.post(f"{BASE_URL}/api/auth/register", json={"email": email, "password": "testpass123", "name": "TEST_iter26"})
    assert r.status_code == 200, r.text
    UID["u"] = r.json()["user_id"]
    yield x
    time.sleep(70)
    u = UID["u"]
    for col in ("signals", "trades", "virtual_accounts", "user_sessions"):
        run(db[col].delete_many({"user_id": u}))
    run(db.settings.delete_one({"_id": u}))
    run(db.users.delete_one({"user_id": u}))


# Market strip endpoint
class TestMarkets:
    def test_markets(self, s):
        r = s.get(f"{BASE_URL}/api/volatility/markets", timeout=60)
        assert r.status_code == 200, r.text
        d = r.json()
        assert [m["key"] for m in d["markets"]] == KEYS
        titles = [m["title"] for m in d["markets"]]
        assert titles == ["Forex", "Акции", "Крипта", "Сырьё", "Индексы"]
        for m in d["markets"]:
            print(m["key"], {k: m.get(k) for k in ("bbw", "atr", "danger", "basis", "limit", "ind")})
            assert "bbw" in m and "danger" in m
            if m["bbw"] is not None:
                for k in ("atr", "basis", "limit", "ind"):
                    assert k in m
                assert m["danger"] in (True, False, None)

    def test_cached(self, s):
        t = time.time()
        r = s.get(f"{BASE_URL}/api/volatility/markets", timeout=60)
        assert r.status_code == 200
        assert time.time() - t < 1.5, time.time() - t

    def test_unauth(self):
        assert requests.get(f"{BASE_URL}/api/volatility/markets").status_code == 401

    def test_history(self, s):
        t = time.time()
        r = s.get(f"{BASE_URL}/api/volatility/markets/history", timeout=90)
        print("history took", round(time.time() - t, 2))
        assert r.status_code == 200, r.text
        ms = r.json()["markets"]
        assert [m["key"] for m in ms] == KEYS
        for m in ms:
            assert "limit" in m and isinstance(m["series"], list)
            print(m["key"], len(m["series"]), m["limit"], m["basis"])
            for p in m["series"][:3]:
                assert isinstance(p["t"], int) and isinstance(p["v"], float)
            if len(m["series"]) >= 10:
                assert m["limit"] is not None


# red_skip setting
class TestSettings:
    def test_default_and_persist(self, s):
        assert s.get(f"{BASE_URL}/api/settings").json()["red_skip"] is True
        assert s.put(f"{BASE_URL}/api/settings", json={"red_skip": False}).status_code == 200
        assert s.get(f"{BASE_URL}/api/settings").json()["red_skip"] is False
        assert s.put(f"{BASE_URL}/api/settings", json={"red_skip": True}).status_code == 200
        assert s.get(f"{BASE_URL}/api/settings").json()["red_skip"] is True


def wait_sig(s, sid, n=100):
    sig = None
    for _ in range(n):
        time.sleep(1)
        sig = next((x for x in s.get(f"{BASE_URL}/api/signals").json() if x["id"] == sid), None)
        if sig and sig["status"] in ("done", "skipped", "error"):
            break
    return sig


# e2e via API (zone depends on live market)
class TestSignalE2E:
    def test_red_skip_on(self, s):
        r = s.post(f"{BASE_URL}/api/signals/test", json={"text": "EUR/USD вверх 1 мин"}, timeout=60).json()
        sig = wait_sig(s, r["id"])
        print("ON:", sig["status"], sig.get("note"), sig.get("vol"))
        assert sig.get("vol"), "vol not tagged"
        for k in ("bbw", "atr", "danger", "basis", "limit", "ind"):
            assert k in sig["vol"]
        n = run(db.trades.count_documents({"signal_id": r["id"]}))
        if sig["vol"]["danger"]:
            assert sig["status"] == "skipped" and sig["note"].startswith("Пропущен: красная зона")
            assert sig.get("vol_skip") is True
            assert n == 0
        else:
            assert sig["status"] == "done" and n > 0

    def test_red_skip_off(self, s):
        s.put(f"{BASE_URL}/api/settings", json={"red_skip": False})
        r = s.post(f"{BASE_URL}/api/signals/test", json={"text": "GBP/USD вниз 1 мин"}, timeout=60).json()
        sig = wait_sig(s, r["id"])
        time.sleep(3)
        sig = next(x for x in s.get(f"{BASE_URL}/api/signals").json() if x["id"] == r["id"])
        print("OFF:", sig["status"], sig.get("note"), sig.get("vol"))
        s.put(f"{BASE_URL}/api/settings", json={"red_skip": True})
        assert sig["status"] == "done"
        assert run(db.trades.count_documents({"signal_id": r["id"]})) > 0
        assert sig.get("vol"), "vol not tagged when red_skip off"


# engine.execute with forced red zone (unit)
class TestEngineUnit:
    def _setup(self, mp, danger, red_skip):
        uid = f"TEST_u26_{uuid.uuid4().hex[:8]}"
        sid = f"TEST_sig_{uuid.uuid4().hex[:8]}"
        calls = []

        async def fake_ind(po, a, b):
            return {"bbw": 0.1234, "atr": 0.0456, "pctl": 90}

        async def fake_th(*a):
            return {"n": 0, "threshold": None}

        async def fake_run(ctx, p, s):
            calls.append(1)

        async def fake_settings(u):
            return {**DEFAULT_SETTINGS, "red_skip": red_skip, "notify_virtual": False, "auto_disable_wr": 0}

        mp.setattr(volatility, "indicators", fake_ind)
        mp.setattr(volatility, "threshold", fake_th)
        mp.setattr(volatility, "zone", lambda th, v: {"bbw": v["bbw"], "atr": v["atr"], "danger": danger, "basis": "day", "limit": 90, "ind": "bbw"})
        mp.setattr(engine, "run_virtual", fake_run)
        mp.setattr(engine, "run_real", fake_run)
        mp.setattr(engine, "get_settings", fake_settings)
        mp.setattr(engine, "po_for", lambda u: None)
        run(db.signals.insert_one({"id": sid, "user_id": uid, "status": "pending", "text": "TEST"}))
        return uid, sid, calls

    def _exec(self, uid, sid):
        p = {"po_asset": "EURUSD", "asset": "EURUSD", "direction": "call", "expiry_seconds": 60}
        run(engine.execute(uid, sid, p, None))
        run(asyncio.sleep(0.3))
        d = run(db.signals.find_one({"id": sid}, {"_id": 0}))
        run(db.signals.delete_one({"id": sid}))
        return d

    def test_red_on_skips(self, monkeypatch):
        uid, sid, calls = self._setup(monkeypatch, True, True)
        d = self._exec(uid, sid)
        assert d["status"] == "skipped" and d["vol_skip"] is True
        assert d["note"] == "Пропущен: красная зона волатильности (σ 0.123)"
        assert d["vol"]["danger"] is True
        assert calls == []

    def test_red_off_trades(self, monkeypatch):
        uid, sid, calls = self._setup(monkeypatch, True, False)
        d = self._exec(uid, sid)
        assert d["status"] == "done" and not d.get("vol_skip")
        assert len(calls) == 2
        assert d["vol"]["danger"] is True

    def test_green_on_trades(self, monkeypatch):
        uid, sid, calls = self._setup(monkeypatch, False, True)
        d = self._exec(uid, sid)
        assert d["status"] == "done" and len(calls) == 2


# Daily report line
class TestReport:
    def test_build_report(self, monkeypatch):
        async def fake_ml(uid):
            return {"markets": [{"key": "forex", "title": "Forex", "bbw": 0.106, "atr": 0.01, "danger": False, "ind": "bbw"},
                                {"key": "crypto", "title": "Крипта", "bbw": 0.3, "atr": 0.2222, "danger": True, "ind": "atr"},
                                {"key": "stocks", "title": "Акции", "bbw": None, "danger": None}]}
        monkeypatch.setattr(volatility, "market_levels", fake_ml)
        txt = run(reports.build_report("TEST_nouser", {"tg_channels": [], "yt_channels": []}, "2026-01-10T00:00:00+00:00"))
        print(txt)
        assert txt.splitlines()[-1] == "Волатильность: 🟢 Forex 0.106 · 🔴 Крипта 0.222"

    def test_build_report_live(self):
        txt = run(reports.build_report("TEST_nouser2", {"tg_channels": [], "yt_channels": []}, "2026-01-10T00:00:00+00:00"))
        print(txt)
        assert txt.splitlines()[-1].startswith("Волатильность: ")
