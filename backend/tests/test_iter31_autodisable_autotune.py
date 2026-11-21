# Iteration 31: auto-recommended auto-disable (WR % / last N) — optimizer.tune_disable/autotune, /api/optimizer/autotune,
# GET /api/optimizer disable rec, /apply with auto_disable keys; plus iter30 retests (feedback 404, unlock w/o block)
import os
import sys
import uuid
import asyncio
from datetime import datetime, timedelta, timezone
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


from db import db, get_settings, update_settings  # noqa: E402
import optimizer  # noqa: E402

FAKE_IDS = []
CH = "yt:UCfiwzLy-8yKzIbsmZTzxDgw"


def login(email, pw):
    x = requests.Session()
    r = x.post(f"{BASE_URL}/api/auth/login", json={"email": email, "password": pw})
    if r.status_code != 200:
        pytest.skip(f"login failed {email}")
    x.uid = x.get(f"{BASE_URL}/api/auth/me").json()["user_id"]
    return x


@pytest.fixture(scope="module")
def adm():
    return login("kftn777@gmail.com", "Stk5zSjnoljyOG")


@pytest.fixture(scope="module")
def vs():
    """voicetest1 + 60 fake TEST_ virtual trades on its YT channel: 30 good then 30 bad -> recommender should pick wr>0."""
    x = login("voicetest1@example.com", "Voice12345")
    keys = ("auto_disable_wr", "auto_disable_min", "auto_disable_manual", "auto_disable_rec", "auto_disable_tuned_at", "loss_block", "streak_since", "yt_channels")
    orig = run(db.settings.find_one({"_id": x.uid}, {"_id": 0, **{k: 1 for k in keys}})) or {}
    t0 = datetime(2025, 6, 1, 8, tzinfo=timezone.utc)
    docs = []
    for i in range(60):
        res = ("win" if i % 4 else "loss") if i < 30 else ("loss" if i % 4 else "win")
        tid = f"TEST_iter31_{uuid.uuid4().hex[:8]}"
        FAKE_IDS.append(tid)
        docs.append({"id": tid, "user_id": x.uid, "kind": "virtual", "strategy": "fixed", "channel_id": CH, "channel": "TEST_",
                     "status": "closed", "opened_at": (t0 + timedelta(minutes=7 * i)).isoformat(), "asset": "EURUSD",
                     "direction": "call", "result": res, "payout": 85, "amount": 1, "profit": 0.85 if res == "win" else -1.0})
    run(db.trades.insert_many(docs))
    yield x
    run(db.trades.delete_many({"id": {"$in": FAKE_IDS}}))
    setv = {k: orig[k] for k in keys if k in orig}
    unset = {k: "" for k in keys if k not in orig}
    if setv:
        run(db.settings.update_one({"_id": x.uid}, {"$set": setv}))
    if unset:
        run(db.settings.update_one({"_id": x.uid}, {"$unset": unset}))


# ---- pure functions ----
class TestUnit:
    def test_disable_pnl_stops_when_wr_drops(self):
        outs = [("d", "win", f"2025-01-01T00:{i:02d}") for i in range(10)] + [("d", "loss", f"2025-01-01T01:{i:02d}") for i in range(20)]
        full = optimizer.disable_pnl(outs, 0.85, 0, 1)
        cut = optimizer.disable_pnl(outs, 0.85, 50, 10)
        assert len(full) == 30
        assert len(cut) < 30 and len(cut) >= 10  # switched off after WR over last 10 < 50%

    def test_stability_straight_curve(self):
        s = optimizer.stability([(str(i), 1.0) for i in range(20)])
        assert s["profit"] == 20 and s["dd"] == 0 and s["r2"] > 0.99 and s["trades"] == 20

    def test_tune_disable_short_history_none(self):
        assert optimizer.tune_disable([([("d", "win", "x")] * 10, 0.85)]) is None

    def test_tune_disable_picks_cutoff(self):
        outs = [("d", "win" if i % 4 else "loss", f"2025-01-01T{i // 60:02d}:{i % 60:02d}") for i in range(30)]
        outs += [("d", "loss" if i % 4 else "win", f"2025-01-02T{i // 60:02d}:{i % 60:02d}") for i in range(30)]
        r = optimizer.tune_disable([(outs, 0.85)])
        for k in ("wr", "n", "profit", "dd", "r2", "trades", "base_profit", "base_dd"):
            assert k in r
        assert r["wr"] > 0 and r["profit"] > r["base_profit"]


# ---- /autotune ----
class TestAutotune:
    def test_auto_mode_writes_settings(self, vs):
        assert vs.put(f"{BASE_URL}/api/settings", json={"auto_disable_manual": False, "auto_disable_wr": 0, "auto_disable_min": 20}).status_code == 200
        r = vs.post(f"{BASE_URL}/api/optimizer/autotune")
        assert r.status_code == 200, r.text
        d = r.json()
        rec = d["rec"]
        for k in ("wr", "n", "profit", "dd", "r2", "trades", "base_profit", "base_dd", "at"):
            assert k in rec, k
        assert "score" not in rec
        assert d["manual"] is False
        assert d["auto_disable_wr"] == rec["wr"] and d["auto_disable_min"] == rec["n"]
        assert rec["wr"] > 0
        s = vs.get(f"{BASE_URL}/api/settings").json()
        assert s["auto_disable_wr"] == rec["wr"] and s["auto_disable_min"] == rec["n"]
        assert s.get("auto_disable_rec", {}).get("wr") == rec["wr"]

    def test_manual_mode_keeps_user_values(self, vs):
        assert vs.put(f"{BASE_URL}/api/settings", json={"auto_disable_manual": True, "auto_disable_wr": 33, "auto_disable_min": 17}).status_code == 200
        run(db.settings.update_one({"_id": vs.uid}, {"$unset": {"auto_disable_rec": ""}}))
        d = vs.post(f"{BASE_URL}/api/optimizer/autotune").json()
        assert d["manual"] is True
        assert d["auto_disable_wr"] == 33 and d["auto_disable_min"] == 17
        assert d["rec"] and d["rec"]["wr"] is not None
        s = run(get_settings(vs.uid))
        assert s["auto_disable_wr"] == 33 and s["auto_disable_min"] == 17
        assert s.get("auto_disable_rec") and s["auto_disable_rec"]["wr"] == d["rec"]["wr"]
        # restore auto
        assert vs.put(f"{BASE_URL}/api/settings", json={"auto_disable_manual": False}).json()["auto_disable_manual"] is False

    def test_unauth_401(self):
        assert requests.post(f"{BASE_URL}/api/optimizer/autotune").status_code == 401

    def test_admin_readonly_rec_shape(self, adm):
        # GET /api/optimizer is read-only
        r = adm.get(f"{BASE_URL}/api/optimizer")
        assert r.status_code == 200
        big = [c for c in r.json() if c["history"] >= 30 and c.get("recommendation")]
        assert big, "admin should have channels with >=30 history"
        for c in big:
            rec = c["recommendation"]
            assert "disable" in rec, c["title"]
            assert rec["preset"]["auto_disable_wr"] == rec["disable"]["wr"]
            assert rec["preset"]["auto_disable_min"] == rec["disable"]["n"]

    def test_apply_accepts_auto_disable_keys(self, vs):
        orig = run(get_settings(vs.uid)).get("yt_channels")
        r = vs.post(f"{BASE_URL}/api/optimizer/apply", json={"channel_id": CH, "enabled": True,
                    "preset": {"strategy": "percent", "percent": 1, "auto_disable_wr": 40, "auto_disable_min": 15, "junk": 1}})
        assert r.status_code == 200
        ch = [c for c in run(get_settings(vs.uid))["yt_channels"] if c["id"] == CH][0]
        assert ch["preset"]["auto_disable_wr"] == 40 and ch["preset"]["auto_disable_min"] == 15 and "junk" not in ch["preset"]
        # autotune (auto mode) overwrites per-channel value in enabled preset
        d = vs.post(f"{BASE_URL}/api/optimizer/autotune").json()
        ch = [c for c in run(get_settings(vs.uid))["yt_channels"] if c["id"] == CH][0]
        assert ch["preset"]["auto_disable_wr"] == d["rec"]["wr"] or ch["preset"]["auto_disable_wr"] != 40 or d["rec"]["wr"] == 40
        run(update_settings(vs.uid, {"yt_channels": orig}))

    def test_optimizer_get_voicetest(self, vs):
        r = vs.get(f"{BASE_URL}/api/optimizer")
        assert r.status_code == 200
        c = [x for x in r.json() if x["channel_id"] == CH][0]
        assert c["history"] >= 60 and "disable" in c["recommendation"]


# ---- iter30 retests ----
class TestIter30Fixes:
    def test_feedback_unknown_404(self, vs):
        r = vs.post(f"{BASE_URL}/api/assistant/feedback", json={"id": "TEST_nope_" + uuid.uuid4().hex, "good": True})
        assert r.status_code == 404

    def test_unlock_channel_without_block_no_junk(self, vs):
        run(update_settings(vs.uid, {"loss_block": None}))
        r = vs.post(f"{BASE_URL}/api/bot/unlock", json={"channel_id": CH})
        assert r.status_code == 200 and r.json()["loss_block"] is None
        assert run(get_settings(vs.uid)).get("loss_block") is None
