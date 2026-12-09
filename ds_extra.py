"""
ds_extra.py - extra data structures added on top of the CA4 project.
The original grid_fault.py is NOT changed; these classes are built on its linked lists.

  MinHeap       priority queue      alerts wait here, hospital / biggest outage first;
                                    also drives Dijkstra
  HashTable     separate chaining   login accounts, customer contacts, alert index
  LinkedQueue   FIFO queue          notification outbox (email / SMS / Telegram)
  Trie          prefix tree         search an area by the first letters of its name
  AuditChain    hash-chained list   tamper-evident log of every action (SHA-256)
"""
from __future__ import annotations

import hashlib
import time

from grid_fault import SinglyLinkedList, SNode


# ---------------------------------------------------------------------------
# Binary min-heap (priority queue)
# ---------------------------------------------------------------------------
class MinHeap:
    """Array-based binary heap. push and pop are O(log n), peek is O(1).
    Entries are (key, sequence, item). The sequence number keeps equal keys
    in first-in first-out order and means items are never compared."""

    def __init__(self):
        self.a = []
        self._seq = 0
        self.ops = 0          # sift steps, shown in the lab page

    def __len__(self):
        return len(self.a)

    def push(self, key, item):
        self._seq += 1
        self.a.append((key, self._seq, item))
        i = len(self.a) - 1
        while i > 0:
            p = (i - 1) // 2
            self.ops += 1
            if self.a[i][:2] < self.a[p][:2]:
                self.a[i], self.a[p] = self.a[p], self.a[i]
                i = p
            else:
                break

    def peek(self):
        return (self.a[0][0], self.a[0][2]) if self.a else None

    def pop(self):
        if not self.a:
            return None
        top = self.a[0]
        last = self.a.pop()
        if self.a:
            self.a[0] = last
            i, n = 0, len(self.a)
            while True:
                l, r, s = 2 * i + 1, 2 * i + 2, i
                if l < n and self.a[l][:2] < self.a[s][:2]:
                    s = l
                if r < n and self.a[r][:2] < self.a[s][:2]:
                    s = r
                self.ops += 1
                if s == i:
                    break
                self.a[i], self.a[s] = self.a[s], self.a[i]
                i = s
        return top[0], top[2]

    def array_view(self):
        """The raw heap array (index order), for the lab page."""
        return [(e[0], e[2]) for e in self.a]

    def drain_copy(self):
        """All items in priority order without touching this heap (heap sort on a copy)."""
        h = MinHeap()
        h.a = list(self.a)
        out = []
        while len(h):
            out.append(h.pop())
        return out


# ---------------------------------------------------------------------------
# Hash table with separate chaining
# ---------------------------------------------------------------------------
class HashTable:
    """put / get / delete are O(1) on average. The table doubles when the
    load factor passes 0.75, so chains stay short."""

    def __init__(self, size=8):
        self.size = size
        self.buckets = [[] for _ in range(size)]
        self.count = 0
        self.resizes = 0

    @staticmethod
    def _hash(key, size):
        h = 5381                                   # djb2 string hash
        for ch in str(key):
            h = (h * 33 + ord(ch)) & 0xFFFFFFFF
        return h % size

    def put(self, key, value):
        b = self.buckets[self._hash(key, self.size)]
        for pair in b:
            if pair[0] == key:
                pair[1] = value
                return
        b.append([key, value])
        self.count += 1
        if self.count / self.size > 0.75:
            self._resize()

    def lookup(self, key):
        """Returns (value, probes) so the number of comparisons can be shown."""
        probes = 0
        for pair in self.buckets[self._hash(key, self.size)]:
            probes += 1
            if pair[0] == key:
                return pair[1], probes
        return None, probes

    def get(self, key, default=None):
        v, _ = self.lookup(key)
        return default if v is None else v

    def delete(self, key):
        b = self.buckets[self._hash(key, self.size)]
        for i, pair in enumerate(b):
            if pair[0] == key:
                del b[i]
                self.count -= 1
                return True
        return False

    def items(self):
        for b in self.buckets:
            for k, v in b:
                yield k, v

    def load_factor(self):
        return self.count / self.size

    def bucket_view(self):
        return [(i, [k for k, _ in b]) for i, b in enumerate(self.buckets)]

    def _resize(self):
        old = list(self.items())
        self.size *= 2
        self.buckets = [[] for _ in range(self.size)]
        self.count = 0
        self.resizes += 1
        for k, v in old:
            self.put(k, v)


# ---------------------------------------------------------------------------
# FIFO queue on a linked list
# ---------------------------------------------------------------------------
class LinkedQueue:
    """enqueue at the tail, dequeue from the head, both O(1)."""

    def __init__(self):
        self.head = None
        self.tail = None
        self.size = 0

    def enqueue(self, data):
        node = SNode(data)
        if self.tail is None:
            self.head = self.tail = node
        else:
            self.tail.next = node
            self.tail = node
        self.size += 1

    def dequeue(self):
        if self.head is None:
            return None
        node = self.head
        self.head = node.next
        if self.head is None:
            self.tail = None
        self.size -= 1
        return node.data

    def __iter__(self):
        cur = self.head
        while cur:
            yield cur.data
            cur = cur.next


# ---------------------------------------------------------------------------
# Trie (prefix tree)
# ---------------------------------------------------------------------------
class TrieNode:
    def __init__(self):
        self.children = {}
        self.values = []


class Trie:
    """Insert and prefix search cost O(L) for a word of length L,
    no matter how many words are stored."""

    def __init__(self):
        self.root = TrieNode()
        self.words = 0

    def insert(self, word, value):
        cur = self.root
        for ch in word.lower():
            cur = cur.children.setdefault(ch, TrieNode())
        if value not in cur.values:
            cur.values.append(value)
        self.words += 1

    def search_prefix(self, prefix):
        """Returns (values under that prefix, characters walked)."""
        cur, steps = self.root, 0
        for ch in prefix.lower():
            steps += 1
            if ch not in cur.children:
                return [], steps
            cur = cur.children[ch]
        out, stack = [], [cur]
        while stack:
            n = stack.pop()
            for v in n.values:
                if v not in out:
                    out.append(v)
            stack.extend(n.children.values())
        return out, steps


# ---------------------------------------------------------------------------
# Hash-chained audit log (built on the singly linked list from grid_fault.py)
# ---------------------------------------------------------------------------
class AuditChain:
    """Every entry stores the SHA-256 of the entry before it, so changing any
    old entry breaks every hash after it. verify() walks the list in O(n)."""

    GENESIS = "0" * 64

    def __init__(self):
        self.list = SinglyLinkedList()

    @staticmethod
    def _digest(prev, index, ts, actor, action, detail):
        raw = f"{prev}|{index}|{ts}|{actor}|{action}|{detail}"
        return hashlib.sha256(raw.encode()).hexdigest()

    def add(self, actor, action, detail=""):
        prev = self.list.tail.data["hash"] if self.list.tail else self.GENESIS
        index = self.list.size + 1
        ts = time.strftime("%H:%M:%S")
        self.list.append({"index": index, "time": ts, "actor": actor, "action": action,
                          "detail": detail, "prev": prev,
                          "hash": self._digest(prev, index, ts, actor, action, detail)})

    def entries(self):
        return list(self.list)

    def verify(self):
        """Returns (True, None) or (False, index of the first broken entry)."""
        prev = self.GENESIS
        for e in self.list:
            expect = self._digest(prev, e["index"], e["time"], e["actor"], e["action"], e["detail"])
            if e["prev"] != prev or e["hash"] != expect:
                return False, e["index"]
            prev = e["hash"]
        return True, None

    def tamper(self, index, new_detail):
        """Demo only: edit an old entry without fixing the hashes."""
        for e in self.list:
            if e["index"] == index:
                e["detail"] = new_detail
                return True
        return False
