# Iteration 2: multi-tenant auth, data isolation, overlap signals, channel stats, billing, admin, access gate, telegram errors
import os
import time
import uuid
import pytest
import requests
from datetime import datetime, timedelta, timezone
from pymongo import MongoClient

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL').rstrip('/')
ADMIN_EMAIL = "kftn777@gmail.com"
ADMIN_PASSWORD = "Stk5zSjnoljyOG"  # from /app/memory/test_credentials.md
WALLET = "TXYZopYRdj2D9XRtbG411XZZ3kM5VkAeBf"


def _mongo():
    env = {}
    for line in open("/app/backend/.env"):
        if "=" in line:
            k, v = line.strip().split("=", 1)
            env[k] = v.strip('"')
    return MongoClient(env["MONGO_URL"])[env["DB_NAME"]]


DB = _mongo()
CREATED_UIDS = []


def new_user(prefix="u"):
    s = requests.Session()
    email = f"test_{prefix}_{uuid.uuid4().hex[:8]}@example.com"
    r = s.post(f"{BASE_URL}/api/auth/register", json={"email": email, "password": "secret123", "name": f"TEST_{prefix}"})
    assert r.status_code == 200, r.text
    CREATED_UIDS.append(r.json()["user_id"])
    return s, r.json(), email


@pytest.fixture(scope="module")
def admin():
    s = requests.Session()
    r = s.post(f"{BASE_URL}/api/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    if r.status_code != 200:
        pytest.skip(f"admin login failed {r.text}")
    return s


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    for uid in CREATED_UIDS:
        for c in ("signals", "trades", "virtual_accounts", "orders"):
            DB[c].delete_many({"user_id": uid})
        DB.settings.delete_one({"_id": uid})
        DB.users.delete_one({"user_id": uid})


def wait_signal(s, sig_id, statuses=("done", "ignored", "error", "skipped"), timeout=60):
    for _ in range(timeout):
        sig = next((x for x in s.get(f"{BASE_URL}/api/signals").json() if x["id"] == sig_id), None)
        if sig and sig["status"] in statuses:
            return sig
        time.sleep(1)
    return sig


# --- Unauthenticated access
@pytest.mark.parametrize("path", ["/api/status", "/api/settings", "/api/signals", "/api/trades", "/api/stats",
                                  "/api/stats/channels", "/api/billing/plans", "/api/billing/orders", "/api/admin/config",
                                  "/api/auth/me"])
def test_unauth_401(path):
    assert requests.get(f"{BASE_URL}{path}").status_code == 401


def test_unauth_post_401():
    assert requests.post(f"{BASE_URL}/api/signals/test", json={"text": "x"}).status_code == 401


# --- Auth
def test_register_trial_and_duplicate():
    s, u, email = new_user("reg")
    assert u["role"] == "user" and u["active_trial"] and u["full_access"] and not u["is_admin"]
    tu = datetime.fromisoformat(u["trial_until"])
    assert abs((tu - datetime.now(timezone.utc)) - timedelta(days=3)) < timedelta(minutes=5)
    dup = requests.post(f"{BASE_URL}/api/auth/register", json={"email": email.upper(), "password": "secret123"})
    assert dup.status_code == 400 and "уже зарегистрирован" in dup.json()["detail"]
    bad = requests.post(f"{BASE_URL}/api/auth/login", json={"email": email, "password": "wrongpw"})
    assert bad.status_code == 401 and bad.json()["detail"] == "Неверный e-mail или пароль"
    doc = DB.users.find_one({"email": email})
    assert doc["password_hash"].startswith("$2b$")


def test_brute_force_lockout():
    s, u, email = new_user("bf")
    codes = [requests.post(f"{BASE_URL}/api/auth/login", json={"email": email, "password": "nopenope"}).status_code for _ in range(6)]
    assert codes[-1] == 429, codes


def test_logout_then_me_401():
    s, u, _ = new_user("lo")
    assert s.get(f"{BASE_URL}/api/auth/me").status_code == 200
    assert s.post(f"{BASE_URL}/api/auth/logout").status_code == 200
    assert s.get(f"{BASE_URL}/api/auth/me").status_code == 401


def test_admin_login_and_regular_403(admin):
    me = admin.get(f"{BASE_URL}/api/auth/me").json()
    assert me["is_admin"] and me["role"] == "admin"
    s, _, _ = new_user("nr")
    for p in ("/api/admin/config", "/api/admin/users", "/api/admin/orders"):
        assert s.get(f"{BASE_URL}{p}").status_code == 403


# --- Data isolation + overlap
def test_isolation_and_overlap():
    a, ua, _ = new_user("a")
    b, ub, _ = new_user("b")
    a.put(f"{BASE_URL}/api/settings", json={"fixed_amount": 3})
    assert b.get(f"{BASE_URL}/api/settings").json()["fixed_amount"] == 1.0

    # overlap without previous -> ignored
    r = b.post(f"{BASE_URL}/api/signals/test", json={"text": "Перекрытие x2"}).json()
    assert r["status"] == "ignored", r
    sb = wait_signal(b, r["id"])
    assert "нет исходного" in sb["note"]

    s1 = a.post(f"{BASE_URL}/api/signals/test", json={"text": "BTC/USD 🔼 CALL 30 сек"}).json()
    assert s1["parsed"]["is_signal"] and s1["parsed"]["direction"] == "call", s1
    time.sleep(4)
    s2 = a.post(f"{BASE_URL}/api/signals/test", json={"text": "Перекрытие x2"}).json()
    assert s2["parsed"].get("overlap", {}).get("prev_signal_id") == s1["id"], s2
    assert s2["parsed"]["overlap"]["multiplier"] == 2
    time.sleep(3)
    trades = a.get(f"{BASE_URL}/api/trades?kind=virtual").json()
    orig = {t["strategy"]: t for t in trades if t["signal_id"] == s1["id"]}
    ov = {t["strategy"]: t for t in trades if t["signal_id"] == s2["id"]}
    assert orig and ov, (orig, ov)
    for st, t in ov.items():
        assert t["overlap"] is True
        assert abs(t["amount"] - round(orig[st]["amount"] * 2, 2)) < 0.01, (st, t["amount"], orig[st]["amount"])

    # isolation: B sees none of A's
    assert all(x["user_id"] == ub["user_id"] for x in b.get(f"{BASE_URL}/api/signals").json())
    assert b.get(f"{BASE_URL}/api/trades").json() == []
    assert s1["id"] not in [x["id"] for x in b.get(f"{BASE_URL}/api/signals").json()]

    # channel stats
    rows = a.get(f"{BASE_URL}/api/stats/channels").json()
    manual = [x for x in rows if x["channel_id"] is None]
    assert manual and manual[0]["title"] == "Ручной тест" and manual[0]["signals"] >= 1
    assert set(manual[0]["virtual"]) == {"fixed", "percent", "martingale", "fixed_mg", "percent_mg"}

    # wait for completion
    f = wait_signal(a, s2["id"], timeout=60)
    assert f["status"] == "done", f


# --- Access gate
def test_access_gate_notes():
    s, u, _ = new_user("gate")
    r = s.post(f"{BASE_URL}/api/signals/test", json={"text": "EUR/USD вниз 30 сек"}).json()
    sig = wait_signal(s, r["id"])
    assert "автоторговля выключена" in sig["note"], sig
    DB.users.update_one({"user_id": u["user_id"]}, {"$set": {"trial_until": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()}})
    me = s.get(f"{BASE_URL}/api/auth/me").json()
    assert me["full_access"] is False
    s.post(f"{BASE_URL}/api/bot/auto-trade", json={"enabled": True})
    r = s.post(f"{BASE_URL}/api/signals/test", json={"text": "EUR/USD вниз 30 сек"}).json()
    sig = wait_signal(s, r["id"])
    assert "нужна подписка" in sig["note"], sig


# --- Admin config, billing, extend
def test_admin_config_billing_extend(admin):
    orig = admin.get(f"{BASE_URL}/api/admin/config").json()
    try:
        u, uu, _ = new_user("bill")
        if not orig["trc20_wallet"]:
            pl = u.get(f"{BASE_URL}/api/billing/plans").json()
            assert pl["methods"] == {"nowpayments": False, "cryptopay": False, "trc20": False}
        plans = {k: {**v} for k, v in orig["plans"].items()}
        plans["week"]["price"] = 11.0
        r = admin.put(f"{BASE_URL}/api/admin/config", json={"plans": plans, "trial_days": 4, "trc20_wallet": WALLET})
        assert r.status_code == 200
        c = admin.get(f"{BASE_URL}/api/admin/config").json()
        assert c["plans"]["week"]["price"] == 11.0 and c["trial_days"] == 4 and c["trc20_wallet"] == WALLET
        assert c["methods"]["trc20"] is True and c["methods"]["nowpayments"] is False and c["methods"]["cryptopay"] is False

        for m in ("nowpayments", "cryptopay"):
            r = u.post(f"{BASE_URL}/api/billing/checkout", json={"plan": "month", "method": m})
            assert r.status_code == 400 and r.json()["detail"] == "Этот способ оплаты пока не настроен"
        assert u.post(f"{BASE_URL}/api/billing/checkout", json={"plan": "zzz", "method": "trc20"}).status_code == 400
        o = u.post(f"{BASE_URL}/api/billing/checkout", json={"plan": "month", "method": "trc20"}).json()
        assert o["wallet"] == WALLET and o["status"] == "pending"
        assert 30 < o["pay_amount"] < 31 and o["pay_amount"] != 30
        orders = u.get(f"{BASE_URL}/api/billing/orders").json()
        assert orders[0]["order_id"] == o["order_id"]
        st = u.get(f"{BASE_URL}/api/billing/orders/{o['order_id']}").json()
        assert st["status"] == "pending"

        # extend / cut
        x = admin.post(f"{BASE_URL}/api/admin/users/{uu['user_id']}/extend", json={"days": 30}).json()
        su = datetime.fromisoformat(x["sub_until"])
        assert abs((su - datetime.now(timezone.utc)) - timedelta(days=30)) < timedelta(minutes=5)
        assert u.get(f"{BASE_URL}/api/auth/me").json()["active_sub"] is True
        x = admin.post(f"{BASE_URL}/api/admin/users/{uu['user_id']}/extend", json={"days": -30}).json()
        assert x["active_sub"] is False and x["sub_until"] is None
        assert any(r["user_id"] == uu["user_id"] for r in admin.get(f"{BASE_URL}/api/admin/users").json())
    finally:
        admin.put(f"{BASE_URL}/api/admin/config", json={"plans": orig["plans"], "trial_days": orig["trial_days"],
                                                         "trc20_wallet": orig["trc20_wallet"]})


# --- Telegram error handling
def test_telegram_fake_keys():
    s, _, _ = new_user("tg")
    r = s.post(f"{BASE_URL}/api/telegram/send-code", json={"api_id": "12345", "api_hash": "0" * 32, "phone": "+79990000000"})
    assert r.status_code == 400 and r.json()["detail"].startswith("Не удалось отправить код"), r.text
    print("send-code:", r.json()["detail"])
    r = s.post(f"{BASE_URL}/api/telegram/qr-start", json={"api_id": "12345", "api_hash": "0" * 32})
    assert r.status_code == 400, r.text
    print("qr:", r.json()["detail"])
    assert s.post(f"{BASE_URL}/api/telegram/cancel").status_code == 200
    assert s.post(f"{BASE_URL}/api/telegram/channels/add", json={"link": "@durov"}).status_code == 400
