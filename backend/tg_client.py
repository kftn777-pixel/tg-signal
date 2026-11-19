import asyncio
import logging
from telethon import TelegramClient, events
from telethon.sessions import StringSession
from telethon.errors import SessionPasswordNeededError

log = logging.getLogger("telegram")


class TelegramManager:
    def __init__(self):
        self.client = None
        self.pending = None
        self.me = None
        self.channels = set()
        self.on_message = None

    @property
    def authorized(self) -> bool:
        return self.client is not None and self.me is not None

    async def cancel(self) -> None:
        if self.pending:
            await self.pending["client"].disconnect()
        self.pending = None

    async def send_code(self, api_id: str, api_hash: str, phone: str) -> None:
        await self.cancel()
        c = TelegramClient(StringSession(), int(api_id), api_hash)
        try:
            await c.connect()
            r = await c.send_code_request(phone)
        except Exception:
            await c.disconnect()
            raise
        await self.stop()
        self.pending = {"client": c, "phone": phone, "hash": r.phone_code_hash, "need_password": False}

    async def verify(self, code: str, password: str):
        p = self.pending
        if not p:
            raise RuntimeError("Сначала запросите код")
        c = p["client"]
        if p["need_password"]:
            if not password:
                return None
            await c.sign_in(password=password)
        else:
            try:
                await c.sign_in(phone=p["phone"], code=code, phone_code_hash=p["hash"])
            except SessionPasswordNeededError:
                p["need_password"] = True
                if not password:
                    return None
                await c.sign_in(password=password)
        self.pending = None
        await self._attach(c)
        return c.session.save()

    async def start(self, session: str, api_id: str, api_hash: str) -> bool:
        c = TelegramClient(StringSession(session), int(api_id), api_hash)
        await c.connect()
        if not await c.is_user_authorized():
            await c.disconnect()
            return False
        await self._attach(c)
        return True

    async def _attach(self, c) -> None:
        self.client = c
        self.me = await c.get_me()
        c.add_event_handler(self._handler, events.NewMessage())

    async def _handler(self, event) -> None:
        if event.chat_id not in self.channels or not event.raw_text or not self.on_message:
            return
        chat = await event.get_chat()
        title = getattr(chat, "title", None) or str(event.chat_id)
        asyncio.create_task(self.on_message(event.raw_text, title))

    async def dialogs(self) -> list:
        out = []
        async for d in self.client.iter_dialogs(limit=300):
            if d.is_channel or d.is_group:
                out.append({"id": d.id, "title": d.name or str(d.id)})
        return out

    async def stop(self) -> None:
        if self.client:
            await self.client.disconnect()
        self.client, self.me = None, None

    async def logout(self) -> None:
        if self.client:
            try:
                await self.client.log_out()
            except Exception as e:
                log.warning("logout: %s", e)
        self.client, self.me = None, None


tg = TelegramManager()
