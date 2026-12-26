"""Stages 2, 5 and 6: the whole network in the seeded simulation."""
import json
import random
import unittest
from collections import Counter

import scenario
from common import PATH, RESULTS, RealNodes
from scenario import MINUTE
from spacenet import relay
from spacenet.contacts import Contact, earliest_arrival
from spacenet.costs import Costs
from spacenet.overload import Forger
from spacenet.relay import Message
from spacenet.sim import Recorded, Simulation

BEST = "signature last, allowances"
ORDERS = list(relay.ORDERS)


class Whole(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.costs, cls.sizes = Costs.saved(), scenario.exact_sizes()

    def run_one(self, order=BEST, times=0, factor=50, seed=1, **more):
        sim, traffic, junk = scenario.run(order, times, factor, seed, self.costs, self.sizes, **more)
        return sim, traffic, scenario.summary(sim, traffic, more.get("passes", 2))

    def test_without_overload(self):
        """Without overload every message with enough lifetime arrives exactly once, with every order of checks; the others are dropped as too old"""
        rng = random.Random(3)
        for seed in range(6):
            t, contacts = 0, []
            for _ in range(30):  # a random timetable
                t += rng.randrange(1, 10) * MINUTE
                a = rng.randrange(3)
                contacts.append(Contact(PATH[a], PATH[a + 1], t, t + rng.randrange(1, 8) * MINUTE, rng.choice((125_000, 2_500_000)), rng.choice((5_000, 1_300_000))))
            traffic = [Message(rng.randrange(t), rng.randrange(3), rng.randrange(1, 180) * MINUTE, size) for size in rng.choices((100, 1_000, 10_000), k=250)]
            traffic.sort()
            surely, never = [], []
            for i, m in enumerate(traffic, 1):
                first = earliest_arrival(contacts, PATH, m.created, self.sizes["message", m.payload])
                if first is None or m.created + m.lifetime < first:
                    never.append(i)
                # Links are shared, so allow for some waiting: a start 90 seconds later must give an arrival in time too.
                later = earliest_arrival(contacts, PATH, m.created + 90 * relay.SECOND, 1_000_000)
                if later is not None and m.created + m.lifetime > later + 60 * relay.SECOND:
                    surely.append(i)
            self.assertGreater(len(surely) + len(never), 200)
            for order in ORDERS:
                sim, _, result = self.run_one(order, contacts=contacts, traffic=traffic)
                got = Counter(number for (_, _, number), times in sim.arrived.items() for _ in times)
                self.assertEqual([i for i in surely if got[i] != 1], [], (seed, order))
                self.assertEqual([i for i in never if got[i]], [], (seed, order))
                self.assertEqual(result["twice"], 0)
                self.assertLessEqual({k.split(": ")[1] for k in result["dropped"].get("real", {})}, {relay.EXPIRED})

    def test_accounts_of_every_run(self):
        """The accounts of every node and of the whole network add up in 60 different runs, overloaded or not"""
        for order in ORDERS:
            for kind in ("outsider", "insider", "copies"):
                for times, factor, queue in ((0, 50, 200), (5, 200, 5), (20, 200, 50), (20, 1000, 200), (50, 50, 20)):
                    _, _, result = self.run_one(order, times, factor, kind=kind, scale=0.2, queue=queue, passes=1)  # summary() checks the accounts
                    self.assertEqual(result["twice"], 0)

    def test_a_miscount_in_the_network(self):
        """A bundle that disappears between two nodes is noticed, although every node's own accounts still add up"""
        sim, _, _ = self.run_one(scale=0.1)
        sim.check_accounts()
        for name, count in (("relay2", "received"), ("relay2", "passed_on"), ("rover", "received"), ("rover", "delivered")):
            ledger = sim.nodes[name].ledger
            setattr(ledger, count, getattr(ledger, count) - 1)
        for n in sim.nodes.values():
            n.ledger.check(n.still_here)
        with self.assertRaises(relay.AccountingError):
            sim.check_accounts()

    def test_checks_off_is_clearly_worse(self):
        """At 100 times the normal traffic, turning the checks off is clearly worse, and so is putting the signature first"""
        share = {order: self.run_one(order, 100, passes=1)[2]["share"] for order in ORDERS}
        self.assertGreater(share[BEST], 0.99)
        self.assertGreater(share["signature last"], 0.99)
        self.assertLess(share["checks off"], share[BEST] - 0.5)
        self.assertLess(share["signature first"], share[BEST] - 0.3)

    def test_same_seed(self):
        """The same seed gives the same result, down to the last count; another seed does not"""
        runs = [json.dumps(self.run_one("signature first", 20, 200, seed, passes=1)[2]) for seed in (1, 1, 2)]
        self.assertEqual(runs[0], runs[1])
        self.assertNotEqual(runs[0], runs[2])

    def test_saved_results_come_from_this_code(self):
        """Running three saved experiments again gives the saved numbers"""
        path = RESULTS / "overload.json"
        if not path.exists():
            self.skipTest("results/overload.json is not there yet")
        rows = [r for r in json.loads(path.read_text(encoding="utf-8"))["rows"] if r["seed"] == 1 and r["profile"] == "compiled"]
        for r in random.Random(4).sample([r for r in rows if r["times"] == 10], 2) + random.Random(4).sample([r for r in rows if r["times"] == 100], 1):
            result = self.run_one(r["order"], r["times"], r["factor"], kind=r["kind"], by_neighbour=r["by_neighbour"])[2]
            self.assertEqual({k: r[k] for k in result}, json.loads(json.dumps(result)))

    def test_recorded_and_real(self):
        """A small overloaded network gives the same result with recorded verdicts as with real cryptography on every bundle"""
        for order, kind, times, factor, queue in ((BEST, "outsider", 10, 400, 20), ("signature first", "outsider", 10, 200, 20), (BEST, "insider", 10, 400, 20),
                                                  ("signature last", "copies", 5, 400, 20), ("checks off", "outsider", 3, 400, 20)):
            real = RealNodes([("station2", "relay1")])
            forger = Forger(tag_key=real.secrets["station2"].tags_out["relay1"])
            plan = list(scenario.timetable(1))
            traffic = scenario.messages(1, 1, plan, 0.1)
            as_bytes = [m._replace(payload=bytes(m.payload)) for m in traffic]
            a, _, one = self.run_one(order, times, factor, kind=kind, passes=1, queue=queue, scale=0.1, contacts=plan, traffic=traffic)
            b, _, two = self.run_one(order, times, factor, kind=kind, passes=1, queue=queue, scale=0.1, contacts=plan, traffic=as_bytes, real=real, forger=forger)
            self.assertEqual(one, two, (order, kind))
            self.assertEqual(a.busy, b.busy)
            self.assertGreater(one["junk"], 300)
            opened = b.nodes["rover"].work.opened
            self.assertEqual([len(o[1]) for o in opened], [o[1] for o in a.nodes["rover"].work.opened])
            self.assertEqual({o[1] for o in opened} - {bytes(100), bytes(1_000), bytes(10_000)}, set())

    def test_copies(self):
        """Exact copies of real bundles: one of each is delivered, and all the others are dropped as duplicates"""
        _, _, result = self.run_one("signature last", 10, kind="copies", passes=1)
        self.assertEqual((result["share"], result["twice"]), (1.0, 0))
        # a copy that overtakes the original on the link takes its place, and then the original is the duplicate
        dropped = Counter(result["dropped"]["junk"]) + Counter(result["dropped"].get("real", {}))
        self.assertEqual(dropped, {"relay1: duplicate": result["junk"]})

    def test_keys_never_run_out_twice(self):
        """In the key experiment no one-time key was ever used twice, in any run, and every message has met its fate"""
        path = RESULTS / "keys.json"
        if not path.exists():
            self.skipTest("results/keys.json is not there yet")
        rows = json.loads(path.read_text(encoding="utf-8"))["rows"]
        self.assertEqual({r["key_used_twice"] for r in rows}, {0})
        for r in rows:
            self.assertEqual(r["one_time"] + r["backup"] + sum(n for reason, n in r["dropped"].items()), r["messages"], r)

    def test_all_steps(self):
        """The eleven steps of the picture all happen in one run"""
        real = RealNodes([("station2", "relay1")])
        plan = [Contact(a, b, s * MINUTE, e * MINUTE, 125_000, 10_000) for a, b, s, e in
                (("relay2", "rover", 0, 2), ("relay1", "relay2", 2, 4), ("ground", "relay1", 4, 10), ("relay1", "relay2", 10, 12), ("relay2", "rover", 12, 14))]
        nodes = []
        real.pool.rule = "wait"                                                  # no message without a one-time key
        for name, routes in scenario.ROUTES.items():
            kind = {"ground": relay.Ground, "rover": relay.Rover}.get(name, relay.Node)
            order = relay.ORDERS[BEST if name.startswith("relay") else "signature last"]
            nodes.append(kind(name, real.at[name], order, routes, relay.Allowance(15, 60) if name.startswith("relay") else None))
        ground, relay1, relay2, rover = nodes
        ground.work.on_keys = ground.keys_arrived
        steps, sim = {}, Simulation(nodes, plan, self.costs, {n: 50 for n in PATH})
        for n in nodes:
            keep, watch = n.keep, n.watch

            def kept(a, now, n=n, keep=keep):
                steps.setdefault(f"stored at {n.name}", now)
                keep(a, now)

            def watched(name, fate, a, watch=watch):
                steps.setdefault(f"{name}: {fate}", sim.now)
                watch(name, fate, a)
            n.keep, n.watch = kept, watched
        sim.at(0, lambda: (rover.send_keys(3, sim.now), sim.wake(rover)))                    # 1
        texts = [f"message {i}".encode() for i in range(3)]
        for text in texts:
            sim.at(1 * MINUTE, lambda t=text: (ground.submit(Message(sim.now, 1, 60 * MINUTE, t), sim.now), sim.wake(ground)))  # before any key: it waits
        forger = Forger(tag_key=real.secrets["station2"].tags_out["relay1"])

        def burst():                                                                        # 11
            for i, kind in enumerate(["forged"] * 100 + ["broken"] * 5 + ["insider"] * 80):
                wire = forger.wire(kind, 0, 10**6 + i)
                sim.arrive("relay1", relay.Arrival(len(wire), wire=wire, label="junk"))
                sim.outside += 1
        sim.at(5 * MINUTE, burst)
        sim.run()
        accounts = sim.check_accounts()
        self.assertEqual(sorted(o[1] for o in rover.work.opened), texts)                    # 10
        self.assertEqual(ground.short_of_keys, 3)
        dropped = accounts["relay1"]["dropped"]                                              # 3 to 7
        self.assertEqual((dropped[relay.BAD_TAG], dropped[relay.MALFORMED], dropped[relay.BAD_SIGNATURE] + dropped[relay.OVER_ALLOWANCE]), (100, 5, 80))
        self.assertIn(dropped[relay.OVER_ALLOWANCE], range(10, 21))                           # 60 at once, and a few more while it works
        self.assertEqual((accounts["relay2"]["dropped"], accounts["relay2"]["passed on"]), ({}, 4))  # 9: three messages and one key batch
        self.assertLess(steps["stored at relay1"], steps["ground: delivered"])                # the keys came first ...
        self.assertGreaterEqual(steps["ground: delivered"], 4 * MINUTE)                       # ... when the link opened (8)
        self.assertGreaterEqual(steps["rover: delivered"], 12 * MINUTE)
        self.assertEqual(real.keys.unused, {})                                              # every one-time key was used and deleted
