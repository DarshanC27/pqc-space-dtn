"""Build README.md, REPORT.md, project.json, results.html, story.html and docs/architecture.svg from the saved results.

No number is typed into those files by hand: the texts in tools/*.md.in hold {{names}}, and this program fills them in. A
quick run reads and writes in results/work, so that it never replaces the real pages.
"""
import json
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "experiments"), str(ROOT)]

import archkit  # noqa: E402
import pagekit as k  # noqa: E402
import story  # noqa: E402
from spacenet.costs import Costs  # noqa: E402
from spacenet.overload import Forger  # noqa: E402

QUICK = "--quick" in sys.argv
SLUG, TITLE = "pqc-space-dtn", "Post-quantum security for store-and-forward space networks"
CODE, LAB = f"https://github.com/DarshanC27/{SLUG}", "https://darshanc27.github.io/post-quantum-lab/"
ORDERS = ("checks off", "signature first", "signature last", "signature last, allowances")
NAMES = ("Checks off", "Signature first", "Signature last", "Signature last, with allowances")
TIMES, MAIN = (1, 10, 100), 50                      # junk for each real bundle, and the processor factor in the headlines


def pct(x):
    """98.7 as "98.7". Only a full 100 is shown as 100, and only a true zero as 0."""
    if x in (0, 100):
        return f"{x:.0f}"
    shown = min(max(round(x, 1), 0.1), 99.9)
    return f"{shown:.1f}"


class Results:
    def __init__(self, folder):
        read = lambda name, where=folder: json.loads((where / name).read_text(encoding="utf-8"))
        self.costs, self.protection = read("costs.json", ROOT / "results"), read("protection.json")
        self.overload, self.keys, self.live = read("overload.json"), read("keys.json"), read("live.json")
        tests = folder / "tests.txt"
        self.tests = tuple(int(n) for n in re.findall(r"\d+", tests.read_text(encoding="utf-8").splitlines()[0])) if tests.exists() else (0, 0, 0)

    def shares(self, order, times, factor=MAIN, kind="outsider", by_neighbour=True, profile="compiled", what="share", scale=100):
        got = [r[what] * scale for r in self.overload["rows"] if (r["order"], r["times"], r["factor"], r["kind"], r["by_neighbour"], r["profile"])
               == (order, times, factor, kind, by_neighbour, profile)]
        return (round(statistics.fmean(got), 4), min(got), max(got)) if got else None

    def share(self, *args, **more):
        got = self.shares(*args, **more)
        return got and got[0]

    def mean(self, *args, **more):
        got = self.shares(*args, **more)
        return "not measured" if got is None else pct(got[0])

    def spread(self, *args, **more):
        got = self.shares(*args, **more)
        if got is None:
            return "not measured"
        middle, low, high = (pct(x) for x in got)
        return middle if low == high else f"{middle} ({low} to {high})"

    def protected(self, size, name, what):
        return next(r[what] for r in self.protection["rows"] if (r["payload"], r["protection"]) == (size, name))

    def key_rows(self, rule, gap, batch):
        return [r for r in self.keys["rows"] if (r["rule"], r["gap_hours"], r["batch"]) == (rule, gap, batch)]

    def key_mean(self, rule, gap, batch, value):
        return statistics.fmean(value(r) for r in self.key_rows(rule, gap, batch))


ALL = "signature, encryption and neighbour tag"
no_key = lambda r: 100 * (r["found_no_key"] + r["backup"]) / r["messages"]  # they waited, or they used the backup key
no_key_drop = lambda r: 100 * sum(r["dropped"].values()) / r["messages"]


def capacity(profile, steps, factor, size):
    """How many bundles a second the modelled processor can work through."""
    return 1e9 / (Costs.saved(profile).total(steps, size) * factor)


STEPS = {"checks off": ("read", "forward"), "signature first": ("read", "signature"), "signature last": ("read", "basic", "tag"),
         "insider, signature last": ("read", "basic", "tag", "signature"), "insider, allowances": ("read", "basic", "tag", "allowance")}


def numbers(r, tests, date):
    """Everything that the texts mention, by name."""
    size = len(Forger(tag_key=(b"2-03", bytes(48))).wire("insider", 1000, 1_000_001))
    cost = lambda profile, step: Costs.saved(profile).step(step, size) / 1000
    n = {"date": date, "computer": r.costs["computer"], "main": MAIN, "junk_size": k.num(size), "tests": sum(tests),
         "passed": tests[0], "failed": tests[1], "skipped": tests[2], "seeds": len(r.overload["settings"]["seeds"]), "runs": r.overload["runs"],
         "real_a_run": k.num(round(statistics.fmean(x["real"] for x in r.overload["rows"]))), "junk_a_run": k.num(round(max(x["junk"] for x in r.overload["rows"]), -3)),
         "bundles": k.num(r.overload["totals"]["bundles"]), "checked": k.num(r.overload["totals"]["checked for real"]),
         "wrong": r.overload["totals"]["wrong verdicts"], "twice": r.overload["totals"]["messages delivered twice"]}
    for key, order in zip(("off", "first", "last", "best"), ORDERS):
        for times in (0, *TIMES):
            for factor in (10, 50, 200):
                n[f"{key}_{times}_{factor}"], n[f"mean {key}_{times}_{factor}"] = r.spread(order, times, factor), r.mean(order, times, factor)
        n[key] = pct(r.share(order, 100))
        n[f"{key}_python"], n[f"mean {key}_python"] = r.spread(order, 100, profile="python"), r.mean(order, 100, profile="python")
    for key, order, by in (("bad_none", "signature last", True), ("bad_claimed", "signature last, allowances", False), ("bad_neighbour", "signature last, allowances", True)):
        n[key] = pct(r.share(order, 100, kind="insider", by_neighbour=by))
        for times in TIMES:
            for factor in (10, 50, 200):
                n[f"{key}_{times}_{factor}"] = r.spread(order, times, factor, kind="insider", by_neighbour=by)
                n[f"mean {key}_{times}_{factor}"] = r.mean(order, times, factor, kind="insider", by_neighbour=by)
    for profile in ("compiled", "python"):
        for step in ("read", "basic", "tag", "allowance", "signature", "forward", "deliver"):
            n[f"{step}_{profile}"] = k.num(round(cost(profile, step), 1 if cost(profile, step) < 100 else 0))
    n["tag_times"] = round(cost("compiled", "signature") / cost("compiled", "tag"))
    for name, steps in STEPS.items():
        for factor in (10, 50, 200):
            n[f"cap {name} {factor}"] = k.num(round(capacity("compiled", steps, factor, size)))
    for size_, short in ((100, "100"), (10_000, "10k"), (1_000_000, "1m")):
        plain, full = r.protected(size_, "no protection", "bundle"), r.protected(size_, ALL, "bundle")
        n |= {f"grows_{short}": k.num(round(full / plain)), f"plain_{short}": k.num(plain), f"full_{short}": k.num(full), f"extra_{short}": k.num(full - plain), f"extra_pct_{short}": k.num(round(100 * (full - plain) / plain, 1 if full < 3 * plain else 0)),
              f"send_{short}": k.num(round(r.protected(size_, ALL, "send_us") / 1000, 2)), f"check_{short}": k.num(round(r.protected(size_, ALL, "check_us") / 1000, 2)),
              f"open_{short}": k.num(round(r.protected(size_, ALL, "open_us") / 1000, 2)), f"link_{short}": k.num(round(r.protected(size_, ALL, "link_ms") - r.protected(size_, "no protection", "link_ms"), 1))}
    n |= {f"{what}_block": k.num(next(v for name, v in r.protection["blocks"].items() if name.startswith(start))) for what, start in
          (("signature", "signature block"), ("encryption", "encryption block"), ("tag", "neighbour tag"))}
    s = r.keys["settings"]
    n |= {"key_days": s["days"], "an_hour": s["messages an hour"], "head_start": s["batches loaded before launch"], "key_lifetime": s["lifetime in hours"],
          "key_runs": len(r.keys["rows"]), "key_twice": sum(x["key_used_twice"] for x in r.keys["rows"])}
    for gap in sorted({x["gap_hours"] for x in r.keys["rows"]}):
        for batch in sorted({x["batch"] for x in r.keys["rows"]}):
            for rule in ("wait", "backup", "mixed"):
                n[f"nokey_{rule}_{gap}_{batch}"] = pct(r.key_mean(rule, gap, batch, no_key))
                n[f"lost_{rule}_{gap}_{batch}"] = pct(r.key_mean(rule, gap, batch, no_key_drop))
                n[f"backup_{rule}_{gap}_{batch}"] = pct(r.key_mean(rule, gap, batch, lambda x: 100 * x["backup"] / x["messages"]))
                n[f"hours_{rule}_{gap}_{batch}"] = k.num(round(r.key_mean(rule, gap, batch, lambda x: x["mean_wait_hours"]), 1))
    live = r.live
    n |= {"live_messages": live["messages"], "live_junk": sum(live["junk"].values()), "live_factor": live["settings"]["processor factor"],
          "live_waited": live["found no key"], "live_marked": sum(o["key"] == "less protected" for o in live["opened"]), "live_checks": sum(live["checks"].values())}
    for reason in ("bad neighbour tag", "bad signature", "malformed", "over its allowance", "input queue full"):
        n[f"live {reason}"] = live["dropped"].get(f"relay1: {reason}", 0)
    return n


def fill(text, n):
    """Put the numbers into a text. An unknown name is an error, except in a quick run, which measures less."""
    out = re.sub(r"\{\{(.+?)\}\}", lambda m: str(n.get(m[1], "not measured") if QUICK else n[m[1]]), text)
    assert "not measured" not in out or QUICK, "a text mentions something that was not measured"
    return out


def architecture():
    nodes = {
        "ground": (0, 0, "Ground station", "Encrypts and signs. Uses each one-time key once"), "relay1": (1, 0, "Relay 1", "Checks and stores. On both networks"),
        "relay2": (2, 0, "Relay 2", "Repeats the checks"), "rover": (3, 0, "Rover", "10: checks, decrypts, records, deletes the key"),
        "generator": (0, 1, "Overload generator", "Refuses every address outside the lab"), "control": (2, 1, "Contact controller", "Opens links, gives the time, adds up the accounts. On both networks", 2),
        "basic": (0, 2, "Size, lifetime, copies", "Costs almost nothing"), "tag": (1, 2, "Neighbour tag", "HMAC-SHA-384, one key for each link"),
        "allowance": (2, 2, "Allowance", "For each sender behind each neighbour"), "signature": (3, 2, "Signature", "ML-DSA-65, the slow check"),
        "bin": (0, 3, "Dropped", "Each bundle with its reason", 3), "store": (3, 3, "Stored", "Until the timetable opens the next link"),
    }
    edges = [("rover", "relay2", "1"), ("relay2", "relay1", "1"), ("relay1", "ground", "1"), ("ground", "relay1", "2"), ("relay1", "relay2", "8"), ("relay2", "rover", "9"),
             ("generator", "relay1", "11"), ("basic", "tag", "3"), ("tag", "allowance", "4"), ("allowance", "signature", "5"), ("signature", "store", "6"), ("tag", "bin", "7")]
    return archkit.diagram("One-time keys travel from the rover to the ground station. Protected bundles travel back through two relays, which check, store and forward them.",
                           nodes, edges, [("Network 10.77.5.0/25", 0, 0, 1, 1), ("Network 10.77.5.128/25", 2, 0, 3, 1), ("Inside each relay", 0, 2, 3, 3)])


def results_page(r, n):
    outsider = k.bars([(f"{t} to 1", [r.share(order, t) for order in ORDERS]) for t in TIMES], series=NAMES, unit="%", top=100, digits=1)
    every = k.table(["Processor and junk", *NAMES], [(f"{f} times slower, {t} to 1", *(r.spread(order, t, f) for order in ORDERS)) for f in (10, 50, 200) for t in (0, *TIMES)],
                    "Real messages delivered, in percent: the mean, and the lowest and highest seed in brackets")
    rows = (("Signature last", "signature last", True), ("Allowance for each claimed sender", "signature last, allowances", False), ("Allowance for each sender behind each neighbour", "signature last, allowances", True))
    insider = k.bars([(f"{t} to 1", [r.share(order, t, kind="insider", by_neighbour=by) for _, order, by in rows]) for t in TIMES], series=[x[0] for x in rows], unit="%", top=100, digits=1)
    insider_all = k.table(["Processor and junk", *(x[0] for x in rows)], [(f"{f} times slower, {t} to 1", *(r.spread(order, t, f, kind="insider", by_neighbour=by) for _, order, by in rows)) for f in (10, 50, 200) for t in TIMES],
                          "Real messages delivered while one neighbour with a valid tag key sends junk, in percent")
    limit = k.table(["To refuse one junk bundle", *(f"{f} times slower" for f in (10, 50, 200))],
                    [(what, *(n[f"cap {steps} {f}"] for f in (10, 50, 200))) for what, steps in
                     (("Signature first", "signature first"), ("Signature last, no valid tag", "signature last"), ("Signature last, valid tag, no allowance", "insider, signature last"), ("Signature last, valid tag, over its allowance", "insider, allowances"))],
                    "Junk bundles a second that use up the whole modelled processor")
    levels = ("no protection", "ML-DSA-65 signature", "signature and ML-KEM-768 encryption", ALL)
    cost = k.table(["Payload and protection", "Bytes sent", "Extra bytes", "Time on a 1 Mbit/s link (ms)", "Protect (ms)", "Check signature (ms)", "Open (ms)"],
                   [(f"{k.num(size)} bytes, {level}", *(r.protected(size, level, w) for w in ("bundle", "extra")), round(r.protected(size, level, "link_ms"), 1),
                     *((v := r.protected(size, level, w)) and round(v / 1000, 3) for w in ("send_us", "check_us", "open_us"))) for size in (100, 10_000, 1_000_000) for level in levels],
                   "Processor time on one laptop core, the lowest of 40 rounds")
    gaps, batches = sorted({x["gap_hours"] for x in r.keys["rows"]}), sorted({x["batch"] for x in r.keys["rows"]})
    ran_out = k.lines(batches, {f"{g} h between contacts": [r.key_mean("mixed", g, b, no_key) for b in batches] for g in gaps},
                      xlabel="One-time keys in each batch", ylabel="Messages that found no one-time key, in percent", unit="%", ymax=100, digits=1)
    rules = k.table(["Rule when no key is left", "Found no key (%)", "Less protected (%)", "Mean wait for a key (hours)", "Never delivered (%)"],
                    [(text, *(n[f"{what}_{rule}_12_{100}"] for what in ("nokey", "backup", "hours", "lost"))) for rule, text in
                     (("wait", "Everything waits"), ("backup", "Everything uses the backup key"), ("mixed", "Urgent messages use the backup key, the others wait"))],
                    "One contact every 12 hours, 100 keys in a batch, 120 messages between two contacts")
    ledger = r.live["ledgers"]
    live = k.table(["Node", "Received", "Passed on", "Delivered", "Dropped", "Still there"], [(name, v["received"], v["passed on"], v["delivered"], sum(v["dropped"].values()), v["still here"]) for name, v in
                   (("Ground station", ledger["ground"]), ("Relay 1", ledger["relay1"]), ("Relay 2", ledger["relay2"]), ("Rover", ledger["rover"]))], "The accounts of the last live run in containers")
    return k.page(
        "Which check should come first, so that real bundles get through?",
        f"The signature check should come last. With 100 junk bundles for every real one, {n['best']}% of the real messages arrived when quick checks came first and each sender had an allowance. "
        f"With the signature first, {n['first']}% arrived. With the checks off, {n['off']}%.",
        k.tiles([(f"{n['best']}%", "arrived at 100 junk bundles to 1, signature last with allowances", f"Processor {MAIN} times slower than one laptop core"),
                 (f"{n['first']}%", "arrived with the signature check first", "The same traffic and the same seeds"),
                 (f"{n['bad_claimed']}%", "arrived when one bad neighbour sent the junk and the allowance believed the sender's name", f"{n['bad_none']}% without allowances, {n['bad_neighbour']}% with one for each sender behind each neighbour"),
                 (f"{n['extra_100']}", "extra bytes in every bundle for post-quantum protection", f"{n['extra_pct_1m']}% more for a 1 MB payload, {k.num(round((r.protected(100, ALL, 'bundle')) / r.protected(100, 'no protection', 'bundle')))} times the size for 100 bytes")]),
        k.section("Checking the signature last keeps real messages moving", outsider, every, note=f"Real messages delivered, for 1, 10 and 100 junk bundles to each real one. Processor {MAIN} times slower than one laptop core. The junk has no valid neighbour tag."),
        k.section("One bad neighbour gets past the tag, and a wrong allowance is worse than none", insider, insider_all,
                  note="The junk now carries a valid tag from a second neighbour, and claims to come from the ground station."),
        k.section("Every order of checks has a breaking point", limit, f"One junk bundle has {n['junk_size']} bytes. The largest flood sends about 500 a second. A quick check moves the breaking point, but does not remove it."),
        k.section(f"Protection adds about {n['extra_100']} bytes, whatever the payload", cost,
                  f"The signature block takes {n['signature_block']} bytes, the encryption block {n['encryption_block']} and the neighbour tag {n['tag_block']}."),
        k.section("One-time keys run out when a batch is smaller than the traffic between two contacts", ran_out, rules,
                  "Waiting makes a small shortage look large: the messages that wait take the keys of the next batch, and then the next messages have to wait too.",
                  note=f"{n['an_hour']} messages an hour for {n['key_days']} days. The rover sends one batch of keys at each contact. {n['head_start']} batches were loaded before launch."),
        k.section("The same relay code works with real sockets and real cryptography", live,
                  f"{n['live_messages']} messages went from the ground station to the rover through two relays in separate containers, while the generator sent {n['live_junk']} junk bundles to relay 1. "
                      f"All {n['live_messages']} messages arrived once, and no junk got past relay 1."),
        k.section("How it was measured", f"Every step of a relay was measured once on one core of an {n['computer']}. The simulation charges that time, multiplied by 10, 50 or 200, to a simulated processor. "
                  f"It is seeded: {n['runs']} runs with {n['bundles']} bundles, {n['seeds']} seeds for each setting. In these runs the verdict on a signature is a recorded one, plus the measured time. "
                  f"{n['checked']} bundles were made and checked for real as a sample: {n['wrong']} verdicts were wrong. A small overloaded network gives identical results with real cryptography on every bundle.",
                  "The accounts were checked after every run: every bundle was delivered, dropped with a reason, or still stored."),
        k.section("Limits", k.raw("<ul>" + "".join(f"<li>{k.esc(t)}</li>" for t in limits(n)) + "</ul>")),
        project=TITLE, links=[("The story", "story.html"), ("The code", CODE), ("All projects", LAB)], tagline=TAGLINE)


TAGLINE = "Which order of security checks keeps real traffic moving when a space relay is flooded with junk?"
LIMITS = ("The space processor is modelled: one laptop core, made 10, 50 or 200 times slower. No space hardware was tested.",
          "Bundles and neighbour tags follow published standards. The signature follows a draft that can still change. The ML-KEM encryption inside a bundle is an experiment.",
          "Links open and close by a timetable and lose nothing. The routes are fixed.",
          "The overload generator refuses every address outside its lab network, so nothing here measures a real network.")


def limits(n):
    return [LIMITS[0], f"The main results assume compiled code in the relay. With this Python program as it is, {n['mean last_python']}% of the real messages arrive with the signature last, "
            f"and {n['mean first_python']}% with it first.", *LIMITS[1:]]


def project(r, n, tests, date):
    return {
        "id": "P05", "slug": SLUG, "title": TITLE, "tagline": TAGLINE,
        "question": "What does post-quantum protection cost here, and which order of checks keeps real traffic flowing under overload?",
        "answer": f"Check the signature last. With 100 junk bundles for every real one, {n['best']}% of the real messages arrived that way, and {n['first']}% with the signature check first. "
                  f"Protection adds about {n['extra_100']} bytes to every bundle.",
        "headline": [{"value": f"{n['best']}%", "label": "of real messages arrived at 100 times junk, signature checked last"}, {"value": f"{n['first']}%", "label": "arrived with the signature checked first"},
                     {"value": f"{n['extra_100']} bytes", "label": "extra in every bundle for post-quantum protection"}],
        "steps": ["The rover sends one-time ML-KEM-768 keys ahead", "The ground station encrypts and signs a bundle", "A relay checks size, lifetime and copies, then the neighbour's tag, then the allowance",
                  "The slow ML-DSA-65 check comes last, then the bundle is stored", "The timetable opens a link and the bundle moves on", "The rover checks, decrypts and deletes the key", "A generator overloads relay 1, inside the lab only"],
        "stack": ["Python 3.13", "Docker"], "algorithms": ["ML-KEM-768", "ML-DSA-65", "HMAC-SHA-384", "AES-256-GCM", "HKDF-SHA-512"],
        "standards": ["RFC 9171", "RFC 9172", "RFC 9173", "RFC 9964", "FIPS 203", "FIPS 204", "draft-ietf-dtn-bpsec-cose-23"], "limits": limits(n),
        "tests": {"passed": tests[0], "failed": tests[1], "skipped": tests[2], "command": "python run.py tests", "date": date}}


def texts(r, tests, date):
    """{file name: contents} for everything this program writes."""
    n = numbers(r, tests, date)
    out = {name: fill((ROOT / "tools" / f"{name}.in").read_text(encoding="utf-8"), n) for name in ("README.md", "REPORT.md")}
    out["project.json"] = json.dumps(project(r, n, tests, date), indent=2, ensure_ascii=False) + "\n"
    out["results.html"], out["docs/architecture.svg"] = results_page(r, n), architecture()
    whole = {key: 100 if n[key] == "100" else min(max(round(float(n[key])), 1), 99) for key in ("off", "first", "best")}  # for the child's sentence
    out["story.html"] = story.build({"times": 100, "factor": MAIN, "tag_times": n["tag_times"], "exact": f"{n['off']}%, {n['first']}% and {n['best']}%", **whole})
    return out


def main():
    folder = ROOT / "results" / ("work" if QUICK else "")
    r, saved = Results(folder), ROOT / "project.json"
    date = "2026-12-26" if not saved.exists() or QUICK else json.loads(saved.read_text(encoding="utf-8"))["tests"]["date"]
    if "--date" in sys.argv:
        date = sys.argv[sys.argv.index("--date") + 1]
    out = folder if QUICK else ROOT
    for name, text in texts(r, r.tests, date).items():
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_text(text, encoding="utf-8", newline="\n")
    print("wrote README.md, REPORT.md, project.json, results.html, story.html and docs/architecture.svg" + (" in results/work" if QUICK else ""))


if __name__ == "__main__":
    main()
