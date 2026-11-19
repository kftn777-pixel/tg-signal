# Iteration 23: Whisper no-speech / prompt-echo filtering, 422 on undecodable audio, real speech -> voice signal
import io
import math
import os
import struct
import sys
import time
import wave
import pytest
import requests
from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
sys.path.insert(0, "/app/backend")
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
CH = "yt:UCfiwzLy-8yKzIbsmZTzxDgw"


def _wav(kind, secs=6, rate=16000):
    b = io.BytesIO()
    w = wave.open(b, "wb")
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
    fr = bytearray()
    for i in range(secs * rate):
        v = 0 if kind == "silence" else int(8000 * math.sin(2 * math.pi * 440 * i / rate))
        fr += struct.pack("<h", v)
    w.writeframes(bytes(fr)); w.close()
    return b.getvalue()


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


def up(s, data, name="chunk.webm", mime="audio/webm"):
    return s.post(f"{BASE_URL}/api/youtube/voice/audio", data={"channel_id": CH, "lang": "ru-RU"},
                  files={"file": (name, data, mime)}, timeout=90)


# ---- unit: clean_transcript ----
class TestClean:
    def setup_method(self):
        from extras import clean_transcript, WHISPER_PROMPT
        self.c, self.P = clean_transcript, WHISPER_PROMPT

    def test_prompt_neutral(self):
        low = self.P.lower()
        for w in ["buy", "sell", "call", "put", " up", "down", "покуп", "продаж", "вверх", "вниз"]:
            assert w not in low, w

    def test_good_segment(self):
        r = {"text": "x", "segments": [{"text": "Открываю покупку", "no_speech_prob": 0.1, "avg_logprob": -0.3}]}
        assert self.c(r) == "Открываю покупку"

    def test_no_speech_dropped(self):
        r = {"segments": [{"text": "Открываю покупку", "no_speech_prob": 0.7, "avg_logprob": -0.3}]}
        assert self.c(r) == ""

    def test_low_logprob_dropped(self):
        r = {"segments": [{"text": "Открываю покупку", "no_speech_prob": 0.1, "avg_logprob": -1.2}]}
        assert self.c(r) == ""

    def test_mixed_segments(self):
        r = {"segments": [{"text": "Открываю покупку", "no_speech_prob": 0.1, "avg_logprob": -0.2},
                          {"text": "мусор", "no_speech_prob": 0.9, "avg_logprob": -0.2}]}
        assert self.c(r) == "Открываю покупку"

    def test_prompt_echo(self):
        assert self.c({"text": self.P}) == ""
        assert self.c({"segments": [{"text": self.P, "no_speech_prob": 0.1, "avg_logprob": -0.2}]}) == ""

    @pytest.mark.parametrize("t", ["Продолжение следует...", "Субтитры сделал DimaTorzok", "Thank you for watching!",
                                   "Subtitles by amara.org community", "OOOOOOOOOOOOOOOOOOO!", "ааа ааа"])
    def test_junk(self, t):
        assert self.c({"text": t}) == ""

    def test_real_with_subtitry_word_kept(self):
        assert self.c({"text": "Смотрите субтитры ниже, открываю покупку"}) != ""

    def test_object_segments(self):
        class S:
            def __init__(self, **k): self.__dict__.update(k)
        r = S(text="x", segments=[S(text="Открываю продажу", no_speech_prob=0.05, avg_logprob=-0.4)])
        assert self.c(r) == "Открываю продажу"


# ---- API ----
def test_undecodable_422(s):
    r = up(s, os.urandom(5000), name="x.webm")
    print("UNDEC", r.status_code, r.text[:200])
    assert r.status_code == 422
    assert "detail" in r.json()


@pytest.mark.parametrize("kind", ["silence", "tone"])
def test_no_speech_no_signal(s, db, kind):
    u = db.users.find_one({"email": "voicetest1@example.com"}, {"user_id": 1})
    n0 = db.signals.count_documents({"user_id": u["user_id"]}) if u else None
    r = up(s, _wav(kind), name="c.wav", mime="audio/wav")
    print(kind, r.status_code, r.text)
    assert r.status_code == 200
    j = r.json()
    assert j["text"] == "" and j["detections"] == 0
    time.sleep(2)
    if u:
        assert db.signals.count_documents({"user_id": u["user_id"]}) == n0


def test_real_speech_signal(s, db):
    since = time.time()
    with open("/tmp/v.mp3", "rb") as f:
        r = up(s, f.read(), name="v.mp3", mime="audio/mpeg")
    print("REAL", r.status_code, r.text)
    assert r.status_code == 200
    j = r.json()
    assert "евро" in j["text"].lower()
    assert "total_detections" in j and isinstance(j["detections"], int)
    assert j["detections"] >= 1
    time.sleep(4)
    sig = list(db.signals.find({"origin": "voice"}, {"_id": 0}).sort([("_id", -1)]).limit(1))
    print("SIG", sig)
    assert sig and "EURUSD" in str(sig[0]).replace("/", "") and "call" in str(sig[0]).lower()
