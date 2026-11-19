# Iteration 9: YouTube channels, ratings/recommended, support chat & feedback, 50k virtual start
import os
import time
import uuid
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
ADMIN = ("kftn777@gmail.com", "Stk5zSjnoljyOG")
CREATED = []  # user_ids for cleanup (done outside via mongo by id)


def _register():
    s = requests.Session()
    email = f"test_iter9_{uuid.uuid4().hex[:8]}@example.com"
    r = s.post(f"{API}/auth/register", json={"email": email, "password": "test1234", "name": "TEST_iter9"})
    assert r.status_code == 200, r.text
    CREATED.append(r.json().get("user_id"))
    s.email = email
    return s


@pytest.fixture(scope="module")
def user():
    s = _register()
    yield s
    with open("/tmp/iter9_users.txt", "a") as f:
        for u in CREATED:
            f.write(f"{u}\n")


@pytest.fixture(scope="module")
def admin():
    s = requests.Session()
    r = s.post(f"{API}/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]})
    if r.status_code != 200:
        pytest.skip("admin login failed")
    return s


# Virtual start balance
class TestVirtual:
    def test_start_50000(self, user):
        st = user.get(f"{API}/stats").json()
        assert st["start_balance"] == 50000
        for k, v in st["strategies"].items():
            assert v["balance"] == 50000, k

    def test_reset_50000(self, user):
        assert user.post(f"{API}/virtual/reset").status_code == 200
        st = user.get(f"{API}/stats").json()
        assert all(v["balance"] == 50000 for v in st["strategies"].values())


# YouTube channels CRUD
class TestYouTube:
    def test_add_handle(self, user):
        r = user.post(f"{API}/youtube/channels/add", json={"link": "@LofiGirl"}, timeout=40)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["added"]["id"].startswith("yt:UC")
        assert "lofi" in d["added"]["title"].lower()

    def test_add_watch_link(self, user):
        r = user.post(f"{API}/youtube/channels/add", json={"link": "https://www.youtube.com/watch?v=XQe-oIb_KCY"}, timeout=40)
        assert r.status_code == 200, r.text
        print("watch title:", r.json()["added"]["title"])

    def test_invalid_link(self, user):
        r = user.post(f"{API}/youtube/channels/add", json={"link": "https://www.youtube.com/@this_channel_doesnt_exist_zz9q8"}, timeout=40)
        assert r.status_code == 400
        assert "YouTube" in r.json()["detail"]

    def test_list_and_toggles_persist(self, user):
        lst = user.get(f"{API}/youtube/channels").json()
        assert len(lst) == 2
        for c in lst:
            assert "live" in c and "messages" in c
        body = [{"id": c["id"], "title": c["title"], "url": c["url"], "real": False, "mult": 2.5, "chat_all": True} for c in lst]
        r = user.put(f"{API}/youtube/channels", json={"channels": body})
        assert r.status_code == 200
        lst2 = user.get(f"{API}/youtube/channels").json()
        assert all(c["real"] is False and c["mult"] == 2.5 and c["chat_all"] is True for c in lst2)

    def test_mult_validation(self, user):
        lst = user.get(f"{API}/youtube/channels").json()
        body = [{"id": lst[0]["id"], "title": "x", "url": lst[0]["url"], "mult": 50}]
        assert user.put(f"{API}/youtube/channels", json={"channels": body}).status_code == 422

    def test_remove(self, user):
        lst = user.get(f"{API}/youtube/channels").json()
        keep = [{k: c[k] for k in ("id", "title", "url", "real", "mult", "chat_all")} for c in lst[1:]]
        assert user.put(f"{API}/youtube/channels", json={"channels": keep}).status_code == 200
        assert len(user.get(f"{API}/youtube/channels").json()) == 1


# Ratings & recommended
class TestRatings:
    def test_ratings(self, user):
        d = user.get(f"{API}/ratings").json()
        assert len(d["recommended"]) >= 6
        assert all(r["kind"] in ("youtube", "telegram") for r in d["recommended"])
        assert isinstance(d["rating"], list)
        for r in d["rating"]:
            assert {"winrate", "roi", "trades", "users"} <= set(r)

    def test_admin_recommended_put_restores(self, admin):
        orig = admin.get(f"{API}/ratings").json()["recommended"]
        orig_items = [{k: r[k] for k in ("kind", "title", "link", "note")} for r in orig]
        try:
            new = orig_items + [{"kind": "telegram", "title": "TEST_rec", "link": "https://t.me/test_rec", "note": ""}]
            assert admin.put(f"{API}/admin/recommended", json={"items": new}).status_code == 200
            got = admin.get(f"{API}/ratings").json()["recommended"]
            assert got[-1]["title"] == "TEST_rec"
        finally:
            assert admin.put(f"{API}/admin/recommended", json={"items": orig_items}).status_code == 200
        assert [r["title"] for r in admin.get(f"{API}/ratings").json()["recommended"]] == [r["title"] for r in orig]


# Support chat + feedback
class TestSupport:
    def test_user_message_admin_reply(self, user, admin):
        r = user.post(f"{API}/support/messages", json={"text": "TEST_iter9 hello"})
        assert r.status_code == 200
        uid = r.json()["user_id"]
        th = admin.get(f"{API}/admin/support/threads").json()
        t = next(x for x in th if x["user_id"] == uid)
        assert t["unread"] >= 1 and t["email"] == user.email
        msgs = admin.get(f"{API}/admin/support/{uid}").json()
        assert msgs[-1]["text"] == "TEST_iter9 hello"
        th = admin.get(f"{API}/admin/support/threads").json()
        assert next(x for x in th if x["user_id"] == uid)["unread"] == 0
        rr = admin.post(f"{API}/admin/support/{uid}", json={"text": "TEST_iter9 reply"})
        assert rr.status_code == 200
        assert user.get(f"{API}/support/unread").json()["unread"] == 1
        um = user.get(f"{API}/support/messages").json()
        assert um[-1]["sender"] == "admin" and um[-1]["text"] == "TEST_iter9 reply"
        assert user.get(f"{API}/support/unread").json()["unread"] == 0

    def test_reply_unknown_user(self, admin):
        assert admin.post(f"{API}/admin/support/nonexistent-xyz", json={"text": "x"}).status_code == 404

    def test_empty_message(self, user):
        assert user.post(f"{API}/support/messages", json={"text": ""}).status_code == 422

    def test_whitespace_message(self, user):
        r = user.post(f"{API}/support/messages", json={"text": "   "})
        print("whitespace-only msg status:", r.status_code)

    def test_feedback(self, user, admin):
        assert user.post(f"{API}/support/feedback", json={"rating": 6, "text": "x"}).status_code == 422
        assert user.post(f"{API}/support/feedback", json={"rating": 4, "text": "TEST_iter9 fb"}).status_code == 200
        fb = admin.get(f"{API}/admin/feedback").json()
        assert any(f["text"] == "TEST_iter9 fb" and f["rating"] == 4 and f["email"] == user.email for f in fb)


# RBAC
class TestRBAC:
    def test_regular_forbidden(self, user):
        assert user.get(f"{API}/admin/support/threads").status_code == 403
        assert user.get(f"{API}/admin/feedback").status_code == 403
        assert user.put(f"{API}/admin/recommended", json={"items": []}).status_code == 403
        assert user.post(f"{API}/admin/support/abc", json={"text": "x"}).status_code == 403

    def test_unauth(self):
        assert requests.get(f"{API}/youtube/channels").status_code == 401
        assert requests.get(f"{API}/ratings").status_code == 401


# Engine still works
class TestEngine:
    def test_signal_test(self, user):
        r = user.post(f"{API}/signals/test", json={"text": "EUR/USD OTC вверх 1 мин"}, timeout=60)
        assert r.status_code == 200, r.text
        assert r.json()["status"] in ("executing", "waiting", "done")
