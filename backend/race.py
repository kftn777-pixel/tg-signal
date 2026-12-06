"""Гонка источников сигналов: один и тот же пост канала приходит по нескольким
каналам доставки Telegram. Обрабатывается первый пришедший вариант, остальные
отбрасываются как дубли — так система сама берёт самый быстрый путь.

Источники:
- mtproto — постоянное соединение Telethon (основной);
- bot     — вебхук Telegram Bot API (push, если бот добавлен в канал).

Окно дедупликации короткое: гасит только параллельную доставку одного и того же
поста и не мешает повторным сигналам с тем же текстом через минуту.
"""
import hashlib
import logging
import re
import time

log = logging.getLogger("race")

WINDOW = 20.0
CLEAN_EVERY = 10.0

_seen = {}
_stats = {}
_last_clean = 0.0
_WS = re.compile(r"\s+")


def fingerprint(chat_id, text):
    body = _WS.sub(" ", (text or "").strip().lower())
    return hashlib.sha1(f"{chat_id}|{body}".encode()).hexdigest()


def _clean(t):
    global _last_clean
    if t - _last_clean < CLEAN_EVERY:
        return
    _last_clean = t
    for k, (ts, _src) in list(_seen.items()):
        if t - ts > WINDOW:
            _seen.pop(k, None)


def first(uid, chat_id, text, source):
    """True — вариант пришёл первым и его нужно обрабатывать."""
    t = time.time()
    _clean(t)
    key = f"{uid}|{fingerprint(chat_id, text)}"
    prev = _seen.get(key)
    st = _stats.setdefault(source, {"wins": 0, "late": 0, "lag_ms": []})
    if prev:
        st["late"] += 1
        st["lag_ms"] = (st["lag_ms"] + [round((t - prev[0]) * 1000)])[-50:]
        return False
    _seen[key] = (t, source)
    st["wins"] += 1
    return True


def handler(process_signal):
    """Оборачивает engine.process_signal для MTProto-источника."""

    async def wrapped(uid, text, chat_id=None, captured_at=None, extra=None, image=None):
        if not first(uid, chat_id, (text or "") + (" [фото]" if image else ""), "mtproto"):
            log.info("дубль из mtproto: канал %s уже обработан", chat_id)
            return {"duplicate": True, "source": "mtproto"}
        return await process_signal(uid, text, chat_id, captured_at, extra, image=image)

    return wrapped


def stats():
    out = {}
    for src, st in _stats.items():
        lags = st["lag_ms"]
        out[src] = {"wins": st["wins"], "late": st["late"],
                    "avg_lag_ms": round(sum(lags) / len(lags)) if lags else None}
    return out
