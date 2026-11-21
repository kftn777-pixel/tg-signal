# Iteration 30: loss-streak block/unlock (engine.check_streak, /bot/unlock, /status), settings, optimizer block_h, AI assistant
import os
import sys
import uuid
import asyncio
import pytest
import requests

sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv  # noqa: E402
load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")

LOOP = asyncio.new_event_loop()
asyncio.set_event_loop(LOOP)


def run(c):
    return LOOP.run_until_complete(c)


from db import db, get_settings, update_settings, iso, now  # noqa: E402
import engine  # noqa: E402

FAKE_TRADE_IDS = []


def login(email, pw):
    x = requests.Session()
    r = x.post(f"{BASE_URL}/api/auth/login", json={"email": email, "password": pw})
    if r.status_code != 200:
        pytest.skip(f"login failed {email}")
    x.uid = x.get(f"{BASE_URL}/api/auth/me").json()["user_id"]
    return x


@pytest.fixture(scope="module")
def vs():
    """voicetest user (auto_trade off) — used for block simulation so admin real trading is untouched."""
    x = login("voicetest1@example.com", "Voice12345")
    orig = run(db.settings.find_one({"_id": x.uid}, {"_id": 0, "loss_block": 1, "streak_since": 1, "max_loss_streak": 1, "loss_block_hours": 1}))
    yield x
    if FAKE_TRADE_IDS:
        run(db.trades.delete_many({"id": {"$in": FAKE_TRADE_IDS}}))
    restore = {k: (orig or {}).get(k) for k in ("max_loss_streak", "loss_block_hours")}
    run(update_settings(x.uid, {**{k: v for k, v in restore.items() if v is not None}, "loss_block": None}))
    if not (orig or {}).get("max_loss_streak"):
        run(db.settings.update_one({"_id": x.uid}, {"$unset": {"max_loss_streak": "", "loss_block_hours": ""}}))


@pytest.fixture(scope="module")
def adm():
    return login("kftn777@gmail.com", "Stk5zSjnoljyOG")


# ---- status ----
class TestStatus:
    def test_status_admin_fields(self, adm):
        r = adm.get(f"{BASE_URL}/api/status")
        assert r.status_code == 200
        d = r.json()
        assert "loss_block" in d and d["loss_block"] is None
        assert isinstance(d["trade_channels"], list) and len(d["trade_channels"]) > 0
        assert all(isinstance(c["id"], str) and "title" in c for c in d["trade_channels"])


# ---- settings ----
class TestSettings:
    def test_put_settings_streak_fields(self, vs):
        r = vs.put(f"{BASE_URL}/api/settings", json={"max_loss_streak": 2, "loss_block_hours": 3})
        assert r.status_code == 200, r.text
        g = vs.get(f"{BASE_URL}/api/settings").json()
        assert g["max_loss_streak"] == 2 and float(g["loss_block_hours"]) == 3

    def test_put_settings_invalid_hours(self, vs):
        r = vs.put(f"{BASE_URL}/api/settings", json={"loss_block_hours": 0})
        assert r.status_code == 422
        r = vs.put(f"{BASE_URL}/api/settings", json={"max_loss_streak": 99})
        assert r.status_code == 422


# ---- engine.check_streak + unlock ----
class TestStreakBlock:
    def _fake_losses(self, uid, ch_id, n):
        for i in range(n):
            tid = f"TEST_{uuid.uuid4()}"
            FAKE_TRADE_IDS.append(tid)
            run(db.trades.insert_one({"id": tid, "user_id": uid, "kind": "pocket", "channel_id": ch_id, "status": "closed",
                                      "result": "loss", "profit": -1, "opened_at": iso(now()), "asset": "TEST", "strategy": "fixed"}))

    def test_check_streak_creates_block(self, vs, monkeypatch):
        sent = []

        async def fake_tg(uid, txt):
            sent.append(txt)
        monkeypatch.setattr(engine, "send_tg", fake_tg)
        s = run(get_settings(vs.uid))
        ch = (s["tg_channels"] + s.get("yt_channels", []))[0]
        s = {**s, "max_loss_streak": 2, "loss_block_hours": 3}
        self._fake_losses(vs.uid, ch["id"], 1)
        run(engine.check_streak(vs.uid, ch, s))
        assert engine.block_active(run(get_settings(vs.uid))) is None, "block after only 1 loss"
        self._fake_losses(vs.uid, ch["id"], 1)
        run(engine.check_streak(vs.uid, ch, s))
        b = engine.block_active(run(get_settings(vs.uid)))
        assert b and b["n"] == 2 and b["hours"] == 3 and b["channel_id"] == str(ch["id"]) and b["unlocked"] == []
        from datetime import datetime
        dt = (datetime.fromisoformat(b["until"]) - datetime.fromisoformat(b["at"])).total_seconds()
        assert abs(dt - 3 * 3600) < 5
        assert sent, "telegram notify not attempted"
        st = vs.get(f"{BASE_URL}/api/status").json()
        assert st["loss_block"] and st["loss_block"]["channel_id"] == str(ch["id"])

    def test_unlock_single_channel(self, vs):
        st = vs.get(f"{BASE_URL}/api/status").json()
        cid = st["trade_channels"][0]["id"]
        r = vs.post(f"{BASE_URL}/api/bot/unlock", json={"channel_id": cid})
        assert r.status_code == 200
        b = r.json()["loss_block"]
        assert b and cid in b["unlocked"]
        assert cid in vs.get(f"{BASE_URL}/api/status").json()["loss_block"]["unlocked"]

    def test_streak_restarts_after_block(self, vs, monkeypatch):
        """After block/unlock the old losses must not retrigger a block."""
        async def fake_tg(uid, txt):
            pass
        monkeypatch.setattr(engine, "send_tg", fake_tg)
        r = vs.post(f"{BASE_URL}/api/bot/unlock", json={})
        assert r.status_code == 200 and r.json()["loss_block"] is None
        s = run(get_settings(vs.uid))
        ch = (s["tg_channels"] + s.get("yt_channels", []))[0]
        run(engine.check_streak(vs.uid, ch, {**s, "max_loss_streak": 2, "loss_block_hours": 3}))
        assert engine.block_active(run(get_settings(vs.uid))) is None
        assert vs.get(f"{BASE_URL}/api/status").json()["loss_block"] is None


# ---- optimizer ----
class TestOptimizer:
    def test_optimizer_block_h(self, adm):
        r = adm.get(f"{BASE_URL}/api/optimizer", timeout=120)
        assert r.status_code == 200, r.text
        d = r.json()
        items = d if isinstance(d, list) else d.get("channels") or d.get("items") or []
        recs = [x for x in items if x.get("recommendation")]
        assert recs, "no recommendations"
        for x in recs:
            assert "block_h" in x["recommendation"]["params"]
            pr = x["recommendation"].get("preset") or x.get("preset_rec") or {}
            if pr:
                assert "loss_block_hours" in pr


# ---- assistant ----
class TestAssistant:
    sid = f"TEST_{uuid.uuid4().hex[:8]}"

    def test_chat_multi_turn_history_feedback(self, vs):
        r = vs.post(f"{BASE_URL}/api/assistant/chat", json={"session_id": self.sid, "message": "Меня зовут Тестер42. Что делает кнопка Автоторговля?", "page": "/"}, timeout=90)
        assert r.status_code == 200, r.text
        m = r.json()
        assert isinstance(m["id"], str) and len(m["a"]) > 10 and "user_id" not in m
        r2 = vs.post(f"{BASE_URL}/api/assistant/chat", json={"session_id": self.sid, "message": "Как меня зовут? Ответь одним словом."}, timeout=90)
        assert r2.status_code == 200
        assert "Тестер42" in r2.json()["a"], r2.json()["a"]
        h = vs.get(f"{BASE_URL}/api/assistant/history", params={"session_id": self.sid}).json()
        assert [x["id"] for x in h] == [m["id"], r2.json()["id"]]
        f = vs.post(f"{BASE_URL}/api/assistant/feedback", json={"id": m["id"], "good": True})
        assert f.status_code == 200
        h = vs.get(f"{BASE_URL}/api/assistant/history", params={"session_id": self.sid}).json()
        assert h[0]["good"] is True

    def test_chat_validation_and_auth(self, vs):
        assert vs.post(f"{BASE_URL}/api/assistant/chat", json={"session_id": "", "message": "x"}).status_code == 422
        assert requests.post(f"{BASE_URL}/api/assistant/chat", json={"session_id": "a", "message": "x"}).status_code == 401

    def test_insights(self, vs):
        r = vs.get(f"{BASE_URL}/api/assistant/insights", timeout=120)
        assert r.status_code == 200, r.text
        assert len(r.json()["text"]) > 50

    @classmethod
    def teardown_class(cls):
        run(db.assistant_msgs.delete_many({"session_id": cls.sid}))
