"""
hub.py - the shared brain of the control room.

One Hub object lives in the server and is shared by every browser tab, so the
government page, the client page and a phone that scanned the QR code all see
the same live data.

It sits on top of the untouched grid_fault.py engine:
  fault injected -> engine (DFS, BFS, insertion sort, linked lists) does its work
                 -> Hub turns the result into an ALERT
                 -> alert enters the priority heap (hospital first)
                 -> notifications go into the FIFO outbox (email / SMS / Telegram)
  authorised officer approves -> Dijkstra plans the crew route, vehicle starts
                 -> clients are notified with the officer's message and a live link
  crew arrives -> officer confirms repair -> switches restored, clients told
"""
from __future__ import annotations

import hashlib
import io
import random
import re
import threading
import time
from contextlib import redirect_stdout
from pathlib import Path

import channels
import geo
from ds_extra import AuditChain, HashTable, LinkedQueue, MinHeap, Trie
from grid_fault import App, REPAIR_MIN, SWITCH_MIN

UTILITY = "Grid Control (demo)"
REPAIR_WORK_MIN = 45            # simulated on-site repair time after the crew arrives
ACTIVE = ("NEW", "EN_ROUTE", "ARRIVED")


def _hash_pin(salt, pin):
    return hashlib.sha256(f"{salt}:{pin}".encode()).hexdigest()


class Hub:
    def __init__(self, base_dir):
        self.base_dir = Path(base_dir)
        self.lock = threading.RLock()
        self.settings = channels.load_settings(self.base_dir)
        self.time_scale = 20.0          # 1 real second = 20 simulated seconds
        self.version = 0
        self._worker_busy = False
        self._reset_state()

    # ------------------------------------------------------------------ setup
    def _reset_state(self):
        self.app = App()
        self.road = geo.build_road_graph(self.app.grid)
        self.alerts = HashTable()
        self.alert_ids = []
        self.pending = MinHeap()
        self.outbox = LinkedQueue()
        self.sent = []                  # delivered notifications, oldest first
        self.audit = AuditChain()
        self._alert_no = 0
        self._note_no = 0
        self.users = HashTable()
        self.contacts = HashTable()
        self.area_trie = Trie()
        self._seed_users()
        self._seed_contacts()
        self._seed_trie()
        self.audit.add("system", "STARTED", "control room started, grid loaded")
        self.version += 1

    def _seed_users(self):
        gc = self.settings["gov_contact"]
        people = [
            ("GOV001", "4321", "Eng. Sara Al Hashimi", "Senior Grid Duty Officer", "approver",
             gc["email"] or "sara.alhashimi@gov-demo.example", gc["phone"] or "+971 50 000 0001",
             bool(gc["email"] or gc["phone"])),
            ("GOV002", "1111", "Mr. Omar Khan", "Observer, Ministry of Energy", "viewer",
             "omar.khan@gov-demo.example", "+971 50 000 0002", False),
        ]
        for uid, pin, name, title, role, mail, phone, real in people:
            salt = hashlib.sha256(uid.encode()).hexdigest()[:8]
            self.users.put(uid, {"id": uid, "name": name, "title": title, "role": role,
                                 "salt": salt, "pin_hash": _hash_pin(salt, pin),
                                 "email": mail, "phone": phone, "real": real,
                                 "chat_id": gc["telegram_chat_id"] if uid == "GOV001" else "",
                                 "fails": 0, "locked_until": 0.0})

    def _seed_contacts(self):
        cc = self.settings["client_contact"]
        demo = int(self.settings["demo_client_meter"])
        for mid, node_id, name in self.app.records_sorted:
            real = mid == demo and bool(cc["email"] or cc["phone"])
            self.contacts.put(mid, {
                "meter": mid, "node": node_id, "name": name,
                "email": (cc["email"] if real and cc["email"] else f"meter{mid}@customer-demo.example"),
                "phone": (cc["phone"] if real and cc["phone"] else f"+971 50 000 {mid % 10000:04d}"),
                "chat_id": cc["telegram_chat_id"] if real else "", "real": real})

    def _seed_trie(self):
        for n in self.app.grid.nodes.values():
            if n.customers > 0:
                for token in re.split(r"[^A-Za-z0-9]+", n.name) + [n.id]:
                    if token:
                        self.area_trie.insert(token, n.id)

    def full_restart(self):
        with self.lock:
            self._reset_state()

    def bump(self):
        self.version += 1

    def now_str(self):
        return time.strftime("%H:%M:%S")

    # ------------------------------------------------------------ authentication
    def login(self, user_id, pin):
        """Returns (user_record or None, message). 3 wrong PINs lock the account for 30 s."""
        with self.lock:
            uid = (user_id or "").strip().upper()
            u = self.users.get(uid)
            if u is None:
                self.audit.add("unknown", "LOGIN_FAILED", f"unknown id {uid or '(blank)'}")
                self.bump()
                return None, "Unknown officer ID or wrong PIN."
            now = time.time()
            if u["locked_until"] > now:
                return None, f"Account locked. Try again in {int(u['locked_until'] - now) + 1} s."
            if _hash_pin(u["salt"], pin or "") == u["pin_hash"]:
                u["fails"] = 0
                self.audit.add(uid, "LOGIN_OK", f"{u['name']} signed in ({u['role']})")
                self.bump()
                return u, "Signed in."
            u["fails"] += 1
            msg = "Unknown officer ID or wrong PIN."
            if u["fails"] >= 3:
                u["fails"] = 0
                u["locked_until"] = now + 30
                msg = "Too many wrong PINs. Account locked for 30 s."
            self.audit.add(uid, "LOGIN_FAILED", "wrong PIN")
            self.bump()
            return None, msg

    def logout(self, user_id):
        with self.lock:
            self.audit.add(user_id, "LOGOUT", "signed out")
            self.bump()

    # ---------------------------------------------------------------- injecting
    def _snapshot(self):
        return {e.label(): (e.closed, e.capacity) for e in self.app.grid.edges}

    def inject_line(self, label):
        with self.lock:
            edge = next(e for e in self.app.grid.edges if e.label() == label)
            if edge.faulty:
                return None, f"Line {label} is already faulty."
            before, snap = self.app.event_count, self._snapshot()
            edge.faulty = True
            if edge.closed:
                self.app.set_switch(edge, False, "isolate fault")
            log = self._capture(self.app.process_fault, f"line {label}", [edge])
            target = {"kind": "line", "a": edge.a, "b": edge.b}
            return self._make_alert("line", label, f"line {label}", log, before, snap,
                                    [label], None, target), ""

    def inject_node(self, nid):
        with self.lock:
            node = self.app.grid.nodes[nid]
            if node.faulty:
                return None, f"Node {nid} is already faulty."
            before, snap = self.app.event_count, self._snapshot()
            node.faulty = True
            hit = []
            for e in self.app.grid.adj[nid]:
                if not e.faulty:
                    e.faulty = True
                    hit.append(e)
                    if e.closed:
                        self.app.set_switch(e, False, "isolate fault")
            log = self._capture(self.app.process_fault, f"node {nid}", hit)
            target = {"kind": "node", "id": nid}
            return self._make_alert("node", nid, f"node {nid}", log, before, snap,
                                    [e.label() for e in hit], nid, target), ""

    def inject_random(self):
        with self.lock:
            g = self.app.grid
            options = [("line", e.label()) for e in g.edges if not e.faulty and not e.tie]
            options += [("node", n.id) for n in g.nodes.values() if not n.source and not n.faulty]
            if not options:
                return None, "Everything is already faulty."
            kind, ident = random.choice(options)
            return self.inject_line(ident) if kind == "line" else self.inject_node(ident)

    @staticmethod
    def _capture(fn, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            fn(*args)
        return buf.getvalue()

    def _make_alert(self, kind, ident, where, log, before, snap, faulty_edges, faulty_node, target):
        new = [o for o in self.app.outages if o["id"] > before]
        nodes = []
        for o in new:
            nodes += [x.strip() for x in o["areas"].split(",")]
        nodes = sorted(set(nodes))
        customers = sum(o["customers"] for o in new)
        prio = any(self.app.grid.nodes[x].priority for x in nodes)
        crew_m = re.search(r"(Crew \w+) dispatched", log)
        crew = crew_m.group(1) if crew_m else (new[0]["crew"] if new else "Crew")
        touched = [lab for lab, (closed, cap) in snap.items()
                   if (lambda e: (e.closed, e.capacity) != (closed, cap))(
                       next(x for x in self.app.grid.edges if x.label() == lab))]
        if target["kind"] == "node":
            loc = geo.POS[target["id"]]
        else:
            loc = geo.midpoint(geo.POS[target["a"]], geo.POS[target["b"]])
        self._alert_no += 1
        alert = {
            "id": f"A-{self._alert_no:03d}", "raised_ts": time.time(), "raised": self.now_str(),
            "kind": kind, "ident": ident, "where": where, "log": log.strip(),
            "outages": new, "nodes": nodes, "customers": customers, "priority": prio,
            "crew": crew, "status": "NEW", "touched": touched, "faulty_edges": faulty_edges,
            "faulty_node": faulty_node, "target": target, "location": loc,
            "dispatch": None, "approval": None, "resolved_at": None,
        }
        self.alerts.put(alert["id"], alert)
        self.alert_ids.append(alert["id"])
        # heap key: smallest key first, so negate (priority, customers)
        self.pending.push((-int(prio), -customers), alert["id"])
        self.audit.add("system", "ALERT_RAISED",
                       f"{alert['id']} {where}: {customers} customers, priority={prio}")
        self._notify_government(alert)
        self.bump()
        return alert

    # -------------------------------------------------------------- alert views
    def get_alert(self, aid):
        return self.alerts.get(aid)

    def alert_list(self):
        return [self.alerts.get(i) for i in reversed(self.alert_ids)]

    def triage_list(self):
        """NEW alerts in priority order (heap order: hospital first, then biggest outage)."""
        out = []
        for _, aid in self.pending.drain_copy():
            a = self.alerts.get(aid)
            if a and a["status"] == "NEW":
                out.append(a)
        return out

    def peek_top(self):
        t = self.triage_list()
        return t[0] if t else None

    def auto_action(self, alert):
        if not alert["outages"]:
            return "No customers lost power."
        parts = []
        for o in alert["outages"]:
            parts.append(f"{o['areas']}: {o['how']} ({o['minutes']} min)")
        return "; ".join(parts)

    def plan(self, alert):
        return geo.plan_route(self.road, alert["target"])

    # ----------------------------------------------------------------- dispatch
    def approve(self, alert_id, officer_id, message, channel_choice):
        with self.lock:
            u = self.users.get(officer_id)
            a = self.alerts.get(alert_id)
            if not u or u["role"] != "approver":
                return False, "This account is not authorised to dispatch crews."
            if not a or a["status"] != "NEW":
                return False, "This alert is no longer waiting for approval."
            plan = self.plan(a)
            now = time.time()
            a["dispatch"] = {"start_ts": now, "scale": self.time_scale, "km": plan["km"],
                             "drive_min": plan["drive_min"], "points": plan["points"],
                             "cum": plan["cum"], "path": plan["path"], "relax": plan["relax"],
                             "real_total_s": plan["drive_min"] * 60.0 / self.time_scale}
            a["approval"] = {"officer": u["id"], "name": u["name"], "title": u["title"],
                             "ts": self.now_str(), "message": message.strip(),
                             "wait_min": (now - a["raised_ts"]) * self.time_scale / 60.0}
            a["status"] = "EN_ROUTE"
            self.audit.add(u["id"], "DISPATCH_APPROVED",
                           f"{a['id']} {a['crew']} route {'>'.join(plan['path'])} "
                           f"{plan['km']:.1f} km ETA {plan['drive_min']:.0f} min")
            self._notify_clients(a, channel_choice)
            self._notify_crew(a)
            self.bump()
            return True, "Crew dispatched. Clients are being notified."

    def tick(self):
        """Advance vehicles. Called every couple of seconds by the page."""
        with self.lock:
            for aid in self.alert_ids:
                a = self.alerts.get(aid)
                if a["status"] == "EN_ROUTE" and time.time() - a["dispatch"]["start_ts"] >= a["dispatch"]["real_total_s"]:
                    a["status"] = "ARRIVED"
                    self.audit.add("system", "CREW_ARRIVED", f"{a['id']} {a['crew']} reached the fault")
                    self._notify_arrival(a)
                    self.bump()

    def fast_forward(self):
        """Demo helper: every vehicle that is en route arrives now."""
        with self.lock:
            for aid in self.alert_ids:
                a = self.alerts.get(aid)
                if a["status"] == "EN_ROUTE":
                    a["dispatch"]["start_ts"] -= a["dispatch"]["real_total_s"]
            self.bump()
        self.tick()

    def resolve(self, alert_id, officer_id):
        with self.lock:
            u = self.users.get(officer_id)
            a = self.alerts.get(alert_id)
            if not u or u["role"] != "approver":
                return False, "This account is not authorised."
            if not a or a["status"] != "ARRIVED":
                return False, "The crew has not arrived yet."
            others = [self.alerts.get(i) for i in self.alert_ids
                      if i != a["id"] and self.alerts.get(i)["status"] in ACTIVE]
            shared_edges = {l for o in others for l in o["touched"] + o["faulty_edges"]}
            shared_node = {o["faulty_node"] for o in others if o["faulty_node"]}
            g = self.app.grid
            by_label = {e.label(): e for e in g.edges}
            for lab in a["faulty_edges"]:
                if lab not in shared_edges:
                    by_label[lab].faulty = False
            if a["faulty_node"] and a["faulty_node"] not in shared_node:
                g.nodes[a["faulty_node"]].faulty = False
            for lab in a["touched"]:
                e = by_label[lab]
                if lab in shared_edges:
                    continue
                if e.closed != e.orig_closed and not e.faulty:
                    self.app.set_switch(e, e.orig_closed, "restore after repair")
                e.capacity = e.orig_capacity
            a["status"] = "RESOLVED"
            a["resolved_at"] = self.now_str()
            self.audit.add(u["id"], "REPAIR_CONFIRMED", f"{a['id']} repaired, switches restored")
            self._notify_resolved(a)
            self.bump()
            return True, "Repair confirmed. Switches restored."

    # ----------------------------------------------------------- notifications
    def _tracking_url(self, meter=None):
        url = channels.base_url(self.settings) + "/?role=client"
        return url + (f"&meter={meter}" if meter else "")

    def _gov_url(self):
        return channels.base_url(self.settings) + "/?role=gov"

    def _queue(self, channel, kind, alert_id, role, who, to_addr, subject, body,
               real=False, chat_id="", meter=None, user_id=None):
        self._note_no += 1
        n = {"id": self._note_no, "ts": time.time(), "time": self.now_str(), "channel": channel,
             "kind": kind, "alert": alert_id, "role": role, "to_name": who, "to_addr": to_addr,
             "subject": subject, "body": body, "real": real, "chat_id": chat_id,
             "meter": meter, "user_id": user_id, "status": "QUEUED", "detail": ""}
        self.outbox.enqueue(n)
        return n

    def _notify_government(self, a):
        hosp = " (HOSPITAL PRIORITY)" if a["priority"] else ""
        subject = f"[GRID ALERT {a['id']}] Fault on {a['where']}: {a['customers']} customers{hosp}"
        body = (f"GRID FAULT ALERT {a['id']}\n"
                f"Time: {a['raised']}\n"
                f"Fault: {a['where']}\n"
                f"Customers without power: {a['customers']}{hosp}\n"
                f"Areas: {', '.join(a['nodes']) or 'none'}\n"
                f"Automatic response: {self.auto_action(a)}\n"
                f"Crew on standby: {a['crew']}\n\n"
                f"Action needed: open the government portal, review and approve dispatch.\n"
                f"{self._gov_url()}")
        sms = (f"{UTILITY} ALERT {a['id']}: fault on {a['where']}, {a['customers']} customers"
               f"{hosp}. Approve dispatch: {self._gov_url()}")
        for _, u in self.users.items():
            self._queue("email", "gov_alert", a["id"], "gov", u["name"], u["email"], subject, body,
                        real=u["real"], user_id=u["id"])
            self._queue("sms", "gov_alert", a["id"], "gov", u["name"], u["phone"], subject, sms,
                        real=u["real"], user_id=u["id"])
            if u["chat_id"]:
                self._queue("telegram", "gov_alert", a["id"], "gov", u["name"], u["phone"], subject, sms,
                            real=u["real"], chat_id=u["chat_id"], user_id=u["id"])
        self._flush_async()

    def _meters_in(self, a):
        return [c for _, c in self.contacts.items() if c["node"] in a["nodes"]]

    def _notify_clients(self, a, chosen):
        ap, d = a["approval"], a["dispatch"]
        eta = round(d["drive_min"])
        for c in sorted(self._meters_in(a), key=lambda x: x["meter"]):
            link = self._tracking_url(c["meter"])
            sms = (f"{UTILITY}: power outage in your area ({a['where']}). "
                   f"{ap['message']} Crew {a['crew'].replace('Crew ', '')} ETA {eta} min. "
                   f"Authorised by {ap['name']} ({ap['officer']}). Track live: {link}")
            subject = f"Power outage update {a['id']}: crew on the way, ETA {eta} min"
            body = (f"Dear {c['name']},\n\n"
                    f"There is a power outage affecting your area ({a['where']}).\n\n"
                    f"Message from the authorised officer:\n{ap['message']}\n\n"
                    f"Crew: {a['crew']}   Route: {d['km']:.1f} km   ETA: {eta} min\n"
                    f"Approved by: {ap['name']}, {ap['title']} (ID {ap['officer']}) at {ap['ts']}\n\n"
                    f"Watch the vehicle live on the map:\n{link}\n\n{UTILITY}")
            if "email" in chosen:
                self._queue("email", "client_notice", a["id"], "client", c["name"], c["email"], subject,
                            body, real=c["real"], meter=c["meter"])
            if "sms" in chosen:
                self._queue("sms", "client_notice", a["id"], "client", c["name"], c["phone"], subject,
                            sms, real=c["real"], meter=c["meter"])
            if "telegram" in chosen and c["chat_id"]:
                self._queue("telegram", "client_notice", a["id"], "client", c["name"], c["phone"],
                            subject, sms, real=c["real"], chat_id=c["chat_id"], meter=c["meter"])
            if "whatsapp" in chosen:
                self._queue("whatsapp", "client_notice", a["id"], "client", c["name"], c["phone"],
                            subject, sms, meter=c["meter"])
        self._flush_async()

    def _notify_crew(self, a):
        cc = self.settings["crew_contact"]
        d = a["dispatch"]
        txt = (f"DISPATCH {a['id']} to {a['crew']}: go to fault on {a['where']}. "
               f"Route {'>'.join(d['path'])}, {d['km']:.1f} km, ETA {d['drive_min']:.0f} min. "
               f"Priority: {'HOSPITAL' if a['priority'] else 'normal'}.")
        self._queue("sms", "crew_order", a["id"], "crew", a["crew"],
                    cc["phone"] or "+971 50 000 0099", "Crew dispatch order", txt,
                    real=bool(cc["phone"]))
        self._flush_async()

    def _notify_arrival(self, a):
        txt = f"{UTILITY}: {a['crew']} has reached the fault on {a['where']} and started repair."
        for c in self._meters_in(a):
            self._queue("sms", "client_update", a["id"], "client", c["name"], c["phone"],
                        "Crew arrived", txt, real=c["real"], meter=c["meter"])
        self._flush_async()

    def _notify_resolved(self, a):
        txt = f"{UTILITY}: repair on {a['where']} is complete and the network is back to normal. Thank you."
        for c in self._meters_in(a):
            self._queue("sms", "client_update", a["id"], "client", c["name"], c["phone"],
                        "Repair complete", txt, real=c["real"], meter=c["meter"])
        self._flush_async()

    # ------------------------------------------------------------------ outbox
    def _flush_async(self):
        if self._worker_busy:
            return
        self._worker_busy = True
        threading.Thread(target=self._flush_worker, daemon=True).start()

    def _flush_worker(self):
        try:
            self.flush_sync()
        finally:
            self._worker_busy = False

    def flush_sync(self):
        """Take notifications off the FIFO queue one by one and deliver them."""
        count = 0
        while True:
            with self.lock:
                n = self.outbox.dequeue()
            if n is None:
                break
            status, detail = channels.deliver(n, self.settings, self.base_dir)
            with self.lock:
                n["status"], n["detail"] = status, detail
                self.sent.append(n)
            count += 1
        if count:
            with self.lock:
                self.audit.add("system", "NOTIFICATIONS_DELIVERED", f"{count} messages through the FIFO outbox")
                self.bump()
        return count

    def notifications(self, role=None, user_id=None, meter=None, channel=None):
        with self.lock:
            rows = list(self.sent) + list(self.outbox)
        out = []
        for n in rows:
            if role and n["role"] != role:
                continue
            if user_id and n["user_id"] != user_id:
                continue
            if meter and n["meter"] != meter:
                continue
            if channel and n["channel"] != channel:
                continue
            out.append(n)
        return out

    # ------------------------------------------------------------------ clients
    def client_status(self, meter):
        """BST lookup (CLO5) plus current supply status and the alert that covers the area."""
        rec, steps = self.app.bst.search(meter)
        if rec is None:
            return None
        node = self.app.grid.nodes[rec[1]]
        live = node.id in self.app.grid.dfs_live()
        mine = [self.alerts.get(i) for i in self.alert_ids if node.id in self.alerts.get(i)["nodes"]]
        active = [a for a in mine if a["status"] in ACTIVE]
        shown = active[-1] if active else (mine[-1] if mine else None)
        outage = None
        if shown:
            for o in shown["outages"]:
                if node.id in [x.strip() for x in o["areas"].split(",")]:
                    outage = o
        return {"record": rec, "bst_steps": steps, "node": node, "live": live,
                "alert": shown, "outage": outage, "contact": self.contacts.get(meter)}

    # ------------------------------------------------------------- reliability
    def reliability(self):
        """Outage minutes using real crew travel time instead of the fixed 120 minutes."""
        total = self.app.grid.total_customers()
        rows, owner = [], {}
        for aid in self.alert_ids:
            a = self.alerts.get(aid)
            for o in a["outages"]:
                owner[o["id"]] = a
        for o in self.app.outages:
            a = owner.get(o["id"])
            waits = o["how"].startswith("waiting")
            if not waits:
                eta, parts = o["minutes"], "rerouted"
            elif a and a["dispatch"]:
                w, dr = a["approval"]["wait_min"], a["dispatch"]["drive_min"]
                eta, parts = w + dr + REPAIR_WORK_MIN, f"approval {w:.0f} + drive {dr:.0f} + repair {REPAIR_WORK_MIN}"
            else:
                eta, parts = None, "waiting for approval"
            rows.append({"outage": o["id"], "where": o["where"], "areas": o["areas"],
                         "customers": o["customers"], "how": o["how"], "fixed_min": o["minutes"],
                         "eta_min": eta, "breakdown": parts, "baseline_min": REPAIR_MIN})
        known = [r for r in rows if r["eta_min"] is not None]
        res = {"rows": rows, "total": total}
        if known:
            n = sum(r["customers"] for r in known)
            res.update(
                saifi=n / total,
                saidi_fixed=sum(r["customers"] * r["fixed_min"] for r in known) / total,
                saidi_eta=sum(r["customers"] * r["eta_min"] for r in known) / total,
                saidi_repair_only=sum(r["customers"] * REPAIR_MIN for r in known) / total,
                caidi_fixed=sum(r["customers"] * r["fixed_min"] for r in known) / n,
                caidi_eta=sum(r["customers"] * r["eta_min"] for r in known) / n,
                caidi_repair_only=float(REPAIR_MIN), customers=n)
        return res
