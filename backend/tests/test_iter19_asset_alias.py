# Iter19: engine.alias_asset / known_asset + process_signal YouTube alias flow + regressions
import os, sys, asyncio
import pytest, requests

sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")
load_dotenv("/app/frontend/.env")
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
YT = "yt:UCfiwzLy-8yKzIbsmZTzxDgw"
EMAIL, PWD = "voicetest1@example.com", "Voice12345"


# --- unit: alias_asset
@pytest.mark.parametrize("a,exp", [("GOLD", "XAUUSD"), ("XAU", "XAUUSD"), ("ЗОЛОТО", "XAUUSD"), ("gold", "XAUUSD"),
                                   ("SILVER", "XAGUSD"), ("OIL", "USCRUDE"), ("WTI", "USCRUDE"), ("BRENT", "UKBRENT"),
                                   ("BTC", "BTCUSD"), ("BITCOIN", "BTCUSD"), ("ETH", "ETHUSD"), ("GOLD OTC", "XAUUSD"),
                                   ("GOLDOTC", "XAUUSD"), ("GOLD_OTC", "XAUUSD"), ("EURUSD", "EURUSD")])
def test_alias(a, exp):
    import engine
    assert engine.alias_asset(a) == exp
    assert engine.known_asset(engine.alias_asset(a))


# Edge: LLM-stripped "EURUSD OTC" -> "EURUSDOTC" (parse_signal removes spaces)
def test_alias_pair_otc_suffix_edge():
    import engine
    r = engine.alias_asset("EURUSDOTC")
    print("EURUSDOTC ->", r, engine.known_asset(r))


@pytest.fixture(scope="module")
def sess():
    s = requests.Session()
    r = s.post(f"{BASE_URL}/api/auth/login", json={"email": EMAIL, "password": PWD})
    if r.status_code != 200:
        pytest.skip("login failed")
    return s


@pytest.fixture(scope="module")
def uid(sess):
    d = sess.get(f"{BASE_URL}/api/auth/me").json()
    return d.get("user_id") or d.get("id") or d.get("user", {}).get("user_id")


def run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


async def _proc(uid, text, chat, patch=None):
    import db as dbm
    from motor.motor_asyncio import AsyncIOMotorClient
    dbm.db = AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    import engine
    engine.db = dbm.db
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


def test_yt_gold_executes(uid):
    r, doc = run(_proc(uid, "TEST_gold up", YT,
                       {"is_signal": True, "asset": "GOLD", "direction": "call", "otc": False, "expiry_seconds": 60}))
    print(r["status"], r.get("note"), doc.get("parsed"), doc.get("note"))
    assert r["status"] == "executing", r
    assert r["parsed"]["asset"] == "XAUUSD"
    assert r["parsed"]["po_asset"] == "XAUUSD"


def test_yt_gold_otc(uid):
    r, doc = run(_proc(uid, "TEST_gold otc down", YT,
                       {"is_signal": True, "asset": "GOLD OTC", "direction": "put", "otc": False, "expiry_seconds": 60}))
    print(r["status"], r.get("parsed"))
    assert r["status"] == "executing", r
    assert r["parsed"]["asset"] == "XAUUSD"
    assert r["parsed"]["otc"] is True
    assert r["parsed"]["po_asset"] == "XAUUSD_otc"


def test_yt_brent(uid):
    r, doc = run(_proc(uid, "TEST_brent down", YT,
                       {"is_signal": True, "asset": "BRENT", "direction": "put", "otc": False, "expiry_seconds": 60}))
    assert r["status"] == "executing", r
    assert r["parsed"]["asset"] == "UKBRENT"


def test_yt_brat_still_rejected(uid):
    r, doc = run(_proc(uid, "TEST_brat", YT,
                       {"is_signal": True, "asset": "BRAT", "direction": "call", "otc": False, "expiry_seconds": 60}))
    assert r["status"] == "ignored"
    assert doc["note"].startswith("Неизвестный актив")


def test_manual_quick_parse(sess):
    r = sess.post(f"{BASE_URL}/api/signals/test", json={"text": "EUR/USD вверх 3 мин"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == "executing", d
    assert d["parsed"]["asset"] == "EURUSD"


@pytest.mark.parametrize("ep", ["/api/youtube/channels", "/api/settings", "/api/signals"])
def test_regress(sess, ep):
    r = sess.get(f"{BASE_URL}{ep}")
    assert r.status_code == 200, r.text
