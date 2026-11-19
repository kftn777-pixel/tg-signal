# Unit tests for signal_parser.expiry_from_text (deterministic expiry regex)
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
from signal_parser import expiry_from_text

CASES = [
    ("ETH/USD ⬆️ ВВЕРХ 3 мин", 180), ("EUR/USD OTC M5 PUT", 300), ("30 сек вниз BTC/USD", 30),
    ("S30 EURUSD call", 30), ("1ч GBPUSD", 3600), ("5m AUDCAD up", 300), ("GBP/JPY вверх", None),
    ("Перекрытие x2 на 2 минуты", 120), ("Перекрытие x3", None), ("M15 EURJPY", 900), ("H1 EURUSD", 3600),
    ("EUR/USD вход в 14:05 вверх", None), ("EURUSD 1 min put", 60), ("EURUSD 5 минут вверх", 300),
    ("EURUSD 2 мин. вниз", 120), ("EURUSD М5 вверх", 300), ("Перекрытие х2 3м", 180),
    ("EURUSD вверх 5 сигналов подряд", None), ("EURUSD x2.2 вверх", None),
]


@pytest.mark.parametrize("text,exp", CASES)
def test_expiry(text, exp):
    assert expiry_from_text(text) == exp
