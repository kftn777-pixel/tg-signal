"""Own signals: user uploads chart screenshots + description -> AI turns them into candle rules -> 24/7 scan of all
currency pairs and timeframes -> fires into the normal pipeline as a virtual channel «own:<id>»; losing pair/timeframe
combos are dropped, winners are allowed to trade on Pocket Option."""
import asyncio
import base64
import io
import json
import logging
import os
import time
import uuid
from typing import List, Optional

from llm_client import ImageContent, LlmChat, UserMessage
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

import candle_rules as cr
import storage
from auth import get_current_user
from db import db, get_settings, iso, update_settings

log = logging.getLogger("ownsig")
router = APIRouter(prefix="/api/own")
TFS = [60, 300, 900]
MIN_N, WIN_WR, LOSE_WR = 8, 55.0, 48.0
HIST_MIN = 5
MAX_ASSETS = 20
MIME = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}

RULE_SYS = """Ты — аналитик графиков бинарных опционов. Тебе дают скриншоты типовой ситуации (свечи, индикаторы) и пояснение
трейдера. Найди общее для всех картинок и опиши ситуацию МАШИННЫМИ правилами по последним закрытым свечам.
Верни ТОЛЬКО JSON:
{"direction":"call"|"put","expiry_candles":1..5,"expiry_mode":"fixed"|"stoch_halfwave","stoch":[14,3,3],"timeframe_sec":60|300|900|null,"indicators_seen":["RSI 14", ...],"summary":"1-2 предложения по-русски","conditions":[...]}
expiry_mode="stoch_halfwave" — если трейдер просит время экспирации по длине волны стохастика: бот сам считает среднюю длину полуволны %K (от зоны 80 до зоны 20) на текущей паре; stoch — параметры стохастика.
timeframe_sec — таймфрейм свечей на скриншотах (M1=60, M5=300, M15=900), если виден подпись/шкала; иначе null.
indicators_seen — какие индикаторы видны на картинках (с периодами, если видны); используй их в условиях.
Доступные условия (2-6 штук, все должны выполняться; i=-1 последняя закрытая свеча, -2 предпоследняя):
{"t":"colors","seq":["red","red","green"]}  — цвета последних свечей по порядку от старой к новой; ПОСЛЕДНИЙ элемент = последняя закрытая свеча (i=-1). Если сигнальная свеча (молот, доджи) идёт после серии — включи её в конец seq (например "any" или "doji")
{"t":"rsi","period":14,"op":"<"|">","v":30}
{"t":"stoch","period":14,"smooth":3,"d":3,"line":"k"|"d","op":"<"|">","v":20}  — Stochastic 14 3 3 (как в Pocket Option)
{"t":"stoch_double","period":14,"smooth":3,"d":3,"side":"top"|"bottom","level":80,"lookback":30,"min_dip":5}  — «второй горб»: два пика %K в зоне (выше 80 / ниже 20), провал между ними, сейчас линия разворачивается
{"t":"double","side":"top"|"bottom","lookback":40,"tol_pct":0.15}  — двойная вершина/впадина цены, последняя свеча уходит от второго пика
{"t":"ema_cross","fast":9,"slow":21,"dir":"up"|"down","within":2}
{"t":"price_vs_ema","period":50,"side":"above"|"below"}
{"t":"bb","period":20,"k":2,"side":"upper"|"lower"}  — свеча коснулась/пробила полосу Боллинджера
{"t":"body","i":-1,"op":">"|"<","v":0.6}  — доля тела от размаха свечи
{"t":"wick","i":-1,"side":"upper"|"lower","op":">","v":0.5}  — доля тени от размаха
{"t":"breakout","lookback":20,"side":"high"|"low"}  — закрытие выше максимума/ниже минимума прошлых N свечей
{"t":"level","lookback":30,"side":"support"|"resistance","tol_pct":0.02}  — касание уровня
{"t":"trend","lookback":10,"dir":"up"|"down","min_pct":0.05}
Проверь, что условия не противоречат друг другу для одной и той же свечи. Индикатор Volume (объём) не учитывай вообще — ни в условиях, ни в indicators_seen. Не придумывай условий, которых не видно на картинках или нет в пояснении. Учитывай пояснение трейдера как главное."""


def _uid(u):
    return u["user_id"]


async def _mine(uid: str, sid: str) -> dict:
    d = await db.own_signals.find_one({"user_id": uid, "id": sid}, {"_id": 0})
    if not d:
        raise HTTPException(404, "Сигнал не найден")
    return d


def _cid(sid: str) -> str:
    return f"own:{sid}"


async def _sync_channel(uid: str, d: dict, remove: bool = False) -> None:
    s = await get_settings(uid)
    chs = [c for c in s.get("own_channels", []) if c["id"] != _cid(d["id"])]
    if not remove:
        old = next((c for c in s.get("own_channels", []) if c["id"] == _cid(d["id"])), {})
        chs.append({**old, "id": _cid(d["id"]), "title": f"Свой: {d['name']}", "real": bool(d.get("real")), "parse_mode": "auto"})
    await update_settings(uid, {"own_channels": chs})


async def combo_stats(uid: str, sid: str, hist: dict = None) -> dict:
    sigs = await db.signals.find({"user_id": uid, "channel_id": _cid(sid), "own_combo": {"$exists": True}},
                                 {"_id": 0, "id": 1, "own_combo": 1}).to_list(20000)
    combo_of = {x["id"]: x["own_combo"] for x in sigs}
    out = {}
    for k in set(combo_of.values()):
        out[k] = {"n": 0, "wins": 0, "losses": 0, "fired": 0, "profit": 0.0}
    for k in combo_of.values():
        out[k]["fired"] += 1
    rows = await db.trades.find({"user_id": uid, "signal_id": {"$in": list(combo_of)}, "kind": "virtual", "strategy": "fixed", "status": "closed"},
                                {"_id": 0, "signal_id": 1, "result": 1, "profit": 1}).to_list(20000)
    for r in rows:
        o = out[combo_of[r["signal_id"]]]
        if r.get("result") in ("win", "loss"):
            o["n"] += 1
            o["wins" if r["result"] == "win" else "losses"] += 1
        o["profit"] = round(o["profit"] + (r.get("profit") or 0), 2)
    for k, h in ((hist or {}).get("combos") or {}).items():
        if h.get("n"):
            out.setdefault(k, {"n": 0, "wins": 0, "losses": 0, "fired": 0, "profit": 0.0})["hist"] = {"n": h["n"], "wr": h["wr"]}
    for o in out.values():
        o["wr"] = round(o["wins"] / o["n"] * 100, 1) if o["n"] else None
        h = o.get("hist") or {}
        if o["n"] >= MIN_N:
            o["status"] = "winner" if o["wr"] >= WIN_WR else "loser" if o["wr"] < LOSE_WR else "explore"
        else:
            o["status"] = "loser_hist" if h.get("n", 0) >= HIST_MIN and h["wr"] < LOSE_WR else "explore"
    return out


def _view(d: dict) -> dict:
    r = d.get("rules") or {}
    h = d.get("history") or {}
    if h.get("running") and (d["user_id"], d["id"]) not in _hist_busy:
        d = {**d, "history": {**h, "running": False, "error": h.get("error") or "проверка прервана (перезапуск сервера) — запустите ещё раз"}}
    return {**d, "rules_text": [cr.describe(k) for k in r.get("conditions", [])]}


@router.get("/signals")
async def list_signals(u: dict = Depends(get_current_user)):
    out = []
    for d in await db.own_signals.find({"user_id": _uid(u)}, {"_id": 0}).sort("created_at", -1).to_list(100):
        st = await combo_stats(_uid(u), d["id"], d.get("history"))
        out.append({**_view(d), "combos": st, "stage_tfs": stage_tfs(d, st), "expand_n": EXPAND_N})
    return out


class SigIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    description: str = Field("", max_length=3000)


@router.post("/signals")
async def create(body: SigIn, u: dict = Depends(get_current_user)):
    d = {"id": str(uuid.uuid4())[:8], "user_id": _uid(u), "name": body.name.strip(), "description": body.description.strip(), "images": [],
         "rules": None, "active": False, "real": False, "timeframes": TFS, "created_at": iso()}
    await db.own_signals.insert_one(dict(d))
    await _sync_channel(_uid(u), d)
    return _view(d)


class SigUpd(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=60)
    description: Optional[str] = Field(None, max_length=3000)
    active: Optional[bool] = None
    real: Optional[bool] = None
    timeframes: Optional[List[int]] = None
    rules: Optional[dict] = None


@router.put("/signals/{sid}")
async def update(sid: str, body: SigUpd, u: dict = Depends(get_current_user)):
    d = await _mine(_uid(u), sid)
    upd = body.model_dump(exclude_none=True)
    if "rules" in upd:
        upd["rules"] = _clean(upd["rules"])
    if "timeframes" in upd:
        upd["timeframes"] = [t for t in upd["timeframes"] if t in TFS] or TFS
    if upd.get("active") and not d.get("rules"):
        raise HTTPException(400, "Сначала обучите сигнал по картинкам")
    await db.own_signals.update_one({"id": sid}, {"$set": upd})
    d.update(upd)
    await _sync_channel(_uid(u), d)
    return _view(d)


@router.delete("/signals/{sid}")
async def delete(sid: str, u: dict = Depends(get_current_user)):
    d = await _mine(_uid(u), sid)
    await db.own_signals.delete_one({"id": sid})
    await _sync_channel(_uid(u), d, remove=True)
    return {"ok": True}


@router.post("/signals/{sid}/images")
async def upload(sid: str, files: List[UploadFile] = File(...), u: dict = Depends(get_current_user)):
    d = await _mine(_uid(u), sid)
    if len(d["images"]) + len(files) > 20:
        raise HTTPException(400, "Не больше 20 картинок на сигнал")
    batch = []
    for f in files:
        ext = (f.filename or "").rsplit(".", 1)[-1].lower()
        if ext not in MIME:
            raise HTTPException(400, f"{f.filename}: нужен PNG, JPG или WEBP")
        data = await f.read()
        if len(data) > 8 * 1024 * 1024:
            raise HTTPException(400, f"{f.filename}: больше 8 МБ")
        batch.append((f, ext, data))
    added = []
    for f, ext, data in batch:
        res = await asyncio.to_thread(storage.put_object, f"{storage.APP}/own/{_uid(u)}/{uuid.uuid4()}.{ext}", data, MIME[ext])
        added.append({"id": str(uuid.uuid4())[:8], "path": res["path"], "ct": MIME[ext], "name": f.filename, "note": ""})
    await db.own_signals.update_one({"id": sid}, {"$push": {"images": {"$each": added}}})
    return {"added": added}


class NoteIn(BaseModel):
    note: str = Field("", max_length=500)


@router.put("/signals/{sid}/images/{iid}")
async def note_image(sid: str, iid: str, body: NoteIn, u: dict = Depends(get_current_user)):
    await _mine(_uid(u), sid)
    await db.own_signals.update_one({"id": sid, "images.id": iid}, {"$set": {"images.$.note": body.note.strip()}})
    return {"ok": True}


@router.delete("/signals/{sid}/images/{iid}")
async def del_image(sid: str, iid: str, u: dict = Depends(get_current_user)):
    await _mine(_uid(u), sid)
    await db.own_signals.update_one({"id": sid}, {"$pull": {"images": {"id": iid}}})
    return {"ok": True}


class OwnChIn(BaseModel):
    mult: Optional[float] = Field(None, gt=0, le=20)
    priority: Optional[str] = Field(None, pattern="^(|signal|manual)$")
    schedule: Optional[str] = Field(None, pattern="^(always|auto|custom)$")
    hours: Optional[List[int]] = None
    exp_override: Optional[bool] = None
    exp_override_s: Optional[int] = Field(None, ge=5, le=14400)


@router.get("/channels")
async def own_channels(u: dict = Depends(get_current_user)):
    return (await get_settings(_uid(u))).get("own_channels", [])


@router.put("/channels/{sid}")
async def own_channel_set(sid: str, body: OwnChIn, u: dict = Depends(get_current_user)):
    """Same trading settings as Telegram channels (multiplier, priority, schedule, own expiry)."""
    uid = _uid(u)
    d = await _mine(uid, sid)
    s = await get_settings(uid)
    if not any(c["id"] == _cid(sid) for c in s.get("own_channels", [])):
        await _sync_channel(uid, d)
        s = await get_settings(uid)
    chs = s.get("own_channels", [])
    for c in chs:
        if c["id"] == _cid(sid):
            c.update(body.model_dump(exclude_unset=True))
    await update_settings(uid, {"own_channels": chs})
    return next(c for c in chs if c["id"] == _cid(sid))


@router.get("/signals/{sid}/images/{iid}")
async def image(sid: str, iid: str, u: dict = Depends(get_current_user)):
    d = await _mine(_uid(u), sid)
    im = next((x for x in d["images"] if x["id"] == iid), None)
    if not im:
        raise HTTPException(404, "Картинка не найдена")
    data, _ = await asyncio.to_thread(storage.get_object, im["path"])
    return Response(content=data, media_type=im["ct"], headers={"Cache-Control": "private, max-age=86400"})


def _json(raw: str) -> dict:
    return json.loads(raw[raw.find("{"):raw.rfind("}") + 1])


def _clean(r: dict) -> dict:
    conds = [k for k in (r.get("conditions") or []) if isinstance(k, dict) and k.get("t") in
             ("colors", "rsi", "stoch", "stoch_double", "double", "ema_cross", "price_vs_ema", "bb", "body", "wick", "breakout", "level", "trend")][:6]
    if not conds or r.get("direction") not in ("call", "put"):
        raise HTTPException(422, "ИИ не смог выделить правила — добавьте картинок или подробнее опишите ситуацию")
    tf = r.get("timeframe_sec")
    return {"direction": r["direction"], "expiry_candles": max(1, min(5, int(r.get("expiry_candles") or 1))), "summary": str(r.get("summary", ""))[:400],
            "timeframe": tf if tf in TFS else None, "expiry_mode": "stoch_halfwave" if r.get("expiry_mode") == "stoch_halfwave" else "fixed",
            "stoch": [int(x) for x in (r.get("stoch") or [14, 3, 3])][:3], "indicators": [str(x)[:40] for x in (r.get("indicators_seen") or [])][:8], "conditions": conds}


@router.post("/signals/{sid}/train")
async def train(sid: str, u: dict = Depends(get_current_user)):
    d = await _mine(_uid(u), sid)
    if not d["images"] and not (d.get("description") or "").strip():
        raise HTTPException(400, "Загрузите картинку или подробно опишите ситуацию")
    imgs = []
    for im in d["images"][:12]:
        data, _ = await asyncio.to_thread(storage.get_object, im["path"])
        imgs.append(ImageContent(image_base64=base64.b64encode(data).decode()))
    notes = "\n".join(f"Картинка {i + 1}: {im['note']}" for i, im in enumerate(d["images"][:12]) if im.get("note"))
    chat = LlmChat(api_key=os.environ.get("OPENAI_API_KEY", ""), session_id=f"own-{uuid.uuid4()}", system_message=RULE_SYS).with_model("openai", "gpt-4.1")
    try:
        hint = "" if imgs else "\nКартинок нет — построй правила только по пояснению трейдера."
        raw = await chat.send_message(UserMessage(text=f"Название: {d['name']}\nПояснение трейдера: {d['description'] or '—'}\n{notes}{hint}", file_contents=imgs))
        parsed = _json(raw)
    except Exception as e:
        log.warning("own train %s: %s", sid, e)
        raise HTTPException(502, "ИИ не ответил или ответил не по формату — попробуйте ещё раз")
    rules = _clean(parsed)
    upd = {"rules": rules, "trained_at": iso(), "base_tf": rules["timeframe"] or 60, "history": {}}
    await db.own_signals.update_one({"id": sid}, {"$set": upd})
    asyncio.create_task(run_history(_uid(u), sid))
    return _view({**d, **upd})


async def _assets(po) -> list:
    rows = await asyncio.wait_for(po.client.active_assets(), 20)
    fx = [a for a in rows if a.get("asset_type") == "currency" and a.get("is_active", True) and (a.get("payout") or 0) >= 70]
    fx.sort(key=lambda a: -(a.get("payout") or 0))
    return [a["symbol"] for a in fx[:MAX_ASSETS]]


async def _candles(po, assets: list, tf: int, count: int) -> dict:
    data = await asyncio.wait_for(po.client.candles_many(assets, tf, count=count, timeout=40), 45)
    for a, rows in list(data.items())[:1]:
        log.info("own candles %s: %s ... %s", a, rows[:1], rows[-1:])
    return {a: [{k: float(r[k]) for k in ("open", "high", "low", "close")} for r in rows if r.get("close") is not None and r.get("open") is not None]
            for a, rows in data.items() if rows}


HIST_PAGES = 3
_POOL = None


def _pool():
    """Separate process for backtests: no GIL contention with the event loop (Telegram/PO stay responsive)."""
    global _POOL
    if _POOL is None:
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor
        _POOL = ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn"))
    return _POOL
_hist_busy: set = set()


def _norm(rows: list) -> list:
    out = []
    for r in rows or []:
        t = r.get("time") or r.get("timestamp")
        if t is None or r.get("close") is None or r.get("open") is None:
            continue
        out.append({"time": int(float(t)), **{k: float(r[k]) for k in ("open", "high", "low", "close")}})
    return out


async def _history(po, a: str, tf: int) -> list:
    c = _norm(await asyncio.wait_for(po.client.candles(a, tf, 300), 40))
    for _ in range(HIST_PAGES - 1):
        if not c:
            break
        try:
            older = _norm(await asyncio.wait_for(po.client.candles(a, tf, tf * 300, end_time=c[0]["time"]), 40))
        except Exception as e:
            log.info("own hist page %s %s: %s", a, tf, e)
            break
        older = [x for x in older if x["time"] < c[0]["time"]]
        if not older:
            break
        c = sorted({x["time"]: x for x in older}.values(), key=lambda x: x["time"]) + c
    return c


async def run_history(uid: str, sid: str) -> None:
    """Replay the rules on ~600 past candles of every pair and allowed timeframe (slow: PO serves candles one pair at a time)."""
    from hub import po_for
    if (uid, sid) in _hist_busy:
        return
    po = po_for(uid)
    d = await db.own_signals.find_one({"user_id": uid, "id": sid}, {"_id": 0})
    if not d or not d.get("rules") or not po.connected:
        return
    _hist_busy.add((uid, sid))
    t0, combos, candles_n = time.time(), {}, 0
    await db.own_signals.update_one({"id": sid}, {"$set": {"history": {"running": True, "started": iso()}}})
    try:
        assets = await _assets(po)
        for tf in d.get("timeframes") or TFS:
            for a in assets:
                try:
                    c = await _history(po, a, tf)
                except Exception as e:
                    log.info("own hist %s %s: %s", a, tf, e)
                    continue
                candles_n += len(c)
                await db.own_candles.update_one({"user_id": uid, "asset": a, "tf": tf}, {"$set": {"candles": c, "at": iso()}}, upsert=True)
                b = await asyncio.get_running_loop().run_in_executor(_pool(), cr.backtest, c, d["rules"])
                combos[f"{a}|{tf}"] = {**b, "candles": len(c)}
        w, n = sum(x["wins"] for x in combos.values()), sum(x["n"] for x in combos.values())
        res = {"running": False, "at": iso(), "combos": combos, "n": n, "wr": round(w / n * 100, 1) if n else None,
               "pairs": len(combos), "candles": candles_n, "secs": round(time.time() - t0)}
    except Exception as e:
        res = {**(d.get("history") or {}), "running": False, "error": str(e)[:200] or type(e).__name__, "at": iso()}
    finally:
        _hist_busy.discard((uid, sid))
    log.info("own history %s: %s", sid, {k: v for k, v in res.items() if k != "combos"})
    await db.own_signals.update_one({"id": sid}, {"$set": {"history": res}})
    if (d.get("corr") or {}).get("on") and not res.get("error"):
        import owncorr
        asyncio.create_task(owncorr.run_correction(uid, sid))


@router.post("/signals/{sid}/history")
async def history_now(sid: str, u: dict = Depends(get_current_user)):
    from hub import po_for
    d = await _mine(_uid(u), sid)
    if not d.get("rules"):
        raise HTTPException(400, "Сначала обучите сигнал")
    if not po_for(_uid(u)).connected:
        raise HTTPException(400, "Подключите Pocket Option — нужны свечи")
    asyncio.create_task(run_history(_uid(u), sid))
    return {"running": True}


async def nightly(sigs_by_user: dict) -> None:
    from datetime import datetime
    from zoneinfo import ZoneInfo
    for uid, sigs in sigs_by_user.items():
        tz = ZoneInfo((await get_settings(uid))["signal_tz"])
        now_l = datetime.now(tz)
        if now_l.hour != 3:
            continue
        for d in sigs:
            last = (d.get("history") or {}).get("at")
            if not last or datetime.fromisoformat(last).astimezone(tz).date() < now_l.date():
                asyncio.create_task(run_history(uid, d["id"]))


def _text(asset: str, direction: str, minutes: int) -> str:
    base = asset.replace("_otc", "")
    return f"{base[:3]}/{base[3:6]}{' OTC' if asset.endswith('_otc') else ''} {'вверх' if direction == 'call' else 'вниз'} M{minutes}"


def candle_png(title: str, c: list) -> bytes:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(8, 4), facecolor="#0a0a0a")
    ax.set_facecolor("#0a0a0a")
    ax.tick_params(colors="#a1a1aa", labelsize=7)
    for sp in ax.spines.values():
        sp.set_color("#27272a")
    for i, x in enumerate(c):
        col = "#00E676" if x["close"] >= x["open"] else "#FF3B30"
        ax.vlines(i, x["low"], x["high"], color=col, linewidth=0.8)
        ax.bar(i, abs(x["close"] - x["open"]) or (x["high"] - x["low"]) * 0.02, bottom=min(x["open"], x["close"]), color=col, width=0.7)
    ax.axvline(len(c) - 1, color="#FACC15", linewidth=0.6, linestyle="--")
    ax.set_title(title, color="#fafafa", fontsize=10, loc="left")
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=100, facecolor=fig.get_facecolor())
    plt.close(fig)
    return buf.getvalue()


_last: dict = {}


async def fire(uid: str, d: dict, asset: str, tf: int, c: list, status: str) -> None:
    import engine
    import watch
    r = d["rules"]
    exp = cr.expiry_for(c, r)
    minutes = max(1, tf * exp // 60)
    text = _text(asset, r["direction"], minutes)
    combo = f"{asset}|{tf}"
    virt = status != "winner"
    await db.own_signals.update_one({"id": d["id"]}, {"$push": {"fires": {"$each": [{"at": iso(), "combo": combo, "text": text, "status": status, "exp": exp}], "$slice": -30}}})
    asyncio.create_task(engine.process_signal(uid, text, _cid(d["id"]), extra={"own_combo": combo, "own_virtual_only": virt}))
    cap = f"🎯 Свой сигнал «{d['name']}»: {text} · ТФ {tf // 60}м · {'только виртуально (проверка пары)' if virt else 'пара в плюсе — торгуем'}"
    try:
        png = await asyncio.to_thread(candle_png, f"{d['name']} · {asset} · {tf // 60}м", c[-50:])
        await watch.send_photo(uid, png, cap)
    except Exception as e:
        log.warning("own photo: %s", e)


EXPAND_N = 20


def stage_tfs(d: dict, stats: dict) -> list:
    """First only the screenshot timeframe; once it has EXPAND_N closed virtual trades — all allowed timeframes."""
    base = d.get("base_tf") or 60
    n = sum(o["n"] for k, o in stats.items() if k.endswith(f"|{base}"))
    allowed = d.get("timeframes") or TFS
    hist_done = bool((d.get("history") or {}).get("combos"))
    return allowed if hist_done or n >= EXPAND_N or base not in allowed else [base]


async def scan_user(uid: str, sigs: list) -> None:
    from hub import po_for
    po = po_for(uid)
    if not po.connected:
        log.info("own scan %s: Pocket Option не подключён", uid)
        return
    minute = int(time.time() // 60)
    stats = {d["id"]: await combo_stats(uid, d["id"], d.get("history")) for d in sigs}
    use = {d["id"]: stage_tfs(d, stats[d["id"]]) for d in sigs}
    tfs = sorted({tf for v in use.values() for tf in v if minute % (tf // 60) == 0})
    if not tfs:
        return
    assets = await _assets(po)
    for tf in tfs:
        t0 = time.time()
        data = await _candles(po, assets, tf, 80)
        log.info("own scan %s tf=%s: %s/%s пар за %.1f с", uid, tf, len(data), len(assets), time.time() - t0)
        for d in sigs:
            if tf not in use[d["id"]]:
                continue
            for a, c in data.items():
                key = (d["id"], a, tf)
                st = stats[d["id"]].get(f"{a}|{tf}", {}).get("status", "explore")
                if st in ("loser", "loser_hist") or _last.get(key, 0) > time.time() or time.gmtime().tm_hour in (d["rules"].get("skip_hours_utc") or []) \
                        or not cr.match(c, d["rules"]):
                    continue
                _last[key] = time.time() + tf * (cr.expiry_for(c, d["rules"]) + 1)
                await fire(uid, d, a, tf, c, st)


@router.post("/signals/{sid}/fire")
async def fire_now(sid: str, u: dict = Depends(get_current_user)):
    """Ручной поиск ситуации прямо из системы, без Telegram: лучшая пара на каждый включённый ТФ."""
    from hub import po_for
    uid = _uid(u)
    d = await _mine(uid, sid)
    if not d.get("rules"):
        raise HTTPException(400, "Сначала обучите сигнал по картинкам или описанию")
    po = po_for(uid)
    if not po.connected:
        raise HTTPException(400, "Pocket Option не подключён — котировки недоступны")
    stats = await combo_stats(uid, sid, d.get("history"))
    assets = await _assets(po)
    fired, checked = [], 0
    for tf in d.get("timeframes") or TFS:
        data = await _candles(po, assets, tf, 80)
        best = None
        for a, c in data.items():
            checked += 1
            st = stats.get(f"{a}|{tf}", {}).get("status", "explore")
            if st in ("loser", "loser_hist") or time.gmtime().tm_hour in (d["rules"].get("skip_hours_utc") or []) \
                    or not cr.match(c, d["rules"]):
                continue
            if best is None or (st == "winner" and best[2] != "winner"):
                best = (a, c, st)
        if best:
            a, c, st = best
            _last[(sid, a, tf)] = time.time() + tf * (cr.expiry_for(c, d["rules"]) + 1)
            await fire(uid, d, a, tf, c, st)
            fired.append({"asset": a, "tf": tf, "status": st})
    return {"fired": len(fired), "checked": checked, "signals": fired}


async def scan_loop() -> None:
    while True:
        await asyncio.sleep(60 - time.time() % 60 + 3)
        try:
            by, trained = {}, {}
            for d in await db.own_signals.find({"rules": {"$ne": None}}, {"_id": 0}).to_list(500):
                trained.setdefault(d["user_id"], []).append(d)
                if d.get("active"):
                    by.setdefault(d["user_id"], []).append(d)
            await nightly(trained)
            for uid, sigs in by.items():
                try:
                    await scan_user(uid, sigs)
                except Exception as e:
                    log.warning("own scan %s: %s", uid, e)
        except Exception as e:
            log.warning("own loop: %s", e)


