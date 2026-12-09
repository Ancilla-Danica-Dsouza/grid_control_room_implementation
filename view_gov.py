"""view_gov.py - government portal: login, triage queue, approve and dispatch."""
from __future__ import annotations

import streamlit as st

import channels
from compat import S
from ui import (phone_html, phone_messages, qr_block, show_maps, status_chip, steps_bar)

DEFAULT_MESSAGE = ("Our repair crew has been dispatched to the fault. Please stay away from fallen or damaged "
                   "lines. Hospitals and other priority areas are being restored first.")


def login_form(hub):
    st.title("Government control portal")
    st.caption("Authorised officers only. PINs are stored as salted SHA-256 hashes in a hash table.")
    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        with st.form("gov_login"):
            uid = st.text_input("Officer ID")
            pin = st.text_input("PIN", type="password")
            go = st.form_submit_button("Sign in", type="primary", **S)
        if go:
            user, msg = hub.login(uid, pin)
            if user:
                st.session_state.gov_user = user["id"]
                st.rerun()
            else:
                st.error(msg)
        with st.expander("Demo accounts"):
            st.write("GOV001 / PIN 4321: Senior Grid Duty Officer, can approve dispatch.")
            st.write("GOV002 / PIN 1111: Observer, can view but cannot dispatch.")


def render(hub):
    uid = st.session_state.get("gov_user")
    user = hub.users.get(uid) if uid else None
    if not user:
        login_form(hub)
        return

    top_l, top_r = st.columns([5, 1])
    top_l.title("Government control portal")
    top_l.caption(f"Signed in: {user['name']}, {user['title']} (ID {user['id']}, role: {user['role']})")
    if top_r.button("Sign out", **S):
        hub.logout(user["id"])
        st.session_state.pop("gov_user", None)
        st.rerun()

    alerts = hub.alert_list()
    triage = hub.triage_list()
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Waiting for approval", len(triage))
    m2.metric("Crews on the road", sum(1 for a in alerts if a["status"] == "EN_ROUTE"))
    m3.metric("Customers affected (open)",
              sum(a["customers"] for a in alerts if a["status"] != "RESOLVED"))
    m4.metric("Resolved", sum(1 for a in alerts if a["status"] == "RESOLVED"))

    if st.session_state.get("flash_gov"):
        kind, text = st.session_state.pop("flash_gov")
        (st.success if kind == "ok" else st.error)(text)

    if not alerts:
        st.info("No faults yet. Open the Control room in another tab and inject one. "
                "The alert will appear here by itself.")
        _inbox(hub, user)
        return

    left, right = st.columns([2, 3])
    sel = st.session_state.get("gov_sel")
    if sel not in hub.alert_ids:
        sel = (triage[0] if triage else alerts[0])["id"]

    with left:
        st.subheader("Triage queue (priority heap)")
        if triage:
            if st.button("Take highest-priority alert", type="primary", **S):
                sel = hub.peek_top()["id"]
                st.session_state.gov_sel = sel
                st.rerun()
            for rank, a in enumerate(triage, 1):
                tag = "HOSPITAL | " if a["priority"] else ""
                if st.button(f"{rank}. {a['id']} | {tag}{a['where']} | {a['customers']} customers",
                             key=f"pick_{a['id']}", **S,
                             type="primary" if a["id"] == sel else "secondary"):
                    st.session_state.gov_sel = a["id"]
                    st.rerun()
        else:
            st.success("Queue is empty.")
        rest = [a for a in alerts if a["status"] != "NEW"]
        if rest:
            st.subheader("In progress and history")
            for a in rest:
                if st.button(f"{a['id']} | {a['where']} | {a['status'].replace('_', ' ')}",
                             key=f"pick_{a['id']}", **S,
                             type="primary" if a["id"] == sel else "secondary"):
                    st.session_state.gov_sel = a["id"]
                    st.rerun()

    with right:
        _detail(hub, user, hub.get_alert(sel))

    _inbox(hub, user)
    with st.expander("Audit trail (hash-chained linked list)"):
        st.dataframe([{"#": e["index"], "Time": e["time"], "Actor": e["actor"], "Action": e["action"],
                       "Detail": e["detail"], "Hash": e["hash"][:12]} for e in reversed(hub.audit.entries()[-12:])],
                     **S, hide_index=True)


def _detail(hub, user, a):
    hosp = "  |  HOSPITAL PRIORITY" if a["priority"] else ""
    st.subheader(f"{a['id']}: fault on {a['where']}{hosp}")
    st.markdown(status_chip(a["status"]), unsafe_allow_html=True)
    st.markdown(steps_bar(a["status"]), unsafe_allow_html=True)

    plan = hub.plan(a) if a["status"] == "NEW" else None
    d = a["dispatch"]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Customers without power", a["customers"])
    c2.metric("Areas", ", ".join(a["nodes"]) or "none")
    c3.metric("Crew", a["crew"].replace("Crew ", ""))
    km = d["km"] if d else plan["km"]
    mins = d["drive_min"] if d else plan["drive_min"]
    c4.metric("Route / ETA", f"{km:.1f} km / {mins:.0f} min")
    st.write(f"Automatic grid response: {hub.auto_action(a)}")
    with st.expander("Engine log (DFS + BFS output)"):
        st.code(a["log"], language=None)

    show_maps(hub, a, key=f"gov_{a['id']}")

    if plan:
        st.caption(f"Dijkstra route {' > '.join(plan['path'])} ({plan['km']:.1f} km, {plan['relax']} edge checks). "
                   f"Fewest-hops BFS route would be {' > '.join(plan['hop_path'])} "
                   f"({plan['hop_km']:.1f} km).")

    if a["status"] == "NEW":
        if user["role"] != "approver":
            st.warning("Your account can view alerts but is not authorised to dispatch crews.")
            return
        msg = st.text_area("Message to affected clients (sent in your name)", DEFAULT_MESSAGE,
                           key=f"msg_{a['id']}", height=100)
        st.write("Send through")
        k1, k2, k3, k4 = st.columns(4)
        ch = []
        if k1.checkbox("Email", True, key=f"ch_e_{a['id']}"):
            ch.append("email")
        if k2.checkbox("SMS", True, key=f"ch_s_{a['id']}"):
            ch.append("sms")
        if k3.checkbox("WhatsApp link", True, key=f"ch_w_{a['id']}"):
            ch.append("whatsapp")
        if k4.checkbox("Telegram", True, key=f"ch_t_{a['id']}"):
            ch.append("telegram")
        if st.button("Approve and dispatch crew", type="primary", **S,
                     key=f"approve_{a['id']}"):
            ok, text = hub.approve(a["id"], user["id"], msg, ch)
            st.session_state.flash_gov = ("ok" if ok else "err", text)
            st.rerun()
    else:
        ap = a["approval"]
        st.info(f"Approved by {ap['name']} ({ap['officer']}) at {ap['ts']}. Message sent to clients: {ap['message']}")
        if a["status"] == "ARRIVED":
            if user["role"] == "approver":
                if st.button("Confirm repair complete", type="primary", **S,
                             key=f"resolve_{a['id']}"):
                    ok, text = hub.resolve(a["id"], user["id"])
                    st.session_state.flash_gov = ("ok" if ok else "err", text)
                    st.rerun()
        elif a["status"] == "EN_ROUTE":
            st.caption("The confirm button appears when the crew arrives.")

        meters = sorted({n["meter"] for n in hub.notifications(role="client") if n["alert"] == a["id"] and n["meter"]})
        if meters:
            m = meters[0]
            with st.expander("Share the live tracking link (QR, WhatsApp, SMS, email)"):
                url = hub._tracking_url(m)
                text = f"Track the repair crew live: {url}"
                contact = hub.contacts.get(m)
                q1, q2 = st.columns([1, 2])
                with q1:
                    qr_block(url, "Scan with a phone on the same Wi-Fi")
                with q2:
                    st.link_button("Open WhatsApp with message ready", channels.whatsapp_link(contact["phone"], text))
                    st.link_button("Open SMS app with message ready", channels.sms_link(contact["phone"], text))
                    st.link_button("Open email app with message ready",
                                   channels.mailto_link(contact["email"], f"Outage update {a['id']}", text))


def _inbox(hub, user):
    st.subheader("My notifications")
    notes = hub.notifications(role="gov", user_id=user["id"])
    c1, c2 = st.columns([1, 2])
    with c1:
        st.markdown(phone_html(f"{user['phone']}", phone_messages(notes),
                               "Alerts arrive here as SMS"), unsafe_allow_html=True)
    with c2:
        emails = [n for n in notes if n["channel"] == "email"]
        if not emails:
            st.caption("Email inbox is empty.")
        for n in reversed(emails[-5:]):
            with st.expander(f"{n['time']}  {n['subject']}"):
                st.caption(f"To: {n['to_addr']}  |  {n['status']}: {n['detail']}")
                st.text(n["body"])
