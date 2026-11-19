# API tests: signal expiry priority (from text) + 'перекрытие' overlap logic, using fresh TEST user
import os, time, uuid
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
STATE = {}


@pytest.fixture(scope="module")
def s():
    sess = requests.Session()
    email = f"test_exp_{uuid.uuid4().hex[:6]}@example.com"
    r = sess.post(f"{BASE_URL}/api/auth/register", json={"email": email, "password": "Test12345", "name": "TEST_exp"})
    assert r.status_code in (200, 201), r.text
    me = sess.get(f"{BASE_URL}/api/auth/me").json()
    STATE["email"], STATE["uid"] = email, me.get("user_id")
    print("TEST USER", email, STATE["uid"])
    r = sess.put(f"{BASE_URL}/api/settings", json={"default_expiry": 45, "fixed_amount": 10, "percent": 2, "mg_base": 5})
    assert r.status_code == 200, r.text
    return sess


def sig(s, text):
    r = s.post(f"{BASE_URL}/api/signals/test", json={"text": text}, timeout=90)
    assert r.status_code == 200, r.text
    d = r.json()
    print(text, "->", d.get("status"), d.get("parsed"), d.get("note"))
    return d


def trades_for(s, sig_id, n_wait=20):
    for _ in range(n_wait):
        rows = [t for t in s.get(f"{BASE_URL}/api/trades?kind=virtual").json() if t["signal_id"] == sig_id]
        if rows:
            return rows
        time.sleep(1)
    return []


def test_eth_3min(s):
    d = sig(s, "ETH/USD ⬆️ ВВЕРХ 3 мин")
    assert d["parsed"]["expiry_seconds"] == 180 and d["parsed"]["direction"] == "call"


def test_eur_otc_m5(s):
    d = sig(s, "EUR/USD OTC M5 PUT")
    assert d["parsed"]["expiry_seconds"] == 300
    assert d["parsed"]["po_asset"] == "EURUSD_otc" and d["parsed"]["direction"] == "put"


def test_btc_30s(s):
    d = sig(s, "30 сек вниз BTC/USD")
    assert d["parsed"]["expiry_seconds"] == 30 and d["parsed"]["direction"] == "put"


def test_gbpjpy_default(s):
    d = sig(s, "GBP/JPY вверх")
    assert d["parsed"]["expiry_seconds"] == 45
    STATE["base_sig"] = d["id"]
    rows = trades_for(s, d["id"])
    print("base trades", [(t["strategy"], t["amount"], t["expiry"]) for t in rows])
    assert len(rows) == 3
    STATE["base_amounts"] = {t["strategy"]: t["amount"] for t in rows}


def test_overlap_x2_2min(s):
    d = sig(s, "Перекрытие x2 на 2 минуты")
    p = d["parsed"]
    assert d["status"] == "executing"
    assert p["overlap"]["multiplier"] == 2 and p["expiry_seconds"] == 120
    assert p["overlap"]["prev_signal_id"] == STATE["base_sig"]
    STATE["ov1"] = d["id"]
    rows = trades_for(s, d["id"])
    print("ov1 trades", [(t["strategy"], t["amount"], t["expiry"], t["overlap"]) for t in rows])
    assert len(rows) == 3
    for t in rows:
        assert t["overlap"] is True and t["expiry"] == 120
        assert t["amount"] == round(STATE["base_amounts"][t["strategy"]] * 2, 2)
    STATE["ov1_amounts"] = {t["strategy"]: t["amount"] for t in rows}


def test_overlap_x3_no_expiry(s):
    d = sig(s, "Перекрытие x3")
    p = d["parsed"]
    print("ov2 prev", p["overlap"]["prev_signal_id"], "base", STATE["base_sig"], "ov1", STATE["ov1"])
    assert p["overlap"]["multiplier"] == 3
    # inherits expiry of previous signal record (chained overlap -> 120, base -> 45)
    assert p["expiry_seconds"] in (45, 120)
    STATE["ov2_prev"] = p["overlap"]["prev_signal_id"]
    rows = trades_for(s, d["id"])
    print("ov2 trades", [(t["strategy"], t["amount"], t["expiry"]) for t in rows])
    assert rows and all(t["overlap"] for t in rows)


def test_overlap_default_multiplier(s):
    sig(s, "EUR/USD вверх 1 мин")
    time.sleep(6)
    d = sig(s, "Перекрытие")
    assert d["parsed"]["overlap"]["multiplier"] == 2.2  # settings mg_multiplier default
    assert d["parsed"]["expiry_seconds"] == 60


def test_signals_list_and_channel_stats(s):
    rows = s.get(f"{BASE_URL}/api/signals").json()
    assert len(rows) >= 8
    cs = s.get(f"{BASE_URL}/api/stats/channels")
    assert cs.status_code == 200
    manual = [c for c in cs.json() if c["channel_id"] is None]
    print("channel stats manual signals", manual[0]["signals"] if manual else None)
    assert manual and manual[0]["signals"] == 5  # overlaps excluded
    with open("/tmp/exp_test_user.txt", "w") as f:
        f.write(f"{STATE['email']} {STATE['uid']}")
