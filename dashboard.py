"""
Power Grid Fault Locator - Streamlit dashboard (CA4 Data Structures)

Keep this file in the same folder as power_grid_fault_locator.py, then run:
    pip install streamlit
    streamlit run dashboard.py
"""

import io
import random
import time
from contextlib import redirect_stdout

import streamlit as st

from grid_fault import (
    App, REPAIR_MIN, bubble_sort, insertion_sort, linear_search, binary_search,
)

st.set_page_config(page_title="Power Grid Fault Locator", page_icon="⚡", layout="wide")

# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------
if "app" not in st.session_state:
    st.session_state.app = App()
    st.session_state.log = ""
    st.session_state.flash = ""

app = st.session_state.app
g = app.grid


def capture(fn, *args):
    """Run an App method that prints, and return what it printed."""
    buf = io.StringIO()
    with redirect_stdout(buf):
        fn(*args)
    return buf.getvalue()


def inject_line_fault(edge):
    if edge.faulty:
        st.session_state.flash = f"Line {edge.label()} is already faulty."
        return
    edge.faulty = True
    if edge.closed:
        app.set_switch(edge, False, "isolate fault")
    st.session_state.log = capture(app.process_fault, f"line {edge.label()}", [edge])


def inject_node_fault(node):
    if node.faulty:
        st.session_state.flash = f"Node {node.id} is already faulty."
        return
    node.faulty = True
    hit = []
    for e in g.adj[node.id]:
        if not e.faulty:
            e.faulty = True
            hit.append(e)
            if e.closed:
                app.set_switch(e, False, "isolate fault")
    st.session_state.log = capture(app.process_fault, f"node {node.id}", hit)


def grid_dot():
    live = g.dfs_live()
    lines = ["graph G {", "rankdir=LR;", 'node [shape=box, style="rounded,filled", fontname="Helvetica"];']
    for n in g.nodes.values():
        if n.faulty:
            color = "#ef4444"
        elif n.id in live:
            color = "#86efac"
        else:
            color = "#fdba74"
        extra = " (P)" if n.priority else ""
        label = f"{n.id}\\n{n.name}{extra}\\n{n.customers} customers"
        lines.append(f'"{n.id}" [label="{label}", fillcolor="{color}"];')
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


# ---------------------------------------------------------------------------
# Sidebar controls
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("Fault control")
    mode = st.radio("Fault type", ["Line", "Node (substation / transformer)"])
    if mode == "Line":
        idx = st.selectbox(
            "Choose line", range(len(g.edges)),
            format_func=lambda i: f"{g.edges[i].label()} ({'tie' if g.edges[i].tie else 'feeder'})",
        )
        if st.button("Inject fault", type="primary", use_container_width=True):
            inject_line_fault(g.edges[idx])
            st.rerun()
    else:
        ids = [n.id for n in g.nodes.values() if not n.source]
        nid = st.selectbox("Choose node", ids, format_func=lambda x: f"{x} - {g.nodes[x].name}")
        if st.button("Inject fault", type="primary", use_container_width=True):
            inject_node_fault(g.nodes[nid])
            st.rerun()

    st.divider()
    if st.button("Repair all and reset grid", use_container_width=True):
        app.repair_all()
        st.session_state.log = "All faults repaired, switches back to normal. Switching history cleared."
        st.rerun()
    if st.button("Full restart (clear outage history too)", use_container_width=True):
        st.session_state.app = App()
        st.session_state.log = ""
        st.rerun()

    st.divider()
    st.caption("Colours: green = live, orange = outage, red = faulty. "
               "Blue thick line = closed tie, grey dashed = open tie.")

# ---------------------------------------------------------------------------
# Header metrics
# ---------------------------------------------------------------------------
st.title("⚡ Power Grid Fault Locator")

if st.session_state.flash:
    st.warning(st.session_state.flash)
    st.session_state.flash = ""

live = g.dfs_live()
total = g.total_customers()
without = sum(n.customers for n in g.nodes.values() if n.id not in live)
faulty_count = sum(n.faulty for n in g.nodes.values()) + sum(e.faulty for e in g.edges)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Total customers", total)
c2.metric("Customers without power", without)
c3.metric("Faulty components", faulty_count)
c4.metric("Outages logged", app.outages.size)

tabs = st.tabs([
    "Grid", "Outage history", "Switching undo/redo", "Customer lookup",
    "Sorting", "Reliability", "Crew rotation", "About",
])

# ---------------------------------------------------------------------------
# Grid tab
# ---------------------------------------------------------------------------
with tabs[0]:
    left, right = st.columns([3, 2])
    with left:
        st.subheader("Grid map (graph, adjacency list)")
        st.graphviz_chart(grid_dot(), use_container_width=True)
    with right:
        st.subheader("Last fault analysis (DFS + BFS)")
        if st.session_state.log:
            st.code(st.session_state.log, language=None)
        else:
            st.info("Inject a fault from the sidebar.")

    n_col, e_col = st.columns(2)
    with n_col:
        st.subheader("Nodes")
        rows = []
        for n in g.nodes.values():
            status = "FAULTY" if n.faulty else ("LIVE" if n.id in live else "OUTAGE")
            rows.append({"ID": n.id, "Name": n.name, "Customers": n.customers,
                         "Priority": n.priority, "Status": status})
        st.dataframe(rows, use_container_width=True, hide_index=True)
    with e_col:
        st.subheader("Lines")
        rows = []
        for e in g.edges:
            rows.append({"Line": e.label(), "Type": "tie" if e.tie else "feeder",
                         "Switch": "CLOSED" if e.closed else "OPEN",
                         "Spare capacity": e.capacity if e.tie else "-",
                         "Fault": "FAULT" if e.faulty else ""})
        st.dataframe(rows, use_container_width=True, hide_index=True)

# ---------------------------------------------------------------------------
# Outage history (singly linked list)
# ---------------------------------------------------------------------------
with tabs[1]:
    st.subheader("Outage history (singly linked list)")
    if app.outages.size == 0:
        st.info("No outages yet.")
    else:
        st.dataframe([
            {"#": e["id"], "Time": e["time"], "Where": e["where"], "Areas": e["areas"],
             "Customers": e["customers"], "Restored by": e["how"], "Minutes": e["minutes"],
             "Crew": e["crew"]}
            for e in app.outages
        ], use_container_width=True, hide_index=True)

# ---------------------------------------------------------------------------
# Switching history (doubly linked list)
# ---------------------------------------------------------------------------
with tabs[2]:
    st.subheader("Switching history (doubly linked list)")
    cur, i, rows = app.switching.head, 1, []
    while cur:
        rows.append({"Step": i, "Action": cur.data["text"],
                     "Current": "<-- current" if cur is app.switching.current else ""})
        cur, i = cur.next, i + 1
    if rows:
        st.dataframe(rows, use_container_width=True, hide_index=True)
        if app.switching.current is None:
            st.caption("All actions are undone.")
    else:
        st.info("No switching actions yet.")

    u, r, _ = st.columns([1, 1, 4])
    if u.button("Undo"):
        a = app.switching.undo()
        if a:
            a["edge"].closed = a["before"]
            st.session_state.flash = f"Undone: {a['text']}"
        else:
            st.session_state.flash = "Nothing to undo."
        st.rerun()
    if r.button("Redo"):
        a = app.switching.redo()
        if a:
            a["edge"].closed = a["after"]
            st.session_state.flash = f"Redone: {a['text']}"
        else:
            st.session_state.flash = "Nothing to redo."
        st.rerun()

# ---------------------------------------------------------------------------
# Customer lookup
# ---------------------------------------------------------------------------
with tabs[3]:
    st.subheader("Customer lookup: linear vs binary vs BST")
    meter_ids = [r[0] for r in app.records_sorted]
    mid = st.selectbox("Meter ID", meter_ids)
    rec, s1 = linear_search(app.records_unsorted, mid)
    _, s2 = binary_search(app.records_sorted, mid)
    _, s3 = app.bst.search(mid)

    a, b, c = st.columns(3)
    a.metric("Linear search steps", s1)
    b.metric("Binary search steps", s2)
    c.metric("BST search steps", s3)

    if rec:
        node = g.nodes[rec[1]]
        status = "has power" if rec[1] in live else "is in an OUTAGE"
        st.write(f"{rec[2]} is in area {node.name}, which {status}.")
    st.caption(f"BST height = {app.bst.height()}  |  in-order IDs = {app.bst.inorder()}")

# ---------------------------------------------------------------------------
# Sorting
# ---------------------------------------------------------------------------
with tabs[4]:
    st.subheader("Rank areas: bubble sort vs insertion sort")
    areas = [n for n in g.nodes.values() if n.customers > 0]
    key = lambda n: (n.priority, n.customers)
    bs, cb = bubble_sort(areas, key)
    _, ci = insertion_sort(areas, key)
    st.dataframe([{"Area": n.name, "Customers": n.customers, "Priority": n.priority} for n in bs],
                 use_container_width=True, hide_index=True)
    x, y = st.columns(2)
    x.metric("Bubble sort comparisons", cb)
    y.metric("Insertion sort comparisons", ci)

    st.markdown("Benchmark on random numbers")
    n = st.slider("List size", 100, 3000, 1500, step=100)
    if st.button("Run benchmark"):
        nums = [random.randint(1, 100000) for _ in range(n)]
        t0 = time.perf_counter()
        _, c1 = bubble_sort(nums, key=lambda v: v)
        t1 = time.perf_counter()
        _, c2 = insertion_sort(nums, key=lambda v: v)
        t2 = time.perf_counter()
        st.dataframe([
            {"Algorithm": "Bubble sort", "Comparisons": c1, "Seconds": round(t1 - t0, 4)},
            {"Algorithm": "Insertion sort", "Comparisons": c2, "Seconds": round(t2 - t1, 4)},
        ], use_container_width=True, hide_index=True)

# ---------------------------------------------------------------------------
# Reliability
# ---------------------------------------------------------------------------
with tabs[5]:
    st.subheader("Reliability report (simulated, IEEE 1366 style)")
    if app.outages.size == 0:
        st.info("No outages recorded yet.")
    else:
        sum_n = sum(e["customers"] for e in app.outages)
        cmi = sum(e["customers"] * e["minutes"] for e in app.outages)
        cmi_manual = sum(e["customers"] * REPAIR_MIN for e in app.outages)
        st.dataframe([
            {"Scenario": "With rerouting", "SAIFI": round(sum_n / total, 3),
             "SAIDI (min)": round(cmi / total, 1), "CAIDI (min)": round(cmi / sum_n, 1)},
            {"Scenario": "Repair only", "SAIFI": round(sum_n / total, 3),
             "SAIDI (min)": round(cmi_manual / total, 1), "CAIDI (min)": round(cmi_manual / sum_n, 1)},
        ], use_container_width=True, hide_index=True)
        st.metric("Customer-minutes saved by rerouting", cmi_manual - cmi)
        st.bar_chart({"SAIDI (min)": {"With rerouting": cmi / total, "Repair only": cmi_manual / total}})

# ---------------------------------------------------------------------------
# Crew rotation
# ---------------------------------------------------------------------------
with tabs[6]:
    st.subheader("Repair crew rotation (circular linked list)")
    if st.button("Show next crew in rotation"):
        st.success(f"Next crew: {app.crews.next_item()}")
    st.caption("Each fault dispatches the next crew automatically; the list wraps around forever.")

# ---------------------------------------------------------------------------
# About
# ---------------------------------------------------------------------------
with tabs[7]:
    st.subheader("Why data structures and complexity")
    st.code(capture(app.about), language=None)