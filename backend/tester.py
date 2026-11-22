"""Internal system tester: checks every part (server, Telegram, channels, Pocket Option, AI, limits, extra accounts,
YouTube, own signals) and returns what is wrong plus concrete steps / one-click fixes. Optional $1 DEMO test trade."""
import asyncio
import time
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from auth import access_info, get_current_user
from db import db, get_settings, iso, now

router = APIRouter(prefix="/api/tester")


def _c(key, title, level, detail, hint=None, fix=None):
    return {"key": key, "title": title, "level": level, "detail": detail, "hint": hint, "fix": fix}


async def _timed(coro, t=15):
    t0 = time.time()
    r = await asyncio.wait_for(coro, t)
    return r, round((time.time() - t0) * 1000)


async def check_server() -> dict:
    try:
        _, ms = await _timed(db.command("ping"), 5)
        return _c("server", "Сервер и база данных", "ok", f"отвечают · {ms} мс")
    except Exception as e:
        return _c("server", "Сервер и база данных", "fail", f"база не отвечает: {e}", "Подождите минуту и повторите. Если не прошло — напишите в поддержку.")


async def check_telegram(uid: str, s: dict) -> list:
    import elog
    from hub import tg_for
    t = await elog._tg_check(uid, s)
    live = t["ok"] and tg_for(uid).authorized
    lvl = "ok" if live else "fail" if s.get("tg_channels") else "warn"
    out = [_c("telegram", "Telegram-аккаунт", lvl, t["detail"] if live or t["detail"] != "не подключён (не настроен)" else "не подключён — сообщения каналов не читаются",
              t.get("hint") or (None if live else "Войдите в Telegram на панели «Telegram» (по коду или QR-коду)."), t.get("fix"))]
    chs = s.get("tg_channels", [])
    if not chs:
        out.append(_c("tg_channels", "Каналы сигналов", "warn", "ни один канал не выбран", "Добавьте каналы на панели «Telegram» → «Каналы»."))
        return out
    since = iso(now() - timedelta(hours=48))
    silent = []
    for c in chs:
        last = await db.signals.find_one({"user_id": uid, "channel_id": c["id"]}, {"_id": 0, "received_at": 1}, sort=[("received_at", -1)])
        if not last or last["received_at"] < since:
            silent.append(c.get("title") or str(c["id"]))
    off = [c.get("title") for c in chs if c.get("real") is False]
    lvl = "warn" if silent else "ok"
    det = f"{len(chs)} каналов" + (f" · молчат 48 ч: {', '.join(silent[:6])}" if silent else " · все присылали сообщения за 48 ч") + (f" · ставки выключены: {', '.join(off[:5])}" if off else "")
    hint = "Если канал точно публиковал сигналы — проверьте, что вы в нём состоите (аккаунт Telegram не вышел из канала) и что нет второго входа с той же сессией." if silent else None
    out.append(_c("tg_channels", "Каналы сигналов", lvl, det, hint))
    return out


async def check_pocket(uid: str, s: dict) -> list:
    import elog
    import watch
    from hub import po_for
    p = await elog._po_check(uid, s)
    po = po_for(uid)
    has = s.get("po_ssid_demo") or s.get("po_ssid_real")
    out = [_c("pocket", "Pocket Option · основной счёт", "ok" if po.connected and p["ok"] else ("warn" if not has else "fail"), p["detail"],
              p.get("hint") or (None if p["ok"] else "Вставьте свежий SSID на панели «Pocket Option» (как получить — там же, «Как получить SSID?»)."), p.get("fix"))]
    for acc, v in watch.ssid_view(s).items():
        lvl = {"ok": "ok", "soon": "warn", "bad": "fail"}[v["level"]]
        det = f"{acc.upper()} · возраст {v['age_h'] or '—'} ч" + (f" · обычно живёт {v['life_h']} ч, осталось ≈{v['left_h']} ч" if v.get("life_h") else "") + (f" · ошибка: {v['error']}" if v.get("error") else "")
        out.append(_c(f"ssid_{acc}", f"SSID {acc.upper()}", lvl, det, None if lvl == "ok" else "Скоро истечёт или уже не работает — войдите в Pocket Option в браузере и вставьте новый SSID."))
    if po.connected:
        try:
            pay, ms = await _timed(po.payout("EURUSD_otc"), 8)
            out.append(_c("po_data", "Котировки и выплаты PO", "ok" if pay else "warn", f"выплата EUR/USD OTC {pay}% · {ms} мс", None if pay else "Выплата не читается — переподключите Pocket Option.", None if pay else "po_reconnect"))
        except Exception as e:
            out.append(_c("po_data", "Котировки и выплаты PO", "fail", f"не отвечает: {e or type(e).__name__}", "Нажмите «Исправить» — бот переподключится.", "po_reconnect"))
    return out


async def check_trading(uid: str, s: dict) -> list:
    import engine
    user = await db.users.find_one({"user_id": uid}, {"_id": 0})
    out = [_c("auto", "Автоторговля", "ok" if s.get("auto_trade") else "warn", "включена" if s.get("auto_trade") else "выключена — сигналы играют только на внутреннем демо",
              None if s.get("auto_trade") else "Включите «Автоторговля» на панели бота, если нужны ставки в Pocket Option.")]
    acc = access_info(user)
    out.append(_c("access", "Подписка", "ok" if acc["full_access"] else "fail", "активна" if acc["full_access"] else "нет полного доступа — реальные ставки не ставятся",
                  None if acc["full_access"] else "Оформите подписку в разделе «Подписка»."))
    blk = engine.block_active(s)
    if blk:
        out.append(_c("pause", "Пауза после проигрышей", "warn", f"все каналы на паузе: {blk['n']} проигрышей подряд в «{blk['title']}»", "Нажмите «Разблокировать» на панели бота или дождитесь окончания паузы."))
    g = await engine.daily_guard(uid, s)
    out.append(_c("limits", "Дневные лимиты", "warn" if g else "ok", g or f"не достигнуты (сделок/день {s['max_trades_per_day']}, убыток/день {s['max_daily_loss']})",
                  "Лимит сбросится в полночь; при необходимости увеличьте его в настройках бота." if g else None))
    return out


async def check_ai() -> dict:
    from signal_parser import parse_signal
    try:
        r, ms = await _timed(parse_signal("Заходим: евро доллар OTC, покупка, время 2 минуты"), 40)
        ok = r.get("is_signal") and r.get("direction") == "call"
        return _c("ai", "ИИ-распознавание сигналов", "ok" if ok else "warn", f"тестовый сигнал понят как {r.get('asset')} {r.get('direction')} {r.get('expiry_seconds')}с · {ms} мс",
                  None if ok else "ИИ ответил неточно — повторите тест; если повторяется, откройте «ИИ» у канала и добавьте исправления.")
    except Exception as e:
        msg = str(e)
        hint = "Закончился баланс ключа ИИ: Профиль → Universal Key → пополнить." if "budget" in msg.lower() or "balance" in msg.lower() else "ИИ временно недоступен — повторите через пару минут."
        return _c("ai", "ИИ-распознавание сигналов", "fail", f"ошибка: {msg[:150]}", hint)


async def check_extra(uid: str, s: dict) -> list:
    import poaccounts
    out = []
    for a in s.get("po_accounts", []):
        if not a.get("ssid"):
            out.append(_c(f"poacc_{a['id']}", f"Счёт «{a['name']}»", "warn", "SSID не введён — его каналы не торгуют", "Откройте счёт на панели «Отдельные счета» и вставьте SSID."))
            continue
        m = await poaccounts.connected(uid, a)
        out.append(_c(f"poacc_{a['id']}", f"Счёт «{a['name']}»", "ok" if m.connected else "fail",
                      f"{a['account'].upper()} · {'подключён' if m.connected else 'не подключается: ' + str(m.error)} · каналов {len(a.get('channels', []))}",
                      None if m.connected else "SSID устарел — вставьте новый SSID этого счёта.", None if m.connected else f"poacc:{a['id']}"))
    return out


async def check_youtube(s: dict) -> list:
    yt = s.get("yt_channels", [])
    if not yt:
        return []
    return [_c("youtube", "YouTube-эфиры", "ok" if s.get("yt_cookies") else "warn", f"{len(yt)} каналов · cookies {'загружены' if s.get('yt_cookies') else 'нет'}",
               None if s.get("yt_cookies") else "Установите расширение Chrome для автозагрузки cookies (панель «YouTube-эфиры» → «Автозагрузка») или загрузите файл вручную.")]


async def check_own(uid: str, po_ok: bool) -> list:
    act = await db.own_signals.count_documents({"user_id": uid, "active": True})
    if not act:
        return []
    return [_c("own", "Свои сигналы", "ok" if po_ok else "fail", f"мониторинг 24/7: {act}" + ("" if po_ok else " · не работает без Pocket Option"),
               None if po_ok else "Подключите Pocket Option — свечи берутся оттуда.", None if po_ok else "po_reconnect")]


async def demo_trade(uid: str) -> dict:
    from hub import po_for
    po = po_for(uid)
    if not po.connected:
        return _c("demo_trade", "Тестовая ставка DEMO", "fail", "Pocket Option не подключён", "Сначала устраните ошибку подключения выше.", "po_reconnect")
    if not po.is_demo:
        return _c("demo_trade", "Тестовая ставка DEMO", "warn", "основной счёт сейчас REAL — тестовую ставку не ставлю", "Переключите счёт на DEMO на панели «Pocket Option» и повторите тест.")
    try:
        (tid, ms) = await _timed(po.place("EURUSD_otc", "call", 1, 60), 20)
        return _c("demo_trade", "Тестовая ставка DEMO", "ok", f"ставка $1 EUR/USD OTC вверх 1 мин открыта · id {tid} · {ms} мс")
    except Exception as e:
        return _c("demo_trade", "Тестовая ставка DEMO", "fail", f"ставка не открылась: {e}", "Если «not active» — пара закрыта, повторите позже; иначе вставьте новый SSID.")


class RunIn(BaseModel):
    demo_trade: bool = False


@router.post("/run")
async def run(body: RunIn, u: dict = Depends(get_current_user)):
    from hub import po_for
    uid, t0 = u["user_id"], time.time()
    s = await get_settings(uid)
    checks = [await check_server()]
    parts = await asyncio.gather(check_telegram(uid, s), check_pocket(uid, s), check_trading(uid, s), check_ai(), check_extra(uid, s), check_youtube(s),
                                 return_exceptions=True)
    for p in parts:
        if isinstance(p, Exception):
            checks.append(_c("internal", "Проверка", "fail", f"тест не выполнился: {p}"))
        else:
            checks.extend(p if isinstance(p, list) else [p])
    checks.extend(await check_own(uid, po_for(uid).connected))
    if body.demo_trade:
        checks.append(await demo_trade(uid))
    bad = [c for c in checks if c["level"] == "fail"]
    warn = [c for c in checks if c["level"] == "warn"]
    verdict = "Всё работает" if not bad and not warn else (f"Неисправностей: {len(bad)}" if bad else "Работает, есть предупреждения") + (f", предупреждений: {len(warn)}" if bad and warn else "")
    return {"at": iso(), "secs": round(time.time() - t0, 1), "verdict": verdict, "ok": not bad, "checks": checks}


class FixIn(BaseModel):
    action: str


@router.post("/fix")
async def fix(body: FixIn, u: dict = Depends(get_current_user)):
    import elog
    import poaccounts
    try:
        if body.action.startswith("poacc:"):
            s = await get_settings(u["user_id"])
            a = next((x for x in s.get("po_accounts", []) if x["id"] == body.action[6:]), None)
            if not a:
                raise RuntimeError("Счёт не найден")
            await poaccounts.mgr(u["user_id"], a["id"]).disconnect()
            m = await poaccounts.connected(u["user_id"], a)
            if not m.connected:
                raise RuntimeError(m.error or "не подключился — нужен новый SSID")
            return {"ok": True, "message": f"Счёт «{a['name']}» подключён"}
        return {"ok": True, "message": await elog.heal(u["user_id"], body.action)}
    except Exception as e:
        raise HTTPException(400, str(e) or type(e).__name__)
