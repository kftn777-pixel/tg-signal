"""«Чтение заранее»: ИИ понимает сообщение канала по смыслу вместе с предыдущими сообщениями и выдаёт
текущую/будущую сделку и план «если зайдёт / не зайдёт» — в формате сессионного парсера."""
import os
import re
import uuid
from datetime import timedelta

from emergentintegrations.llm.chat import LlmChat, UserMessage

from db import db, iso, now
from signal_parser import _extract_json

HINT = re.compile(r"\d{1,2}[:.]\d{2}|зайд|перекр|если|вверх|вниз|выше|ниже|покуп|продаж|call|put|buy|sell|⬆|⬇|🔼|🔽", re.I)
SYS = """You read a binary-options trading Telegram channel (Pocket Option, 1-minute candles). Understand the LATEST message by meaning,
using the previous messages as context (pair announced earlier, the trader's ongoing series, overlaps/martingale).
Return ONLY JSON:
{"kind": "open"|"plan"|"none",
 "asset": "EURUSD" or null (pair if stated in this or previous messages), "otc": true|false,
 "direction": "call"|"put"|null (the trade opened/announced in THIS message), "time": "HH:MM"|null (minute of that trade as written by the trader),
 "overlap": true|false (this trade is an overlap/перекрытие of a losing one), "expiry_seconds": 60,
 "plan_win": {"time": "HH:MM", "direction": "call"|"put", "overlap": false} or {"stop": true} or null  (what the trader will do at the next time IF the current trade wins),
 "plan_loss": {"time": "HH:MM", "direction": "call"|"put", "overlap": true} or {"stop": true} or null  (IF it loses)}
kind = "open" when the message opens/announces a concrete trade (now or at a future time), "plan" when it only describes conditional next steps, "none" otherwise
(reports, chat, ads, results). Buy/вверх/покупка/выше = call, sell/вниз/продажа/ниже = put. Times are in the channel's local time exactly as written."""


async def read(uid: str, chat_id, text: str) -> dict | None:
    if not HINT.search(text or ""):
        return None
    prev = await db.signals.find({"user_id": uid, "channel_id": chat_id, "received_at": {"$gte": iso(now() - timedelta(minutes=30))}},
                                 {"_id": 0, "text": 1, "received_at": 1}).sort("received_at", -1).to_list(9)
    ctx = "\n".join(f"[{p['received_at'][11:19]} UTC] {p['text'][:300]}" for p in reversed(prev[1:]))
    chat = LlmChat(api_key=os.environ["EMERGENT_LLM_KEY"], session_id=f"ahead-{uuid.uuid4()}", system_message=SYS).with_model("openai", "gpt-5.4-mini")
    raw = await chat.send_message(UserMessage(text=f"PREVIOUS MESSAGES:\n{ctx or '(none)'}\n\nLATEST MESSAGE [{now().strftime('%H:%M:%S')} UTC]:\n{text[:1500]}"))
    d = _extract_json(raw) or {}
    if d.get("kind") not in ("open", "plan"):
        return None
    norm = lambda p: None if not isinstance(p, dict) else {"stop": True} if p.get("stop") else (  # noqa: E731
        {"time": p["time"], "direction": p["direction"], "overlap": bool(p.get("overlap"))} if p.get("direction") in ("call", "put") and re.fullmatch(r"\d{1,2}:\d{2}", str(p.get("time") or "")) else None)
    sp = {"type": "open" if d["kind"] == "open" and d.get("direction") in ("call", "put") else "plan", "direction": d.get("direction"),
          "overlap": bool(d.get("overlap")), "time": d.get("time") if re.fullmatch(r"\d{1,2}:\d{2}", str(d.get("time") or "")) else None,
          "expiry": int(d.get("expiry_seconds") or 60), "plan_win": norm(d.get("plan_win")), "plan_loss": norm(d.get("plan_loss")), "ai": True}
    if sp["time"]:
        h, m = sp["time"].split(":")
        sp["time"] = f"{int(h):02d}:{m}"
    for k in ("plan_win", "plan_loss"):
        if sp[k] and sp[k].get("time"):
            h, m = sp[k]["time"].split(":")
            sp[k]["time"] = f"{int(h):02d}:{m}"
    if sp["type"] == "plan" and not (sp["plan_win"] or sp["plan_loss"]):
        return None
    if d.get("asset"):
        sp["asset"], sp["otc"] = re.sub(r"[^A-Z]", "", str(d["asset"]).upper())[:6], bool(d.get("otc"))
    return sp
