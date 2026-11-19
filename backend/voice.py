import asyncio
import json
import os
import re
import time
import uuid
import tempfile
import logging
from datetime import datetime
from http.cookiejar import MozillaCookieJar
from urllib.parse import urljoin
import httpx
from db import db, iso

log = logging.getLogger("voice")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}

PAIR_TOKEN = re.compile(r"^[A-Z]{3}/[A-Z]{3}$")
EXP_TOKEN = re.compile(r"^(\d{1,3}) (мин|сек)$")
FIXED = {"вверх", "вниз", "вход", "перекрытие", "пара", "стоп", "OTC"}

BUILTIN = [
    ("евро доллар", "EUR/USD"), ("евродоллар", "EUR/USD"), ("евро бакс", "EUR/USD"), ("фунт доллар", "GBP/USD"),
    ("доллар иена", "USD/JPY"), ("доллар йена", "USD/JPY"), ("евро иена", "EUR/JPY"), ("евро йена", "EUR/JPY"),
    ("фунт иена", "GBP/JPY"), ("фунт йена", "GBP/JPY"), ("евро фунт", "EUR/GBP"), ("доллар франк", "USD/CHF"),
    ("доллар канадец", "USD/CAD"), ("доллар кад", "USD/CAD"), ("австралиец", "AUD/USD"), ("австралийский доллар", "AUD/USD"),
    ("ауди доллар", "AUD/USD"), ("новозеландец", "NZD/USD"), ("киви", "NZD/USD"), ("биткоин", "BTC/USD"), ("биток", "BTC/USD"),
    ("эфириум", "ETH/USD"), ("золото", "XAU/USD"), ("голд", "XAU/USD"), ("отс", "OTC"), ("otc", "OTC"), ("о т с", "OTC"),
    ("вверх", "вверх"), ("наверх", "вверх"), ("на повышение", "вверх"), ("выше", "вверх"), ("колл", "вверх"), ("call", "вверх"),
    ("покупку", "вверх"), ("покупка", "вверх"), ("вниз", "вниз"), ("на понижение", "вниз"), ("ниже", "вниз"), ("пут", "вниз"),
    ("put", "вниз"), ("продажу", "вниз"), ("продажа", "вниз"),
    ("открываю", "вход"), ("открыл", "вход"), ("открыла", "вход"), ("открываем", "вход"), ("заходим", "вход"), ("захожу", "вход"),
    ("входим", "вход"), ("вхожу", "вход"), ("ставлю", "вход"), ("ставим", "вход"), ("жмем", "вход"), ("жму", "вход"), ("берем", "вход"),
    ("покупаю", "вход вверх"), ("покупаем", "вход вверх"), ("купил", "вход вверх"), ("купила", "вход вверх"), ("купим", "вход вверх"),
    ("продаю", "вход вниз"), ("продаем", "вход вниз"), ("продал", "вход вниз"), ("продала", "вход вниз"), ("продадим", "вход вниз"),
    ("перекрытие", "перекрытие"), ("перекрываем", "перекрытие"), ("перекрываю", "перекрытие"), ("перекрываемся", "перекрытие"),
    ("перекрытием", "перекрытие"), ("догоняем", "перекрытие"), ("догон", "перекрытие"),
    ("работаем по", "пара"), ("торгуем", "пара"), ("переходим на", "пара"), ("валютная пара", "пара"), ("пара", "пара"),
    ("одну минуту", "1 мин"), ("одна минута", "1 мин"), ("на минуту", "1 мин"), ("две минуты", "2 мин"), ("три минуты", "3 мин"),
    ("пять минут", "5 мин"), ("тридцать секунд", "30 сек"), ("полминуты", "30 сек"),
    ("закончим", "стоп"), ("заканчиваем", "стоп"), ("фиксирую убыток", "стоп"),
]
NUM_EXP = [(re.compile(r"(?<!\w)(\d{1,3}) ?(?:минут\w*|мин)(?!\w)"), "мин"), (re.compile(r"(?<!\w)(\d{1,3}) ?(?:секунд\w*|сек)(?!\w)"), "сек")]
_C = "eur|usd|gbp|jpy|aud|cad|chf|nzd|btc|eth|xau"
CUR = re.compile(rf"(?<!\w)({_C}) ?/? ?({_C})(?!\w)")
HINT = re.compile(r"(вверх|вниз|покуп|прода|перекр|открыва|открыл|заход|вход|ставл|минут|доллар|евро|фунт|колл|пут|отс)", re.I)


def valid_meaning(m: str) -> bool:
    return bool(PAIR_TOKEN.match(m)) or bool(EXP_TOKEN.match(m)) or (bool(m) and all(x in FIXED for x in m.split()))


def norm(text: str) -> str:
    return " ".join(re.sub(r"[^\w/ ]+", " ", text.lower().replace("ё", "е")).split())


def canon(text: str, rules: list) -> str:
    t = f" {norm(text)} "
    for rx, unit in NUM_EXP:
        t = rx.sub(lambda m: f" ⟦{m.group(1)} {unit}⟧ ", t)
    t = CUR.sub(lambda m: f" ⟦{m.group(1).upper()}/{m.group(2).upper()}⟧ ", t)
    for phrase, meaning in sorted(rules + BUILTIN, key=lambda r: -len(r[0])):
        p = norm(phrase)
        if p:
            t = re.sub(r"(?<![\w⟦])" + re.escape(p) + r"(?![\w⟧])", f" ⟦{meaning}⟧ ", t)
    return " ".join(t.split())


def tokens(c: str) -> list:
    out = []
    for x in re.findall(r"⟦([^⟧]+)⟧", c):
        out += [x] if PAIR_TOKEN.match(x) or EXP_TOKEN.match(x) else x.split()
    return out


def detect(tk: list):
    pair = next((x for x in tk if PAIR_TOKEN.match(x)), None)
    dirs = [x for x in tk if x in ("вверх", "вниз")]
    exp = next((x for x in tk if EXP_TOKEN.match(x)), None)
    seconds = None
    if exp:
        n, unit = EXP_TOKEN.match(exp).groups()
        seconds = int(n) * (60 if unit == "мин" else 1)
    base = {"asset": pair.replace("/", "") if pair else None, "otc": "OTC" in tk}
    if dirs and ("вход" in tk or "перекрытие" in tk):
        return {**base, "kind": "open", "direction": "call" if dirs[-1] == "вверх" else "put",
                "overlap": "перекрытие" in tk, "expiry": seconds if seconds and 5 <= seconds <= 3600 else None}
    if pair and "пара" in tk:
        return {**base, "kind": "pair"}
    return None


_rules_cache: dict = {}


async def get_rules(cid: str, uid: str) -> list:
    hit = _rules_cache.get((cid, uid))
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    rows = await db.dialects.find({"channel_id": cid, "user_id": uid}, {"_id": 0, "phrase": 1, "meaning": 1}).to_list(1000)
    rules = [(r["phrase"], r["meaning"]) for r in rows]
    _rules_cache[(cid, uid)] = (time.time(), rules)
    return rules


async def add_rule(cid: str, uid: str, phrase: str, meaning: str, source: str) -> dict:
    phrase = norm(phrase)
    r = {"id": str(uuid.uuid4()), "channel_id": cid, "user_id": uid, "phrase": phrase, "meaning": meaning, "source": source,
         "hits": 1, "created_at": iso()}
    old = await db.dialects.find_one({"channel_id": cid, "user_id": uid, "phrase": phrase}, {"_id": 0})
    if old:
        await db.dialects.update_one({"id": old["id"]}, {"$set": {"meaning": meaning, "source": source}, "$inc": {"hits": 1}})
        r = {**old, "meaning": meaning, "source": source}
    else:
        await db.dialects.insert_one(dict(r))
    _rules_cache.pop((cid, uid), None)
    return r


def analyze(text: str, rules: list) -> dict:
    c = canon(text, rules)
    tk = tokens(c)
    return {"canonical": c, "tokens": tk, "detection": detect(tk)}


LEARN_SYS = """Ты изучаешь речь конкретного трейдера бинарных опционов в прямом эфире. Дан фрагмент автоматических субтитров (ошибки распознавания, нет пунктуации).
Определи: 1) отдаёт ли трейдер ПРЯМО СЕЙЧАС команду открыть сделку; 2) какие слова и выражения этого трейдера означают пару, направление, вход, перекрытие или время экспирации.
Верни ТОЛЬКО JSON: {"signal": {"asset": "EUR/USD" или null, "otc": false, "direction": "call"|"put", "overlap": false, "expiry_seconds": 60 или null} или null, "rules": [{"phrase": "фраза дословно из текста", "meaning": "..."}]}
meaning — одно из: "вверх", "вниз", "вход", "вход вверх", "вход вниз", "перекрытие", "пара", "стоп", "OTC", пара вида "EUR/USD", экспирация вида "1 мин" или "30 сек".
phrase должна дословно встречаться в тексте (1-4 слова). Если трейдер рассуждает или делает прогноз без команды — signal = null. Не выдумывай правила."""


async def learn(cid: str, uids: list, text: str):
    from emergentintegrations.llm.chat import LlmChat, UserMessage
    chat = LlmChat(api_key=os.environ["EMERGENT_LLM_KEY"], session_id=f"voice-{uuid.uuid4()}", system_message=LEARN_SYS).with_model("openai", "gpt-5.4-mini")
    raw = await chat.send_message(UserMessage(text=text[-1500:]))
    data = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
    low = norm(text)
    for r in data.get("rules") or []:
        p, m = norm(str(r.get("phrase", ""))), str(r.get("meaning", "")).strip()
        if 2 <= len(p) <= 40 and p in low and valid_meaning(m) and not any(norm(b[0]) == p for b in BUILTIN):
            for uid in uids:
                await add_rule(cid, uid, p, m, "ai")
    sg = data.get("signal")
    if not sg or sg.get("direction") not in ("call", "put"):
        return None
    a = str(sg.get("asset") or "").upper()
    exp = sg.get("expiry_seconds")
    return {"kind": "open", "asset": a.replace("/", "") if PAIR_TOKEN.match(a) else None, "otc": bool(sg.get("otc")),
            "direction": sg["direction"], "overlap": bool(sg.get("overlap")), "ai": True,
            "expiry": int(exp) if isinstance(exp, (int, float)) and 5 <= exp <= 3600 else None}


# Captions
class CaptionError(Exception):
    pass


def _pick(info: dict):
    subs = {k: v for k, v in (info.get("subtitles") or {}).items() if k != "live_chat"}
    for src in (subs, info.get("automatic_captions") or {}):
        keys = list(src)
        order = [k for k in keys if k.endswith("-orig")] + [k for k in keys if k.startswith("ru")] + keys
        for k in order:
            for f in src[k]:
                if f.get("url") and (f.get("ext") == "vtt" or "m3u8" in (f.get("protocol") or "")):
                    return k, f["url"]
    return None


def extract_captions(vid: str, cookies: str) -> dict:
    import yt_dlp
    path = None
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True}
    if cookies:
        fd, path = tempfile.mkstemp(suffix=".txt")
        with os.fdopen(fd, "w") as fh:
            fh.write(cookies if cookies.startswith("# ") else "# Netscape HTTP Cookie File\n" + cookies)
        opts["cookiefile"] = path
    jar = MozillaCookieJar()
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            info = y.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
        if path:
            jar.filename = path
            jar.load(ignore_discard=True, ignore_expires=True)
    except Exception as e:
        msg = str(e)
        if "Sign in" in msg or "bot" in msg:
            raise CaptionError("YouTube требует вход: загрузите свежий файл cookies")
        raise CaptionError(msg[:200])
    finally:
        if path:
            os.unlink(path)
    return {"is_live": info.get("is_live"), "pick": _pick(info), "jar": jar}


def vtt_text(body: str) -> str:
    out = []
    for line in body.splitlines():
        s = line.strip()
        if not s or s.startswith(("WEBVTT", "X-TIMESTAMP", "NOTE", "Kind:", "Language:")) or "-->" in s or s.isdigit():
            continue
        s = re.sub(r"<[^>]+>", "", s).strip()
        if s:
            out.append(s)
    return " ".join(out)


def new_words(tail: list, text: str) -> list:
    w = text.split()
    for k in range(min(len(tail), len(w)), 0, -1):
        if tail[-k:] == w[:k]:
            return w[k:]
    return w


def _ts(pdt):
    try:
        return datetime.fromisoformat(pdt.replace("Z", "+00:00")).timestamp()
    except Exception:
        return time.time()


async def stream_captions(url: str, jar, on_text, stop) -> None:
    seen, first = {}, True
    async with httpx.AsyncClient(headers=UA, cookies=jar, timeout=20, follow_redirects=True) as c:
        while not stop():
            r = await c.get(url)
            if r.status_code != 200:
                raise CaptionError(f"YouTube отклонил субтитры ({r.status_code}): обновите cookies")
            if not r.text.startswith("#EXTM3U"):
                await on_text(time.time(), vtt_text(r.text))
                return
            segs, pdt, dur = [], None, 5
            for line in r.text.splitlines():
                if line.startswith("#EXT-X-PROGRAM-DATE-TIME:"):
                    pdt = line.split(":", 1)[1]
                elif line.startswith("#EXT-X-TARGETDURATION:"):
                    dur = int(line.split(":", 1)[1] or 5)
                elif line and not line.startswith("#"):
                    segs.append((urljoin(url, line), pdt))
                    pdt = None
            new = [s for s in segs if s[0] not in seen]
            if first:
                new, first = new[-2:], False
            for u, p in new:
                seen[u] = 1
                rr = await c.get(u)
                if rr.status_code == 403:
                    raise CaptionError("YouTube блокирует субтитры (403): обновите cookies")
                if rr.status_code == 200:
                    await on_text(_ts(p) if p else time.time(), vtt_text(rr.text))
            if len(seen) > 600:
                seen = dict(list(seen.items())[-300:])
            if "#EXT-X-ENDLIST" in r.text:
                return
            await asyncio.sleep(max(2, dur))


class VoiceListener:
    def __init__(self, cid: str, on_detect):
        self.cid, self.on_detect = cid, on_detect
        self.buf, self.tail, self.cool, self.cut, self.last_ai = [], [], {}, {}, 0.0
        self.users = []
        self.state = {"status": "выкл", "error": None, "lang": None, "last_text": "", "detections": 0, "learned": 0}

    async def run_once(self, vid: str, cookies: str, enabled) -> str:
        self.state.update(status="подключение", error=None)
        info = await asyncio.to_thread(extract_captions, vid, cookies)
        if info["is_live"] is False:
            return "ended"
        if not info["pick"]:
            raise CaptionError("У эфира нет субтитров (автосубтитры выключены)")
        lang, url = info["pick"]
        self.state.update(status="слушаю", lang=lang)
        await stream_captions(url, info["jar"], self.feed, lambda: not enabled())
        return "ended"

    async def feed(self, ts: float, text: str, dedupe: bool = True) -> None:
        words = new_words(self.tail, text) if dedupe else text.split()
        if not words:
            return
        self.tail = (self.tail + words)[-40:]
        chunk = " ".join(words)
        self.state["last_text"] = (self.state["last_text"] + " " + chunk)[-300:]
        self.buf = [b for b in self.buf if ts - b[0] <= 15] + [(ts, chunk)]
        pending = []
        for uid, learn_on in self.users:
            win = " ".join(c for t, c in self.buf if t > self.cut.get(uid, 0))
            det = analyze(win, await get_rules(self.cid, uid))["detection"] if win else None
            if det:
                self.cut[uid] = ts
                await self.fire(uid, det, ts, win)
            elif learn_on and win:
                pending.append(uid)
        joined = " ".join(c for _, c in self.buf)
        if pending and HINT.search(joined) and len(joined.split()) >= 6 and time.time() - self.last_ai > 30:
            self.last_ai = time.time()
            asyncio.create_task(self._learn(pending, joined, ts))

    async def fire(self, uid: str, det: dict, ts: float, text: str) -> None:
        k = (uid, det["kind"], det.get("asset"), det.get("direction"), det.get("overlap"))
        if time.time() - self.cool.get(k, 0) < 40:
            return
        self.cool[k] = time.time()
        self.state["detections"] += 1
        await self.on_detect(uid, self.cid, det, ts, text)

    async def _learn(self, uids: list, text: str, ts: float) -> None:
        try:
            before = await db.dialects.count_documents({"channel_id": self.cid, "user_id": uids[0]})
            det = await learn(self.cid, uids, text)
            self.state["learned"] += await db.dialects.count_documents({"channel_id": self.cid, "user_id": uids[0]}) - before
            if det:
                for uid in uids:
                    if self.cut.get(uid, 0) < ts:
                        self.cut[uid] = ts
                        await self.fire(uid, det, ts, text)
        except Exception as e:
            log.warning("learn %s: %s", self.cid, e)


BROWSER: dict = {}


async def _browser_detect(uid: str, cid: str, det: dict, ts: float, text: str) -> None:
    from engine import process_voice
    asyncio.create_task(process_voice(uid, cid, det, ts, text))


async def ingest(uid: str, cid: str, text: str, learn_on: bool) -> dict:
    lst = BROWSER.get((uid, cid))
    if not lst:
        lst = BROWSER[(uid, cid)] = VoiceListener(cid, _browser_detect)
    lst.users = [(uid, learn_on)]
    lst.state.update(status="слушаю (вкладка браузера)", error=None, lang="ru", updated=time.time())
    await lst.feed(time.time(), text, dedupe=False)
    return lst.state


def browser_state(uid: str, cid: str):
    lst = BROWSER.get((uid, cid))
    if lst and time.time() - lst.state.get("updated", 0) < 120:
        return lst.state
    return {"status": "ждёт вкладку «Слушать эфир»", "error": None, "detections": lst.state["detections"] if lst else 0,
            "learned": lst.state["learned"] if lst else 0, "last_text": lst.state["last_text"] if lst else ""}
