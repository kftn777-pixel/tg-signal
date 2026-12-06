"""Per-channel AI memory: learned style + user corrections, injected into the signal parser for that channel."""
import json
import os
import uuid
from datetime import datetime, timedelta, timezone

from llm_client import LlmChat, UserMessage
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth import get_current_user
from db import db, iso, now

router = APIRouter(prefix="/api/chmodel")
MAX_EX = 40
DEFAULT_KB = 64
DEFAULT_DAYS = 30


def _uid(u: dict) -> str:
    return u["user_id"]


def _size(doc: dict) -> int:
    body = {"style": doc.get("style") or "", "examples": doc.get("examples") or []}
    return len(json.dumps(body, ensure_ascii=False).encode("utf-8"))


def _fit(doc: dict, kb: int) -> dict:
    """Trim the learned model so its stored file stays within the configured size."""
    style = doc.get("style") or ""
    examples = list(doc.get("examples") or [])
    limit = max(8, int(kb)) * 1024
    while examples and _size({"style": style, "examples": examples}) > limit:
        examples.pop(0)
    if _size({"style": style, "examples": examples}) > limit:
        style = style.encode("utf-8")[: max(0, limit - 256)].decode("utf-8", "ignore")
    return {"style": style, "examples": examples}


async def _channel(uid: str, cid) -> dict:
    s = await db.settings.find_one({"_id": uid}, {"_id": 0, "tg_channels": 1, "yt_channels": 1, "own_channels": 1}) or {}
    for c in s.get("tg_channels", []) + s.get("yt_channels", []) + s.get("own_channels", []):
        if str(c.get("id")) == str(cid):
            return c
    return {}


async def limits(uid: str, cid) -> tuple:
    c = await _channel(uid, cid)
    return int(c.get("ai_model_kb") or DEFAULT_KB), int(c.get("ai_model_days") or DEFAULT_DAYS)


async def training(uid: str, cid) -> bool:
    return bool((await _channel(uid, cid)).get("ai_train"))


def _expired(learned_at, days: int) -> bool:
    if not learned_at:
        return False
    try:
        at = datetime.fromisoformat(str(learned_at))
    except ValueError:
        return False
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return now() - at > timedelta(days=days)


async def memory(uid: str, cid, d=None, days: int = None) -> dict | None:
    store = db if d is None else d
    m = await store.ch_memory.find_one({"user_id": uid, "channel_id": str(cid)}, {"_id": 0})
    if not m:
        return None
    if days is None:
        days = (await limits(uid, cid))[1]
    if _expired(m.get("learned_at"), days):
        await store.ch_memory.delete_one({"user_id": uid, "channel_id": str(cid)})
        return None
    return m if (m.get("style") or m.get("examples")) else None


def prompt_addon(m: dict | None) -> str:
    if not m:
        return ""
    out = []
    if m.get("style"):
        out.append(f"ОСОБЕННОСТИ ЭТОГО КАНАЛА (выучено):\n{m['style']}")
    ex = (m.get("examples") or [])[-MAX_EX:]
    if ex:
        out.append("ИСПРАВЛЕНИЯ ПОЛЬЗОВАТЕЛЯ ПО ЭТОМУ КАНАЛУ (приоритет выше общих правил):")
        for e in ex:
            out.append(f"- Сообщение: «{e['text'][:400]}»\n  Ты ошибочно понял: {json.dumps(e.get('ai') or {}, ensure_ascii=False)}\n  Правильно: {e['comment']}")
    return "\n\n" + "\n".join(out)


def _llm(system: str) -> LlmChat:
    return LlmChat(api_key=os.environ.get("OPENAI_API_KEY", ""), session_id=f"chm-{uuid.uuid4()}", system_message=system).with_model("openai", "gpt-4.1-mini")


STYLE_SYS = """Ты изучаешь Telegram-канал с сигналами бинарных опционов. По примерам сообщений и исправлениям пользователя
составь краткую памятку (до 12 пунктов, по-русски) для парсера: как в этом канале пишут пару, направление, время экспирации,
время входа, перекрытия/догоны, какие сообщения НЕ являются сигналами (реклама, отчёты, итоги), особые словечки и эмодзи.
Учитывай исправления пользователя как истину. Верни только памятку, без вступления."""


async def _messages(uid: str, cid: str, n: int) -> list:
    return await db.signals.find({"user_id": uid, "channel_id": {"$in": [cid, _num(cid)]}},
                                 {"_id": 0, "id": 1, "text": 1, "parsed": 1, "status": 1, "received_at": 1, "ai_check": 1, "fix": 1}).sort("received_at", -1).to_list(n)


def _num(cid: str):
    try:
        return int(cid)
    except ValueError:
        return cid


@router.get("/{cid}")
async def get_model(cid: str, u: dict = Depends(get_current_user)):
    uid = _uid(u)
    m = await db.ch_memory.find_one({"user_id": uid, "channel_id": cid}, {"_id": 0}) or {}
    kb, days = await limits(uid, cid)
    return {"style": m.get("style", ""), "examples": m.get("examples", []), "learned_at": m.get("learned_at"),
            "expires_at": m.get("expires_at"), "kb": kb, "days": days, "size": _size(m),
            "training": await training(uid, cid), "messages": await _messages(uid, cid, 40)}


@router.post("/{cid}/learn")
async def learn(cid: str, u: dict = Depends(get_current_user)):
    """Study the channel style from stored messages + corrections, then re-parse the latest messages with the memory (no trades)."""
    from signal_parser import parse_signal
    uid = _uid(u)
    if not await training(uid, cid):
        raise HTTPException(400, "Обучение ИИ выключено для этого канала — включите переключатель «обучение»")
    rows = await _messages(uid, cid, 150)
    if not rows:
        raise HTTPException(400, "В этом канале ещё нет сохранённых сообщений")
    m = await db.ch_memory.find_one({"user_id": uid, "channel_id": cid}, {"_id": 0}) or {}
    sample = "\n---\n".join(r["text"][:300] for r in rows[:80] if r.get("text"))
    fixes = prompt_addon({"examples": m.get("examples", [])})
    style = (await _llm(STYLE_SYS).send_message(UserMessage(text=f"СООБЩЕНИЯ КАНАЛА:\n{sample[:14000]}{fixes}"))).strip()
    kb, days = await limits(uid, cid)
    doc = _fit({"style": style[:3000], "examples": m.get("examples", [])}, kb)
    await db.ch_memory.update_one({"user_id": uid, "channel_id": cid},
                                  {"$set": {"style": doc["style"], "examples": doc["examples"], "learned_at": iso(),
                                            "expires_at": iso(now() + timedelta(days=days))}}, upsert=True)
    mem = await memory(uid, cid, days=days)
    for r in rows[:30]:
        try:
            res = await parse_signal(r["text"], mem)
        except Exception as e:
            res = {"error": str(e)[:100]}
        await db.signals.update_one({"id": r["id"]}, {"$set": {"ai_check": {**res, "at": iso()}}})
    return await get_model(cid, u)


class FixIn(BaseModel):
    signal_id: str
    comment: str = Field(min_length=2, max_length=500)


@router.post("/{cid}/fix")
async def fix(cid: str, body: FixIn, u: dict = Depends(get_current_user)):
    uid = _uid(u)
    if not await training(uid, cid):
        raise HTTPException(400, "Обучение ИИ выключено для этого канала — включите переключатель «обучение»")
    sig = await db.signals.find_one({"user_id": uid, "id": body.signal_id}, {"_id": 0, "text": 1, "parsed": 1, "ai_check": 1})
    if not sig:
        raise HTTPException(404, "Сообщение не найдено")
    ai = {k: v for k, v in (sig.get("ai_check") or sig.get("parsed") or {}).items() if k not in ("at", "session", "report")}
    ex = {"id": str(uuid.uuid4()), "signal_id": body.signal_id, "text": sig["text"][:600], "ai": ai, "comment": body.comment.strip(), "at": iso()}
    await db.ch_memory.update_one({"user_id": uid, "channel_id": cid}, {"$pull": {"examples": {"signal_id": body.signal_id}}}, upsert=True)
    await db.ch_memory.update_one({"user_id": uid, "channel_id": cid}, {"$push": {"examples": {"$each": [ex], "$slice": -MAX_EX}}})
    kb, days = await limits(uid, cid)
    doc = await db.ch_memory.find_one({"user_id": uid, "channel_id": cid}, {"_id": 0}) or {}
    fitted = _fit(doc, kb)
    await db.ch_memory.update_one({"user_id": uid, "channel_id": cid},
                                  {"$set": {"examples": fitted["examples"], "style": fitted["style"], "learned_at": iso(),
                                            "expires_at": iso(now() + timedelta(days=days))}})
    await db.signals.update_one({"id": body.signal_id}, {"$set": {"fix": body.comment.strip()}})
    from signal_parser import parse_signal
    res = await parse_signal(sig["text"], await memory(uid, cid, days=days))
    await db.signals.update_one({"id": body.signal_id}, {"$set": {"ai_check": {**res, "at": iso()}}})
    return {"ok": True, "recheck": res}


@router.delete("/{cid}/fix/{eid}")
async def unfix(cid: str, eid: str, u: dict = Depends(get_current_user)):
    m = await db.ch_memory.find_one({"user_id": _uid(u), "channel_id": cid}, {"_id": 0, "examples": 1}) or {}
    e = next((x for x in m.get("examples", []) if x["id"] == eid), None)
    await db.ch_memory.update_one({"user_id": _uid(u), "channel_id": cid}, {"$pull": {"examples": {"id": eid}}})
    if e:
        await db.signals.update_one({"id": e["signal_id"]}, {"$unset": {"fix": ""}})
    return {"ok": True}


class StyleIn(BaseModel):
    style: str = Field("", max_length=3000)


@router.put("/{cid}/style")
async def set_style(cid: str, body: StyleIn, u: dict = Depends(get_current_user)):
    uid = _uid(u)
    kb, days = await limits(uid, cid)
    m = await db.ch_memory.find_one({"user_id": uid, "channel_id": cid}, {"_id": 0}) or {}
    fitted = _fit({"style": body.style.strip(), "examples": m.get("examples", [])}, kb)
    await db.ch_memory.update_one({"user_id": uid, "channel_id": cid},
                                  {"$set": {"style": fitted["style"], "examples": fitted["examples"], "learned_at": iso(),
                                            "expires_at": iso(now() + timedelta(days=days))}}, upsert=True)
    return {"ok": True}
