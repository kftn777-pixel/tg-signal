import os
import json
import uuid
import logging
from emergentintegrations.llm.chat import LlmChat, UserMessage

log = logging.getLogger("parser")

SYSTEM = """Ты — парсер торговых сигналов бинарных опционов для платформы Pocket Option.
На вход приходит текст сообщения из Telegram-канала. Верни ТОЛЬКО JSON без пояснений:
{"is_signal": true|false, "is_overlap": true|false, "multiplier": число или null, "asset": "EURUSD", "otc": true|false, "direction": "call"|"put", "expiry_seconds": 60, "entry_time": "HH:MM" или null}
Правила:
- asset: тикер без слэшей и пробелов, в верхнем регистре (EUR/USD -> EURUSD, BTC/USD -> BTCUSD). Акции с префиксом #, например #AAPL.
- otc: true если в тексте есть OTC/ОТС.
- direction: вверх/up/buy/call/higher/выше/покупка/🔼/⬆️/📈/🟢 -> "call"; вниз/down/sell/put/lower/ниже/продажа/🔽/⬇️/📉/🔴 -> "put".
- expiry_seconds: M1/1 мин/1 min -> 60, M5/5 мин -> 300, 30 сек/S30 -> 30, M15 -> 900, H1 -> 3600. Если не указана -> null.
- entry_time: время входа, если явно указано (например "вход в 14:05"), иначе null.
- is_overlap=true если сообщение — команда «перекрытие»/«перекрываем»/«догон»/«martingale»/«x2» (повторить прошлую ставку с увеличенной суммой). multiplier — множитель из текста (x2 -> 2, x2.2 -> 2.2), иначе null. Для перекрытия is_signal=false.
- is_signal=false для рекламы, отчётов, итогов (WIN/LOSS/плюс/минус), приветствий, и если нет пары ИЛИ направления."""


def _extract_json(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


async def parse_signal(text: str) -> dict:
    chat = LlmChat(
        api_key=os.environ["EMERGENT_LLM_KEY"],
        session_id=f"parse-{uuid.uuid4()}",
        system_message=SYSTEM,
    ).with_model("openai", "gpt-5.4-mini")
    raw = await chat.send_message(UserMessage(text=text[:3000]))
    data = _extract_json(raw)
    if data.get("is_overlap"):
        m = data.get("multiplier")
        return {"is_signal": False, "is_overlap": True, "multiplier": float(m) if m else None}
    if not data.get("is_signal") or not data.get("asset") or data.get("direction") not in ("call", "put"):
        return {"is_signal": False}
    asset = str(data["asset"]).upper().replace("/", "").replace(" ", "").replace("_OTC", "")
    return {
        "is_signal": True,
        "asset": asset,
        "otc": bool(data.get("otc")),
        "direction": data["direction"],
        "expiry_seconds": int(data["expiry_seconds"]) if data.get("expiry_seconds") else None,
        "entry_time": data.get("entry_time"),
    }
