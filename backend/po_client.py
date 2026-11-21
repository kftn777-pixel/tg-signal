import asyncio
import logging
from BinaryOptionsToolsV2.pocketoption import PocketOptionAsync

log = logging.getLogger("pocket")


class PocketManager:
    def __init__(self):
        self.client = None
        self.account = None
        self.is_demo = None
        self.error = None
        self.connecting = False
        self.uid = None

    async def _ev(self, level: str, msg: str, detail: str = "") -> None:
        from elog import event
        await event(self.uid, "pocket", level, msg, detail)

    @property
    def connected(self) -> bool:
        return self.client is not None

    async def connect(self, ssid: str, account: str) -> None:
        await self.disconnect()
        self.connecting, self.error = True, None
        c = None
        try:
            c = PocketOptionAsync(ssid)
            await asyncio.wait_for(c.wait_for_assets(timeout=40), 45)
            bal = await asyncio.wait_for(c.balance(), 15)
            if bal < 0:
                raise RuntimeError("Сессия не авторизована (баланс недоступен). Проверьте SSID.")
            self.client, self.account, self.is_demo = c, account, c.is_demo()
            await self._ev("info", f"Pocket Option подключён ({account}, баланс {bal})")
        except Exception as e:
            self.error = str(e) or type(e).__name__
            await self._ev("error", f"Pocket Option: не удалось подключиться ({account})", self.error)
            if c:
                try:
                    await c.shutdown()
                except Exception:
                    pass
            raise
        finally:
            self.connecting = False

    async def disconnect(self) -> None:
        if self.client:
            try:
                await self.client.shutdown()
            except Exception as e:
                log.warning("PO shutdown: %s", e)
        self.client, self.account, self.is_demo = None, None, None

    async def balance(self) -> float:
        return await asyncio.wait_for(self.client.balance(), 15)

    async def place(self, asset: str, direction: str, amount: float, expiry: int) -> str:
        fn = self.client.buy if direction == "call" else self.client.sell
        trade_id, _ = await fn(asset, amount, expiry)
        return str(trade_id)

    async def check_win(self, trade_id: str, timeout: int) -> dict:
        return dict(await self.client.check_win(trade_id, timeout_seconds=timeout))

    async def last_price(self, asset: str):
        ticks = await asyncio.wait_for(self.client.ticks(asset, 15), 10)
        return float(ticks[-1][1]) if ticks else None

    async def payout(self, asset: str):
        return await self.client.payout(asset, timeout=5)


po = PocketManager()
