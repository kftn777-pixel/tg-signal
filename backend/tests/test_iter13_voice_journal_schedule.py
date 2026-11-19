# Iteration 13: quick_parse, voice parser, dialect CRUD, voice execute, session journal,
# trader reports/compare, channel schedule/activity, PUT merge bug fix, YouTube cookies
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
import engine  # noqa: E402
from session_parser import parse_report  # noqa: E402

CREATED = []
YT = f"yt:TEST_{uuid.uuid4().hex[:10]}"
TG = -1009990000000 - int(uuid.uuid4().int % 100000)


def register():
    s = requests.Session()
    email = f"test_{uuid.uuid4().hex[:8]}@example.com"
    r = s.post(f"{BASE_URL}/api/auth/register", json={"email": email, "password": "testpass123", "name": "TEST_voice"})
    assert r.status_code == 200, r.text
    CREATED.append(r.json()["user_id"])
    return s, r.json()["user_id"]


@pytest.fixture(scope="module")
def user():
    s, uid = register()
    r = s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": [
        {"id": YT, "title": "TEST_yt", "url": "https://www.youtube.com/channel/UCxxxx", "real": False}]})
    assert r.status_code == 200, r.text
    yield s, uid
    time.sleep(70)  # let 60s virtual trades close
    for u in CREATED:
        for col in ("signals", "trades", "virtual_accounts", "channel_sessions", "session_log", "user_sessions"):
            run(db[col].delete_many({"user_id": u}))
        run(db.settings.delete_one({"_id": u}))
        run(db.users.delete_one({"user_id": u}))
    run(db.dialects.delete_many({"channel_id": YT}))
    run(db.channel_registry.delete_many({"channel_id": {"$in": [YT, TG]}}))


# quick_parse determinism
class TestQuickParse:
    def test_eurusd_up_3min_5x(self, user):
        s, _ = user
        for _ in range(5):
            r = s.post(f"{BASE_URL}/api/signals/test", json={"text": "EUR/USD вверх 3 мин"})
            assert r.status_code == 200, r.text
            d = r.json()
            assert d["status"] == "executing", d
            p = d["parsed"]
            assert (p["asset"], p["direction"], p["expiry_seconds"]) == ("EURUSD", "call", 180)

    def test_otc_put_m5_entry(self, user):
        s, _ = user
        r = s.post(f"{BASE_URL}/api/signals/test", json={"text": "EUR/USD OTC вниз M5 вход в 14:05"})
        d = r.json()
        assert d["status"] == "waiting", d
        p = d["parsed"]
        assert p["otc"] is True and p["direction"] == "put" and p["expiry_seconds"] == 300 and p["entry_time"] == "14:05"


# Voice parser
class TestVoiceParse:
    CASES = [
        ("работаем по евро доллар отс", {"kind": "pair", "asset": "EURUSD", "otc": True}),
        ("открываю покупку на одну минуту", {"kind": "open", "direction": "call", "expiry": 60}),
        ("перекрываемся вниз", {"kind": "open", "direction": "put", "overlap": True}),
        ("продаю фунт доллар две минуты", {"kind": "open", "asset": "GBPUSD", "direction": "put", "expiry": 120}),
    ]

    @pytest.mark.parametrize("text,exp", CASES)
    def test_cases(self, user, text, exp):
        s, _ = user
        r = s.post(f"{BASE_URL}/api/youtube/voice/parse", json={"channel_id": YT, "text": text})
        assert r.status_code == 200, r.text
        d = r.json()["detection"]
        assert d, r.json()
        for k, v in exp.items():
            assert d[k] == v, (text, d)

    def test_no_action(self, user):
        s, _ = user
        r = s.post(f"{BASE_URL}/api/youtube/voice/parse", json={"channel_id": YT, "text": "евро доллар думаю пойдет вверх"})
        assert r.json()["detection"] is None and isinstance(r.json()["tokens"], list)

    def test_404_foreign(self, user):
        s, _ = user
        r = s.post(f"{BASE_URL}/api/youtube/voice/parse", json={"channel_id": "yt:UCnotmine", "text": "вверх"})
        assert r.status_code == 404


# Dialect CRUD
class TestDialect:
    def test_crud_and_apply(self, user):
        s, _ = user
        for m in ["вверх", "вниз", "вход", "вход вверх", "вход вниз", "перекрытие", "пара", "стоп", "OTC", "EUR/USD", "1 мин", "30 сек"]:
            r = s.post(f"{BASE_URL}/api/youtube/dialect", json={"channel_id": YT, "phrase": f"testw {m}", "meaning": m})
            assert r.status_code == 200, (m, r.text)
        assert s.post(f"{BASE_URL}/api/youtube/dialect", json={"channel_id": YT, "phrase": "testbad", "meaning": "banana"}).status_code == 400
        r = s.post(f"{BASE_URL}/api/youtube/dialect", json={"channel_id": YT, "phrase": "шортим", "meaning": "вход вверх"})
        r = s.post(f"{BASE_URL}/api/youtube/dialect", json={"channel_id": YT, "phrase": "шортим", "meaning": "вход вниз"})
        rid = r.json()["id"]
        rules = s.get(f"{BASE_URL}/api/youtube/dialect", params={"channel_id": YT}).json()["rules"]
        sh = [x for x in rules if x["phrase"] == "шортим"]
        assert len(sh) == 1 and sh[0]["meaning"] == "вход вниз"
        d = s.post(f"{BASE_URL}/api/youtube/voice/parse", json={"channel_id": YT, "text": "шортим на одну минуту"}).json()["detection"]
        assert d and d["kind"] == "open" and d["direction"] == "put" and d["expiry"] == 60
        # delete a throwaway rule
        tmp = [x for x in rules if x["phrase"] == "testw вверх"][0]
        assert s.delete(f"{BASE_URL}/api/youtube/dialect/{tmp['id']}").status_code == 200
        rules2 = s.get(f"{BASE_URL}/api/youtube/dialect", params={"channel_id": YT}).json()["rules"]
        assert tmp["id"] not in [x["id"] for x in rules2]
        assert s.delete(f"{BASE_URL}/api/youtube/dialect/nonexistent").status_code == 404
        assert rid

    def test_foreign_user_cannot_delete(self, user):
        s, _ = user
        s2, _ = register()
        rules = s.get(f"{BASE_URL}/api/youtube/dialect", params={"channel_id": YT}).json()["rules"]
        assert s2.delete(f"{BASE_URL}/api/youtube/dialect/{rules[0]['id']}").status_code == 404


# Voice execute + session journal + trader report + compare
class TestVoiceExecuteJournal:
    def test_flow(self, user):
        s, uid = user
        r = s.post(f"{BASE_URL}/api/youtube/voice/parse", json={"channel_id": YT, "text": "работаем по евро доллар", "execute": True})
        assert r.status_code == 200 and r.json()["signals"], r.text
        r = s.post(f"{BASE_URL}/api/youtube/voice/parse", json={"channel_id": YT, "text": "работаем по фунт доллар", "execute": True})
        sigs = r.json()["signals"]
        assert sigs and "GBPUSD" in sigs[0]["note"], sigs
        r = s.post(f"{BASE_URL}/api/youtube/voice/parse", json={"channel_id": YT, "text": "шортим на одну минуту", "execute": True})
        sigs = r.json()["signals"]
        assert sigs[-1]["status"] == "executing", sigs
        p = sigs[-1]["parsed"]
        assert p["asset"] == "GBPUSD" and p["direction"] == "put"
        sj = s.get(f"{BASE_URL}/api/sessions").json()
        assert len(sj) >= 2
        cur, prev = sj[0], sj[1]
        assert cur["asset"] == "GBPUSD" and cur["active"] is True
        assert prev["asset"] == "EURUSD" and prev["end_reason"] == "новая пара" and prev["active"] is False
        kinds = [e["kind"] for e in cur["events"]]
        assert "pair" in kinds and "trade" in kinds
        assert set(cur["summary"]) >= {"trades", "wins", "losses", "overlaps", "series", "profit", "pocket_profit", "result"}
        assert cur["summary"]["trades"] == 1
        # trader report
        res = run(engine.process_signal(uid, "С первого раза", YT))
        assert res["status"] == "ignored" and "GBPUSD" in res["note"], res
        sg = run(db.signals.find_one({"id": sigs[-1]["id"]}, {"_id": 0}))
        assert sg["trader_result"]["result"] == "win" and sg["trader_result"]["stage"] == 0
        time.sleep(68)
        sj = s.get(f"{BASE_URL}/api/sessions").json()
        ev = [e for e in sj[0]["events"] if e["kind"] == "trade"][0]
        assert ev["result"] in ("win", "loss", "draw"), ev
        assert ev["trader_result"]["result"] == "win"
        c = s.get(f"{BASE_URL}/api/compare").json()
        ch = [x for x in c["channels"] if x["channel_id"] == YT][0]
        assert ch["reports"] == 1 and ch["matched"] + ch["mismatched"] == 1
        assert ch["match_rate"] in (0.0, 100.0)
        if ev["result"] != "win":
            assert c["mismatches"] and c["mismatches"][0]["channel_id"] == YT


class TestReportParser:
    @pytest.mark.parametrize("t,res,stage", [("С первого раза", "win", 0), ("С перекрытия", "win", 1),
                                             ("Со второго перекрытия", "win", 2), ("Минус", "loss", None),
                                             ("Зафиксировал убыток", "loss", None)])
    def test_reports(self, t, res, stage):
        r = parse_report(t)
        assert r and r["result"] == res and r["stage"] == stage

    def test_not_report(self):
        assert parse_report("Если сделка не зайдет, в 14:05 перекрытие покупка") is None


# Schedule + activity + PUT merge
class TestSchedule:
    def test_schedule_modes(self, user):
        s, _ = user
        base = {"id": YT, "title": "TEST_yt", "url": "https://www.youtube.com/channel/UCxxxx", "real": False}
        r = s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": [{**base, "schedule": "custom", "hours": []}]})
        assert r.status_code == 200
        a = s.get(f"{BASE_URL}/api/channels/activity", params={"channel_id": YT}).json()
        assert len(a["hist"]) == 24 and {"active_hours", "schedule", "hours", "session_live"} <= set(a)
        assert a["trading_now"] is False and a["reason"] == "вне выбранных часов торговли канала"
        s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": [{**base, "schedule": "always"}]})
        a = s.get(f"{BASE_URL}/api/channels/activity", params={"channel_id": YT}).json()
        assert a["trading_now"] is True and a["schedule"] == "always"
        s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": [{**base, "schedule": "auto"}]})
        a = s.get(f"{BASE_URL}/api/channels/activity", params={"channel_id": YT}).json()
        assert a["schedule"] == "auto" and isinstance(a["trading_now"], bool)
        assert s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": [{**base, "schedule": "bad"}]}).status_code == 422
        assert s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": [{**base, "schedule": "custom", "hours": [24]}]}).status_code == 422
        assert s.put(f"{BASE_URL}/api/telegram/channels", json={"channels": [{"id": TG, "schedule": "bad"}]}).status_code == 422

    def test_activity_bad_channel_id(self, user):
        s, _ = user
        r = s.get(f"{BASE_URL}/api/channels/activity", params={"channel_id": "abc"})
        assert r.status_code < 500, r.status_code

    def test_put_preserves_fields(self, user):
        s, uid = user
        base = {"id": YT, "title": "TEST_yt", "url": "https://www.youtube.com/channel/UCxxxx", "real": False}
        s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": [{**base, "voice": True, "schedule": "custom", "hours": [3]}]})
        run(db.settings.update_one({"_id": uid, "yt_channels.id": YT}, {"$set": {"yt_channels.$.auto_disabled_at": "2026-01-01T00:00:00+00:00"}}))
        s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": [{**base, "mult": 2}]})
        ch = [c for c in run(db.settings.find_one({"_id": uid}))["yt_channels"] if c["id"] == YT][0]
        assert ch["auto_disabled_at"] == "2026-01-01T00:00:00+00:00" and ch["voice"] is True and ch["schedule"] == "custom" and ch["hours"] == [3] and ch["mult"] == 2
        s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": [{**base, "schedule": "always", "voice": False}]})
        # telegram
        r = s.put(f"{BASE_URL}/api/telegram/channels", json={"channels": [{"id": TG, "title": "TEST_tg", "schedule": "custom", "hours": [5]}]})
        assert r.status_code == 200, r.text
        run(db.settings.update_one({"_id": uid, "tg_channels.id": TG}, {"$set": {"tg_channels.$.auto_disabled_at": "X"}}))
        s.put(f"{BASE_URL}/api/telegram/channels", json={"channels": [{"id": TG, "title": "TEST_tg", "mult": 1.5}]})
        ch = [c for c in run(db.settings.find_one({"_id": uid}))["tg_channels"] if c["id"] == TG][0]
        assert ch["auto_disabled_at"] == "X" and ch["schedule"] == "custom" and ch["hours"] == [5] and ch["mult"] == 1.5


# Cookies
class TestCookies:
    def test_cookies(self, user):
        s, _ = user
        assert s.put(f"{BASE_URL}/api/youtube/cookies", json={"cookies": "this is junk text not cookies at all"}).status_code == 400
        good = "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t1999999999\tSID\tTESTVALUE123\n"
        r = s.put(f"{BASE_URL}/api/youtube/cookies", json={"cookies": good})
        assert r.status_code == 200 and r.json()["ok"], r.text
        st = s.get(f"{BASE_URL}/api/settings")
        assert st.json().get("has_yt_cookies") is True
        assert "TESTVALUE123" not in st.text
        assert s.delete(f"{BASE_URL}/api/youtube/cookies").status_code == 200
        assert s.get(f"{BASE_URL}/api/settings").json().get("has_yt_cookies") is False

    def test_voice_check_graceful(self, user):
        s, _ = user
        pytest.skip("/api/youtube/voice/check was removed (voice moved to browser tab ingest) - stale test")
        r = s.post(f"{BASE_URL}/api/youtube/voice/check", json={"channel_id": YT}, timeout=90)
        assert r.status_code == 200, r.text
        assert r.json()["ok"] is False and r.json()["error"]
