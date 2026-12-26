"""The work that touches the contents of a bundle, done for real.

`Secrets` is what one node holds. `Real` is given to relay.Node. The big simulation uses sim.Recorded instead, which has
the same methods and answers from recorded verdicts.
"""
import os

from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey

from . import bpsec, bundle, onetime
from .bpsec import BACKUP, SecurityError
from .bundle import HOP_COUNT, PREVIOUS_NODE, PRIORITY, Block, Bundle, BundleError, Primary, eid
from .cbor import encode
from .relay import BAD_SIGNATURE, BAD_TAG, CANNOT_OPEN, KEY_USED, MALFORMED, Arrival

START = 851_558_400_000          # 26 December 2026, 00:00 UTC, in milliseconds since the start of 2000 ("DTN time")
FIRST_NUMBER = 1 << 16           # sequence numbers start here, so that they always take the same number of bytes
HOP_LIMIT = 8


def node_id(name):
    return f"dtn://{name}/"


def node_name(address):
    return address[6:].split("/")[0]


class Secrets:
    """The keys of one node: its signing key, the public keys it trusts, and one tag key for each neighbour."""

    def __init__(self, name):
        self.name, self.signing, self.signers, self.tags_in, self.tags_out = name, None, {}, {}, {}


def provision(signers, links):
    """Make fresh keys for a network. Returns {node: Secrets}. In a real mission this happens before launch."""
    nodes = {n: Secrets(n) for n in {*signers, *(x for link in links for x in link)}}
    for name in signers:
        key, kid = MLDSA65PrivateKey.generate(), f"{name[0]}-s1".encode()
        nodes[name].signing = kid, key
        for other in nodes.values():
            other.signers[node_id(name)] = {kid: key.public_key()}
    for i, (a, b) in enumerate(links):
        for sender, receiver in ((a, b), (b, a)):  # one key for each direction
            key, kid = os.urandom(48), f"{sender[-1]}-{i:02}".encode()
            nodes[sender].tags_out[receiver] = kid, key
            nodes[receiver].tags_in[node_id(sender)] = {kid: key}
    return nodes


def build(source, dest, payload, priority, created_ms, seq, lifetime_ms, signing, lock=None):
    """A protected bundle, ready for its first hop. lock: (key name, public key, class), or None to leave it readable."""
    b = Bundle(Primary(dest, node_id(source), START + created_ms, seq, lifetime_ms),
               [Block(PRIORITY, 4, encode(priority)), Block(bundle.PAYLOAD, 1, payload)])
    if lock:
        name, public, key_class = lock
        b = bpsec.encrypt(b, public, name, key_class)
    kid, key = signing
    return bpsec.sign(b, key, kid).adding(Block(HOP_COUNT, 5, encode([HOP_LIMIT, 0])))


class Real:
    def __init__(self, secrets, keys=None, pool=None):
        self.secrets, self.name, self.keys, self.pool = secrets, secrets.name, keys, pool
        self.opened = []            # what the rover has read: (bundle id, payload, key class, time)
        self.on_keys = lambda now: None  # called when the ground has received new keys
        self.last_error = None      # the exact reason behind the last refusal, for tests and logs

    def facts(self, a, b):
        """Fill in what the cheap checks need."""
        hops, p = b.block(HOP_COUNT), b.primary
        a.id, a.source, a.dest, a.priority, a.bundle = p.id, node_name(p.source), node_name(p.dest), b.priority, b
        a.neighbour = node_name(b.previous_node) if b.block(PREVIOUS_NODE) else None
        a.expires = (p.created - START + p.lifetime) * 1000
        limit, count = bundle.cbor.decode(hops.data) if hops else (HOP_LIMIT, 0)
        a.hops_left = limit - count + 1
        return a

    def read(self, a):
        try:
            return self.facts(a, bundle.decode(a.wire))
        except BundleError as e:
            self.last_error, a.fault = str(e), MALFORMED
            return a

    def _try(self, check, reason, *args):
        try:
            check(*args)
        except BundleError as e:
            self.last_error = str(e)
            return reason

    def tag(self, a):
        return self._try(bpsec.check_tag, BAD_TAG, a.bundle, self.secrets.tags_in)

    def signature(self, a):
        return self._try(bpsec.check_signature, BAD_SIGNATURE, a.bundle, self.secrets.signers)

    def _new(self, b, label):
        a = self.facts(Arrival(0, label=label), b)
        a.neighbour = self.name
        return a

    def make(self, m, dest, lock):
        """Protect one message."""
        return self._new(build(self.name, f"dtn://{dest}/data", m.payload, m.priority, m.created // 1000,
                               FIRST_NUMBER + m.number, m.lifetime // 1000, self.secrets.signing, lock), m.label)

    def make_batch(self, count, number, now, lifetime):
        """The bundle that carries `count` new one-time keys: signed, and readable by everybody."""
        return self._new(build(self.name, "dtn://ground/keys", self.keys.new_batch(count), onetime.URGENT, now // 1000,
                               FIRST_NUMBER + number, lifetime // 1000, self.secrets.signing), "keys")

    def forward(self, a, hop):
        """Take off the last hop's blocks, count this hop, name this node, and add a tag for the next node."""
        b, me = a.bundle, node_id(self.name)
        old_tag = [x.number for x in b.blocks if x.type == bundle.BIB and x.number == 7]
        b = b.without(*old_tag, *(x.number for x in b.blocks if x.type == PREVIOUS_NODE))
        limit, count = bundle.cbor.decode(b.block(HOP_COUNT).data)
        b = b.replacing(Block(HOP_COUNT, b.block(HOP_COUNT).number, encode([limit, count + 1])))
        kid, key = self.secrets.tags_out[hop]
        b = bpsec.tag(b.adding(Block(PREVIOUS_NODE, 6, encode(eid(me)))), me, key, kid)
        wire = b.encode()
        return Arrival(len(wire), id=a.id, source=a.source, dest=a.dest, neighbour=self.name, priority=a.priority,
                       expires=a.expires, wire=wire, label=a.label)

    def crossing(self, a):
        """What the other end of a link gets: the bytes and nothing else."""
        return Arrival(len(a.wire), wire=a.wire, label=a.label)

    def deliver(self, a, now):
        if self.pool is not None:        # the ground: a batch of one-time keys
            reason = self._try(lambda: self.pool.add(*onetime.read_batch(a.bundle.payload)), CANNOT_OPEN)
            if reason is None:
                self.on_keys(now)
            return reason
        try:                             # the rover: a message
            *_, name, key_class, _ = bpsec.lock(a.bundle)
            key = self.keys.find(name, key_class)
        except SecurityError as e:
            self.last_error = str(e)
            return KEY_USED
        try:
            payload = bpsec.decrypt(a.bundle, key)
        except SecurityError as e:
            self.last_error = str(e)
            return CANNOT_OPEN
        self.keys.finished_with(name, key_class)
        self.opened.append((a.id, payload, "less protected" if key_class == BACKUP else "one-time key", now))
        return None
