# Iteration 34: YouTube screen-only gate (engine.execute), prep.py phrase learning, delay.py lag/impact,
# virtual reset keeps history, special speed breakdown/tips + delay summary, copy_trade lat_parts + delay.track
import os
import sys
import uuid
import time
import asyncio
from datetime import datetime, timezone
import pytest
import requests

sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv  # noqa: E402
load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"

LOOP = asyncio.new_event_loop()
asyncio.set_event_loop(LOOP)


def run(c):
    return LOOP.run_until_complete(c)


from db import db, get_settings, update_settings  # noqa: E402
import delay  # noqa: E402
import prep  # noqa: E402
import engine  # noqa: E402
import special  # noqa: E402
import volatility  # noqa: E402

FAKE_TRADES, SIGS, PIDS, PHR_CH, PHR_NAMES = [], [], [], [], []
YT = "yt:UCfiwzLy-8yKzIbsmZTzxDgw"


def login(email, pw):
    x = requests.Session()
    r = x.post(f"{API}/auth/login", json={"email": email, "password": pw})
    if r.status_code != 200:
        pytest.skip(f"login failed {email}")
    x.uid = x.get(f"{API}/auth/me").json()["user_id"]
    return x


@pytest.fixture(scope="module")
def vs():
    x = login("voicetest1@example.com", "Voice12345")
    yield x
    if FAKE_TRADES:
        run(db.trades.delete_many({"id": {"$in": FAKE_TRADES}}))
    if SIGS:
        run(db.trades.delete_many({"signal_id": {"$in": SIGS}}))
        run(db.signals.delete_many({"id": {"$in": SIGS}}))
    for c in PHR_CH:
        run(db.phrases.delete_many({"user_id": x.uid, "channel_id": c}))
    if PHR_NAMES:
        run(db.phrases.delete_many({"user_id": x.uid, "channel_id": YT, "phrase": {"$in": PHR_NAMES}}))
    for pid in PIDS:
        x.delete(f"{API}/special/projects/{pid}")


# ---- delay.py unit ----
def test_trader_ts():
    assert delay.trader_ts(1000.0, {"left": 40, "expiry": 60}) == 980.0
    assert delay.trader_ts(1000.0, {"left": None, "expiry": 60}) == 1000.0
    assert delay.trader_ts(1000.0, {"left": 90, "expiry": 60}) == 1000.0  # out of range
    assert delay.trader_ts(1000.0, {}) == 1000.0


def test_impact_and_summary():
    win_lost = {"status": "closed", "result": "loss", "profit": -10, "amount": 10, "payout": 90,
                "delay": {"lag_s": 3.0, "hyp_result": "win"}}
    loss_saved = {"status": "closed", "result": "win", "profit": 8, "amount": 10, "payout": 80,
                  "delay": {"lag_s": 5.0, "hyp_result": "loss"}}
    open_r = {"status": "open", "delay": {"lag_s": 10.0}}
    assert delay.impact(win_lost) == -19.0
    assert delay.impact(loss_saved) == 18.0
    assert delay.impact(open_r) is None
    s = delay.summary([win_lost, loss_saved, open_r])
    assert s == {"n": 3, "lag_avg": 6.0, "lag_max": 10.0, "compared": 2, "lost": 1, "saved": 1, "impact": -1.0}
    assert delay.summary([])["lag_avg"] is None


class TickClient:
    def __init__(self, base):
        self.base = base
        self.calls = []

    async def ticks(self, asset, window):
        self.calls.append((asset, window))
        # ms timestamps, rising price
        return [(int((self.base + i) * 1000), 1.1 + i * 0.0001) for i in range(0, 120)]

    async def buy(self, asset, amount, exp):
        return "tidB", None

    async def sell(self, asset, amount, exp):
        return "tidS", None

    async def check_win(self, tid, timeout_seconds=0):
        return {"result": "win", "profit": 9}


class TickPO:
    connected = True
    account = "demo"

    def __init__(self, base, pay=90, pay_sleep=0):
        self.client = TickClient(base)
        self.pay, self.pay_sleep = pay, pay_sleep

    async def balance(self):
        return 1000

    async def payout(self, asset):
        if self.pay_sleep:
            await asyncio.sleep(self.pay_sleep)
        return self.pay


def test_delay_track_stores(vs):
    now = time.time()
    base = now - 100
    tid = "TEST_delay_" + uuid.uuid4().hex[:8]
    run(db.trades.insert_one({"id": tid, "user_id": vs.uid, "kind": "pocket", "status": "open"}))
    FAKE_TRADES.append(tid)
    po = TickPO(base)
    t_tr = base + 10
    run(delay.track(po, tid, "EURUSD_otc", "call", t_tr, t_tr + 2.5, 60))
    d = run(db.trades.find_one({"id": tid}))["delay"]
    assert d["lag_s"] == 2.5
    assert abs(d["trader_open"] - (1.1 + 10 * 0.0001)) < 1e-9
    assert abs(d["trader_close"] - (1.1 + 70 * 0.0001)) < 1e-9
    assert d["hyp_result"] == "win"
    # screen_open supplied -> no tick lookup for open, put direction -> loss
    tid2 = "TEST_delay_" + uuid.uuid4().hex[:8]
    run(db.trades.insert_one({"id": tid2, "user_id": vs.uid, "kind": "pocket", "status": "open"}))
    FAKE_TRADES.append(tid2)
    run(delay.track(po, tid2, "EURUSD_otc", "put", t_tr, t_tr + 1, 60, screen_open=1.0))
    d2 = run(db.trades.find_one({"id": tid2}))["delay"]
    assert d2["trader_open"] == 1.0 and d2["hyp_result"] == "loss"


# ---- prep.py ----
def test_prep_observe_confirm_learn(vs):
    cid = "yt:TEST_prep_" + uuid.uuid4().hex[:6]
    PHR_CH.append(cid)
    text = "сейчас заходим вверх ребята"
    for i in range(3):
        run(prep.observe(vs.uid, cid, text))
        if i == 0:
            run(prep.observe(vs.uid, cid, text))  # heard twice before one trade -> hit only once
        run(prep.on_confirm(vs.uid, cid, "call"))
        prep.RECENT[(vs.uid, cid)].clear()
    r = run(db.phrases.find_one({"user_id": vs.uid, "channel_id": cid, "phrase": "сейчас заходим"}))
    assert r["seen"] == 4 and r["hits"] == 3 and r["dir_call"] == 3 and not r.get("dir_put")
    top = run(prep.top(vs.uid, cid))
    row = [x for x in top if x["phrase"] == "сейчас заходим"][0]
    assert row["precision"] == 75.0 and row["active"] is True
    prep.PREP.pop((vs.uid, cid), None)
    run(prep.observe(vs.uid, cid, "ну сейчас заходим"))
    cur = prep.current(vs.uid, cid)
    assert cur and cur["origin"] == "phrase" and cur["direction"] == "call", cur
    assert cur["phrase"] in ("сейчас заходим", "заходим вверх", "сейчас заходим вверх")
    c = prep.confirm(vs.uid, cid, "call")
    assert c["same_dir"] is True and prep.current(vs.uid, cid) is None


def test_prep_low_precision_not_active(vs):
    cid = "yt:TEST_prep_" + uuid.uuid4().hex[:6]
    PHR_CH.append(cid)
    run(db.phrases.insert_one({"user_id": vs.uid, "channel_id": cid, "phrase": "редкая фраза", "seen": 20, "hits": 4, "dir_put": 4}))
    prep._LEARNED.pop((vs.uid, cid), None)
    run(prep.observe(vs.uid, cid, "редкая фраза"))
    assert prep.current(vs.uid, cid) is None
    top = run(prep.top(vs.uid, cid))
    assert top[0]["precision"] == pytest.approx(19.0, abs=0.1) and top[0]["active"] is False


def test_api_youtube_prep(vs):
    ph = "test_zz фраза" + uuid.uuid4().hex[:4]
    PHR_NAMES.append(ph)
    run(db.phrases.insert_one({"user_id": vs.uid, "channel_id": YT, "phrase": ph, "seen": 4, "hits": 4, "dir_call": 4}))
    r = vs.get(f"{API}/youtube/prep", params={"channel_id": YT})
    assert r.status_code == 200, r.text
    d = r.json()
    assert "prep" in d and isinstance(d["phrases"], list)
    row = [x for x in d["phrases"] if x["phrase"] == ph][0]
    assert row["precision"] == 100.0 and row["active"] is True and "user_id" not in row
    assert vs.get(f"{API}/youtube/prep", params={"channel_id": "yt:notmine"}).status_code in (400, 403, 404)


# ---- engine.execute gate ----
def _set_video(uid, on):
    s = run(get_settings(uid))
    chans = s["yt_channels"]
    for c in chans:
        if c["id"] == YT:
            c["video"] = on
    run(update_settings(uid, {"yt_channels": chans}))


def _wait_sig(sid, pred, t=25):
    end = time.time() + t
    while time.time() < end:
        d = run(db.signals.find_one({"id": sid}, {"_id": 0}))
        if d and pred(d):
            return d
        run(asyncio.sleep(0.5))
    return run(db.signals.find_one({"id": sid}, {"_id": 0}))


@pytest.fixture
def no_tg(monkeypatch):
    async def fake_tg(*a, **k):
        return None
    monkeypatch.setattr(engine, "send_tg", fake_tg)


def test_gate_video_off_ignored(vs, no_tg):
    s = run(get_settings(vs.uid))
    assert s["auto_trade"] is False
    orig = [c for c in s["yt_channels"] if c["id"] == YT][0].get("video")
    try:
        _set_video(vs.uid, False)
        r = run(engine.process_signal(vs.uid, "EURUSD OTC вверх 1 мин", YT, extra={"origin": "voice"}))
        SIGS.append(r["id"])
        d = _wait_sig(r["id"], lambda d: d["status"] not in ("parsing", "executing"))
        assert d["status"] == "ignored", d
        assert "без «видео» не торгуем" in d["note"]
        assert run(db.trades.count_documents({"signal_id": r["id"]})) == 0
    finally:
        _set_video(vs.uid, orig)


def test_gate_video_on_prepares_then_video_executes(vs, no_tg):
    orig = [c for c in run(get_settings(vs.uid))["yt_channels"] if c["id"] == YT][0].get("video")
    try:
        _set_video(vs.uid, True)
        prep.PREP.pop((vs.uid, YT), None)
        r = run(engine.process_signal(vs.uid, "EURUSD OTC вверх 1 мин", YT, extra={"origin": "voice"}))
        SIGS.append(r["id"])
        d = _wait_sig(r["id"], lambda d: d["status"] == "prepared" and "Подготовка" in (d.get("note") or ""))
        assert d["status"] == "prepared", d
        assert "жду подтверждения на экране" in d["note"]
        cur = prep.current(vs.uid, YT)
        assert cur and cur["asset"] == "EURUSD" and cur["direction"] == "call" and cur["origin"] == "voice", cur
        assert run(db.trades.count_documents({"signal_id": r["id"]})) == 0
        # screen confirms -> executes (virtual only; auto_trade off) and stores prep
        r2 = run(engine.process_signal(vs.uid, "EURUSD OTC вверх 1 мин", YT, extra={"origin": "video", "trader_ts": time.time() - 2}))
        SIGS.append(r2["id"])
        d2 = _wait_sig(r2["id"], lambda d: d.get("prep") is not None or d["status"] in ("ignored", "skipped", "error", "done"))
        print("video sig:", d2.get("status"), d2.get("note"), d2.get("prep"))
        assert d2.get("prep"), f"video signal not executed with prep: status={d2['status']} note={d2.get('note')}"
        assert d2["prep"]["origin"] == "voice" and d2["prep"]["same_dir"] is True
        assert prep.current(vs.uid, YT) is None
    finally:
        _set_video(vs.uid, orig)


# ---- virtual reset keeps history ----
def test_virtual_reset_keeps_history(vs):
    before = run(db.trades.count_documents({"user_id": vs.uid, "kind": "virtual"}))
    r = vs.post(f"{API}/virtual/reset")
    assert r.status_code == 200 and r.json()["ok"] is True
    after = run(db.trades.count_documents({"user_id": vs.uid, "kind": "virtual"}))
    assert after >= before  # history kept
    s = run(get_settings(vs.uid))
    assert s.get("virtual_reset_at")
    st = vs.get(f"{API}/stats").json()
    assert st["reset_at"] == s["virtual_reset_at"]
    assert "delay" in st and set(st["delay"]) >= {"n", "lag_avg", "impact"}
    old_after_reset = run(db.trades.count_documents({"user_id": vs.uid, "kind": "virtual", "strategy": "fixed",
                                                     "status": "closed", "opened_at": {"$gte": s["virtual_reset_at"]}}))
    assert st["strategies"]["fixed"]["trades"] == old_after_reset
    assert st["strategies"]["fixed"]["balance"] == s["virtual_start_balance"]
    assert len(st["equity"]) == 1 + sum(1 for _ in [])  # only start point when no post-reset trades
    assert isinstance(st["time_stats"], (dict, list))
    if before:
        assert st["time_stats"], "time_stats should still use the last 30 days"


# ---- special speed / delay ----
def mkproj(vs, **kw):
    r = vs.post(f"{API}/special/projects", json={"name": "TEST_iter34", "enabled": False, **kw})
    assert r.status_code == 200, r.text
    PIDS.append(r.json()["id"])
    return run(db.projects.find_one({"id": r.json()["id"]}, {"_id": 0}))


def test_special_stats_speed_and_delay(vs):
    p = mkproj(vs)
    ids = []
    for i, (lag, hyp, res) in enumerate([(6.0, "win", "loss"), (8.0, "loss", "win")]):
        tid = "TEST_sp_" + uuid.uuid4().hex[:8]
        ids.append(tid)
        run(db.trades.insert_one({"id": tid, "user_id": vs.uid, "kind": "special", "project_id": p["id"], "status": "closed",
                                  "result": res, "profit": 9 if res == "win" else -10, "amount": 10, "payout": 90,
                                  "asset": "EURUSD_otc", "direction": "call", "opened_at": datetime.now(timezone.utc).isoformat(),
                                  "latency_ms": 3000, "lat_parts": {"upload_ms": 600, "ai_ms": 2000, "checks_ms": 800, "order_ms": 700},
                                  "delay": {"lag_s": lag, "hyp_result": hyp}}))
    FAKE_TRADES.extend(ids)
    st = vs.get(f"{API}/special/projects/{p['id']}/stats")
    assert st.status_code == 200, st.text
    st = st.json()
    assert st["delay"]["n"] == 2 and st["delay"]["lag_avg"] == 7.0 and st["delay"]["lost"] == 1 and st["delay"]["saved"] == 1
    b = st["speed"]["breakdown"]
    assert b == {"upload_ms": 600, "ai_ms": 2000, "checks_ms": 800, "order_ms": 700}
    titles = [t["title"] for t in st["speed"]["tips"]]
    assert "VPS для браузера" in titles and "Задержка велика" == titles[0]
    for k in ("Передача кадра", "Чтение экрана ИИ", "Фильтры перед входом", "Ответ Pocket Option"):
        assert k in titles


def _patch_vol(monkeypatch, sleep=0):
    async def fake_ind(po, a, b):
        if sleep:
            await asyncio.sleep(sleep)
        return {"bbw": 0.01, "atr": 0.01}

    async def none(*a, **k):
        return None
    monkeypatch.setattr(volatility, "indicators", fake_ind)
    monkeypatch.setattr(special, "main_zone", none)
    monkeypatch.setattr(special, "vol_zone", none)
    monkeypatch.setattr(special, "refresh_threshold", none)


def _new_rows(pid, before):
    rows = run(db.trades.find({"project_id": pid}, {"_id": 0}).to_list(100))
    new = [x for x in rows if x["id"] not in before]
    FAKE_TRADES.extend(x["id"] for x in new)
    return new


def test_copy_trade_lat_parts_delay_parallel(vs, monkeypatch):
    _patch_vol(monkeypatch, sleep=1.0)
    p = mkproj(vs)
    po = TickPO(time.time() - 60, pay=90, pay_sleep=1.0)
    special._po[p["id"]] = po
    captured = time.time() - 0.5
    run(special.copy_trade(vs.uid, p, {"asset": "EURUSD", "otc": True, "direction": "call", "expiry": 3, "amount": 10,
                                       "upload_ms": 300, "ai_ms": 900, "left": 2}, captured, 1000))
    new = _new_rows(p["id"], set())
    assert len(new) == 1
    t = new[0]
    assert t["status"] == "closed", t
    lp = t["lat_parts"]
    assert lp["upload_ms"] == 300 and lp["ai_ms"] == 900
    assert 900 <= lp["checks_ms"] < 1800, f"payout+σ checks not parallel: {lp['checks_ms']}ms"
    assert isinstance(lp["order_ms"], int)
    run(asyncio.sleep(6))
    d = run(db.trades.find_one({"id": t["id"]}, {"_id": 0}))["delay"]
    assert d["lag_s"] > 1.0  # trader opened 1s before frame (left 2 of 3)
    assert "hyp_result" in d or "error" in d, d


def test_copy_trade_payout_skip_still(vs, monkeypatch):
    _patch_vol(monkeypatch)
    p = mkproj(vs)
    p["min_payout"] = 95
    po = TickPO(time.time() - 60, pay=90)
    special._po[p["id"]] = po
    run(special.copy_trade(vs.uid, p, {"asset": "EURUSD", "otc": True, "direction": "call", "expiry": 60, "amount": 10}, time.time(), 1000))
    t = _new_rows(p["id"], set())[0]
    assert t["status"] == "skipped" and t["skip_reason"] == "payout"


def test_gate_voice_prep_then_video_via_process_voice(vs, no_tg):
    """Realistic flow: voice prepares, screen (process_voice origin=video, session path) confirms."""
    orig = [c for c in run(get_settings(vs.uid))["yt_channels"] if c["id"] == YT][0].get("video")
    try:
        _set_video(vs.uid, True)
        prep.PREP.pop((vs.uid, YT), None)
        r = run(engine.process_signal(vs.uid, "EURUSD OTC вниз 1 мин", YT, extra={"origin": "chat"}))
        SIGS.append(r["id"])
        d = _wait_sig(r["id"], lambda d: d["status"] == "prepared")
        assert d["status"] == "prepared" and prep.current(vs.uid, YT)["origin"] == "chat", d
        engine._LAST_OPEN.clear()
        out = run(engine.process_voice(vs.uid, YT, {"kind": "open", "asset": "EURUSD", "otc": True, "direction": "put", "expiry": 60},
                                       time.time(), "[видео] EURUSD OTC вниз $10", origin="video", more={"trader_ts": time.time() - 3}))
        SIGS.extend(o["id"] for o in out)
        print("video out:", [(o["status"], o.get("note")) for o in out])
        opens = [o for o in out if o["status"] == "executing"]
        assert opens, out
        d2 = _wait_sig(opens[0]["id"], lambda d: d.get("prep") is not None or d["status"] in ("ignored", "skipped", "error", "done"))
        print("video sig2:", d2["status"], d2.get("note"), d2.get("prep"), d2.get("trader_ts"))
        assert d2.get("prep") and d2["prep"]["origin"] == "chat" and d2["prep"]["same_dir"] is True
        assert d2.get("trader_ts")
    finally:
        _set_video(vs.uid, orig)


def test_overlap_chain_after_voice_prep(vs, no_tg):
    """video open A -> voice 'перекрытие' (prep only) -> video overlap: overlap must chain to A (the real trade)."""
    orig = [c for c in run(get_settings(vs.uid))["yt_channels"] if c["id"] == YT][0].get("video")
    try:
        _set_video(vs.uid, True)
        prep.PREP.pop((vs.uid, YT), None)
        engine._LAST_OPEN.clear()
        det = {"kind": "open", "asset": "EURUSD", "otc": True, "direction": "call", "expiry": 60}
        a = run(engine.process_voice(vs.uid, YT, det, time.time(), "[видео] A", origin="video", more={"trader_ts": time.time()}))
        SIGS.extend(o["id"] for o in a)
        a_id = [o for o in a if o["status"] == "executing"][0]["id"]
        engine._LAST_OPEN.clear()
        b = run(engine.process_voice(vs.uid, YT, {**det, "overlap": True}, time.time(), "перекрытие вверх", origin="voice"))
        SIGS.extend(o["id"] for o in b)
        engine._LAST_OPEN.clear()
        c = run(engine.process_voice(vs.uid, YT, {**det, "overlap": True}, time.time(), "[видео] overlap", origin="video", more={"trader_ts": time.time()}))
        SIGS.extend(o["id"] for o in c)
        cs = [o for o in c if o.get("parsed")]
        print("A", a_id, "B", [(o["status"], (o.get("parsed") or {}).get("overlap")) for o in b],
              "C", [(o["status"], (o.get("parsed") or {}).get("overlap")) for o in cs])
        assert cs and cs[0]["parsed"]["overlap"]["prev_signal_id"] == a_id, "video overlap chained to prep-only voice signal"
        assert cs[0]["parsed"]["overlap"]["depth"] == 1
    finally:
        _set_video(vs.uid, orig)
