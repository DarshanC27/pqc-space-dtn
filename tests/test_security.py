"""Stage 3: signatures, tags, encryption and one-time keys."""
import hmac
import json
import os
import unittest
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA87PrivateKey

from common import LINKS, RealNodes
from spacenet import bpsec, bundle, cbor, onetime, work
from spacenet.bpsec import MAC0, SIGN1, SecurityError
from spacenet.bundle import BCB, BIB, HOP_COUNT, PREVIOUS_NODE, PRIORITY, Block, BundleError
from spacenet.cbor import encode
from spacenet.relay import KEY_USED, Arrival

VECTORS = json.loads((Path(__file__).parent / "vectors" / "bpsec-cose-23.json").read_text(encoding="utf-8"))


def spans(b):
    """Which bytes of an encoded bundle belong to which block: [(name, start, end)]."""
    out, at = [("primary block", 1, 1 + len(b.primary.raw))], 1 + len(b.primary.raw)
    names = {PRIORITY: "priority", HOP_COUNT: "hop count", PREVIOUS_NODE: "previous node", BCB: "encryption block", 1: "payload"}
    for x in b.blocks:
        name = names.get(x.type) or ("signature block" if x.number == 3 else "neighbour tag")
        out.append((name, at, at + len(x.encode())))
        at += len(x.encode())
    return out


def changes_to(data):
    """Which bits to change in each byte: all eight, but only one inside a long random field (signature, ciphertext, key)."""
    long = [False] * len(data)
    for size in (3309, 1088):
        head = b"\x59" + size.to_bytes(2)
        if (at := data.find(head)) >= 0:
            long[at + 11:at + 3 + size - 8] = [True] * (size - 16)
    return [(i, [i % 8] if long[i] else range(8)) for i in range(len(data))]


class Security(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nodes = RealNodes([("station2", "relay1")])
        cls.signers = cls.nodes.secrets["relay1"].signers

    def test_signature_example_from_the_draft(self):
        """Our signed bytes are right: the ML-DSA-87 signature in example A.10 of the draft is valid, and changed ones are not"""
        b = bundle.decode(bytes.fromhex(VECTORS["A.10"]))
        key = MLDSA87PrivateKey.from_seed_bytes(bytes.fromhex(VECTORS["A.10 seed"])).public_key()
        block, asb, raw = bpsec._find(b, 1, SIGN1)
        header, message = bpsec._message(raw, 4)
        self.assertEqual(header, {1: -50})
        data = bpsec._structure("Signature1", message[0], bpsec.external_aad(b, block, 1, asb.source, asb.scope), b.payload)
        key.verify(message[3], data)
        with self.assertRaises(Exception):
            key.verify(message[3], data[:-1] + b"p")

    def test_tag_examples_from_the_draft(self):
        """Our tagged bytes are right: the HMAC-SHA-384 tags in examples A.1 (payload) and A.13 (primary block) come out the same"""
        for name, target in (("A.1", 1), ("A.13", 0)):
            b = bundle.decode(bytes.fromhex(VECTORS[name]))
            block = b.block(BIB)
            asb = bpsec.read_asb(block.data)
            header, message = bpsec._message(asb.results[0][1], 4)
            payload = b.payload if target else b.primary.raw
            data = bpsec._structure("MAC0", message[0], bpsec.external_aad(b, block, target, asb.source, asb.scope), payload)
            self.assertEqual(hmac.digest(bytes.fromhex(VECTORS["A.1 key"]), data, "sha384"), message[3], name)
            # A slip in version 23 of the draft: A.13 is about target 0, and its tag is right for 0, but its bytes say 1.
            self.assertEqual(asb.targets, [1], name)

    def test_every_byte_counts(self):
        """Every byte of a bundle was changed in turn, and every bit outside the long random fields. The relay refused all but 4 bits, which RFC 9172 says to ignore; the signature alone also misses the three blocks that change at each hop"""
        r1, sent = self.nodes.at["relay1"], self.nodes.message(b"Drive 3 metres north and stop.")
        where, by_tag, by_signature = spans(self.nodes.at_relay1(sent).bundle), [], []
        self.assertEqual(where[-1][2] + 1, len(sent.wire))
        for i, bits in changes_to(sent.wire):
            wire = bytearray(sent.wire)
            for bit in bits:
                wire[i] = sent.wire[i] ^ 1 << bit
                a = r1.read(Arrival(len(wire), wire=bytes(wire)))
                if not a.fault and r1.tag(a) is None:
                    by_tag.append((i, bit))
                if not a.fault and r1.signature(a) is None:
                    by_signature.append((i, bit))
        name = lambda i: next(n for n, start, end in where if start <= i < end)
        by = {}
        for i, bit in by_signature:
            by.setdefault(name(i), []).append((i, bit))
        self.assertEqual(set(by), {"signature block", "hop count", "previous node", "neighbour tag"})
        # what is left are the reserved bits of one byte: the flags of the security context
        for left, block in ((by_tag, "neighbour tag"), (by["signature block"], "signature block")):
            self.assertEqual([bit for _, bit in left], [1, 2, 3, 4], block)
            self.assertEqual({(name(i), sent.wire[i - 1:i + 1].hex()) for i, _ in left}, {(block, "0301")})  # context 3, flags 1

    def test_every_encrypted_byte_counts(self):
        """Every byte of the encrypted payload and of its encryption block was changed in turn: decryption alone refused all but the same reserved bits"""
        b = bundle.decode(self.nodes.message(b"Point the antenna at relay 2.").wire)
        block, opened = b.block(BCB), []
        for old in (b.blocks[-1], block):
            for i, bits in changes_to(old.data):
                data = bytearray(old.data)
                for bit in bits:
                    data[i] = old.data[i] ^ 1 << bit
                    changed = b.replacing(Block(old.type, old.number, bytes(data), old.flags))
                    try:
                        *_, name, key_class, _ = bpsec.lock(changed)
                        bpsec.decrypt(changed, self.nodes.keys.find(name, key_class))
                        opened.append((old.number, i, bit))
                    except BundleError:
                        pass
        self.assertEqual(opened, [(2, 3, bit) for bit in range(1, 5)])  # the signature covers this block, so it refuses them

    def test_blocks_cannot_be_moved(self):
        """Taking out, adding or swapping a block breaks the signature: also the encrypted payload of another bundle"""
        b, other = (bundle.decode(self.nodes.message(text).wire).without(7) for text in (b"first", b"other"))
        bpsec.check_signature(b, self.signers)
        changes = {"without the priority": b.without(4), "without the encryption": b.without(2), "with an extra block": b.adding(Block(200, 9, b"x")),
                   "another payload": b.replacing(other.blocks[-1]), "another payload and its key": b.replacing(other.blocks[-1]).replacing(other.block(BCB)),
                   "another signature": b.replacing(other.numbered(3)), "another primary block": bundle.Bundle(other.primary, b.blocks), "no signature": b.without(3)}
        for what, changed in changes.items():
            with self.assertRaises(BundleError, msg=what):
                bpsec.check_signature(changed, self.signers)

    def test_signing_for_somebody_else(self):
        """A node with a real signing key can't sign in the name of another node, and an unknown key is refused"""
        m = (b"obey me", 2, 0, 1, 10**6)
        for signer in ("rover", "stranger"):
            key = self.nodes.secrets["rover"].signing if signer == "rover" else work.provision(["ground"], [("ground", "relay1")])["ground"].signing
            for kid in (key[0], self.nodes.secrets["ground"].signing[0]):
                b = work.build("ground", "dtn://rover/data", *m[:2], 0, 1, 10**6, (kid, key[1]))
                with self.assertRaises(SecurityError):
                    bpsec.check_signature(b, self.signers)

    def test_rules_of_rfc_9172(self):
        """Our bundles keep the rules of RFC 9172: no block is both signed and encrypted, no target has two signatures, and the encryption block is marked"""
        b = bundle.decode(self.nodes.message(b"x" * 500).wire)
        signed = [t for x in b.blocks if x.type == BIB for t in bpsec.read_asb(x.data).targets]
        hidden = bpsec.read_asb(b.block(BCB).data).targets
        self.assertEqual((sorted(signed), hidden), ([0, 6], [1]))       # primary block and previous node; the payload
        self.assertEqual({b.numbered(t).type if t else 0 for t in signed} & {BIB, BCB}, set())
        self.assertTrue(b.block(BCB).flags & 1 and b.primary.flags & 4)  # copied into every fragment; must not be fragmented
        twice = b.adding(Block(BIB, 9, b.numbered(3).data))
        with self.assertRaisesRegex(SecurityError, "two integrity blocks"):
            bpsec.check_signature(twice, self.signers)

    def test_tag_belongs_to_one_link(self):
        """A neighbour tag is only good for its own link, in its own direction, from its own sender"""
        sent = self.nodes.message(b"hello")
        self.assertIsNone(self.nodes.at["relay1"].tag(self.nodes.at_relay1(sent)))
        for name in ("ground", "relay2", "rover"):
            node = self.nodes.at[name]
            self.assertEqual(node.tag(node.read(Arrival(sent.size, wire=sent.wire))), "bad neighbour tag")

    def test_relays_cannot_read(self):
        """The payload is not in the bytes that the relays see, and no relay holds a key that opens it"""
        text = b"Only the rover may read this. " * 4
        sent = self.nodes.message(text)
        self.assertNotIn(text[:16], sent.wire)
        for name in ("relay1", "relay2"):
            self.assertIsNone(self.nodes.secrets[name].signing)
            self.assertIsNone(self.nodes.at[name].keys)

    def test_one_time_keys(self):
        """Every one-time key is used once: the pool never gives it again, a second batch with the same keys adds none, and the rover deletes it"""
        keys, pool = onetime.KeyStore(), onetime.KeyPool("wait")
        backup, publics = onetime.read_batch(keys.new_batch(5))
        self.assertEqual((pool.add(backup, publics), pool.add(backup, publics)), (5, 0))
        rover, ground = work.Real(self.nodes.secrets["rover"], keys), self.nodes.secrets["ground"].signing
        used = []
        for n in range(5):
            lock = pool.take(1)
            used.append(lock[0])
            b = work.build("ground", "dtn://rover/data", b"message", 1, 0, n, 10**6, ground, lock)
            a = rover.facts(Arrival(0), b)
            self.assertIsNone(rover.deliver(a, 0))
            self.assertNotIn(lock[0], keys.unused)
            self.assertEqual(rover.deliver(a, 0), KEY_USED)             # the same bundle again: its key is gone
        self.assertEqual((len(set(used)), pool.take(1), pool.add(backup, publics), pool.take(1), keys.unused), (5, None, 0, None, {}))

    def test_rule_for_no_key(self):
        """When the keys run out: urgent messages use the backup key and are marked as less protected, the others wait"""
        keys = onetime.KeyStore()
        empty = lambda rule: (p := onetime.KeyPool(rule), p.add(*onetime.read_batch(keys.new_batch(0))))[0]
        given = {rule: [(empty(rule).take(priority) or (0, 0, None))[2] for priority in (0, 1, 2)] for rule in onetime.RULES}
        self.assertEqual(given, {"wait": [None] * 3, "backup": [bpsec.BACKUP] * 3, "mixed": [None, None, bpsec.BACKUP]})
        rover = work.Real(self.nodes.secrets["rover"], keys)
        for n in range(2):  # the backup key may be used again, but each bundle still gets its own secret
            b = work.build("ground", "dtn://rover/data", b"stop", 2, 0, n, 10**6, self.nodes.secrets["ground"].signing, empty("mixed").take(2))
            self.assertIsNone(rover.deliver(rover.facts(Arrival(0), b), 0))
        self.assertEqual([o[2] for o in rover.opened], ["less protected"] * 2)

    def test_broken_key_batches(self):
        """A batch of keys that is not well formed is refused as a whole"""
        good = onetime.KeyStore().new_batch(1)
        for bad in (b"", good[:-1], encode([1, b"short", []]), encode([1, None, []]), encode(5)):
            with self.assertRaises(SecurityError):
                onetime.read_batch(bad)
