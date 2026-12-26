"""Experiment (c): how often do the one-time keys run out?

The rover sends one batch of keys each time it sees relay 2. The ground station uses one key for each message. What
changes is the size of a batch, the time between two contacts, and the rule for when no key is left.
"""
import sys
from multiprocessing import Pool

import scenario
from common import save, sizes
from scenario import HOUR, MINUTE, ROUTES, SPACE_NODES
from spacenet import onetime, relay
from spacenet.bpsec import ONE_TIME
from spacenet.contacts import Contact
from spacenet.costs import Costs
from spacenet.relay import Ground, Message, Node, Rover
from spacenet.sim import Recorded, Simulation

QUICK = "--quick" in sys.argv
SEEDS = (1,) if QUICK else (1, 2, 3, 4, 5)
GAPS = (3, 12) if QUICK else (1, 3, 6, 12)                 # hours between two contacts
BATCHES = (10, 25, 50, 100, 200)
AN_HOUR, DAYS, LIFETIME, HEAD_START = 10, 10, 48 * HOUR, 3  # messages an hour, days, lifetime, batches loaded before launch


def timetable(gap):
    for i in range((DAYS * 24 + 48) // gap + 4):  # extra contacts at the end, so that every message has met its fate
        t = i * gap * HOUR
        yield Contact("ground", "relay1", t, t + 10 * MINUTE, 2_500_000, 5_000)
        yield Contact("relay1", "relay2", t + 10 * MINUTE, t + 20 * MINUTE, 125_000, 1_300_000)
        yield Contact("relay2", "rover", t + 20 * MINUTE, t + 30 * MINUTE, 125_000, 10_000)


def one(job):
    rule, gap, batch, seed = job
    rng, costs = scenario.random.Random(f"{seed}-keys"), Costs.saved()
    pool, nodes = onetime.KeyPool(rule), []
    pool.add(("backup", None), [((0, i), None) for i in range(HEAD_START * batch)])
    for name, routes in ROUTES.items():
        make = {"ground": Ground, "rover": Rover}.get(name, Node)
        nodes.append(make(name, Recorded(name, SIZES, pool if name == "ground" else None), relay.ORDERS["signature last"], routes))
    ground, rover = nodes[0], nodes[3]
    ground.work.on_keys = ground.keys_arrived
    contacts = list(timetable(gap))
    sim = Simulation(nodes, contacts, costs, {n: 50 if n in SPACE_NODES else 1 for n in ROUTES})
    for c in contacts:
        if c.joins("relay2", "rover"):
            sim.at(c.start, lambda: (rover.send_keys(batch, sim.now), sim.wake(rover)))
    t, made = 0, 0
    waits, submitted = [], {}
    while (t := t + round(rng.expovariate(AN_HOUR) * HOUR)) < DAYS * 24 * HOUR:
        made += 1
        urgent = rng.random() < 0.1
        sim.at(t, lambda m=Message(t, 2 if urgent else 1, LIFETIME, 1_000): (ground.submit(m, sim.now), sim.wake(ground)))
    protect = ground._protect

    def watched(m, now):
        ok = protect(m, now)
        if ok:
            waits.append(now - m.created)
        return ok
    ground._protect = watched
    sim.run()
    sim.check_accounts()
    used_twice = len(pool.taken) - len(set(pool.taken))
    protected = [c for _, _, c, _ in rover.work.opened]
    late = sorted(w for w in waits if w)
    return {"rule": rule, "gap_hours": gap, "batch": batch, "seed": seed, "messages": made, "found_no_key": ground.short_of_keys,
            "one_time": sum(c == ONE_TIME for c in protected), "backup": sum(c != ONE_TIME for c in protected),
            "waited": len(late), "mean_wait_hours": round(sum(late) / len(late) / HOUR, 3) if late else 0,
            "dropped": {f"{n.name}: {k}": v for n in nodes for k, v in sorted(n.ledger.dropped.items())},
            "still_here": sum(n.still_here for n in nodes), "key_used_twice": used_twice, "key_batches": rover.batches}


def start(found):
    global SIZES
    SIZES = found


def main():
    jobs = [(rule, gap, batch, seed) for rule in onetime.RULES for gap in GAPS for batch in BATCHES for seed in SEEDS]
    with Pool(4, start, (sizes([1_000], BATCHES),)) as pool:
        rows = pool.map(one, jobs, chunksize=4)
    save("keys.json", {"settings": {"messages an hour": AN_HOUR, "days": DAYS, "urgent share": 0.1, "lifetime in hours": 48,
                                    "batches loaded before launch": HEAD_START, "seeds": SEEDS}, "rules": onetime.RULES, "rows": rows})
    for r in rows:
        if r["seed"] == 1 and r["rule"] == "mixed":
            print(r["gap_hours"], "h, batch", r["batch"], f"no key for {r['found_no_key'] / r['messages']:.1%}, backup {r['backup']}, "
                  f"wait {r['mean_wait_hours']} h, dropped {r['dropped']}, still here {r['still_here']}, twice {r['key_used_twice']}")


if __name__ == "__main__":
    main()
