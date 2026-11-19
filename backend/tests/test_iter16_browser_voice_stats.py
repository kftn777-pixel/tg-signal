# Iter16: browser voice ingest, YT voice_state, /stats/overview + /stats/detail, ratings my_accuracy, mismatch report
import os, sys, asyncio, time
import pytest, requests

sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")
load_dotenv("/app/frontend/.env")
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
YT = "yt:UCfiwzLy-8yKzIbsmZTzxDgw"
EMAIL, PWD = "voicetest1@example.com", "Voice12345"
CREATED_SIG_IDS = []


@pytest.fixture(scope="module")
def s():
    x = requests.Session()
    r = x.post(f"{BASE_URL}/api/auth/login", json={"email": EMAIL, "password": PWD})
    if r.status_code != 200:
        pytest.skip("login failed")
    return x


@pytest.fixture(scope="module")
def orig(s):
    chans = s.get(f"{BASE_URL}/api/youtube/channels").json()
    keys = ["id", "title", "url", "real", "mult", "chat_all", "preset", "preset_enabled", "merge_with", "voice", "learn", "parse_mode", "schedule", "hours"]
    clean = [{k: c[k] for k in keys if k in c} for c in chans]
    yield clean
    s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": clean})
    # cleanup: only the signals/trades this run created (by id)
    if CREATED_SIG_IDS:
        from motor.motor_asyncio import AsyncIOMotorClient
        uid = s.get(f"{BASE_URL}/api/auth/me").json()["user_id"]

        async def go():
            d = AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
            await d.trades.delete_many({"user_id": uid, "signal_id": {"$in": CREATED_SIG_IDS}})
            await d.signals.delete_many({"user_id": uid, "id": {"$in": CREATED_SIG_IDS}})
        loop = asyncio.new_event_loop()
        loop.run_until_complete(go())
        loop.close()


def set_voice(s, orig, on: bool):
    chans = [{**c, "voice": on, "real": False} if c["id"] == YT else c for c in orig]
    r = s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": chans})
    assert r.status_code == 200, r.text


# --- voice ingest
class TestIngest:
    def test_ingest_voice_off_400(self, s, orig):
        set_voice(s, orig, False)
        r = s.post(f"{BASE_URL}/api/youtube/voice/ingest", json={"channel_id": YT, "text": "открываю покупку"})
        assert r.status_code == 400
        assert "голос" in r.json()["detail"]

    def test_ingest_not_mine_404(self, s):
        r = s.post(f"{BASE_URL}/api/youtube/voice/ingest", json={"channel_id": "yt:UCnotmine0000000000000", "text": "x"})
        assert r.status_code == 404

    def test_ingest_empty_text_422(self, s):
        r = s.post(f"{BASE_URL}/api/youtube/voice/ingest", json={"channel_id": YT, "text": ""})
        assert r.status_code == 422

    def test_ingest_unauth_401(self):
        r = requests.post(f"{BASE_URL}/api/youtube/voice/ingest", json={"channel_id": YT, "text": "x"})
        assert r.status_code == 401

    def test_ingest_flow_creates_pair_and_trade(self, s, orig):
        set_voice(s, orig, True)
        since = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 2))
        # switch to another pair first so a fresh session_log is always opened (stale channel_sessions may point to a deleted log)
        r0 = s.post(f"{BASE_URL}/api/youtube/voice/ingest", json={"channel_id": YT, "text": "работаем по фунт иена"})
        assert r0.status_code == 200, r0.text
        time.sleep(3)
        r1 = s.post(f"{BASE_URL}/api/youtube/voice/ingest", json={"channel_id": YT, "text": "работаем по евро доллар"})
        assert r1.status_code == 200, r1.text
        assert isinstance(r1.json()["detections"], int)
        time.sleep(3)
        r2 = s.post(f"{BASE_URL}/api/youtube/voice/ingest", json={"channel_id": YT, "text": "открываю покупку на одну минуту"})
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2["detections"] >= 1
        assert "learned" in d2
        time.sleep(6)
        sess = s.get(f"{BASE_URL}/api/sessions", params={"channel_id": YT, "limit": 5}).json()
        evs = [e for lg in sess for e in lg["events"] if e["time"] >= since]
        print("EVENTS", [(e["kind"], e["origin"], e["status"], e["direction"], e["text"]) for e in evs])
        CREATED_SIG_IDS.extend(e["id"] for e in evs)
        voice_evs = [e for e in evs if e["origin"] == "voice"]
        assert voice_evs, "no voice events"
        trades = [e for e in voice_evs if e["kind"] == "trade"]
        assert trades and trades[-1]["direction"] == "call"
        assert trades[-1]["status"] in ("executing", "done")

    def test_voice_state_listening(self, s):
        ch = next(c for c in s.get(f"{BASE_URL}/api/youtube/channels").json() if c["id"] == YT)
        assert ch["voice_state"]["status"] == "слушаю (вкладка браузера)"
        assert ch["voice_state"]["detections"] >= 1
        assert "live" in ch and "video_id" in ch

    def test_other_channel_waiting(self, s):
        ch = next((c for c in s.get(f"{BASE_URL}/api/youtube/channels").json() if c["id"] != YT), None)
        if not ch:
            pytest.skip("test user has only one YT channel")
        assert ch["voice_state"]["status"] == "ждёт вкладку «Слушать эфир»"


# --- stats
class TestStats:
    def test_overview(self, s):
        r = s.get(f"{BASE_URL}/api/stats/overview", params={"days": 30})
        assert r.status_code == 200
        rows = r.json()
        assert any(x["id"] == YT for x in rows)
        for x in rows:
            for k in ("trades", "wins", "losses", "wr", "profit", "reports", "match_rate", "kind", "title"):
                assert k in x
        assert rows == sorted(rows, key=lambda x: -x["trades"])

    def test_overview_bad_days(self, s):
        assert s.get(f"{BASE_URL}/api/stats/overview", params={"days": 0}).status_code == 422

    @pytest.mark.parametrize("cid", [YT, "yt:UCNye-wNBqNL5ZzHSJj3l8Bg", "-100123"])
    def test_detail_shape(self, s, cid):
        r = s.get(f"{BASE_URL}/api/stats/detail", params={"channel_id": cid, "days": 30})
        assert r.status_code == 200, r.text
        d = r.json()
        for k in ("summary", "with_overlaps", "daily", "hours", "pairs", "series", "accuracy", "mismatches", "tz"):
            assert k in d
        assert len(d["hours"]) == 24 and len(d["pairs"]) <= 12
        for k in ("total", "won_first", "won_overlap", "lost", "max_loss_streak", "loss_streaks"):
            assert k in d["series"]
        for x in d["daily"]:
            assert set(["date", "trades", "wr", "profit", "cum"]) <= set(x)

    def test_detail_bad_id(self, s):
        assert s.get(f"{BASE_URL}/api/stats/detail", params={"channel_id": "abc"}).status_code == 400

    def test_old_stats_channels(self, s):
        r = s.get(f"{BASE_URL}/api/stats/channels")
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_ratings_my_accuracy(self, s):
        r = s.get(f"{BASE_URL}/api/ratings")
        assert r.status_code == 200
        for x in r.json()["rating"]:
            assert "my_accuracy" in x
            a = x["my_accuracy"]
            assert a is None or set(a) == {"reports", "match_rate"}


# --- unit: series + mismatch report
def test_series_unit():
    import journal
    rows = [{"result": "loss"}, {"result": "win", "overlap": True}, {"result": "loss"}, {"result": "loss", "overlap": True},
            {"result": "win"}, {"result": "loss"}, {"result": "loss"}]
    sr = journal._series(rows)
    assert sr["total"] == 5 and sr["won_first"] == 1 and sr["won_overlap"] == {"1": 1} and sr["lost"] == 3
    assert sr["max_loss_streak"] == 2


def test_mismatch_report():
    import db as dbm, journal, reports
    from motor.motor_asyncio import AsyncIOMotorClient

    async def go():
        dbm.db = journal.db = reports.db = AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
        none = await reports.build_mismatch_report("user_nobody_TEST", "2020-01-01T00:00:00+00:00")
        adm = await reports.build_mismatch_report("user_d867dfde2593", "2020-01-01T00:00:00+00:00")
        return none, adm
    loop = asyncio.new_event_loop()
    none, adm = loop.run_until_complete(go())
    loop.close()
    assert none is None
    print("ADMIN MISMATCH:\n", adm)
    assert adm is None or adm.startswith("⚖️ Сверка с трейдерами")
