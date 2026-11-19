# Iteration 4: Telegram dead-session handling (AuthKeyDuplicated), 400 JSON errors instead of 500, CORS on errors
import os
import uuid
import pytest
import requests
from pymongo import MongoClient

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL').rstrip('/')
ADMIN_EMAIL = "kftn777@gmail.com"
ADMIN_PASSWORD = "Stk5zSjnoljyOG"  # from /app/memory/test_credentials.md
ORIGIN = BASE_URL


def _mongo():
    env = {}
    for line in open("/app/backend/.env"):
        if "=" in line:
            k, v = line.strip().split("=", 1)
            env[k] = v.strip('"')
    return MongoClient(env["MONGO_URL"])[env["DB_NAME"]]


DB = _mongo()
CREATED = []


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    for uid in CREATED:
        for c in ("signals", "trades", "virtual_accounts", "orders"):
            DB[c].delete_many({"user_id": uid})
        DB.settings.delete_one({"_id": uid})
        DB.users.delete_one({"user_id": uid})


@pytest.fixture(scope="module")
def admin():
    s = requests.Session()
    r = s.post(f"{BASE_URL}/api/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    if r.status_code != 200:
        pytest.skip(f"admin login failed {r.text}")
    return s


@pytest.fixture(scope="module")
def user():
    s = requests.Session()
    email = f"test_tg_{uuid.uuid4().hex[:8]}@example.com"
    r = s.post(f"{BASE_URL}/api/auth/register", json={"email": email, "password": "secret123", "name": "TEST_tg"})
    assert r.status_code == 200, r.text
    CREATED.append(r.json()["user_id"])
    return s


# --- Admin status shows session_error
def test_admin_status_session_error(admin):
    r = admin.get(f"{BASE_URL}/api/status")
    assert r.status_code == 200
    t = r.json()["telegram"]
    assert t["authorized"] is False
    assert t["session_error"] and "Telegram завершил сессию" in t["session_error"]


def test_admin_pocket_still_connected(admin):
    p = admin.get(f"{BASE_URL}/api/status").json()["pocket"]
    print("pocket:", p)
    assert p["connected"] is True


def test_admin_dialogs_400(admin):
    r = admin.get(f"{BASE_URL}/api/telegram/dialogs")
    assert r.status_code == 400
    assert r.json()["detail"] == "Telegram не подключен"


def test_admin_channels_add_400(admin):
    r = admin.post(f"{BASE_URL}/api/telegram/channels/add", json={"link": "@TEST_channel"})
    assert r.status_code == 400
    assert r.json()["detail"] == "Telegram не подключен"


def test_admin_settings_keys_preserved(admin):
    s = admin.get(f"{BASE_URL}/api/settings").json()
    assert s.get("tg_api_id")
    assert s["has_tg_api_hash"] is True
    assert s["has_tg_session"] is False


# --- New user (no session)
def test_user_status_no_session_error(user):
    t = user.get(f"{BASE_URL}/api/status").json()["telegram"]
    assert t["authorized"] is False
    assert t["session_error"] is None


def test_user_dialogs_400(user):
    r = user.get(f"{BASE_URL}/api/telegram/dialogs")
    assert r.status_code == 400 and r.json()["detail"] == "Telegram не подключен"


def test_user_channels_add_400(user):
    r = user.post(f"{BASE_URL}/api/telegram/channels/add", json={"link": "@durov"})
    assert r.status_code == 400 and "Telegram не подключен" in r.json()["detail"]


def test_user_channels_add_validation_422(user):
    r = user.post(f"{BASE_URL}/api/telegram/channels/add", json={"link": ""})
    assert r.status_code == 422


def test_user_send_code_missing_keys_400(user):
    r = user.post(f"{BASE_URL}/api/telegram/send-code", json={"api_id": "", "api_hash": "", "phone": ""})
    assert r.status_code == 400 and r.json()["detail"] == "Укажите API ID и API Hash"


def test_user_qr_fake_keys_400(user):
    r = user.post(f"{BASE_URL}/api/telegram/qr-start", json={"api_id": "123456", "api_hash": "0" * 32}, timeout=60)
    print(r.status_code, r.text)
    assert r.status_code == 400
    assert r.json()["detail"].startswith("Не удалось создать QR-код")


def test_user_qr_non_numeric_api_id_400(user):
    r = user.post(f"{BASE_URL}/api/telegram/qr-start", json={"api_id": "abc", "api_hash": "x" * 32}, timeout=60)
    print(r.status_code, r.text)
    assert r.status_code != 500, r.text
    assert "detail" in r.json()


def test_user_send_code_fake_keys_400(user):
    r = user.post(f"{BASE_URL}/api/telegram/send-code", json={"api_id": "123456", "api_hash": "0" * 32, "phone": "+10000000000"}, timeout=60)
    print(r.status_code, r.text)
    assert r.status_code == 400
    assert r.json()["detail"].startswith("Не удалось отправить код")


def test_user_verify_without_pending_400(user):
    r = user.post(f"{BASE_URL}/api/telegram/verify", json={"code": "12345"})
    assert r.status_code == 400 and r.json()["detail"] == "Сначала запросите код"


def test_user_resend_without_pending_400(user):
    r = user.post(f"{BASE_URL}/api/telegram/resend-code")
    assert r.status_code == 400


def test_user_logout_when_not_connected(user):
    r = user.post(f"{BASE_URL}/api/telegram/logout")
    assert r.status_code == 200 and r.json()["ok"] is True


def test_error_responses_have_cors(user):
    r = user.get(f"{BASE_URL}/api/telegram/dialogs", headers={"Origin": ORIGIN})
    assert r.status_code == 400
    print("ACAO:", r.headers.get("access-control-allow-origin"))
    assert r.headers.get("access-control-allow-origin") in (ORIGIN, "*")
