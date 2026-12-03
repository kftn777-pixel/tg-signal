import asyncio
import logging
from datetime import datetime
from zoneinfo import ZoneInfo
from db import db, update_settings, DEFAULT_SETTINGS
from engine import send_tg
from hub import tg_for
from optimizer import channel_outcomes, optimize, to_preset

log = logging.getLogger("reports")


def _wr(rows):
    d = [r for r in rows if r["result"] in ("win", "loss")]
    return (sum(1 for r in d if r["result"] == "win") / len(d) * 100) if d else 0.0


async def build_report(uid: str, s: dict, day_start_iso: str, end_iso: str = None) -> str:
    lines = [f"📊 Отчёт за {day_start_iso[:10]}"]
    rng = {"$gte": day_start_iso, **({"$lt": end_iso} if end_iso else {})}
    rows = await db.trades.find({"user_id": uid, "status": "closed", "opened_at": rng}, {"_id": 0}).to_list(20000)
    po = [r for r in rows if r["kind"] == "pocket"]
    lines.append(f"Pocket Option: {len(po)} сд · WR {_wr(po):.1f}% · {sum(r['profit'] or 0 for r in po):+.2f}")
    for ch in s.get("tg_channels", []) + s.get("yt_channels", []):
        v = [r for r in rows if r.get("channel_id") == ch["id"] and r["kind"] == "virtual" and r["strategy"] == "fixed" and not r.get("overlap")]
        p = [r for r in po if r.get("channel_id") == ch["id"]]
        line = f"\n• {ch['title']}{'' if ch.get('real', True) else ' (PO выкл)'}\n  демо: {len(v)} сиг · WR {_wr(v):.1f}% · {sum(r['profit'] or 0 for r in v):+.2f}"
        if p:
            line += f"\n  PO: {len(p)} сд · WR {_wr(p):.1f}% · {sum(r['profit'] or 0 for r in p):+.2f}"
        outs, payout, overlaps = await channel_outcomes(ch["id"])
        if len([o for o in outs if o[1] in ("win", "loss")]) >= 5:
            best = await asyncio.to_thread(optimize, outs, payout)
            if best:
                _, prm, res = best
                pr = to_preset(prm, overlaps > 0)
                line += (f"\n  совет (по истории всех пользователей): ставка {pr['percent']}% · ×{prm['mult']} · шагов {prm['steps']} · стоп −{prm['stop']}% · пауза {prm['streak']} LOSS → блок {prm.get('block_h', 24)} ч"
                         f" → прогноз {res['roi']:+.2f}%, просадка {res['max_dd']:.1f}%")
                if res["profit"] < 0:
                    line += "\n  ⚠️ на истории убыточен — стоит выключить ставки"
        lines.append(line)
    try:
        from volatility import market_levels
        mk = (await market_levels(uid))["markets"]
        cells = [f"{'🔴' if m.get('danger') else '🟢' if m.get('danger') is False else '⚪'} {m['title']} "
                 f"{(m['atr'] if m.get('ind') == 'atr' else m['bbw']) or 0:.3f}" for m in mk if m.get("bbw") is not None]
        if cells:
            lines.append("Волатильность: " + " · ".join(cells))
    except Exception:
        pass
    return "\n".join(lines)


async def build_mismatch_report(uid: str, day_start_iso: str, tz: str = "Europe/Moscow"):
    from journal import compare_data
    d = await compare_data(uid, day_start_iso)
    if not d["channels"]:
        return None
    lines = [f"⚖️ Сверка с трейдерами за {day_start_iso[:10]}"]
    for c in d["channels"]:
        rate = f"{c['match_rate']:.0f}%" if c["match_rate"] is not None else "—"
        pend = f", ждут результата {c['pending']}" if c["pending"] else ""
        lines.append(f"• {c['title']}: отчётов {c['reports']}, совпало {c['matched']}, расхождений {c['mismatched']}{pend} ({rate})")
    for r in d["mismatches"][:10]:
        tr = "плюс" if r["trader"] == "win" else "минус"
        t = datetime.fromisoformat(r["time"]).astimezone(ZoneInfo(tz)).strftime("%H:%M")
        lines.append(f"  ✗ {t} {r['asset']} {r['direction'] or ''}: трейдер — {tr}, бот — {r['bot']}")
    if not d["mismatches"]:
        lines.append("Расхождений нет ✅")
    return "\n".join(lines)


async def tick() -> None:
    async for s in db.settings.find({"daily_report": {"$ne": False}, "tg_session": {"$nin": ["", None]}, "focus": {"$exists": False}}):
        uid = s["_id"]
        s = {**DEFAULT_SETTINGS, **s}
        local = datetime.now(ZoneInfo(s["signal_tz"]))
        today = local.date().isoformat()
        if local.hour != s["report_hour"] or s.get("last_report_date") == today or not tg_for(uid).authorized:
            continue
        await update_settings(uid, {"last_report_date": today})
        start = local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(ZoneInfo("UTC")).isoformat()
        try:
            await send_tg(uid, await build_report(uid, s, start))
            from special import build_special_report
            sp = await build_special_report(uid, start)
            if sp:
                await send_tg(uid, sp)
            mm = await build_mismatch_report(uid, start, s["signal_tz"])
            if mm:
                await send_tg(uid, mm)
            from recon import day_report
            rc = await day_report(uid, s, start)
            if rc:
                await send_tg(uid, rc)
        except Exception as e:
            log.warning("report %s: %s", uid, e)


async def report_loop() -> None:
    while True:
        try:
            await tick()
            from sessrep import tick as session_tick
            await session_tick()
            __import__("ahead_live").gc()
            await __import__("auth").send_reset_codes()
        except Exception as e:
            log.warning("report loop: %s", e)
        await asyncio.sleep(60)
