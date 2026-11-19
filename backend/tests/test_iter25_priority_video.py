# Iteration 25 API tests: settings priority/manual_stop_losses, per-channel priority + YT video flag,
# manual-priority signal handling, interim voice ingest, /youtube/video/frame (Gemini), voice/video dedupe
import base64
import io
import os
import sys
import time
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


from db import db  # noqa: E402

YT = f"yt:TEST_{uuid.uuid4().hex[:10]}"
TG = -1009990000000 - int(uuid.uuid4().int % 100000)
UID = {}


@pytest.fixture(scope="module")
def s():
    x = requests.Session()
    email = f"test_iter25_{uuid.uuid4().hex[:8]}@example.com"
    r = x.post(f"{BASE_URL}/api/auth/register", json={"email": email, "password": "testpass123", "name": "TEST_iter25"})
    assert r.status_code == 200, r.text
    UID["u"] = r.json()["user_id"]
    yield x
    time.sleep(65)
    u = UID["u"]
    for col in ("signals", "trades", "virtual_accounts", "channel_sessions", "session_log", "user_sessions"):
        run(db[col].delete_many({"user_id": u}))
    run(db.settings.delete_one({"_id": u}))
    run(db.users.delete_one({"user_id": u}))
    run(db.dialects.delete_many({"channel_id": YT, "user_id": u}))
    run(db.channel_registry.delete_many({"channel_id": {"$in": [YT, TG]}}))


# Settings priority
class TestSettings:
    def test_defaults(self, s):
        d = s.get(f"{BASE_URL}/api/settings").json()
        assert d["priority"] == "signal"
        assert d["manual_stop_losses"] == 2

    def test_validation(self, s):
        assert s.put(f"{BASE_URL}/api/settings", json={"priority": "foo"}).status_code == 422
        assert s.put(f"{BASE_URL}/api/settings", json={"manual_stop_losses": 21}).status_code == 422
        assert s.put(f"{BASE_URL}/api/settings", json={"manual_stop_losses": -1}).status_code == 422

    def test_put_persist(self, s):
        r = s.put(f"{BASE_URL}/api/settings", json={"priority": "manual", "manual_stop_losses": 5})
        assert r.status_code == 200 and r.json()["priority"] == "manual"
        d = s.get(f"{BASE_URL}/api/settings").json()
        assert d["priority"] == "manual" and d["manual_stop_losses"] == 5
        s.put(f"{BASE_URL}/api/settings", json={"priority": "signal", "manual_stop_losses": 2})


# Per-channel priority / video flag
class TestChannels:
    def test_tg_priority(self, s):
        r = s.put(f"{BASE_URL}/api/telegram/channels", json={"channels": [{"id": TG, "title": "TEST_tg", "real": False, "priority": "manual"}]})
        assert r.status_code == 200, r.text
        run(db.settings.update_one({"_id": UID["u"], "tg_channels.id": TG}, {"$set": {"tg_channels.$.auto_disabled_at": "X"}}))
        r = s.put(f"{BASE_URL}/api/telegram/channels", json={"channels": [{"id": TG, "title": "TEST_tg", "real": False, "priority": "signal"}]})
        c = r.json()["channels"][0]
        assert c["priority"] == "signal" and c.get("auto_disabled_at") == "X"
        bad = s.put(f"{BASE_URL}/api/telegram/channels", json={"channels": [{"id": TG, "priority": "x"}]})
        assert bad.status_code == 422

    def test_yt_video_priority(self, s):
        r = s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": [
            {"id": YT, "title": "TEST_yt", "url": "https://www.youtube.com/channel/UCxxxx", "real": False, "voice": True,
             "video": True, "priority": "manual"}]})
        assert r.status_code == 200, r.text
        run(db.settings.update_one({"_id": UID["u"], "yt_channels.id": YT}, {"$set": {"yt_channels.$.auto_disabled_at": "Y"}}))
        r = s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": [
            {"id": YT, "title": "TEST_yt", "url": "https://www.youtube.com/channel/UCxxxx", "real": False, "voice": True,
             "video": True, "priority": ""}]})
        c = r.json()["channels"][0]
        assert c["video"] is True and c["priority"] == "" and c.get("auto_disabled_at") == "Y"
        got = next(x for x in s.get(f"{BASE_URL}/api/youtube/channels").json() if x["id"] == YT)
        assert got["video"] is True
        assert s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": [
            {"id": YT, "url": "u", "priority": "bad"}]}).status_code == 422


# Manual priority behaviour
class TestManual:
    TEXT = "EUR/USD вверх 5 мин вход в 14:05"

    def test_signal_priority(self, s):
        s.put(f"{BASE_URL}/api/settings", json={"priority": "signal", "default_expiry": 60})
        r = s.post(f"{BASE_URL}/api/signals/test", json={"text": self.TEXT}, timeout=60).json()
        print("SIGNAL", r["status"], r.get("parsed"))
        assert r["parsed"]["expiry_seconds"] == 300
        assert r["parsed"]["entry_time"] == "14:05"
        assert r["status"] == "waiting"

    def test_manual_priority(self, s):
        s.put(f"{BASE_URL}/api/settings", json={"priority": "manual", "default_expiry": 60})
        r = s.post(f"{BASE_URL}/api/signals/test", json={"text": self.TEXT}, timeout=60).json()
        print("MANUAL", r["status"], r.get("parsed"))
        assert r["status"] == "executing"
        assert r["parsed"]["expiry_seconds"] == 60 and r["parsed"]["entry_time"] is None
        s.put(f"{BASE_URL}/api/settings", json={"priority": "signal"})

    def test_channel_override(self, s):
        import engine
        s.put(f"{BASE_URL}/api/settings", json={"priority": "signal", "default_expiry": 60})
        s.put(f"{BASE_URL}/api/telegram/channels", json={"channels": [{"id": TG, "title": "TEST_tg", "real": False, "priority": "manual"}]})
        r = run(engine.process_signal(UID["u"], self.TEXT, TG))
        assert r["status"] == "executing" and r["parsed"]["expiry_seconds"] == 60, r
        run(asyncio.sleep(1))


# Interim voice ingest
class TestInterim:
    def test_interim_fires_final_no_double(self, s):
        r = s.post(f"{BASE_URL}/api/youtube/voice/ingest", json={"channel_id": YT, "text": "открываю покупку", "interim": True})
        if r.status_code in (400, 404):
            pytest.skip("test channel voice is off / missing")
        assert r.status_code == 200, r.text
        d1 = r.json()["detections"]
        assert d1 >= 1
        r = s.post(f"{BASE_URL}/api/youtube/voice/ingest", json={"channel_id": YT, "text": "открываю покупку"})
        assert r.json()["detections"] == d1


def frame(rows):
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (640, 80 + 50 * len(rows)), (24, 28, 40))
    dr = ImageDraw.Draw(img)
    f = ImageFont.load_default(size=22)
    dr.text((20, 20), "Trades  Opened", fill=(220, 220, 220), font=f)
    for i, r in enumerate(rows):
        col = (40, 200, 90) if "HIGHER" in r else (230, 60, 60)
        dr.text((20, 70 + 50 * i), r, fill=col, font=f)
        dr.line((20, 100 + 50 * i, 620, 100 + 50 * i), fill=(90, 90, 90), width=1)
    b = io.BytesIO()
    img.save(b, "JPEG", quality=85)
    return base64.b64encode(b.getvalue()).decode()


# Video frame endpoint
class TestVideo:
    def test_unknown_404(self, s):
        r = s.post(f"{BASE_URL}/api/youtube/video/frame", json={"channel_id": "yt:nope", "image": "x" * 200})
        assert r.status_code == 404

    def test_video_off_400(self, s):
        s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": [
            {"id": YT, "title": "TEST_yt", "url": "https://www.youtube.com/channel/UCxxxx", "real": False, "voice": True, "video": False}]})
        r = s.post(f"{BASE_URL}/api/youtube/video/frame", json={"channel_id": YT, "image": frame(["EUR/USD OTC  HIGHER  $25  00:00:27"])})
        assert r.status_code == 400

    def test_frames(self, s):
        s.put(f"{BASE_URL}/api/settings", json={"priority": "signal"})
        s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": [
            {"id": YT, "title": "TEST_yt", "url": "https://www.youtube.com/channel/UCxxxx", "real": False, "voice": False, "video": True}]})
        r1 = s.post(f"{BASE_URL}/api/youtube/video/frame", json={"channel_id": YT, "image": frame(["EUR/USD OTC  HIGHER  $25  00:00:27"])}, timeout=60)
        assert r1.status_code == 200, r1.text
        d1 = r1.json()
        print("F1", d1)
        assert d1["new"] == [] and d1["frames"] == 1
        assert d1["trades"] and d1["trades"][0]["asset"] == "EURUSD" and d1["trades"][0]["direction"] == "call"
        t0 = time.time()
        r2 = s.post(f"{BASE_URL}/api/youtube/video/frame", json={"channel_id": YT, "image": frame([
            "EUR/USD OTC  HIGHER  $25  00:00:22", "GBP/USD OTC  LOWER  $10  00:00:55"])}, timeout=60)
        d2 = r2.json()
        print("F2", d2)
        assert d2["frames"] == 2
        assert len(d2["new"]) == 1 and d2["new"][0]["asset"] == "GBPUSD" and d2["new"][0]["direction"] == "put"
        time.sleep(4)
        sigs = s.get(f"{BASE_URL}/api/signals", params={"limit": 20}).json()
        vids = [x for x in sigs if x.get("origin") == "video" and x["channel_id"] == YT]
        print("VIDEO SIGS", [(x["text"], x["status"], x.get("note")) for x in vids])
        trades = [x for x in vids if (x.get("parsed") or {}).get("is_signal")]
        assert trades and trades[0]["parsed"]["direction"] == "put" and trades[0]["parsed"]["asset"] == "GBPUSD"
        assert trades[0]["status"] in ("executing", "done")
        print("latency", time.time() - t0)


# Cross-origin dedupe voice <-> video
class TestDedupe:
    def test_voice_then_video_same_direction(self, s):
        import engine
        s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": [
            {"id": YT, "title": "TEST_yt", "url": "https://www.youtube.com/channel/UCxxxx", "real": False, "voice": True, "video": True}]})
        det = {"kind": "open", "asset": None, "otc": False, "direction": "call", "overlap": False, "expiry": None}
        ts = time.time()
        engine._LAST_OPEN.pop((UID["u"], YT, "call"), None)
        a = run(engine.process_voice(UID["u"], YT, det, ts, "voice", origin="voice"))
        b = run(engine.process_voice(UID["u"], YT, det, ts + 2, "video", origin="video"))
        assert a and b == []
        run(asyncio.sleep(1))
