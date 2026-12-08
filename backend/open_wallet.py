"""Explicit SSID connection: short-lived encrypted staging, account preview, then confirmation."""
import asyncio
import base64
import hashlib
import json
import os
import secrets
from datetime import timedelta
from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from pymongo import ReturnDocument
from cryptography.fernet import Fernet
from auth import get_current_user
from db import db, get_settings, update_settings, now, iso

router = APIRouter(prefix="/api/pocket/open-wallet")


def cipher():
    # Domain separation from the existing application secret; no new credential to provision.
    key = hashlib.sha256(b"signal-hub/open-wallet/v1\0" + os.environ["JWT_SECRET"].encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


class WalletView(BaseModel):
    request_id: str
    state: str
    account: str | None = None
    broker_uid: str | None = None
    error: str | None = None


class SsidInput(BaseModel):
    ssid: str = Field(min_length=10, max_length=5000)


class ExtensionInput(SsidInput):
    request_id: str = Field(min_length=20, max_length=100)


class ConnectInput(BaseModel):
    confirm_real: bool = False


def public(doc):
    return WalletView(request_id=doc["id"], state=doc["state"], account=doc.get("account"),
                      broker_uid=doc.get("broker_uid"), error=doc.get("error"))


@router.post("/requests", response_model=WalletView)
async def begin(u: dict = Depends(get_current_user)):
    uid = u["user_id"]
    if await db.wallet_requests.count_documents({"user_id": uid, "created_at": {"$gt": iso(now() - timedelta(minutes=10))}}) >= 20:
        raise HTTPException(429, "Слишком много запросов подключения; подождите несколько минут")
    doc = {"id": secrets.token_urlsafe(32), "user_id": uid, "state": "waiting", "created_at": iso(), "expires_at": now() + timedelta(minutes=5)}
    await db.wallet_requests.insert_one(dict(doc))
    return public(doc)


async def stage(uid, request_id, raw):
    from po_client import fix_ssid
    try:
        ssid = fix_ssid(raw)
        auth = json.loads(ssid[2:])[1]
        if auth.get("isDemo") not in (0, 1, False, True) or "isDemo" not in auth or not auth.get("uid"):
            raise ValueError("Не указан тип счёта")
        account = "demo" if auth["isDemo"] else "real"
    except (ValueError, KeyError, TypeError):
        raise HTTPException(400, "Нужен полный торговый SSID с session, uid и isDemo; сокет графика не подходит")
    doc = await db.wallet_requests.find_one_and_update(
        {"user_id": uid, "id": request_id, "state": "waiting", "expires_at": {"$gt": now()}},
        {"$set": {"state": "ready", "account": account, "broker_uid": str(auth["uid"]), "sealed": cipher().encrypt(ssid.encode()).decode()}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not doc:
        raise HTTPException(409, "Запрос устарел или уже использован — начните подключение заново")
    return public(doc)


@router.post("/capture", response_model=WalletView)
async def capture(body: ExtensionInput, x_ext_token: str = Header(None)):
    from ytext import _uid
    return await stage(await _uid(x_ext_token), body.request_id, body.ssid)


@router.post("/{request_id}/manual", response_model=WalletView)
async def manual(request_id: str, body: SsidInput, u: dict = Depends(get_current_user)):
    return await stage(u["user_id"], request_id, body.ssid)


@router.get("/{request_id}", response_model=WalletView)
async def status(request_id: str, u: dict = Depends(get_current_user)):
    doc = await db.wallet_requests.find_one({"user_id": u["user_id"], "id": request_id, "expires_at": {"$gt": now()}}, {"_id": 0})
    if not doc:
        raise HTTPException(404, "Запрос не найден или срок ожидания истёк")
    return public(doc)


@router.post("/{request_id}/connect", response_model=WalletView, status_code=202)
async def connect(request_id: str, body: ConnectInput, tasks: BackgroundTasks, u: dict = Depends(get_current_user)):
    uid = u["user_id"]
    doc = await db.wallet_requests.find_one({"user_id": uid, "id": request_id, "state": "ready", "expires_at": {"$gt": now()}}, {"_id": 0})
    if not doc:
        raise HTTPException(409, "Запрос устарел, ещё не готов или уже использован")
    if doc["account"] == "real" and not body.confirm_real:
        raise HTTPException(400, "Подтвердите подключение REAL-счёта")
    claimed = await db.wallet_requests.find_one_and_update({"user_id": uid, "id": request_id, "state": "ready", "expires_at": {"$gt": now()}},
        {"$set": {"state": "connecting"}}, projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not claimed:
        raise HTTPException(409, "Подключение уже запущено")
    tasks.add_task(connect_staged, uid, claimed)
    return public(claimed)


async def connect_staged(uid, doc):
    from placement_gate import lock
    from hub import po_for
    from po_client import _FAIL
    import watch
    q = {"user_id": uid, "id": doc["id"]}
    try:
        async with lock(uid):
            s = await get_settings(uid)
            if (s.get("recovery_running_until") or "") > iso():
                raise RuntimeError("Сначала завершите восстановление торговли")
            active = await db.trades.find_one({"user_id": uid, "kind": {"$in": ["pocket", "test"]},
                "po_acc": {"$exists": False}, "status": {"$in": ["open", "reconciling"]}}, {"_id": 0, "id": 1})
            if active:
                raise RuntimeError("Есть открытые или неподтверждённые сделки основного счёта — сначала завершите сверку")
            # Connection does not authorize trading. Existing scheduled entries also observe this flag at submission.
            await update_settings(uid, {"auto_trade": False})
            ssid = cipher().decrypt(doc["sealed"].encode()).decode()
            _FAIL.pop(hash(ssid), None)
            po = po_for(uid)
            try:
                await asyncio.wait_for(po.connect(ssid, doc["account"]), 90)
                if po.is_demo != (doc["account"] == "demo"):
                    await po.disconnect()
                    raise ValueError("account mismatch")
            except Exception:
                raise RuntimeError("Pocket Option не подтвердил подключение. Получите свежий SSID открытого кошелька") from None
            fields = {f"po_ssid_{doc['account']}": ssid, f"po_uid_{doc['account']}": doc["broker_uid"],
                      "po_account": doc["account"], "po_autoconnect": True, "auto_trade": False}
            fields.update(watch.on_ssid_saved(s, fields))
            await update_settings(uid, fields)
            await db.wallet_requests.update_one(q, {"$set": {"state": "connected"}, "$unset": {"sealed": ""}})
    except Exception as e:
        # Only controlled messages are returned. Broker exceptions/SSID never leave this module.
        message = str(e) if isinstance(e, RuntimeError) else "Не удалось подключить кошелёк; попробуйте снова"
        await db.wallet_requests.update_one(q, {"$set": {"state": "error", "error": message}, "$unset": {"sealed": ""}})