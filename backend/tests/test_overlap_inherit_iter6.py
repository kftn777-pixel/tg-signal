# API tests (iteration 6): overlap expiry inheritance (no LLM hallucination), instant overlap retry, overlap with explicit time
import os, time, uuid
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
STATE = {}


@pytest.fixture(scope="module")
def s():
    sess = requests.Session()
    email = f"test_ov6_{uuid.uuid4().hex[:6]}@example.com"
    r = sess.post(f"{BASE_URL}/api/auth/register", json={"email": email, "password": "Test12345", "name": "TEST_ov6"})
    assert r.status_code in (200, 201), r.text
    me = sess.get(f"{BASE_URL}/api/auth/me").json()
    STATE["email"], STATE["uid"] = email, me.get("user_id")
    with open("/tmp/ov6_test_user.txt", "w") as f:
        f.write(f"{email} {STATE['uid']}")
    r = sess.put(f"{BASE_URL}/api/settings", json={"default_expiry": 45, "fixed_amount": 10, "percent": 2, "mg_base": 5})
    assert r.status_code == 200, r.text
    return sess


def sig(s, text):
    r = s.post(f"{BASE_URL}/api/signals/test", json={"text": text}, timeout=90)
    assert r.status_code == 200, r.text
    d = r.json()
    print(text, "->", d.get("status"), d.get("parsed"), d.get("note"))
    return d


def trades_for(s, sig_id, n_wait=30):
    for _ in range(n_wait):
        rows = [t for t in s.get(f"{BASE_URL}/api/trades?kind=virtual").json() if t["signal_id"] == sig_id]
        if len(rows) >= 3:
            return rows
        time.sleep(1)
    return rows


# Overlap without time inherits base expiry 120, repeated 4 times
@pytest.mark.parametrize("i", range(4))
def test_overlap_x3_inherits_120(s, i):
    base = sig(s, "EUR/USD вверх 2 мин")
    assert base["parsed"]["expiry_seconds"] == 120
    time.sleep(4)
    d = sig(s, "Перекрытие x3")
    p = d["parsed"]
    assert d["status"] == "executing"
    assert p["overlap"]["prev_signal_id"] == base["id"]
    assert p["overlap"]["multiplier"] == 3
    assert p["expiry_seconds"] == 120, f"run {i}: got {p['expiry_seconds']}"


# Overlap sent immediately after the signal must still create trades (15s retry)
def test_instant_overlap_creates_trades(s):
    base = sig(s, "GBP/USD вниз 1 мин")
    d = sig(s, "Перекрытие x2")
    assert d["parsed"]["overlap"]["prev_signal_id"] == base["id"]
    assert d["parsed"]["expiry_seconds"] == 60
    brows = trades_for(s, base["id"])
    orows = trades_for(s, d["id"])
    print("base", [(t["strategy"], t["amount"]) for t in brows], "ov", [(t["strategy"], t["amount"], t["expiry"]) for t in orows])
    assert len(brows) == 3 and len(orows) == 3
    bam = {t["strategy"]: t["amount"] for t in brows}
    for t in orows:
        assert t["overlap"] is True and t["expiry"] == 60
        assert t["amount"] == round(bam[t["strategy"]] * 2, 2)
    sg = [x for x in s.get(f"{BASE_URL}/api/signals").json() if x["id"] == d["id"]][0]
    assert "нет исходных ставок" not in (sg.get("note") or "")


# Overlap with explicit time overrides inherited expiry
def test_overlap_x2_5min(s):
    sig(s, "AUD/CAD вверх 1 мин")
    time.sleep(3)
    d = sig(s, "Перекрытие x2 на 5 минут")
    assert d["parsed"]["overlap"]["multiplier"] == 2
    assert d["parsed"]["expiry_seconds"] == 300


# Signal feed exposes expiry
def test_signal_feed_expiry(s):
    rows = s.get(f"{BASE_URL}/api/signals").json()
    exps = [r["parsed"]["expiry_seconds"] for r in rows if r.get("parsed") and r["parsed"].get("expiry_seconds")]
    print("feed expiries", exps)
    assert 120 in exps and 300 in exps and 60 in exps
