import os
import uuid
import bcrypt
import jwt
import httpx
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, HTTPException, Request, Response, Depends
from pydantic import BaseModel, Field
from db import db, now, iso, get_config, ensure_virtual_accounts

ALG = "HS256"
router = APIRouter(prefix="/api/auth")


def hash_password(p: str) -> str:
    return bcrypt.hashpw(p.encode(), bcrypt.gensalt()).decode()


def verify_password(p: str, h: str) -> bool:
    return bool(h) and bcrypt.checkpw(p.encode(), h.encode())


def _token(uid: str, kind: str, delta: timedelta) -> str:
    return jwt.encode({"sub": uid, "type": kind, "exp": now() + delta}, os.environ["JWT_SECRET"], algorithm=ALG)


def set_auth_cookies(resp: Response, uid: str) -> None:
    opts = dict(httponly=True, secure=True, samesite="none", path="/")
    resp.set_cookie("access_token", _token(uid, "access", timedelta(minutes=15)), max_age=900, **opts)
    resp.set_cookie("refresh_token", _token(uid, "refresh", timedelta(days=7)), max_age=604800, **opts)


def _parse_dt(v):
    if not v:
        return None
    d = datetime.fromisoformat(v) if isinstance(v, str) else v
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def access_info(u: dict) -> dict:
    trial, sub = _parse_dt(u.get("trial_until")), _parse_dt(u.get("sub_until"))
    n = now()
    admin = u.get("role") == "admin"
    active_sub = bool(sub and sub > n)
    active_trial = bool(trial and trial > n)
    return {"full_access": admin or active_sub or active_trial, "is_admin": admin,
            "sub_until": iso(sub) if sub else None, "trial_until": iso(trial) if trial else None,
            "active_sub": active_sub, "active_trial": active_trial and not active_sub}


def public_user(u: dict) -> dict:
    return {"user_id": u["user_id"], "email": u["email"], "name": u.get("name", ""), "role": u.get("role", "user"),
            "picture": u.get("picture"), "has_password": bool(u.get("password_hash")), "lang": u.get("lang"), **access_info(u)}


async def get_current_user(request: Request) -> dict:
    token = request.cookies.get("access_token")
    auth = request.headers.get("Authorization", "")
    if not token and auth.startswith("Bearer "):
        token = auth[7:]
    if not token:
        raise HTTPException(401, "Не авторизован")
    try:
        payload = jwt.decode(token, os.environ["JWT_SECRET"], algorithms=[ALG])
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Сессия истекла")
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Неверный токен")
    if payload.get("type") != "access":
        raise HTTPException(401, "Неверный токен")
    u = await db.users.find_one({"user_id": payload["sub"]}, {"_id": 0})
    if not u:
        raise HTTPException(401, "Пользователь не найден")
    return u


async def require_admin(u: dict = Depends(get_current_user)) -> dict:
    if u.get("role") != "admin":
        raise HTTPException(403, "Только для администратора")
    return u


async def create_user(email: str, name: str, password_hash=None, picture=None, role="user", ref: str = "") -> dict:
    cfg = await get_config()
    referrer = await db.users.find_one({"ref_code": ref.strip().lower()}, {"_id": 0, "user_id": 1}) if ref else None
    u = {"user_id": f"user_{uuid.uuid4().hex[:12]}", "email": email, "name": name, "picture": picture,
         "password_hash": password_hash, "role": role, "created_at": iso(),
         "trial_until": iso(now() + timedelta(days=cfg["trial_days"])), "sub_until": None,
         "ref_code": uuid.uuid4().hex[:8], "referred_by": referrer["user_id"] if referrer else None, "ref_rewarded": False}
    await db.users.insert_one(dict(u))
    await ensure_virtual_accounts(u["user_id"])
    return u


class RegisterIn(BaseModel):
    email: str = Field(min_length=3)
    password: str = Field(min_length=6)
    name: str = ""
    ref: str = ""


class LoginIn(BaseModel):
    email: str
    password: str


class SessionIn(BaseModel):
    session_id: str
    ref: str = ""


class ChangeIn(BaseModel):
    current_password: str = ""
    new_password: str = Field(min_length=6)


@router.post("/register")
async def register(body: RegisterIn, response: Response):
    email = body.email.strip().lower()
    if await db.users.find_one({"email": email}):
        raise HTTPException(400, "Этот e-mail уже зарегистрирован")
    u = await create_user(email, body.name or email.split("@")[0], hash_password(body.password), ref=body.ref)
    set_auth_cookies(response, u["user_id"])
    return public_user(u)


@router.post("/login")
async def login(body: LoginIn, request: Request, response: Response):
    email = body.email.strip().lower()
    ident = f"login:{email}"
    att = await db.login_attempts.find_one({"identifier": ident})
    if att and att.get("count", 0) >= 5 and _parse_dt(att["last"]) > now() - timedelta(minutes=15):
        raise HTTPException(429, "Слишком много попыток. Попробуйте через 15 минут")
    u = await db.users.find_one({"email": email}, {"_id": 0})
    if not u or not verify_password(body.password, u.get("password_hash") or ""):
        await db.login_attempts.update_one({"identifier": ident}, {"$inc": {"count": 1}, "$set": {"last": iso()}}, upsert=True)
        raise HTTPException(401, "Неверный e-mail или пароль")
    await db.login_attempts.delete_one({"identifier": ident})
    set_auth_cookies(response, u["user_id"])
    return public_user(u)


@router.post("/google-session")
async def google_session(body: SessionIn, response: Response):
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.get("https://demobackend.emergentagent.com/auth/v1/env/oauth/session-data",
                        headers={"X-Session-ID": body.session_id})
    if r.status_code != 200:
        raise HTTPException(401, "Не удалось войти через Google")
    data = r.json()
    email = data["email"].lower()
    u = await db.users.find_one({"email": email}, {"_id": 0})
    if not u:
        u = await create_user(email, data.get("name", ""), picture=data.get("picture"), ref=body.ref)
    else:
        await db.users.update_one({"email": email}, {"$set": {"picture": data.get("picture"), "name": u.get("name") or data.get("name", "")}})
    await db.user_sessions.insert_one({"user_id": u["user_id"], "session_token": data["session_token"],
                                       "expires_at": iso(now() + timedelta(days=7)), "created_at": iso()})
    set_auth_cookies(response, u["user_id"])
    return public_user(u)


@router.post("/refresh")
async def refresh(request: Request, response: Response):
    token = request.cookies.get("refresh_token")
    try:
        payload = jwt.decode(token or "", os.environ["JWT_SECRET"], algorithms=[ALG])
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Сессия истекла")
    if payload.get("type") != "refresh" or not await db.users.find_one({"user_id": payload["sub"]}):
        raise HTTPException(401, "Сессия истекла")
    set_auth_cookies(response, payload["sub"])
    return {"ok": True}


@router.get("/me")
async def me(u: dict = Depends(get_current_user)):
    return public_user(u)


class LangIn(BaseModel):
    lang: str = Field(pattern="^(ru|en)$")


@router.put("/lang")
async def set_lang(body: LangIn, u: dict = Depends(get_current_user)):
    await db.users.update_one({"user_id": u["user_id"]}, {"$set": {"lang": body.lang}})
    return public_user({**u, "lang": body.lang})


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie("access_token", path="/")
    response.delete_cookie("refresh_token", path="/")
    return {"ok": True}


@router.post("/change-password")
async def change_password(body: ChangeIn, u: dict = Depends(get_current_user)):
    if u.get("password_hash") and not verify_password(body.current_password, u["password_hash"]):
        raise HTTPException(400, "Текущий пароль неверный")
    await db.users.update_one({"user_id": u["user_id"]}, {"$set": {"password_hash": hash_password(body.new_password)}})
    return {"ok": True}


class ForgotIn(BaseModel):
    email: str = Field(max_length=200)


class ResetIn(BaseModel):
    email: str = ""
    code: str = ""
    token: str = ""
    new_password: str = Field(min_length=6, max_length=128)


class LinkIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)


RESET_MSG = "Если такой аккаунт есть, письмо с кодом и ссылкой уже отправлено на почту (проверьте «Спам»)"
LINK_MSG = "Если такой аккаунт есть, ссылка для входа уже отправлена на почту (проверьте «Спам»)"


def _sha(v: str) -> str:
    import hashlib
    return hashlib.sha256(v.encode()).hexdigest()


def _base(request: Request) -> str:
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
    return f"https://{host}"


async def _new_link(uid: str, purpose: str) -> str:
    import secrets
    tok = secrets.token_urlsafe(32)
    await db.email_tokens.delete_many({"user_id": uid, "purpose": purpose})
    await db.email_tokens.insert_one({"hash": _sha(tok), "user_id": uid, "purpose": purpose, "created_at": iso(),
                                      "expires_at": iso(now() + timedelta(minutes=15))})
    return tok


async def _throttle(uid: str, purpose: str) -> None:
    old = await db.email_tokens.find_one({"user_id": uid, "purpose": purpose})
    if old and _parse_dt(old["created_at"]) > now() - timedelta(seconds=60):
        raise HTTPException(429, "Письмо уже отправлено — подождите минуту")


async def _take_link(tok: str, purpose: str):
    t = await db.email_tokens.find_one_and_delete({"hash": _sha(tok), "purpose": purpose})
    if not t or _parse_dt(t["expires_at"]) < now():
        raise HTTPException(400, "Ссылка недействительна или устарела — запросите новую")
    return t["user_id"]


@router.post("/forgot")
async def forgot(body: ForgotIn, request: Request):
    """E-mail with a 6-digit code + one-time link to set a new password (code also to Telegram «Saved Messages» if connected)."""
    import secrets
    import mailer
    email = body.email.strip().lower()
    u = await db.users.find_one({"email": email}, {"_id": 0, "user_id": 1, "email": 1})
    if not u:
        return {"ok": True, "message": RESET_MSG}
    await _throttle(u["user_id"], "reset")
    code = f"{secrets.randbelow(10**6):06d}"
    tok = await _new_link(u["user_id"], "reset")
    await db.password_reset_tokens.replace_one({"user_id": u["user_id"]}, {
        "user_id": u["user_id"], "code_hash": hash_password(code), "created_at": iso(), "attempts": 0,
        "expires_at": iso(now() + timedelta(minutes=15)), "code": code, "sent": False}, upsert=True)
    await mailer.send_reset(u["email"], code, f"{_base(request)}/reset?t={tok}")
    await send_reset_codes(u["user_id"])
    return {"ok": True, "message": RESET_MSG}


@router.post("/login-link")
async def login_link(body: ForgotIn, request: Request):
    import mailer
    email = body.email.strip().lower()
    u = await db.users.find_one({"email": email}, {"_id": 0, "user_id": 1, "email": 1})
    if not u:
        return {"ok": True, "message": LINK_MSG}
    await _throttle(u["user_id"], "login")
    tok = await _new_link(u["user_id"], "login")
    await mailer.send_login_link(u["email"], f"{_base(request)}/auth/link?t={tok}")
    return {"ok": True, "message": LINK_MSG}


@router.post("/link-login")
async def link_login(body: LinkIn, response: Response):
    uid = await _take_link(body.token, "login")
    u = await db.users.find_one({"user_id": uid}, {"_id": 0})
    if not u:
        raise HTTPException(400, "Аккаунт не найден")
    await db.login_attempts.delete_one({"identifier": f"login:{u['email']}"})
    set_auth_cookies(response, uid)
    return public_user(u)


async def send_reset_codes(uid: str | None = None) -> None:
    """Telegram copy of the reset code, sent by the process that holds the Telegram connection."""
    from engine import send_tg
    from hub import tg_for
    q = {"sent": False, "expires_at": {"$gt": iso()}, **({"user_id": uid} if uid else {})}
    async for t in db.password_reset_tokens.find(q, {"_id": 0}):
        if not tg_for(t["user_id"]).authorized:
            continue
        await send_tg(t["user_id"], f"🔑 Код сброса пароля SIGNAL//TRADER: {t['code']}\nДействует 15 минут. Если вы не запрашивали сброс — ничего не делайте.", translate=False)
        await db.password_reset_tokens.update_one({"user_id": t["user_id"]}, {"$set": {"sent": True}, "$unset": {"code": ""}})


@router.post("/reset")
async def reset(body: ResetIn, response: Response):
    if body.token:
        uid = await _take_link(body.token, "reset")
    else:
        email = body.email.strip().lower()
        u = await db.users.find_one({"email": email}, {"_id": 0, "user_id": 1})
        t = u and await db.password_reset_tokens.find_one({"user_id": u["user_id"]}, {"_id": 0})
        if not t or _parse_dt(t["expires_at"]) < now() or t.get("attempts", 0) >= 5:
            raise HTTPException(400, "Код недействителен или истёк — запросите новый")
        if not verify_password(body.code.strip(), t["code_hash"]):
            await db.password_reset_tokens.update_one({"user_id": u["user_id"]}, {"$inc": {"attempts": 1}})
            raise HTTPException(400, "Неверный код")
        uid = u["user_id"]
    await db.users.update_one({"user_id": uid}, {"$set": {"password_hash": hash_password(body.new_password)}})
    await db.password_reset_tokens.delete_one({"user_id": uid})
    await db.email_tokens.delete_many({"user_id": uid, "purpose": "reset"})
    u = await db.users.find_one({"user_id": uid}, {"_id": 0})
    await db.login_attempts.delete_one({"identifier": f"login:{u['email']}"})
    set_auth_cookies(response, uid)
    return public_user(u)


async def ensure_ref_codes() -> None:
    async for x in db.users.find({"ref_code": {"$exists": False}}, {"user_id": 1}):
        await db.users.update_one({"user_id": x["user_id"]}, {"$set": {"ref_code": uuid.uuid4().hex[:8]}})


async def seed_admin() -> str:
    email = os.environ["ADMIN_EMAIL"].lower()
    u = await db.users.find_one({"email": email}, {"_id": 0})
    if not u:
        u = await create_user(email, "Admin", hash_password(os.environ["ADMIN_PASSWORD"]), role="admin")
    elif u.get("role") != "admin":
        await db.users.update_one({"email": email}, {"$set": {"role": "admin"}})
    return u["user_id"]
