# Iter43: session report, resource monitor, special 'ahead', YT candle_sync, candle check
import os
import uuid
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
ADMIN = {"email": "kftn777@gmail.com", "password": "Stk5zSjnoljyOG"}
GT = -1003659359280


@pytest.fixture(scope="module")
def admin():
    s = requests.Session()
    r = s.post(f"{BASE_URL}/api/auth/login", json=ADMIN)
    if r.status_code != 200:
        pytest.skip("admin login failed")
    return s


@pytest.fixture(scope="module")
def user():
    s = requests.Session()
    em = f"test_iter43_{uuid.uuid4().hex[:8]}@example.com"
    r = s.post(f"{BASE_URL}/api/auth/register", json={"email": em, "password": "Test12345!", "name": "TEST_iter43"})
    if r.status_code not in (200, 201):
        pytest.skip(f"register failed {r.status_code} {r.text[:100]}")
    return s


# --- Session report
class TestSessionReport:
    def test_preview_goodtrade(self, admin):
        r = admin.get(f"{BASE_URL}/api/recon/session/{GT}", timeout=90)
        assert r.status_code == 200, r.text[:300]
        d = r.json()
        assert isinstance(d["parts"], list)
        assert all("goodtrade" in (c["title"] or "").lower() for c in d["channels"])
        assert any(c["id"] == GT for c in d["channels"])
        if d["parts"]:
            joined = "\n".join(d["parts"])
            assert "#1 " in joined
            assert "🧾 Итог сессии" in d["parts"][-1]
        print("parts:", len(d["parts"]))

    def test_preview_unknown(self, admin):
        assert admin.get(f"{BASE_URL}/api/recon/session/123").status_code == 404

    def test_send_unknown(self, admin):
        r = admin.post(f"{BASE_URL}/api/recon/session/123/send")
        # 400 if TG not connected (checked first), 404 for unknown channel
        assert r.status_code in (400, 404), r.text
        print("send unknown:", r.status_code, r.text[:150])

    def test_toggle_setting(self, admin):
        orig = admin.get(f"{BASE_URL}/api/settings").json().get("session_report")
        try:
            assert admin.put(f"{BASE_URL}/api/settings", json={"session_report": False}).status_code == 200
            assert admin.get(f"{BASE_URL}/api/settings").json().get("session_report") is False
            assert admin.get(f"{BASE_URL}/api/recon/session/{GT}", timeout=90).json()["enabled"] is False
        finally:
            admin.put(f"{BASE_URL}/api/settings", json={"session_report": orig is not False})
        assert admin.get(f"{BASE_URL}/api/settings").json().get("session_report") is not False


# --- Resource monitor
class TestResources:
    def test_now(self, admin):
        r = admin.get(f"{BASE_URL}/api/resources/now")
        assert r.status_code == 200
        d = r.json()
        assert isinstance(d, list) and d
        for k in ("cpu_pct", "mem", "mem_limit", "lag_ms", "mongo_ms", "tasks", "disk_used", "rx_bps", "host"):
            assert k in d[0], k

    @pytest.mark.parametrize("h", [1, 6, 24, 168])
    def test_history(self, admin, h):
        r = admin.get(f"{BASE_URL}/api/resources/history", params={"hours": h})
        assert r.status_code == 200
        d = r.json()
        assert isinstance(d["points"], list)
        if d["points"]:
            p = d["points"][0]
            for k in ("t", "cpu", "mem_mb", "lag", "net_kbps"):
                assert k in p
            assert len(d["points"]) <= 320

    def test_recommend(self, admin):
        d = admin.get(f"{BASE_URL}/api/resources/recommend").json()
        assert "notes" in d and d["notes"]
        if d.get("samples", 0) >= 4 and "vcpu" in d:
            assert d["vcpu"] >= 3 and d["ram_gb"] in [2, 4, 8, 16, 32, 64] and d["disk_gb"] >= 40 and d["net_mbps"] >= 100
        print(d)

    def test_stalls(self, admin):
        d = admin.get(f"{BASE_URL}/api/resources/stalls").json()
        assert "items" in d and isinstance(d["items"], list)

    @pytest.mark.parametrize("path", ["now", "history?hours=1", "recommend", "stalls"])
    def test_non_admin_403(self, user, path):
        assert user.get(f"{BASE_URL}/api/resources/{path}").status_code == 403


# --- Special project 'ahead'
class TestSpecialAhead:
    def test_ahead_toggle_and_audio(self, admin):
        # use own TEST_ project (PUT is a full replace, never touch the user's project)
        base = {"name": "TEST_iter43_ahead", "enabled": True, "ahead": False}
        r = admin.post(f"{BASE_URL}/api/special/projects", json=base)
        assert r.status_code == 200, r.text
        pid = r.json()["id"]
        try:
            assert r.json().get("ahead") is False
            r = admin.post(f"{BASE_URL}/api/special/projects/{pid}/audio", files={"file": ("a.webm", b"x" * 100, "audio/webm")})
            assert r.status_code == 400, r.text
            assert admin.put(f"{BASE_URL}/api/special/projects/{pid}", json={**base, "ahead": True}).status_code == 200
            g = admin.get(f"{BASE_URL}/api/special/projects").json()
            assert next(x for x in g if x["id"] == pid).get("ahead") is True
            r = admin.post(f"{BASE_URL}/api/special/projects/{pid}/audio", files={"file": ("a.webm", b"x" * 100, "audio/webm")})
            assert r.status_code == 200 and r.json() == {"text": ""}, r.text
        finally:
            admin.delete(f"{BASE_URL}/api/special/projects/{pid}")
        g = admin.get(f"{BASE_URL}/api/special/projects").json()
        assert all(x["id"] != pid for x in g)


# --- YouTube candle_sync ("signal ahead")
class TestYtAhead:
    def test_candle_sync_persist(self, admin):
        chans = admin.get(f"{BASE_URL}/api/youtube/channels").json()
        if not chans:
            pytest.skip("no yt channels")
        c = chans[0]
        orig = c.get("candle_sync")
        body = lambda v: {"channels": [{**x, **({"candle_sync": v} if x["id"] == c["id"] else {})} for x in chans]}  # noqa
        try:
            r = admin.put(f"{BASE_URL}/api/youtube/channels", json=body(True))
            assert r.status_code == 200, r.text[:300]
            g = admin.get(f"{BASE_URL}/api/youtube/channels").json()
            assert next(x for x in g if x["id"] == c["id"]).get("candle_sync") is True
            assert len(g) == len(chans)
        finally:
            admin.put(f"{BASE_URL}/api/youtube/channels", json=body(bool(orig)))
        g = admin.get(f"{BASE_URL}/api/youtube/channels").json()
        assert bool(next(x for x in g if x["id"] == c["id"]).get("candle_sync")) == bool(orig)


# --- Candle check
class TestCandleCheck:
    def test_run(self, admin):
        r = admin.post(f"{BASE_URL}/api/candle-check/run", timeout=120)
        assert r.status_code == 200, r.text[:300]
        d = r.json()
        assert "checked" in d
        print(d)

    def test_summary(self, admin):
        d = admin.get(f"{BASE_URL}/api/candle-check/summary").json()
        assert isinstance(d, dict)
        for k, v in d.items():
            assert {"checked", "agree", "rate"} <= set(v)
            assert v["agree"] <= v["checked"]
        print(d)

    def test_summary_channel(self, admin):
        r = admin.get(f"{BASE_URL}/api/candle-check/summary", params={"channel_id": str(GT)})
        assert r.status_code == 200

    def test_stats_detail(self, admin):
        r = admin.get(f"{BASE_URL}/api/stats/detail", params={"channel_id": GT, "days": 7}, timeout=60)
        assert r.status_code == 200, r.text[:300]
        d = r.json()
        assert isinstance(d["history"], list)
        assert all(h["mark"] in ("ok", "bad", "nodata", "none") for h in d["history"])
        ch = d["checks"]
        assert {"checked", "agree", "total", "candle_wr"} <= set(ch)
        assert ch["agree"] <= ch["checked"] <= ch["total"]
        print(ch, len(d["history"]))
