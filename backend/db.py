import os
from pathlib import Path
from datetime import datetime, timezone
from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient

load_dotenv(Path(__file__).parent / ".env")

client = AsyncIOMotorClient(os.environ["MONGO_URL"])
db = client[os.environ["DB_NAME"]]

STRATEGIES = ["fixed", "percent", "martingale"]

DEFAULT_SETTINGS = {
    "tg_api_id": "",
    "tg_api_hash": "",
    "tg_phone": "",
    "tg_session": "",
    "tg_channels": [],
    "po_ssid_demo": "",
    "po_ssid_real": "",
    "po_account": "demo",
    "po_autoconnect": False,
    "auto_trade": False,
    "strategy": "fixed",
    "fixed_amount": 1.0,
    "percent": 1.0,
    "mg_base": 1.0,
    "mg_multiplier": 2.2,
    "mg_max_steps": 3,
    "real_mg_step": 0,
    "max_trades_per_day": 50,
    "max_daily_loss": 50.0,
    "default_expiry": 60,
    "signal_tz": "Europe/Moscow",
    "virtual_start_balance": 1000.0,
    "virtual_payout": 85,
}


def now():
    return datetime.now(timezone.utc)


def iso(d=None):
    return (d or now()).isoformat()


async def get_settings() -> dict:
    doc = await db.settings.find_one({"_id": "main"}, {"_id": 0})
    if not doc:
        await db.settings.insert_one({"_id": "main", **DEFAULT_SETTINGS})
        return dict(DEFAULT_SETTINGS)
    return {**DEFAULT_SETTINGS, **doc}


async def update_settings(fields: dict) -> None:
    await db.settings.update_one({"_id": "main"}, {"$set": fields}, upsert=True)


async def ensure_virtual_accounts(reset: bool = False) -> None:
    s = await get_settings()
    for st in STRATEGIES:
        if reset:
            await db.virtual_accounts.delete_one({"strategy": st})
        await db.virtual_accounts.update_one(
            {"strategy": st},
            {"$setOnInsert": {"strategy": st, "balance": s["virtual_start_balance"], "mg_step": 0}},
            upsert=True,
        )
