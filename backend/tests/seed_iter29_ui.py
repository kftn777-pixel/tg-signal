# Helper for iter29 UI test: `python seed_iter29_ui.py seed` creates TEST_ project + fake trades; `clean <pid>` removes them
import asyncio, os, sys, uuid
import requests
sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv
load_dotenv("/app/frontend/.env"); load_dotenv("/app/backend/.env")
from db import db
BASE = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")


def sess():
    x = requests.Session()
    r = x.post(f"{BASE}/api/auth/login", json={"email": "voicetest1@example.com", "password": "Voice12345"})
    return x, r.json().get("user_id") or x.get(f"{BASE}/api/auth/me").json()["user_id"]


async def seed():
    x, uid = sess()
    p = x.post(f"{BASE}/api/special/projects", json={"name": "TEST_rev29_ui", "url": ""}).json()
    docs = []
    i = 0
    for lat, n, wins in ((1000, 25, 18), (2500, 25, 18), (3500, 25, 18), (4500, 25, 6), (6000, 25, 6), (8000, 25, 6), (12000, 25, 6)):
        for k in range(n):
            tw = k < wins
            rev = lat >= 4000 and k % 2 == 0
            real = ("loss" if tw else "win") if rev else ("win" if tw else "loss")
            d = "put" if rev else "call"
            docs.append({"id": f"TEST_{uuid.uuid4().hex}", "user_id": uid, "kind": "special", "project_id": p["id"], "asset": "EURUSD_otc",
                         "direction": d, "trader_direction": "call", "reversed": rev, "amount": 10, "expiry_seconds": 60, "account": "demo",
                         "status": "closed", "latency_ms": lat, "result": real, "profit": 9 if real == "win" else -10,
                         "mirror": {"direction": "call" if d == "put" else "put", "result": "loss" if real == "win" else "win", "profit": -10 if real == "win" else 9},
                         "opened_at": f"2025-01-01T{i // 3600:02d}:{(i // 60) % 60:02d}:{i % 60:02d}+00:00"})
            i += 1
    await db.trades.insert_many(docs)
    print(p["id"])


async def clean(pid):
    x, uid = sess()
    r = await db.trades.delete_many({"project_id": pid, "user_id": uid})
    print("deleted trades", r.deleted_count, x.delete(f"{BASE}/api/special/projects/{pid}").status_code)


if __name__ == "__main__":
    asyncio.run(seed() if sys.argv[1] == "seed" else clean(sys.argv[2]))
