"""Chrome extension that uploads YouTube cookies automatically: on install, when a YouTube channel is subscribed, every 6 h."""
import hashlib
import io
import json
import secrets
import zipfile

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel

from auth import get_current_user
from db import db, get_settings, iso, now, update_settings

router = APIRouter(prefix="/api/youtube/ext")
MAX_AGE_H = 6

MANIFEST = {
    "manifest_version": 3, "name": "Signal Hub · YouTube cookies", "version": "1.0",
    "description": "Автоматически передаёт cookies YouTube в ваш торговый бот для чтения эфиров.",
    "permissions": ["cookies", "alarms"], "background": {"service_worker": "background.js"},
    "action": {"default_title": "Отправить cookies YouTube в бота"},
}

BACKGROUND = r"""importScripts("config.js");
const DOMAINS = ["youtube.com", "google.com"];
async function collect() {
  const all = [];
  for (const d of DOMAINS) all.push(...(await chrome.cookies.getAll({ domain: d })));
  return all.map((c) => ({ domain: c.domain, hostOnly: c.hostOnly, path: c.path, secure: c.secure, expirationDate: c.expirationDate || 0, name: c.name, value: c.value }));
}
async function badge(text, color) { try { await chrome.action.setBadgeText({ text }); await chrome.action.setBadgeBackgroundColor({ color }); } catch (e) {} }
async function push(force) {
  try {
    const h = { "X-Ext-Token": TOKEN, "Content-Type": "application/json" };
    if (!force) {
      const r = await fetch(APP + "/api/youtube/ext/need", { headers: h });
      if (!r.ok) return badge("!", "#FF3B30");
      if (!(await r.json()).need) return;
    }
    const cookies = await collect();
    if (!cookies.some((c) => c.domain.includes("youtube.com"))) return badge("вход", "#F5A623");
    const r = await fetch(APP + "/api/youtube/ext/push", { method: "POST", headers: h, body: JSON.stringify({ cookies }) });
    await badge(r.ok ? "ok" : "!", r.ok ? "#00C853" : "#FF3B30");
  } catch (e) { badge("!", "#FF3B30"); }
}
chrome.runtime.onInstalled.addListener(() => { chrome.alarms.create("yt", { periodInMinutes: 15 }); push(true); });
chrome.runtime.onStartup.addListener(() => { chrome.alarms.create("yt", { periodInMinutes: 15 }); push(false); });
chrome.alarms.onAlarm.addListener(() => push(false));
chrome.action.onClicked.addListener(() => push(true));
"""


def _h(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


@router.get("/extension.zip")
async def extension(app: str = Query(..., pattern=r"^https://[A-Za-z0-9.\-]+(:\d+)?$"), u: dict = Depends(get_current_user)):
    token = secrets.token_urlsafe(32)
    await update_settings(u["user_id"], {"yt_ext_token_hash": _h(token), "yt_ext_issued": iso()})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("signal-hub-yt/manifest.json", json.dumps({**MANIFEST, "host_permissions": ["https://*.youtube.com/*", "https://*.google.com/*", f"{app}/*"]}, ensure_ascii=False, indent=1))
        z.writestr("signal-hub-yt/background.js", BACKGROUND)
        z.writestr("signal-hub-yt/config.js", f"const APP = {json.dumps(app)};\nconst TOKEN = {json.dumps(token)};\n")
    return Response(buf.getvalue(), media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="signal-hub-yt.zip"'})


async def _uid(token: str) -> str:
    s = await db.settings.find_one({"yt_ext_token_hash": _h(token or "")}, {"_id": 1}) if token else None
    if not s:
        raise HTTPException(401, "Расширение не привязано — скачайте его заново в приложении")
    return s["_id"]


@router.get("/need")
async def need(x_ext_token: str = Header(None)):
    s = await get_settings(await _uid(x_ext_token))
    at = s.get("yt_cookies_at")
    old = not at or (now() - __import__("datetime").datetime.fromisoformat(at)).total_seconds() > MAX_AGE_H * 3600
    return {"need": bool(s.get("yt_channels")) and (not s.get("yt_cookies") or old or bool(s.get("yt_cookies_need")))}


class PushIn(BaseModel):
    cookies: list


def netscape(rows: list) -> str:
    out = ["# Netscape HTTP Cookie File"]
    for c in rows:
        d = str(c.get("domain", ""))
        if not d or "\t" in str(c.get("value", "")):
            continue
        sub = not c.get("hostOnly") and d.startswith(".")
        out.append("\t".join([d, "TRUE" if sub else "FALSE", c.get("path") or "/", "TRUE" if c.get("secure") else "FALSE",
                              str(int(float(c.get("expirationDate") or 0))), str(c.get("name", "")), str(c.get("value", ""))]))
    return "\n".join(out) + "\n"


@router.post("/push")
async def push(body: PushIn, x_ext_token: str = Header(None)):
    import yt_monitor
    uid = await _uid(x_ext_token)
    txt = netscape(body.cookies[:3000])
    if "youtube.com" not in txt:
        raise HTTPException(400, "В браузере нет входа в YouTube")
    await update_settings(uid, {"yt_cookies": txt, "yt_cookies_at": iso(), "yt_cookies_src": "extension", "yt_cookies_need": False})
    await yt_monitor.sync(yt_monitor.fan_out)
    return {"ok": True, "lines": txt.count("\n") - 1}


@router.get("/status")
async def status(u: dict = Depends(get_current_user)):
    s = await get_settings(u["user_id"])
    return {"linked": bool(s.get("yt_ext_token_hash")), "issued": s.get("yt_ext_issued"), "at": s.get("yt_cookies_at"),
            "src": s.get("yt_cookies_src"), "need": bool(s.get("yt_cookies_need"))}
