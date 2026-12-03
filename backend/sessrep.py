"""Разбор сессии Goodtrade-подобных каналов: после окончания сессии — каждая сделка подробно + итог в Telegram."""
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException

from auth import get_current_user
from db import db, get_settings, iso, now
from recon import _chan, _uid, compute
from session_parser import END

log = logging.getLogger("sessrep")
router = APIRouter(prefix="/api/recon/session")
GAP = 40 * 60
RES = {"win": "✅ плюс", "loss": "❌ минус", "draw": "➖ ничья"}
MATCH = {"ok": "вошли вовремя", "late": "вошли с опозданием", "against": "вошли ПРОТИВ трейдера", "missed": "не вошли", "our_only": "вошли без сигнала трейдера"}


def is_session_ch(ch: dict) -> bool:
    return "goodtrade" in (ch.get("title") or "").lower()


async def last_session(uid: str, cid: int, force: bool = False):
    since = iso(now() - timedelta(hours=14))
    sigs = await db.signals.find({"user_id": uid, "channel_id": cid, "received_at": {"$gte": since}},
                                 {"_id": 0, "received_at": 1, "text": 1}).sort("received_at", 1).to_list(5000)
    if not sigs:
        return None
    ts = [datetime.fromisoformat(x["received_at"]).timestamp() for x in sigs]
    i = len(ts) - 1
    while i > 0 and ts[i] - ts[i - 1] <= GAP:
        i -= 1
    start, end = ts[i], ts[-1]
    idle = now().timestamp() - end
    done = idle > GAP or (END.search(sigs[-1].get("text") or "") and idle > 180)
    if not force and (not done or idle > 8 * 3600):
        return None
    return start, end


def _pf(v):
    return "—" if v is None else f"{v:.5f}".rstrip("0").rstrip(".")


def trade_line(n: int, t: dict, tz) -> str:
    hm = datetime.fromtimestamp(t["ts"], tz).strftime("%H:%M:%S")
    dr = "⬆ вверх" if t["direction"] == "call" else "⬇ вниз"
    kind = f"перекрытие {t['stage']}" if t.get("overlap") else "вход"
    out = [f"#{n} {hm} {t.get('po_asset') or t.get('asset') or 'пара ?'} {dr} · {kind} · {t.get('expiry', 60)} с"]
    if t.get("trader", True):
        c = t.get("candle")
        mv = ""
        if t.get("open") is not None and t.get("close") is not None:
            mv = f" ({_pf(t['open'])} → {_pf(t['close'])}, {t['close'] - t['open']:+.5f})"
        out.append(f"  Свеча PO: {RES.get(c, 'нет данных')}{mv}")
        if t.get("reported"):
            agree = "свеча не проверена" if c not in ("win", "loss", "draw") else "совпал со свечой" if t["reported"] == c else "НЕ совпал со свечой"
            out.append(f"  Отчёт трейдера: {RES.get(t['reported'], t['reported'])} — {agree}")
        if t.get("late_s", 0) > 3:
            out.append(f"  Сообщение пришло через {t['late_s']} с после входа трейдера")
    o = t.get("our")
    if o:
        res = RES.get(o.get("result"), o.get("status") or "открыта")
        pl = f", {o['profit']:+.2f}" if o.get("profit") is not None else ""
        acc = f" [{str(o.get('account') or '').upper()}]" if o.get("account") else ""
        out.append(f"  Мы: {MATCH.get(t.get('match'), '')} ({o['offset_s']:+} с){acc} → {res}{pl}" + (f" — {o['error']}" if o.get("error") else ""))
        if t.get("trader", True) and t.get("candle") in ("win", "loss") and o.get("result") in ("win", "loss") and o["result"] != t["candle"]:
            out.append("  ⚠️ Наш результат отличается от свечи трейдера — вход по другой цене/времени")
    else:
        out.append(f"  Мы: не вошли — {(t.get('why') or 'причина неизвестна')[:160]}")
    return "\n".join(out)


async def build(uid: str, cid: int, start: float, end: float, s: dict) -> list:
    tz = ZoneInfo(s["signal_tz"])
    ch = _chan(s, cid) or {}
    trades, _ = await compute(uid, cid, datetime.fromtimestamp(start - 120, timezone.utc).isoformat(), s)
    trades = [t for t in trades if start - 120 <= t["ts"] <= end + 300]
    if not trades:
        return []
    from recon import summarize
    m = summarize([t for t in trades if t.get("trader", True)], tz)
    a, b = datetime.fromtimestamp(start, tz), datetime.fromtimestamp(end, tz)
    head = f"📊 Разбор сессии {ch.get('title') or cid} · {a:%d.%m %H:%M}–{b:%H:%M}"
    lines = [trade_line(i + 1, t, tz) for i, t in enumerate(trades)]
    wr = lambda v: "—" if v is None else f"{v}%"  # noqa: E731
    ours = [t["our"] for t in trades if t.get("our")]
    wins = sum(o.get("result") == "win" for o in ours)
    losses = sum(o.get("result") == "loss" for o in ours)
    cnt = {}
    for t in trades:
        k = t.get("po_asset") or t.get("asset") or "?"
        cnt[k] = cnt.get(k, 0) + 1
    pairs = ", ".join(f"{k} {v}" for k, v in sorted(cnt.items(), key=lambda x: -x[1])[:5])
    our_wr = round(wins / (wins + losses) * 100, 1) if wins + losses else None
    our_pl = round(sum(o.get("profit") or 0 for o in ours), 2)
    summ = [f"🧾 Итог сессии {ch.get('title') or cid} · {a:%H:%M}–{b:%H:%M} ({int((end - start) // 60)} мин)",
            f"Трейдер: сделок {m['trades']}, WR по свечам {wr(m['trader_wr'])} (с 1-го раза {wr(m['first_wr'])}, серии {wr(m['series_wr'])}, перекрытий {m['overlaps']})",
            f"Отчёты трейдера совпали со свечами: {wr(m['report_agree'])} из {m['reports']}" if m["reports"] else "Отчётов трейдера не было",
            f"Мы: вошли {m['our_n']}/{m['trades']} ({wr(m['coverage'])}) — вовремя {m['exact']}, поздно {m['late']}, против {m['against']}, пропущено {m['missed']}",
            f"Наш результат: {wins} плюс / {losses} минус, WR {wr(our_wr)}, P/L {our_pl:+.2f}" + (f", сдвиг входа {m['offset_avg']} с" if m["offset_avg"] is not None else ""),
            f"Пары: {pairs}"]
    extra = sum(t.get("match") == "our_only" for t in trades)
    if extra:
        summ.append(f"Входы без сигнала трейдера: {extra}")
    if m["checked"] < m["trades"]:
        summ.append(f"⚠️ Свечи Pocket Option проверены для {m['checked']} из {m['trades']} сделок трейдера")
    if m["missed"]:
        summ.append("Главная потеря — пропущенные входы: проверьте причины выше")
    elif m["late"] > m["exact"]:
        summ.append("Главная потеря — опоздание входа: проверьте пинг и задержку сообщений")
    return _chunks(head, lines) + ["\n".join(summ)]


def _chunks(head: str, lines: list, size: int = 3500) -> list:
    out, cur = [], head
    for ln in lines:
        if len(cur) + len(ln) + 2 > size:
            out.append(cur)
            cur = head + " (продолжение)"
        cur += "\n\n" + ln
    out.append(cur)
    return out


async def send(uid: str, cid: int, parts: list) -> None:
    from reports import send_tg
    for p in parts:
        await send_tg(uid, p)


async def tick() -> None:
    from hub import tg_for
    async for s in db.settings.find({"session_report": {"$ne": False}, "tg_session": {"$nin": ["", None]}, "focus": {"$exists": False}}, {"_id": 1}):
        uid = s["_id"]
        if not tg_for(uid).authorized:
            continue
        s = await get_settings(uid)
        for ch in s["tg_channels"]:
            if not is_session_ch(ch) or ch.get("enabled") is False:
                continue
            try:
                ses = await last_session(uid, ch["id"])
                if not ses:
                    continue
                key = {"user_id": uid, "channel_id": ch["id"], "start": int(ses[0])}
                if await db.session_reports.find_one(key):
                    continue
                await db.session_reports.insert_one({**key, "end": int(ses[1]), "sent_at": iso()})
                parts = await build(uid, ch["id"], *ses, s)
                if parts:
                    await send(uid, ch["id"], parts)
            except Exception as e:
                log.warning("session report %s %s: %s", uid, ch.get("id"), e)


@router.get("/{cid}")
async def preview(cid: int, u: dict = Depends(get_current_user)):
    uid = _uid(u)
    s = await get_settings(uid)
    if not _chan(s, cid):
        raise HTTPException(404, "Канал не найден")
    ses = await last_session(uid, cid, force=True)
    parts = await build(uid, cid, *ses, s) if ses else []
    return {"parts": parts, "enabled": s.get("session_report") is not False,
            "channels": [{"id": c["id"], "title": c.get("title")} for c in s["tg_channels"] if is_session_ch(c)]}


@router.post("/{cid}/send")
async def send_now(cid: int, u: dict = Depends(get_current_user)):
    from hub import tg_for
    uid = _uid(u)
    if not tg_for(uid).authorized:
        raise HTTPException(400, "Telegram не подключен — отправить разбор некуда")
    s = await get_settings(uid)
    if not _chan(s, cid):
        raise HTTPException(404, "Канал не найден")
    ses = await last_session(uid, cid, force=True)
    parts = await build(uid, cid, *ses, s) if ses else []
    if not parts:
        raise HTTPException(400, "За последние 14 часов сессии с сделками не найдено")
    await send(uid, cid, parts)
    return {"sent": len(parts)}
