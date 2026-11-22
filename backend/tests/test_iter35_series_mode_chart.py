# Iteration 35: special projects 4th mode «Серии по 10» (series.py unit + state machine, copy_trade hooks,
# /series & /series-tune API, series_view) and project chart lines auto/trader/bal_demo/bal_real per account
import os
import sys
import uuid
import time
import asyncio
from datetime import datetime, timezone, timedelta
import pytest
import requests

sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv  # noqa: E402
load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"

LOOP = asyncio.new_event_loop()
asyncio.set_event_loop(LOOP)


def run(c):
    return LOOP.run_until_complete(c)


from db import db  # noqa: E402
import series  # noqa: E402
import special  # noqa: E402
import volatility  # noqa: E402

FAKE_TRADES, PIDS = [], []


def login(email, pw):
    x = requests.Session()
    r = x.post(f"{API}/auth/login", json={"email": email, "password": pw})
    if r.status_code != 200:
        pytest.skip(f"login failed {email}")
    x.uid = x.get(f"{API}/auth/me").json()["user_id"]
    return x


@pytest.fixture(scope="module")
def vs():
    x = login("voicetest1@example.com", "Voice12345")
    yield x
    if FAKE_TRADES:
        run(db.trades.delete_many({"id": {"$in": FAKE_TRADES}}))
    for pid in PIDS:
        x.delete(f"{API}/special/projects/{pid}")


def mkproj(vs, **kw):
    r = vs.post(f"{API}/special/projects", json={"name": "TEST_iter35", "enabled": False, **kw})
    assert r.status_code == 200, r.text
    PIDS.append(r.json()["id"])
    return run(db.projects.find_one({"id": r.json()["id"]}, {"_id": 0}))


def row(copy_pl, rev_pl, lat=1000, t=None, amount=10, reversed_=False):
    real, mir = (rev_pl, copy_pl) if reversed_ else (copy_pl, rev_pl)
    return {"status": "closed", "profit": real, "reversed": reversed_, "latency_ms": lat, "amount": amount,
            "mirror": {"profit": mir, "result": "win" if mir > 0 else "loss"},
            "opened_at": (t or datetime.now(timezone.utc)).isoformat()}


# ---- series.py unit ----
def test_outcomes_and_pick():
    assert series.outcomes(row(8, -10)) == (8, -10)
    assert series.outcomes(row(8, -10, reversed_=True)) == (8, -10)
    assert series.outcomes({"status": "skipped", "virtual": {"trader": -10, "reverse": 8}}) == (-10, 8)
    assert series.outcomes({"status": "error"}) is None
    assert series.pick([row(8, -10)] * 30, None, 0) == "copy"
    assert series.pick([row(-10, 8)] * 30, None, 0) == "rev"
    # auto by delay wins: slow trades reverse-better, fast copy-better
    rows = [row(8, -10, lat=500)] * 15 + [row(-10, 8, lat=6000)] * 15
    assert series.pick(rows, 5000, 6000) == "rev"
    assert series.pick(rows, 5000, 100) == "copy"
    # only last 30 count
    assert series.pick([row(-10, 8)] * 50 + [row(8, -10)] * 30, None, 0) == "copy"


def test_pause_for():
    assert series.pause_for(5, 10, 30) == 30
    assert series.pause_for(0, 10, 30) == 30
    assert series.pause_for(-50, 10, 30) == pytest.approx(30 * 2.5)
    assert series.pause_for(-100, 10, 30) == 120
    assert series.pause_for(-1000, 10, 30) == 120


def test_simulate_and_tune():
    base = datetime(2025, 12, 1, 10, tzinfo=timezone.utc)
    rows = [row(8 if i % 3 else -10, -10 if i % 3 else 8, t=base + timedelta(minutes=2 * i)) for i in range(60)]
    s = series.simulate(series.prepare_rows(rows, "UTC"), 30, 0, 0)
    assert set(s) >= {"profit", "dd", "trades", "series"} and s["trades"] > 0
    assert series.tune(rows[:29], "UTC") is None
    r = series.tune(rows, "UTC")
    assert r is not None
    for k in ("pause_loss", "pause_win", "max_day", "profit", "series_per_day", "base_profit", "n", "days"):
        assert k in r, k
    assert r["pause_loss"] in series.PAUSE_LOSS and r["pause_win"] in series.PAUSE_WIN and r["max_day"] in series.MAX_DAY
    assert r["n"] == 60
    assert r["profit"] >= r["base_profit"] - 1e-9


def test_state_machine(vs):
    p = mkproj(vs, reverse_mode="series")
    run(db.projects.update_one({"id": p["id"]}, {"$set": {"series": {"auto": False, "max_day": 1, "pause_loss": 30, "pause_win": 0}}}))
    assert run(series.gate(vs.uid, p)) is None
    # positive series → no pause
    for _ in range(10):
        run(series.opened(vs.uid, p))
        run(series.on_close(p, 5, 10))
    st = run(db.projects.find_one({"id": p["id"]}))["series_state"]
    assert st["n"] == 0 and st["today"] == 1 and st.get("paused_until") is None and st["open"] == 0
    # daily limit 1 reached → blocks new series start
    g = run(series.gate(vs.uid, p))
    assert g and "лимит" in g, g
    # but a running series is not blocked
    run(db.projects.update_one({"id": p["id"]}, {"$set": {"series.max_day": 0}}))
    run(series.opened(vs.uid, p))
    run(db.projects.update_one({"id": p["id"]}, {"$set": {"series.max_day": 1}}))
    assert run(series.gate(vs.uid, p)) is None  # open trade in series
    run(series.on_close(p, -10, 10))
    assert run(series.gate(vs.uid, p)) is None  # n=1 running series
    # on_error decrements open
    run(series.opened(vs.uid, p))
    assert run(db.projects.find_one({"id": p["id"]}))["series_state"]["open"] == 1
    run(series.on_error(p))
    assert run(db.projects.find_one({"id": p["id"]}))["series_state"]["open"] == 0
    # finish negative series: 9 more losses → pause
    for _ in range(9):
        run(series.opened(vs.uid, p))
        run(series.on_close(p, -10, 10))
    st = run(db.projects.find_one({"id": p["id"]}))["series_state"]
    assert st["n"] == 0 and st["paused_until"] and st["paused_until"] > time.time() + 100 * 60
    g = run(series.gate(vs.uid, p))
    assert g and "пауза" in g, g
    v = series.view(run(db.projects.find_one({"id": p["id"]}, {"_id": 0})))
    assert v["fact"]["series"] == 2 and v["fact"]["pause_neg_avg"] == 120 and v["fact"]["pause_pos_avg"] == 0


# ---- copy_trade hooks ----
class FakeClient:
    def __init__(self):
        self.calls = []

    async def buy(self, asset, amount, exp):
        self.calls.append(("call", asset, amount))
        return "tid1", None

    async def sell(self, asset, amount, exp):
        self.calls.append(("put", asset, amount))
        return "tid1", None

    async def check_win(self, tid, timeout_seconds=0):
        return {"result": "loss", "profit": -10}

    async def ticks(self, asset, window):
        return []


class FakePO:
    connected = True
    account = "demo"

    def __init__(self):
        self.client = FakeClient()

    async def balance(self):
        return 1000

    async def payout(self, asset):
        return 90


def _patch(monkeypatch):
    async def fake_ind(po, a, b):
        return {"bbw": 0.01, "atr": 0.01}

    async def none(*a, **k):
        return None
    monkeypatch.setattr(volatility, "indicators", fake_ind)
    monkeypatch.setattr(special, "main_zone", none)
    monkeypatch.setattr(special, "vol_zone", none)
    monkeypatch.setattr(special, "refresh_threshold", none)
    import delay
    monkeypatch.setattr(delay, "track", none)


def _copy(vs, p):
    po = FakePO()
    special._po[p["id"]] = po
    before = {x["id"] for x in run(db.trades.find({"project_id": p["id"]}, {"id": 1}).to_list(500))}
    run(special.copy_trade(vs.uid, p, {"asset": "EURUSD", "otc": True, "direction": "call", "expiry": 60, "amount": 10}, time.time(), 1000))
    new = [x for x in run(db.trades.find({"project_id": p["id"]}, {"_id": 0}).to_list(500)) if x["id"] not in before]
    FAKE_TRADES.extend(x["id"] for x in new)
    assert len(new) == 1
    return new[0], po


def test_copy_trade_series_gate_skip(vs, monkeypatch):
    _patch(monkeypatch)
    p = mkproj(vs, reverse_mode="series")
    run(db.projects.update_one({"id": p["id"]}, {"$set": {"series_state": {"paused_until": time.time() + 3600, "n": 0, "open": 0}}}))
    t, po = _copy(vs, p)
    assert t["status"] == "skipped" and t["skip_reason"] == "series" and "пауза" in t["error"], t
    assert po.client.calls == []
    st = vs.get(f"{API}/special/projects/{p['id']}/stats").json()
    assert st["errors"] == 0


def test_copy_trade_series_open_close(vs, monkeypatch):
    _patch(monkeypatch)
    p = mkproj(vs, reverse_mode="series")
    t, po = _copy(vs, p)
    assert t["status"] == "closed" and t["reverse_mode"] == "series", t
    assert len(po.client.calls) == 1
    st = run(db.projects.find_one({"id": p["id"]}))["series_state"]
    assert st["n"] == 1 and st["open"] == 0 and st["today"] == 1 and st["pnl"] == -10


# ---- API ----
def test_put_series_mode_and_set_series(vs):
    p = mkproj(vs)
    r = vs.put(f"{API}/special/projects/{p['id']}", json={"name": "TEST_iter35", "enabled": False, "reverse_mode": "series"})
    assert r.status_code == 200 and r.json()["reverse_mode"] == "series", r.text
    assert vs.put(f"{API}/special/projects/{p['id']}", json={"name": "x", "reverse_mode": "bad"}).status_code == 422
    sv = r.json()["series_view"]
    for k in ("auto", "max_day", "pause_loss", "pause_win", "rec", "state", "fact"):
        assert k in sv
    r = vs.post(f"{API}/special/projects/{p['id']}/series", json={"auto": False, "max_day": 3, "pause_loss": 45, "pause_win": 5})
    assert r.status_code == 200, r.text
    sv = r.json()["series_view"]
    assert sv["auto"] is False and sv["max_day"] == 3 and sv["pause_loss"] == 45 and sv["pause_win"] == 5
    got = [x for x in vs.get(f"{API}/special/projects").json() if x["id"] == p["id"]][0]["series_view"]
    assert got["max_day"] == 3 and got["pause_loss"] == 45
    assert vs.post(f"{API}/special/projects/{p['id']}/series", json={"auto": False, "max_day": -1}).status_code == 422


def _seed(vs, pid, n=40):
    base = datetime.now(timezone.utc) - timedelta(days=2)
    for i in range(n):
        acc = "demo" if i % 2 == 0 else "real"
        win = i % 3 != 0
        tid = "TEST_s35_" + uuid.uuid4().hex[:8]
        FAKE_TRADES.append(tid)
        prof = 9 if win else -10
        bb = 1000 + i
        t = base + timedelta(minutes=5 * i)
        run(db.trades.insert_one({"id": tid, "user_id": vs.uid, "kind": "special", "project_id": pid, "status": "closed", "account": acc,
                                  "result": "win" if win else "loss", "profit": prof, "amount": 10, "payout": 90, "reversed": False,
                                  "latency_ms": 2000 + 200 * i, "mirror": {"direction": "put", "result": "loss" if win else "win", "profit": -10 if win else 9},
                                  "bal_before": bb, "bal_after": bb + prof, "delay": {"lag_s": 2.0, "hyp_result": "win" if i % 2 else "loss"},
                                  "opened_at": t.isoformat(), "closed_at": (t + timedelta(minutes=1)).isoformat(), "asset": "EURUSD_otc", "direction": "call"}))


def test_series_tune_api(vs):
    p = mkproj(vs, reverse_mode="series")
    r = vs.post(f"{API}/special/projects/{p['id']}/series-tune")
    assert r.status_code == 200 and r.json()["series_view"]["rec"] is None
    _seed(vs, p["id"], 40)
    r = vs.post(f"{API}/special/projects/{p['id']}/series-tune")
    assert r.status_code == 200, r.text
    sv = r.json()["series_view"]
    rec = sv["rec"]
    assert rec and rec["n"] == 40 and "series_per_day" in rec
    assert sv["auto"] is True and sv["pause_loss"] == rec["pause_loss"] and sv["max_day"] == rec["max_day"]
    # manual: auto=false keeps manual values even after tune
    r = vs.post(f"{API}/special/projects/{p['id']}/series", json={"auto": False, "max_day": 7, "pause_loss": 33, "pause_win": 2})
    r = vs.post(f"{API}/special/projects/{p['id']}/series-tune")
    sv = r.json()["series_view"]
    assert sv["max_day"] == 7 and sv["pause_loss"] == 33 and sv["rec"]


def test_chart_accounts(vs):
    p = mkproj(vs)
    _seed(vs, p["id"], 40)
    a = vs.get(f"{API}/special/projects/{p['id']}/chart").json()
    for k in ("balances", "equity", "auto_threshold_ms", "trader_n"):
        assert k in a, k
    last = a["equity"][-1]
    for k in ("copy", "reverse", "auto", "trader", "bal_demo", "bal_real"):
        assert k in last, k
    assert set(a["balances"]) == {"demo", "real"} and a["trader_n"] == 40
    assert len(a["equity"]) == 41
    d = vs.get(f"{API}/special/projects/{p['id']}/chart?account=demo").json()
    assert len(d["equity"]) == 21 and set(d["balances"]) == {"demo"} and "bal_real" not in d["equity"][-1]
    rl = vs.get(f"{API}/special/projects/{p['id']}/chart?account=real").json()
    assert len(rl["equity"]) == 21 and set(rl["balances"]) == {"real"}
    assert d["balances"]["demo"]["start"] == 1000 and rl["balances"]["real"]["start"] == 1001
    # copy line equals sum profits
    exp = sum(9 if i % 3 != 0 else -10 for i in range(40))
    assert last["copy"] == exp
