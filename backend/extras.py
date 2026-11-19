import uuid
import asyncio
from typing import List, Optional
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field
from db import db, iso, get_settings, update_settings, get_config, STRATEGIES
from auth import get_current_user, require_admin
from hub import tg_for
import yt_monitor

router = APIRouter(prefix="/api")


async def register_channel(cid, title: str, kind: str, link: str = None) -> None:
    fields = {"channel_id": cid, "title": title, "kind": kind}
    if link:
        fields["link"] = link.strip().lower()
    await db.channel_registry.update_one({"channel_id": cid}, {"$set": fields}, upsert=True)


# YouTube
class YtAddIn(BaseModel):
    link: str = Field(min_length=2)
    chat_all: bool = False


class YtItem(BaseModel):
    id: str
    title: str = ""
    url: str
    real: bool = True
    mult: float = Field(1.0, gt=0, le=20)
    chat_all: bool = False
    preset: Optional[dict] = None
    preset_enabled: bool = False
    merge_with: Optional[int] = None


class YtListIn(BaseModel):
    channels: List[YtItem]


async def _save_yt(uid: str, chans: list) -> list:
    await update_settings(uid, {"yt_channels": chans})
    await yt_monitor.sync(yt_monitor.fan_out)
    return chans


@router.get("/youtube/channels")
async def yt_list(u: dict = Depends(get_current_user)):
    s = await get_settings(u["user_id"])
    return [{**c, **yt_monitor.state(c["id"])} for c in s["yt_channels"]]


@router.post("/youtube/channels/add")
async def yt_add(body: YtAddIn, u: dict = Depends(get_current_user)):
    try:
        ch = await yt_monitor.resolve_channel(body.link)
    except Exception as e:
        raise HTTPException(400, str(e))
    s = await get_settings(u["user_id"])
    chans = [c for c in s["yt_channels"] if c["id"] != ch["id"]] + [{**ch, "real": True, "mult": 1.0, "chat_all": body.chat_all}]
    await register_channel(ch["id"], ch["title"], "youtube", body.link)
    return {"channels": await _save_yt(u["user_id"], chans), "added": ch}


@router.put("/youtube/channels")
async def yt_put(body: YtListIn, u: dict = Depends(get_current_user)):
    return {"channels": await _save_yt(u["user_id"], [c.model_dump() for c in body.channels])}


# Ratings
def _stats(rows: list) -> dict:
    closed = [r for r in rows if r["status"] == "closed"]
    w = sum(1 for r in closed if r["result"] == "win")
    lo = sum(1 for r in closed if r["result"] == "loss")
    stake = sum(r["amount"] for r in closed) or 1
    profit = sum(r["profit"] or 0 for r in closed)
    return {"trades": len(closed), "wins": w, "losses": lo, "winrate": round(w / (w + lo) * 100, 1) if w + lo else 0.0,
            "roi": round(profit / stake * 100, 1)}


@router.get("/ratings")
async def ratings(u: dict = Depends(get_current_user)):
    rows = await db.trades.find({"kind": "virtual", "strategy": "fixed", "channel_id": {"$ne": None}, "overlap": {"$ne": True}},
                                {"_id": 0, "channel_id": 1, "channel": 1, "status": 1, "result": 1, "amount": 1, "profit": 1, "user_id": 1}).to_list(100000)
    reg = {r["channel_id"]: r async for r in db.channel_registry.find({}, {"_id": 0})}
    by = {}
    for r in rows:
        by.setdefault(r["channel_id"], []).append(r)
    out = []
    for cid, rs in by.items():
        st = _stats(rs)
        if not st["trades"]:
            continue
        info = reg.get(cid, {})
        out.append({"channel_id": cid, "title": info.get("title") or rs[0].get("channel"), "link": info.get("link"),
                    "kind": "youtube" if str(cid).startswith("yt:") else "telegram",
                    "users": len({r["user_id"] for r in rs}), **st})
    out.sort(key=lambda x: (x["trades"] >= 10, x["winrate"], x["roi"]), reverse=True)
    cfg = await get_config()
    by_link = {x["link"]: x for x in out if x.get("link")}
    rec = [{**r, "stats": by_link.get(r["link"].strip().lower())} for r in cfg.get("recommended", [])]
    return {"rating": out, "recommended": rec}


class RecItem(BaseModel):
    kind: str
    title: str
    link: str
    note: str = ""


class RecIn(BaseModel):
    items: List[RecItem]


@router.put("/admin/recommended", dependencies=[Depends(require_admin)])
async def set_recommended(body: RecIn):
    await db.app_config.update_one({"_id": "main"}, {"$set": {"recommended": [i.model_dump() for i in body.items]}}, upsert=True)
    return {"ok": True}


# Support chat & feedback
class MsgIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class FeedbackIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    text: str = Field("", max_length=4000)


async def _notify_admins(text: str) -> None:
    async for a in db.users.find({"role": "admin"}, {"user_id": 1}):
        tg = tg_for(a["user_id"])
        if tg.authorized:
            try:
                await tg.client.send_message("me", text)
            except Exception:
                pass


async def _add_msg(uid: str, sender: str, text: str) -> dict:
    m = {"id": str(uuid.uuid4()), "user_id": uid, "sender": sender, "text": text.strip(), "created_at": iso(),
         "read_admin": sender == "admin", "read_user": sender == "user"}
    await db.support_messages.insert_one(dict(m))
    return m


@router.get("/support/messages")
async def my_messages(u: dict = Depends(get_current_user)):
    await db.support_messages.update_many({"user_id": u["user_id"], "read_user": False}, {"$set": {"read_user": True}})
    return await db.support_messages.find({"user_id": u["user_id"]}, {"_id": 0}).sort("created_at", 1).to_list(500)


@router.get("/support/unread")
async def my_unread(u: dict = Depends(get_current_user)):
    return {"unread": await db.support_messages.count_documents({"user_id": u["user_id"], "read_user": False})}


@router.post("/support/messages")
async def send_message(body: MsgIn, u: dict = Depends(get_current_user)):
    m = await _add_msg(u["user_id"], "user", body.text)
    asyncio.create_task(_notify_admins(f"💬 Поддержка · {u['email']}:\n{body.text[:500]}"))
    return m


@router.post("/support/feedback")
async def feedback(body: FeedbackIn, u: dict = Depends(get_current_user)):
    await db.feedback.insert_one({"id": str(uuid.uuid4()), "user_id": u["user_id"], "email": u["email"],
                                  "rating": body.rating, "text": body.text.strip(), "created_at": iso()})
    asyncio.create_task(_notify_admins(f"⭐ Отзыв {body.rating}/5 · {u['email']}:\n{body.text[:500]}"))
    return {"ok": True}


@router.get("/admin/support/threads", dependencies=[Depends(require_admin)])
async def threads():
    agg = db.support_messages.aggregate([
        {"$sort": {"created_at": 1}},
        {"$group": {"_id": "$user_id", "last": {"$last": "$text"}, "last_at": {"$last": "$created_at"},
                    "unread": {"$sum": {"$cond": [{"$eq": ["$read_admin", False]}, 1, 0]}}}},
        {"$sort": {"last_at": -1}}])
    out = []
    async for t in agg:
        usr = await db.users.find_one({"user_id": t["_id"]}, {"_id": 0, "email": 1})
        out.append({"user_id": t["_id"], "email": (usr or {}).get("email"), "last": t["last"], "last_at": t["last_at"], "unread": t["unread"]})
    return out


@router.get("/admin/support/{user_id}", dependencies=[Depends(require_admin)])
async def thread(user_id: str):
    await db.support_messages.update_many({"user_id": user_id, "read_admin": False}, {"$set": {"read_admin": True}})
    return await db.support_messages.find({"user_id": user_id}, {"_id": 0}).sort("created_at", 1).to_list(1000)


@router.post("/admin/support/{user_id}", dependencies=[Depends(require_admin)])
async def reply(user_id: str, body: MsgIn):
    if not await db.users.find_one({"user_id": user_id}):
        raise HTTPException(404, "Пользователь не найден")
    return await _add_msg(user_id, "admin", body.text)


@router.get("/admin/feedback", dependencies=[Depends(require_admin)])
async def feedback_list():
    return await db.feedback.find({}, {"_id": 0}).sort("created_at", -1).limit(300).to_list(300)
