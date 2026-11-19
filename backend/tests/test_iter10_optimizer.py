# Iteration 10: history optimizer (unit simulate/optimize/to_preset, engine.effective/calc_amount) + API /api/optimizer
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
import pytest
import requests
from pymongo import MongoClient

sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv  # noqa: E402
load_dotenv("/app/backend/.env")
import optimizer  # noqa: E402
import engine  # noqa: E402

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
CHAN = -100777
mongo = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]


# ---------- Unit: simulate / optimize ----------
class TestSimulateUnit:
    def test_all_wins_profit(self):
        outs = [("2026-01-01", "win")] * 10
        r = optimizer.simulate(outs, 0.85, 1, 1.0, 0, 100, 100)
        assert r["profit"] > 0 and r["max_dd"] == 0 and r["trades"] == 10

    def test_all_losses_negative(self):
        outs = [("2026-01-01", "loss")] * 10
        r = optimizer.simulate(outs, 0.85, 1, 1.0, 0, 100, 100)
        assert r["profit"] < 0 and r["trades"] == 10

    def test_alternating_martingale(self):
        # L,W pairs with mult 2 recover: -1%, +1.7% of (shrunk) balance -> net positive
        outs = [("2026-01-01", r) for r in ["loss", "win"] * 5]
        r = optimizer.simulate(outs, 0.85, 1, 2.0, 1, 100, 100)
        flat = optimizer.simulate(outs, 0.85, 1, 1.0, 0, 100, 100)
        assert r["profit"] > 0
        assert r["profit"] > flat["profit"]

    def test_streak_halt_same_day(self):
        outs = [("2026-01-01", "loss")] * 3 + [("2026-01-01", "win")] * 5
        r = optimizer.simulate(outs, 0.85, 1, 1.0, 0, 100, 3)
        assert r["trades"] == 3

    def test_streak_halt_resets_next_day(self):
        outs = [("2026-01-01", "loss")] * 3 + [("2026-01-01", "win")] * 2 + [("2026-01-02", "win")] * 2
        r = optimizer.simulate(outs, 0.85, 1, 1.0, 0, 100, 3)
        assert r["trades"] == 5

    def test_daily_stop(self):
        # 5% stake, stop 10% -> after 2 losses (-~9.75%) continue, 3rd brings <-10% -> halt
        outs = [("2026-01-01", "loss")] * 6
        r = optimizer.simulate(outs, 0.85, 5, 1.0, 0, 10, 100)
        assert r["trades"] == 3

    def test_max_loss_streak(self):
        outs = [("d", x) for x in ["loss", "loss", "win", "loss", "loss", "loss", "win"]]
        assert optimizer.max_loss_streak(outs) == 3

    def test_optimize_dd_le_35(self):
        import random
        random.seed(1)
        outs = [(f"2026-01-{1 + i // 10:02d}", "win" if random.random() < 0.6 else "loss") for i in range(80)]
        best = optimizer.optimize(outs, 0.85)
        assert best is not None
        _, p, r = best
        assert r["max_dd"] <= 35
        assert set(p) == {"pct", "mult", "steps", "stop", "streak"}

    def test_to_preset_variants(self):
        p = {"pct": 2, "mult": 2.0, "steps": 2, "stop": 10, "streak": 4}
        mg = optimizer.to_preset(p, False)
        assert mg["strategy"] == "martingale" and mg["mg_base_pct"] == 2 and mg["mg_max_steps"] == 2 and mg["max_overlaps"] == 0
        ov = optimizer.to_preset(p, True)
        assert ov["strategy"] == "percent" and ov["max_overlaps"] == 2
        flat = optimizer.to_preset({**p, "mult": 1.0, "steps": 0}, True)
        assert flat["strategy"] == "percent" and flat["max_overlaps"] == 0


# ---------- Unit: engine.effective / calc_amount ----------
class TestEngineUnit:
    def test_effective_override(self):
        s = {"strategy": "fixed", "percent": 1, "mg_multiplier": 2.0}
        ch = {"preset_enabled": True, "preset": {"strategy": "percent", "percent": 3}}
        e = engine.effective(s, ch)
        assert e["strategy"] == "percent" and e["percent"] == 3 and e["mg_multiplier"] == 2.0

    def test_effective_disabled(self):
        s = {"strategy": "fixed"}
        assert engine.effective(s, {"preset_enabled": False, "preset": {"strategy": "percent"}})["strategy"] == "fixed"
        assert engine.effective(s, None) is s

    def test_calc_amount_mg_base_pct(self):
        s = {"mg_base_pct": 2, "mg_base": 5, "mg_multiplier": 2.0}
        assert engine.calc_amount("martingale", s, 1000, 0) == 20
        assert engine.calc_amount("martingale", s, 1000, 2) == 80
        assert engine.calc_amount("martingale", {**s, "mg_base_pct": None}, 1000, 1) == 10


# ---------- API ----------
@pytest.fixture(scope="module")
def ctx():
    s = requests.Session()
    email = f"test_iter10_{uuid.uuid4().hex[:8]}@example.com"
    r = s.post(f"{API}/auth/register", json={"email": email, "password": "test1234", "name": "TEST_iter10"})
    assert r.status_code == 200, r.text
    uid = r.json().get("user_id") or mongo.users.find_one({"email": email})["user_id"]
    tag = f"TEST_iter10_{uuid.uuid4().hex[:6]}"
    base = datetime(2025, 12, 1, 10, 0, tzinfo=timezone.utc)
    results = ["win", "win", "loss", "win", "loss", "loss", "win", "win", "win", "loss", "win", "win"]
    docs = []
    for i, res in enumerate(results):
        t = base + timedelta(days=i // 4, minutes=i * 3)
        docs.append({"id": f"{tag}_{i}", "user_id": uid, "kind": "virtual", "strategy": "fixed", "channel_id": CHAN,
                     "channel": "TestChan", "status": "closed", "result": res, "amount": 10,
                     "profit": 8.5 if res == "win" else -10, "payout": 85, "opened_at": t.isoformat(),
                     "asset": "EURUSD", "direction": "call", "overlap": False, "test_tag": tag})
    mongo.trades.insert_many(docs)
    s.uid, s.tag = uid, tag
    yield s
    mongo.trades.delete_many({"test_tag": tag, "user_id": uid})
    mongo.settings.delete_many({"_id": uid})
    mongo.virtual_accounts.delete_many({"user_id": uid})
    mongo.users.delete_one({"user_id": uid})
    mongo.channel_registry.delete_many({"channel_id": {"$in": [CHAN, -100778]}})  # only test ids created by this module


class TestOptimizerAPI:
    def test_unauth(self):
        assert requests.get(f"{API}/optimizer").status_code == 401

    def test_put_channels(self, ctx):
        r = ctx.put(f"{API}/telegram/channels", json={"channels": [{"id": CHAN, "title": "TestChan", "real": True, "mult": 1}]})
        assert r.status_code == 200, r.text

    def test_recommendation(self, ctx):
        r = ctx.get(f"{API}/optimizer")
        assert r.status_code == 200, r.text
        rows = [x for x in r.json() if x["channel_id"] == CHAN]
        assert len(rows) == 1
        row = rows[0]
        print(row)
        assert row["history"] >= 12 and row["kind"] == "telegram"
        assert row["winrate"] == round(8 / 12 * 100, 1)
        assert row["max_loss_streak"] == 2
        rec = row["recommendation"]
        assert rec and rec["result"]["max_dd"] <= 35 and "preset" in rec and "baseline" in row
        ctx.preset = rec["preset"]

    def test_apply_enable(self, ctx):
        preset = {**ctx.preset, "evil_field": 1}
        r = ctx.post(f"{API}/optimizer/apply", json={"channel_id": str(CHAN), "enabled": True, "preset": preset})
        assert r.status_code == 200, r.text
        ch = [c for c in ctx.get(f"{API}/status").json()["telegram"]["channels"] if c["id"] == CHAN][0]
        assert ch["preset_enabled"] is True
        assert ch["preset"] == ctx.preset and "evil_field" not in ch["preset"]

    def test_resave_keeps_preset(self, ctx):
        chans = ctx.get(f"{API}/status").json()["telegram"]["channels"]
        r = ctx.put(f"{API}/telegram/channels", json={"channels": chans})
        assert r.status_code == 200, r.text
        ch = [c for c in ctx.get(f"{API}/status").json()["telegram"]["channels"] if c["id"] == CHAN][0]
        assert ch["preset_enabled"] is True and ch["preset"] == ctx.preset

    def test_apply_disable_keeps_preset(self, ctx):
        r = ctx.post(f"{API}/optimizer/apply", json={"channel_id": str(CHAN), "enabled": False, "preset": None})
        assert r.status_code == 200
        row = [x for x in ctx.get(f"{API}/optimizer").json() if x["channel_id"] == CHAN][0]
        assert row["preset_enabled"] is False and row["preset"] == ctx.preset

    def test_apply_unknown_404(self, ctx):
        r = ctx.post(f"{API}/optimizer/apply", json={"channel_id": "-999", "enabled": True})
        assert r.status_code == 404

    def test_little_history(self, ctx):
        chans = ctx.get(f"{API}/status").json()["telegram"]["channels"] + [{"id": -100778, "title": "TestEmpty"}]
        ctx.put(f"{API}/telegram/channels", json={"channels": chans})
        row = [x for x in ctx.get(f"{API}/optimizer").json() if x["channel_id"] == -100778][0]
        assert row["recommendation"] is None and row["history"] == 0
