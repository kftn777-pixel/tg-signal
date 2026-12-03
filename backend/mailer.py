"""Transactional email via Emergent managed email (password reset code + one-time sign-in link)."""
import ipaddress
import logging
import os
import re
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException

logger = logging.getLogger("mailer")
EMAIL_BASE_URL = "https://integrations.emergentagent.com"

_SHORTENERS = ("bit.ly", "tinyurl.com", "t.co", "is.gd", "cutt.ly", "goo.gl", "rebrand.ly")
_CRED_ASK = ("reply with your password", "reply with the code", "send your password", "cvv",
             "send us your password", "enter your password below", "confirm your card number",
             "your full card number", "seed phrase", "recovery phrase", "verify your card",
             "social security number", "confirm your bank details")
_HOSTISH = re.compile(r"\b(?:https?://)?((?:[a-z0-9-]+\.)+[a-z]{2,})", re.I)


def _host_ok(host: str) -> bool:
    if not host or "xn--" in host:
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    return not any(host == s or host.endswith("." + s) for s in _SHORTENERS)


def _same_site(shown: str, real: str) -> bool:
    return shown == real or real.endswith("." + shown) or shown.endswith("." + real)


class _EmailScan(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.urls, self.anchors = set(), [], []
        self._href, self._text = None, []

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag.lower())
        self.urls += [v for k, v in attrs if k.lower() in ("href", "src") and v]
        if tag.lower() == "a":
            self._href = dict((k.lower(), v) for k, v in attrs).get("href")
            self._text = []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "a" and self._href is not None:
            self.anchors.append((self._href, "".join(self._text)))
            self._href, self._text = None, []


def _assert_safe_email(subject: str, html: str) -> None:
    scan = _EmailScan()
    scan.feed(html)
    if scan.tags & {"form", "input", "textarea", "select"}:
        raise ValueError("No forms or input fields in email (G2)")
    body = f"{subject}\n{html}".lower()
    for p in _CRED_ASK:
        if p in body:
            raise ValueError(f"Email asks the recipient for credentials: {p!r} (G2)")
    for url in scan.urls:
        low = url.strip().lower()
        if low.startswith(("mailto:", "tel:", "cid:", "#")):
            continue
        if not low.startswith("https://"):
            raise ValueError(f"Email links/assets must be absolute https: {url!r} (G3)")
        host = urlparse(low).hostname or ""
        if not _host_ok(host) or urlparse(low).username is not None:
            raise ValueError(f"Shortened, numeric-host or credential-bearing URL: {url!r} (G3)")
    for href, text in scan.anchors:
        real = urlparse(href.strip().lower()).hostname or ""
        if not real:
            continue
        for m in _HOSTISH.finditer(text):
            if not _same_site(m.group(1).lower(), real):
                raise ValueError(f"Anchor text {m.group(1)!r} ≠ real link host {real!r} (G3)")


async def send_email(*, to: str, subject: str, html: str) -> str | None:
    _assert_safe_email(subject, html)
    payload = {"to": [to], "subject": subject, "html": html, "from_name": os.environ["EMAIL_FROM_NAME"]}
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(f"{EMAIL_BASE_URL}/api/v1/email/send",
                                     headers={"X-Email-Key": os.environ["EMERGENT_EMAIL_KEY"]}, json=payload)
        resp.raise_for_status()
        return resp.json().get("id")
    except httpx.HTTPStatusError as e:
        try:
            code = e.response.json().get("code", "")
        except ValueError:
            code = ""
        if code in ("insufficient_credits", "integration_disabled", "daily_limit_reached"):
            logger.warning("Email paused: %s (%s): %s", code, e.response.status_code, e.response.text[:200])
            raise HTTPException(503, "Отправка писем временно недоступна")
        logger.error("Email send failed: %s %s", e.response.status_code, e.response.text[:300])
        raise HTTPException(502, "Не удалось отправить письмо")
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Email send error: %s", e)
        raise HTTPException(500, "Не удалось отправить письмо")


def _wrap(inner: str) -> str:
    brand = escape(os.environ["EMAIL_FROM_NAME"])
    return ('<table role="presentation" width="100%" style="background:#09090b"><tr><td style="padding:28px;font-family:Arial,sans-serif;color:#e4e4e7">'
            f'<p style="font-size:18px;font-weight:bold;margin:0 0 16px">{brand}</p>{inner}'
            f'<p style="font-size:12px;color:#71717a;margin-top:24px">Письмо отправлено {brand}. Если вы ничего не запрашивали — просто удалите его, '
            'ваш аккаунт в безопасности. Мы никогда не просим пароль в письмах.</p></td></tr></table>')


def _button(url: str, label: str) -> str:
    return (f'<p style="margin:20px 0"><a href="{escape(url)}" style="background:#ffffff;color:#000000;padding:12px 20px;'
            f'text-decoration:none;font-weight:bold;display:inline-block">{escape(label)}</a></p>')


async def send_reset(to: str, code: str, link: str) -> None:
    html = _wrap(f'<p>Код для сброса пароля:</p><p style="font-size:28px;letter-spacing:6px;font-weight:bold;font-family:monospace">{escape(code)}</p>'
                 '<p>Введите его на странице «Забыли пароль?» вместе с новым паролем — или нажмите кнопку и задайте новый пароль сразу.</p>'
                 + _button(link, "Задать новый пароль") + '<p style="color:#a1a1aa">Код и кнопка действуют 15 минут, один раз.</p>')
    await send_email(to=to, subject=f"Сброс пароля — {os.environ['EMAIL_FROM_NAME']}", html=html)


async def send_login_link(to: str, link: str) -> None:
    html = _wrap('<p>Нажмите кнопку, чтобы войти в аккаунт без пароля:</p>' + _button(link, "Войти")
                 + '<p style="color:#a1a1aa">Ссылка действует 15 минут, один раз.</p>')
    await send_email(to=to, subject=f"Вход по ссылке — {os.environ['EMAIL_FROM_NAME']}", html=html)
