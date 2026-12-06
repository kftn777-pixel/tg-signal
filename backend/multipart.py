"""Склейка сигналов, которые канал присылает несколькими сообщениями.

Например «UP», «AUD/USD OTC», «1 MINUTES» — по отдельности это не сигналы, но вместе
они дают полный вход. Части копятся в памяти (окно WINDOW секунд), и сигнал
исполняется в момент прихода последней недостающей части.
"""
import time

from signal_parser import quick_parse

WINDOW = 60      # сек: части одного сигнала
MAX_PARTS = 6
_buf = {}


def _key(uid, chat_id):
    return (uid, str(chat_id))


def push(uid, chat_id, text):
    """Добавляет сообщение канала в буфер и возвращает актуальные части."""
    k = _key(uid, chat_id)
    t = time.time()
    items = [x for x in _buf.get(k, []) if t - x[0] <= WINDOW]
    text = (text or "").strip()
    if text:
        items.append((t, text))
    _buf[k] = items[-MAX_PARTS:]
    return _buf[k]


def clear(uid, chat_id):
    _buf.pop(_key(uid, chat_id), None)


def merged(uid, chat_id, signal_tz=None):
    """Полный сигнал из нескольких сообщений канала или None.

    Нужны все части: пара, направление и экспирация — иначе ждём дальше.
    """
    items = _buf.get(_key(uid, chat_id)) or []
    if len(items) < 2:
        return None
    text = "\n".join(t for _, t in items)
    parsed = quick_parse(text, signal_tz)
    if not parsed or not parsed.get("is_signal"):
        return None
    if not parsed.get("asset") or not parsed.get("direction") or not parsed.get("expiry_seconds"):
        return None
    return {"text": text, "parts": len(items), "parsed": parsed}
