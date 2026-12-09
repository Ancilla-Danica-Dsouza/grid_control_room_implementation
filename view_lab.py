"""view_lab.py - data structures lab: shows the new structures working on live data."""
from __future__ import annotations

import streamlit as st

from compat import S

import geo


def render(hub):
    st.title("Data structures lab")
    st.caption("Everything below is live data from the running system. The CLO 1-5 structures from the original "
               "project are unchanged; these are the extensions.")
    tabs = st.tabs(["Priority heap", "Dijkstra vs BFS", "Hash table", "FIFO outbox", "Trie",
                    "Audit hash chain", "Complexity"])

    with tabs[0]:
        st.subheader("Priority queue (binary heap): alert triage")
        st.write("Key = (hospital area, customers affected), largest first. push and pop are O(log n), peek is O(1).")
        arr = hub.pending.array_view()
        st.write(f"Heap array (index order), {len(arr)} entries, {hub.pending.ops} sift steps so far:")
        if arr:
            st.dataframe([{"Index": i, "Alert": aid, "Hospital": -k[0] == 1, "Customers": -k[1],
                           "Status": hub.alerts.get(aid)["status"]} for i, (k, aid) in enumerate(arr)],
                         **S, hide_index=True)
            order = [aid for _, aid in hub.pending.drain_copy()]
            st.write("Pop order (heap sort on a copy): " + " > ".join(order))
        else:
            st.info("Inject faults to fill the heap. Try a hospital fault (node N2) and a bigger south fault together.")

    with tabs[1]:
        st.subheader("Weighted routing: Dijkstra compared with BFS")
        st.write("BFS counts hops and ignores distance. Dijkstra uses a heap and finds the shortest distance. "
                 "The crew uses Dijkstra, because drive time depends on kilometres.")
        ids = [n for n in geo.POS if n != geo.DEPOT_ID]
        dst = st.selectbox("Crew destination", ids, index=ids.index("N2"))
        dist, prev, relax = geo.dijkstra(hub.road, geo.DEPOT_ID)
        dpath = geo.path_to(prev, geo.DEPOT_ID, dst)
        bpath, seen = geo.bfs_path(hub.road, geo.DEPOT_ID, dst)
        st.dataframe([
            {"Method": "Dijkstra (heap)", "Route": " > ".join(dpath), "Hops": len(dpath) - 1,
             "Distance (km)": round(dist[dst], 2), "Drive time (min)": round(dist[dst] / geo.CREW_SPEED_KMH * 60, 1),
             "Work": f"{relax} edge checks"},
            {"Method": "BFS (queue)", "Route": " > ".join(bpath), "Hops": len(bpath) - 1,
             "Distance (km)": round(geo.path_km(hub.road, bpath), 2),
             "Drive time (min)": round(geo.path_km(hub.road, bpath) / geo.CREW_SPEED_KMH * 60, 1),
             "Work": f"{seen} nodes visited"}], **S, hide_index=True)
        st.caption(f"Crew speed {geo.CREW_SPEED_KMH:.0f} km/h. Road lengths come from the map coordinates (haversine).")

    with tabs[2]:
        st.subheader("Hash table (separate chaining)")
        st.write("Used for officer accounts, customer contacts and the alert index. Lookups are O(1) on average, "
                 "and PINs are stored only as salted SHA-256 hashes.")
        for name, t in (("Officer accounts", hub.users), ("Alert index", hub.alerts), ("Customer contacts", hub.contacts)):
            st.markdown(f"{name}: {t.count} entries in {t.size} buckets, load factor {t.load_factor():.2f}, "
                        f"{t.resizes} resizes")
        t = hub.contacts
        st.dataframe([{"Bucket": i, "Chain length": len(keys), "Keys": ", ".join(map(str, keys))}
                      for i, keys in t.bucket_view()], **S, hide_index=True)
        mid = st.selectbox("Look up a meter in the hash table", [r[0] for r in hub.app.records_sorted])
        v, probes = t.lookup(mid)
        st.write(f"Found {v['name']} after {probes} comparison(s).")

    with tabs[3]:
        st.subheader("Notification outbox (linked FIFO queue)")
        st.write(f"{hub.outbox.size} waiting, {len(hub.sent)} delivered. First in, first out: the oldest message is sent first, "
                 "so government alerts always go before the client messages queued after them.")
        if hub.sent:
            st.dataframe([{"Order": n["id"], "Channel": n["channel"], "To": n["to_name"], "Kind": n["kind"],
                           "Status": n["status"]} for n in hub.sent[:30]], **S, hide_index=True)
        else:
            st.info("Nothing delivered yet.")

    with tabs[4]:
        st.subheader("Trie (prefix tree): find an area by its first letters")
        p = st.text_input("Prefix", "no", key="lab_trie")
        nodes, steps = hub.area_trie.search_prefix(p)
        st.write(f"Areas: {', '.join(sorted(nodes)) or 'none'}  |  characters walked: {steps}")
        st.caption("Cost depends on the prefix length, not on how many areas are stored.")

    with tabs[5]:
        st.subheader("Tamper-evident audit log (hash chain on a singly linked list)")
        ok, bad = hub.audit.verify()
        if ok:
            st.success(f"Chain verified: {hub.audit.list.size} entries, every hash matches.")
        else:
            st.error(f"Chain BROKEN at entry #{bad}. An old entry was changed after it was written.")
        entries = hub.audit.entries()
        st.dataframe([{"#": e["index"], "Time": e["time"], "Actor": e["actor"], "Action": e["action"],
                       "Detail": e["detail"], "Prev hash": e["prev"][:10], "Hash": e["hash"][:10]}
                      for e in reversed(entries)], **S, hide_index=True)
        if entries:
            c1, c2 = st.columns(2)
            idx = c1.number_input("Entry to tamper with", 1, len(entries), 1)
            if c2.button("Edit that entry (demo attack)"):
                hub.audit.tamper(int(idx), "edited by an attacker")
                hub.bump()
                st.rerun()
            st.caption("To reset the demo, use Full restart on the control room page.")

    with tabs[6]:
        st.subheader("Complexity of the new structures")
        st.dataframe([
            {"Structure": "Binary heap", "Operation": "push / pop / peek", "Time": "O(log n) / O(log n) / O(1)", "Space": "O(n)"},
            {"Structure": "Dijkstra with heap", "Operation": "shortest road route", "Time": "O((V+E) log V)", "Space": "O(V)"},
            {"Structure": "Hash table", "Operation": "put / get / delete", "Time": "O(1) average, O(n) worst", "Space": "O(n)"},
            {"Structure": "Linked FIFO queue", "Operation": "enqueue / dequeue", "Time": "O(1)", "Space": "O(n)"},
            {"Structure": "Trie", "Operation": "insert / prefix search", "Time": "O(L) for length L", "Space": "O(total characters)"},
            {"Structure": "Hash-chained list", "Operation": "append / verify", "Time": "O(1) / O(n)", "Space": "O(n)"},
        ], **S, hide_index=True)
