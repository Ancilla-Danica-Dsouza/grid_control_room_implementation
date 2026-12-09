"""
channels.py - email, phone and messaging channels.

Everything works with NO account and NO API key:
  email     saved as a real .eml file in outbox/emails/ and shown in the in-app inbox
  sms       shown on a mock phone screen, plus a one-tap sms: link for a real phone
  whatsapp  wa.me click-to-chat link with the text already filled in (no API)
  qr code   scan with a phone to open the live tracking page (same Wi-Fi)

If you want REAL delivery, fill settings.json (see settings.example.json):
  smtp      any mail server, e.g. Gmail with an app password
  telegram  a free bot from @BotFather
  twilio    a trial account for real SMS
Real delivery is only attempted for the contacts you put in settings.json.
"""
from __future__ import annotations

import base64
import json
import re
import smtplib
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
from copy import deepcopy
from email.message import EmailMessage
from pathlib import Path

DEFAULTS = {
    "tracking_port": 8501,
    "public_base_url": "",
    "demo_client_meter": 1021,
    "gov_contact": {"email": "", "phone": "", "telegram_chat_id": ""},
    "client_contact": {"email": "", "phone": "", "telegram_chat_id": ""},
    "crew_contact": {"phone": ""},
    "smtp": {"enabled": False, "host": "smtp.gmail.com", "port": 465, "user": "",
             "app_password": "", "from_name": "Grid Control (demo)"},
    "telegram": {"enabled": False, "bot_token": ""},
    "twilio": {"enabled": False, "account_sid": "", "auth_token": "", "from_number": ""},
}


def _merge(base, extra):
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


def load_settings(base_dir):
    s = deepcopy(DEFAULTS)
    p = Path(base_dir) / "settings.json"
    if p.exists():
        try:
            _merge(s, json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            pass
    return s


def local_ip():
    """The laptop's address on the Wi-Fi (no packet is actually sent)."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("10.255.255.255", 1))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except Exception:
        return "127.0.0.1"


def base_url(settings):
    if settings.get("public_base_url"):
        return settings["public_base_url"].rstrip("/")
    return f"http://{local_ip()}:{settings.get('tracking_port', 8501)}"


def _digits(phone):
    return re.sub(r"\D", "", phone or "")


def whatsapp_link(phone, text):
    return f"https://wa.me/{_digits(phone)}?text={urllib.parse.quote(text)}"


def sms_link(phone, text):
    return f"sms:+{_digits(phone)}?body={urllib.parse.quote(text)}"


def mailto_link(addr, subject, body):
    return (f"mailto:{addr}?subject={urllib.parse.quote(subject)}"
            f"&body={urllib.parse.quote(body)}")


def qr_svg(text):
    """Inline SVG QR code, or None if the optional 'segno' package is missing."""
    try:
        import segno
        return segno.make(text, error="m").svg_inline(scale=5, border=2, dark="#111827")
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Delivery
# ---------------------------------------------------------------------------
def _safe(name):
    return re.sub(r"[^A-Za-z0-9_.-]", "_", name)[:60]


def _save_eml(n, base_dir, sender):
    folder = Path(base_dir) / "outbox" / "emails"
    folder.mkdir(parents=True, exist_ok=True)
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = n["to_addr"]
    msg["Subject"] = n["subject"]
    msg.set_content(n["body"])
    path = folder / f"{n['id']:04d}_{_safe(n['to_addr'])}.eml"
    path.write_bytes(bytes(msg))
    return path


def _smtp_send(n, st):
    cfg = st["smtp"]
    msg = EmailMessage()
    msg["From"] = f"{cfg['from_name']} <{cfg['user']}>"
    msg["To"] = n["to_addr"]
    msg["Subject"] = n["subject"]
    msg.set_content(n["body"])
    if int(cfg["port"]) == 465:
        with smtplib.SMTP_SSL(cfg["host"], 465, timeout=10, context=ssl.create_default_context()) as s:
            s.login(cfg["user"], cfg["app_password"])
            s.send_message(msg)
    else:
        with smtplib.SMTP(cfg["host"], int(cfg["port"]), timeout=10) as s:
            s.starttls(context=ssl.create_default_context())
            s.login(cfg["user"], cfg["app_password"])
            s.send_message(msg)


def _post(url, data, headers=None):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), headers=headers or {})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.status


def deliver(n, st, base_dir):
    """Deliver one notification. Returns (status, detail). Never raises."""
    ch, real = n["channel"], n.get("real", False)
    try:
        if ch == "email":
            path = _save_eml(n, base_dir, "Grid Control (demo) <control@grid-demo.example>")
            cfg = st["smtp"]
            if real and cfg["enabled"] and cfg["user"] and cfg["app_password"]:
                _smtp_send(n, st)
                return "SENT (real email)", f"saved {path.name} and sent through {cfg['host']}"
            return "DELIVERED (demo inbox)", f"saved as outbox/emails/{path.name}"
        if ch == "sms":
            tw = st["twilio"]
            if real and tw["enabled"] and tw["account_sid"] and tw["auth_token"]:
                auth = base64.b64encode(f"{tw['account_sid']}:{tw['auth_token']}".encode()).decode()
                _post(f"https://api.twilio.com/2010-04-01/Accounts/{tw['account_sid']}/Messages.json",
                      {"To": n["to_addr"], "From": tw["from_number"], "Body": n["body"]},
                      {"Authorization": f"Basic {auth}"})
                return "SENT (real SMS)", "sent through Twilio"
            return "DELIVERED (mock phone)", "shown on the mock phone"
        if ch == "telegram":
            tg = st["telegram"]
            if real and tg["enabled"] and tg["bot_token"] and n.get("chat_id"):
                _post(f"https://api.telegram.org/bot{tg['bot_token']}/sendMessage",
                      {"chat_id": n["chat_id"], "text": n["body"]})
                return "SENT (real Telegram)", "sent through the Telegram bot"
            return "DELIVERED (mock phone)", "shown on the mock phone"
        if ch == "whatsapp":
            return "LINK READY", "click-to-chat link, no API needed"
        return "SKIPPED", f"unknown channel {ch}"
    except (urllib.error.URLError, smtplib.SMTPException, OSError, ValueError) as e:
        return "FAILED", f"{type(e).__name__}: {e}"
