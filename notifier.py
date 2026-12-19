from __future__ import annotations

import os
import re
import smtplib
from email.message import EmailMessage

import httpx


def format_tl(amount: float | None) -> str:
    if amount is None:
        return "-"
    formatted = f"{amount:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if formatted.endswith(",00"):
        formatted = formatted[:-3]
    return f"{formatted} TL"


def parse_recipients(raw: str | None) -> list[str]:
    if not raw:
        return []
    seen: set[str] = set()
    result: list[str] = []
    for addr in re.split(r"[,;\n]+", raw.strip()):
        cleaned = addr.strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            result.append(cleaned)
    return result


def get_email_recipients(include_alert_only: bool = False) -> list[str]:
    """Resolve recipient emails from GitHub Secrets / env vars.

    - EMAIL_TO_ALWAYS (falls back to legacy EMAIL_TO): receives ALL emails (30-min, daily, price-drop).
    - EMAIL_TO_ALERT_ONLY: receives emails ONLY when price drops (or during --test-notify).
    """
    always_raw = os.getenv("EMAIL_TO_ALWAYS", "").strip() or os.getenv("EMAIL_TO", "").strip()
    recipients = parse_recipients(always_raw)

    if include_alert_only:
        alert_raw = os.getenv("EMAIL_TO_ALERT_ONLY", "").strip()
        seen = {r.lower() for r in recipients}
        for addr in parse_recipients(alert_raw):
            if addr.lower() not in seen:
                seen.add(addr.lower())
                recipients.append(addr)

    if not recipients and not os.getenv("EMAIL_TO_ALERT_ONLY", "").strip():
        # Final fallback to SMTP_USER only if neither EMAIL_TO_ALWAYS/EMAIL_TO nor EMAIL_TO_ALERT_ONLY is set
        user = os.getenv("SMTP_USER", "").strip()
        if user:
            recipients = [user]

    return recipients


def send_telegram(message: str, timeout: float = 15.0) -> tuple[bool, str]:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return False, "Telegram bilgileri (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID) tanımlı değil."

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": message,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }
    try:
        resp = httpx.post(url, json=payload, timeout=timeout)
        resp.raise_for_status()
        return True, "Telegram bildirimi gönderildi."
    except Exception as exc:
        return False, f"Telegram hatası: {exc}"


def send_email(
    subject: str,
    text_body: str,
    html_body: str | None = None,
    include_alert_only: bool = False,
) -> tuple[bool, str]:
    host = os.getenv("SMTP_HOST", "").strip() or "smtp.gmail.com"
    port = int(os.getenv("SMTP_PORT", "").strip() or "587")
    user = os.getenv("SMTP_USER", "").strip()
    password = os.getenv("SMTP_PASSWORD", "").replace(" ", "").strip()
    recipients = get_email_recipients(include_alert_only=include_alert_only)

    if not user or not password:
        return False, "E-posta bilgileri (SMTP_USER / SMTP_PASSWORD) tanımlı değil."
    if not recipients:
        return False, "Bu bildirim türü için tanımlı alıcı e-posta yok."

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = ", ".join(recipients)
    msg.set_content(text_body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")

    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=20) as server:
                server.login(user, password)
                server.send_message(msg, to_addrs=recipients)
        else:
            with smtplib.SMTP(host, port, timeout=20) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(user, password)
                server.send_message(msg, to_addrs=recipients)
        return True, f"E-posta bildirimi gönderildi ({len(recipients)} alıcı: {', '.join(recipients)})."
    except Exception as exc:
        hint = ""
        if any(dom in user.lower() for dom in ("@hotmail.", "@outlook.", "@live.")):
            hint = " (Not: Microsoft kişisel Hotmail/Outlook hesaplarında Basic SMTP'yi kapattı; SMTP_USER için Gmail + Uygulama Şifresi kullanıp EMAIL_TO_ALWAYS / EMAIL_TO_ALERT_ONLY olarak Hotmail adresinizi yazın.)"
        return False, f"E-posta hatası: {exc}{hint}"


def notify_all(
    subject: str,
    telegram_html: str,
    email_text: str,
    email_html: str | None = None,
    include_alert_only: bool = False,
) -> dict[str, tuple[bool, str]]:
    results = {
        "telegram": send_telegram(telegram_html),
        "email": send_email(subject, email_text, email_html, include_alert_only=include_alert_only),
    }
    return results
