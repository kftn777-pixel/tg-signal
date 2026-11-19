# Iter17: per-channel lang (PUT/GET yt channels, lang_auto), English voice phrases, regressions (voice/check removed, mismatch report)
import os, sys, asyncio
import pytest, requests

sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")
load_dotenv("/app/frontend/.env")
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
YT = "yt:UCfiwzLy-8yKzIbsmZTzxDgw"
EMAIL, PWD = "voicetest1@example.com", "Voice12345"
KEYS = ["id", "title", "url", "real", "mult", "chat_all", "preset", "preset_enabled", "merge_with", "voice", "learn", "lang",
        "parse_mode", "schedule", "hours"]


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
    clean = [{**{k: c[k] for k in KEYS if c.get(k) is not None or k == "merge_with"}, "lang": c.get("lang") or "auto"} for c in chans]
    yield clean
    s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": clean})


def put_lang(s, orig, lang):
    chans = [{**c, "lang": lang} if c["id"] == YT else c for c in orig]
    return s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": chans})


# --- lang field
class TestLang:
    def test_get_has_lang_auto(self, s):
        chans = s.get(f"{BASE_URL}/api/youtube/channels").json()
        assert chans
        for c in chans:
            assert c["lang_auto"] in ("ru-RU", "en-US"), c
        print({c["id"]: (c.get("title"), c.get("lang"), c["lang_auto"]) for c in chans})

    @pytest.mark.parametrize("lang", ["en-US", "ru-RU", "uk-UA", "es-ES", "pt-BR", "hi-IN", "auto"])
    def test_put_valid_lang_persists(self, s, orig, lang):
        r = put_lang(s, orig, lang)
        assert r.status_code == 200, r.text
        ch = next(c for c in s.get(f"{BASE_URL}/api/youtube/channels").json() if c["id"] == YT)
        assert ch["lang"] == lang
        o = next(c for c in orig if c["id"] == YT)
        for k in ("title", "url", "mult", "voice", "learn", "parse_mode", "schedule", "real"):
            if k in o:
                assert ch[k] == o[k], k

    def test_put_bad_lang_422(self, s, orig):
        assert put_lang(s, orig, "xx").status_code == 422

    def test_put_without_lang_preserves(self, s, orig):
        assert put_lang(s, orig, "en-US").status_code == 200
        chans = [{k: v for k, v in c.items() if k != "lang"} for c in orig]
        assert s.put(f"{BASE_URL}/api/youtube/channels", json={"channels": chans}).status_code == 200
        ch = next(c for c in s.get(f"{BASE_URL}/api/youtube/channels").json() if c["id"] == YT)
        assert ch["lang"] == "en-US"

    def test_guess_lang_unit(self):
        import extras, db as dbm
        from motor.motor_asyncio import AsyncIOMotorClient

        async def go():
            extras.db = dbm.db = AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
            ru = await extras._guess_lang({"id": "TEST_nochan_ru", "title": "Трейдинг каждый день"})
            en = await extras._guess_lang({"id": "TEST_nochan_en", "title": "Daily trading live"})
            return ru, en
        loop = asyncio.new_event_loop()
        ru, en = loop.run_until_complete(go())
        loop.close()
        assert ru == "ru-RU" and en == "en-US"


# --- English voice parse
def parse(s, text):
    r = s.post(f"{BASE_URL}/api/youtube/voice/parse", json={"channel_id": YT, "text": text})
    assert r.status_code == 200, r.text
    return r.json()["detection"]


class TestEnglishVoice:
    def test_pair(self, s):
        d = parse(s, "ok guys we trade euro dollar")
        assert d and d["kind"] == "pair" and d["asset"] == "EURUSD"

    def test_buy_one_minute(self, s):
        d = parse(s, "buying now one minute")
        assert d and d["kind"] == "open" and d["direction"] == "call" and d["expiry"] == 60

    def test_martingale_down(self, s):
        d = parse(s, "martingale down")
        assert d and d["kind"] == "open" and d["direction"] == "put" and d["overlap"] is True

    def test_sell_gold_5_minutes(self, s):
        d = parse(s, "sell gold 5 minutes")
        assert d and d["kind"] == "open" and d["direction"] == "put" and d["asset"] == "XAUUSD" and d["expiry"] == 300

    def test_noise_null(self, s):
        assert parse(s, "i think it might go up later") is None

    def test_russian_still(self, s):
        d = parse(s, "открываю покупку")
        assert d and d["kind"] == "open" and d["direction"] == "call"

    @pytest.mark.parametrize("text", ["open the chart and look how it goes up", "the price is green today, let's go see", "i'm in the kitchen, it went down"])
    def test_false_positive_probe(self, s, text):
        # informational: generic English words may fire trades
        print("FP PROBE", text, "->", parse(s, text))


# --- regressions
def test_voice_check_removed(s):
    r = s.post(f"{BASE_URL}/api/youtube/voice/check", json={"channel_id": YT})
    assert r.status_code in (404, 405)


def test_mismatch_report_moscow():
    import db as dbm, journal, reports
    from motor.motor_asyncio import AsyncIOMotorClient

    async def go():
        dbm.db = journal.db = reports.db = AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
        return await reports.build_mismatch_report("user_d867dfde2593", "2020-01-01T00:00:00+00:00", "Europe/Moscow")
    loop = asyncio.new_event_loop()
    rep = loop.run_until_complete(go())
    loop.close()
    print("REPORT:\n", rep)
    assert rep is None or rep.startswith("⚖️ Сверка с трейдерами")
