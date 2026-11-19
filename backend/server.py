import asyncio
import logging
import os
from contextlib import suppress
from typing import Optional, List
from fastapi import FastAPI, APIRouter, HTTPException, Query
from starlette.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from pymongo import ASCENDING, DESCENDING, IndexModel

from db import db, client, get_settings, update_settings, ensure_virtual_accounts, STRATEGIES
from tg_client import tg
from po_client import po
import engine

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

INDEXES = {
    "signals": [IndexModel([("id", ASCENDING)], name="id", unique=True),
                IndexModel([("received_at", DESCENDING)], name="received_desc")],
    "trades": [IndexModel([("id", ASCENDING)], name="id", unique=True),
               IndexModel([("kind", ASCENDING), ("opened_at", DESCENDING)], name="kind_opened"),
               IndexModel([("status", ASCENDING)], name="status")],
    "virtual_accounts": [IndexModel([("strategy", ASCENDING)], name="strategy", unique=True)],
}

SECRET_FIELDS = ["tg_api_hash", "tg_session", "po_ssid_demo", "po_ssid_real"]

app = FastAPI()
api = APIRouter(prefix="/api")


class SettingsIn(BaseModel):
    strategy: Optional[str] = None
    fixed_amount: Optional[float] = Field(None, ge=1)
    percent: Optional[float] = Field(None, gt=0, le=100)
    mg_base: Optional[float] = Field(None, ge=1)
    mg_multiplier: Optional[float] = Field(None, ge=1)
    mg_max_steps: Optional[int] = Field(None, ge=0, le=10)
    max_trades_per_day: Optional[int] = Field(None, ge=1)
    max_daily_loss: Optional[float] = Field(None, ge=0)
    default_expiry: Optional[int] = Field(None, ge=5)
    signal_tz: Optional[str] = None
    virtual_start_balance: Optional[float] = Field(None, ge=1)
    virtual_payout: Optional[int] = Field(None, ge=1, le=100)
    po_ssid_demo: Optional[str] = None
    po_ssid_real: Optional[str] = None


class SendCodeIn(BaseModel):
    api_id: str
    api_hash: str
    phone: str


class VerifyIn(BaseModel):
    code: str = ""
    password: str = ""


class ChannelItem(BaseModel):
    id: int
    title: str = ""


class ChannelsIn(BaseModel):
    channels: List[ChannelItem]


class ToggleIn(BaseModel):
    enabled: bool


class AccountIn(BaseModel):
    account: str


class TestSignalIn(BaseModel):
    text: str = Field(min_length=1)


def public_settings(s: dict) -> dict:
    out = {k: v for k, v in s.items() if k not in SECRET_FIELDS}
    for k in SECRET_FIELDS:
        out[f"has_{k}"] = bool(s.get(k))
    return out


async def on_tg_message(text: str, channel: str) -> None:
    await engine.process_signal(text, channel)


tg.on_message = on_tg_message


@api.get("/")
async def root():
    return {"message": "ok"}


@api.get("/status")
async def status():
    s = await get_settings()
    bal = None
    if po.connected:
        with suppress(Exception):
            bal = await po.balance()
    return {
        "telegram": {"authorized": tg.authorized, "awaiting_code": tg.pending is not None,
                     "need_password": bool(tg.pending and tg.pending["need_password"]),
                     "user": (tg.me.first_name or tg.me.username) if tg.me else None,
                     "channels": s["tg_channels"]},
        "pocket": {"connected": po.connected, "connecting": po.connecting, "account": po.account or s["po_account"],
                   "is_demo": po.is_demo, "balance": bal, "error": po.error},
        "auto_trade": s["auto_trade"], "strategy": s["strategy"],
    }


@api.get("/settings")
async def read_settings():
    return public_settings(await get_settings())


@api.put("/settings")
async def write_settings(body: SettingsIn):
    fields = body.model_dump(exclude_none=True)
    if "strategy" in fields and fields["strategy"] not in STRATEGIES:
        raise HTTPException(400, "Неизвестная стратегия")
    if "strategy" in fields:
        fields["real_mg_step"] = 0
    if "po_ssid_demo" in fields or "po_ssid_real" in fields:
        po.error = None
    await update_settings(fields)
    return public_settings(await get_settings())


# Telegram
@api.post("/telegram/send-code")
async def tg_send_code(body: SendCodeIn):
    try:
        await tg.send_code(body.api_id.strip(), body.api_hash.strip(), body.phone.strip())
    except Exception as e:
        raise HTTPException(400, f"Не удалось отправить код: {e}")
    await update_settings({"tg_api_id": body.api_id.strip(), "tg_api_hash": body.api_hash.strip(), "tg_phone": body.phone.strip()})
    return {"ok": True}


@api.post("/telegram/verify")
async def tg_verify(body: VerifyIn):
    try:
        session = await tg.verify(body.code.strip(), body.password)
    except Exception as e:
        raise HTTPException(400, f"Ошибка входа: {e}")
    if session is None:
        return {"ok": False, "need_password": True}
    await update_settings({"tg_session": session})
    return {"ok": True}


@api.post("/telegram/cancel")
async def tg_cancel():
    await tg.cancel()
    return {"ok": True}


@api.get("/telegram/dialogs")
async def tg_dialogs():
    if not tg.authorized:
        raise HTTPException(400, "Telegram не подключен")
    return await tg.dialogs()


@api.put("/telegram/channels")
async def tg_channels(body: ChannelsIn):
    channels = [{"id": c.id, "title": c.title or str(c.id)} for c in body.channels]
    await update_settings({"tg_channels": channels})
    tg.channels = {c["id"] for c in channels}
    return {"channels": channels}


@api.post("/telegram/logout")
async def tg_logout():
    await tg.logout()
    await update_settings({"tg_session": ""})
    return {"ok": True}


# Pocket Option
@api.post("/pocket/connect")
async def po_connect(body: AccountIn):
    if body.account not in ("demo", "real"):
        raise HTTPException(400, "account: demo | real")
    s = await get_settings()
    ssid = s["po_ssid_demo"] if body.account == "demo" else s["po_ssid_real"]
    if not ssid:
        raise HTTPException(400, "Сначала сохраните SSID для этого счёта")
    try:
        await po.connect(ssid, body.account)
    except Exception as e:
        raise HTTPException(400, f"Не удалось подключиться к Pocket Option: {po.error or e}")
    await update_settings({"po_account": body.account, "po_autoconnect": True})
    return {"ok": True, "is_demo": po.is_demo, "balance": await po.balance()}


@api.post("/pocket/disconnect")
async def po_disconnect():
    await po.disconnect()
    await update_settings({"po_autoconnect": False})
    return {"ok": True}


@api.post("/bot/auto-trade")
async def bot_toggle(body: ToggleIn):
    await update_settings({"auto_trade": body.enabled})
    return {"auto_trade": body.enabled}


# Signals & trades
@api.post("/signals/test")
async def signal_test(body: TestSignalIn):
    return await engine.process_signal(body.text, "Ручной тест", source="manual")


@api.get("/signals")
async def signals(limit: int = Query(50, ge=1, le=200)):
    return await db.signals.find({}, {"_id": 0}).sort("received_at", -1).limit(limit).to_list(limit)


@api.get("/trades")
async def trades(kind: Optional[str] = None, limit: int = Query(100, ge=1, le=500)):
    q = {"kind": kind} if kind else {}
    return await db.trades.find(q, {"_id": 0}).sort("opened_at", -1).limit(limit).to_list(limit)


def summarize(rows: list) -> dict:
    closed = [r for r in rows if r["status"] == "closed"]
    wins = sum(1 for r in closed if r["result"] == "win")
    losses = sum(1 for r in closed if r["result"] == "loss")
    decided = wins + losses
    return {"trades": len(closed), "wins": wins, "losses": losses,
            "draws": sum(1 for r in closed if r["result"] == "draw"),
            "open": sum(1 for r in rows if r["status"] == "open"),
            "winrate": round(wins / decided * 100, 1) if decided else 0.0,
            "profit": round(sum(r["profit"] or 0 for r in closed), 2)}


@api.get("/stats")
async def stats():
    s = await get_settings()
    accounts = {a["strategy"]: a for a in await db.virtual_accounts.find({}, {"_id": 0}).to_list(10)}
    vrows = await db.trades.find({"kind": "virtual"}, {"_id": 0}).sort("closed_at", 1).to_list(5000)
    strategies = {}
    for st in STRATEGIES:
        rows = [r for r in vrows if r["strategy"] == st]
        acc = accounts.get(st, {"balance": s["virtual_start_balance"], "mg_step": 0})
        strategies[st] = {**summarize(rows), "balance": round(acc["balance"], 2), "mg_step": acc["mg_step"]}
    start = s["virtual_start_balance"]
    cur = {st: start for st in STRATEGIES}
    equity = [{"n": 0, **cur}]
    for r in vrows:
        if r["status"] == "closed" and r.get("balance_after") is not None:
            cur[r["strategy"]] = r["balance_after"]
            equity.append({"n": len(equity), "time": r["closed_at"], **cur})
    prows = await db.trades.find({"kind": "pocket"}, {"_id": 0}).to_list(5000)
    return {"start_balance": start, "strategies": strategies, "equity": equity, "pocket": summarize(prows)}


@api.post("/virtual/reset")
async def virtual_reset():
    await db.trades.delete_many({"kind": "virtual", "status": {"$ne": "open"}})
    await ensure_virtual_accounts(reset=True)
    return {"ok": True}


app.include_router(api)
app.add_middleware(CORSMiddleware, allow_credentials=True,
                   allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
                   allow_methods=["*"], allow_headers=["*"])


async def ensure_indexes():
    for coll, models in INDEXES.items():
        for m in models:
            try:
                await db[coll].create_indexes([m])
            except Exception as exc:
                logger.error("index %s.%s: %s", coll, m.document["name"], exc)


async def autostart():
    s = await get_settings()
    tg.channels = {c["id"] for c in s["tg_channels"]}
    if s["tg_session"] and s["tg_api_id"]:
        try:
            ok = await tg.start(s["tg_session"], s["tg_api_id"], s["tg_api_hash"])
            logger.info("Telegram autostart: %s", ok)
        except Exception as e:
            logger.error("Telegram autostart failed: %s", e)
    if s["po_autoconnect"]:
        ssid = s["po_ssid_demo"] if s["po_account"] == "demo" else s["po_ssid_real"]
        if ssid:
            with suppress(Exception):
                await po.connect(ssid, s["po_account"])


@app.on_event("startup")
async def startup():
    await get_settings()
    await ensure_virtual_accounts()
    await engine.cleanup_interrupted()
    app.state.index_task = asyncio.create_task(ensure_indexes())
    app.state.auto_task = asyncio.create_task(autostart())


@app.on_event("shutdown")
async def shutdown():
    for t in (app.state.index_task, app.state.auto_task):
        t.cancel()
    with suppress(Exception):
        await tg.stop()
    with suppress(Exception):
        await po.disconnect()
    client.close()
