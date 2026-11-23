# Iteration 39: special project mode «ИИ-торговля» (aitrade.py): /ai endpoint, chart 'ai' line, stats ai_skipped,
# reverse_mode validation, settings preserved on mode switch, unit tests of NB/decide/walk/feats
import os
import sys
import time
from zoneinfo import ZoneInfo
import pytest
import requests

sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv  # noqa: E402
load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
import aitrade  # noqa: E402

EMAIL, PWD = "kftn777@gmail.com", "Stk5zSjnoljyOG"


@pytest.fixture(scope="module")
def s():
    ss = requests.Session()
    r = ss.post(f"{API}/auth/login", json={"email": EMAIL, "password": PWD})
    if r.status_code != 200:
        pytest.skip(f"login failed {r.status_code}")
    return ss


@pytest.fixture(scope="module")
def proj(s):
    ps = s.get(f"{API}/special/projects").json()
    p = next((x for x in ps if x["name"] == "AI test"), None)
    if not p:
        pytest.skip("AI test project missing")
    return p


def body(p, **kw):
    b = {k: p.get(k) for k in ("name", "url", "enabled", "min_stake", "max_stake", "daily_stop", "vol_skip", "vol_skip_main",
                               "min_payout", "payout_auto", "zone_auto", "zone_real", "exp_auto", "exp_min_s", "exp_min_vol", "reverse_mode")}
    b = {k: v for k, v in b.items() if v is not None}
    b.update(kw)
    return b


# --- API: /ai view
def test_ai_view(s, proj):
    r = s.get(f"{API}/special/projects/{proj['id']}/ai")
    assert r.status_code == 200, r.text
    d = r.json()
    for k in ("ready", "n", "stats", "table", "ping", "min_n", "base_wr", "last"):
        assert k in d
    assert d["ready"] is True and d["n"] == 80
    st = d["stats"]
    assert st["n"] == 80 and isinstance(st["ai_pl"], (int, float)) and isinstance(st["copy_pl"], (int, float))
    assert st["taken"] + st["pauses"] <= st["n"]
    assert isinstance(d["table"], list) and len(d["table"]) > 0
    assert all({"f", "v", "n", "wr"} <= set(x) for x in d["table"])
    print("AI stats", st, "ping", d["ping"])


def test_ai_ping_live(s, proj):
    s.get(f"{API}/special/projects/{proj['id']}/ai")
    time.sleep(4)
    d = s.get(f"{API}/special/projects/{proj['id']}/ai").json()
    assert d["ping"] is not None, "ping loop not producing samples"
    assert d["ping"]["n"] >= 2 and d["ping"]["avg"] > 0
    print("ping", d["ping"], d["ping_60"])


def test_ai_404_unknown(s):
    assert s.get(f"{API}/special/projects/nonexistent-xyz/ai").status_code == 404


def test_ai_requires_auth():
    assert requests.get(f"{API}/special/projects/x/ai").status_code in (401, 403)


# --- chart & stats
def test_chart_ai_line(s, proj):
    d = s.get(f"{API}/special/projects/{proj['id']}/chart").json()
    eq = d["equity"]
    assert len(eq) == 81 and all("ai" in e for e in eq)
    ai_last = eq[-1]["ai"]
    view = s.get(f"{API}/special/projects/{proj['id']}/ai").json()
    assert abs(ai_last - view["stats"]["ai_pl"]) < 0.05, (ai_last, view["stats"]["ai_pl"])
    print("chart ai last", ai_last, "copy last", eq[-1]["copy"])


def test_stats_ai_skipped(s, proj):
    d = s.get(f"{API}/special/projects/{proj['id']}/stats").json()
    assert "ai_skipped" in d and isinstance(d["ai_skipped"], int)


# --- PUT validation & persistence
def test_put_invalid_mode(s, proj):
    r = s.put(f"{API}/special/projects/{proj['id']}", json=body(proj, reverse_mode="bogus"))
    assert r.status_code == 422


def test_put_mode_switch_preserves_settings(s, proj):
    pid = proj["id"]
    orig = body(proj)
    try:
        r = s.put(f"{API}/special/projects/{pid}", json=body(proj, reverse_mode="off", exp_min_s=60, exp_min_vol="mid"))
        assert r.status_code == 200 and r.json()["reverse_mode"] == "off"
        cur = next(x for x in s.get(f"{API}/special/projects").json() if x["id"] == pid)
        r = s.put(f"{API}/special/projects/{pid}", json=body(cur, reverse_mode="ai"))
        assert r.status_code == 200
        got = next(x for x in s.get(f"{API}/special/projects").json() if x["id"] == pid)
        assert got["reverse_mode"] == "ai" and got["exp_min_s"] == 60 and got["exp_min_vol"] == "mid"
    finally:
        s.put(f"{API}/special/projects/{pid}", json={**orig, "reverse_mode": "ai"})


# --- unit: model
def test_decide():
    assert aitrade.decide(None, 80)[0] == "learn"
    be = 100 / 180
    assert aitrade.decide(be + 0.05, 80)[0] == "copy"
    assert aitrade.decide(1 - be - 0.05, 80)[0] == "rev"
    assert aitrade.decide(0.5, 80)[0] == "pause"


def test_nb_min_n_and_learning():
    nb = aitrade.NB()
    for i in range(29):
        nb.add({"dir": "a"}, True)
    assert nb.prob({"dir": "a"})[0] is None
    for i in range(30):
        nb.add({"dir": "b"}, False)
    pa, _ = nb.prob({"dir": "a"})
    pb, _ = nb.prob({"dir": "b"})
    assert pa > 0.7 and pb < 0.3


def test_walk_learns_pattern():
    rows = []
    for i in range(120):
        call = i % 2 == 0
        win = call  # trader wins on call, loses on put -> AI should reverse puts
        rows.append({"id": f"u{i}", "status": "closed", "result": "win" if win else "loss", "profit": 0.9 if win else -1,
                     "mirror": {"profit": -1 if win else 0.9}, "trader_direction": "call" if call else "put",
                     "opened_at": f"2026-01-01T{(i // 60):02d}:{i % 60:02d}:00+00:00", "expiry_seconds": 60, "payout": 90})
    w = aitrade.walk(rows, ZoneInfo("UTC"))
    st = w["stats"]
    assert st["n"] == 120 and st["ai_pl"] > st["copy_pl"] and st["rev"] > 0


def test_outcome_virtual_and_reversed():
    assert aitrade.outcome({"status": "skipped", "virtual": {"trader": 0.8, "reverse": -1}}) == (0.8, -1)
    assert aitrade.outcome({"status": "closed", "result": "win", "profit": 0.9, "reversed": True, "mirror": {"profit": -1}}) == (-1, 0.9)
    assert aitrade.outcome({"status": "closed", "result": "draw", "profit": 0}) is None
