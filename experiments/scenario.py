"""The network and the traffic that the overload experiments use."""
import random

from spacenet import onetime, relay
from spacenet.contacts import Contact
from spacenet.overload import PRIORITY_CLAIMED, Forger
from spacenet.relay import SECOND, Allowance, Arrival, Ground, Message, Node, Rover
from spacenet.sim import Recorded, Simulation

MINUTE, HOUR = 60 * SECOND, 3600 * SECOND
NORMAL = 5                                        # real bundles a second while the ground station sees relay 1
MIX = ((0.2, 2, 100), (0.7, 1, 1_000), (0.1, 0, 10_000))  # share, priority, payload: commands, telemetry, pictures
LIFETIME = 3 * HOUR
SPACE_NODES = ("relay1", "relay2", "rover")        # these have the slow processor. The ground station does not.
ROUTES = {"ground": {"rover": "relay1"}, "relay1": {"rover": "relay2", "ground": "ground"},
          "relay2": {"rover": "rover", "ground": "relay1"}, "rover": {"ground": "relay2"}}
# The allowance of each sender, in bundles a second and at once. At relay 1 it is three times the normal traffic. Relay 2
# gets everything that waited at relay 1 in one go, so its allowance has to be more than that link can carry.
ALLOWANCE = {"relay1": (3 * NORMAL, 60), "relay2": (30, 100)}


def timetable(passes, period=30 * MINUTE):
    """Each pass: ground to relay 1, then relay 1 to relay 2 (as far as the Moon), then relay 2 to the rover."""
    for i in range(passes):
        t = i * period
        yield Contact("ground", "relay1", t, t + 5 * MINUTE, 2_500_000, 5_000)
        yield Contact("relay1", "relay2", t + 5 * MINUTE, t + 15 * MINUTE, 125_000, 1_300_000)
        yield Contact("relay2", "rover", t + 15 * MINUTE, t + 25 * MINUTE, 125_000, 10_000)


def messages(seed, passes, contacts, scale=1.0):
    """The real traffic. It depends on the seed and on nothing else, so every order of checks sees the same bundles."""
    rng, out = random.Random(f"{seed}-real"), []
    for c in contacts:
        if c.joins("ground", "relay1"):
            t = c.start
            while (t := t + round(rng.expovariate(NORMAL * scale) * SECOND)) < c.end - SECOND:
                pick, total = rng.random(), 0
                for share, priority, size in MIX:
                    total += share
                    if pick < total:
                        break
                out.append(Message(t, priority, LIFETIME, size))
    return out


class Junk:
    """Overload traffic for relay 1 while the ground station can see it, `times` as much as the real traffic.

    kind "outsider": forged bundles (95%) and broken ones (5%), from somebody without a tag key
         "insider":  forged bundles with a valid tag, from the neighbour station 2
         "copies":   exact copies of real bundles that were overheard on the link
    """

    def __init__(self, sim, seed, times, kind, sizes, contacts, make=None, scale=1.0):
        self.sim, self.rng, self.kind, self.sizes, self.make = sim, random.Random(f"{seed}-junk"), kind, sizes, make
        self.per_second, self.count, self.heard = times * NORMAL * scale, 0, []
        if times:
            for c in contacts:
                if c.joins("ground", "relay1"):
                    sim.at(c.start + self._gap(), self._send, c)
        if kind == "copies":
            crossing = sim.nodes["ground"].work.crossing
            sim.nodes["ground"].work.crossing = lambda a: (self.heard.append(a), crossing(a))[1]

    def _gap(self):
        return 1 + round(self.rng.expovariate(self.per_second) * SECOND)

    def _send(self, c):
        now = self.sim.now
        if now >= c.end:
            return
        kind = self.kind
        if kind == "outsider":
            kind = "forged" if self.rng.random() < 0.95 else "broken"
        if kind == "copies" and not self.heard:
            return self.sim.at(now + self._gap(), self._send, c)
        self.count += 1
        if kind == "copies":
            a = self.heard[self.rng.randrange(len(self.heard))]
            if self.make:
                a = Arrival(a.size, wire=a.wire, label="junk")
            else:
                a = Arrival(a.size, None, a.id, a.source, a.dest, a.neighbour, a.priority, a.expires, a.hops_left, extra=a.extra, label="junk")
        elif self.make:
            wire = self.make.wire(kind, now // 1000, 10**6 + self.count, LIFETIME // 1000)
            a = Arrival(len(wire), wire=wire, label="junk")
        else:
            a = self.recorded(kind, now)
        self.sim.arrive("relay1", a)
        self.sim.outside += 1
        self.sim.at(now + self._gap(), self._send, c)

    def recorded(self, kind, now):
        fault, tag, signature = Forger.KINDS[kind]
        return Arrival(self.sizes[kind], fault, ("ground", now // 1000, 10**6 + self.count), "ground", "rover",
                       "station2" if kind == "insider" else "ground", PRIORITY_CLAIMED, now // 1000 * 1000 + LIFETIME, 8,
                       tag_verdict=tag, signature_verdict=signature, extra=("message", 1_000, None), label="junk")


def exact_sizes():
    """Sizes on the wire, taken from real bundles."""
    from common import sizes
    found = sizes([size for _, _, size in MIX])
    forger = Forger(tag_key=(b"2-03", bytes(48)))
    return found | {kind: len(forger.wire(kind, 1000, 1_000_001, LIFETIME // 1000)) for kind in Forger.KINDS}


def run(order, times, factor, seed, costs, sizes, kind="outsider", by_neighbour=True, passes=2, real=None, forger=None, scale=1.0, queue=200,
        contacts=None, traffic=None):
    """One simulated run. With `real` (common.RealNodes) every bundle is real; without it, verdicts are recorded ones."""
    contacts = contacts or list(timetable(passes))
    pool = real.pool if real else onetime.KeyPool("backup")
    pool.add(("backup", None), []) if not real else None  # these runs are not about running out of keys: see keys.py
    work = {n: real.at[n] if real else Recorded(n, sizes, pool if n == "ground" else None) for n in ROUTES}
    nodes = []
    for name, routes in ROUTES.items():
        checks = relay.ORDERS[order if name.startswith("relay") else "signature last"]
        allowance = Allowance(*ALLOWANCE[name], by_neighbour) if "allowance" in checks else None
        make = {"ground": Ground, "rover": Rover}.get(name, Node)
        nodes.append(make(name, work[name], checks, routes, allowance, queue_limit=queue))
    sim = Simulation(nodes, contacts, costs, {n: factor if n in SPACE_NODES else 1 for n in ROUTES})
    traffic = traffic or messages(seed, passes, contacts, scale)
    for m in traffic:
        sim.at(m.created, lambda m=m: (nodes[0].submit(m, sim.now), sim.wake(nodes[0])))
    junk = Junk(sim, seed, times, kind, sizes, contacts, forger, scale)
    sim.run()
    return sim, traffic, junk


def summary(sim, traffic, passes=2):
    """What a run is judged by: how much of the real traffic arrived, how late, and what the relay spent its time on."""
    accounts = sim.check_accounts()
    arrived = {k: v for k, v in sim.arrived.items()}
    window = passes * 5 * MINUTE * 1000                      # relay 1 can be overloaded only while link A is open
    junk_time, real_time = sim.busy["relay1", "junk"], sim.busy["relay1", "real"]
    dropped = {}
    for (label, node, fate), n in sorted(sim.fates.items(), key=str):
        if fate != "delivered":
            dropped.setdefault(label, {})[f"{node}: {fate}"] = n
    return {"real": len(traffic), "junk": sim.outside, "delivered": len(arrived), "twice": sum(len(v) > 1 for v in arrived.values()),
            "share": round(len(arrived) / len(traffic), 6), "relay1_busy_junk": round(junk_time / window, 4),
            "relay1_busy_real": round(real_time / window, 4), "dropped": dropped, "accounts": accounts}
