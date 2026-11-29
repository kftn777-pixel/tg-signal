# Iteration 40: Recon (сверка) module — /api/recon endpoints, job flow, candle-sync toggle, unit tests of build_trades/candle_result/summarize,
# regression of PUT /api/settings rejecting sessionToken-shaped po_ssid_demo
import os
import sys
import time
from zoneinfo import ZoneInfo
import pytest
import requests

sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv  # noqa: E402
load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
import recon  # noqa: E402

EMAIL, PWD = "kftn777@gmail.com", "Stk5zSjnoljyOG"
GT = -1003659359280


@pytest.fixture(scope="module")
def s():
    ss = requests.Session()
    r = ss.post(f"{API}/auth/login", json={"email": EMAIL, "password": PWD})
    if r.status_code != 200:
        pytest.skip(f"login failed {r.status_code}")
    return ss


# --- auth / channels list
def test_unauth_401():
    for m, p in (("get", "/recon/channels"), ("get", f"/recon/{GT}"), ("post", f"/recon/{GT}/load"), ("put", f"/recon/{GT}/candle-sync")):
        r = getattr(requests, m)(f"{API}{p}", json={"days": 3, "on": True})
        assert r.status_code == 401, (p, r.status_code)


def test_channels_list(s):
    r = s.get(f"{API}/recon/channels")
    assert r.status_code == 200
    rows = r.json()
    assert isinstance(rows, list) and rows
    gt = next((c for c in rows if c["id"] == GT), None)
    assert gt, [c["title"] for c in rows]
    assert "goodtrade" in (gt["title"] or "").lower()
    for k in ("parse_mode", "candle_sync", "summary", "job"):
        assert k in gt
    print("GT", gt["parse_mode"], gt["candle_sync"], (gt["summary"] or {}).get("trades"))


# --- validation / 404
@pytest.mark.parametrize("days", [0, 61, -1])
def test_load_days_422(s, days):
    assert s.post(f"{API}/recon/{GT}/load", json={"days": days}).status_code == 422
    assert s.post(f"{API}/recon/{GT}/rebuild", json={"days": days}).status_code == 422


def test_unknown_channel_404(s):
    assert s.post(f"{API}/recon/123/load", json={"days": 3}).status_code == 404
    assert s.post(f"{API}/recon/123/rebuild", json={"days": 3}).status_code == 404
    assert s.put(f"{API}/recon/123/candle-sync", json={"on": True}).status_code == 404
    r = s.get(f"{API}/recon/123")
    print("GET unknown", r.status_code, r.text[:120])


# --- rebuild + detail
def test_rebuild_and_detail(s):
    t0 = time.time()
    r = s.post(f"{API}/recon/{GT}/rebuild", json={"days": 7}, timeout=120)
    print("rebuild took", round(time.time() - t0, 1))
    assert r.status_code == 200, r.text[:300]
    sm = r.json()
    for k in ("trades", "trader_wr", "report_agree", "coverage", "exact", "late", "against", "missed", "hours", "pairs", "candles_src", "days"):
        assert k in sm, k
    assert sm["days"] == 7
    print("summary", {k: sm[k] for k in ("trades", "checked", "trader_wr", "report_agree", "coverage", "our_n", "exact", "late", "against", "missed", "candles_src", "no_pair")})
    d = s.get(f"{API}/recon/{GT}").json()
    assert d["summary"]["built_at"] == sm["built_at"]
    tr = d["trades"]
    assert isinstance(tr, list)
    if tr:
        assert tr[0]["ts"] >= tr[-1]["ts"]  # newest first
        for t in tr[:50]:
            assert t["match"] in ("ok", "late", "against", "missed", "our_only")
            assert t.get("candle") in (None, "win", "loss", "draw")
        print("sample", {k: tr[0].get(k) for k in ("ts", "po_asset", "pair_src", "direction", "candle", "reported", "late_s", "match", "why")})


# --- load job flow
def test_load_job(s):
    r = s.post(f"{API}/recon/{GT}/load", json={"days": 3})
    assert r.status_code == 200
    assert "stage" in r.json()
    job = None
    for _ in range(40):
        time.sleep(3)
        job = s.get(f"{API}/recon/{GT}").json()["job"]
        if job and job.get("done"):
            break
    print("job", job)
    assert job and job["done"] and job["stage"] == "готово", job
    assert not job.get("error")
    assert s.get(f"{API}/recon/{GT}").json()["summary"]["days"] == 3


# --- candle-sync toggle persists (leave ON)
def test_candle_sync_toggle(s):
    try:
        r = s.put(f"{API}/recon/{GT}/candle-sync", json={"on": False})
        assert r.status_code == 200 and r.json()["candle_sync"] is False
        gt = next(c for c in s.get(f"{API}/recon/channels").json() if c["id"] == GT)
        assert gt["candle_sync"] is False
    finally:
        r = s.put(f"{API}/recon/{GT}/candle-sync", json={"on": True})
        assert r.status_code == 200
    gt = next(c for c in s.get(f"{API}/recon/channels").json() if c["id"] == GT)
    assert gt["candle_sync"] is True
    assert s.put(f"{API}/recon/{GT}/candle-sync", json={}).status_code == 422


# --- regression: sessionToken-shaped SSID rejected
def test_settings_session_token_ssid_400(s):
    bad = '42["auth",{"sessionToken":"abc123def456","uid":"123","lang":"ru","currentUrl":"cabinet","isChart":1}]'
    r = s.put(f"{API}/settings", json={"po_ssid_demo": bad})
    print("ssid", r.status_code, r.text[:200])
    assert r.status_code == 400
    det = r.json().get("detail", "")
    assert any("\u0400" <= ch <= "\u04FF" for ch in det)


# --- unit: candle_result / build_trades / summarize
def test_candle_result():
    cs = {0: (1.0, 1.1), 60: (1.1, 1.05), 120: (1.05, 1.2)}
    assert recon.candle_result(cs, "call", 0, 60)[0] == "win"
    assert recon.candle_result(cs, "put", 0, 60)[0] == "loss"
    assert recon.candle_result(cs, "call", 0, 180) == ("win", 1.0, 1.2)
    assert recon.candle_result(cs, "call", 60, 60)[0] == "loss"
    assert recon.candle_result(cs, "call", 600, 60) == (None, None, None)
    assert recon.candle_result({0: (1.0, 1.0)}, "call", 0, 60)[0] == "draw"


def test_build_trades_parsed_and_summary():
    tz = ZoneInfo("Europe/Moscow")
    msgs = [{"msg_id": 1, "date": "2026-11-10T09:59:30+00:00", "text": "EUR/USD вверх 13:00",
             "parsed": {"is_signal": True, "asset": "EURUSD", "direction": "call", "entry_time": "13:00", "expiry_seconds": 60}}]
    tr = recon.build_trades(msgs, tz, session=False)
    assert len(tr) == 1
    t = tr[0]
    assert t["asset"] == "EURUSD" and t["direction"] == "call"
    assert t["ts"] == int(__import__("datetime").datetime(2026, 11, 10, 10, 0, tzinfo=ZoneInfo("UTC")).timestamp())
    assert t["late_s"] == -30
    t.update(candle="win", match="missed")
    sm = recon.summarize(tr, tz)
    assert sm["trades"] == 1 and sm["trader_wr"] == 100.0 and sm["missed"] == 1 and sm["coverage"] == 0.0
