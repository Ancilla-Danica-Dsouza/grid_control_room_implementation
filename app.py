"""
Power Grid Fault Locator - Government and Client Control Room
Run:   streamlit run app.py        (or double-click run.bat on Windows)

One server, three roles. Open each role in its own browser tab (or phone):
  Control room  plays the grid and creates faults
  Government    login, triage alerts, approve crew dispatch, send the client message
  Client        see supply status, the officer's message, the live vehicle map
"""
import time
from pathlib import Path

import streamlit as st

from hub import Hub
import view_client
import view_control
import view_gov
import view_lab

st.set_page_config(page_title="Grid Control Room", page_icon="⚡", layout="wide")


@st.cache_resource
def get_hub():
    return Hub(Path(__file__).parent)


hub = get_hub()

ROLES = ["Control room", "Government portal", "Client portal", "Data structures lab"]
QUERY_ROLE = {"control": ROLES[0], "gov": ROLES[1], "client": ROLES[2], "lab": ROLES[3]}

if "role" not in st.session_state:
    st.session_state.role = QUERY_ROLE.get(st.query_params.get("role", ""), ROLES[0])
    m = st.query_params.get("meter", "")
    if m.isdigit():
        st.session_state.client_meter = int(m)

hub.tick()
st.session_state.seen_version = hub.version


@st.fragment(run_every=2)
def live_sync():
    """Every 2 seconds: move the vehicles and refresh the page if anything changed anywhere."""
    hub.tick()
    if hub.version != st.session_state.get("seen_version"):
        st.rerun()


with st.sidebar:
    st.header("Grid Control Room")
    st.radio("Open as", ROLES, key="role")
    st.caption("Open each role in its own browser tab. They share one live system.")
    st.divider()
    live = hub.app.grid.dfs_live()
    st.metric("Customers without power",
              sum(n.customers for n in hub.app.grid.nodes.values() if n.id not in live))
    st.caption("This page refreshes by itself.")
    live_sync()

role = st.session_state.role
if role == ROLES[0]:
    view_control.render(hub)
elif role == ROLES[1]:
    view_gov.render(hub)
elif role == ROLES[2]:
    view_client.render(hub)
else:
    view_lab.render(hub)
