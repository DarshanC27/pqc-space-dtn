"""Stages 2 and 4: one relay, its rules, its allowances and its accounts. No cryptography is needed here."""
import inspect
import random
import unittest

from spacenet import relay
from spacenet.contacts import Contact, earliest_arrival
from spacenet.relay import (BAD_SIGNATURE, BAD_TAG, DUPLICATE, EXPIRED, HOPS, MALFORMED, NO_ROUTE, OVER_ALLOWANCE, QUEUE_FULL, SECOND,
                            STORE_FULL, TOO_LARGE, AccountingError, Allowance, Arrival, Node)


class Verdicts:
    """Stands in for the cryptography: every bundle carries its own verdicts."""
    read = staticmethod(lambda a: a)
    tag = staticmethod(lambda a: a.tag_verdict)
    signature = staticmethod(lambda a: a.signature_verdict)
    deliver = staticmethod(lambda a, now: None)

    @staticmethod
    def forward(a, hop):
        return a


def node(order="signature last", **more):
    return Node("relay1", Verdicts, relay.ORDERS[order], {"rover": "relay2"}, **more)


def bundle(number, **more):
    facts = dict(size=1000, id=("ground", 0, number), source="ground", dest="rover", neighbour="ground", priority=1, expires=100 * SECOND, hops_left=5)
    return Arrival(**facts | more)


def process(n, *bundles, now=0):
    for b in bundles:
        n.arrive(b, now)
    while n.start(now):
        n.finish(now)
    n.ledger.check(n.still_here)
    return dict(n.ledger.dropped)


class Relay(unittest.TestCase):
    def test_every_reason(self):
        """Each rule drops the bundle that breaks it, and saves the right reason; a good bundle is stored"""
        cases = [({}, None), ({"fault": MALFORMED}, MALFORMED), ({"size": 2_000_000}, TOO_LARGE), ({"expires": 0}, EXPIRED),
                 ({"expires": 10**15}, EXPIRED), ({"hops_left": 0}, HOPS), ({"tag_verdict": BAD_TAG}, BAD_TAG),
                 ({"signature_verdict": BAD_SIGNATURE}, BAD_SIGNATURE), ({"dest": "mars"}, NO_ROUTE)]
        for more, reason in cases:
            n = node()
            self.assertEqual(process(n, bundle(1, **more)), {reason: 1} if reason else {})
            self.assertEqual(len(n.store), 0 if reason else 1)

    def test_duplicates(self):
        """The second copy of a bundle is dropped; a forged bundle that borrows the id of a real one does not block the real one"""
        n = node()
        self.assertEqual(process(n, bundle(1), bundle(1), bundle(1)), {DUPLICATE: 2})
        n = node()
        self.assertEqual(process(n, bundle(1, signature_verdict=BAD_SIGNATURE), bundle(1, tag_verdict=BAD_TAG), bundle(1)), {BAD_SIGNATURE: 1, BAD_TAG: 1})
        self.assertEqual(len(n.store), 1)

    def test_order(self):
        """The checks run in the chosen order and stop at the first failure"""
        bad = bundle(1, size=2_000_000, tag_verdict=BAD_TAG, signature_verdict=BAD_SIGNATURE)
        ran = {}
        for order in relay.ORDERS:
            n = node(order, allowance=Allowance(1, 1))
            n.arrive(bad, 0)
            ran[order] = n.start(0)[1]
        self.assertEqual(ran, {"checks off": ["read", "forward"], "signature first": ["read", "signature"], "signature last": ["read", "basic"],
                               "signature last, allowances": ["read", "basic"]})
        n = node("signature last, allowances", allowance=Allowance(1, 1))
        n.arrive(bundle(1), 0)
        self.assertEqual(n.start(0)[1], ["read", "basic", "tag", "allowance", "signature", "forward"])

    def test_allowance(self):
        """An allowance lets a sender through at its own rate, whatever others do"""
        n = node("signature last, allowances", allowance=Allowance(2, 5), queue_limit=10**6)
        junk = [bundle(1000 + i, neighbour="station2", signature_verdict=BAD_SIGNATURE) for i in range(500)]
        self.assertEqual(process(n, *junk, *(bundle(i) for i in range(5))), {BAD_SIGNATURE: 5, OVER_ALLOWANCE: 495})
        self.assertEqual(len(n.store), 5)
        self.assertEqual(process(n, *(bundle(100 + i) for i in range(5)), now=SECOND)[OVER_ALLOWANCE], 495 + 3)  # one second later: 2 more

    def test_allowance_by_claimed_sender(self):
        """If the allowance looks only at the sender that a bundle claims to have, a bad neighbour uses up the real sender's allowance"""
        for by_neighbour, stored in ((True, 5), (False, 0)):
            n = node("signature last, allowances", allowance=Allowance(2, 5, by_neighbour), queue_limit=10**6)
            process(n, *(bundle(1000 + i, neighbour="station2", signature_verdict=BAD_SIGNATURE) for i in range(500)), *(bundle(i) for i in range(5)))
            self.assertEqual(len(n.store), stored)

    def test_full(self):
        """A full input queue refuses new bundles; a full store gives up its least important ones, and the accounts still add up"""
        n = node(queue_limit=10)
        for i in range(25):
            n.arrive(bundle(i), 0)
        self.assertEqual(process(n), {QUEUE_FULL: 15})
        n = node(store_limit=10_000)
        self.assertEqual(process(n, *(bundle(i, priority=0) for i in range(10)), *(bundle(100 + i, priority=2) for i in range(4))), {STORE_FULL: 4})
        sent = [n.next_for("relay2", 0, 10**9).priority for _ in range(10)]
        self.assertEqual(sent, [2] * 4 + [0] * 6)

    def test_waiting_too_long(self):
        """A stored bundle whose lifetime ends is dropped with that reason, not sent"""
        for how in ("tidy", "next_for"):
            n = node()
            process(n, bundle(1), bundle(2, expires=500 * SECOND))
            n.tidy(200 * SECOND) if how == "tidy" else self.assertEqual(n.next_for("relay2", 200 * SECOND, 10**9).id[2], 2)
            self.assertEqual(dict(n.ledger.dropped), {EXPIRED: 1})
            n.ledger.check(n.still_here)

    def test_accounts(self):
        """received = passed on + delivered + dropped + stored, after every single step of 300 random days"""
        rng = random.Random(5)
        for day in range(300):
            order = rng.choice(list(relay.ORDERS))
            n = node(order, allowance=Allowance(3, 4), queue_limit=8, store_limit=9_000)
            for t in range(60):
                now = t * SECOND * 3
                step = rng.randrange(6)
                if step < 3:
                    n.arrive(bundle(rng.randrange(40), size=rng.choice((100, 1000, 3000, 2_000_000)), priority=rng.randrange(3), dest=rng.choice(("rover", "relay1", "mars")),
                                    fault=rng.choice((None, None, None, MALFORMED)), tag_verdict=rng.choice((None, None, BAD_TAG)), expires=rng.randrange(1, 300) * SECOND), now)
                elif step == 3 and n.current is None:
                    n.start(now)
                elif step == 4:
                    n.next_for("relay2", now, 2_000)
                elif step == 5:
                    n.tidy(now)
                if n.current is not None and rng.random() < 0.5:
                    n.finish(now)
                n.ledger.check(n.still_here)

    def test_a_deliberate_miscount(self):
        """The account check notices one bundle too many, one too few, one dropped without a count, and a drop without a known reason"""
        def spoil(change):
            n = node()
            process(n, *(bundle(i) for i in range(5)))
            change(n)
            with self.assertRaises(AccountingError):
                n.ledger.check(n.still_here)

        def lose(n):
            n.store.take("relay2")
        spoil(lose)
        spoil(lambda n: setattr(n.ledger, "received", n.ledger.received + 1))
        spoil(lambda n: setattr(n.ledger, "delivered", 1))
        spoil(lambda n: n.ledger.dropped.update(["bad luck"]) or setattr(n.ledger, "received", n.ledger.received + 1))

    def test_no_check_reads_the_label(self):
        """The label that says "real" or "junk" is only for the statistics: no check looks at it"""
        for thing in (Node, relay.Ground, relay.Rover, Allowance, relay.Store):
            source = inspect.getsource(thing)
            self.assertNotIn(".label", source, thing.__name__)

    def test_timetable(self):
        """The earliest arrival comes from the timetable alone"""
        plan = [Contact("a", "b", 10, 20, 1_000_000, 3), Contact("b", "c", 5, 9, 1_000_000, 1), Contact("b", "c", 40, 50, 1_000_000, 1)]
        self.assertEqual(earliest_arrival(plan, "abc", 0, 4), 40 + 4 + 1 + 1)
        self.assertEqual((earliest_arrival(plan, "abc", 19, 4), earliest_arrival(plan, "abc", 0, 10)), (None, None))
