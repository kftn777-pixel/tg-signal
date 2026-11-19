# Iteration 22: POST /api/youtube/voice/audio (tab-audio -> Whisper -> voice parser -> signals)
import os
import time
import pytest
import requests
from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
CH = "yt:UCfiwzLy-8yKzIbsmZTzxDgw"
CH2 = "yt:UCNye-wNBqNL5ZzHSJj3l8Bg"


@pytest.fixture(scope="module")
def s():
    ss = requests.Session()
    r = ss.post(f"{BASE_URL}/api/auth/login", json={"email": "voicetest1@example.com", "password": "Voice12345"})
    if r.status_code != 200:
        pytest.skip("login failed")
    return ss


@pytest.fixture(scope="module")
def db():
    return MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]


def up(s, cid, data, name="chunk.webm", lang="ru-RU"):
    return s.post(f"{BASE_URL}/api/youtube/voice/audio", data={"channel_id": cid, "lang": lang},
                  files={"file": (name, data, "audio/webm")}, timeout=90)


def test_unauth():
    r = requests.post(f"{BASE_URL}/api/youtube/voice/audio", data={"channel_id": CH}, files={"file": ("a.webm", b"x" * 3000)})
    assert r.status_code == 401


def test_unknown_channel(s):
    r = up(s, "yt:NOPE_TEST", b"x" * 3000)
    assert r.status_code == 404


def test_voice_off_channel(s):
    chans = s.get(f"{BASE_URL}/api/youtube/channels").json()
    c2 = next((c for c in chans if c["id"] == CH2), None)
    if not c2 or c2.get("voice"):
        pytest.skip(f"CH2 voice state not off: {c2 and c2.get('voice')}")
    r = up(s, CH2, b"x" * 3000)
    assert r.status_code == 400


def test_tiny_file(s):
    r = up(s, CH, b"x" * 500)
    assert r.status_code == 200
    assert r.json() == {"text": "", "detections": 0}


def test_too_big(s):
    r = up(s, CH, b"x" * 3_100_000)
    assert r.status_code == 413


def test_missing_file(s):
    r = s.post(f"{BASE_URL}/api/youtube/voice/audio", data={"channel_id": CH})
    assert r.status_code == 422


def test_real_speech_creates_signal(s, db):
    since = time.time()
    with open("/tmp/v.mp3", "rb") as f:
        data = f.read()
    r = up(s, CH, data, name="v.mp3")
    print("RESP", r.status_code, r.text)
    assert r.status_code == 200
    j = r.json()
    assert "евро" in j["text"].lower()
    assert j["detections"] >= 1
    time.sleep(3)
    sig = list(db.signals.find({"origin": "voice"}, {"_id": 0}).sort([("_id", -1)]).limit(3))
    print("SIGS", sig)
    assert sig, "no voice signals"
    top = sig[0]
    assert "EURUSD" in str(top).replace("/", "")
    assert "call" in str(top).lower()
