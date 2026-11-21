# Iteration 32: watch.py (SSID health/forecast, diag alerts dedupe, morning advice, chart PNG/photos),
# /api/status ssid_health, PUT /settings SSID lifetime, /reports/charts-now, special payout_auto/payout-tune/chart/ssid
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


from db import db, get_settings, update_settings, iso  # noqa: E402
import watch  # noqa: E402
import special  # noqa: E402

FAKE_TRADES = []
KEYS = ("po_ssid_demo", "po_ssid_real", "po_ssid_meta", "po_ssid_lifetimes", "diag_alerted", "morning_advice", "advice_hour",
        "charts_every_h", "last_charts_at", "po_autoconnect", "auto_trade")


def login(email, pw):
    x = requests.Session()
    r = x.post(f"{BASE_URL}/api/auth/login", json={"email": email, "password": pw})
    if r.status_code != 200:
        pytest.skip(f"login failed {email}")
    x.uid = x.get(f"{BASE_URL}/api/auth/me").json()["user_id"]
    return x


@pytest.fixture(scope="module")
def vs():
    x = login("voicetest1@example.com", "Voice12345")
    orig = run(db.settings.find_one({"_id": x.uid}, {"_id": 0, **{k: 1 for k in KEYS}})) or {}
    yield x
    unset = {k: "" for k in KEYS if k not in orig}
    upd = {"$set": orig} if orig else {}
    if unset:
        upd["$unset"] = unset
    if upd:
        run(db.settings.update_one({"_id": x.uid}, upd))
    if FAKE_TRADES:
        run(db.trades.delete_many({"id": {"$in": FAKE_TRADES}}))


@pytest.fixture(scope="module")
def proj(vs):
    r = vs.post(f"{BASE_URL}/api/special/projects", json={"name": "TEST_iter32", "enabled": False, "min_payout": 80, "payout_auto": True})
    assert r.status_code == 200, r.text
    p = r.json()
    yield p
    vs.delete(f"{BASE_URL}/api/special/projects/{p['id']}")


# ---- ssid_view unit ----
def test_ssid_view_levels():
    t = datetime.now(timezone.utc)
    s = {"po_ssid_demo": "a", "po_ssid_real": "b",
         "po_ssid_meta": {"demo": {"saved_at": (t - timedelta(hours=20)).isoformat(), "fails": 0},
                          "real": {"saved_at": (t - timedelta(hours=1)).isoformat(), "fails": 2, "error": "dead"}},
         "po_ssid_lifetimes": {"demo": [24, 30, 26], "real": [100]}}
    v = watch.ssid_view(s)
    assert v["demo"]["life_h"] == 26 and v["demo"]["samples"] == 3
    assert 5 < v["demo"]["left_h"] < 7 and v["demo"]["level"] == "soon"
    assert v["real"]["level"] == "bad" and v["real"]["error"] == "dead"
    s["po_ssid_meta"]["demo"]["saved_at"] = (t - timedelta(hours=2)).isoformat()
    assert watch.ssid_view(s)["demo"]["level"] == "ok"
    assert watch.ssid_view({"po_ssid_demo": "a"})["demo"]["level"] == "ok"
    assert "real" not in watch.ssid_view({"po_ssid_demo": "a"})


def test_on_ssid_saved_unit():
    t = datetime.now(timezone.utc)
    s = {"po_ssid_demo": "old", "po_ssid_meta": {"demo": {"saved_at": (t - timedelta(hours=30)).isoformat(),
                                                          "first_fail_at": (t - timedelta(hours=5)).isoformat(), "fails": 3}},
         "po_ssid_lifetimes": {"demo": [10]}}
    ex = watch.on_ssid_saved(s, {"po_ssid_demo": "new"})
    assert ex["po_ssid_meta"]["demo"]["fails"] == 0
    assert ex["po_ssid_lifetimes"]["demo"] == [10, 25.0]
    assert watch.on_ssid_saved(s, {"po_ssid_demo": "old"}) == {}
    s2 = {"po_ssid_demo": "old", "po_ssid_meta": {"demo": {"saved_at": (t - timedelta(hours=30)).isoformat(), "fails": 0}}}
    assert watch.on_ssid_saved(s2, {"po_ssid_demo": "new"})["po_ssid_lifetimes"] == {}


# ---- PUT /settings + GET /status ssid_health ----
def test_put_ssid_resets_meta_and_appends_lifetime(vs):
    t = datetime.now(timezone.utc)
    run(update_settings(vs.uid, {"po_ssid_demo": "TEST_old_ssid", "po_autoconnect": False, "auto_trade": False,
                                 "po_ssid_meta": {"demo": {"saved_at": (t - timedelta(hours=40)).isoformat(),
                                                           "first_fail_at": (t - timedelta(hours=4)).isoformat(), "fails": 2,
                                                           "checked_at": t.isoformat()}},
                                 "po_ssid_lifetimes": {"demo": [20]}}))
    r = vs.put(f"{BASE_URL}/api/settings", json={"po_ssid_demo": "TEST_new_ssid_iter32"})
    assert r.status_code == 200, r.text
    s = run(get_settings(vs.uid))
    assert s["po_ssid_meta"]["demo"]["fails"] == 0
    assert "first_fail_at" not in s["po_ssid_meta"]["demo"]
    assert (t - datetime.fromisoformat(s["po_ssid_meta"]["demo"]["saved_at"])).total_seconds() < 120
    assert s["po_ssid_lifetimes"]["demo"] == [20, 36.0]
    st = vs.get(f"{BASE_URL}/api/status").json()
    h = st["ssid_health"]["demo"]
    for k in ("age_h", "life_h", "left_h", "samples", "checked_at", "fails", "error", "level"):
        assert k in h
    assert h["samples"] == 2 and h["life_h"] == 28.0 and h["level"] == "ok"


# ---- diag_alert dedupe ----
def test_diag_alert_dedupe_and_ok(vs, monkeypatch):
    sent = []

    async def fake(uid, text):
        sent.append(text)
    monkeypatch.setattr(watch, "send_tg", fake)
    run(update_settings(vs.uid, {"diag_alerted": {}}))
    chk = {"key": "TEST_k", "title": "Тест", "detail": "сломано", "hint": "почините"}
    run(watch.diag_alert(vs.uid, chk, "Бот не может."))
    run(watch.diag_alert(vs.uid, chk, "Бот не может."))
    assert len(sent) == 1 and "🩺" in sent[0] and "почините" in sent[0]
    run(watch.diag_alert(vs.uid, {**chk, "key": "TEST_k2"}, "x"))
    assert len(sent) == 2
    s = run(get_settings(vs.uid))
    run(watch.diag_ok(vs.uid, "TEST_k", s))
    assert "TEST_k" not in run(get_settings(vs.uid))["diag_alerted"]
    run(watch.diag_alert(vs.uid, chk, "again"))
    assert len(sent) == 3


# ---- charts ----
def test_png_renders():
    eq = [{"n": i, "copy": i * 0.5, "reverse": -i * 0.3, "vr": (i % 5) / 2, "vz": i % 3 == 0, "vres": "loss" if i % 2 else "win"} for i in range(30)]
    png = watch._png("TEST", eq, {"copy": ("Копия", "#00E676"), "reverse": ("Разворот", "#38bdf8")})
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 5000


def test_charts_now_requires_tg(vs):
    r = vs.post(f"{BASE_URL}/api/reports/charts-now")
    assert r.status_code in (400, 200), r.text
    if r.status_code == 400:
        assert r.json()["detail"] == "Telegram не подключён"


def test_send_charts_counts(vs, proj, monkeypatch):
    t0 = datetime(2025, 6, 1, 8, tzinfo=timezone.utc)
    docs = []
    for i in range(5):
        tid = f"TEST_iter32c_{uuid.uuid4().hex[:8]}"
        FAKE_TRADES.append(tid)
        docs.append({"id": tid, "user_id": vs.uid, "kind": "special", "project_id": proj["id"], "status": "closed", "asset": "EURUSD",
                     "opened_at": (t0 + timedelta(minutes=i)).isoformat(), "closed_at": (t0 + timedelta(minutes=i, seconds=60)).isoformat(),
                     "result": "win" if i % 2 else "loss", "profit": 0.9 if i % 2 else -1.0, "payout": 90, "amount": 1,
                     "mirror": {"direction": "put", "result": "loss" if i % 2 else "win", "profit": -1.0 if i % 2 else 0.9}})
    run(db.trades.insert_many([dict(d) for d in docs]))
    calls = []

    async def fake(uid, png, cap):
        calls.append(cap)
        return True
    monkeypatch.setattr(watch, "send_photo", fake)
    n = run(watch.send_charts(vs.uid))
    assert n == len(calls) and any("TEST_iter32" in c for c in calls)


# ---- special endpoints ----
def test_chart_endpoint(vs, proj):
    d = vs.get(f"{BASE_URL}/api/special/projects/{proj['id']}/chart").json()
    assert "equity" in d and "vol_link" in d
    assert d["equity"][0] == {"n": 0, "copy": 0.0, "reverse": 0.0}
    assert len(d["equity"]) >= 6
    last = d["equity"][-1]
    assert last["copy"] == round(0.9 * 2 - 3, 2) and last["reverse"] == round(-2 + 0.9 * 3, 2)


def test_put_payout_auto_and_tune_null(vs, proj):
    body = {"name": "TEST_iter32", "enabled": False, "min_payout": 77, "payout_auto": False}
    r = vs.put(f"{BASE_URL}/api/special/projects/{proj['id']}", json=body)
    assert r.status_code == 200 and r.json()["payout_auto"] is False and r.json()["min_payout"] == 77
    r = vs.post(f"{BASE_URL}/api/special/projects/{proj['id']}/payout-tune")
    assert r.status_code == 200 and r.json()["payout_rec"] is None and r.json()["min_payout"] == 77


def test_tune_payout_unit():
    t0 = datetime(2025, 6, 1, 8, tzinfo=timezone.utc)
    rows = []
    for i in range(60):
        hi = i % 2 == 0
        res = ("win" if i % 6 else "loss") if hi else ("loss" if i % 5 else "win")
        rows.append({"opened_at": (t0 + timedelta(minutes=i)).isoformat(), "payout": 90 if hi else 70, "result": res,
                     "profit": (0.9 if hi else 0.7) if res == "win" else -1.0})
    rec = special.tune_payout(rows, 0)
    assert rec and rec["thr"] > 70 and rec["profit"] > rec["base_profit"] and rec["n"] == 60
    assert special.tune_payout(rows[:10], 80) is None


def test_autotune_writes_min_payout(vs, proj):
    t0 = datetime(2025, 6, 2, 8, tzinfo=timezone.utc)
    docs = []
    for i in range(60):
        hi = i % 2 == 0
        res = ("win" if i % 6 else "loss") if hi else ("loss" if i % 5 else "win")
        tid = f"TEST_iter32p_{uuid.uuid4().hex[:8]}"
        FAKE_TRADES.append(tid)
        docs.append({"id": tid, "user_id": vs.uid, "kind": "special", "project_id": proj["id"], "status": "closed", "asset": "EURUSD",
                     "opened_at": (t0 + timedelta(minutes=i)).isoformat(), "closed_at": (t0 + timedelta(minutes=i, seconds=60)).isoformat(),
                     "payout": 90 if hi else 70, "result": res, "profit": (0.9 if hi else 0.7) if res == "win" else -1.0, "amount": 1})
    run(db.trades.insert_many([dict(d) for d in docs]))
    # manual mode: rec computed, min_payout unchanged
    r = vs.post(f"{BASE_URL}/api/special/projects/{proj['id']}/payout-tune").json()
    assert r["payout_rec"] is not None and r["min_payout"] == 77
    # auto mode: min_payout follows rec
    vs.put(f"{BASE_URL}/api/special/projects/{proj['id']}", json={"name": "TEST_iter32", "enabled": False, "min_payout": 0, "payout_auto": True})
    r = vs.post(f"{BASE_URL}/api/special/projects/{proj['id']}/payout-tune").json()
    assert r["payout_auto"] is True and r["min_payout"] == r["payout_rec"]["thr"] and r["payout_rec"]["thr"] > 70


def test_project_ssid(vs, proj):
    r = vs.post(f"{BASE_URL}/api/special/projects/{proj['id']}/ssid", json={"account": "demo", "ssid": "TEST_xyz"})
    assert r.status_code == 200 and r.json()["has_ssid_demo"] is True and r.json()["has_ssid_real"] is False
    assert "ssid_demo" not in r.json()
    lst = vs.get(f"{BASE_URL}/api/special/projects").json()
    me = next(p for p in lst if p["id"] == proj["id"])
    assert me["has_ssid_demo"] is True and "ssid_demo" not in me
    r = vs.post(f"{BASE_URL}/api/special/projects/{proj['id']}/ssid", json={"account": "demo", "ssid": ""})
    assert r.json()["has_ssid_demo"] is False
    assert vs.post(f"{BASE_URL}/api/special/projects/{proj['id']}/ssid", json={"account": "x", "ssid": "a"}).status_code == 422


def test_other_user_cannot_access_project(proj):
    adm = login("kftn777@gmail.com", "Stk5zSjnoljyOG")
    assert adm.get(f"{BASE_URL}/api/special/projects/{proj['id']}/chart").status_code == 404
    assert adm.post(f"{BASE_URL}/api/special/projects/{proj['id']}/ssid", json={"account": "demo", "ssid": "x"}).status_code == 404


# ---- settings fields ----
def test_bot_settings_persist(vs):
    r = vs.put(f"{BASE_URL}/api/settings", json={"morning_advice": False, "advice_hour": 9, "charts_every_h": 6})
    assert r.status_code == 200
    s = vs.get(f"{BASE_URL}/api/settings").json()
    assert s["morning_advice"] is False and s["advice_hour"] == 9 and s["charts_every_h"] == 6
    assert vs.put(f"{BASE_URL}/api/settings", json={"advice_hour": 25}).status_code == 422
    assert vs.put(f"{BASE_URL}/api/settings", json={"charts_every_h": 100}).status_code == 422


# ---- morning advice (real LLM) ----
def test_morning_advice(vs):
    s = run(get_settings(vs.uid))
    txt = run(watch.morning_advice(vs.uid, s))
    assert txt.startswith("☀️ Совет ИИ") and len(txt) > 40
    print(txt[:400])
