# Iteration 42: Snapshot guard for Telegram channels (/api/snap) + own signals real switch
import os
import time
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
CID = -1002375735479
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


@pytest.fixture(scope="module", autouse=True)
def restore(s):
    orig = s.get(f"{BASE_URL}/api/snap/{CID}").json()
    yield
    s.put(f"{BASE_URL}/api/snap/{CID}", json={"on": False, "threshold": 70})
    _ = orig


# --- auth / 404 / validation
def test_no_auth_401():
    assert requests.get(f"{BASE_URL}/api/snap/{CID}").status_code == 401
    assert requests.put(f"{BASE_URL}/api/snap/{CID}", json={"on": True}).status_code == 401
    assert requests.post(f"{BASE_URL}/api/snap/{CID}/learn").status_code == 401
    assert requests.get(f"{BASE_URL}/api/snap/{CID}/image/x").status_code == 401


def test_unknown_channel_404(s):
    assert s.get(f"{BASE_URL}/api/snap/123").status_code == 404
    assert s.put(f"{BASE_URL}/api/snap/123", json={"on": True}).status_code == 404
    assert s.post(f"{BASE_URL}/api/snap/123/learn").status_code == 404
    assert s.get(f"{BASE_URL}/api/snap/{CID}/image/nope").status_code == 404


@pytest.mark.parametrize("thr", [29, 96, 0, 100])
def test_threshold_out_of_range_422(s, thr):
    assert s.put(f"{BASE_URL}/api/snap/{CID}", json={"threshold": thr}).status_code == 422


# --- view
def test_view_structure(s):
    r = s.get(f"{BASE_URL}/api/snap/{CID}")
    assert r.status_code == 200
    d = r.json()
    for k in ("on", "threshold", "lessons", "snaps", "gates", "job"):
        assert k in d
    assert isinstance(d["threshold"], int)
    assert d["lessons"] and len(d["lessons"]) > 0
    assert len(d["snaps"]) == 16
    for sn in d["snaps"]:
        assert "path" not in sn and "_id" not in sn
        assert sn["result"] in ("win", "loss")


def test_image_png(s):
    sn = s.get(f"{BASE_URL}/api/snap/{CID}").json()["snaps"][0]
    r = s.get(f"{BASE_URL}/api/snap/{CID}/image/{sn['id']}")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/png")
    assert r.content[:8] == b"\x89PNG\r\n\x1a\n"


# --- config persistence
def test_put_persists(s):
    r = s.put(f"{BASE_URL}/api/snap/{CID}", json={"on": True, "threshold": 85})
    assert r.status_code == 200 and r.json() == {"on": True, "threshold": 85}
    g = s.get(f"{BASE_URL}/api/snap/{CID}").json()
    assert g["on"] is True and g["threshold"] == 85
    ch = [c for c in s.get(f"{BASE_URL}/api/settings").json()["tg_channels"] if c["id"] == CID][0]
    assert ch["snap_guard"] is True and ch["snap_threshold"] == 85
    # partial update keeps other field
    r = s.put(f"{BASE_URL}/api/snap/{CID}", json={"on": False})
    assert r.json() == {"on": False, "threshold": 85}
    r = s.put(f"{BASE_URL}/api/snap/{CID}", json={"threshold": 70})
    assert r.json() == {"on": False, "threshold": 70}


def test_boundaries_ok(s):
    for t in (30, 95, 70):
        assert s.put(f"{BASE_URL}/api/snap/{CID}", json={"threshold": t}).json()["threshold"] == t


# --- learn job (preview PO connection may be broken -> must end with clear error, not crash)
def test_learn_job(s):
    r = s.post(f"{BASE_URL}/api/snap/{CID}/learn")
    assert r.status_code == 200
    j = r.json()
    assert "stage" in j and "done" in j
    for _ in range(40):
        j = s.get(f"{BASE_URL}/api/snap/{CID}").json()["job"]
        if j and j.get("done"):
            break
        time.sleep(3)
    print("JOB:", j)
    assert j and j["done"] is True
    assert j["stage"] in ("готово", "ошибка")
    if j["stage"] == "ошибка":
        assert j.get("error")


# --- own signals real switch
def test_own_real_toggle(s):
    rows = s.get(f"{BASE_URL}/api/own/signals").json()
    d = [x for x in rows if x["id"] == SID][0]
    orig = bool(d.get("real"))
    try:
        r = s.put(f"{BASE_URL}/api/own/signals/{SID}", json={"real": not orig})
        assert r.status_code == 200
        d2 = [x for x in s.get(f"{BASE_URL}/api/own/signals").json() if x["id"] == SID][0]
        assert bool(d2.get("real")) == (not orig)
        assert d2["name"] == d["name"]
    finally:
        s.put(f"{BASE_URL}/api/own/signals/{SID}", json={"real": orig})
    d3 = [x for x in s.get(f"{BASE_URL}/api/own/signals").json() if x["id"] == SID][0]
    assert bool(d3.get("real")) == orig


# --- channel PUT keeps snap fields (stale client payload without snap fields must not wipe them)
def test_channels_put_preserves_snap(s):
    s.put(f"{BASE_URL}/api/snap/{CID}", json={"threshold": 80})
    chans = s.get(f"{BASE_URL}/api/settings").json()["tg_channels"]
    stripped = [{k: v for k, v in c.items() if k not in ("snap_guard", "snap_threshold")} for c in chans]
    r = s.put(f"{BASE_URL}/api/telegram/channels", json={"channels": stripped})
    assert r.status_code == 200
    assert s.get(f"{BASE_URL}/api/snap/{CID}").json()["threshold"] == 80
    s.put(f"{BASE_URL}/api/snap/{CID}", json={"threshold": 70})
