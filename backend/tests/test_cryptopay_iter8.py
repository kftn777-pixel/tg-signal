# CryptoBot (Crypto Pay) billing integration tests - iteration 8
import os, json, hmac, hashlib, uuid, time
from datetime import datetime, timezone, timedelta
from pathlib import Path
import pytest, requests
from dotenv import dotenv_values
from pymongo import MongoClient

FE_ENV = dotenv_values("/app/frontend/.env")
BE_ENV = dotenv_values("/app/backend/.env")
BASE_URL = FE_ENV["REACT_APP_BACKEND_URL"].rstrip("/")
TOKEN = os.environ.get("CRYPTO_PAY_TOKEN") or BE_ENV.get("CRYPTO_PAY_TOKEN")
ADMIN = ("kftn777@gmail.com", "Stk5zSjnoljyOG")
mdb = MongoClient(BE_ENV["MONGO_URL"])[BE_ENV["DB_NAME"]]
STATE = {}


def sig(raw: bytes) -> str:
    return hmac.new(hashlib.sha256(TOKEN.encode()).digest(), raw, hashlib.sha256).hexdigest()


def parse(s):
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def admin():
    s = requests.Session()
    r = s.post(f"{BASE_URL}/api/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]})
    assert r.status_code == 200, r.text
    return s


@pytest.fixture(scope="module")
def user():
    s = requests.Session()
    email = f"test_cp_{uuid.uuid4().hex[:8]}@example.com"
    r = s.post(f"{BASE_URL}/api/auth/register", json={"email": email, "password": "test1234", "name": "TEST_cp"})
    assert r.status_code in (200, 201), r.text
    me = s.get(f"{BASE_URL}/api/auth/me").json()
    STATE["email"] = email
    STATE["user_id"] = me.get("user_id") or me.get("user", {}).get("user_id")
    yield s
    if STATE.get("user_id"):
        mdb.orders.delete_many({"user_id": STATE["user_id"]})
        mdb.users.delete_one({"user_id": STATE["user_id"]})


class TestCryptoPay:
    def test_admin_config(self, admin):
        r = admin.get(f"{BASE_URL}/api/admin/config")
        assert r.status_code == 200
        d = r.json()
        assert d["methods"]["cryptopay"] is True
        assert d["cryptopay_webhook_path"].startswith("/api/webhooks/cryptopay/")
        assert TOKEN not in json.dumps(d)
        STATE["wh"] = d["cryptopay_webhook_path"]

    def test_plans_methods(self, user):
        r = user.get(f"{BASE_URL}/api/billing/plans")
        assert r.status_code == 200
        d = r.json()
        assert d["methods"]["cryptopay"] is True
        assert d["methods"]["nowpayments"] is False
        STATE["plans"] = d["plans"]

    def test_checkout_cryptopay(self, user):
        plan = "week" if "week" in STATE["plans"] else list(STATE["plans"])[0]
        STATE["plan"] = plan
        r = user.post(f"{BASE_URL}/api/billing/checkout", json={"plan": plan, "method": "cryptopay"})
        assert r.status_code == 200, r.text
        o = r.json()
        assert o["status"] == "pending" and o["method"] == "cryptopay"
        assert o["pay_url"].startswith("https://t.me/CryptoBot?start=")
        assert o["invoice_id"].isdigit()
        STATE["order"] = o

    def test_order_status_reconcile(self, user):
        o = STATE["order"]
        r = user.get(f"{BASE_URL}/api/billing/orders/{o['order_id']}")
        assert r.status_code == 200
        assert r.json()["status"] == "pending"

    def test_webhook_wrong_secret(self):
        r = requests.post(f"{BASE_URL}/api/webhooks/cryptopay/wrongsecret", data=b"{}",
                          headers={"crypto-pay-api-signature": "x"})
        assert r.status_code == 404

    def test_webhook_bad_sig(self):
        r = requests.post(f"{BASE_URL}{STATE['wh']}", data=b'{"update_type":"invoice_paid"}',
                          headers={"crypto-pay-api-signature": "deadbeef", "Content-Type": "application/json"})
        assert r.status_code == 401

    def test_webhook_paid_and_idempotent(self, user):
        o = STATE["order"]
        before = user.get(f"{BASE_URL}/api/auth/me").json()
        body = {"update_id": 1, "update_type": "invoice_paid", "request_date": "2026-01-01T00:00:00.000Z",
                "payload": {"invoice_id": int(o["invoice_id"]), "payload": o["order_id"], "asset": "USDT",
                            "amount": f"{o['amount']:.2f}", "status": "paid"}}
        raw = json.dumps(body).encode()
        h = {"crypto-pay-api-signature": sig(raw), "Content-Type": "application/json"}
        r = requests.post(f"{BASE_URL}{STATE['wh']}", data=raw, headers=h)
        assert r.status_code == 200 and r.json()["ok"] is True
        st = user.get(f"{BASE_URL}/api/billing/orders/{o['order_id']}").json()
        assert st["status"] == "paid"
        u1 = mdb.users.find_one({"user_id": STATE["user_id"]})
        su1 = parse(u1["sub_until"])
        exp = datetime.now(timezone.utc) + timedelta(days=o["days"])
        assert abs((su1 - exp).total_seconds()) < 120, (su1, exp)
        # idempotent
        r2 = requests.post(f"{BASE_URL}{STATE['wh']}", data=raw, headers=h)
        assert r2.status_code == 200
        u2 = mdb.users.find_one({"user_id": STATE["user_id"]})
        assert u2["sub_until"] == u1["sub_until"]

    def test_underpaid_webhook_not_granted(self, user):
        r = user.post(f"{BASE_URL}/api/billing/checkout", json={"plan": STATE["plan"], "method": "cryptopay"})
        assert r.status_code == 200
        o = r.json()
        body = {"update_type": "invoice_paid", "payload": {"invoice_id": int(o["invoice_id"]), "payload": o["order_id"],
                                                           "asset": "USDT", "amount": "0.01", "status": "paid"}}
        raw = json.dumps(body).encode()
        r = requests.post(f"{BASE_URL}{STATE['wh']}", data=raw, headers={"crypto-pay-api-signature": sig(raw)})
        assert r.status_code == 200
        assert mdb.orders.find_one({"order_id": o["order_id"]})["status"] == "pending"

    def test_regression_trc20(self, user):
        r = user.post(f"{BASE_URL}/api/billing/checkout", json={"plan": STATE["plan"], "method": "trc20"})
        assert r.status_code == 200, r.text
        o = r.json()
        assert o["method"] == "trc20" and o["wallet"] and o["pay_amount"] > 0

    def test_regression_nowpayments_400(self, user):
        r = user.post(f"{BASE_URL}/api/billing/checkout", json={"plan": STATE["plan"], "method": "nowpayments"})
        assert r.status_code == 400
