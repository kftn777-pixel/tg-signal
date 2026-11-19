# Iteration 14: retest of iteration 13 fixes - per-user dialect rules, activity 400,
# compare draw = pending, voice forces session path on parse_mode 'ai', quick_parse regression
import os
import sys
import time
import uuid
import asyncio
import pytest
import requests

sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv
load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
LOOP = asyncio.new_event_loop()
asyncio.set_event_loop(LOOP)


def run(coro):
    return LOOP.run_until_complete(coro)


from db import db  # noqa: E402

CREATED = []
SHARED = "yt:UCNye-wNBqNL5ZzHSJj3l8Bg"  # Al Jazeera English
CH = {"id": SHARED, "title": "TEST_AlJazeera", "url": "https://www.youtube.com/@aljazeeraenglish", "real": False}
INSERTED = {"signals": [], "trades": []}


def register():
    s = requests.Session()
    email = f"test_{uuid.uuid4().hex[:8]}@example.com"
    r = s.post(f"{BASE_URL}/api/auth/register", json={"email": email, "password": "testpass123", "name": "TEST_iter14"})
    assert r.status_code == 200, r.text
    CREATED.append(r.json()["user_id"])
    return s, r.json()["user_id"]


@pytest.fixture(scope="module")
def users():
    a, ua = register()
    b, ub = register()
    for s in (a, b):
        r = s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": [CH]})
        assert r.status_code == 200, r.text
    yield (a, ua), (b, ub)
    time.sleep(65)
    for col, ids in INSERTED.items():
        if ids:
            run(db[col].delete_many({"id": {"$in": ids}}))
    for u in CREATED:
        for col in ("signals", "trades", "virtual_accounts", "channel_sessions", "session_log", "user_sessions", "dialects"):
            run(db[col].delete_many({"user_id": u}))
        run(db.settings.delete_one({"_id": u}))
        run(db.users.delete_one({"user_id": u}))


# Per-user dialect rules
class TestDialectPerUser:
    def test_isolation(self, users):
        (a, ua), (b, ub) = users
        r = a.post(f"{BASE_URL}/api/youtube/dialect", json={"channel_id": SHARED, "phrase": "покупаю", "meaning": "вход вниз"})
        assert r.status_code == 200, r.text
        rid = r.json()["id"]
        assert r.json()["user_id"] == ua
        doc = run(db.dialects.find_one({"id": rid}, {"_id": 0}))
        assert doc["user_id"] == ua and doc["channel_id"] == SHARED
        # A sees rule, B doesn't
        ra = a.get(f"{BASE_URL}/api/youtube/dialect", params={"channel_id": SHARED}).json()["rules"]
        rb = b.get(f"{BASE_URL}/api/youtube/dialect", params={"channel_id": SHARED}).json()["rules"]
        assert rid in [x["id"] for x in ra]
        assert all(x.get("user_id") in (None, ub) for x in rb) and rid not in [x["id"] for x in rb]
        # parse: A gets put, B gets call
        da = a.post(f"{BASE_URL}/api/youtube/voice/parse", json={"channel_id": SHARED, "text": "покупаю"}).json()["detection"]
        db_ = b.post(f"{BASE_URL}/api/youtube/voice/parse", json={"channel_id": SHARED, "text": "покупаю"}).json()["detection"]
        assert da and da["direction"] == "put", da
        assert db_ and db_["direction"] == "call", db_
        # B cannot delete A's rule
        assert b.delete(f"{BASE_URL}/api/youtube/dialect/{rid}").status_code == 404
        assert run(db.dialects.find_one({"id": rid})) is not None
        da = a.post(f"{BASE_URL}/api/youtube/voice/parse", json={"channel_id": SHARED, "text": "покупаю"}).json()["detection"]
        assert da["direction"] == "put"
        # B adds same phrase with different meaning -> separate doc, A unaffected
        r = b.post(f"{BASE_URL}/api/youtube/dialect", json={"channel_id": SHARED, "phrase": "покупаю", "meaning": "вход вверх"})
        assert r.status_code == 200 and r.json()["id"] != rid
        assert run(db.dialects.find_one({"id": rid}, {"_id": 0}))["meaning"] == "вход вниз"
        # A deletes own -> A back to call
        assert a.delete(f"{BASE_URL}/api/youtube/dialect/{rid}").status_code == 200
        da = a.post(f"{BASE_URL}/api/youtube/voice/parse", json={"channel_id": SHARED, "text": "покупаю"}).json()["detection"]
        assert da["direction"] == "call"
        assert b.get(f"{BASE_URL}/api/youtube/dialect", params={"channel_id": SHARED}).json()["rules"]

    def test_foreign_channel_404(self, users):
        (a, _), _ = users
        assert a.get(f"{BASE_URL}/api/youtube/dialect", params={"channel_id": "yt:UCnotmine"}).status_code == 404
        assert a.post(f"{BASE_URL}/api/youtube/dialect", json={"channel_id": "yt:UCnotmine", "phrase": "abc", "meaning": "вверх"}).status_code == 404


# Activity bad id
class TestActivity:
    @pytest.mark.parametrize("cid", ["abc", "12x", ""])
    def test_bad_id_400(self, users, cid):
        (a, _), _ = users
        r = a.get(f"{BASE_URL}/api/channels/activity", params={"channel_id": cid})
        assert r.status_code == 400, (cid, r.status_code, r.text)

    def test_good_ids(self, users):
        (a, _), _ = users
        assert a.get(f"{BASE_URL}/api/channels/activity", params={"channel_id": SHARED}).status_code == 200
        assert a.get(f"{BASE_URL}/api/channels/activity", params={"channel_id": "-100123"}).status_code == 200


# Compare: draw counts as pending
class TestCompareDraw:
    def test_draw_pending(self, users):
        (a, ua), _ = users
        sid, sid2 = str(uuid.uuid4()), str(uuid.uuid4())
        nowiso = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
        for i, res in ((sid, "draw"), (sid2, "loss")):
            run(db.signals.insert_one({"id": i, "user_id": ua, "text": "TEST_draw", "channel": "TEST_AlJazeera", "channel_id": SHARED,
                                       "source": "youtube", "received_at": nowiso, "status": "done",
                                       "parsed": {"is_signal": True, "asset": "EURUSD", "direction": "call"},
                                       "trader_result": {"result": "win", "stage": 0, "text": "С первого раза"}}))
            tid = str(uuid.uuid4())
            run(db.trades.insert_one({"id": tid, "user_id": ua, "signal_id": i, "kind": "virtual", "strategy": "fixed",
                                      "status": "closed", "result": res, "profit": 0, "channel_id": SHARED, "opened_at": nowiso}))
            INSERTED["signals"].append(i)
            INSERTED["trades"].append(tid)
        c = a.get(f"{BASE_URL}/api/compare").json()
        ch = [x for x in c["channels"] if x["channel_id"] == SHARED][0]
        assert ch["reports"] == 2 and ch["pending"] == 1 and ch["mismatched"] == 1 and ch["matched"] == 0, ch
        rows = {r["bot"]: r for r in c["recent"]}
        assert rows["draw"]["match"] is None and rows["loss"]["match"] is False
        assert all(m["bot"] != "draw" for m in c["mismatches"])


# Voice forces session path on parse_mode ai
class TestVoiceAiMode:
    def test_voice_session_on_ai(self, users):
        _, (b, ub) = users
        r = b.put(f"{BASE_URL}/api/youtube/channels", json={"channels": [{**CH, "parse_mode": "ai"}]})
        assert r.status_code == 200, r.text
        # remove B's 'покупаю' rule influence irrelevant ("открываю покупку")
        r = b.post(f"{BASE_URL}/api/youtube/voice/parse", json={"channel_id": SHARED, "text": "работаем по евро доллар", "execute": True}, timeout=60)
        assert r.status_code == 200 and r.json()["signals"], r.text
        r = b.post(f"{BASE_URL}/api/youtube/voice/parse", json={"channel_id": SHARED, "text": "открываю покупку", "execute": True}, timeout=60)
        assert r.status_code == 200, r.text
        sigs = r.json()["signals"]
        assert sigs and sigs[-1]["status"] == "executing", sigs
        p = sigs[-1]["parsed"]
        assert p["asset"] == "EURUSD" and p["direction"] == "call", p
        sj = b.get(f"{BASE_URL}/api/sessions").json()
        assert sj and sj[0]["asset"] == "EURUSD" and sj[0]["active"]
        kinds = [e["kind"] for e in sj[0]["events"]]
        assert "pair" in kinds and "trade" in kinds
        ev = [e for e in sj[0]["events"] if e["kind"] == "trade"][0]
        assert ev["origin"] == "voice" and "trade_status" in ev


# Regression quick_parse
class TestQuickParse:
    def test_eurusd(self, users):
        (a, _), _ = users
        for _ in range(3):
            d = a.post(f"{BASE_URL}/api/signals/test", json={"text": "EUR/USD вверх 3 мин"}).json()
            p = d["parsed"]
            assert (p["asset"], p["direction"], p["expiry_seconds"]) == ("EURUSD", "call", 180), d
