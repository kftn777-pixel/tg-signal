import re
from signal_parser import expiry_from_text, PAIR_RX

DIR = {"покуп": "call", "куп": "call", "продаж": "put", "прода": "put"}
T = r"(\d{1,2})[ :.](\d{2})"

PAIR = re.compile(r"^\s*([A-Z]{3})\s*/\s*([A-Z]{3})\s*(OTC|ОТС)?\s*$", re.I)
OPEN = re.compile(r"(?:^|\b)(?:в?\s*" + T + r"\s*)?,?\s*открыл[аи]?\s+(перекрыти[еяй]\s+)?(покупк[уаи]|продаж[уаи])", re.I)
OPEN_OV = re.compile(r"^\s*в?\s*" + T + r"\s*,?\s*(перекрыти[еяй])\s+(покупк[уаи]|продаж[уаи])", re.I)
WIN = re.compile(r"если\s+сделка\s+(?:зайд[её]т|заходит)\s*,?\s*(?:то\s+)?в\s*" + T + r"\s*(?:ещ[её]\s+раз\s+)?(?:будем\s+)?(купим|куплю|покупать|продадим|продам|продавать)(\s+ещ[её]\s+раз)?", re.I)
LOSS = re.compile(r"если\s+сделка\s+не\s+(?:зайд[её]т|заходит)\s*,?\s*(?:то\s+)?в\s*" + T + r"\s*перекрыти[еяй]\s*(покупк[аи]|продаж[аи])", re.I)
LOSS_STOP = re.compile(r"если\s+сделка\s+не\s+(?:зайд[её]т|заходит)[^.]*?(зафиксир|понаблюда)", re.I)
END = re.compile(r"(закончим|заканчиваем|на сегодня вс[её]|конец сессии|сессия окончена|сессию заверш)", re.I)
REP_FIRST = re.compile(r"(с\s*первого\s*раза|сразу\s*зашл|без\s*перекрыти)", re.I)
REP_OV = re.compile(r"(со?\s*(?:перв\w*\s*|втор\w*\s*|трет\w*\s*)?перекрыти|перекрытие\s*зашло|с\s*догона)", re.I)
REP_LOSS = re.compile(r"(минус|не\s*зашл|зафиксир\w*\s+убыт|убыток|❌|\bloss\b|стоп\s*лосс)", re.I)
REP_WIN = re.compile(r"^\s*(?:\+|плюс|профит|✅|win\b|зашла|сделка\s+зашла|есть\s+плюс|в\s+плюс)", re.I)
STOP = re.compile(r"(зафиксир\w*\s+убыт|закончим|стоп\b|меняем\s+(валютную\s+)?пару|меняю\s+пару)", re.I)

OV_CMD = re.compile(r"^\s*(?:(?:в|на)\s*(\d{1,2})[ :.](\d{2})\s*,?\s*)?(?:(?:перв|втор|трет)\w*\s+)?(?:перекрыт|перекрыва|догон|мартин)\w*(?:\s+(покупк|продаж|куп|прод)\w*)?[\s.!…·\-–—]*(?:[^\w\s]{1,3})?[\s.!…·\-–—]*$", re.I)
OVER_RX = re.compile(r"перекрыт|перекрыва|догон|мартин|\bmartingale\b", re.I)
NO_OVER_RX = re.compile(r"без\s+перекрыт|не\s+перекрыва|без\s+догона|без\s+мартин", re.I)
MULT_RX = re.compile(r"(?<!\w)[xх×]\s*(\d+(?:[.,]\d+)?)", re.I)
TIME_RX = re.compile(r"(?<!\d)(\d{1,2})[ :.](\d{2})(?!\d)")
DIR_RX = re.compile(r"(покуп\w*|куп\w*|продаж\w*|прода\w*|\bвверх\b|\bвниз\b|\bcall\b|\bput\b|\bup\b|\bdown\b)", re.I)


def _mult(text: str):
    m = MULT_RX.search(text)
    return float(m.group(1).replace(",", ".")) if m else None

def _dir(word: str) -> str:
    w = word.lower()
    return "call" if w.startswith(("куп", "покуп", "вверх", "выше", "call", "up", "buy", "▲", "⬆")) else "put"


def parse_session(text: str):
    """Deterministic parser for session-style channels (pair first, then 1-min directions + перекрытия)."""
    t = " ".join(text.split())
    m = PAIR.match(t)
    if m:
        return {"type": "pair", "asset": (m.group(1) + m.group(2)).upper(), "otc": bool(m.group(3))}
    cmd = OV_CMD.match(t)
    if cmd and len(t) <= 60:
        d = cmd.group(3)
        return {"type": "open", "overlap": True, "direction": _dir(d) if d else None,
                "time": f"{int(cmd.group(1)):02d}:{cmd.group(2)}" if cmd.group(1) else None,
                "expiry": None, "multiplier": _mult(t)}
    out = {}
    o = OPEN.search(t) or OPEN_OV.search(t)
    if o:
        exp = expiry_from_text(t[o.end():])
        out.update(type="open", direction=_dir(o.group(4)),
                   overlap=bool(o.group(3)) or (bool(OVER_RX.search(t)) and not NO_OVER_RX.search(t)),
                   time=f"{int(o.group(1)):02d}:{o.group(2)}" if o.group(1) else None,
                   expiry=exp if exp and 5 <= exp <= 3600 else None, multiplier=_mult(t))
    w = WIN.search(t)
    if w:
        out["plan_win"] = {"time": f"{int(w.group(1)):02d}:{w.group(2)}", "direction": _dir(w.group(3))}
        if not o and w.group(4) or (not o and "ещ" in t[w.start():w.end()].lower()):
            out.update(type="open", direction=out["plan_win"]["direction"], overlap=False, time=None, implied=True)
    lo = LOSS.search(t)
    if lo:
        out["plan_loss"] = {"time": f"{int(lo.group(1)):02d}:{lo.group(2)}", "direction": _dir(lo.group(3)), "overlap": True,
                            "multiplier": _mult(t)}
    elif LOSS_STOP.search(t):
        out["plan_loss"] = {"stop": True}
    if (not o and not w and not lo and len(t) <= 140 and not PAIR_RX.search(t)
            and not re.search(r"если|не зайд|\?", t, re.I)
            and not (REP_LOSS.search(t) or REP_OV.search(t) or REP_FIRST.search(t))):
        tm, dr = TIME_RX.search(t), DIR_RX.search(t)
        if tm and dr:
            out.update(type="open", direction=_dir(dr.group(1)),
                       overlap=bool(OVER_RX.search(t)) and not NO_OVER_RX.search(t),
                       time=f"{int(tm.group(1)):02d}:{tm.group(2)}", expiry=None, multiplier=_mult(t))
    if out:
        out.setdefault("type", "plan")
        return out
    if STOP.search(t) and len(t) < 160:
        return {"type": "stop", "end": bool(END.search(t))}
    return None


def parse_report(text: str):
    """Trader's own result report: «С первого раза», «С перекрытия», «Минус»..."""
    t = " ".join(text.split())
    if len(t) > 120 or re.search(r"если|перекрыва|перекро", t, re.I) or OPEN.search(t) or OPEN_OV.search(t):
        return None
    if REP_FIRST.search(t):
        return {"result": "win", "stage": 0}
    if REP_OV.search(t):
        return {"result": "win", "stage": 2 if re.search(r"втор", t, re.I) else 3 if re.search(r"трет", t, re.I) else 1}
    if REP_LOSS.search(t):
        return {"result": "loss", "stage": None}
    if REP_WIN.search(t):
        return {"result": "win", "stage": None}
    return None
