import asyncio, sys
sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")
from db import db

UID = "user_7164cb0d225f"


async def main(mode):
    if mode == "del":
        r = await db.assistant_msgs.delete_many({"user_id": UID, "session_id": {"$in": sys.argv[2:]}})
        print("deleted", r.deleted_count)
        return
    rows = await db.assistant_msgs.find({"user_id": UID}, {"_id": 0, "session_id": 1, "q": 1, "created_at": 1, "at": 1}).sort([("_id", -1)]).limit(int(mode)).to_list(50)
    for r in rows:
        print(r.get("session_id"), (r.get("created_at") or r.get("at")), (r.get("q") or "")[:90])

asyncio.run(main(sys.argv[1]))
