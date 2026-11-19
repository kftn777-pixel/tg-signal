# Iter20: alias_asset OTC suffix, yahoo futures symbols, virtual price for GOLD, YouTube viewer chat not a trader report
import os, sys, asyncio
import pytest, requests

sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")
load_dotenv("/app/frontend/.env")
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
YT = "yt:UCfiwzLy-8yKzIbsmZTzxDgw"
TG = -1009999000111
EMAIL, PWD = "voicetest1@example.com", "Voice12345"
CREATED = []


# --- unit: alias_asset
@pytest.mark.parametrize("a,exp", [("EURUSDOTC", "EURUSD"), ("EURUSD_otc", "EURUSD"), ("#AAPL", "#AAPL"),
                                   ("GOLD", "XAUUSD"), ("BRAT", "BRAT"), ("EUR/USD OTC", "EURUSD")])
def test_alias(a, exp):
    import engine
    assert engine.alias_asset(a) == exp


def test_known_asset_brat_false():
    import engine
    assert engine.known_asset("EURUSD")
    assert not engine.known_asset(engine.alias_asset("BRAT"))


# --- unit: yahoo_symbol futures
@pytest.mark.parametrize("a,exp", [("XAUUSD", "GC=F"), ("XAGUSD", "SI=F"), ("UKBRENT", "BZ=F"), ("USCRUDE", "CL=F"),
                                   ("EURUSD", "EURUSD=X"), ("#AAPL", "AAPL")])
def test_yahoo_symbol(a, exp):
    import prices
    assert prices.yahoo_symbol(a) == exp


def test_market_price_gold_live():
    import prices
    loop = asyncio.new_event_loop()
    try:
        p, src = loop.run_until_complete(prices.market_price("XAUUSD"))
    finally:
        loop.close()
    print("XAUUSD", p, src)
    assert p and p > 500 and src == "yahoo"


@pytest.fixture(scope="module")
def uid():
    s = requests.Session()
    r = s.post(f"{BASE_URL}/api/auth/login", json={"email": EMAIL, "password": PWD})
    if r.status_code != 200:
        pytest.skip("login failed")
    d = s.get(f"{BASE_URL}/api/auth/me").json()
    return d.get("user_id") or d.get("id") or d.get("user", {}).get("user_id")


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    if not CREATED:
        return
    from pymongo import MongoClient
    db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    db.trades.delete_many({"signal_id": {"$in": CREATED}})
    db.signals.delete_many({"id": {"$in": CREATED}})


LOOP = asyncio.new_event_loop()


def run(coro):
    return LOOP.run_until_complete(coro)


async def _proc(uid, text, chat, patch=None, extra=None, wait=1, prev_patch=None):
    import db as dbm
    from motor.motor_asyncio import AsyncIOMotorClient
    import engine, volatility, prices as pr
    if not getattr(dbm, "_t20", False):
        dbm.db = AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
        dbm._t20 = True
        for m in (engine, volatility, pr):
            if hasattr(m, "db"):
                m.db = dbm.db
    orig = engine.parse_signal
    if patch:
        async def fake(t):
            return dict(patch)
        engine.parse_signal = fake
    try:
        r = await engine.process_signal(uid, text, chat, extra=extra)
        CREATED.append(r["id"])
        await asyncio.sleep(wait)
        doc = await dbm.db.signals.find_one({"id": r["id"]}, {"_id": 0})
        trades = await dbm.db.trades.find({"signal_id": r["id"]}, {"_id": 0}).to_list(50)
        return r, doc, trades
    finally:
        engine.parse_signal = orig


def test_yt_eurusdotc_executes_with_otc(uid):
    r, doc, _ = run(_proc(uid, "TEST_eurusd otc up", YT,
                          {"is_signal": True, "asset": "EURUSDOTC", "direction": "call", "otc": False, "expiry_seconds": 60}))
    print(r["status"], r.get("parsed"), doc.get("note"))
    assert r["status"] == "executing", r
    assert r["parsed"]["asset"] == "EURUSD"
    assert r["parsed"]["otc"] is True
    assert r["parsed"]["po_asset"] == "EURUSD_otc"


def test_yt_gold_virtual_has_price(uid):
    r, doc, trades = run(_proc(uid, "TEST_gold up price", YT,
                               {"is_signal": True, "asset": "GOLD", "direction": "call", "otc": False, "expiry_seconds": 60},
                               wait=12))
    print(r["status"], doc.get("status"), doc.get("note"), [(t["kind"], t.get("open_price"), t.get("price_source")) for t in trades])
    assert r["parsed"]["asset"] == "XAUUSD"
    assert "нет цены" not in (doc.get("note") or "")
    virt = [t for t in trades if t["kind"] == "virtual"]
    assert virt, f"no virtual trades; note={doc.get('note')}"
    assert virt[0]["open_price"] and virt[0]["open_price"] > 500


def test_yt_viewer_not_report(uid):
    r, doc, _ = run(_proc(uid, "Stop loss he is asking for 100$", YT, extra={"staff": False},
                          patch={"is_signal": False, "asset": None, "direction": None, "otc": False, "expiry_seconds": None}))
    print(r["status"], doc.get("note"), doc.get("trader_result"))
    assert "Отчёт трейдера" not in (doc.get("note") or "")
    assert not (doc.get("parsed") or {}).get("report")


def test_yt_staff_report_works(uid):
    r, doc, _ = run(_proc(uid, "Минус", YT, extra={"staff": True}))
    print(r["status"], doc.get("note"))
    assert doc["note"].startswith("Отчёт трейдера: минус")


def test_tg_report_works(uid):
    r, doc, _ = run(_proc(uid, "Минус", TG))
    print(r["status"], doc.get("note"))
    assert doc["note"].startswith("Отчёт трейдера: минус")


def test_yt_viewer_minus_not_report(uid):
    r, doc, _ = run(_proc(uid, "Минус", YT, extra={"staff": False},
                          patch={"is_signal": False, "asset": None, "direction": None, "otc": False, "expiry_seconds": None}))
    print(r["status"], doc.get("note"))
    assert "Отчёт трейдера" not in (doc.get("note") or "")


@pytest.mark.parametrize("ep", ["/api/youtube/channels", "/api/settings", "/api/signals"])
def test_regress(ep):
    s = requests.Session()
    s.post(f"{BASE_URL}/api/auth/login", json={"email": EMAIL, "password": PWD})
    r = s.get(f"{BASE_URL}{ep}")
    assert r.status_code == 200, r.text
