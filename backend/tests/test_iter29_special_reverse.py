# Iteration 29: Спецпроекты reverse mode (off/on/auto), mirror tracking, latency-bucket analysis, stats API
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
API = f"{BASE_URL}/api/special"

LOOP = asyncio.new_event_loop()
asyncio.set_event_loop(LOOP)


def run(c):
    return LOOP.run_until_complete(c)


from db import db  # noqa: E402
import special  # noqa: E402

CREATED = []
FAKE_PIDS = []


@pytest.fixture(scope="module")
def s():
    x = requests.Session()
    r = x.post(f"{BASE_URL}/api/auth/login", json={"email": "voicetest1@example.com", "password": "Voice12345"})
    if r.status_code != 200:
        pytest.skip("login failed")
    x.uid = r.json().get("user_id") or x.get(f"{BASE_URL}/api/auth/me").json()["user_id"]
    yield x
    for pid in CREATED:
        run(db.trades.delete_many({"project_id": pid, "user_id": x.uid}))
        x.delete(f"{API}/projects/{pid}")
    for pid in FAKE_PIDS:
        run(db.trades.delete_many({"project_id": pid}))


def row(lat, result, rev=False, amount=10, pay=90):
    prof = round(amount * pay / 100, 2) if result == "win" else -amount
    mres = "loss" if result == "win" else "win"
    mprof = -amount if mres == "loss" else round(amount * pay / 100, 2)
    return {"status": "closed", "latency_ms": lat, "result": result, "profit": prof, "reversed": rev,
            "mirror": {"direction": "put", "result": mres, "profit": mprof}}


def as_trader(lat, n, wins, rev=False):
    """n rows at latency lat where the TRADER direction wins `wins` times."""
    out = []
    for i in range(n):
        trader_win = i < wins
        if rev:  # real bet was opposite: real wins when trader loses
            out.append(row(lat, "loss" if trader_win else "win", rev=True))
        else:
            out.append(row(lat, "win" if trader_win else "loss"))
    return out


# ---------- analyse() unit ----------
class TestAnalyse:
    def test_auto_threshold_4000(self):
        rows = []
        for lat in (1000, 2500, 3500):
            rows += as_trader(lat, 25, 18)
        for lat in (4500, 6000, 8000, 12000):
            rows += as_trader(lat, 25, 6)
        a = special.analyse(rows)
        assert a["threshold_ms"] == 4000, a
        assert a["recommend"] == "auto"
        assert a["min_n"] == 20
        assert len(a["buckets"]) == 7
        b = {x["from_ms"]: x for x in a["buckets"]}
        assert b[0]["better"] == "copy" and b[4000]["better"] == "rev"
        assert b[10000]["to_ms"] is None and b[0]["to_ms"] == 2000
        assert "4" in a["text"]

    def test_all_reverse_on(self):
        rows = []
        for lat in (1000, 2500, 5500):
            rows += as_trader(lat, 22, 5)
        a = special.analyse(rows)
        assert a["threshold_ms"] == 0 and a["recommend"] == "on"

    def test_copy_better_off(self):
        rows = []
        for lat in (1000, 4500, 11000):
            rows += as_trader(lat, 22, 17)
        a = special.analyse(rows)
        assert a["threshold_ms"] is None and a["recommend"] == "off"

    def test_insufficient_data(self):
        rows = as_trader(1000, 19, 2) + as_trader(5000, 10, 1)
        a = special.analyse(rows)
        assert a["recommend"] is None and a["threshold_ms"] is None
        assert "Мало данных" in a["text"]
        assert all(b["better"] is None for b in a["buckets"])
        assert a["buckets"][0]["n"] == 19

    def test_reversed_rows_swap(self):
        # trader wins 18/25 in all rows but real bets were reversed -> copy (trader) must still be better
        rows = as_trader(1000, 25, 18, rev=True)
        a = special.analyse(rows)
        b0 = a["buckets"][0]
        assert b0["copy_w"] == 18 and b0["rev_w"] == 7
        assert b0["better"] == "copy" and a["recommend"] == "off"

    def test_skips_non_closed_and_no_mirror(self):
        rows = [{"status": "open", "latency_ms": 1000}, {"status": "closed", "latency_ms": 1000, "result": "win", "profit": 9},
                {"status": "error", "latency_ms": None}]
        a = special.analyse(rows)
        assert sum(b["n"] for b in a["buckets"]) == 0


# ---------- reverse_mode API ----------
class TestReverseModeAPI:
    def test_default_off_and_put(self, s):
        r = s.post(f"{API}/projects", json={"name": "TEST_rev29", "url": ""})
        assert r.status_code == 200, r.text
        p = r.json()
        CREATED.append(p["id"])
        assert p["reverse_mode"] == "off"
        base = {"name": "TEST_rev29", "url": "", "enabled": True, "min_stake": 1, "max_stake": 50, "daily_stop": 0}
        for m in ("on", "auto", "off"):
            u = s.put(f"{API}/projects/{p['id']}", json={**base, "reverse_mode": m})
            assert u.status_code == 200 and u.json()["reverse_mode"] == m
            lst = [x for x in s.get(f"{API}/projects").json() if x["id"] == p["id"]][0]
            assert lst["reverse_mode"] == m
        bad = s.put(f"{API}/projects/{p['id']}", json={**base, "reverse_mode": "maybe"})
        assert bad.status_code == 422

    def test_stats_with_seeded_trades(self, s):
        pid = CREATED[0]
        docs = []
        rows = []
        for lat in (1000, 2500, 3500):
            rows += as_trader(lat, 25, 18)
        for lat in (4500, 6000, 8000, 12000):
            rows += as_trader(lat, 25, 6)
        for i, r in enumerate(rows):
            docs.append({**r, "id": f"TEST_{uuid.uuid4().hex}", "user_id": s.uid, "kind": "special", "project_id": pid,
                         "asset": "EURUSD_otc", "direction": "call", "trader_direction": "call", "amount": 10,
                         "expiry_seconds": 60, "account": "demo", "opened_at": f"2025-01-01T00:{i // 60:02d}:{i % 60:02d}+00:00"})
        run(db.trades.insert_many([dict(d) for d in docs]))
        st = s.get(f"{API}/projects/{pid}/stats")
        assert st.status_code == 200, st.text
        d = st.json()
        an = d["analysis"]
        assert set(an) >= {"buckets", "threshold_ms", "recommend", "text", "min_n"}
        assert an["threshold_ms"] == 4000 and an["recommend"] == "auto"
        m = d["mirror"]
        assert m["trades"] == len(rows)
        assert m["wins"] + m["losses"] == len(rows)
        assert m["wins"] == len(rows) - d["wins"]
        exp_profit = round(sum(r["mirror"]["profit"] for r in rows), 2)
        assert m["profit"] == exp_profit
        assert d["trades"] == len(rows) and d["latency_avg"] > 0


# ---------- copy_trade direction & mirror (mocked PO) ----------
class FakeClient:
    def __init__(self, result, profit):
        self.calls = []
        self.res = (result, profit)

    async def buy(self, asset, amount, exp):
        self.calls.append(("call", asset, amount))
        return "tid1", None

    async def sell(self, asset, amount, exp):
        self.calls.append(("put", asset, amount))
        return "tid1", None

    async def check_win(self, tid, timeout_seconds=0):
        return {"result": self.res[0], "profit": self.res[1]}


class FakePO:
    connected = True
    account = "demo"

    def __init__(self, result="win", profit=9):
        self.client = FakeClient(result, profit)

    async def balance(self):
        return 1000

    async def payout(self, asset):
        return 85


def _run_copy(mode, captured_ago, result="win", profit=9, thr=None):
    pid = f"TEST_fake_{uuid.uuid4().hex[:8]}"
    FAKE_PIDS.append(pid)
    po = FakePO(result, profit)
    special._po[pid] = po
    if thr is not None:
        special._thr_cache[pid] = thr
    p = {"id": pid, "name": "TEST_fake", "min_stake": 10, "max_stake": 10, "daily_stop": 0, "account": "demo", "reverse_mode": mode}
    t = {"asset": "EURUSD", "otc": True, "direction": "call", "expiry": 60, "amount": 10}
    run(special.copy_trade("TEST_uid_iter29", p, t, time.time() - captured_ago, 1000))
    rec = run(db.trades.find_one({"project_id": pid}, {"_id": 0}))
    special._po.pop(pid, None)
    special._thr_cache.pop(pid, None)
    return rec, po


class TestCopyTrade:
    def test_mode_on_reverses(self):
        rec, po = _run_copy("on", 0.5)
        assert rec["reversed"] is True and rec["direction"] == "put" and rec["trader_direction"] == "call"
        assert po.client.calls[0][0] == "put"
        assert rec["status"] == "closed" and rec["result"] == "win"
        assert rec["mirror"] == {"direction": "call", "result": "loss", "profit": -10}

    def test_mode_off(self):
        rec, po = _run_copy("off", 6)
        assert rec["reversed"] is False and rec["direction"] == "call" and po.client.calls[0][0] == "call"

    def test_auto_slow_reversed(self):
        rec, po = _run_copy("auto", 5, thr=3000)
        assert rec["reversed"] is True and rec["direction"] == "put"

    def test_auto_fast_not_reversed(self):
        rec, po = _run_copy("auto", 1, thr=3000)
        assert rec["reversed"] is False and rec["direction"] == "call"

    def test_loss_mirror_win_payout(self):
        rec, po = _run_copy("off", 1, result="loss", profit=-10)
        assert rec["result"] == "loss"
        assert rec["mirror"] == {"direction": "put", "result": "win", "profit": 8.5}
        assert rec["payout"] == 85

    def test_win_payout_from_profit(self):
        rec, _ = _run_copy("off", 1, result="win", profit=9.2)
        assert rec["payout"] == 92.0
        assert rec["mirror"]["profit"] == -10
