"""view_control.py - control room: the grid simulator that raises faults."""
from __future__ import annotations

import streamlit as st

from compat import S

from grid_fault import REPAIR_MIN
from ui import show_maps


def grid_dot(g):
    live = g.dfs_live()
    lines = ["graph G {", "rankdir=LR;",
             'node [shape=box, style="rounded,filled", fontname="Helvetica"];']
    for n in g.nodes.values():
        color = "#ef4444" if n.faulty else ("#86efac" if n.id in live else "#fdba74")
        extra = " (P)" if n.priority else ""
        lines.append(f'"{n.id}" [label="{n.id}\\n{n.name}{extra}\\n{n.customers} customers", fillcolor="{color}"];')
    for e in g.edges:
        if e.faulty:
            attr = 'color="#dc2626", penwidth=3, style=bold'
        elif e.tie and not e.closed:
            attr = 'color="#9ca3af", style=dashed'
        elif e.tie and e.closed:
            attr = 'color="#2563eb", penwidth=3'
        elif not e.closed:
            attr = 'color="#9ca3af", style=dotted'
        else:
            attr = 'color="#374151"'
        lines.append(f'"{e.a}" -- "{e.b}" [{attr}];')
    lines.append("}")
    return "\n".join(lines)


def render(hub):
    app, g = hub.app, hub.app.grid
    st.title("Control room: grid simulator")
    st.caption("This page plays the grid. A fault created here is analysed by the CA4 engine "
               "(DFS, BFS, linked lists) and an alert is sent to the government portal.")

    if st.session_state.get("flash"):
        st.warning(st.session_state.pop("flash"))

    live = g.dfs_live()
    total = g.total_customers()
    without = sum(n.customers for n in g.nodes.values() if n.id not in live)
    open_alerts = sum(1 for a in hub.alert_list() if a["status"] in ("NEW", "EN_ROUTE", "ARRIVED"))
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total customers", total)
    c2.metric("Customers without power", without)
    c3.metric("Open alerts", open_alerts)
    c4.metric("Outages logged", app.outages.size)

    with st.container(border=True):
        a, b, c = st.columns([2, 2, 3])
        mode = a.radio("Fault type", ["Line", "Node (substation / transformer)"], horizontal=False)
        if mode == "Line":
            label = b.selectbox("Choose line", [e.label() for e in g.edges],
                                format_func=lambda x: f"{x} ({'tie' if next(e for e in g.edges if e.label() == x).tie else 'feeder'})")
        else:
            ids = [n.id for n in g.nodes.values() if not n.source]
            nid = b.selectbox("Choose node", ids, format_func=lambda x: f"{x} - {g.nodes[x].name}")
        with c:
            r1, r2 = st.columns(2)
            if r1.button("Inject fault", type="primary", **S):
                alert, msg = hub.inject_line(label) if mode == "Line" else hub.inject_node(nid)
                if alert is None:
                    st.session_state.flash = msg
                else:
                    st.session_state.last_alert = alert["id"]
                st.rerun()
            if r2.button("Random fault", **S):
                alert, msg = hub.inject_random()
                if alert is None:
                    st.session_state.flash = msg
                else:
                    st.session_state.last_alert = alert["id"]
                st.rerun()
            r3, r4 = st.columns(2)
            if r3.button("Fast-forward crews", **S,
                         help="Demo helper: every vehicle on the road arrives now."):
                hub.fast_forward()
                st.rerun()
            if r4.button("Full restart", **S,
                         help="Clears faults, alerts, outage history and the audit log."):
                hub.full_restart()
                st.session_state.pop("gov_user", None)
                st.rerun()
        hub.time_scale = st.slider("Demo speed (1 real second = N simulated seconds)", 5, 120,
                                   int(hub.time_scale), step=5,
                                   help="Applies to crews dispatched from now on.")

    tabs = st.tabs(["Grid and last fault", "Maps", "Reliability (ETA driven)", "Outage history",
                    "Switching undo/redo", "Notification outbox"])

    with tabs[0]:
        left, right = st.columns([3, 2])
        with left:
            st.subheader("Grid (graph, adjacency list)")
            st.graphviz_chart(grid_dot(g), **S)
        with right:
            st.subheader("Last fault analysis (DFS + BFS)")
            al = hub.alerts.get(st.session_state.get("last_alert", "")) or (hub.alert_list() or [None])[0]
            if al:
                st.code(al["log"], language=None)
                st.caption(f"Alert {al['id']} is now in the government triage queue (priority heap).")
            else:
                st.info("Inject a fault to start.")
        n_col, e_col = st.columns(2)
        with n_col:
            st.subheader("Nodes")
            st.dataframe([{"ID": n.id, "Name": n.name, "Customers": n.customers, "Priority": n.priority,
                           "Status": "FAULTY" if n.faulty else ("LIVE" if n.id in live else "OUTAGE")}
                          for n in g.nodes.values()], **S, hide_index=True)
        with e_col:
            st.subheader("Lines")
            st.dataframe([{"Line": e.label(), "Type": "tie" if e.tie else "feeder",
                           "Switch": "CLOSED" if e.closed else "OPEN",
                           "Spare capacity": str(e.capacity) if e.tie else "-",
                           "Fault": "FAULT" if e.faulty else ""} for e in g.edges],
                         **S, hide_index=True)

    with tabs[1]:
        al = hub.alerts.get(st.session_state.get("last_alert", "")) or (hub.alert_list() or [None])[0]
        show_maps(hub, al, key="control")

    with tabs[2]:
        st.subheader("Reliability with real crew travel time")
        st.caption("The original report assumes a fixed 120 minutes for a repair. Here, an outage that needs "
                   "repair is the officer's approval delay plus the Dijkstra drive time plus on-site work.")
        rel = hub.reliability()
        if not rel["rows"]:
            st.info("No outages recorded yet.")
        else:
            st.dataframe([{"Outage": r["outage"], "Where": r["where"], "Areas": r["areas"],
                           "Customers": r["customers"], "Restored by": r["how"],
                           "Fixed assumption (min)": r["fixed_min"],
                           "ETA driven (min)": "-" if r["eta_min"] is None else round(r["eta_min"], 1),
                           "Breakdown": r["breakdown"]} for r in rel["rows"]],
                         **S, hide_index=True)
            if "saidi_eta" in rel:
                st.dataframe([
                    {"Scenario": "Repair only (no rerouting)", "SAIFI": round(rel["saifi"], 3),
                     "SAIDI (min)": round(rel["saidi_repair_only"], 1), "CAIDI (min)": round(rel["caidi_repair_only"], 1)},
                    {"Scenario": "Rerouting, fixed 120 min repair (CA4 report)", "SAIFI": round(rel["saifi"], 3),
                     "SAIDI (min)": round(rel["saidi_fixed"], 1), "CAIDI (min)": round(rel["caidi_fixed"], 1)},
                    {"Scenario": "Rerouting + real crew ETA (new)", "SAIFI": round(rel["saifi"], 3),
                     "SAIDI (min)": round(rel["saidi_eta"], 1), "CAIDI (min)": round(rel["caidi_eta"], 1)},
                ], **S, hide_index=True)
                st.bar_chart({"SAIDI (min)": {"Repair only": rel["saidi_repair_only"],
                                              "Fixed 120": rel["saidi_fixed"],
                                              "Crew ETA": rel["saidi_eta"]}})
            else:
                st.info("Approve a dispatch on the government portal to see ETA-driven numbers.")

    with tabs[3]:
        st.subheader("Outage history (singly linked list)")
        if app.outages.size == 0:
            st.info("No outages yet.")
        else:
            st.dataframe([{"#": e["id"], "Time": e["time"], "Where": e["where"], "Areas": e["areas"],
                           "Customers": e["customers"], "Restored by": e["how"], "Minutes": e["minutes"],
                           "Crew": e["crew"]} for e in app.outages],
                         **S, hide_index=True)

    with tabs[4]:
        st.subheader("Switching history (doubly linked list)")
        cur, i, rows = app.switching.head, 1, []
        while cur:
            rows.append({"Step": i, "Action": cur.data["text"],
                         "Current": "<-- current" if cur is app.switching.current else ""})
            cur, i = cur.next, i + 1
        if rows:
            st.dataframe(rows, **S, hide_index=True)
        else:
            st.info("No switching actions yet.")
        u, r, _ = st.columns([1, 1, 4])
        if u.button("Undo"):
            act = app.switching.undo()
            if act:
                act["edge"].closed = act["before"]
                hub.audit.add("control-room", "UNDO", act["text"])
                hub.bump()
            st.rerun()
        if r.button("Redo"):
            act = app.switching.redo()
            if act:
                act["edge"].closed = act["after"]
                hub.audit.add("control-room", "REDO", act["text"])
                hub.bump()
            st.rerun()

    with tabs[5]:
        st.subheader("Notification outbox (FIFO queue)")
        notes = hub.notifications()
        st.caption(f"{hub.outbox.size} waiting in the queue, {len(hub.sent)} delivered. "
                   "Email is saved as .eml files in the outbox/emails folder.")
        if notes:
            st.dataframe([{"#": n["id"], "Time": n["time"], "Channel": n["channel"], "To": n["to_name"],
                           "Address": n["to_addr"], "For": n["kind"], "Alert": n["alert"],
                           "Status": n["status"], "Detail": n["detail"]} for n in reversed(notes)],
                         **S, hide_index=True)
        else:
            st.info("Nothing sent yet.")
        s = hub.settings
        st.markdown("Integration status")
        st.dataframe([
            {"Channel": "Email", "Mode": "Real SMTP" if s["smtp"]["enabled"] else "Demo inbox + .eml files"},
            {"Channel": "SMS", "Mode": "Real (Twilio)" if s["twilio"]["enabled"] else "Mock phone + sms: link"},
            {"Channel": "Telegram", "Mode": "Real bot" if s["telegram"]["enabled"] else "Mock phone"},
            {"Channel": "WhatsApp", "Mode": "Click-to-chat link (no API)"},
        ], **S, hide_index=True)
        st.caption("To switch a channel to real delivery, edit settings.json (see README).")
