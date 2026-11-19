import asyncio
import html
import json
import re
import time
import logging
import httpx
from db import db, now, iso
from voice import VoiceListener

log = logging.getLogger("youtube")

H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
     "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8"}
PREFILTER = re.compile(r"([A-Z]{3}\s*/?\s*[A-Z]{3}|OTC|ОТС|call|put|вверх|вниз|выше|ниже|up|down|buy|sell|перекр|🔼|🔽|⬆|⬇|📈|📉)", re.I)
STAFF = ("owner", "moderator", "владелец", "модератор")


def _client():
    return httpx.AsyncClient(headers=H, timeout=20, follow_redirects=True, cookies={"CONSENT": "YES+1"})


def normalize_link(link: str) -> str:
    s = link.strip()
    if s.startswith("@"):
        return f"https://www.youtube.com/{s}"
    if not s.startswith("http"):
        s = "https://" + s
    return s


async def resolve_channel(link: str) -> dict:
    url = normalize_link(link)
    async with _client() as c:
        r = await c.get(url)
    m = (re.search(r'"externalId":"(UC[\w-]{22})"', r.text) or re.search(r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"', r.text)
         or re.search(r'"videoDetails":\{.{0,3000}?"channelId":"(UC[\w-]{22})"', r.text) or re.search(r'"channelId":"(UC[\w-]{22})"', r.text))
    if not m:
        raise RuntimeError("Не удалось определить YouTube-канал по ссылке")
    curl = f"https://www.youtube.com/channel/{m.group(1)}"
    if any(x in url for x in ("/watch", "youtu.be", "/live/", "/shorts/")):
        async with _client() as c:
            r = await c.get(curl)
    title = re.search(r'<meta property="og:title" content="([^"]+)"', r.text)
    return {"id": f"yt:{m.group(1)}", "title": html.unescape(title.group(1)) if title else m.group(1), "url": curl}


async def find_live(channel_url: str):
    for _ in range(3):
        vid = await _find_live_once(channel_url)
        if vid:
            return vid
        await asyncio.sleep(2)
    return None


async def _find_live_once(channel_url: str):
    cid = channel_url.rstrip("/").split("/")[-1]
    async with _client() as c:
        r = await c.get(channel_url.rstrip("/") + "/live")
    i = r.text.find("ytInitialPlayerResponse = ")
    if i >= 0:
        try:
            pr, _ = json.JSONDecoder().raw_decode(r.text[i + len("ytInitialPlayerResponse = "):])
            vd = pr.get("videoDetails") or {}
            if vd.get("isLive") and vd.get("channelId") == cid:
                return vd.get("videoId")
            if vd:
                return None
        except ValueError:
            pass
    ep = re.search(r'"currentVideoEndpoint":\{.{0,600}?"url":"/watch\?v=([\w-]{11})', r.text)
    if ep and '"isLive":true' in r.text and cid in r.text:
        return ep.group(1)
    m = re.search(r'<link rel="canonical" href="https://www\.youtube\.com/watch\?v=([\w-]{11})"', r.text)
    i = r.text.find('"videoDetails":{')
    if not m or i < 0:
        return None
    block = r.text[i:i + 20000]
    owner = re.search(r'"channelId":"(UC[\w-]{22})"', block)
    if '"isLive":true' not in block or not owner or owner.group(1) != cid:
        return None
    return m.group(1)


class ChatMonitor:
    def __init__(self, cid: str, url: str, on_message):
        self.cid, self.url, self.on_message = cid, url, on_message
        self.state = {"live": False, "video_id": None, "error": None, "checked_at": None, "messages": 0}
        self.chat_all = False
        self.voice, self.voice_uids = False, []
        self.listener = VoiceListener(cid, fan_out_voice)
        self.task = asyncio.create_task(self.run())

    async def run(self):
        while True:
            try:
                vid = await find_live(self.url)
                self.state.update(live=bool(vid), video_id=vid, checked_at=iso(), error=None)
                if vid:
                    try:
                        await self.live_session(vid)
                    finally:
                        self.state["live"] = False
                        self.listener.state["status"] = "выкл"
            except asyncio.CancelledError:
                return
            except Exception as e:
                self.state.update(error=str(e)[:200], checked_at=iso())
                log.warning("yt %s: %s", self.cid, e)
            await asyncio.sleep(60)

    async def live_session(self, vid: str):
        chat = asyncio.create_task(self.poll_chat(vid))
        voice = asyncio.create_task(self.voice_loop(vid, chat))
        try:
            await asyncio.wait({chat})
            if chat.exception():
                self.state["error"] = str(chat.exception())[:200]
            if self.voice:
                await voice
        finally:
            voice.cancel()

    async def get_cookies(self) -> str:
        for uid in self.voice_uids:
            s = await db.settings.find_one({"_id": uid}, {"yt_cookies": 1})
            if s and s.get("yt_cookies"):
                return s["yt_cookies"]
        return ""

    async def voice_loop(self, vid: str, chat):
        while True:
            if not self.voice:
                self.listener.state["status"] = "выкл"
                if chat.done():
                    return
                await asyncio.sleep(10)
                continue
            try:
                if await self.listener.run_once(vid, await self.get_cookies(), lambda: self.voice) == "ended" and self.voice:
                    return
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.listener.state.update(status="ошибка", error=str(e)[:200])
                log.warning("voice %s: %s", self.cid, e)
            await asyncio.sleep(60)
            if chat.done() and await find_live(self.url) != vid:
                return

    async def poll_chat(self, vid: str):
        async with _client() as c:
            r = await c.get(f"https://www.youtube.com/live_chat?is_popout=1&v={vid}")
            key = re.search(r'"INNERTUBE_API_KEY":"([^"]+)"', r.text)
            ver = re.search(r'"clientVersion":"([^"]+)"', r.text)
            cont = re.search(r'"continuation":"([^"]+)"', r.text)
            if not (key and ver and cont):
                raise RuntimeError("Чат эфира недоступен")
            key, ver, cont = key.group(1), ver.group(1), cont.group(1)
            first, misses = True, 0
            while cont:
                body = {"context": {"client": {"clientName": "WEB", "clientVersion": ver}}, "continuation": cont}
                j = (await c.post(f"https://www.youtube.com/youtubei/v1/live_chat/get_live_chat?key={key}&prettyPrint=false", json=body)).json()
                lc = j.get("continuationContents", {}).get("liveChatContinuation")
                if not lc:
                    misses += 1
                    if misses > 3:
                        return
                    await asyncio.sleep(5)
                    continue
                misses = 0
                if not first:
                    for a in lc.get("actions", []):
                        await self._handle(a)
                first = False
                cs = (lc.get("continuations") or [{}])[0]
                cd = cs.get("invalidationContinuationData") or cs.get("timedContinuationData") or cs.get("reloadContinuationData") or {}
                cont = cd.get("continuation")
                await asyncio.sleep(max(2.0, min(cd.get("timeoutMs", 5000) / 1000, 8)))

    async def _handle(self, a: dict):
        it = a.get("addChatItemAction", {}).get("item", {}).get("liveChatTextMessageRenderer")
        if not it:
            return
        text = "".join(r.get("text", "") or r.get("emoji", {}).get("shortcuts", [""])[0] for r in it.get("message", {}).get("runs", []))
        badges = " ".join((b.get("liveChatAuthorBadgeRenderer", {}).get("tooltip") or "").lower() for b in it.get("authorBadges", []))
        if not self.chat_all and not any(s in badges for s in STAFF):
            return
        if not text or not PREFILTER.search(text):
            return
        ts = int(it.get("timestampUsec", time.time() * 1e6)) / 1e6
        self.state["messages"] += 1
        await self.on_message(self.cid, text, ts)

    def stop(self):
        self.task.cancel()


monitors: dict = {}


async def sync(on_message) -> None:
    wanted = {}
    async for s in db.settings.find({"yt_channels.0": {"$exists": True}}, {"yt_channels": 1, "yt_cookies": 1}):
        for ch in s["yt_channels"]:
            w = wanted.setdefault(ch["id"], {"url": ch["url"], "chat_all": False, "voice": False, "learn": False, "uids": []})
            w["chat_all"] = w["chat_all"] or ch.get("chat_all", False)
            if ch.get("voice"):
                w["voice"], w["learn"] = True, w["learn"] or ch.get("learn", True)
                w["uids"].insert(0, s["_id"]) if s.get("yt_cookies") else w["uids"].append(s["_id"])
    for cid in list(monitors):
        if cid not in wanted:
            monitors.pop(cid).stop()
    for cid, w in wanted.items():
        if cid not in monitors:
            monitors[cid] = ChatMonitor(cid, w["url"], on_message)
        m = monitors[cid]
        m.chat_all, m.voice, m.voice_uids, m.listener.learn_on = w["chat_all"], w["voice"], w["uids"], w["learn"]


async def fan_out(cid: str, text: str, ts: float) -> None:
    from engine import process_signal
    async for s in db.settings.find({"yt_channels.id": cid}, {"_id": 1}):
        asyncio.create_task(process_signal(s["_id"], text, cid, captured_at=ts))


async def fan_out_voice(cid: str, det: dict, ts: float, transcript: str) -> None:
    from engine import process_voice
    async for s in db.settings.find({"yt_channels": {"$elemMatch": {"id": cid, "voice": True}}}, {"_id": 1}):
        asyncio.create_task(process_voice(s["_id"], cid, det, ts, transcript))


def state(cid: str) -> dict:
    m = monitors.get(cid)
    if not m:
        return {"live": False, "error": None, "checked_at": None, "messages": 0, "voice_state": None}
    return {**m.state, "voice_state": m.listener.state}
