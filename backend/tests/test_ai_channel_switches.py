"""Per-channel AI switches: fast parsing without AI, model size cap and lifetime. No LLM, no trades."""
import asyncio
from datetime import datetime, timedelta, timezone

from chmodel import _expired, _fit, _size
from signal_parser import parse_signal


def test_fast_parser_works_when_ai_off():
    text = "Время (Дубай): 01:23 PM\nUSD/ARS OTC\n\n🔵 ПРОДАЖА (ВНИЗ) на 5 минут"
    parsed = asyncio.run(parse_signal(text, None, "Europe/Moscow", False))
    assert parsed["is_signal"] is True and parsed["asset"] == "USDARS" and parsed["direction"] == "put"


def test_greeting_is_not_a_signal_when_ai_off():
    parsed = asyncio.run(parse_signal("hi", None, "Europe/Moscow", False))
    assert parsed["is_signal"] is False


def test_fit_keeps_model_within_file_size():
    examples = [{"id": str(i), "text": "x" * 400, "comment": "y" * 100, "ai": {}} for i in range(40)]
    doc = _fit({"style": "s" * 3000, "examples": examples}, 8)
    assert _size(doc) <= 8 * 1024
    assert doc["examples"][-1]["id"] == "39"


def test_fit_keeps_style_when_it_fits():
    doc = _fit({"style": "short memo", "examples": []}, 64)
    assert doc == {"style": "short memo", "examples": []}


def test_expiry_uses_configured_lifetime():
    old = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
    assert _expired(old, 3) is True
    assert _expired(old, 30) is False
