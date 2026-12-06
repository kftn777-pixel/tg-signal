"""Regression tests for SIGNAL//TRADER (Telegram signals -> Pocket Option bot)."""
import os
import time
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
SECRETS = ["tg_api_hash", "tg_session", "po_ssid_demo", "po_ssid_real"]
NUMS = ["strategy", "fixed_amount", "percent", "mg_base", "mg_multiplier", "mg_max_steps",
        "max_trades_per_day", "max_daily_loss", "default_expiry", "signal_tz", "virtual_payout"]


@pytest.fixture(scope="module")
def s():
    ses = requests.Session()
    ses.headers.update({"Content-Type": "application/json"})
    return ses


def wait_signal(s, sig_id, statuses, timeout=120):
    end = time.time() + timeout
    while time.time() < end:
        for x in s.get(f"{API}/signals?limit=200").json():
            if x["id"] == sig_id and x["status"] in statuses:
                return x
        time.sleep(3)
    return None


# Health / status / secrets
class TestBasics:
    def test_root(self, s):
        r = s.get(f"{API}/")
        assert r.status_code == 200 and r.json()["message"] == "ok"

    def test_status_shape(self, s):
        d = s.get(f"{API}/status").json()
        assert "telegram" in d and "pocket" in d
        assert isinstance(d["auto_trade"], bool)
        assert d["pocket"]["account"] in ("demo", "real")

    def test_settings_no_secrets(self, s):
        d = s.get(f"{API}/settings").json()
        for k in SECRETS:
            assert k not in d
            assert isinstance(d[f"has_{k}"], bool)
        assert "_id" not in d


# Settings, auto-trade, validation, Pocket/Telegram error paths (stateful, restores originals)
class TestSettings:
    def test_settings_put_get_and_restore(self, s):
        orig = s.get(f"{API}/settings").json()
        try:
            body = {"strategy": "martingale", "fixed_amount": 7, "percent": 2.5, "mg_base": 2,
                    "mg_multiplier": 2.5, "mg_max_steps": 4, "default_expiry": 120, "virtual_payout": 80}
            r = s.put(f"{API}/settings", json=body)
            assert r.status_code == 200
            for k, v in body.items():
                assert r.json()[k] == v
            g = s.get(f"{API}/settings").json()
            for k, v in body.items():
                assert g[k] == v
            assert s.get(f"{API}/status").json()["strategy"] == "martingale"
        finally:
            s.put(f"{API}/settings", json={k: orig[k] for k in NUMS})
        assert s.get(f"{API}/settings").json()["strategy"] == orig["strategy"]

    def test_invalid_strategy(self, s):
        assert s.put(f"{API}/settings", json={"strategy": "yolo"}).status_code == 400

    def test_invalid_percent(self, s):
        assert s.put(f"{API}/settings", json={"percent": 150}).status_code == 422
        assert s.put(f"{API}/settings", json={"fixed_amount": 0}).status_code == 422

    def test_auto_trade_toggle(self, s):
        orig = s.get(f"{API}/status").json()["auto_trade"]
        try:
            r = s.post(f"{API}/bot/auto-trade", json={"enabled": True})
            assert r.status_code == 200 and r.json()["auto_trade"] is True
            assert s.get(f"{API}/status").json()["auto_trade"] is True
            r = s.post(f"{API}/bot/auto-trade", json={"enabled": False})
            assert r.json()["auto_trade"] is False
            assert s.get(f"{API}/status").json()["auto_trade"] is False
        finally:
            s.post(f"{API}/bot/auto-trade", json={"enabled": orig})

    def test_pocket_connect_invalid_account(self, s):
        assert s.post(f"{API}/pocket/connect", json={"account": "foo"}).status_code == 400

    def test_pocket_connect_fake_ssid(self, s):
        if s.get(f"{API}/settings").json()["has_po_ssid_real"]:
            pytest.skip("real SSID present - not overwriting user data")
        r = s.put(f"{API}/settings", json={"po_ssid_real": "TEST_fake_ssid"})
        assert r.status_code == 200 and r.json()["has_po_ssid_real"] is True
        assert "po_ssid_real" not in r.json()
        try:
            r = s.post(f"{API}/pocket/connect", json={"account": "real"}, timeout=90)
            print("connect fake:", r.status_code, r.text[:300])
            assert r.status_code == 400
            assert "detail" in r.json()
            st = s.get(f"{API}/status").json()["pocket"]
            assert st["connected"] is False
        finally:
            s.put(f"{API}/settings", json={"po_ssid_real": ""})
        assert s.get(f"{API}/settings").json()["has_po_ssid_real"] is False

    def test_pocket_connect_without_ssid(self, s):
        if s.get(f"{API}/settings").json()["has_po_ssid_real"]:
            pytest.skip("real SSID present")
        r = s.post(f"{API}/pocket/connect", json={"account": "real"})
        assert r.status_code == 400

    def test_tg_send_code_invalid(self, s):
        r = s.post(f"{API}/telegram/send-code", json={"api_id": "123", "api_hash": "TEST_bad", "phone": "+70000000000"}, timeout=60)
        print("tg:", r.status_code, r.text[:300])
        assert r.status_code == 400
        r = s.post(f"{API}/telegram/send-code", json={"api_id": "abc", "api_hash": "x", "phone": "+7"}, timeout=60)
        assert r.status_code == 400

    def test_tg_dialogs_unauthorized(self, s):
        assert s.get(f"{API}/telegram/dialogs").status_code == 400

    def test_tg_verify_without_pending(self, s):
        r = s.post(f"{API}/telegram/verify", json={"code": "1"})
        assert r.status_code == 400


# Signal parsing + virtual trades
class TestSignals:
    def test_empty_signal_422(self, s):
        assert s.post(f"{API}/signals/test", json={"text": ""}).status_code == 422

    def test_non_signal(self, s):
        r = s.post(f"{API}/signals/test", json={"text": "TEST_ Всем привет, сегодня отличный день"}, timeout=60)
        assert r.status_code == 200
        d = r.json()
        assert d["status"] == "ignored" and d["parsed"]["is_signal"] is False
        sig = wait_signal(s, d["id"], ["ignored"], 10)
        assert sig and sig["note"] == "Не сигнал"

    def test_forex_otc_signal_parse(self, s):
        r = s.post(f"{API}/signals/test", json={"text": "EUR/USD OTC ⬆️ ВВЕРХ 1 мин"}, timeout=60)
        d = r.json()
        assert r.status_code == 200 and d["status"] == "executing"
        p = d["parsed"]
        assert p["po_asset"] == "EURUSD_otc" and p["direction"] == "call" and p["expiry_seconds"] == 60

    def test_crypto_signal_virtual_settlement(self, s):
        r = s.post(f"{API}/signals/test", json={"text": "BTC/USD 🔽 PUT M1"}, timeout=60)
        d = r.json()
        assert d["parsed"]["po_asset"] == "BTCUSD" and d["parsed"]["direction"] == "put"
        time.sleep(4)
        vt = [t for t in s.get(f"{API}/trades?kind=virtual&limit=500").json() if t["signal_id"] == d["id"]]
        assert sorted(t["strategy"] for t in vt) == ["fixed", "fixed_mg", "martingale", "percent", "percent_mg"]
        assert all(t["status"] == "open" and t["open_price"] for t in vt)
        sig = wait_signal(s, d["id"], ["done", "error"], 110)
        assert sig and sig["status"] == "done", sig
        auto = s.get(f"{API}/status").json()["auto_trade"]
        assert ("автоторговля выключена" in sig["note"]) if not auto else ("не подключен" in sig["note"])
        vt = [t for t in s.get(f"{API}/trades?kind=virtual&limit=500").json() if t["signal_id"] == d["id"]]
        for t in vt:
            assert t["status"] == "closed", t
            assert t["result"] in ("win", "loss", "draw")
            assert t["balance_after"] is not None
            print(t["strategy"], t["result"], t["open_price"], t["close_price"], t["profit"])
        pocket = [t for t in s.get(f"{API}/trades?kind=pocket&limit=500").json() if t["signal_id"] == d["id"]]
        assert pocket == []
        st = s.get(f"{API}/stats").json()
        assert len(st["equity"]) >= 2
        for k in ("fixed", "percent", "martingale", "fixed_mg", "percent_mg"):
            assert k in st["strategies"]

    def test_trades_filter(self, s):
        for kind in ("virtual", "pocket"):
            rows = s.get(f"{API}/trades?kind={kind}").json()
            assert all(r["kind"] == kind for r in rows)
        assert s.get(f"{API}/signals?limit=0").status_code == 422
