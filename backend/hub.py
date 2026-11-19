from po_client import PocketManager
from tg_client import TelegramManager
from db import update_settings

_tg: dict = {}
_po: dict = {}
_handler = None


def set_message_handler(fn) -> None:
    global _handler
    _handler = fn


def tg_for(uid: str) -> TelegramManager:
    if uid not in _tg:
        m = TelegramManager()

        async def on_msg(text, chat_id):
            await _handler(uid, text, chat_id)

        async def on_session(session, error=""):
            await update_settings(uid, {"tg_session": session, "tg_session_error": error})

        m.on_message, m.on_session = on_msg, on_session
        _tg[uid] = m
    return _tg[uid]


def po_for(uid: str) -> PocketManager:
    if uid not in _po:
        _po[uid] = PocketManager()
    return _po[uid]


def all_managers():
    return list(_tg.values()), list(_po.values())
