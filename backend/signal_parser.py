import os
import json
import re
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
- is_overlap=true если сообщение — команда «перекрытие»/«перекрываем»/«догон»/«martingale»/«x2» (повторить прошлую ставку с увеличенной суммой). multiplier — множитель из текста (x2 -> 2, x2.2 -> 2.2), иначе null. Если в перекрытии указано время экспирации — верни его в expiry_seconds. Для перекрытия is_signal=false.
- is_signal=false для рекламы, отчётов, итогов (WIN/LOSS/плюс/минус), приветствий, и если нет пары ИЛИ направления."""


_UNITS = [
    (r"(?<![\w:])(\d{1,3})\s*(?:секунд[а-я]*|сек\.?|sec(?:onds?)?|s|с)(?![\w])", 1),
    (r"(?<![\w:])(\d{1,3})\s*(?:минут[а-я]*|мин\.?|min(?:utes?)?|m|м)(?![\w])", 60),
    (r"(?<![\w:])(\d{1,2})\s*(?:час(?:а|ов)?|ч|hours?|h)(?![\w])", 3600),
    (r"(?<![\w])[SsСс](\d{1,3})(?![\w:])", 1),
    (r"(?<![\w])[MmМм](\d{1,3})(?![\w:])", 60),
    (r"(?<![\w])[HhНн](\d{1,2})(?![\w:])", 3600),
]


def expiry_from_text(text: str):
    for pat, mult in _UNITS:
        m = re.search(pat, text, re.IGNORECASE)
        if m and int(m.group(1)) > 0:
            return int(m.group(1)) * mult
    return None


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
        exp = expiry_from_text(text) or data.get("expiry_seconds")
        return {"is_signal": False, "is_overlap": True, "multiplier": float(m) if m else None,
                "expiry_seconds": int(exp) if exp else None}
    if not data.get("is_signal") or not data.get("asset") or data.get("direction") not in ("call", "put"):
        return {"is_signal": False}
    asset = str(data["asset"]).upper().replace("/", "").replace(" ", "").replace("_OTC", "")
    return {
        "is_signal": True,
        "asset": asset,
        "otc": bool(data.get("otc")),
        "direction": data["direction"],
        "expiry_seconds": expiry_from_text(text) or (int(data["expiry_seconds"]) if data.get("expiry_seconds") else None),
        "entry_time": data.get("entry_time"),
    }
