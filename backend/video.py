import json
import logging
import os
import re
import time
import uuid
from collections import Counter

from emergentintegrations.llm.chat import ImageContent, LlmChat, UserMessage

log = logging.getLogger("video")

SYS = """You read a cropped screenshot of a trader's Pocket Option screen during a live stream.
List every trade that is currently OPEN (active, with a running countdown) that you can see.
Return ONLY JSON: {"trades": [{"asset": "EUR/USD", "otc": true, "direction": "call"|"put", "amount": 10, "seconds_left": 25}]}
direction: call = up / higher / buy / green arrow up; put = down / lower / sell / red arrow down.
amount: stake as a number or null. seconds_left: remaining time in seconds or null. If nothing is open return {"trades": []}. Never guess unreadable assets."""

STD = [5, 10, 15, 30, 60, 120, 180, 300, 600, 900, 1800, 3600]
STATE: dict = {}


def std_expiry(left):
    if not isinstance(left, (int, float)) or left <= 0:
        return None
    return next((x for x in STD if x >= left), 3600)


async def read_frame(b64: str) -> list:
    chat = LlmChat(api_key=os.environ["EMERGENT_LLM_KEY"], session_id=f"video-{uuid.uuid4()}", system_message=SYS) \
        .with_model("gemini", "gemini-2.5-flash")
    raw = await chat.send_message(UserMessage(text="Open trades on this screen?", file_contents=[ImageContent(image_base64=b64)]))
    m = re.search(r"\{.*\}", raw or "", re.S)
    trades = (json.loads(m.group(0)) if m else {}).get("trades") or []
    out = []
    for t in trades:
        a = re.sub(r"[^A-Z]", "", str(t.get("asset") or "").upper().replace("OTC", ""))
        if len(a) < 3 or t.get("direction") not in ("call", "put"):
            continue
        out.append({"asset": a, "otc": bool(t.get("otc")) or "OTC" in str(t.get("asset")).upper(), "direction": t["direction"],
                    "amount": t.get("amount"), "expiry": std_expiry(t.get("seconds_left"))})
    return out


def new_trades(uid: str, cid: str, trades: list) -> list:
    """Trades whose (asset, direction, amount) count grew since the previous frame; the first frame is only a baseline."""
    sig = Counter((t["asset"], t["otc"], t["direction"], t["amount"]) for t in trades)
    st = STATE.get((uid, cid))
    STATE[(uid, cid)] = {"seen": sig, "at": time.time(), "open": len(trades),
                         "frames": (st or {}).get("frames", 0) + 1, "detections": (st or {}).get("detections", 0)}
    if not st or time.time() - st["at"] > 120:
        return []
    fresh = []
    for k, n in sig.items():
        if n > st["seen"].get(k, 0):
            fresh.append(next(t for t in trades if (t["asset"], t["otc"], t["direction"], t["amount"]) == k))
    STATE[(uid, cid)]["detections"] += len(fresh)
    return fresh


def is_overlap(uid: str, cid: str, amount) -> bool:
    """Stake clearly bigger than the trader's previous one within 5 minutes = martingale overlap."""
    st = STATE.setdefault((uid, cid), {})
    prev, at = st.get("last_amt"), st.get("last_amt_at", 0)
    if isinstance(amount, (int, float)) and amount > 0:
        st.update(last_amt=amount, last_amt_at=time.time())
        return bool(prev) and time.time() - at < 300 and amount >= prev * 1.5
    return False


def state(uid: str, cid: str) -> dict:
    st = STATE.get((uid, cid)) or {}
    return {"frames": st.get("frames", 0), "detections": st.get("detections", 0), "open": st.get("open", 0)}
