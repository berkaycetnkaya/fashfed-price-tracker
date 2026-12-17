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


def send_email(subject: str, text_body: str, html_body: str | None = None) -> tuple[bool, str]:
    host = os.getenv("SMTP_HOST", "").strip() or "smtp.gmail.com"
    port = int(os.getenv("SMTP_PORT", "").strip() or "587")
    user = os.getenv("SMTP_USER", "").strip()
    password = os.getenv("SMTP_PASSWORD", "").replace(" ", "").strip()
    raw_to = os.getenv("EMAIL_TO", "").strip() or user
    recipients = [addr.strip() for addr in re.split(r"[,;\n]+", raw_to) if addr.strip()]

    if not user or not password or not recipients:
        return False, "E-posta bilgileri (SMTP_USER / SMTP_PASSWORD / EMAIL_TO) tanımlı değil."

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
        return True, f"E-posta bildirimi gönderildi ({len(recipients)} alıcı)."
    except Exception as exc:
        hint = ""
        if any(dom in user.lower() for dom in ("@hotmail.", "@outlook.", "@live.")):
            hint = " (Not: Microsoft kişisel Hotmail/Outlook hesaplarında Basic SMTP'yi kapattı; SMTP_USER için Gmail + Uygulama Şifresi kullanıp EMAIL_TO olarak Hotmail adresinizi yazın.)"
        return False, f"E-posta hatası: {exc}{hint}"


def notify_all(subject: str, telegram_html: str, email_text: str, email_html: str | None = None) -> dict[str, tuple[bool, str]]:
    results = {
        "telegram": send_telegram(telegram_html),
        "email": send_email(subject, email_text, email_html),
    }
    return results
