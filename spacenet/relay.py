"""What a node does with every bundle that arrives: a row of checks, a store, and a count of every fate.

Nothing in this file knows the real time or the network. The caller says what time it is, in microseconds. So the
same code runs in the seeded simulation (sim.py) and in the containers (live.py).
"""
from collections import Counter, deque
from typing import NamedTuple

# The orders that are compared. Reading the bundle always comes first: a relay needs the destination.
ORDERS = {
    "checks off": (),
    "signature first": ("signature", "basic", "tag"),
    "signature last": ("basic", "tag", "signature"),
    "signature last, allowances": ("basic", "tag", "allowance", "signature"),
}
SECOND = 1_000_000

QUEUE_FULL, MALFORMED, TOO_LARGE, EXPIRED = "input queue full", "malformed", "too large", "lifetime over"
HOPS, DUPLICATE, BAD_TAG, OVER_ALLOWANCE = "too many hops", "duplicate", "bad neighbour tag", "over its allowance"
BAD_SIGNATURE, STORE_FULL, NO_ROUTE = "bad signature", "store full", "no route"
NO_KEY, KEY_USED, CANNOT_OPEN = "no one-time key in time", "one-time key used or unknown", "cannot decrypt"
REASONS = (QUEUE_FULL, MALFORMED, TOO_LARGE, EXPIRED, HOPS, DUPLICATE, BAD_TAG, OVER_ALLOWANCE, BAD_SIGNATURE,
           STORE_FULL, NO_ROUTE, NO_KEY, KEY_USED, CANNOT_OPEN)


class AccountingError(AssertionError):
    pass


class Arrival:
    """One bundle, with the few facts that the cheap checks need."""
    __slots__ = ("size", "fault", "id", "source", "dest", "neighbour", "priority", "expires", "hops_left", "wire", "bundle",
                 "tag_verdict", "signature_verdict", "extra", "label")

    def __init__(self, size, fault=None, id=None, source=None, dest=None, neighbour=None, priority=0, expires=0, hops_left=1,
                 wire=None, bundle=None, tag_verdict=None, signature_verdict=None, extra=None, label=None):
        self.size, self.fault, self.id, self.source, self.dest = size, fault, id, source, dest
        self.neighbour, self.priority, self.expires, self.hops_left = neighbour, priority, expires, hops_left
        self.wire, self.bundle = wire, bundle  # the bytes, and the same thing decoded (real cryptography only)
        self.tag_verdict, self.signature_verdict, self.extra = tag_verdict, signature_verdict, extra  # recorded verdicts only
        self.label = label  # only for the statistics of a simulation: no check may look at it


class Ledger:
    """received = passed on + delivered + dropped (each with a reason) + still here. Checked after every run."""

    def __init__(self):
        self.received = self.passed_on = self.delivered = 0
        self.dropped = Counter()

    def missing(self, still_here):
        return self.received - self.passed_on - self.delivered - sum(self.dropped.values()) - still_here

    def check(self, still_here):
        unknown = set(self.dropped) - set(REASONS)
        if unknown:
            raise AccountingError(f"drops without a known reason: {sorted(unknown)}")
        if self.missing(still_here):
            raise AccountingError(f"{self.missing(still_here)} bundles are not accounted for")

    def as_dict(self, still_here):
        return {"received": self.received, "passed on": self.passed_on, "delivered": self.delivered,
                "dropped": dict(sorted(self.dropped.items())), "still here": still_here}


class Allowance:
    """A bucket of tokens for each sender: `rate` bundles a second in the long run, `burst` at once.

    The key matters. A source address is only a claim until the signature is checked, so counting by source alone lets a
    bad neighbour use up somebody else's allowance. Counting by (neighbour, source) doesn't: the tag has shown who the
    neighbour is.
    """

    def __init__(self, rate, burst, by_neighbour=True):
        self.rate, self.full, self.by_neighbour, self.buckets = rate, burst * SECOND, by_neighbour, {}

    def take(self, a, now):
        key = (a.neighbour, a.source) if self.by_neighbour else a.source
        tokens, last = self.buckets.get(key, (self.full, now))
        tokens = min(self.full, tokens + (now - last) * self.rate)  # whole numbers, so every computer agrees
        ok = tokens >= SECOND
        self.buckets[key] = (tokens - SECOND if ok else tokens, now)
        return ok


class Store:
    """Bundles waiting for a link. The most important leave first. When it is full, the least important go."""

    def __init__(self, limit):
        self.limit, self.used, self.waiting = limit, 0, {}

    def __len__(self):
        return sum(len(line) for lines in self.waiting.values() for line in lines)

    def add(self, a, hop):
        """Returns the bundles that had to go to make room. That can be the new one."""
        lost = []
        while self.used + a.size > self.limit:
            victims = [lines[p] for p in range(a.priority) for lines in self.waiting.values() if lines[p]]
            if not victims:
                return [*lost, a]  # everything here is at least as important
            lost.append(victims[0].pop())
            self.used -= lost[-1].size
        self.waiting.setdefault(hop, (deque(), deque(), deque()))[a.priority].append(a)
        self.used += a.size
        return lost

    def first(self, hop):
        for line in reversed(self.waiting.get(hop, ())):
            if line:
                return line[0]
        return None

    def take(self, hop):
        a = self.first(hop)
        self.waiting[hop][a.priority].popleft()
        self.used -= a.size
        return a

    def expire(self, now):
        """Take out and return everything whose lifetime is over."""
        lost = []
        for lines in self.waiting.values():
            for line in lines:
                keep = [a for a in line if a.expires > now]
                if len(keep) < len(line):
                    lost += [a for a in line if a.expires <= now]
                    line.clear()
                    line.extend(keep)
        self.used -= sum(a.size for a in lost)
        return lost


class Node:
    """A ground station, a relay or a rover.

    `work` does the parts that touch a bundle's contents: read, tag, signature, forward and deliver. It is either real
    cryptography (work.Real) or the recorded verdicts of the big simulation (work.Recorded).
    """

    def __init__(self, name, work, order, routes, allowance=None, queue_limit=200, store_limit=32_000_000,
                 max_size=1_500_000, max_lifetime=30 * 86400 * SECOND):
        self.name, self.work, self.order, self.routes, self.allowance = name, work, order, routes, allowance
        self.queue_limit, self.max_size, self.max_lifetime = queue_limit, max_size, max_lifetime
        self.queue, self.store, self.seen, self.ledger = deque(), Store(store_limit), {}, Ledger()
        self.current = None   # the bundle being checked, and what will happen to it
        self.made = 0         # bundles that began their journey here
        self.watch = None     # called as watch(node name, fate, bundle), for statistics
        self.stages = {"basic": self._basic, "tag": self._tag, "allowance": self._allowance, "signature": self._signature}

    # --- the checks: each returns a reason to drop the bundle, or None ---

    def _basic(self, a, now):
        """Size, lifetime, hops and duplicates."""
        if a.size > self.max_size:
            return TOO_LARGE
        if not now < a.expires <= now + self.max_lifetime:
            return EXPIRED
        if a.hops_left <= 0:
            return HOPS
        # An id is remembered only after every check has passed. Otherwise a forged bundle with the id of a real one
        # would make the relay refuse the real one.
        return DUPLICATE if a.id in self.seen else None

    def _tag(self, a, now):
        return self.work.tag(a)

    def _allowance(self, a, now):
        return None if self.allowance.take(a, now) else OVER_ALLOWANCE

    def _signature(self, a, now):
        return self.work.signature(a)

    # --- the life of a bundle at this node ---

    def arrive(self, item, now):
        self.ledger.received += 1
        if len(self.queue) >= self.queue_limit:
            self._drop(item, QUEUE_FULL)
        else:
            self.queue.append(item)

    def start(self, now):
        """Take the next bundle and check it. Returns (size, names of the steps that ran), or None if there is none."""
        if not self.queue:
            return None
        a = self.work.read(self.queue.popleft())
        reason, ran = a.fault, ["read"]
        if reason is None:
            for stage in self.order:
                ran.append(stage)
                reason = self.stages[stage](a, now)
                if reason is not None:
                    break
            else:
                if a.dest == self.name:
                    ran.append("deliver")
                    reason = self.work.deliver(a, now)
                elif a.dest in self.routes:
                    ran.append("forward")
                else:
                    reason = NO_ROUTE
        self.current = a, reason
        return a.size, ran

    def finish(self, now):
        """The time for the checks has passed: now the bundle is stored, delivered or dropped."""
        (a, reason), self.current = self.current, None
        if reason is not None:
            self._drop(a, reason)
            return
        self.seen[a.id] = a.expires
        if a.dest == self.name:
            self.ledger.delivered += 1
            if self.watch:
                self.watch(self.name, "delivered", a)
        else:
            self.keep(a, now)

    def keep(self, a, now):
        hop = self.routes[a.dest]
        for lost in self.store.add(self.work.forward(a, hop), hop):
            self._drop(lost, STORE_FULL)

    def launch(self, a, now):
        """A bundle that starts its journey here (already counted as received)."""
        self.seen[a.id] = a.expires
        self.keep(a, now)

    def next_for(self, hop, now, room):
        """The next bundle for a neighbour whose link is open, if it still fits in the `room` bytes left."""
        while (a := self.store.first(hop)) is not None:
            if a.expires <= now:
                self._drop(self.store.take(hop), EXPIRED)
            elif a.size > room:
                return None
            else:
                self.ledger.passed_on += 1
                return self.store.take(hop)
        return None

    def tidy(self, now):
        """Forget what is out of date."""
        for a in self.store.expire(now):
            self._drop(a, EXPIRED)
        self.seen = {k: v for k, v in self.seen.items() if v > now}

    def _drop(self, a, reason):
        self.ledger.dropped[reason] += 1
        if self.watch:
            self.watch(self.name, reason, a)

    @property
    def still_here(self):
        return len(self.queue) + (self.current is not None) + len(self.store)


class Ground(Node):
    """The sender. It needs one of the rover's one-time keys for every message; the rule in its key pool says what
    happens when there is none."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.waiting, self.short_of_keys = [], 0

    def submit(self, m, now):
        self.ledger.received += 1
        self.made += 1
        m = m._replace(number=self.made)
        if not self._protect(m, now):
            self.short_of_keys += 1
            self.waiting.append(m)

    def _protect(self, m, now):
        key = self.work.pool.take(m.priority)
        if key is None:
            return False
        self.launch(self.work.make(m, "rover", key), now)
        return True

    def keys_arrived(self, now):
        """New one-time keys: the most important messages first, then the oldest."""
        self.give_up(now)
        self.waiting.sort(key=lambda m: (-m.priority, m.number))
        while self.waiting and self._protect(self.waiting[0], now):
            self.waiting.pop(0)

    def give_up(self, now):
        late = [m for m in self.waiting if m.created + m.lifetime <= now]
        self.waiting = [m for m in self.waiting if m.created + m.lifetime > now]
        for m in late:
            self._drop(m, NO_KEY)

    def tidy(self, now):
        super().tidy(now)
        self.give_up(now)

    @property
    def still_here(self):
        return super().still_here + len(self.waiting)


class Rover(Node):
    """The receiver. It sends batches of one-time keys ahead."""

    def send_keys(self, count, now, lifetime=30 * 86400 * SECOND):
        self.made += 1
        self.ledger.received += 1
        self.launch(self.work.make_batch(count, self.made, now, lifetime), now)


class Message(NamedTuple):
    created: int      # microseconds
    priority: int     # 0 bulk, 1 normal, 2 urgent
    lifetime: int     # microseconds
    payload: object   # bytes, or only the number of bytes in the big simulation
    number: int = 0
    label: str = "real"
