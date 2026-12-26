"""The seeded simulation: the relay code of relay.py, driven by a pretend clock.

Every node has one processor with one line of waiting bundles. Each step costs its measured time (costs.py) multiplied by
the node's factor. Links open and close by the timetable. There is no real time and no network here, and all times are
whole microseconds, so a run is repeatable to the last bundle.
"""
import heapq
from collections import Counter, defaultdict

from . import relay
from .relay import SECOND, AccountingError, Arrival


class Simulation:
    def __init__(self, nodes, contacts, costs, factors):
        self.nodes, self.contacts, self.costs, self.factors = {n.name: n for n in nodes}, contacts, costs, factors
        self.events, self.count, self.now = [], 0, 0
        self.open, self.sending, self.in_flight = {}, set(), 0
        self.fates, self.arrived = Counter(), defaultdict(list)     # (label, node, fate) and {id: [arrival times]}
        self.busy = Counter()                                       # nanoseconds of processor time: (node, label)
        self.outside = 0                                            # bundles put in by the overload generator
        for n in nodes:
            n.watch = self._watch
        for c in contacts:
            self.at(c.start, self._open, c)

    def _watch(self, node, fate, a):
        self.fates[getattr(a, "label", None), node, fate] += 1
        if fate == "delivered":
            self.arrived[a.id].append(self.now)

    def at(self, time, what, *args):
        self.count += 1
        heapq.heappush(self.events, (time, self.count, what, args))

    def run(self):
        events, pop = self.events, heapq.heappop
        while events:
            self.now, _, what, args = pop(events)
            what(*args)
        return self

    # --- links ---

    def _open(self, c):
        for x, y in ((c.a, c.b), (c.b, c.a)):
            self.nodes[x].tidy(self.now)
            self.open[x, y] = c
            self._send(x, y)
        self.at(c.end, self._close, c)

    def _close(self, c):
        for link in ((c.a, c.b), (c.b, c.a)):
            if self.open.get(link) is c:
                del self.open[link]

    def _send(self, x, y):
        """Put the next bundle on the link from x to y, if the link is open and free."""
        c = self.open.get((x, y))
        if c is None or (x, y) in self.sending:
            return
        a = self.nodes[x].next_for(y, self.now, (c.end - self.now) * c.rate // SECOND - 1)
        if a is not None:
            self.sending.add((x, y))
            self.in_flight += 1
            self.at(self.now + a.size * SECOND // c.rate + 1, self._sent, x, y, c, a)

    def _sent(self, x, y, c, a):
        self.sending.discard((x, y))
        self.at(self.now + c.delay, self._land, y, self.nodes[x].work.crossing(a))
        self._send(x, y)

    def _land(self, y, a):
        self.in_flight -= 1
        self.arrive(y, a)

    # --- processors ---

    def arrive(self, name, a):
        node = self.nodes[name]
        node.arrive(a, self.now)
        if node.current is None:
            self._begin(node)

    def _begin(self, node):
        step = node.start(self.now)
        if step:
            size, ran = step
            cost = self.costs.total(ran, size) * self.factors[node.name]
            self.busy[node.name, node.current[0].label] += cost
            self.at(self.now + max(1, cost // 1000), self._end, node)

    def _end(self, node):
        node.finish(self.now)
        self._begin(node)
        self.wake(node)

    def wake(self, node):
        """Something may have been stored: use any open link."""
        for x, y in list(self.open):
            if x == node.name:
                self._send(x, y)

    # --- the accounts ---

    def check_accounts(self):
        """Every node's ledger, and then the network as a whole."""
        for n in self.nodes.values():
            n.ledger.check(n.still_here)
        # What was made is counted where it was made, not from the ledgers. Otherwise this check could never fail: a
        # bundle that vanished between two nodes would be missing on both sides.
        made = self.outside + sum(n.made for n in self.nodes.values())
        gone = sum(n.ledger.delivered + sum(n.ledger.dropped.values()) + n.still_here for n in self.nodes.values()) + self.in_flight
        if made != gone:
            raise AccountingError(f"{made} bundles were made and {gone} are accounted for")
        return {name: n.ledger.as_dict(n.still_here) for name, n in self.nodes.items()}


class Recorded:
    """The same methods as work.Real, for simulations with hundreds of thousands of bundles.

    Nothing here does cryptography. The verdict on every kind of bundle was recorded from real bundles of that kind, and
    the time comes from the measured costs. tests/test_simulation.py runs the same small network both ways and requires
    identical results, and every big run rechecks a sample of its bundles for real (experiments/overload.py).
    """

    def __init__(self, name, sizes, pool=None):
        self.name, self.sizes, self.pool, self.opened, self.on_keys = name, sizes, pool, [], lambda now: None

    def read(self, a):
        return a

    def tag(self, a):
        return a.tag_verdict

    def signature(self, a):
        return a.signature_verdict

    def crossing(self, a):
        return a

    def forward(self, a, hop):
        kind, payload, extra = a.extra
        return Arrival(self.sizes[kind, payload] - 2 * (self.name == "rover"), id=a.id, source=a.source, dest=a.dest,
                       neighbour=self.name, priority=a.priority, expires=a.expires, hops_left=a.hops_left - 1,
                       signature_verdict=a.signature_verdict, extra=a.extra, label=a.label)

    def make(self, m, dest, lock):
        name, _, key_class = lock
        return Arrival(0, id=(self.name, m.created // 1000, m.number), source=self.name, dest=dest, neighbour=self.name,
                       priority=m.priority, expires=m.created // 1000 * 1000 + m.lifetime // 1000 * 1000, hops_left=9,
                       extra=("message", m.payload, (name, key_class)), label=m.label)

    def make_batch(self, count, number, now, lifetime):
        names = [(number, i) for i in range(count)]
        return Arrival(0, id=(self.name, now // 1000, number), source=self.name, dest="ground", neighbour=self.name,
                       priority=2, expires=now // 1000 * 1000 + lifetime // 1000 * 1000, hops_left=9,
                       extra=("keys", count, names), label="keys")

    def deliver(self, a, now):
        kind, _, extra = a.extra
        if self.pool is not None:
            self.pool.add(("backup", None), [(name, None) for name in extra])
            self.on_keys(now)
        else:
            self.opened.append((a.id, a.extra[1], extra[1], now))
        return None
