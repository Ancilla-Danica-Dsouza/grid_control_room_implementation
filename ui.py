"""ui.py - small display helpers shared by the pages."""
from __future__ import annotations

import html
import time

import streamlit as st

from compat import html_frame

import maps


def show_maps(hub, alert=None, height=470, key=""):
    p = maps.payload(hub, alert)
    t1, t2 = st.tabs(["Live street map (OpenStreetMap)", "Schematic map (works offline)"])
    with t1:
        html_frame(maps.leaflet_html(p, height), height + 6)
    with t2:
        svg = maps.schematic_svg(p, 860, height)
        html_frame('<!DOCTYPE html><html><body style="margin:0">' + svg + "</body></html>", height + 6)


def phone_html(title, messages, empty="No messages yet."):
    """A mock phone screen. messages = list of (time, sender, text, kind)."""
    bubbles = []
    for t, who, text, kind in messages[-6:]:
        bg = {"sms": "#dcfce7", "telegram": "#dbeafe", "whatsapp": "#bbf7d0"}.get(kind, "#e5e7eb")
        bubbles.append(
            f'<div style="background:{bg};border-radius:12px;padding:8px 10px;margin:6px 0;font-size:12.5px;'
            f'color:#111827;line-height:1.35"><div style="font-size:10.5px;color:#6b7280;margin-bottom:2px">'
            f'{html.escape(who)} &middot; {html.escape(t)}</div>{html.escape(text)}</div>')
    body = "".join(bubbles) or f'<div style="color:#9ca3af;font-size:12px;margin-top:20px;text-align:center">{empty}</div>'
    return (f'<div style="width:290px;margin:auto;border:10px solid #111827;border-radius:34px;background:#f9fafb;'
            f'padding:10px 10px 14px 10px;min-height:340px">'
            f'<div style="text-align:center;font-size:11px;color:#6b7280;border-bottom:1px solid #e5e7eb;'
            f'padding-bottom:6px;margin-bottom:4px">{html.escape(title)}</div>{body}</div>')


def phone_messages(notes):
    out = []
    for n in notes:
        if n["channel"] in ("sms", "telegram", "whatsapp"):
            out.append((n["time"], "Grid Control" if n["channel"] != "whatsapp" else "WhatsApp link",
                        n["body"], n["channel"]))
    return out


def chip(text, color="#2563eb"):
    return (f'<span style="background:{color};color:white;border-radius:999px;padding:2px 10px;'
            f'font-size:12px;font-weight:600">{html.escape(text)}</span>')


STATUS_COLORS = {"NEW": "#dc2626", "EN_ROUTE": "#d97706", "ARRIVED": "#2563eb", "RESOLVED": "#16a34a"}
STATUS_TEXT = {"NEW": "Awaiting approval", "EN_ROUTE": "Crew en route", "ARRIVED": "Crew on site",
               "RESOLVED": "Resolved"}


def status_chip(status):
    return chip(STATUS_TEXT[status], STATUS_COLORS[status])


def steps_bar(status):
    order = ["NEW", "EN_ROUTE", "ARRIVED", "RESOLVED"]
    labels = ["Fault detected", "Officer approved, crew en route", "Crew on site", "Repaired"]
    idx = order.index(status)
    cells = []
    for i, lab in enumerate(labels):
        done = i <= idx
        cells.append(
            f'<div style="flex:1;text-align:center;font-size:12px"><div style="height:8px;border-radius:4px;'
            f'background:{"#16a34a" if done else "#e5e7eb"};margin-bottom:4px"></div>'
            f'<span style="color:{"#111827" if done else "#9ca3af"}">{lab}</span></div>')
    return f'<div style="display:flex;gap:6px;margin:6px 0 10px 0">{"".join(cells)}</div>'


def qr_block(url, caption):
    import channels
    svg = channels.qr_svg(url)
    if svg:
        st.markdown(f'<div style="width:150px">{svg}</div>', unsafe_allow_html=True)
    else:
        st.info("Install the optional package 'segno' (pip install segno) to show a QR code.")
    st.caption(caption)
    st.code(url, language=None)
