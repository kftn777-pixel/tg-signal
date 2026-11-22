"""Candle-rule DSL: indicators + evaluation of AI-extracted pattern rules on closed candles (oldest first)."""


def _closes(c):
    return [x["close"] for x in c]


def ema(v: list, n: int) -> list:
    k, out = 2 / (n + 1), []
    for i, x in enumerate(v):
        out.append(x if i == 0 else x * k + out[-1] * (1 - k))
    return out


def rsi(v: list, n: int = 14):
    if len(v) <= n:
        return None
    g = l_ = 0.0
    for i in range(1, n + 1):
        d = v[i] - v[i - 1]
        g, l_ = g + max(d, 0), l_ + max(-d, 0)
    g, l_ = g / n, l_ / n
    for i in range(n + 1, len(v)):
        d = v[i] - v[i - 1]
        g, l_ = (g * (n - 1) + max(d, 0)) / n, (l_ * (n - 1) + max(-d, 0)) / n
    return 100.0 if l_ == 0 else 100 - 100 / (1 + g / l_)


def stoch(c: list, n: int = 14):
    if len(c) < n:
        return None
    w = c[-n:]
    hi, lo = max(x["high"] for x in w), min(x["low"] for x in w)
    return 50.0 if hi == lo else (c[-1]["close"] - lo) / (hi - lo) * 100


def color(x: dict) -> str:
    rng = x["high"] - x["low"]
    if rng <= 0 or abs(x["close"] - x["open"]) < 0.1 * rng:
        return "doji"
    return "green" if x["close"] > x["open"] else "red"


def _cmp(a, op, b) -> bool:
    return a is not None and (a > b if op == ">" else a < b)


def _ratio(x: dict, part: str) -> float:
    rng = x["high"] - x["low"]
    if rng <= 0:
        return 0.0
    if part == "body":
        return abs(x["close"] - x["open"]) / rng
    top, bot = max(x["open"], x["close"]), min(x["open"], x["close"])
    return (x["high"] - top) / rng if part == "upper" else (bot - x["low"]) / rng


def cond_ok(c: list, k: dict) -> bool:
    t, cl = k.get("t"), _closes(c)
    if t == "colors":
        seq = k.get("seq") or []
        return len(c) >= len(seq) and all(s in ("any", color(x)) for s, x in zip(seq, c[-len(seq):]))
    if t == "rsi":
        return _cmp(rsi(cl, int(k.get("period", 14))), k.get("op", "<"), float(k.get("v", 30)))
    if t == "stoch":
        return _cmp(stoch(c, int(k.get("period", 14))), k.get("op", "<"), float(k.get("v", 20)))
    if t == "ema_cross":
        f, s, w = ema(cl, int(k.get("fast", 9))), ema(cl, int(k.get("slow", 21))), int(k.get("within", 1))
        up = k.get("dir", "up") == "up"
        return any((f[-i] > s[-i] and f[-i - 1] <= s[-i - 1]) if up else (f[-i] < s[-i] and f[-i - 1] >= s[-i - 1]) for i in range(1, min(w, len(cl) - 1) + 1))
    if t == "price_vs_ema":
        e = ema(cl, int(k.get("period", 50)))[-1]
        return cl[-1] > e if k.get("side", "above") == "above" else cl[-1] < e
    if t == "bb":
        n, m = int(k.get("period", 20)), float(k.get("k", 2))
        if len(cl) < n:
            return False
        w = cl[-n:]
        mu = sum(w) / n
        sd = (sum((x - mu) ** 2 for x in w) / n) ** 0.5
        return c[-1]["high"] >= mu + m * sd if k.get("side", "upper") == "upper" else c[-1]["low"] <= mu - m * sd
    if t in ("body", "wick"):
        x = c[int(k.get("i", -1))]
        return _cmp(_ratio(x, "body" if t == "body" else k.get("side", "lower")), k.get("op", ">"), float(k.get("v", 0.5)))
    if t == "breakout":
        n = int(k.get("lookback", 20))
        prev = c[-n - 1:-1]
        if len(prev) < n:
            return False
        return cl[-1] > max(x["high"] for x in prev) if k.get("side", "high") == "high" else cl[-1] < min(x["low"] for x in prev)
    if t == "level":
        n, tol = int(k.get("lookback", 30)), float(k.get("tol_pct", 0.02)) / 100
        prev = c[-n - 1:-1]
        if len(prev) < n:
            return False
        if k.get("side", "support") == "support":
            lv = min(x["low"] for x in prev)
            return abs(c[-1]["low"] - lv) <= lv * tol
        lv = max(x["high"] for x in prev)
        return abs(c[-1]["high"] - lv) <= lv * tol
    if t == "trend":
        n = int(k.get("lookback", 10))
        if len(cl) <= n:
            return False
        pct = (cl[-1] - cl[-n - 1]) / cl[-n - 1] * 100
        mn = float(k.get("min_pct", 0))
        return pct > mn if k.get("dir", "up") == "up" else pct < -mn
    return False


def match(c: list, rules: dict) -> bool:
    conds = rules.get("conditions") or []
    return bool(conds) and len(c) >= 30 and all(cond_ok(c, k) for k in conds)


def backtest(c: list, rules: dict) -> dict:
    """Hypothetical results of the rules on a candle history: entry at close of the matching candle."""
    exp, call = max(1, int(rules.get("expiry_candles", 1))), rules.get("direction") == "call"
    w = l_ = 0
    i = 30
    while i < len(c) - exp:
        if match(c[:i + 1], rules):
            d = c[i + exp]["close"] - c[i]["close"]
            if d != 0:
                w, l_ = (w + 1, l_) if (d > 0) == call else (w, l_ + 1)
            i += exp
        i += 1
    return {"wins": w, "losses": l_, "n": w + l_, "wr": round(w / (w + l_) * 100, 1) if w + l_ else None}


def describe(k: dict) -> str:
    t = k.get("t")
    m = {
        "colors": lambda: "свечи подряд: " + " ".join({"green": "🟩", "red": "🟥", "doji": "➕", "any": "·"}.get(s, s) for s in k.get("seq", [])),
        "rsi": lambda: f"RSI({k.get('period', 14)}) {k.get('op')} {k.get('v')}",
        "stoch": lambda: f"Stoch({k.get('period', 14)}) {k.get('op')} {k.get('v')}",
        "ema_cross": lambda: f"EMA{k.get('fast')} пересекла EMA{k.get('slow')} {'вверх' if k.get('dir') == 'up' else 'вниз'} (за {k.get('within', 1)} св.)",
        "price_vs_ema": lambda: f"цена {'выше' if k.get('side') == 'above' else 'ниже'} EMA{k.get('period')}",
        "bb": lambda: f"касание {'верхней' if k.get('side') == 'upper' else 'нижней'} полосы Боллинджера ({k.get('period', 20)}, {k.get('k', 2)})",
        "body": lambda: f"тело свечи {k.get('i', -1)} {k.get('op')} {k.get('v')} от размаха",
        "wick": lambda: f"{'верхняя' if k.get('side') == 'upper' else 'нижняя'} тень свечи {k.get('i', -1)} {k.get('op')} {k.get('v')} от размаха",
        "breakout": lambda: f"пробой {'максимума' if k.get('side') == 'high' else 'минимума'} за {k.get('lookback')} св.",
        "level": lambda: f"касание {'поддержки' if k.get('side') == 'support' else 'сопротивления'} за {k.get('lookback')} св. (±{k.get('tol_pct', 0.02)}%)",
        "trend": lambda: f"тренд {'вверх' if k.get('dir') == 'up' else 'вниз'} за {k.get('lookback')} св.",
    }.get(t)
    return m() if m else str(k)
