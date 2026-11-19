# Iteration 12: session-style channel signals (GOODTRADE), parse_mode, analyze, YouTube merge_with
import os
import sys
import time
import uuid
import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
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
from session_parser import parse_session  # noqa: E402
import engine  # noqa: E402

CREATED_USERS = []
MSK = ZoneInfo("Europe/Moscow")


def register():
    s = requests.Session()
    email = f"test_{uuid.uuid4().hex[:8]}@example.com"
    r = s.post(f"{BASE_URL}/api/auth/register", json={"email": email, "password": "testpass123", "name": "TEST_sess"})
    assert r.status_code == 200, r.text
    CREATED_USERS.append(r.json()["user_id"])
    return s, r.json()


def send(s, text):
    r = s.post(f"{BASE_URL}/api/signals/test", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def note_of(s, sid):
    for x in s.get(f"{BASE_URL}/api/signals?limit=200").json():
        if x["id"] == sid:
            return x
    return None


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    time.sleep(70)  # let 60s trades finish before deleting
    for uid in CREATED_USERS:
        for c in ("signals", "trades", "virtual_accounts", "channel_sessions"):
            run(db[c].delete_many({"user_id": uid}))
        run(db.settings.delete_one({"_id": uid}))
        run(db.users.delete_one({"user_id": uid}))


# Parser unit tests
class TestParser:
    def test_pair(self):
        assert parse_session("CAD/CHF OTC") == {"type": "pair", "asset": "CADCHF", "otc": True}

    def test_open_with_plans(self):
        r = parse_session("В 10:47 открыли покупку, если сделка зайдёт, в 10:48 купим ещё раз, если сделка не зайдёт, в 10:48 перекрытие покупка")
        assert r["type"] == "open" and r["direction"] == "call" and r["time"] == "10:47" and r["overlap"] is False
        assert r["plan_win"] == {"time": "10:48", "direction": "call"}
        assert r["plan_loss"] == {"time": "10:48", "direction": "call", "overlap": True}

    def test_implied_open(self):
        r = parse_session("Если сделка заходит, в 10:55 продам ещё раз, если сделка не заходит, в 10:55 перекрытие покупка")
        assert r["type"] == "open" and r["direction"] == "put" and r.get("implied")
        assert r["plan_loss"]["direction"] == "call"

    def test_overlap_with_stop(self):
        r = parse_session("В 10:36 открыли перекрытие продажи, если сделка не зайдёт, рекомендую зафиксировать убыток")
        assert r["type"] == "open" and r["direction"] == "put" and r["overlap"] is True
        assert r["plan_loss"] == {"stop": True}

    def test_stop_and_none(self):
        assert parse_session("Зафиксировал убыток") == {"type": "stop"}
        assert parse_session("С первого раза") is None


# API session flow (manual channel)
class TestSessionFlow:
    def test_open_without_pair(self):
        s, _ = register()
        r = send(s, "В 10:47 открыли покупку")
        assert r["status"] == "ignored"
        assert "пара ещё не объявлена" in note_of(s, r["id"])["note"]

    def test_plan_flow(self):
        s, _ = register()
        r = send(s, "BTC/USD")
        assert r["status"] == "ignored" and "Сессия: пара BTCUSD" in r["note"]
        now = datetime.now(MSK)
        if now.second > 50:
            time.sleep(62 - now.second)
            now = datetime.now(MSK)
        t1 = now.strftime("%H:%M")
        t2 = (now + timedelta(minutes=1)).strftime("%H:%M")
        r = send(s, f"В {t1} открыли покупку, если сделка зайдёт, в {t2} купим ещё раз, если сделка не зайдёт, в {t2} перекрытие продажа")
        assert r["status"] == "executing", r
        assert r["parsed"]["asset"] == "BTCUSD" and r["parsed"]["direction"] == "call" and r["parsed"]["expiry_seconds"] == 60
        first_id = r["id"]
        plan = None
        for _ in range(80):
            time.sleep(1)
            plan = next((x for x in s.get(f"{BASE_URL}/api/signals?limit=50").json() if x["text"].startswith(f"[план {t2}]")), None)
            if plan:
                break
        assert plan, "auto plan signal not created"
        print("PLAN:", plan["text"], plan["status"], plan["note"], plan["parsed"])
        assert plan["status"] in ("executing", "done")
        assert "Авто по плану канала" in plan["note"] or plan["status"] == "done"
        d = plan["parsed"]["direction"]
        if d == "put":
            assert plan["parsed"]["overlap"]["prev_signal_id"] == first_id and plan["parsed"]["overlap"]["depth"] == 1
        else:
            assert "overlap" not in plan["parsed"]
        word = "покупку" if d == "call" else "продажу"
        r = send(s, f"В {t2} открыли {word}")
        assert r["status"] == "ignored"
        assert "уже исполнено по плану" in note_of(s, r["id"])["note"]
        r = send(s, "Зафиксировал убыток")
        assert r["status"] == "ignored" and "серия сброшена" in r["note"]
        sess = run(db.channel_sessions.find_one({"user_id": CREATED_USERS[-1]}))
        assert sess["step"] == 0

    def test_overlap_chain_limit_and_reset(self):
        s, _ = register()
        assert s.put(f"{BASE_URL}/api/settings", json={"max_overlaps": 1}).status_code == 200
        send(s, "EUR/USD")
        r1 = send(s, "В 03:01 открыли покупку")
        assert r1["status"] == "executing" and r1["parsed"]["asset"] == "EURUSD"
        r2 = send(s, "В 03:02 открыли перекрытие продажи")
        assert r2["status"] == "executing" and r2["parsed"]["overlap"]["depth"] == 1
        assert r2["parsed"]["overlap"]["prev_signal_id"] == r1["id"]
        r3 = send(s, "В 03:03 открыли перекрытие покупки")
        assert r3["status"] == "skipped" and "Лимит перекрытий" in r3["note"]
        send(s, "Зафиксировал убыток")
        r4 = send(s, "В 03:04 открыли перекрытие покупки")
        assert r4["status"] == "executing" and r4["parsed"]["overlap"]["depth"] == 1


# parse_mode persistence, analyze, regression
class TestModesAndMisc:
    def test_parse_mode_persist_and_invalid(self):
        s, _ = register()
        ch = {"id": -100777, "title": "TEST_ch", "parse_mode": "session"}
        r = s.put(f"{BASE_URL}/api/telegram/channels", json={"channels": [ch]})
        assert r.status_code == 200 and r.json()["channels"][0]["parse_mode"] == "session"
        st = s.get(f"{BASE_URL}/api/status").json()
        assert st["telegram"]["channels"][0]["parse_mode"] == "session"
        r = s.put(f"{BASE_URL}/api/telegram/channels", json={"channels": [{**ch, "parse_mode": "bogus"}]})
        assert r.status_code == 422
        s.put(f"{BASE_URL}/api/telegram/channels", json={"channels": []})

    def test_analyze_and_history_without_tg(self):
        s, _ = register()
        for path in ("analyze", "history"):
            r = s.get(f"{BASE_URL}/api/telegram/{path}?chat_id=-1003659359280")
            assert r.status_code == 400 and "Telegram не подключен" in r.json()["detail"]

    def test_ai_regression(self):
        s, _ = register()
        r = send(s, "EUR/USD вверх 3 мин")
        assert r["status"] == "executing", r
        assert r["parsed"]["expiry_seconds"] == 180 and r["parsed"]["direction"] == "call"

    def test_session_mode_unrecognized_in_process(self):
        s, u = register()
        uid = u["user_id"]
        s.put(f"{BASE_URL}/api/telegram/channels", json={"channels": [{"id": -100888, "title": "TEST_s", "parse_mode": "session"}]})
        r = run(engine.process_signal(uid, "Привет всем, хорошего дня", -100888))
        assert r["status"] == "ignored"
        doc = run(db.signals.find_one({"id": r["id"]}))
        assert "Сессионный режим" in doc["note"]

    def test_youtube_merge(self):
        s, u = register()
        uid = u["user_id"]
        r = s.post(f"{BASE_URL}/api/youtube/channels/add", json={"link": "https://www.youtube.com/channel/UC2UCTPGIigZZSuH8jWHYVQQ"})
        if r.status_code != 200:
            pytest.skip(f"yt add failed: {r.text}")
        chans = r.json()["channels"]
        chans[0]["merge_with"] = -100999
        r = s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": chans})
        assert r.status_code == 200 and r.json()["channels"][0]["merge_with"] == -100999
        lst = s.get(f"{BASE_URL}/api/youtube/channels").json()
        assert lst[0]["merge_with"] == -100999
        yid = lst[0]["id"]
        # pair via YouTube must land in the merged (Telegram) session key
        run(engine.process_signal(uid, "GBP/JPY OTC", yid))
        sess = run(db.channel_sessions.find_one({"user_id": uid}))
        assert sess["channel_key"] == "-100999" and sess["asset"] == "GBPJPY" and sess["otc"] is True
        s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": []})
