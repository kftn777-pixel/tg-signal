import os
import json
import re
import uuid
import logging
from datetime import datetime
from zoneinfo import ZoneInfo
from llm_client import LlmChat, UserMessage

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
- Короткие команды без пары («перекрытие», «перекрываем», «первую перекрытие», «вторую перекрытие», «догон», «мартин», «перекрытие покупка») — это команда перекрыть предыдущую сделку увеличенной суммой: is_overlap=true, is_signal=false, asset=null. Направление бери из слова (покупка -> call, продажа -> put), иначе null. Номер («первую», «вторую») — это номер перекрытия, multiplier из текста, иначе null.
- is_signal=false для рекламы, отчётов, итогов (WIN/LOSS/плюс/минус), приветствий, и если нет пары ИЛИ направления."""


_NUM = r"(?<!\d[.,:])(?<![\w])(\d{1,3})"
_TOKEN = re.compile(r"(?<![\w])([SsСсMmМмHhНн])(\d{1,3})(?![\w:.,])")
_TOKEN_MULT = {"s": 1, "с": 1, "m": 60, "м": 60, "h": 3600, "н": 3600}
_LOOSE = [
    (re.compile(_NUM + r"\s*(?:час(?:а|ов)?|ч|hours?|h)(?![\w])", re.I), 3600),
    (re.compile(_NUM + r"\s*(?:минут[а-я]*|мин\.?|min(?:utes?)?|m|м)(?![\w])", re.I), 60),
    (re.compile(_NUM + r"\s*(?:секунд[а-я]*|сек\.?|sec(?:onds?)?|s|с)(?![\w])", re.I), 1),
]
_DELAY = re.compile(r"(через|вход|in|after|за)\s*$", re.I)


DIR_WORD = re.compile(r"(вверх|вниз|выше|ниже|\bcall\b|\bput\b|\bup\b|\bdown\b|\bbuy\b|\bsell\b|покупк|продаж|🔼|🔽|⬆|⬇|📈|📉)", re.I)


def expiry_from_text(text: str):
    m = _TOKEN.search(text)
    if m and int(m.group(2)) > 0:
        return int(m.group(2)) * _TOKEN_MULT[m.group(1).lower()]
    total = 0
    for rx, mult in _LOOSE:
        for mm in rx.finditer(text):
            if _DELAY.search(text[:mm.start()]):
                continue
            total += int(mm.group(1)) * mult
            break
    return total or None


PAIR_RX = re.compile(r"(?<![A-Za-z])([A-Z]{3})\s*/\s*([A-Z]{3})(?![A-Za-z])")
OTC_RX = re.compile(r"OTC|ОТС", re.I)
SKIP_RX = re.compile(r"перекр|догон|martingale|\bx\d|итог|результат|\bwin\b|\bloss\b|плюс|минус|отч[её]т", re.I)
OVERLAP_RX = re.compile(r"перекрыт|перекрыва|догон|мартин|\bmartingale\b", re.I)
NO_OVERLAP_RX = re.compile(r"без\s+перекрыт|не\s+перекрыва|без\s+догона", re.I)
MULT_RX = re.compile(r"(?<!\w)[xх×]\s*(\d+(?:[.,]\d+)?)", re.I)
ENTRY_RX = re.compile(r"(?:вход(?:\s+в)?|\bв\b|\bat\b|entry(?:\s+(?:at|time))?|(?:время|time)(?:\s*\((Дубай|Dubai|Москва|Moscow|UTC)\))?)\s*[:\-]?\s*(\d{1,2}):(\d{2})\s*(AM|PM)?\b", re.I)
ENTRY_ZONES = {"дубай": "Asia/Dubai", "dubai": "Asia/Dubai", "москва": "Europe/Moscow", "moscow": "Europe/Moscow", "utc": "UTC"}
CALL_WORDS = ("вверх", "выше", "call", "up", "buy", "покуп", "🔼", "⬆", "📈")


def entry_from_text(text: str, signal_tz: str = None):
    m = ENTRY_RX.search(text)
    if not m:
        return None
    zone, hour, minute, period = m.groups()
    hour, minute = int(hour), int(minute)
    if minute > 59 or (period and not 1 <= hour <= 12) or (not period and hour > 23):
        return None
    if period:
        hour = hour % 12 + (12 if period.lower() == "pm" else 0)
    if zone and signal_tz:
        source = datetime.now(ZoneInfo(ENTRY_ZONES[zone.lower()])).replace(hour=hour, minute=minute, second=0, microsecond=0)
        return source.astimezone(ZoneInfo(signal_tz)).strftime("%H:%M")
    return f"{hour:02d}:{minute:02d}"


def quick_parse(text: str, signal_tz: str = None):
    """Deterministic fast path for plain «PAIR direction expiry» signals and «перекрытие» commands."""
    if len(text) <= 200 and OVERLAP_RX.search(text) and not NO_OVERLAP_RX.search(text) and not PAIR_RX.search(text):
        m = MULT_RX.search(text)
        return {"is_signal": False, "is_overlap": True,
                "multiplier": float(m.group(1).replace(",", ".")) if m else None,
                "expiry_seconds": expiry_from_text(text)}
    if len(text) > 200 or SKIP_RX.search(text):
        return None
    m, d = PAIR_RX.search(text), DIR_WORD.search(text)
    if not m or not d:
        return None
    w = d.group(1).lower()
    return {"is_signal": True, "asset": m.group(1) + m.group(2), "otc": bool(OTC_RX.search(text)),
            "direction": "call" if w.startswith(CALL_WORDS) else "put", "expiry_seconds": expiry_from_text(text),
            "entry_time": entry_from_text(text, signal_tz)}


def _extract_json(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


async def parse_signal(text: str, mem: dict = None, signal_tz: str = None, allow_ai: bool = True) -> dict:
    """mem: per-channel AI memory (chmodel); when present the AI with that memory decides instead of the fast path."""
    q = quick_parse(text, signal_tz)
    if q:
        return q
    if not allow_ai:
        return {"is_signal": False}
    import chmodel
    chat = LlmChat(
        api_key=os.environ.get("OPENAI_API_KEY", ""),
        session_id=f"parse-{uuid.uuid4()}",
        system_message=SYSTEM + chmodel.prompt_addon(mem),
    ).with_model("openai", "gpt-4.1-mini")
    raw = await chat.send_message(UserMessage(text=text[:3000]))
    data = _extract_json(raw)
    if data.get("is_overlap"):
        m = data.get("multiplier")
        return {"is_signal": False, "is_overlap": True, "multiplier": float(m) if m else None,
                "expiry_seconds": expiry_from_text(text)}
    has_core = data.get("asset") and data.get("direction") in ("call", "put")
    if not has_core or not (data.get("is_signal") or (not mem and (expiry_from_text(text) or DIR_WORD.search(text)))):
        return {"is_signal": False}
    asset = str(data["asset"]).upper().replace("/", "").replace(" ", "").replace("_OTC", "")
    return {
        "is_signal": True,
        "asset": asset,
        "otc": bool(data.get("otc")),
        "direction": data["direction"],
        "expiry_seconds": expiry_from_text(text) or (int(data["expiry_seconds"]) if data.get("expiry_seconds") else None),
        "entry_time": entry_from_text(text, signal_tz) or data.get("entry_time"),
    }
