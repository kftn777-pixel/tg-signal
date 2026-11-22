# Iteration 33: chartx.channel_split / time_stats, /api/stats channels+time_stats, special.main_zone,
# copy_trade vol_main skip, PUT projects vol_skip_main + payout_auto, payout-tune scope, project chart, watch fixes
import os
import sys
import uuid
import time
import asyncio
import inspect
from datetime import datetime, timedelta, timezone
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
import chartx  # noqa: E402
import special  # noqa: E402
import volatility  # noqa: E402
import watch  # noqa: E402

FAKE_TRADES = []
PIDS = []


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
    r = vs.post(f"{API}/special/projects", json={"name": "TEST_iter33", "enabled": False, **kw})
    assert r.status_code == 200, r.text
    PIDS.append(r.json()["id"])
    return r.json()


T0 = datetime(2025, 6, 2, 10, 0, tzinfo=timezone.utc)


def row(i, ch, mins, profit, bal):
    t = (T0 + timedelta(minutes=mins)).isoformat()
    return {"id": f"r{i}", "channel_id": ch, "opened_at": t, "closed_at": t, "profit": profit, "balance_after": bal,
            "result": "win" if profit > 0 else "loss"}


# ---- chartx unit ----
def test_channel_split_and_rejoin():
    rows = [row(1, "A", 0, 10, 1010), row(2, "B", 5, -10, 1000), row(3, "A", 10, 8, 1008),
            row(4, "B", 15, 8, 1016), row(5, "A", 60, 5, 1021), row(6, "A", 70, 5, 1026)]
    out, names = chartx.channel_split(rows, {"A": "Chan A"})
    assert names == {"c0": "Chan A", "c1": "B"}
    assert "r1" not in out
    # split starts at r2: base = 1010 (balance before r2)
    assert out["r2"]["pre"] == {"c0": 1010, "c1": 1010} and out["r2"]["end"] is False
    assert out["r2"]["vals"] == {"c0": 1010, "c1": 1000}
    assert out["r3"]["vals"] == {"c0": 1018, "c1": 1000}
    assert out["r4"]["vals"] == {"c0": 1018, "c1": 1008}
    # base + deltas == total balance
    assert round(1010 + 8 - 10 + 8, 2) == 1016
    # r5 is 45 min after B's last trade -> only A active -> rejoin at total
    assert out["r5"]["end"] is True and out["r5"]["vals"] == {"c0": 1021, "c1": 1021}
    assert "r6" not in out


def test_time_stats_unit():
    rows = [row(i, "A", i * 60, 1 if i % 2 else -1, 1000) for i in range(30)]
    ts = chartx.time_stats(rows, "UTC")
    assert set(ts) == {"hours", "days", "overall", "n", "tz", "day_names"}
    assert ts["n"] == 30 and ts["overall"] == 50.0 and len(ts["day_names"]) == 7
    assert ts["hours"]["10"]["n"] >= 1 and "wr" in ts["hours"]["10"]
    assert chartx.time_stats([], "UTC")["overall"] is None


# ---- /api/stats ----
def test_stats_channels_time_stats(vs):
    r = vs.get(f"{API}/stats")
    assert r.status_code == 200, r.text
    d = r.json()
    assert isinstance(d["channels"], dict)
    ts = d["time_stats"]
    assert set(ts) >= {"hours", "days", "overall", "n", "tz", "day_names"}
    pts = d["equity"][1:]
    # equity may be empty right after a virtual reset (iter34: only post-reset trades counted)
    assert all("h" in p and "wd" in p for p in pts)
    assert all(0 <= p["h"] <= 23 and 0 <= p["wd"] <= 6 for p in pts)
    for k in d["channels"]:
        assert k.startswith("c")


def test_stats_admin_readonly():
    a = login("kftn777@gmail.com", "Stk5zSjnoljyOG")
    d = a.get(f"{API}/stats").json()
    keys = set(d["channels"])
    with_split = [p for p in d["equity"] if any(k in p for k in keys)]
    print("admin channels", d["channels"], "split points", len(with_split), "ts n", d["time_stats"]["n"])
    assert all(p.get("h") is not None for p in d["equity"][1:])


# ---- main_zone ----
def _ins_virtual(uid, asset, n=40):
    docs = []
    for i in range(n):
        hi = i >= n * 0.6
        docs.append({"id": f"TEST_iter33_{uuid.uuid4().hex}", "user_id": uid, "kind": "virtual", "strategy": "fixed", "status": "closed",
                     "asset": asset, "result": "loss" if hi else ("win" if i % 4 else "loss"), "profit": -10 if hi else (8 if i % 4 else -10),
                     "vol": {"bbw": 0.001 * (i + 1), "atr": 0.0005 * (i + 1)},
                     "opened_at": (datetime.now(timezone.utc) - timedelta(days=2, minutes=-i)).isoformat(),
                     "closed_at": (datetime.now(timezone.utc) - timedelta(days=2, minutes=-i - 1)).isoformat()})
    FAKE_TRADES.extend(d["id"] for d in docs)
    run(db.trades.insert_many([dict(d) for d in docs]))


def test_main_zone(vs):
    _ins_virtual(vs.uid, "AAPL")
    hi = {"bbw": 0.05, "atr": 0.03}
    lo = {"bbw": 0.002, "atr": 0.001}
    z = run(special.main_zone(vs.uid, "#AAPL_otc", hi))
    assert z and z["src"] == "pair" and z["danger"] is True, z
    z2 = run(special.main_zone(vs.uid, "#AAPL", lo))
    assert z2 and z2["danger"] is False
    zm = run(special.main_zone(vs.uid, "#MSFT_otc", hi))
    assert zm and zm["src"] == "market" and zm["danger"] is True, zm
    assert run(special.main_zone(vs.uid, "#AAPL", None)) is None
    # no history at all for crypto-like asset -> None
    assert run(special.main_zone("TEST_nouser_iter33", "EURUSD", hi)) is None


# ---- copy_trade vol_main ----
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
        return {"result": "win", "profit": 8}


class FakePO:
    connected = True
    account = "demo"

    def __init__(self):
        self.client = FakeClient()

    async def balance(self):
        return 1000

    async def payout(self, asset):
        return 90


def _copy(vs, monkeypatch, p, danger):
    async def fake_ind(po, a, b):
        return {"bbw": 0.01, "atr": 0.01}

    async def fake_main(uid, asset, vol):
        return {"bbw": 0.01, "atr": 0.01, "danger": danger, "basis": "threshold", "limit": 0.005, "ind": "bbw", "src": "pair"}

    async def fake_vz(uid, pid, asset, vol):
        return None
    monkeypatch.setattr(volatility, "indicators", fake_ind)
    monkeypatch.setattr(special, "main_zone", fake_main)
    monkeypatch.setattr(special, "vol_zone", fake_vz)
    po = FakePO()
    special._po[p["id"]] = po
    before = {x["id"] for x in run(db.trades.find({"project_id": p["id"]}, {"id": 1}).to_list(100))}
    run(special.copy_trade(vs.uid, p, {"asset": "EURUSD", "otc": True, "direction": "call", "expiry": 60, "amount": 10}, time.time(), 1000))
    rows = run(db.trades.find({"project_id": p["id"]}, {"_id": 0}).to_list(100))
    new = [x for x in rows if x["id"] not in before]
    FAKE_TRADES.extend(x["id"] for x in new)
    assert len(new) == 1
    return new[0], po


def test_copy_trade_vol_main_skip(vs, monkeypatch):
    p = mkproj(vs)
    p = run(db.projects.find_one({"id": p["id"]}, {"_id": 0}))
    assert p["vol_skip_main"] is True and p["vol_skip"] is True
    t, po = _copy(vs, monkeypatch, p, True)
    assert t["status"] == "skipped" and t["skip_reason"] == "vol_main", t
    assert t["vol_main"]["src"] == "pair" and "основной панели" in t["error"]
    assert po.client.calls == []
    st = vs.get(f"{API}/special/projects/{p['id']}/stats").json()
    assert st["vol_main_skipped"] == 1 and st["errors"] == 0
    rep = run(special.build_special_report(vs.uid, "2000-01-01"))
    assert "пропущено по σ основной панели: 1" in rep


def test_copy_trade_vol_main_off_or_green(vs, monkeypatch):
    p = mkproj(vs, vol_skip_main=False)
    p = run(db.projects.find_one({"id": p["id"]}, {"_id": 0}))
    t, po = _copy(vs, monkeypatch, p, True)
    assert t["status"] == "closed" and t.get("skip_reason") is None, t
    assert len(po.client.calls) == 1
    p2 = run(db.projects.find_one({"id": mkproj(vs)["id"]}, {"_id": 0}))
    t2, po2 = _copy(vs, monkeypatch, p2, False)
    assert t2["status"] == "closed" and t2["vol_main"]["danger"] is False


# ---- PUT project / payout-tune ----
def test_put_vol_skip_main_and_payout_auto(vs):
    p = mkproj(vs, min_payout=80, payout_auto=True)
    run(db.projects.update_one({"id": p["id"]}, {"$set": {"min_payout": 86}}))
    body = {"name": "TEST_iter33", "enabled": False, "vol_skip": True, "vol_skip_main": False, "min_payout": 70, "payout_auto": True}
    r = vs.put(f"{API}/special/projects/{p['id']}", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["vol_skip_main"] is False and r.json()["min_payout"] == 86
    g = [x for x in vs.get(f"{API}/special/projects").json() if x["id"] == p["id"]][0]
    assert g["vol_skip_main"] is False and g["min_payout"] == 86
    r = vs.put(f"{API}/special/projects/{p['id']}", json={**body, "payout_auto": False, "min_payout": 70})
    assert r.json()["min_payout"] == 70 and r.json()["payout_auto"] is False


def test_payout_tune_only_this_project(vs):
    a = mkproj(vs)
    b = mkproj(vs)
    run(db.projects.update_one({"id": b["id"]}, {"$set": {"payout_rec": "SENTINEL"}}))
    r = vs.post(f"{API}/special/projects/{a['id']}/payout-tune")
    assert r.status_code == 200
    assert r.json()["payout_rec"] is None
    bb = run(db.projects.find_one({"id": b["id"]}, {"_id": 0}))
    assert bb["payout_rec"] == "SENTINEL"


def test_project_chart_time_stats(vs):
    p = mkproj(vs)
    docs = []
    for i in range(5):
        t = (datetime.now(timezone.utc) - timedelta(hours=5 - i)).isoformat()
        docs.append({"id": f"TEST_iter33_{uuid.uuid4().hex}", "user_id": vs.uid, "kind": "special", "project_id": p["id"], "status": "closed",
                     "asset": "EURUSD_otc", "result": "win" if i % 2 else "loss", "profit": 8 if i % 2 else -10,
                     "mirror": {"result": "loss" if i % 2 else "win", "profit": -10 if i % 2 else 8}, "opened_at": t, "closed_at": t})
    FAKE_TRADES.extend(d["id"] for d in docs)
    run(db.trades.insert_many([dict(d) for d in docs]))
    r = vs.get(f"{API}/special/projects/{p['id']}/chart")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["time_stats"]["n"] == 5
    assert len(d["equity"]) == 6 and all("h" in e and "wd" in e for e in d["equity"][1:])
    assert d["equity"][-1]["copy"] == -14


# ---- watch fixes ----
def test_on_ssid_saved_unknown_start():
    t = datetime.now(timezone.utc)
    s = {"po_ssid_demo": "old", "po_ssid_meta": {"demo": {"saved_at": (t - timedelta(hours=10)).isoformat(), "fails": 1,
                                                          "first_fail_at": (t - timedelta(hours=1)).isoformat(), "unknown_start": True}}}
    ex = watch.on_ssid_saved(s, {"po_ssid_demo": "new"})
    assert ex["po_ssid_lifetimes"].get("demo") in (None, [])
    s["po_ssid_meta"]["demo"].pop("unknown_start")
    ex = watch.on_ssid_saved(s, {"po_ssid_demo": "new"})
    assert ex["po_ssid_lifetimes"]["demo"] == [9.0]


def test_tick_separate_try():
    src = inspect.getsource(watch.tick)
    assert src.count("try:") >= 3
