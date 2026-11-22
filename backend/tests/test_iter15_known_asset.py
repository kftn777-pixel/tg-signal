# Iter15: engine.known_asset + YouTube unknown-asset guard + regressions
import os, sys, asyncio, time
import pytest, requests

sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")
load_dotenv("/app/frontend/.env")
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
YT = "yt:UCfiwzLy-8yKzIbsmZTzxDgw"
EMAIL, PWD = "voicetest1@example.com", "Voice12345"


# --- unit: known_asset
@pytest.mark.parametrize("a", ["EURUSD", "GBPJPY", "EURUSD_otc", "BTCUSD", "ETHUSD", "XAUUSD", "UKBRENT", "EUR/USD"])
def test_known_true(a):
    import engine
    assert engine.known_asset(a) is True


@pytest.mark.parametrize("a", ["BRAT", "AAPL", "", None])
def test_known_false(a):
    import engine
    assert engine.known_asset(a) is False


@pytest.fixture(scope="module")
def sess():
    s = requests.Session()
    r = s.post(f"{BASE_URL}/api/auth/login", json={"email": EMAIL, "password": PWD})
    if r.status_code != 200:
        pytest.skip("login failed")
    return s


@pytest.fixture(scope="module")
def uid(sess):
    r = sess.get(f"{BASE_URL}/api/auth/me")
    d = r.json()
    return d.get("user_id") or d.get("id") or d.get("user", {}).get("user_id")


def run(coro):
    import motor  # noqa
    import db
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


async def _proc(uid, text, chat, patch=None):
    import importlib, db as dbm
    from motor.motor_asyncio import AsyncIOMotorClient
    # fresh client per loop
    dbm.db = AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    import engine
    engine.db = dbm.db
    import db as d2
    orig = engine.parse_signal
    if patch:
        async def fake(t, mem=None):
            return dict(patch)
        engine.parse_signal = fake
    try:
        r = await engine.process_signal(uid, text, chat)
        await asyncio.sleep(1)
        doc = await dbm.db.signals.find_one({"id": r["id"]}, {"_id": 0})
        return r, doc
    finally:
        engine.parse_signal = orig


def test_yt_brat_real_parse(uid):
    r, doc = run(_proc(uid, "bay ili sell brat", YT))
    print(r["status"], r.get("note"), doc.get("parsed"))
    assert r["status"] == "ignored"
    assert doc["note"].startswith("Неизвестный актив") or doc["note"] == "Не сигнал"


def test_yt_brat_patched(uid):
    r, doc = run(_proc(uid, "bay ili sell brat", YT,
                       {"is_signal": True, "asset": "BRAT", "direction": "call", "otc": False, "expiry_seconds": 60}))
    assert r["status"] == "ignored"
    assert doc["note"] == "Неизвестный актив «BRAT» — не сигнал"
    assert doc["parsed"]["is_signal"] is False
    assert doc["status"] == "ignored"


def test_telegram_unknown_asset_not_blocked(uid):
    # guard applies only to youtube: manual source with patched BRAT should not be ignored by guard
    r, doc = run(_proc(uid, "TEST_brat", None,
                       {"is_signal": True, "asset": "BRAT", "direction": "call", "otc": False, "expiry_seconds": 60}))
    assert not (doc.get("note") or "").startswith("Неизвестный актив")


def test_yt_valid_signal_executes(uid):
    r, doc = run(_proc(uid, "EUR/USD вверх 1 мин", YT))
    print(r["status"], r.get("note"), doc)
    assert r["status"] in ("executing", "done", "waiting"), r


def test_manual_signal_api(sess):
    r = sess.post(f"{BASE_URL}/api/signals/test", json={"text": "EUR/USD вверх 3 мин"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "executing", r.json()


@pytest.mark.parametrize("ep", ["/api/youtube/channels", "/api/sessions", "/api/compare"])
def test_regress_endpoints(sess, ep):
    assert sess.get(f"{BASE_URL}{ep}").status_code == 200
