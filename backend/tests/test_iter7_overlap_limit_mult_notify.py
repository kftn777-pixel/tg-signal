# Iteration 7: settings (max_overlaps/notify_*), overlap chain limit, channel mult validation, notify_virtual guarded path
import os, time, uuid
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")


@pytest.fixture(scope="module")
def s():
    sess = requests.Session()
    email = f"test_it7_{uuid.uuid4().hex[:6]}@example.com"
    r = sess.post(f"{BASE_URL}/api/auth/register", json={"email": email, "password": "Test12345", "name": "TEST_it7"})
    assert r.status_code in (200, 201), r.text
    me = sess.get(f"{BASE_URL}/api/auth/me").json()
    with open("/tmp/it7_test_users.txt", "a") as f:
        f.write(f"{email} {me.get('user_id')}\n")
    return sess


def sig(s, text):
    r = s.post(f"{BASE_URL}/api/signals/test", json={"text": text}, timeout=90)
    assert r.status_code == 200, r.text
    d = r.json()
    print(text, "->", d.get("status"), d.get("parsed"), d.get("note"))
    return d


def feed_row(s, sid):
    return [x for x in s.get(f"{BASE_URL}/api/signals").json() if x["id"] == sid][0]


# Settings defaults + persistence
def test_settings_defaults(s):
    d = s.get(f"{BASE_URL}/api/settings").json()
    assert d["max_overlaps"] == 2 and d["notify_pocket"] is True and d["notify_virtual"] is False


def test_settings_put_persist(s):
    r = s.put(f"{BASE_URL}/api/settings", json={"max_overlaps": 4, "notify_pocket": False, "notify_virtual": True})
    assert r.status_code == 200
    g = s.get(f"{BASE_URL}/api/settings").json()
    assert g["max_overlaps"] == 4 and g["notify_pocket"] is False and g["notify_virtual"] is True
    r = s.put(f"{BASE_URL}/api/settings", json={"max_overlaps": 2, "notify_pocket": True})
    assert r.status_code == 200 and r.json()["max_overlaps"] == 2


@pytest.mark.parametrize("v", [-1, 11])
def test_settings_max_overlaps_invalid(s, v):
    assert s.put(f"{BASE_URL}/api/settings", json={"max_overlaps": v}).status_code == 422


# Channel mult
def test_channels_mult_persist(s):
    r = s.put(f"{BASE_URL}/api/telegram/channels", json={"channels": [{"id": -100123, "title": "T", "real": True, "mult": 2.5}]})
    assert r.status_code == 200, r.text
    assert r.json()["channels"][0]["mult"] == 2.5
    st = s.get(f"{BASE_URL}/api/status").json()
    assert st["telegram"]["channels"][0]["mult"] == 2.5
    r = s.put(f"{BASE_URL}/api/telegram/channels", json={"channels": [{"id": -100124, "title": "D"}]})
    assert r.json()["channels"][0]["mult"] == 1.0


@pytest.mark.parametrize("m", [0, 25, -1])
def test_channels_mult_invalid(s, m):
    r = s.put(f"{BASE_URL}/api/telegram/channels", json={"channels": [{"id": -100123, "title": "T", "mult": m}]})
    assert r.status_code == 422


# Overlap limit chain (max_overlaps=2) with notify_virtual=true (no telegram)
def test_overlap_chain_limit(s):
    s.put(f"{BASE_URL}/api/settings", json={"max_overlaps": 2, "notify_virtual": True, "default_expiry": 5})
    base = sig(s, "EUR/USD вверх 1 мин")
    assert base["status"] == "executing"
    time.sleep(3)
    o1 = sig(s, "Перекрытие x2")
    assert o1["status"] == "executing" and o1["parsed"]["overlap"]["depth"] == 1
    assert o1["parsed"]["overlap"]["prev_signal_id"] == base["id"]
    o2 = sig(s, "Перекрытие x2")
    assert o2["status"] == "executing" and o2["parsed"]["overlap"]["depth"] == 2
    assert o2["parsed"]["overlap"]["prev_signal_id"] == o1["id"]
    o3 = sig(s, "Перекрытие x2")
    assert o3["status"] == "skipped"
    assert "Лимит перекрытий подряд (2)" in o3["note"]
    o4 = sig(s, "Перекрытие x2")
    assert o4["status"] == "skipped"
    # overlap amounts chain: o2 = o1*2 = base*4
    time.sleep(8)
    tr = s.get(f"{BASE_URL}/api/trades?kind=virtual").json()
    am = lambda sid: {t["strategy"]: t["amount"] for t in tr if t["signal_id"] == sid}
    b, a1, a2 = am(base["id"]), am(o1["id"]), am(o2["id"])
    print("amounts", b, a1, a2)
    assert len(b) == 3 and len(a1) == 3 and len(a2) == 3
    for k in b:
        assert a1[k] == round(b[k] * 2, 2) and a2[k] == round(a1[k] * 2, 2)
    assert not am(o3["id"]) and not am(o4["id"])
    # new base resets
    nb = sig(s, "GBP/USD вниз 1 мин")
    time.sleep(2)
    o5 = sig(s, "Перекрытие x2")
    assert o5["status"] == "executing" and o5["parsed"]["overlap"]["depth"] == 1
    assert o5["parsed"]["overlap"]["prev_signal_id"] == nb["id"]


def test_overlap_limit_zero(s):
    s.put(f"{BASE_URL}/api/settings", json={"max_overlaps": 0})
    sig(s, "AUD/USD вверх 1 мин")
    time.sleep(2)
    o = sig(s, "Перекрытие x2")
    assert o["status"] == "skipped" and "(0)" in o["note"]
    s.put(f"{BASE_URL}/api/settings", json={"max_overlaps": 2})


# notify_virtual=true, no Telegram -> signal completes 'done'
def test_notify_virtual_done(s):
    s.put(f"{BASE_URL}/api/settings", json={"notify_virtual": True, "default_expiry": 5})
    d = sig(s, "USD/JPY вверх 5 сек")
    sid = d["id"]
    row = None
    for _ in range(40):
        row = feed_row(s, sid)
        if row["status"] == "done":
            break
        time.sleep(1)
    print("final", row["status"], row.get("note"))
    assert row["status"] == "done"
    tr = [t for t in s.get(f"{BASE_URL}/api/trades?kind=virtual").json() if t["signal_id"] == sid]
    assert len(tr) == 3


# Regression
def test_regression_stats(s):
    assert s.get(f"{BASE_URL}/api/stats").status_code == 200
    r = s.get(f"{BASE_URL}/api/stats/channels")
    assert r.status_code == 200 and isinstance(r.json(), list)
