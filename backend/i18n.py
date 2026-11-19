import json
import pathlib
import re

EN: dict = json.loads((pathlib.Path(__file__).parent / "i18n_en.json").read_text())
_L = r"А-Яа-яЁёA-Za-z"
_W = re.compile(rf"[{_L}]")


def _pat(k: str) -> str:
    return (f"(?<![{_L}])" if _W.match(k[0]) else "") + re.escape(k) + (f"(?![{_L}])" if _W.match(k[-1]) else "")


_RX = re.compile("|".join(_pat(k) for k in sorted(EN, key=len, reverse=True)))

_UNITS = {"с": "s", "ч": "h", "д": "d", "м": "m"}
_UNIT = re.compile(rf"(\d)([счдм])(?![{_L}])")

_PRE = [(re.compile(r"[сС] 1-го раза"), "first try"), (re.compile(r"[сС] (\d+)-го перекр(?:ытия|\.)"), r"after overlap #\1"),
        (re.compile(r"(\d+)-го"), r"#\1")]


def tr(text: str, lang: str = "ru") -> str:
    if lang != "en" or not text:
        return text
    for rx, rpl in _PRE:
        text = rx.sub(rpl, text)
    text = _UNIT.sub(lambda m: m.group(1) + _UNITS[m.group(2)], text)
    return _RX.sub(lambda m: EN[m.group(0)], text)
