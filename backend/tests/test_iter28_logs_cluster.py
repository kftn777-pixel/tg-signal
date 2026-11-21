# Iteration 28: admin log journal (/api/logs/*), events + hints, PO error event, cluster leader, TG watchdog unit
import asyncio
import os
import sys
import uuid

import pytest
import requests
from pymongo import MongoClient

sys.path.insert(0, "/app/backend")
BASE_URL = os.environ.get('REACT_APP_BACKEND_URL').rstrip('/')
ADMIN = {"email": "kftn777@gmail.com", "password": "Stk5zSjnoljyOG"}
USER = {"email": "voicetest1@example.com", "password": "Voice12345"}


def _db():
    env = {}
    for line in open("/app/backend/.env"):
        if "=" in line:
            k, v = line.strip().split("=", 1)
            env[k] = v.strip('"')
    return MongoClient(env["MONGO_URL"])[env["DB_NAME"]]


DB = _db()
CREATED = []


def _login(creds):
    s = requests.Session()
    r = s.post(f"{BASE_URL}/api/auth/login", json=creds)
    if r.status_code != 200:
        pytest.skip(f"login failed {creds['email']}: {r.status_code}")
    return s


@pytest.fixture(scope="module")
def admin():
    return _login(ADMIN)


@pytest.fixture(scope="module")
def user():
    return _login(USER)


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    for uid in CREATED:
        for c in ("signals", "trades", "virtual_accounts", "orders", "events"):
            DB[c].delete_many({"user_id": uid})
        DB.settings.delete_one({"_id": uid})
        DB.users.delete_one({"user_id": uid})


# ---- access control ----
class TestAccess:
    @pytest.mark.parametrize("path", ["/api/logs/events", "/api/logs/system", "/api/logs/diagnose", "/api/logs/cluster"])
    def test_non_admin_403(self, user, path):
        assert user.get(f"{BASE_URL}{path}").status_code == 403

    def test_non_admin_fix_403(self, user):
        assert user.post(f"{BASE_URL}/api/logs/fix", json={"action": "tg_reconnect"}).status_code == 403

    def test_anon_401(self):
        assert requests.get(f"{BASE_URL}/api/logs/events").status_code == 401


# ---- admin endpoints ----
class TestAdminLogs:
    def test_events_list_and_filters(self, admin):
        r = admin.get(f"{BASE_URL}/api/logs/events")
        assert r.status_code == 200 and isinstance(r.json(), list)
        r = admin.get(f"{BASE_URL}/api/logs/events", params={"source": "server", "level": "info", "limit": 5})
        rows = r.json()
        assert len(rows) <= 5
        assert all(x["source"] == "server" and x["level"] == "info" for x in rows)
        assert all("_id" not in x for x in rows)
        assert any("стал главным" in x["message"] for x in rows), rows

    def test_system_log(self, admin):
        r = admin.get(f"{BASE_URL}/api/logs/system", params={"level": "WARNING", "limit": 20})
        assert r.status_code == 200
        assert all(x["level"] == "WARNING" for x in r.json())
        r2 = admin.get(f"{BASE_URL}/api/logs/system", params={"q": "cluster"})
        assert r2.status_code == 200
        assert all("cluster" in x["message"].lower() for x in r2.json())

    def test_system_regex_injection_safe(self, admin):
        assert admin.get(f"{BASE_URL}/api/logs/system", params={"q": "(*[a"}).status_code == 200

    def test_diagnose(self, admin):
        d = admin.get(f"{BASE_URL}/api/logs/diagnose").json()
        keys = [c["key"] for c in d["checks"]]
        assert "telegram" in keys and "pocket" in keys
        assert isinstance(d["errors"], list)

    def test_cluster_leader(self, admin):
        c = admin.get(f"{BASE_URL}/api/logs/cluster").json()
        assert c["leader"] is True
        assert c["lease"]["holder"] == c["instance"]
        assert c["lease"]["_id"] == "leader"

    def test_fix_tg_no_session_400(self, admin):
        r = admin.post(f"{BASE_URL}/api/logs/fix", json={"action": "tg_reconnect"})
        assert r.status_code == 400, r.text
        assert "Telegram" in r.json()["detail"]

    def test_fix_invalid_action_422(self, admin):
        assert admin.post(f"{BASE_URL}/api/logs/fix", json={"action": "rm_rf"}).status_code == 422


# ---- PO failed connect writes pocket error event with hint ----
class TestPocketEvent:
    def test_po_bogus_ssid_event(self, admin):
        s = requests.Session()
        email = f"test_{uuid.uuid4().hex[:8]}@example.com"
        r = s.post(f"{BASE_URL}/api/auth/register", json={"email": email, "password": "Passw0rd!x", "name": "TEST_elog"})
        assert r.status_code in (200, 201), r.text
        uid = s.get(f"{BASE_URL}/api/auth/me").json()["user_id"]
        CREATED.append(uid)
        # no SSID -> po_reconnect via admin fix for that user
        r = admin.post(f"{BASE_URL}/api/logs/fix", json={"action": "po_reconnect", "user": uid})
        assert r.status_code == 400 and "SSID" in r.json()["detail"]
        assert s.put(f"{BASE_URL}/api/settings", json={"po_ssid_demo": '42["auth",{"session":"bogus","isDemo":1,"uid":1,"platform":2}]'}).status_code == 200
        r = s.post(f"{BASE_URL}/api/pocket/connect", json={"account": "demo"}, timeout=90)
        assert r.status_code == 400, r.text
        ev = admin.get(f"{BASE_URL}/api/logs/events", params={"user": uid, "source": "pocket"}).json()
        assert ev and ev[0]["level"] == "error", ev
        assert ev[0]["email"] == email
        print("PO event:", ev[0]["message"], "|", ev[0]["detail"], "| hint:", ev[0]["hint"])


# ---- unit: hints & watchdog ----
class TestUnit:
    def test_hint_patterns(self):
        import elog
        assert "двух местах" in elog.hint_for("AuthKeyDuplicatedError: ...")
        assert elog.hint_for("FloodWaitError") is not None
        assert elog.hint_for("totally unrelated") is None

    def test_watchdog_reconnects(self, monkeypatch):
        import tg_client
        evs = []

        async def fake_ev(self, level, msg, detail=""):
            evs.append((level, msg))

        monkeypatch.setattr(tg_client.TelegramManager, "_ev", fake_ev)

        async def fast_sleep(_):
            await asyncio.sleep(0)

        class Fake:
            def __init__(self):
                self.conn = False
                self.calls = 0

            def is_connected(self):
                return self.conn

            async def connect(self):
                self.conn = True

            async def catch_up(self):
                pass

            async def get_me(self):
                self.calls += 1
                if self.calls >= 2:
                    m.client = None  # stop loop
                return object()

        m = tg_client.TelegramManager()
        c = Fake()
        m.client = c
        orig = asyncio.sleep
        monkeypatch.setattr(tg_client.asyncio, "sleep", lambda s: orig(0))
        asyncio.get_event_loop_policy().new_event_loop().run_until_complete(asyncio.wait_for(m._watchdog(c), 5))
        assert m.reconnects == 1
        assert any(l == "warn" for l, _ in evs) and any("переподключено" in x for _, x in evs)

    def test_watchdog_dead_session_invalidates(self, monkeypatch):
        import tg_client
        from telethon.errors import AuthKeyDuplicatedError
        evs, saved = [], []

        async def fake_ev(self, level, msg, detail=""):
            evs.append((level, msg))

        monkeypatch.setattr(tg_client.TelegramManager, "_ev", fake_ev)
        orig = asyncio.sleep
        monkeypatch.setattr(tg_client.asyncio, "sleep", lambda s: orig(0))

        class Fake:
            connects = 0

            def is_connected(self):
                return True

            async def get_me(self):
                raise AuthKeyDuplicatedError(request=None)

            async def connect(self):
                Fake.connects += 1

            async def disconnect(self):
                pass

        m = tg_client.TelegramManager()

        async def on_session(s, err=""):
            saved.append((s, err))

        m.on_session = on_session
        c = Fake()
        m.client = c
        asyncio.get_event_loop_policy().new_event_loop().run_until_complete(asyncio.wait_for(m._watchdog(c), 5))
        assert m.client is None and m.error == tg_client.DEAD_MSG
        assert saved and saved[0][0] == ""
        assert Fake.connects == 0
        assert any(l == "error" for l, _ in evs)

    def test_start_client_options(self, monkeypatch):
        import tg_client
        captured = {}

        class FakeTC:
            def __init__(self, *a, **kw):
                captured.update(kw)

            async def connect(self):
                pass

            async def is_user_authorized(self):
                return False

            async def disconnect(self):
                pass

        monkeypatch.setattr(tg_client, "TelegramClient", FakeTC)
        m = tg_client.TelegramManager()
        ok = asyncio.get_event_loop_policy().new_event_loop().run_until_complete(m.start("", "1", "x"))
        assert ok is False
        assert captured["connection_retries"] is None and captured["auto_reconnect"] is True


# ---- regression ----
class TestRegression:
    def test_stats(self, admin):
        r = admin.get(f"{BASE_URL}/api/stats")
        assert r.status_code == 200 and isinstance(r.json(), dict)
