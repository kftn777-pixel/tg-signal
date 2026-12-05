"""Третий источник сигналов: публичное превью канала (t.me/s/<username>).

Не зависит от MTProto-сессии и работает, даже когда Telethon подвис или молчит.
Новые посты уходят в ту же гонку источников, что и остальные пути, поэтому дубли
отсекаются автоматически: побеждает тот путь, который принёс пост первым.

Опрашиваются только публичные каналы (у приватных нет username) — для них
источник просто пропускается.
"""
import asyncio
import html
import logging
import os
import re
import time
from contextlib import suppress

import httpx

import engine
import race
from db import db, update_settings

log = logging.getLogger("preview")

POLL = float(os.environ.get("TG_PREVIEW_POLL", "3"))
TIMEOUT = 12.0
UA = "Mozilla/5.0 (compatible; RepoDeployer/1.0)"

_seen: dict = {}    # (uid, chat_id) -> последний увиденный номер поста
_names: dict = {}   # chat_id -> username
_fails: dict = {}   # (uid, chat_id) -> до какого времени не опрашивать
_POST = re.compile(r'data-post="[^"/]+/(\d+)"')
_TEXT = re.compile(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', re.S)
_TAG = re.compile(r"<[^>]+>")


def _posts(page: str) -> list:
    """Достаёт из страницы пары (номер поста, текст)."""
    out = []
    for chunk in page.split('class="tgme_widget_message ')[1:]:
        m = _POST.search(chunk)
        t = _TEXT.search(chunk)
        if not (m and t):
            continue
        body = t.group(1).replace("<br/>", "\n").replace("<br>", "\n")
        text = html.unescape(_TAG.sub("", body)).strip()
        if text:
            out.append((int(m.group(1)), text))
    return out


async def _save_username(uid: str, chat_id, username: str) -> None:
    s = await db.settings.find_one({"_id": uid}, {"tg_channels": 1})
    chans = (s or {}).get("tg_channels") or []
    hit = False
    for ch in chans:
        if ch.get("id") == chat_id and not ch.get("username"):
            ch["username"] = username
            hit = True
    if hit:
        await update_settings(uid, {"tg_channels": chans})


async def _username(uid: str, ch: dict):
    if ch.get("username"):
        return ch["username"]
    cid = ch.get("id")
    if cid in _names:
        return _names[cid]
    from hub import tg_for
    m = tg_for(uid)
    if not m.authorized:
        return None
    with suppress(Exception):
        ent = await m.client.get_entity(int(cid))
        un = getattr(ent, "username", None)
        if un:
            _names[cid] = un
            await _save_username(uid, cid, un)
            return un
    return None


async def _process(uid: str, text: str, chat_id) -> None:
    try:
        await engine.process_signal(uid, text, chat_id)
    except Exception as e:
        log.warning("preview signal: %s", e)


async def _channel(client, uid: str, chat_id, username: str) -> None:
    key = (uid, chat_id)
    try:
        r = await client.get(f"https://t.me/s/{username}")
        if r.status_code != 200:
            _fails[key] = time.time() + 300
            return
        page = r.text
    except Exception as e:
        log.info("preview %s: %s", username, e)
        _fails[key] = time.time() + 60
        return

    posts = _posts(page)
    if not posts:
        return
    newest = max(p for p, _ in posts)
    last = _seen.get(key)
    _seen[key] = newest
    if last is None:
        return
    for pid, text in sorted((p, t) for p, t in posts if p > last):
        if not race.first(uid, chat_id, text, "preview"):
            continue
        asyncio.create_task(_process(uid, text, chat_id))


async def _round(client) -> None:
    async for row in db.settings.find({"tg_channels": {"$exists": True, "$ne": []}}, {"tg_channels": 1}):
        uid = row["_id"]
        for ch in row.get("tg_channels") or []:
            cid = ch.get("id")
            if cid is None or not ch.get("real", True):
                continue
            if _fails.get((uid, cid), 0) > time.time():
                continue
            un = await _username(uid, ch)
            if not un:
                _fails[(uid, cid)] = time.time() + 600
                continue
            await _channel(client, uid, cid, un)


async def loop() -> None:
    await asyncio.sleep(5)
    async with httpx.AsyncClient(timeout=TIMEOUT, headers={"User-Agent": UA}) as client:
        while True:
            try:
                await _round(client)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.warning("preview round: %s", e)
            await asyncio.sleep(POLL)
