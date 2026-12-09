"""view_client.py - client portal: supply status, officer message, live vehicle, phone and email."""
from __future__ import annotations

import streamlit as st

import channels
from grid_fault import binary_search, linear_search
from ui import phone_html, phone_messages, qr_block, show_maps, status_chip, steps_bar


def render(hub):
    st.title("Client portal: my power supply")
    ids = [r[0] for r in hub.app.records_sorted]

    if "client_meter" not in st.session_state:
        st.session_state.client_meter = ids[0]
    elif st.session_state.client_meter not in ids:
        st.session_state.client_meter = ids[0]

    a, b = st.columns([1, 1])
    with a:
        meter = st.selectbox("My meter ID", ids, key="client_meter")
    with b:
        q = st.text_input("Not sure of your meter? Type the first letters of your area (Trie search)",
                          placeholder="e.g. nor, sou, hos")
        if q.strip():
            nodes, steps = hub.area_trie.search_prefix(q.strip())
            if nodes:
                mets = [str(r[0]) for r in hub.app.records_sorted if r[1] in nodes]
                st.caption(f"Areas: {', '.join(sorted(nodes))}. Meters there: {', '.join(mets)}. "
                           f"(Trie walked {steps} characters.)")
            else:
                st.caption("No area starts with that.")

    info = hub.client_status(meter)
    if info is None:
        st.error("Meter not found.")
        return
    node, alert, outage = info["node"], info["alert"], info["outage"]
    c = info["contact"]

    _, s1 = linear_search(hub.app.records_unsorted, meter)
    _, s2 = binary_search(hub.app.records_sorted, meter)
    st.caption(f"{c['name']} in {node.name}. Meter found in {info['bst_steps']} BST steps "
               f"(linear search would need {s1}, binary search {s2}).")

    if info["live"] and (alert is None or alert["status"] == "RESOLVED"):
        st.success(f"Your supply is ON. Area: {node.name}.")
    elif info["live"]:
        st.warning(f"Your supply is ON (restored by rerouting) but the fault on {alert['where']} is still "
                   f"being repaired, so the network is running on backup.")
    else:
        st.error(f"Power outage in {node.name}.")

    if alert is None:
        st.info("No faults reported for your area. If one happens, this page and your phone will update by themselves.")
        _messages(hub, meter, c)
        return

    st.markdown(status_chip(alert["status"]), unsafe_allow_html=True)
    st.markdown(steps_bar(alert["status"]), unsafe_allow_html=True)

    if outage:
        if outage["how"].startswith("rerouted"):
            st.write(f"Restoration: rerouted through a backup line in about {outage['minutes']} minutes.")
        elif alert["dispatch"]:
            r = hub.reliability()
            row = next((x for x in r["rows"] if x["outage"] == outage["id"]), None)
            if row and row["eta_min"] is not None:
                st.write(f"Estimated restoration (approval + crew travel + repair): about {row['eta_min']:.0f} minutes.")
        else:
            st.write("Restoration needs a crew repair. The estimate appears once dispatch is approved.")

    ap = alert["approval"]
    if ap:
        with st.container(border=True):
            st.markdown("Message from the authorised officer")
            st.write(ap["message"])
            st.caption(f"{ap['name']}, {ap['title']} (ID {ap['officer']}) at {ap['ts']}")
    else:
        st.info("The fault has been reported to government control. Waiting for an authorised officer to approve the crew dispatch.")

    show_maps(hub, alert, key=f"client_{meter}")
    _messages(hub, meter, c)

    if alert["dispatch"]:
        with st.expander("Open this tracking page on your phone"):
            qr_block(hub._tracking_url(meter), "Scan on the same Wi-Fi as this computer")


def _messages(hub, meter, c):
    st.subheader("My phone and email")
    notes = hub.notifications(role="client", meter=meter)
    p, e = st.columns([1, 2])
    with p:
        st.markdown(phone_html(c["phone"], phone_messages(notes), "SMS and Telegram messages appear here"),
                    unsafe_allow_html=True)
        wa = [n for n in notes if n["channel"] == "whatsapp"]
        if wa:
            st.link_button("Open WhatsApp with the message ready", channels.whatsapp_link(c["phone"], wa[-1]["body"]))
    with e:
        emails = [n for n in notes if n["channel"] == "email"]
        st.caption(f"Inbox of {c['email']}")
        if not emails:
            st.caption("No email yet.")
        for n in reversed(emails):
            with st.expander(f"{n['time']}  {n['subject']}"):
                st.caption(f"{n['status']}: {n['detail']}")
                st.text(n["body"])
