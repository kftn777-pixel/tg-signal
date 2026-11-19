import re

DIR = {"покуп": "call", "куп": "call", "продаж": "put", "прода": "put"}
T = r"(\d{1,2})[ :.](\d{2})"

PAIR = re.compile(r"^\s*([A-Z]{3})\s*/\s*([A-Z]{3})\s*(OTC|ОТС)?\s*$", re.I)
OPEN = re.compile(r"(?:^|\b)(?:в?\s*" + T + r"\s*)?,?\s*открыл[аи]?\s+(перекрыти[еяй]\s+)?(покупк[уаи]|продаж[уаи])", re.I)
OPEN_OV = re.compile(r"^\s*в?\s*" + T + r"\s*,?\s*(перекрыти[еяй])\s+(покупк[уаи]|продаж[уаи])", re.I)
WIN = re.compile(r"если\s+сделка\s+(?:зайд[её]т|заходит)\s*,?\s*(?:то\s+)?в\s*" + T + r"\s*(?:ещ[её]\s+раз\s+)?(?:будем\s+)?(купим|куплю|покупать|продадим|продам|продавать)(\s+ещ[её]\s+раз)?", re.I)
LOSS = re.compile(r"если\s+сделка\s+не\s+(?:зайд[её]т|заходит)\s*,?\s*(?:то\s+)?в\s*" + T + r"\s*перекрыти[еяй]\s*(покупк[аи]|продаж[аи])", re.I)
LOSS_STOP = re.compile(r"если\s+сделка\s+не\s+(?:зайд[её]т|заходит)[^.]*?(зафиксир|понаблюда)", re.I)
STOP = re.compile(r"(зафиксир\w*\s+убыт|закончим|стоп\b|меняем\s+(валютную\s+)?пару|меняю\s+пару)", re.I)


def _dir(word: str) -> str:
    w = word.lower()
    return "call" if w.startswith("куп") or w.startswith("покуп") else "put"


def parse_session(text: str):
    """Deterministic parser for session-style channels (pair first, then 1-min directions + перекрытия)."""
    t = " ".join(text.split())
    m = PAIR.match(t)
    if m:
        return {"type": "pair", "asset": (m.group(1) + m.group(2)).upper(), "otc": bool(m.group(3))}
    out = {}
    o = OPEN.search(t) or OPEN_OV.search(t)
    if o:
        out.update(type="open", direction=_dir(o.group(4)), overlap=bool(o.group(3)),
                   time=f"{int(o.group(1)):02d}:{o.group(2)}" if o.group(1) else None)
    w = WIN.search(t)
    if w:
        out["plan_win"] = {"time": f"{int(w.group(1)):02d}:{w.group(2)}", "direction": _dir(w.group(3))}
        if not o and w.group(4) or (not o and "ещ" in t[w.start():w.end()].lower()):
            out.update(type="open", direction=out["plan_win"]["direction"], overlap=False, time=None, implied=True)
    lo = LOSS.search(t)
    if lo:
        out["plan_loss"] = {"time": f"{int(lo.group(1)):02d}:{lo.group(2)}", "direction": _dir(lo.group(3)), "overlap": True}
    elif LOSS_STOP.search(t):
        out["plan_loss"] = {"stop": True}
    if out:
        out.setdefault("type", "plan")
        return out
    if STOP.search(t) and len(t) < 160:
        return {"type": "stop"}
    return None
