import os
import json
import hmac
import uuid
import hashlib
import asyncio
import logging
from datetime import timedelta
import httpx
from fastapi import APIRouter, HTTPException, Request, Depends
from pydantic import BaseModel
from pymongo import ReturnDocument
from db import db, now, iso, get_config
from auth import get_current_user, access_info, _parse_dt

log = logging.getLogger("billing")
router = APIRouter(prefix="/api")

USDT_TRC20 = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
NP_API = "https://api.nowpayments.io/v1"


def env(k):
    return os.environ.get(k, "").strip()


def cryptopay_secret() -> str:
    return hashlib.sha256(("cp-webhook:" + env("CRYPTO_PAY_TOKEN")).encode()).hexdigest()[:32]


async def methods() -> dict:
    cfg = await get_config()
    return {"nowpayments": bool(env("NOWPAYMENTS_API_KEY") and env("NOWPAYMENTS_IPN_SECRET")),
            "cryptopay": bool(env("CRYPTO_PAY_TOKEN")),
            "trc20": bool(cfg.get("trc20_wallet"))}


async def grant(order_id: str, extra: dict) -> bool:
    order = await db.orders.find_one_and_update(
        {"order_id": order_id, "status": "pending"},
        {"$set": {"status": "paid", "paid_at": iso(), **extra}}, projection={"_id": 0},
        return_document=ReturnDocument.AFTER)
    if not order:
        return False
    u = await db.users.find_one({"user_id": order["user_id"]}, {"_id": 0})
    start = max(_parse_dt(u.get("sub_until")) or now(), now())
    await db.users.update_one({"user_id": u["user_id"]}, {"$set": {"sub_until": iso(start + timedelta(days=order["days"]))}})
    log.info("subscription granted %s +%s days", u["email"], order["days"])
    await reward_referrer(u)
    return True


async def reward_referrer(u: dict) -> None:
    if not u.get("referred_by") or u.get("ref_rewarded"):
        return
    res = await db.users.update_one({"user_id": u["user_id"], "ref_rewarded": {"$ne": True}}, {"$set": {"ref_rewarded": True}})
    if not res.modified_count:
        return
    days = int((await get_config()).get("referral_days", 7))
    r = await db.users.find_one({"user_id": u["referred_by"]}, {"_id": 0})
    if not r:
        return
    start = max(_parse_dt(r.get("sub_until")) or now(), now())
    await db.users.update_one({"user_id": r["user_id"]}, {"$set": {"sub_until": iso(start + timedelta(days=days))},
                                                          "$inc": {"ref_days_earned": days}})
    log.info("referral reward %s +%s days", r["email"], days)


class CheckoutIn(BaseModel):
    plan: str
    method: str


@router.get("/billing/plans")
async def plans(u: dict = Depends(get_current_user)):
    cfg = await get_config()
    return {"plans": cfg["plans"], "methods": await methods(), "trial_days": cfg["trial_days"], "access": access_info(u)}


async def _np_invoice(order: dict, origin: str) -> dict:
    body = {"price_amount": order["amount"], "price_currency": "usd", "pay_currency": "usdttrc20",
            "order_id": order["order_id"], "order_description": f"Подписка {order['plan_title']}",
            "ipn_callback_url": f"{origin}/api/webhooks/nowpayments",
            "success_url": f"{origin}/billing", "cancel_url": f"{origin}/billing", "is_fixed_rate": True}
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.post(f"{NP_API}/invoice", json=body, headers={"x-api-key": env("NOWPAYMENTS_API_KEY")})
    if r.is_error:
        raise HTTPException(502, f"NOWPayments: {r.text[:200]}")
    d = r.json()
    return {"invoice_id": str(d["id"]), "pay_url": d["invoice_url"]}


async def _cp_call(method: str, data: dict) -> dict:
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.post(f"{env('CRYPTO_PAY_BASE').rstrip('/')}/{method}", json=data,
                         headers={"Crypto-Pay-API-Token": env("CRYPTO_PAY_TOKEN")})
    body = r.json()
    if not body.get("ok"):
        raise HTTPException(502, f"Crypto Pay: {body.get('error')}")
    return body["result"]


async def _cp_invoice(order: dict) -> dict:
    inv = await _cp_call("createInvoice", {
        "currency_type": "crypto", "asset": "USDT", "amount": f"{order['amount']:.2f}",
        "description": f"Подписка {order['plan_title']}", "payload": order["order_id"],
        "allow_comments": False, "allow_anonymous": False, "expires_in": 3600})
    return {"invoice_id": str(inv["invoice_id"]), "pay_url": inv.get("bot_invoice_url") or inv.get("web_app_invoice_url")}


async def _trc20_amount(price: float) -> int:
    base = int(round(price * 1_000_000))
    for _ in range(50):
        units = base + (uuid.uuid4().int % 999 + 1) * 1000
        if not await db.orders.find_one({"method": "trc20", "status": "pending", "expected_units": units}):
            return units
    raise HTTPException(503, "Не удалось подобрать уникальную сумму, попробуйте позже")


@router.post("/billing/checkout")
async def checkout(body: CheckoutIn, request: Request, u: dict = Depends(get_current_user)):
    cfg = await get_config()
    plan = cfg["plans"].get(body.plan)
    if not plan:
        raise HTTPException(400, "Неизвестный тариф")
    if not (await methods()).get(body.method):
        raise HTTPException(400, "Этот способ оплаты пока не настроен")
    origin = request.headers.get("origin") or f"https://{request.headers.get('host')}"
    order = {"order_id": uuid.uuid4().hex, "user_id": u["user_id"], "email": u["email"], "plan": body.plan,
             "plan_title": plan["title"], "days": int(plan["days"]), "amount": float(plan["price"]),
             "method": body.method, "status": "pending", "created_at": iso(),
             "expires_at": iso(now() + timedelta(hours=1))}
    if body.method == "nowpayments":
        order.update(await _np_invoice(order, origin))
    elif body.method == "cryptopay":
        order.update(await _cp_invoice(order))
    else:
        units = await _trc20_amount(order["amount"])
        order.update({"expected_units": units, "pay_amount": units / 1_000_000, "wallet": cfg["trc20_wallet"]})
    await db.orders.insert_one(dict(order))
    order.pop("_id", None)
    return order


async def check_trc20(order: dict) -> bool:
    if _parse_dt(order["expires_at"]) < now():
        await db.orders.update_one({"order_id": order["order_id"], "status": "pending"}, {"$set": {"status": "expired"}})
        return False
    created_ms = int(_parse_dt(order["created_at"]).timestamp() * 1000) - 120_000
    headers = {"Accept": "application/json"}
    if env("TRONGRID_API_KEY"):
        headers["TRON-PRO-API-KEY"] = env("TRONGRID_API_KEY")
    params = {"only_confirmed": "true", "only_to": "true", "limit": "200", "contract_address": USDT_TRC20,
              "min_timestamp": created_ms}
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.get(f"https://api.trongrid.io/v1/accounts/{order['wallet']}/transactions/trc20", params=params, headers=headers)
    if r.status_code != 200:
        return False
    for row in r.json().get("data", []):
        if (row.get("to") == order["wallet"] and row.get("token_info", {}).get("address") == USDT_TRC20
                and int(row.get("value", "-1")) == order["expected_units"]):
            if await db.orders.find_one({"tx_id": row["transaction_id"]}):
                continue
            return await grant(order["order_id"], {"tx_id": row["transaction_id"], "from": row.get("from")})
    return False


async def check_cryptopay(order: dict) -> bool:
    res = await _cp_call("getInvoices", {"invoice_ids": order["invoice_id"]})
    items = res.get("items", []) if isinstance(res, dict) else res
    for inv in items:
        if str(inv["invoice_id"]) == order["invoice_id"]:
            if inv["status"] == "paid" and inv.get("asset") == "USDT" and float(inv["amount"]) >= order["amount"]:
                return await grant(order["order_id"], {"paid_asset": inv.get("paid_asset", "USDT")})
            if inv["status"] == "expired":
                await db.orders.update_one({"order_id": order["order_id"], "status": "pending"}, {"$set": {"status": "expired"}})
    return False


async def reconcile(order: dict) -> None:
    try:
        if order["method"] == "trc20":
            await check_trc20(order)
        elif order["method"] == "cryptopay" and env("CRYPTO_PAY_TOKEN"):
            await check_cryptopay(order)
        elif order["method"] == "nowpayments" and _parse_dt(order["expires_at"]) + timedelta(days=1) < now():
            await db.orders.update_one({"order_id": order["order_id"], "status": "pending"}, {"$set": {"status": "expired"}})
    except Exception as e:
        log.warning("reconcile %s: %s", order["order_id"], e)


@router.get("/referrals")
async def referrals(u: dict = Depends(get_current_user)):
    cfg = await get_config()
    friends = await db.users.find({"referred_by": u["user_id"]}, {"_id": 0, "email": 1, "created_at": 1, "ref_rewarded": 1}).to_list(1000)
    masked = [{"email": f["email"][:2] + "***@" + f["email"].split("@")[-1], "created_at": f["created_at"], "paid": bool(f.get("ref_rewarded"))} for f in friends]
    return {"ref_code": u.get("ref_code"), "reward_days": int(cfg.get("referral_days", 7)), "friends": masked,
            "days_earned": u.get("ref_days_earned", 0)}


@router.get("/billing/orders")
async def my_orders(u: dict = Depends(get_current_user)):
    return await db.orders.find({"user_id": u["user_id"]}, {"_id": 0}).sort("created_at", -1).limit(20).to_list(20)


@router.get("/billing/orders/{order_id}")
async def order_status(order_id: str, u: dict = Depends(get_current_user)):
    o = await db.orders.find_one({"order_id": order_id, "user_id": u["user_id"]}, {"_id": 0})
    if not o:
        raise HTTPException(404, "Заказ не найден")
    if o["status"] == "pending":
        await reconcile(o)
        o = await db.orders.find_one({"order_id": order_id}, {"_id": 0})
    return o


def _np_sig_ok(body: dict, sig: str) -> bool:
    canon = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    exp = hmac.new(env("NOWPAYMENTS_IPN_SECRET").encode(), canon, hashlib.sha512).hexdigest()
    return bool(sig) and hmac.compare_digest(exp, sig.strip())


@router.post("/webhooks/nowpayments")
async def np_ipn(request: Request):
    try:
        body = json.loads(await request.body())
    except json.JSONDecodeError:
        raise HTTPException(400, "Invalid JSON")
    if not env("NOWPAYMENTS_IPN_SECRET") or not isinstance(body, dict) or not _np_sig_ok(body, request.headers.get("x-nowpayments-sig", "")):
        raise HTTPException(401, "Invalid signature")
    order = await db.orders.find_one({"order_id": body.get("order_id"), "method": "nowpayments"}, {"_id": 0})
    if not order:
        raise HTTPException(404, "Unknown order")
    status = body.get("payment_status")
    await db.orders.update_one({"order_id": order["order_id"]}, {"$set": {"payment_status": status, "payment_id": str(body.get("payment_id"))}})
    if status == "finished" and float(body.get("price_amount", 0)) >= order["amount"]:
        await grant(order["order_id"], {})
    elif status in ("failed", "expired", "refunded"):
        await db.orders.update_one({"order_id": order["order_id"], "status": "pending"}, {"$set": {"status": status}})
    return {"ok": True}


@router.post("/webhooks/cryptopay/{secret}")
async def cp_webhook(secret: str, request: Request):
    raw = await request.body()
    token = env("CRYPTO_PAY_TOKEN")
    if not token or not hmac.compare_digest(secret, cryptopay_secret()):
        raise HTTPException(404, "Not found")
    exp = hmac.new(hashlib.sha256(token.encode()).digest(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(exp, request.headers.get("crypto-pay-api-signature", "")):
        raise HTTPException(401, "Invalid signature")
    upd = json.loads(raw)
    inv = upd.get("payload") or {}
    if upd.get("update_type") == "invoice_paid" and inv.get("asset") == "USDT":
        order = await db.orders.find_one({"order_id": inv.get("payload"), "invoice_id": str(inv.get("invoice_id"))}, {"_id": 0})
        if order and float(inv.get("amount", 0)) >= order["amount"]:
            await grant(order["order_id"], {"paid_asset": inv.get("paid_asset", "USDT")})
    return {"ok": True}


async def poller() -> None:
    while True:
        try:
            pending = await db.orders.find({"status": "pending", "method": {"$in": ["trc20", "cryptopay", "nowpayments"]}}, {"_id": 0}).to_list(200)
            for o in pending:
                await reconcile(o)
        except Exception as e:
            log.warning("poller: %s", e)
        await asyncio.sleep(30)
