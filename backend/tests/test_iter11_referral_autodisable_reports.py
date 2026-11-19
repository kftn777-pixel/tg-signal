# Iteration 11: referral program, auto-disable channel, daily report, settings, admin referral_days
import os
import sys
import uuid
import asyncio
from datetime import datetime, timedelta, timezone
import pytest
import requests

sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv
load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
ADMIN_EMAIL = os.environ["ADMIN_EMAIL"]
ADMIN_PASSWORD = os.environ["ADMIN_PASSWORD"]

LOOP = asyncio.new_event_loop()
asyncio.set_event_loop(LOOP)


def run(coro):
    return LOOP.run_until_complete(coro)


from db import db, iso  # noqa: E402
import billing  # noqa: E402
import engine  # noqa: E402
import reports  # noqa: E402

CREATED_USERS = []


def pdt(v):
    d = datetime.fromisoformat(v)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def register(ref=""):
    s = requests.Session()
    email = f"test_{uuid.uuid4().hex[:8]}@example.com"
    r = s.post(f"{BASE_URL}/api/auth/register", json={"email": email, "password": "testpass123", "name": "TEST_user", "ref": ref})
    assert r.status_code == 200, r.text
    CREATED_USERS.append(r.json()["user_id"])
    return s, r.json()


def make_order(uid, email):
    oid = "TEST_" + uuid.uuid4().hex
    run(db.orders.insert_one({"order_id": oid, "user_id": uid, "email": email, "plan": "week", "plan_title": "Неделя",
                              "days": 7, "amount": 10.0, "method": "trc20", "status": "pending", "created_at": iso(),
                              "expires_at": iso(datetime.now(timezone.utc) + timedelta(hours=1)),
                              "expected_units": 10_000_000 + int(uuid.uuid4().int % 999) * 1000, "wallet": "TEST_wallet"}))
    return oid


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    for uid in CREATED_USERS:
        run(db.orders.delete_many({"user_id": uid}))
        run(db.trades.delete_many({"user_id": uid}))
        run(db.virtual_accounts.delete_many({"user_id": uid}))
        run(db.settings.delete_one({"_id": uid}))
        run(db.users.delete_one({"user_id": uid}))


# Referral E2E
class TestReferral:
    def test_referral_flow(self):
        sa, a = register()
        r = sa.get(f"{BASE_URL}/api/referrals")
        assert r.status_code == 200
        ra = r.json()
        code = ra["ref_code"]
        assert isinstance(code, str) and len(code) == 8
        assert ra["friends"] == [] and ra["days_earned"] == 0 and ra["reward_days"] >= 0
        sb, b = register(ref=code)
        bdoc = run(db.users.find_one({"user_id": b["user_id"]}))
        assert bdoc["referred_by"] == a["user_id"]
        ra = sa.get(f"{BASE_URL}/api/referrals").json()
        assert len(ra["friends"]) == 1 and ra["friends"][0]["paid"] is False
        assert "***@" in ra["friends"][0]["email"]
        reward = ra["reward_days"]
        # first grant
        o1 = make_order(b["user_id"], b["email"])
        assert run(billing.grant(o1, {})) is True
        bdoc = run(db.users.find_one({"user_id": b["user_id"]}))
        assert abs((pdt(bdoc["sub_until"]) - datetime.now(timezone.utc)).total_seconds() - 7 * 86400) < 120
        adoc = run(db.users.find_one({"user_id": a["user_id"]}))
        assert abs((pdt(adoc["sub_until"]) - datetime.now(timezone.utc)).total_seconds() - reward * 86400) < 120
        ra = sa.get(f"{BASE_URL}/api/referrals").json()
        assert ra["friends"][0]["paid"] is True and ra["days_earned"] == reward
        # second grant: not rewarded again; same order twice -> False
        assert run(billing.grant(o1, {})) is False
        a_sub1 = adoc["sub_until"]
        o2 = make_order(b["user_id"], b["email"])
        assert run(billing.grant(o2, {})) is True
        adoc2 = run(db.users.find_one({"user_id": a["user_id"]}))
        assert adoc2["sub_until"] == a_sub1 and adoc2.get("ref_days_earned") == reward
        bdoc2 = run(db.users.find_one({"user_id": b["user_id"]}))
        assert abs((pdt(bdoc2["sub_until"]) - datetime.now(timezone.utc)).total_seconds() - 14 * 86400) < 120
        mr = sa.get(f"{BASE_URL}/api/auth/me"); print("ME", mr.status_code, mr.text[:300]); me = mr.json()
        assert me["active_sub"] is True

    def test_invalid_ref_ignored(self):
        _, c = register(ref="zzzzzzzz")
        cdoc = run(db.users.find_one({"user_id": c["user_id"]}))
        assert cdoc["referred_by"] is None and len(cdoc["ref_code"]) == 8

    def test_referrals_requires_auth(self):
        assert requests.get(f"{BASE_URL}/api/referrals").status_code == 401


# Admin referral_days config
class TestAdminConfig:
    def test_referral_days_put(self):
        s = requests.Session()
        assert s.post(f"{BASE_URL}/api/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}).status_code == 200
        orig = s.get(f"{BASE_URL}/api/admin/config").json().get("referral_days", 7)
        try:
            r = s.put(f"{BASE_URL}/api/admin/config", json={"referral_days": 11})
            assert r.status_code == 200, r.text
            assert s.get(f"{BASE_URL}/api/admin/config").json()["referral_days"] == 11
            assert s.put(f"{BASE_URL}/api/admin/config", json={"referral_days": 91}).status_code == 422
        finally:
            s.put(f"{BASE_URL}/api/admin/config", json={"referral_days": orig})
        assert s.get(f"{BASE_URL}/api/admin/config").json()["referral_days"] == orig

    def test_non_admin_forbidden(self):
        s, _ = register()
        assert s.put(f"{BASE_URL}/api/admin/config", json={"referral_days": 3}).status_code == 403


CH = {"id": -100888, "title": "X", "real": True}


def seed_trades(uid, results):
    base = datetime.now(timezone.utc) - timedelta(minutes=len(results) * 5)
    docs = []
    for i, res in enumerate(results):
        docs.append({"id": uuid.uuid4().hex, "user_id": uid, "kind": "virtual", "strategy": "fixed", "channel_id": CH["id"],
                     "status": "closed", "result": res, "overlap": False, "asset": "EURUSD", "direction": "call",
                     "opened_at": iso(base + timedelta(minutes=i * 5)), "amount": 1.0, "payout": 85,
                     "profit": 0.85 if res == "win" else -1.0, "signal_id": "TEST_sig"})
    run(db.trades.insert_many(docs))


# Auto-disable + reports unit
class TestAutoDisableAndReport:
    def _user(self, results):
        _, u = register()
        uid = u["user_id"]
        run(db.settings.update_one({"_id": uid}, {"$set": {"tg_channels": [dict(CH)], "auto_disable_wr": 50, "auto_disable_min": 5}}, upsert=True))
        seed_trades(uid, results)
        from db import get_settings
        return uid, run(get_settings(uid))

    def test_auto_disable_low_wr(self):
        uid, s = self._user(["loss"] * 5)
        run(engine.auto_disable(uid, dict(CH), s))
        st = run(db.settings.find_one({"_id": uid}))
        assert st["tg_channels"][0]["real"] is False and st["tg_channels"][0].get("auto_disabled_at")

    def test_auto_disable_high_wr_stays(self):
        uid, s = self._user(["win", "win", "win", "loss", "loss"])
        run(engine.auto_disable(uid, dict(CH), s))
        assert run(db.settings.find_one({"_id": uid}))["tg_channels"][0]["real"] is True

    def test_auto_disable_not_enough_rows(self):
        uid, s = self._user(["loss"] * 4)
        run(engine.auto_disable(uid, dict(CH), s))
        assert run(db.settings.find_one({"_id": uid}))["tg_channels"][0]["real"] is True

    def test_build_report(self):
        uid, s = self._user(["win", "loss", "win", "win", "loss", "win"])
        start = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        text = run(reports.build_report(uid, s, start))
        print(text)
        assert "📊 Отчёт" in text and "Pocket Option:" in text
        assert "• X" in text and "демо: 6 сиг" in text and "WR 66.7%" in text


# Settings API + report-now
class TestSettings:
    def test_settings_persist_and_validation(self):
        s, _ = register()
        r = s.put(f"{BASE_URL}/api/settings", json={"auto_disable_wr": 40, "auto_disable_min": 10, "report_hour": 8, "daily_report": False})
        assert r.status_code == 200, r.text
        g = s.get(f"{BASE_URL}/api/settings").json()
        assert g["auto_disable_wr"] == 40 and g["auto_disable_min"] == 10 and g["report_hour"] == 8 and g["daily_report"] is False
        assert s.put(f"{BASE_URL}/api/settings", json={"report_hour": 24}).status_code == 422
        assert s.put(f"{BASE_URL}/api/settings", json={"auto_disable_min": 4}).status_code == 422

    def test_report_now_no_telegram(self):
        s, _ = register()
        r = s.post(f"{BASE_URL}/api/reports/send-now")
        assert r.status_code == 400 and r.json()["detail"] == "Telegram не подключен"
