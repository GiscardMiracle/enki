"""Outgoing mail over SMTP. Sending runs in a thread so requests never wait for the mail server."""
import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage
from html import escape

from . import config

log = logging.getLogger("enki.mail")


def enabled() -> bool:
    return bool(config.SMTP_HOST)


def _send_now(to: str, subject: str, text: str, html: str) -> None:
    msg = EmailMessage()
    msg["From"] = config.SMTP_FROM
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    ctx = ssl.create_default_context()
    if config.SMTP_TLS == "ssl":
        server = smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, context=ctx, timeout=30)
    else:
        server = smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=30)
    with server:
        if config.SMTP_TLS == "starttls":
            server.starttls(context=ctx)
        if config.SMTP_USER:
            server.login(config.SMTP_USER, config.SMTP_PASSWORD)
        server.send_message(msg)


def compose(paragraphs: list[str], action: tuple[str, str] | None = None) -> tuple[str, str]:
    """Plain text and branded HTML bodies. `action` = (button label, url)."""
    text = "\n\n".join(paragraphs)
    if action:
        text += f"\n\n{action[0]}: {action[1]}"
    text += "\n\n— ENKI · Where Knowledge Becomes Skill."
    body = "".join(f'<p style="margin:0 0 16px">{escape(p)}</p>' for p in paragraphs)
    if action:
        body += (
            f'<p style="margin:28px 0"><a href="{escape(action[1])}" style="background:#c9a24a;color:#0b0d14;'
            f'padding:12px 22px;border-radius:8px;text-decoration:none;font-weight:600">{escape(action[0])}</a></p>'
        )
    html = (
        '<div style="background:#0b0d14;padding:40px 16px;font-family:Georgia,serif">'
        '<div style="max-width:520px;margin:0 auto;background:#12162a;border:1px solid #2a3150;border-radius:14px;'
        'padding:32px;color:#e9e4d6;font-family:-apple-system,Segoe UI,Roboto,sans-serif;font-size:15px;line-height:1.6">'
        '<div style="font-family:Georgia,serif;letter-spacing:.35em;color:#c9a24a;font-size:20px;margin-bottom:24px">ENKI</div>'
        f"{body}"
        '<div style="margin-top:32px;color:#8a8fa8;font-size:12px">Where Knowledge Becomes Skill.</div>'
        "</div></div>"
    )
    return text, html


def deliver(to: str, subject: str, paragraphs: list[str], action: tuple[str, str] | None = None) -> None:
    """Sends now (blocking); raises on failure."""
    text, html = compose(paragraphs, action)
    _send_now(to, subject, text, html)


async def send(to: str, subject: str, paragraphs: list[str], action: tuple[str, str] | None = None) -> bool:
    """Sends a short branded email. Returns False if mail is off or failed."""
    if not enabled():
        return False
    try:
        await asyncio.to_thread(deliver, to, subject, paragraphs, action)
        return True
    except Exception:
        log.exception("could not send mail to %s", to)
        return False
