"""Experiments (b) and (d): how much of the real traffic gets through when relay 1 is overloaded?

  (b) outsiders: junk without a valid neighbour tag, at 0, 1, 10 and 100 times the real traffic, for four orders of checks
  (d) one bad neighbour: junk with a valid tag that claims to come from the ground station

The signature checks in these runs are recorded verdicts plus the measured time (300,000 real checks for one run would
take longer and tell nothing new). For every run, a few of its bundles are also made and checked for real.
Finished runs are kept in results/work, so an interrupted experiment carries on where it stopped.
"""
import hashlib
import json
import random
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

import scenario
from common import RESULTS, RealNodes, out_folder, save
from spacenet import contacts, costs, onetime, relay, sim
from spacenet.costs import Costs
from spacenet.overload import Forger

QUICK = "--quick" in sys.argv
SEEDS = (1,) if QUICK else (1, 2, 3, 4, 5)
FACTORS = (50, 200) if QUICK else (10, 50, 200)
TIMES = (0, 1, 10, 100)
OUTSIDER = [("outsider", order, True) for order in relay.ORDERS]
INSIDER = [("insider", "signature last", True), ("insider", "signature last, allowances", False), ("insider", "signature last, allowances", True)]
SAMPLE = 4  # bundles of each kind that are checked for real in every run


def spot_check(kind, seed):
    """Make a few bundles of the kinds in this run, check them for real, and compare with the recorded verdicts."""
    global _real, _forger
    if "_real" not in globals():
        _real = RealNodes([("station2", "relay1")])
        _forger = Forger(tag_key=_real.secrets["station2"].tags_out["relay1"])
    rng, r1, wrong, checked = random.Random(f"{seed}-sample"), _real.at["relay1"], [], 0
    for k in ("forged", "broken", "real") if kind == "outsider" else ("insider", "real"):
        for _ in range(SAMPLE):
            if k == "real":
                _, _, size = rng.choice(scenario.MIX)
                a, want = _real.at_relay1(_real.message(rng.randbytes(size))), (None, None, None)
                size_ok = a.size == SIZES["message", size]
            else:
                wire = _forger.wire(k, rng.randrange(10**6), 10**6 + rng.randrange(10**5))
                a, want = r1.read(relay.Arrival(len(wire), wire=wire)), Forger.KINDS[k]
                size_ok = len(wire) == SIZES[k]
            got = (a.fault, None, None) if a.fault else (None, r1.tag(a), r1.signature(a))
            checked += 1
            if got != want or not size_ok:
                wrong.append([k, got, want, a.size])
    return checked, wrong


def one(job):
    kind, order, by_neighbour, times, factor, seed, profile = job
    done, traffic, _ = scenario.run(order, times, factor, seed, COSTS[profile], SIZES, kind, by_neighbour)
    checked, wrong = spot_check(kind, seed * 1000 + times)
    return {"kind": kind, "order": order, "by_neighbour": by_neighbour, "times": times, "factor": factor, "seed": seed, "profile": profile,
            **scenario.summary(done, traffic), "checked_for_real": checked, "wrong_verdicts": wrong}


def start(sizes):
    global SIZES, COSTS
    SIZES, COSTS = sizes, {p: Costs.saved(p) for p in ("compiled", "python")}


def main():
    sizes = scenario.exact_sizes()
    jobs = [(*what, times, factor, seed, "compiled") for what in OUTSIDER + INSIDER for times in TIMES for factor in FACTORS for seed in SEEDS]
    if not QUICK:  # the same question with the whole Python program on the slow processor
        jobs += [(*what, 100, 50, seed, "python") for what in OUTSIDER for seed in SEEDS]
    jobs.sort(key=lambda j: -j[3])  # the longest runs first
    log = out_folder() / "overload-runs.jsonl" if QUICK else RESULTS / "work" / "overload-runs.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    # Finished runs count only if nothing that could change them has changed.
    code = [Path(m.__file__).read_bytes() for m in (scenario, relay, sim, contacts, onetime, costs)]
    basis = hashlib.sha256(repr([sorted(map(str, sizes.items())), costs.SAVED.read_bytes(), code]).encode()).hexdigest()
    rows = []
    if log.exists():
        first, *rest = log.read_text(encoding="utf-8").splitlines() or [""]
        if first == basis:
            rows = [json.loads(line) for line in rest]
    if not rows:
        log.write_text(basis + "\n", encoding="utf-8", newline="\n")
    done = {(r["kind"], r["order"], r["by_neighbour"], r["times"], r["factor"], r["seed"], r["profile"]) for r in rows}
    todo = [j for j in jobs if j not in done]
    print(f"{len(jobs)} runs, {len(todo)} still to do", flush=True)
    with Pool(4, start, (sizes,)) as pool, open(log, "a", encoding="utf-8", newline="\n") as f:
        for n, row in enumerate(pool.imap_unordered(one, todo), 1):
            rows.append(row)
            f.write(json.dumps(row) + "\n")
            f.flush()
            if n % 50 == 0 or n == len(todo):
                print(f"  {n} of {len(todo)}", flush=True)
    order = {j: i for i, j in enumerate(sorted(jobs, key=str))}
    key = lambda r: (r["kind"], r["order"], r["by_neighbour"], r["times"], r["factor"], r["seed"], r["profile"])
    rows = sorted((r for r in rows if key(r) in order), key=lambda r: order[key(r)])
    total = Counter()
    for r in rows:
        total["bundles"] += r["real"] + r["junk"]
        total["checked for real"] += r["checked_for_real"]
        total["wrong verdicts"] += len(r["wrong_verdicts"])
        total["messages delivered twice"] += r["twice"]
        # the full ledgers would make a very large file: keep the first seed's, and only the totals of the others
        if r["seed"] != 1:
            r.pop("accounts")
    save("overload.json", {"settings": {"normal bundles a second": scenario.NORMAL, "passes": 2, "minutes of link A in a pass": 5,
                                        "mix (share, priority, payload)": scenario.MIX, "allowance (rate, burst)": scenario.ALLOWANCE,
                                        "input queue": 200, "store in bytes": 32_000_000, "seeds": SEEDS},
                           "runs": len(rows), "totals": dict(total), "rows": rows})
    print(dict(total))


if __name__ == "__main__":
    main()
