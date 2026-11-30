# Iteration 41: Own signals — loss self-analysis + 100-iteration rules correction
import os
import time
import threading
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
SID = "9ae4650b"
ADMIN = {"email": "kftn777@gmail.com", "password": "Stk5zSjnoljyOG"}


@pytest.fixture(scope="module")
def s():
    ss = requests.Session()
    r = ss.post(f"{BASE_URL}/api/auth/login", json=ADMIN)
    if r.status_code != 200:
        pytest.skip(f"login failed {r.status_code}")
    tok = r.json().get("access_token") or r.json().get("token")
    if tok:
        ss.headers["Authorization"] = f"Bearer {tok}"
    return ss


# --- auth / 404
def test_no_auth_401():
    for m, p in (("get", "losses"), ("get", "correction")):
        r = getattr(requests, m)(f"{BASE_URL}/api/own/signals/{SID}/{p}")
        assert r.status_code == 401, (p, r.status_code)
    r = requests.post(f"{BASE_URL}/api/own/signals/{SID}/correction", json={"on": True})
    assert r.status_code == 401
    r = requests.post(f"{BASE_URL}/api/own/signals/{SID}/correction/rollback")
    assert r.status_code == 401


def test_unknown_sid_404(s):
    assert s.get(f"{BASE_URL}/api/own/signals/nope123/losses").status_code == 404
    assert s.get(f"{BASE_URL}/api/own/signals/nope123/correction").status_code == 404
    assert s.post(f"{BASE_URL}/api/own/signals/nope123/correction", json={"on": False}).status_code == 404
    assert s.post(f"{BASE_URL}/api/own/signals/nope123/correction/rollback").status_code == 404


def test_bad_body_422(s):
    r = s.post(f"{BASE_URL}/api/own/signals/{SID}/correction", json={})
    assert r.status_code == 422


# --- losses analysis
def test_losses(s):
    t0 = time.time()
    r = s.get(f"{BASE_URL}/api/own/signals/{SID}/losses", timeout=60)
    print("losses took", round(time.time() - t0, 2))
    assert r.status_code == 200, r.text
    d = r.json()
    sc = d["score"]
    assert sc["n"] > 0 and isinstance(sc["profit"], (int, float))
    assert sc["train"]["n"] + sc["test"]["n"] == sc["n"]
    assert d["series"] > 0
    for k in ("bad", "good", "losers"):
        assert isinstance(d[k], list)
    for b in d["bad"]:
        assert {"f", "v", "n", "losses", "wr"} <= set(b)
    print("score", sc["n"], sc["wr"], sc["profit"], "bad", len(d["bad"]), "good", len(d["good"]), "losers", len(d["losers"]))


# --- correction view
def test_corr_view(s):
    r = s.get(f"{BASE_URL}/api/own/signals/{SID}/correction")
    assert r.status_code == 200
    d = r.json()
    assert "rules_before" not in d
    assert isinstance(d["can_rollback"], bool)
    assert isinstance(d["rules_text"], list) and d["rules_text"]


# --- full run: on → progress → finish within ~45 s; health stays fast
def test_corr_run_and_health(s):
    prev_started = s.get(f"{BASE_URL}/api/own/signals/{SID}/correction").json().get("started", "")
    r = s.post(f"{BASE_URL}/api/own/signals/{SID}/correction", json={"on": True})
    assert r.status_code == 200 and r.json() == {"on": True, "running": True}
    imm = s.get(f"{BASE_URL}/api/own/signals/{SID}/correction").json()
    print("immediately after POST: running=", imm.get("running"), "started changed=", imm.get("started") != prev_started)
    t1 = time.time()
    while time.time() - t1 < 20:
        if s.get(f"{BASE_URL}/api/own/signals/{SID}/correction").json().get("started", "") != prev_started:
            break
        time.sleep(0.3)
    print("delay until running flag set", round(time.time() - t1, 2))
    health, stop = [], threading.Event()

    def probe():
        while not stop.is_set():
            t = time.time()
            try:
                requests.get(f"{BASE_URL}/api/health", timeout=10)
                health.append(time.time() - t)
            except Exception:
                health.append(99)
            time.sleep(0.5)
    th = threading.Thread(target=probe, daemon=True)
    th.start()
    iters, t0, d = [], time.time(), {}
    while time.time() - t0 < 60:
        d = s.get(f"{BASE_URL}/api/own/signals/{SID}/correction").json()
        iters.append(d.get("iter"))
        if not d.get("running") and d.get("started", "") != prev_started and d.get("finished", "") >= d.get("started", ""):
            break
        time.sleep(1.5)
    stop.set()
    th.join(3)
    el = time.time() - t0
    print("elapsed", round(el, 1), "iters", iters, "health max", round(max(health), 2), "n", len(health))
    assert d.get("iter") == 100 and not d.get("running"), d.get("error")
    assert not d.get("error")
    assert len(set(i for i in iters if i is not None)) > 2, "progress not updating"
    assert len(d["log"]) == 100
    assert d["before"] and d["after"] and d["reason"]
    assert max(health) < 2.0, f"health slow: {max(health)}"
    print("before", d["before"]["profit"], "after", d["after"]["profit"], "applied", d["applied"], d["reason"], d.get("changes"))
    if d["applied"]:
        a, b = d["after"], d["before"]
        assert a["train"]["profit"] > b["train"]["profit"] and a["test"]["profit"] >= b["test"]["profit"]
        assert d["can_rollback"]


def test_rollback_then_400(s):
    d = s.get(f"{BASE_URL}/api/own/signals/{SID}/correction").json()
    if not d["can_rollback"]:
        pytest.skip("nothing to rollback")
    before_txt = d["rules_text"]
    r = s.post(f"{BASE_URL}/api/own/signals/{SID}/correction/rollback")
    assert r.status_code == 200 and r.json()["ok"]
    d2 = s.get(f"{BASE_URL}/api/own/signals/{SID}/correction").json()
    assert d2["can_rollback"] is False and d2["on"] is False and d2["applied"] is False
    print("rules before rb", before_txt, "after rb", d2["rules_text"])
    r = s.post(f"{BASE_URL}/api/own/signals/{SID}/correction/rollback")
    assert r.status_code == 400
