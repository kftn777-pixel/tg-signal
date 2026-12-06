"""Regression checks for complete messages intercepted as session commands. No trades or API calls."""
from signal_parser import quick_parse, entry_from_text
from session_parser import parse_session


SELL = "Время (Дубай): 01:23 PM\nUSD/ARS OTC\n\n🔵 ПРОДАЖА (ВНИЗ) на 5 минут"
BUY = "Время (Дубай): 01:12 PM\nUSD/IDR OTC\n\n🔵 ПОКУПКА (ВВЕРХ) на 5 минут"


def test_complete_sell_does_not_require_session_pair():
    assert parse_session(SELL) is None
    parsed = quick_parse(SELL, "Europe/Moscow")
    assert parsed["is_signal"] is True
    assert parsed["asset"] == "USDARS"
    assert parsed["otc"] is True
    assert parsed["direction"] == "put"
    assert parsed["expiry_seconds"] == 300
    assert parsed["entry_time"] == "12:23"


def test_complete_buy_does_not_require_session_pair():
    assert parse_session(BUY) is None
    parsed = quick_parse(BUY, "Asia/Dubai")
    assert parsed["asset"] == "USDIDR"
    assert parsed["direction"] == "call"
    assert parsed["entry_time"] == "13:12"


def test_existing_session_commands_are_preserved():
    assert parse_session("CAD/CHF OTC")["type"] == "pair"
    parsed = parse_session("В 10:47 открыли покупку")
    assert parsed["type"] == "open" and parsed["time"] == "10:47"
    assert parse_session("12:05 покупка")["type"] == "open"
    assert quick_parse("hi") is None


def test_entry_time_formats():
    assert entry_from_text("entry 12:05 AM") == "00:05"
    assert entry_from_text("entry 12:05 PM") == "12:05"
    assert entry_from_text("вход в 14:05") == "14:05"
    assert entry_from_text("вход 25:70") is None
