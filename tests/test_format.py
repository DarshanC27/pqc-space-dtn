"""Stage 1: writing bundles, reading them, and refusing broken ones."""
import json
import random
import unittest
from pathlib import Path

import cbor2

from spacenet import bpsec, bundle, cbor
from spacenet.bundle import BIB, HOP_COUNT, PRIORITY, Block, Bundle, BundleError, Primary, crc
from spacenet.cbor import encode

VECTORS = json.loads((Path(__file__).parent / "vectors" / "bpsec-cose-23.json").read_text(encoding="utf-8"))
EXAMPLES = [bytes.fromhex(VECTORS[n]) for n in ("original bundle", "A.1", "A.10", "A.13")]


def value(rng, depth=0):
    """A random value of the kinds that bundles use."""
    kind = rng.randrange(5 if depth > 2 else 7)
    if kind < 2:
        return rng.choice((1, -1)) * rng.randrange(1 << rng.choice((4, 5, 8, 9, 16, 17, 32, 33, 63)))
    if kind == 2:
        return rng.randbytes(rng.choice((0, 3, 23, 24, 255, 256, 300)))
    if kind == 3:
        return "".join(rng.choice("abc/~é☂") for _ in range(rng.randrange(30)))
    if kind == 4:
        return None
    if kind == 5:
        return [value(rng, depth + 1) for _ in range(rng.randrange(5))]
    return {rng.randrange(-24, 24): value(rng, depth + 1) for _ in range(rng.randrange(5))}


def plain(payload=b"hello", crc_type=2, **more):
    return Bundle(Primary("dtn://rover/data", "dtn://ground/", 1000, 1, 5000, crc_type=crc_type, **more),
                  [Block(PRIORITY, 4, encode(1)), Block(HOP_COUNT, 5, encode([8, 0])), Block(bundle.PAYLOAD, 1, payload)])


class Format(unittest.TestCase):
    def test_cbor_agrees_with_another_library(self):
        """2,000 random values are encoded exactly as the cbor2 library does, and both read them back"""
        rng = random.Random(1)
        for _ in range(2000):
            v = value(rng)
            raw = encode(v)
            self.assertEqual(raw, cbor2.dumps(v, canonical=True))
            self.assertEqual(cbor.decode(raw), v)
            self.assertEqual(cbor2.loads(raw), v)

    def test_cbor_refuses_other_encodings(self):
        """A value has one allowed encoding: long forms, unsorted or repeated keys, tags and extra bytes are refused"""
        for bad in ("1817", "190018", "1a0000ffff", "1b00000000ffffffff", "5f4101ff", "9f01ff", "a201000100", "a2010000 00".replace(" ", ""),
                    "c101", "f94000", "f5", "f7", "0101", "", "44010203", "82 01".replace(" ", ""), "61ff", "9bffffffffffffffff", "81" * 9 + "01", "a1616101", "1c"):
            with self.assertRaises(cbor.CborError, msg=bad):
                cbor.decode(bytes.fromhex(bad))

    def test_crc(self):
        """The CRC functions give the published check values"""
        self.assertEqual(crc(1, b"123456789").hex(), "906e")
        self.assertEqual(crc(2, b"123456789").hex(), "e3069283")

    def test_round_trip(self):
        """A bundle survives a round trip, with each CRC type and payloads from 0 bytes to 100 KB"""
        for size in (0, 1, 23, 24, 1000, 100_000):
            for kind in (1, 2):
                b = plain(bytes(size), kind)
                b.blocks[-1].crc_type = 0 if size > 1000 else kind
                again = bundle.decode(b.encode())
                self.assertEqual(again.encode(), b.encode())
                self.assertEqual((again.payload, again.primary.id, again.priority), (bytes(size), ("dtn://ground/", 1000, 1), 1))

    def test_examples_from_the_draft(self):
        """The four example bundles of the BPSec COSE draft are read, and written back byte for byte"""
        for raw in EXAMPLES:
            b = bundle.decode(raw)
            self.assertEqual((b.primary.dest, b.primary.source, b.payload), ("dtn://dst/svc", "dtn://src/svc", b"\x65hello"))
            again = Bundle(Primary(b.primary.dest, b.primary.source, b.primary.created, b.primary.seq, b.primary.lifetime, b.primary.report_to,
                                   b.primary.flags, b.primary.crc_type), b.blocks)
            self.assertEqual(again.encode(), raw)

    def test_broken_bundles(self):
        """Bundles that break a rule of RFC 9171 are refused, each for its own reason"""
        good, payload = plain(), Block(1, 1, b"x")
        primary = lambda i, v: Primary("dtn://a/", "dtn://b/", 1, 1, 1, crc_type=0, raw=encode([7, 4, 0, [1, "//a/"], [1, "//b/"], [1, "//b/"], [1, 1], 1][:i] + v))
        cases = {
            "does not start like a bundle": good.encode()[1:],
            "ends too early": good.encode()[:-1],
            "extra bytes": good.encode() + b"\0",
            "no payload": Bundle(good.primary, good.blocks[:-1]).encode(),
            "not the last block": Bundle(good.primary, [payload, Block(PRIORITY, 4, b"\1")]).encode(),
            "bad block number": Bundle(good.primary, [Block(PRIORITY, 4, b"\1"), Block(HOP_COUNT, 4, encode([8, 0])), payload]).encode(),
            "repeated": Bundle(good.primary, [Block(PRIORITY, 4, b"\1"), Block(PRIORITY, 5, b"\1"), payload]).encode(),
            "neither a CRC nor a BIB": Bundle(plain(crc_type=0).primary, good.blocks).encode(),
            "wrong CRC": good.encode().replace(b"//rover/", b"//Rover/"),
            "not Bundle Protocol version 7": b"\x9f" + encode([6, 4, 0, [1, "//a/"], [1, "//b/"], [1, "//b/"], [1, 1], 1]) + payload.encode() + b"\xff",
            "fragments": Bundle(primary(1, [5, 0, [1, "//a/"], [1, "//b/"], [1, "//b/"], [1, 1], 1]), [payload]).encode(),
            "wrong number of fields": Bundle(primary(8, [b""]), [payload]).encode(),
            "not an address": Bundle(primary(3, [[2, [1, 1]], [1, "//b/"], [1, "//b/"], [1, 1], 1]), [payload]).encode(),
            "badly formed dtn address": Bundle(primary(3, [[1, "a"], [1, "//b/"], [1, "//b/"], [1, 1], 1]), [payload]).encode(),
            "bad time": Bundle(primary(6, [[1, -1], 1]), [payload]).encode(),
            "bad hop count": Bundle(good.primary, [Block(HOP_COUNT, 5, encode([0, 0])), payload]).encode(),
            "bad priority": Bundle(good.primary, [Block(PRIORITY, 4, encode(3)), payload]).encode(),
            "too many blocks": Bundle(good.primary, [*(Block(200, n, b"") for n in range(2, 20)), payload]).encode(),
            "no creation time and no age": Bundle(Primary("dtn://a/", "dtn://b/", 0, 1, 1, crc_type=2), [payload]).encode(),
        }
        for reason, raw in cases.items():
            with self.assertRaises(BundleError, msg=reason) as e:
                bundle.decode(raw)
            self.assertIn(reason, str(e.exception))

    def test_random_damage(self):
        """20,000 randomly damaged bundles: each is refused cleanly, or was still in the one allowed form"""
        rng, kept = random.Random(2), 0
        sources = [*EXAMPLES[:2], EXAMPLES[3], plain().encode()]
        for _ in range(20_000):
            raw = bytearray(rng.choice(sources))
            for _ in range(rng.choice((1, 1, 2, 5))):
                i, how = rng.randrange(len(raw)), rng.randrange(3)
                if how == 0:
                    raw[i] = rng.randrange(256)
                elif how == 1:
                    del raw[i]
                else:
                    raw.insert(i, rng.randrange(256))
            raw = bytes(raw)
            try:
                b = bundle.decode(raw)
                for x in b.blocks:
                    if x.type == BIB:
                        bpsec.read_asb(x.data)
            except BundleError:
                continue
            kept += 1
            self.assertEqual(b.encode(), raw)
        self.assertLess(kept, 2_000)
