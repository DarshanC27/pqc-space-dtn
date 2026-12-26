"""Times every step on real bundles, on this computer.

  measure.py costs                 results/costs.json: the times that the simulated processor uses
  measure.py protection [--quick]  results/protection.json: what protection costs in bytes and in time

Each time is processor time of this one thread. Every step is timed again and again in turn, and the lowest round counts,
so that other programs on the computer disturb the times as little as possible.
"""
import hmac
import os
import platform
import sys
import time

import cbor2

from common import RealNodes, save
from spacenet import bpsec, bundle, relay, work
from spacenet.bundle import HOP_COUNT, PREVIOUS_NODE, PRIORITY, Block, Bundle, Primary
from spacenet.cbor import encode

QUICK = "--quick" in sys.argv
PAYLOADS = (100, 1_000, 10_000, 100_000, 1_000_000)


def lowest(jobs, rounds, slice_ns=15_000_000):
    """jobs: {name: function}. Returns {name: nanoseconds for one call}, the lowest average of all rounds."""
    clock, calls, best = time.thread_time_ns, {}, {}
    for name, f in jobs.items():
        f()
        began = clock()
        f()
        calls[name] = max(1, slice_ns // max(300, clock() - began))
    for _ in range(rounds):
        for name, f in jobs.items():
            n = calls[name]
            began = clock()
            for _ in range(n):
                f()
            spent = (clock() - began) // n
            best[name] = min(best.get(name, spent), spent)
    return best


def computer():
    name = platform.processor()
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as f:
            name = next((line.split(":", 1)[1].strip() for line in f if line.startswith("model name")), name)
    except OSError:
        pass
    return name


def costs():
    """Two tables. "compiled": only the operations that run as compiled code, as they would on a spacecraft: decoding the
    CBOR, the HMAC, the signature check, opening the payload. "python": the whole steps of this program."""
    nodes, jobs, wire = RealNodes(), {}, {}
    nodes.keys.finished_with = lambda *_: None  # keep the key, so that the same bundle can be opened again
    r1, rover = nodes.at["relay1"], nodes.at["rover"]

    def prepare(size):
        sent = nodes.message(os.urandom(size))
        a = nodes.at_relay1(sent)
        assert a.fault is None and r1.tag(a) is None and r1.signature(a) is None, r1.last_error
        kid, signature, signed = bpsec.signed_data(a.bundle)
        public = nodes.secrets["relay1"].signers["dtn://ground/"][kid]
        previous = a.bundle.block(PREVIOUS_NODE)
        tag_block, asb, raw = bpsec._find(a.bundle, previous.number, bpsec.MAC0)
        tagged = bpsec._structure("MAC0", encode({1: 6}), bpsec.external_aad(a.bundle, tag_block, previous.number, asb.source, asb.scope), previous.data)
        [key] = nodes.secrets["relay1"].tags_in["dtn://ground/"].values()
        items = cbor2.loads(a.wire)
        node = relay.Node("relay1", r1, relay.ORDERS["signature last, allowances"], {"rover": "relay2"}, relay.Allowance(10**9, 10**9))
        assert node._basic(a, 1) is None and node._allowance(a, 1) is None
        private, wire[size] = nodes.keys.backup, len(a.wire)

        def deliver():
            rover.opened.clear()
            assert rover.deliver(a, 0) is None, rover.last_error

        steps = {
            "read": (lambda: cbor2.loads(a.wire), lambda: r1.read(r1.crossing(sent))),
            "basic": (lambda: node._basic(a, 1),) * 2,
            "tag": (lambda: hmac.digest(key, tagged, "sha384"), lambda: r1.tag(a)),
            "allowance": (lambda: node._allowance(a, 1),) * 2,
            "signature": (lambda: public.verify(signature, signed), lambda: r1.signature(a)),
            "forward": (lambda: (cbor2.dumps(items), hmac.digest(key, tagged, "sha384")), lambda: r1.forward(a, "relay2")),
            "deliver": (lambda: bpsec.decrypt(a.bundle, private), deliver),
        }
        for step, pair in steps.items():
            jobs["compiled", step, size], jobs["python", step, size] = pair

    for size in PAYLOADS:
        prepare(size)
    best = lowest(jobs, 40)
    steps = list(dict.fromkeys(step for _, step, _ in jobs))
    profiles = {p: {s: [[wire[size], best[p, s, size]] for size in PAYLOADS] for s in steps} for p in ("compiled", "python")}
    for size in PAYLOADS:
        print(f"payload {size:>9,} bytes, bundle {wire[size]:>9,} bytes:", ", ".join(
            f"{s} {best['compiled', s, size] / 1000:.1f}/{best['python', s, size] / 1000:.1f}" for s in steps), "µs (compiled/python)")
    save("costs.json", {"computer": computer(), "unit": "[bundle size in bytes, nanoseconds of processor time]", "profiles": profiles})


def protection():
    """Experiment (a): the same message with no protection, signed, signed and encrypted, and with the neighbour's tag."""
    nodes, rows, jobs = RealNodes(), [], {}
    ground, signing = nodes.secrets["ground"], nodes.secrets["ground"].signing
    signers, lock = ground.signers, nodes.pool.take(1)
    kid, tag_key = ground.tags_out["relay1"]

    def plain(payload, protected):
        # RFC 9171: a primary block without a signature has to carry a CRC
        return Bundle(Primary("dtn://rover/data", "dtn://ground/", work.START, work.FIRST_NUMBER, 3_600_000, crc_type=0 if protected else 2),
                      [Block(PRIORITY, 4, encode(1)), Block(HOP_COUNT, 5, encode([8, 0])), Block(bundle.PAYLOAD, 1, payload)])

    def signed(payload):
        return bpsec.sign(plain(payload, True), signing[1], signing[0])

    def both(payload):
        return bpsec.sign(bpsec.encrypt(plain(payload, True), lock[1], lock[0], lock[2]), signing[1], signing[0])

    def with_tag(payload):
        return bpsec.tag(both(payload).adding(Block(PREVIOUS_NODE, 6, encode(bundle.eid("dtn://ground/")))), "dtn://ground/", tag_key, kid)

    def prepare(size):
        payload, base = os.urandom(size), None
        for name, make in (("no protection", lambda p: plain(p, False)), ("ML-DSA-65 signature", signed),
                           ("signature and ML-KEM-768 encryption", both), ("signature, encryption and neighbour tag", with_tag)):
            wire = make(payload).encode()
            base = base or len(wire)
            rows.append({"payload": size, "protection": name, "bundle": len(wire), "extra": len(wire) - base,
                         "link_ms": round(len(wire) * 8 / 1000, 3)})
            jobs["send_us", size, name] = lambda make=make: make(payload).encode()
            if name != "no protection":
                jobs["check_us", size, name] = lambda wire=wire: bpsec.check_signature(bundle.decode(wire), signers)
            if "encryption" in name:
                got = bundle.decode(wire)
                assert bpsec.decrypt(got, nodes.keys.backup) == payload
                jobs["open_us", size, name] = lambda got=got: bpsec.decrypt(got, nodes.keys.backup)

    for size in (100, 10_000, 1_000_000):
        prepare(size)
    best = lowest(jobs, 5 if QUICK else 40)
    for row in rows:
        for what in ("send_us", "check_us", "open_us"):
            ns = best.get((what, row["payload"], row["protection"]))
            row[what] = ns and ns / 1000
        print(row)
    parts = {}
    b = with_tag(bytes(100))
    for block, what in ((2, "encryption block (ML-KEM-768 ciphertext inside)"), (3, "signature block (ML-DSA-65 inside)"), (7, "neighbour tag block (HMAC-SHA-384 inside)")):
        parts[what] = len(b.numbered(block).encode())
    parts["AES-GCM tag added to the payload"] = len(b.payload) - 100
    save("protection.json", {"computer": computer(), "link": "1 Mbit/s", "rows": rows, "blocks": parts})


if __name__ == "__main__":
    {"costs": costs, "protection": protection}[sys.argv[1]]()
