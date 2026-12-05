"""Слушающий бот: следит за выбранными каналами через Bot API.

Два режима доставки, выбираются автоматически:
- webhook — Telegram сам присылает пост мгновенным push-запросом (быстрее всего);
- long polling — getUpdates(timeout=1) в цикле, если вебхук поставить нельзя.

Бот также проверяет, что он администратор в каждом выбранном канале:
без прав администратора Bot API не отдаёт посты канала.
"""
import asyncio
import logging
import os
import time
from datetime import datetime, timezone

import httpx

import engine
import race
from db import db

log = logging.getLogger("botwatch")

API = "https://api.telegram.org/bot"
TOKEN_ENV = "TG_BOT_TOKEN"
SECRET_ENV = "TG_BOT_SECRET"
POLL_TIMEOUT = 1
CHECK_EVERY = 60.0
REWEBHOOK_EVERY = 900.0

_state = {
    "username": None,
    "bot_id": None,
    "mode": "off",
    "error": None,
    "updates": 0,
    "last_update": None,
    "channels": {},
}


def cfg() -> tuple:
    return os.environ.get(TOKEN_ENV, "").strip(), os.environ.get(SECRET_ENV, "").strip()


def status() -> dict:
    return {
        "username": _state["username"],
        "mode": _state["mode"],
        "error": _state["error"],
        "updates": _state["updates"],
        "last_update": _state["last_update"],
        "channels": [
            {"id": chat_id, "title": v.get("title"), "admin": v.get("admin"), "error": v.get("error")}
            for (_uid, chat_id), v in _state["channels"].items()
        ],
    }


async def _process(uid: str, text: str, chat, captured) -> None:
    try:
        await engine.process_signal(uid, text, chat, captured)
    except Exception as e:
        log.warning("bot signal: %s", e)


async def fan_out(body: dict) -> int:
    """Один апдейт Bot API → все пользователи, у которых канал выбран."""
    msg = body.get("channel_post") or body.get("message") or {}
    text = msg.get("text") or msg.get("caption") or ""
    chat = (msg.get("chat") or {}).get("id")
    if not text or chat is None:
        return 0
    sent = msg.get("date")
    captured = datetime.fromtimestamp(sent, tz=timezone.utc) if sent else None
    accepted = 0
    async for row in db.settings.find({"tg_channels": {"$elemMatch": {"id": chat}}}, {"_id": 1}):
        uid = row["_id"]
        if not race.first(uid, chat, text, "bot"):
            continue
        accepted += 1
        asyncio.create_task(_process(uid, text, chat, captured))
    if accepted:
        _state["updates"] += 1
        _state["last_update"] = time.time()
    return accepted


async def _set_webhook(client, token: str, secret: str, host: str) -> bool:
    url = f"https://{host}/api/telegram/bot/{secret}"
    try:
        r = await client.post(f"{API}{token}/setWebhook", json={
            "url": url,
            "allowed_updates": ["channel_post", "message"],
            "max_connections": 100,
            "drop_pending_updates": False,
        })
        data = r.json()
    except Exception as e:
        _state["error"] = str(e)
        return False
    if not data.get("ok"):
        _state["error"] = data.get("description") or "setWebhook failed"
        log.warning("bot webhook: %s", _state["error"])
        return False
    _state["mode"] = "webhook"
    _state["error"] = None
    log.info("bot webhook: %s", url)
    return True


async def _poll(client, token: str) -> None:
    """Запасной режим: опрос getUpdates как только появился пост."""
    try:
        await client.post(f"{API}{token}/deleteWebhook", json={"drop_pending_updates": False})
    except Exception as e:
        log.info("bot deleteWebhook: %s", e)
    _state["mode"] = "polling"
    log.info("botwatch: опрос getUpdates")
    offset = None
    while True:
        params = {"timeout": POLL_TIMEOUT, "allowed_updates": '["channel_post","message"]'}
        if offset:
            params["offset"] = offset
        try:
            r = await client.get(f"{API}{token}/getUpdates", params=params, timeout=POLL_TIMEOUT + 10)
            data = r.json()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            _state["error"] = str(e)
            await asyncio.sleep(2)
            continue
        if not data.get("ok"):
            _state["error"] = data.get("description")
            await asyncio.sleep(3)
            continue
        _state["error"] = None
        for upd in data.get("result") or []:
            offset = upd["update_id"] + 1
            await fan_out(upd)
        await asyncio.sleep(0.2)


async def _channels(client, token: str, bot_id: int) -> None:
    from elog import event
    async for row in db.settings.find({"tg_channels": {"$exists": True, "$ne": []}}, {"tg_channels": 1}):
        uid = row["_id"]
        for ch in row.get("tg_channels") or []:
            cid = ch.get("id")
            if cid is None or not ch.get("real", True):
                continue
            key = (uid, cid)
            prev = _state["channels"].get(key)
            try:
                r = await client.get(f"{API}{token}/getChatMember", params={"chat_id": cid, "user_id": bot_id})
                data = r.json()
                ok = bool(data.get("ok")) and (data.get("result") or {}).get("status") in ("administrator", "creator")
                err = None if ok else (data.get("description") or "бот не администратор канала")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                ok, err = False, str(e)
            title = ch.get("title") or str(cid)
            _state["channels"][key] = {"title": title, "admin": ok, "error": err}
            if prev is None:
                if not ok:
                    await event(uid, "bot", "warn", f"Бот не администратор канала {title}", err or "")
                continue
            if prev.get("admin") and not ok:
                await event(uid, "bot", "warn", f"Бот больше не администратор канала {title}", err or "")
            elif not prev.get("admin") and ok:
                await event(uid, "bot", "info", f"Бот слушает канал {title}", "")


async def _check_loop(client, token: str, bot_id: int) -> None:
    while True:
        try:
            await _channels(client, token, bot_id)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("botwatch channels: %s", e)
        await asyncio.sleep(CHECK_EVERY)


async def loop() -> None:
    await asyncio.sleep(4)
    token, secret = cfg()
    if not token:
        _state["mode"] = "off"
        _state["error"] = "TG_BOT_TOKEN не задан"
        log.info("botwatch: %s", _state["error"])
        return
    host = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip()
    async with httpx.AsyncClient(timeout=25) as client:
        try:
            me = (await client.get(f"{API}{token}/getMe")).json()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            _state["error"] = str(e)
            _state["mode"] = "off"
            return
        if not me.get("ok"):
            _state["error"] = me.get("description") or "getMe failed"
            _state["mode"] = "off"
            log.warning("botwatch getMe: %s", _state["error"])
            return
        info = me.get("result") or {}
        _state["username"] = info.get("username")
        _state["bot_id"] = info.get("id")
        log.info("botwatch: @%s", _state["username"])
        asyncio.create_task(_check_loop(client, token, _state["bot_id"]))
        if secret and host and await _set_webhook(client, token, secret, host):
            while True:
                await asyncio.sleep(REWEBHOOK_EVERY)
                if not await _set_webhook(client, token, secret, host):
                    log.warning("botwatch: вебхук не поставился — перехожу на опрос")
                    break
        await _poll(client, token)
