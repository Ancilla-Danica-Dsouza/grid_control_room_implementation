"""Run with:  python tests.py   (no pytest needed)"""
import tempfile
import time
from pathlib import Path

import channels
import geo
from ds_extra import AuditChain, HashTable, LinkedQueue, MinHeap, Trie
from hub import Hub


def test_heap():
    h = MinHeap()
    for k in [5, 1, 9, 3, 7, 2]:
        h.push(k, f"i{k}")
    assert h.peek() == (1, "i1")
    assert [k for k, _ in h.drain_copy()] == [1, 2, 3, 5, 7, 9]
    assert [h.pop()[0] for _ in range(6)] == [1, 2, 3, 5, 7, 9] and h.pop() is None


def test_hash():
    t = HashTable(2)
    for i in range(50):
        t.put(f"k{i}", i)
    assert t.count == 50 and t.resizes > 0 and t.get("k37") == 37
    t.put("k37", "x")
    assert t.get("k37") == "x" and t.count == 50
    assert t.delete("k37") and t.get("k37") is None and t.count == 49


def test_queue_trie_chain():
    q = LinkedQueue()
    for i in range(3):
        q.enqueue(i)
    assert [q.dequeue() for _ in range(4)] == [0, 1, 2, None] and q.size == 0
    tr = Trie()
    tr.insert("North", "N1"); tr.insert("North", "N2"); tr.insert("South", "S1")
    assert sorted(tr.search_prefix("no")[0]) == ["N1", "N2"] and tr.search_prefix("x")[0] == []
    c = AuditChain()
    for i in range(4):
        c.add("a", "act", str(i))
    assert c.verify() == (True, None)
    c.tamper(2, "evil")
    assert c.verify() == (False, 2)


def test_geo():
    from grid_fault import build_sample_grid
    road = geo.build_road_graph(build_sample_grid())
    p = geo.plan_route(road, {"kind": "line", "a": "T1", "b": "N1"})
    assert p["path"] == ["D", "S", "T1"] and 5 < p["km"] < 8
    pts, cum = p["points"], p["cum"]
    assert geo.point_at(pts, cum, 0) == pts[0] and geo.point_at(pts, cum, 1) == pts[-1]


def test_channels():
    d = Path(tempfile.mkdtemp())
    n = {"id": 1, "channel": "email", "to_addr": "a@b.example", "subject": "s", "body": "b", "real": False}
    st, _ = channels.deliver(n, channels.load_settings(d), d)
    assert st.startswith("DELIVERED") and list((d / "outbox" / "emails").glob("*.eml"))
    assert "wa.me/971500000001" in channels.whatsapp_link("+971 50 000 0001", "hi there")
    assert channels.qr_svg("http://x") is None or channels.qr_svg("http://x").startswith("<svg")


def test_full_flow():
    d = Path(tempfile.mkdtemp())
    hub = Hub(d)
    # wrong pin x3 locks, right pin works
    assert hub.login("GOV001", "0000")[0] is None
    hub.login("GOV001", "1"); hub.login("GOV001", "2")
    assert "locked" in hub.login("GOV001", "4321")[1].lower()
    hub.users.get("GOV001")["locked_until"] = 0
    assert hub.login("GOV001", "4321")[0] is not None

    a1, _ = hub.inject_line("T1-N1")                  # CA4 test case: 470 customers, rerouted
    assert a1["customers"] == 470 and a1["priority"] and "N3-S2" in a1["outages"][0]["how"]
    a2, _ = hub.inject_node("S1")                     # 180 customers, no hospital
    assert a2 is not None
    best = max(hub.triage_list(), key=lambda a: (a["priority"], a["customers"]))
    assert hub.peek_top()["id"] == best["id"]
    # clean ordering check: a small non-hospital alert, then a hospital alert
    h2 = Hub(Path(tempfile.mkdtemp()))
    small, _ = h2.inject_line("T2-S1")
    big, _ = h2.inject_line("N1-N2")
    assert not small["priority"] and big["priority"]
    assert [a["id"] for a in h2.triage_list()] == [big["id"], small["id"]], "hospital alert must come first"
    hub.flush_sync()
    assert any(n["kind"] == "gov_alert" for n in hub.sent)

    assert hub.approve(a1["id"], "GOV002", "x", ["sms"])[0] is False       # viewer cannot dispatch
    ok, _ = hub.approve(a1["id"], "GOV001", "Crew on the way.", ["email", "sms", "whatsapp"])
    assert ok and a1["status"] == "EN_ROUTE" and a1["dispatch"]["drive_min"] > 5
    hub.flush_sync()
    cl = hub.notifications(role="client", meter=1021)
    assert any(n["channel"] == "email" and "Crew on the way." in n["body"] for n in cl)

    hub.fast_forward()
    assert a1["status"] == "ARRIVED"
    assert hub.resolve(a1["id"], "GOV001")[0] and a1["status"] == "RESOLVED"
    g = hub.app.grid
    assert not any(e.faulty for e in g.edges if e.label() == "T1-N1")
    tie = next(e for e in g.edges if e.label() == "N3-S2")
    assert not tie.closed and tie.capacity == 500            # tie reopened, capacity restored
    assert g.nodes["S1"].faulty                              # other fault untouched

    hub.approve(a2["id"], "GOV001", "ok", ["sms"]); hub.fast_forward(); hub.resolve(a2["id"], "GOV001")
    assert hub.app.grid.dfs_live() == set(hub.app.grid.nodes)
    rel = hub.reliability()
    assert "saidi_eta" in rel and rel["saidi_eta"] > 0
    assert hub.audit.verify() == (True, None)
    info = hub.client_status(1021)
    assert info["live"] and info["bst_steps"] >= 1


def test_maps():
    import maps
    hub = Hub(Path(tempfile.mkdtemp()))
    a, _ = hub.inject_node("N2")
    for al in (None, a):
        p = maps.payload(hub, al)
        assert "leaflet" in maps.leaflet_html(p) and maps.schematic_svg(p).startswith("<svg")
    hub.approve(a["id"], "GOV001", "m", ["sms"])
    p = maps.payload(hub, a)
    assert p["vehicle"] and "animateMotion" in maps.schematic_svg(p)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("ALL TESTS PASSED")
