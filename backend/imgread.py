"""Чтение фото из Telegram-канала: пара, направление входа, время, перекрытие."""
import base64
import json
import os
import re
import uuid

from llm_client import ImageContent, LlmChat, UserMessage

SYSTEM = """Ты разбираешь фото из Telegram-канала трейдера бинарных опционов (Pocket Option).
На изображении может быть объявление пары на сессию, направление входа (стрелка, слово «покупка»/«продажа», ▲/▼), время входа и пометка о перекрытии/догоне.
Верни ТОЛЬКО JSON без пояснений:
{"asset": "EURUSD" или null, "otc": true|false, "direction": "call"|"put"|null, "entry_time": "HH:MM" или null, "overlap": true|false, "expiry_seconds": 60 или null}
Правила:
- asset: тикер без слэшей и пробелов в верхнем регистре (EUR/USD -> EURUSD); если пары на изображении нет — null.
- direction: "call" для покупки/вверх/▲, "put" для продажи/вниз/▼; если направление не указано — null.
- entry_time: только если время входа явно написано.
- overlap: true, если написано «перекрытие», «перекрываем», «догон», martingale или x2.
- Если изображение не про сигнал (график без подписей, реклама, отчёт) — верни все поля null."""


def _json(raw: str) -> dict:
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end < start:
        return {}
    try:
        return json.loads(raw[start:end + 1])
    except Exception:
        return {}


async def read_session_image(image: bytes, caption: str = "") -> dict:
    """Пара/направление с фото. None — если на фото нет пары."""
    chat = LlmChat(
        api_key=os.environ.get("OPENAI_API_KEY", ""),
        session_id=f"img-{uuid.uuid4()}",
        system_message=SYSTEM,
    ).with_model("openai", "gpt-4.1-mini")
    data = _json(await chat.send_message(UserMessage(
        text=(caption or "")[:300] or "Разбери фото и верни JSON.",
        file_contents=[ImageContent(image_base64=base64.b64encode(image).decode())],
    )))
    asset = str(data.get("asset") or "").upper().replace("/", "").replace(" ", "").strip()
    if not re.fullmatch(r"#?[A-Z0-9]{3,10}", asset):
        return None
    exp = data.get("expiry_seconds")
    return {
        "asset": asset,
        "otc": bool(data.get("otc")),
        "direction": data.get("direction") if data.get("direction") in ("call", "put") else None,
        "entry_time": data.get("entry_time"),
        "overlap": bool(data.get("overlap")),
        "expiry_seconds": int(exp) if isinstance(exp, int) else None,
    }
