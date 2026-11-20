# Iteration 27: Спецпроекты (/api/special) — CRUD, isolation, account switch, frame (Gemini), stats, stake/po_symbol units
import base64
import io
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
OTHER = {}


@pytest.fixture(scope="module")
def s():
    x = requests.Session()
    r = x.post(f"{BASE_URL}/api/auth/login", json={"email": "voicetest1@example.com", "password": "Voice12345"})
    if r.status_code != 200:
        pytest.skip("login failed")
    yield x
    for pid in CREATED:
        x.delete(f"{API}/projects/{pid}")
        run(db.trades.delete_many({"project_id": pid}))


@pytest.fixture(scope="module")
def other():
    x = requests.Session()
    email = f"test_iter27_{uuid.uuid4().hex[:8]}@example.com"
    r = x.post(f"{BASE_URL}/api/auth/register", json={"email": email, "password": "testpass123", "name": "TEST_iter27"})
    assert r.status_code == 200, r.text
    OTHER["u"] = r.json()["user_id"]
    yield x
    u = OTHER["u"]
    for col in ("signals", "trades", "virtual_accounts", "user_sessions", "projects"):
        run(db[col].delete_many({"user_id": u}))
    run(db.settings.delete_one({"_id": u}))
    run(db.users.delete_one({"user_id": u}))


def mk(s, **kw):
    body = {"name": "TEST_proj", "url": "https://www.youtube.com/watch?v=drxfc6sSavw", "min_stake": 1, "max_stake": 50, "daily_stop": 0, **kw}
    r = s.post(f"{API}/projects", json=body)
    assert r.status_code == 200, r.text
    CREATED.append(r.json()["id"])
    return r.json()


def img(rows, bal="Balance: $1,000.00"):
    from PIL import Image, ImageDraw, ImageFont
    f = ImageFont.load_default(size=22)
    im = Image.new("RGB", (700, 120 + 50 * len(rows)), (20, 24, 36))
    d = ImageDraw.Draw(im)
    d.text((20, 20), bal, font=f, fill=(255, 255, 255))
    d.text((20, 60), "OPEN TRADES", font=f, fill=(200, 200, 200))
    for i, r in enumerate(rows):
        d.text((20, 100 + 50 * i), r, font=f, fill=(80, 220, 120) if "HIGHER" in r else (240, 80, 80))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=90)
    return base64.b64encode(b.getvalue()).decode()


# Unit: stake & po_symbol
class TestUnits:
    P = {"min_stake": 1, "max_stake": 50}

    def test_stake_proportional(self):
        assert special.stake(self.P, {"amount": 10}, 500, 1000)[0] == 5.0

    def test_stake_clamp(self):
        assert special.stake(self.P, {"amount": 900}, 1000, 1000)[0] == 50
        assert special.stake({"min_stake": 2, "max_stake": 50}, {"amount": 1}, 100, 1000)[0] == 2

    def test_stake_missing(self):
        assert special.stake({"min_stake": 3, "max_stake": 50}, {"amount": None}, 500, 1000)[0] == 3
        assert special.stake({"min_stake": 3, "max_stake": 50}, {"amount": 10}, 500, None)[0] == 3

    def test_po_symbol(self):
        assert special.po_symbol({"asset": "EURUSD", "otc": True}) == "EURUSD_otc"
        assert special.po_symbol({"asset": "AAPL", "otc": False}) == "#AAPL"
        assert special.po_symbol({"asset": "GOLD", "otc": False}) == "XAUUSD"


# CRUD + validation + isolation
class TestCrud:
    def test_create_list_update_delete(self, s):
        p = mk(s)
        assert p["account"] == "demo" and p["enabled"] is True and "po" in p
        assert any(x["id"] == p["id"] for x in s.get(f"{API}/projects").json())
        r = s.put(f"{API}/projects/{p['id']}", json={"name": "TEST_upd", "url": "", "enabled": False, "min_stake": 2, "max_stake": 20, "daily_stop": 15})
        assert r.status_code == 200 and r.json()["name"] == "TEST_upd"
        g = next(x for x in s.get(f"{API}/projects").json() if x["id"] == p["id"])
        assert g["enabled"] is False and g["max_stake"] == 20 and g["daily_stop"] == 15
        assert s.delete(f"{API}/projects/{p['id']}").json()["ok"] is True
        assert s.get(f"{API}/projects/{p['id']}/stats").status_code == 404

    @pytest.mark.parametrize("bad", [{"name": ""}, {"min_stake": 0.5}, {"max_stake": 0}, {"daily_stop": -1}])
    def test_validation(self, s, bad):
        body = {"name": "TEST_v", "url": "", "min_stake": 1, "max_stake": 50, "daily_stop": 0, **bad}
        assert s.post(f"{API}/projects", json=body).status_code == 422

    def test_isolation(self, s, other):
        p = mk(s)
        assert other.get(f"{API}/projects/{p['id']}/stats").status_code == 404
        assert other.put(f"{API}/projects/{p['id']}", json={"name": "x"}).status_code == 404
        assert other.delete(f"{API}/projects/{p['id']}").status_code == 404
        assert other.post(f"{API}/projects/{p['id']}/account", json={"account": "demo"}).status_code == 404
        assert all(x["id"] != p["id"] for x in other.get(f"{API}/projects").json())

    def test_unauth(self):
        assert requests.get(f"{API}/projects").status_code == 401


# Account switch (no SSID stored for voicetest1)
class TestAccount:
    def test_no_ssid(self, s):
        p = mk(s)
        r = s.post(f"{API}/projects/{p['id']}/account", json={"account": "demo"})
        assert r.status_code == 400 and "Нет сохранённого SSID" in r.json()["detail"]
        assert s.post(f"{API}/projects/{p['id']}/account", json={"account": "foo"}).status_code == 422

    def test_real_fail_persist(self, s):
        """Record: does a failed real switch leave account='real' persisted?"""
        p = mk(s)
        r = s.post(f"{API}/projects/{p['id']}/account", json={"account": "real"})
        assert r.status_code == 400
        g = next(x for x in s.get(f"{API}/projects").json() if x["id"] == p["id"])
        print("account after failed real switch:", g["account"])
        assert g["account"] == "demo", "failed switch persisted account=real"


# Frame (Gemini) + stats + ledger isolation
class TestFrame:
    def test_disabled(self, s):
        p = mk(s, enabled=False)
        r = s.post(f"{API}/projects/{p['id']}/frame", json={"image": img(["EUR/USD OTC  HIGHER  $10  00:00:25"])})
        assert r.status_code == 400

    def test_frames_and_stats(self, s):
        before = s.get(f"{BASE_URL}/api/stats").json()["pocket"]
        p = mk(s)
        r1 = s.post(f"{API}/projects/{p['id']}/frame", json={"image": img(["EUR/USD OTC  HIGHER  $10  00:00:25"]), "captured_at": time.time() * 1000}, timeout=90)
        assert r1.status_code == 200, r1.text
        d1 = r1.json()
        print("frame1", d1)
        assert d1["new"] == [] and len(d1["trades"]) >= 1 and d1["trader_balance"] == 1000.0
        r2 = s.post(f"{API}/projects/{p['id']}/frame", json={"image": img(["EUR/USD OTC  HIGHER  $10  00:00:20", "GBP/USD OTC  LOWER  $20  00:00:55"]),
                                                               "captured_at": time.time() * 1000}, timeout=90)
        assert r2.status_code == 200, r2.text
        d2 = r2.json()
        print("frame2", d2)
        assert len(d2["new"]) == 1 and d2["new"][0]["asset"] == "GBPUSD" and d2["new"][0]["direction"] == "put"
        assert d2["frames"] == 2 and d2["detections"] == 1
        time.sleep(4)
        st = s.get(f"{API}/projects/{p['id']}/stats").json()
        print("stats", {k: v for k, v in st.items() if k != "recent"}, st["recent"][:1])
        for k in ("trades", "wins", "losses", "winrate", "profit", "open", "errors", "latency_avg", "recent"):
            assert k in st
        assert len(st["recent"]) == 1
        t = st["recent"][0]
        assert t["kind"] == "special" and t["project_id"] == p["id"] and t["asset"] == "GBPUSD_otc"
        assert t["status"] == "error" and "Нет сохранённого SSID" in t["error"]
        assert st["errors"] == 1
        after = s.get(f"{BASE_URL}/api/stats").json()["pocket"]
        assert before == after
        kinds = {x["kind"] for x in s.get(f"{BASE_URL}/api/trades?kind=pocket&limit=500").json()}
        assert "special" not in kinds
