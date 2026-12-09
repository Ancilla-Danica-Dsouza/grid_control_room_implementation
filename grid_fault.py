"""
Power Grid Fault Locator - simple terminal version (CA4 Data Structures)

Run with:  python power_grid_fault_locator.py

Concepts covered (CLO in brackets):
  Graph (adjacency list)            [CLO5]  grid of substations, feeders, tie lines
  DFS                               [CLO5]  fault isolation: find the outage area
  BFS                               [CLO5]  find the nearest tie line to reroute supply
  Binary Search Tree                [CLO5]  customer meter IDs
  Singly linked list                [CLO4]  outage history
  Doubly linked list                [CLO4]  switching history with undo / redo
  Circular linked list              [CLO4]  repair crew rotation
  Linear search, binary search      [CLO3]  customer lookup
  Bubble sort, insertion sort       [CLO3]  rank areas / outages
  Big-O notes and step counters     [CLO2]
  Need for data structures          [CLO1]  see the comments and menu option 11
"""

import random
import time

REPAIR_MIN = 120   # minutes to repair a fault by crew (simulated)
SWITCH_MIN = 5     # minutes to restore by closing a tie switch (simulated)


# ---------------------------------------------------------------------------
# Linked lists (CLO4)
# ---------------------------------------------------------------------------
class SNode:
    def __init__(self, data):
        self.data = data
        self.next = None


class SinglyLinkedList:
    """Outage history. Append at the tail is O(1) because we keep a tail pointer."""

    def __init__(self):
        self.head = None
        self.tail = None
        self.size = 0

    def append(self, data):
        node = SNode(data)
        if self.head is None:
            self.head = self.tail = node
        else:
            self.tail.next = node
            self.tail = node
        self.size += 1

    def __iter__(self):
        cur = self.head
        while cur:
            yield cur.data
            cur = cur.next


class DNode:
    def __init__(self, data):
        self.data = data
        self.prev = None
        self.next = None


class DoublyLinkedList:
    """Switching history. 'current' points at the last action that is applied,
    so we can move backwards (undo) and forwards (redo) in O(1)."""

    def __init__(self):
        self.head = None
        self.tail = None
        self.current = None

    def append(self, data):
        # a new action after an undo throws away the old "redo" part
        if self.current is None:
            self.head = self.tail = None
        else:
            self.current.next = None
            self.tail = self.current
        node = DNode(data)
        if self.tail is None:
            self.head = self.tail = node
        else:
            node.prev = self.tail
            self.tail.next = node
            self.tail = node
        self.current = node

    def undo(self):
        if self.current is None:
            return None
        action = self.current.data
        self.current = self.current.prev
        return action

    def redo(self):
        nxt = self.head if self.current is None else self.current.next
        if nxt is None:
            return None
        self.current = nxt
        return nxt.data

    def clear(self):
        self.head = self.tail = self.current = None

    def show(self):
        cur = self.head
        if cur is None:
            print("  (no switching actions yet)")
            return
        i = 1
        while cur:
            mark = "  <-- current" if cur is self.current else ""
            print(f"  {i}. {cur.data['text']}{mark}")
            cur = cur.next
            i += 1
        if self.current is None:
            print("  (all actions undone)")


class CircularLinkedList:
    """Repair crew rotation. The last node points back to the first one."""

    def __init__(self):
        self.current = None

    def add(self, data):
        node = SNode(data)
        if self.current is None:
            node.next = node
            self.current = node
        else:
            node.next = self.current.next
            self.current.next = node
            self.current = node   # new node becomes the end of the circle

    def next_item(self):
        # move forward one step and return that crew
        self.current = self.current.next
        return self.current.data


# ---------------------------------------------------------------------------
# Binary search tree (CLO5) and searching (CLO3)
# ---------------------------------------------------------------------------
class BSTNode:
    def __init__(self, key, value):
        self.key = key
        self.value = value
        self.left = None
        self.right = None


class BST:
    """Meter ID -> customer record. Average O(log n), worst case O(n) if skewed."""

    def __init__(self):
        self.root = None

    def insert(self, key, value):
        node = BSTNode(key, value)
        if self.root is None:
            self.root = node
            return
        cur = self.root
        while True:
            if key < cur.key:
                if cur.left is None:
                    cur.left = node
                    return
                cur = cur.left
            else:
                if cur.right is None:
                    cur.right = node
                    return
                cur = cur.right

    def search(self, key):
        cur, steps = self.root, 0
        while cur:
            steps += 1
            if key == cur.key:
                return cur.value, steps
            cur = cur.left if key < cur.key else cur.right
        return None, steps

    def inorder(self, node="root", out=None):
        if node == "root":
            node, out = self.root, []
        if node:
            self.inorder(node.left, out)
            out.append(node.key)
            self.inorder(node.right, out)
        return out

    def height(self, node="root"):
        if node == "root":
            node = self.root
        if node is None:
            return 0
        return 1 + max(self.height(node.left), self.height(node.right))


def linear_search(records, key):
    """O(n). Works on unsorted data."""
    steps = 0
    for rec in records:
        steps += 1
        if rec[0] == key:
            return rec, steps
    return None, steps


def binary_search(records, key):
    """O(log n). Data must be sorted by key."""
    lo, hi, steps = 0, len(records) - 1, 0
    while lo <= hi:
        steps += 1
        mid = (lo + hi) // 2
        if records[mid][0] == key:
            return records[mid], steps
        if records[mid][0] < key:
            lo = mid + 1
        else:
            hi = mid - 1
    return None, steps


# ---------------------------------------------------------------------------
# Sorting (CLO3). Both sort largest first and count comparisons.
# ---------------------------------------------------------------------------
def bubble_sort(items, key):
    """O(n^2) time, O(1) extra space."""
    a, comps = list(items), 0
    n = len(a)
    for i in range(n - 1):
        swapped = False
        for j in range(n - 1 - i):
            comps += 1
            if key(a[j]) < key(a[j + 1]):
                a[j], a[j + 1] = a[j + 1], a[j]
                swapped = True
        if not swapped:
            break
    return a, comps


def insertion_sort(items, key):
    """O(n^2) worst case, O(n) when nearly sorted."""
    a, comps = list(items), 0
    for i in range(1, len(a)):
        cur = a[i]
        j = i - 1
        while j >= 0:
            comps += 1
            if key(a[j]) < key(cur):
                a[j + 1] = a[j]
                j -= 1
            else:
                break
        a[j + 1] = cur
    return a, comps


# ---------------------------------------------------------------------------
# Grid as a graph (CLO5)
# ---------------------------------------------------------------------------
class Node:
    def __init__(self, nid, name, customers=0, priority=False, source=False):
        self.id = nid
        self.name = name
        self.customers = customers
        self.priority = priority
        self.source = source
        self.faulty = False


class Edge:
    def __init__(self, a, b, tie=False, capacity=0):
        self.a, self.b = a, b
        self.tie = tie                 # tie lines are normally open
        self.closed = not tie          # switch state
        self.faulty = False
        self.capacity = capacity       # customers a tie line can carry
        self.orig_closed = self.closed
        self.orig_capacity = capacity

    def label(self):
        return f"{self.a}-{self.b}"

    def other(self, nid):
        return self.b if nid == self.a else self.a


class Grid:
    def __init__(self):
        self.nodes = {}
        self.edges = []
        self.adj = {}          # adjacency list: node id -> list of edges
        self.source_id = None

    def add_node(self, node):
        self.nodes[node.id] = node
        self.adj[node.id] = []
        if node.source:
            self.source_id = node.id

    def add_edge(self, edge):
        self.edges.append(edge)
        self.adj[edge.a].append(edge)
        self.adj[edge.b].append(edge)

    def usable(self, edge):
        return edge.closed and not edge.faulty

    def dfs_live(self):
        """DFS from the source over closed, healthy lines: nodes that have power."""
        live, stack = set(), [self.source_id]
        while stack:
            n = stack.pop()
            if n in live or self.nodes[n].faulty:
                continue
            live.add(n)
            for e in self.adj[n]:
                if self.usable(e):
                    stack.append(e.other(n))
        return live

    def dfs_collect(self, start, live):
        """DFS from a start node: every node in that outage area."""
        seen, stack = set(), [start]
        while stack:
            n = stack.pop()
            if n in seen or n in live:
                continue
            seen.add(n)
            for e in self.adj[n]:
                if self.usable(e):
                    stack.append(e.other(n))
        return seen

    def bfs_find_tie(self, start, area, load, live):
        """BFS through the outage area, nearest nodes first. Returns the first
        open tie line that reaches a live node and has enough capacity."""
        queue, i, seen = [(start, 0)], 0, {start}   # list used as a queue
        while i < len(queue):
            n, depth = queue[i]
            i += 1
            for e in self.adj[n]:
                if e.tie and not e.closed and not e.faulty:
                    far = e.other(n)
                    if far in live and e.capacity >= load:
                        return e, n, depth
                if self.usable(e):
                    nxt = e.other(n)
                    if nxt in area and nxt not in seen:
                        seen.add(nxt)
                        queue.append((nxt, depth + 1))
        return None

    def reset(self):
        for n in self.nodes.values():
            n.faulty = False
        for e in self.edges:
            e.faulty = False
            e.closed = e.orig_closed
            e.capacity = e.orig_capacity

    def total_customers(self):
        return sum(n.customers for n in self.nodes.values())


def build_sample_grid():
    g = Grid()
    g.add_node(Node("S", "Main Substation", source=True))
    g.add_node(Node("T1", "North Transformer"))
    g.add_node(Node("N1", "North-1", 120))
    g.add_node(Node("N2", "North-2 (Hospital)", 200, priority=True))
    g.add_node(Node("N3", "North-3", 150))
    g.add_node(Node("T2", "South Transformer"))
    g.add_node(Node("S1", "South-1", 180))
    g.add_node(Node("S2", "South-2", 100))
    for a, b in [("S", "T1"), ("T1", "N1"), ("N1", "N2"), ("N2", "N3"),
                 ("S", "T2"), ("T2", "S1"), ("S1", "S2")]:
        g.add_edge(Edge(a, b))
    g.add_edge(Edge("N3", "S2", tie=True, capacity=500))
    g.add_edge(Edge("N1", "S1", tie=True, capacity=300))
    return g


# ---------------------------------------------------------------------------
# The application
# ---------------------------------------------------------------------------
class App:
    def __init__(self):
        self.grid = build_sample_grid()
        self.outages = SinglyLinkedList()      # outage history
        self.switching = DoublyLinkedList()    # switching history (undo / redo)
        self.crews = CircularLinkedList()      # repair crew rotation
        for c in ["Crew Alpha", "Crew Bravo", "Crew Charlie"]:
            self.crews.add(c)
        self.event_count = 0
        self.build_customers()

    def build_customers(self):
        """Sample meters (3 per area). Kept in a sorted list and in a BST."""
        records = []
        i = 0
        for n in self.grid.nodes.values():
            if n.customers > 0:
                for k in range(3):
                    mid = 1000 + i * 10 + k
                    records.append((mid, n.id, f"Customer {mid}"))
                i += 1
        self.records_sorted = sorted(records)
        self.records_unsorted = records[:]
        random.seed(1)
        shuffled = records[:]
        random.shuffle(shuffled)   # inserting sorted keys would make a skewed tree
        self.bst = BST()
        for r in shuffled:
            self.bst.insert(r[0], r)

    # ---- switching helper ----
    def set_switch(self, edge, closed, why):
        before = edge.closed
        edge.closed = closed
        verb = "CLOSE" if closed else "OPEN"
        self.switching.append({"edge": edge, "before": before, "after": closed,
                               "text": f"{verb} switch {edge.label()} ({why})"})

    # ---- display ----
    def show_grid(self):
        g = self.grid
        live = g.dfs_live()
        print("\nNODES")
        for n in g.nodes.values():
            if n.faulty:
                status = "FAULTY"
            elif n.id in live:
                status = "LIVE"
            else:
                status = "OUTAGE"
            print(f"  {n.id:<3} {n.name:<22} customers={n.customers:<4} {status}")
        print("LINES")
        for e in g.edges:
            kind = "tie   " if e.tie else "feeder"
            sw = "CLOSED" if e.closed else "OPEN"
            extra = f" spare capacity={e.capacity}" if e.tie else ""
            fault = "  FAULT" if e.faulty else ""
            print(f"  {e.label():<7} {kind} switch={sw}{extra}{fault}")

    # ---- fault handling ----
    def choose_edge(self):
        for i, e in enumerate(self.grid.edges, 1):
            kind = "tie" if e.tie else "feeder"
            print(f"  {i}. {e.label()} ({kind})")
        try:
            return self.grid.edges[int(input("Choose line number: ")) - 1]
        except (ValueError, IndexError):
            print("Invalid choice.")
            return None

    def choose_node(self):
        ids = [n.id for n in self.grid.nodes.values() if not n.source]
        print("  Nodes:", ", ".join(ids))
        nid = input("Node ID to fail: ").strip().upper()
        if nid not in ids:
            print("Invalid node (the main source cannot be failed here).")
            return None
        return self.grid.nodes[nid]

    def fault_line(self):
        e = self.choose_edge()
        if e is None or e.faulty:
            return
        e.faulty = True
        if e.closed:
            self.set_switch(e, False, "isolate fault")
        self.process_fault(f"line {e.label()}", [e])

    def fault_node(self):
        n = self.choose_node()
        if n is None or n.faulty:
            return
        n.faulty = True
        hit = []
        for e in self.grid.adj[n.id]:
            if not e.faulty:
                e.faulty = True
                hit.append(e)
                if e.closed:
                    self.set_switch(e, False, "isolate fault")
        self.process_fault(f"node {n.id}", hit)

    def process_fault(self, where, faulty_edges):
        g = self.grid
        live = g.dfs_live()
        # start points: ends of the faulty lines that lost power
        starts = []
        for e in faulty_edges:
            for end in (e.a, e.b):
                if end not in live and end not in starts:
                    starts.append(end)
        # DFS finds each separate outage area
        areas, covered = [], set()
        for s in starts:
            if s in covered:
                continue
            area = g.dfs_collect(s, live)
            covered |= area
            cust = sum(g.nodes[x].customers for x in area)
            prio = any(g.nodes[x].priority for x in area)
            has_fault = any(g.nodes[x].faulty for x in area)
            areas.append({"start": s, "nodes": area, "customers": cust,
                          "priority": prio, "has_fault": has_fault})
        crew = self.crews.next_item()
        print(f"\nFault on {where}. {crew} dispatched.")
        affected = sum(a["customers"] for a in areas)
        if not areas or affected == 0 and not any(a["has_fault"] for a in areas):
            print("No customers lost power (a backup line or an unused tie failed).")
            return
        print(f"DFS found {len(areas)} outage area(s), {affected} customers without power.")

        # insertion sort: priority areas first, then larger areas
        areas, _ = insertion_sort(areas, key=lambda a: (a["priority"], a["customers"]))

        for a in areas:
            names = ", ".join(sorted(a["nodes"]))
            tag = " [PRIORITY]" if a["priority"] else ""
            print(f"\nArea: {names}  customers={a['customers']}{tag}")
            result = None
            if not a["has_fault"]:
                result = g.bfs_find_tie(a["start"], a["nodes"], a["customers"], live)
            if result:
                tie, at_node, depth = result
                tie.capacity -= a["customers"]
                self.set_switch(tie, True, "reroute supply")
                live |= a["nodes"]
                minutes, how = SWITCH_MIN, f"rerouted via tie {tie.label()}"
                print(f"  BFS found tie {tie.label()} {depth} step(s) from the fault; "
                      f"supply restored in {minutes} min.")
            else:
                minutes, how = REPAIR_MIN, f"waiting for {crew}"
                reason = "faulty equipment in this area" if a["has_fault"] else "no tie line with enough capacity"
                print(f"  Cannot reroute ({reason}). Restoration needs repair ({minutes} min).")
            self.event_count += 1
            self.outages.append({
                "id": self.event_count, "time": time.strftime("%H:%M:%S"),
                "where": where, "areas": names, "customers": a["customers"],
                "how": how, "minutes": minutes, "crew": crew})

    def repair_all(self):
        self.grid.reset()
        self.switching.clear()
        print("All faults repaired, switches back to normal. Switching history cleared.")

    # ---- reports and tools ----
    def show_outages(self):
        print("\nOUTAGE HISTORY (singly linked list)")
        if self.outages.size == 0:
            print("  (no outages yet)")
        for e in self.outages:
            print(f"  #{e['id']} {e['time']} {e['where']}: areas {e['areas']}, "
                  f"{e['customers']} customers, {e['how']}, {e['minutes']} min")

    def switching_menu(self):
        while True:
            print("\nSWITCHING HISTORY (doubly linked list)")
            self.switching.show()
            c = input("[u]ndo  [r]edo  [b]ack: ").strip().lower()
            if c == "u":
                a = self.switching.undo()
                if a:
                    a["edge"].closed = a["before"]
                    print("Undone:", a["text"])
                else:
                    print("Nothing to undo.")
            elif c == "r":
                a = self.switching.redo()
                if a:
                    a["edge"].closed = a["after"]
                    print("Redone:", a["text"])
                else:
                    print("Nothing to redo.")
            else:
                return

    def lookup(self):
        try:
            mid = int(input("Meter ID (e.g. 1000, 1011, 1022): "))
        except ValueError:
            print("Enter a number.")
            return
        rec, s1 = linear_search(self.records_unsorted, mid)
        _, s2 = binary_search(self.records_sorted, mid)
        _, s3 = self.bst.search(mid)
        print(f"Linear search: {s1} steps | Binary search: {s2} steps | BST search: {s3} steps")
        if rec is None:
            print("Meter not found.")
            return
        live = self.grid.dfs_live()
        node = self.grid.nodes[rec[1]]
        status = "has power" if rec[1] in live else "is in an OUTAGE"
        print(f"{rec[2]} is in area {node.name}, which {status}.")
        print(f"(BST height = {self.bst.height()}, in-order IDs = {self.bst.inorder()})")

    def rank_areas(self):
        areas = [n for n in self.grid.nodes.values() if n.customers > 0]
        key = lambda n: (n.priority, n.customers)
        b, cb = bubble_sort(areas, key)
        i, ci = insertion_sort(areas, key)
        print("\nAreas ranked by priority then customers (largest first):")
        for n in b:
            print(f"  {n.name:<22} {n.customers}{'  [PRIORITY]' if n.priority else ''}")
        print(f"Small list: bubble sort {cb} comparisons, insertion sort {ci} comparisons")
        nums = [random.randint(1, 100000) for _ in range(1500)]
        t0 = time.perf_counter()
        _, c1 = bubble_sort(nums, key=lambda x: x)
        t1 = time.perf_counter()
        _, c2 = insertion_sort(nums, key=lambda x: x)
        t2 = time.perf_counter()
        print(f"1500 random numbers: bubble {c1} comparisons ({t1 - t0:.3f}s), "
              f"insertion {c2} comparisons ({t2 - t1:.3f}s)")

    def report(self):
        total = self.grid.total_customers()
        print("\nRELIABILITY REPORT (simulated, IEEE 1366 style)")
        if self.outages.size == 0:
            print("  No outages recorded yet.")
            return
        sum_n = sum(e["customers"] for e in self.outages)
        cmi = sum(e["customers"] * e["minutes"] for e in self.outages)
        cmi_manual = sum(e["customers"] * REPAIR_MIN for e in self.outages)
        print(f"  Total customers served: {total}")
        print(f"  Customer interruptions: {sum_n}")
        print(f"  With rerouting   : SAIFI={sum_n / total:.3f}  SAIDI={cmi / total:.1f} min  "
              f"CAIDI={cmi / sum_n:.1f} min")
        print(f"  Repair only      : SAIFI={sum_n / total:.3f}  SAIDI={cmi_manual / total:.1f} min  "
              f"CAIDI={cmi_manual / sum_n:.1f} min")
        saved = cmi_manual - cmi
        print(f"  Customer-minutes saved by rerouting: {saved}")

    @staticmethod
    def about():
        print("""
WHY DATA STRUCTURES (CLO1) AND COMPLEXITY (CLO2)
  Graph (adjacency list)  lines and switches have no fixed order; V+E memory
  DFS / BFS               O(V+E) time, O(V) space: outage area and nearest tie
  Singly linked list      outage log grows with no fixed size; append O(1)
  Doubly linked list      undo/redo one step at a time in O(1)
  Circular linked list    crew rotation never ends; next crew in O(1)
  BST                     insert/search O(log n) average, O(n) worst if skewed
  Linear search           O(n)        Binary search  O(log n) on sorted data
  Bubble / insertion sort O(n^2) time, O(1) extra space
An array would need a fixed size and costly shifting for logs and undo, and
could not store connections between substations at all.""")

    def run(self):
        menu = """
=== POWER GRID FAULT LOCATOR ===
 1  Show grid status
 2  Fault on a line
 3  Fault on a node (substation / transformer)
 4  Outage history (singly linked list)
 5  Switching history, undo / redo (doubly linked list)
 6  Customer lookup (linear vs binary vs BST)
 7  Rank areas: bubble vs insertion sort
 8  Reliability report (SAIFI, SAIDI, CAIDI)
 9  Repair all and reset grid
10  Show next repair crew in rotation (circular list)
11  Why data structures + complexity summary
 0  Exit"""
        while True:
            print(menu)
            c = input("Choice: ").strip()
            if c == "1":
                self.show_grid()
            elif c == "2":
                self.fault_line()
            elif c == "3":
                self.fault_node()
            elif c == "4":
                self.show_outages()
            elif c == "5":
                self.switching_menu()
            elif c == "6":
                self.lookup()
            elif c == "7":
                self.rank_areas()
            elif c == "8":
                self.report()
            elif c == "9":
                self.repair_all()
            elif c == "10":
                print("Next crew:", self.crews.next_item())
            elif c == "11":
                self.about()
            elif c == "0":
                print("Goodbye.")
                break
            else:
                print("Invalid choice.")


if __name__ == "__main__":
    App().run()