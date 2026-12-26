"""One-time ML-KEM-768 keys (this project's experiment).

The rover makes a batch of key pairs, signs the public halves and sends them ahead. The ground station uses each key for
one bundle and forgets it. The rover deletes the private half once it has opened that bundle, so somebody who takes the
rover's memory later can't open old messages.

The rule for when the ground has no one-time key left is one of RULES. The default is "mixed".
"""
from collections import deque
from hashlib import sha256

from cryptography.hazmat.primitives.asymmetric.mlkem import MLKEM768PrivateKey, MLKEM768PublicKey

from . import cbor
from .bpsec import BACKUP, ONE_TIME, SecurityError

RULES = {
    "wait": "Every bundle waits for a new key.",
    "backup": "Every bundle goes at once with the long-lived backup key, marked as less protected.",
    "mixed": "Urgent bundles go at once with the backup key, marked as less protected. The others wait.",
}
URGENT = 2


def key_name(public_bytes):
    return sha256(public_bytes).digest()[:16]


class KeyPool:
    """The sender's side. A key leaves the pool when it is used and can never come back."""

    def __init__(self, rule="mixed"):
        self.rule, self.fresh, self.ever_seen, self.backup, self.taken = rule, deque(), set(), None, []

    def add(self, backup, keys):
        """backup: (name, key) or None. keys: [(name, key)]. Names seen before are ignored, so replays add nothing."""
        self.backup = backup or self.backup
        added = 0
        for name, key in keys:
            if name not in self.ever_seen:
                self.ever_seen.add(name)
                self.fresh.append((name, key))
                added += 1
        return added

    def take(self, priority):
        """Returns (name, key, class), or None if this bundle has to wait."""
        if self.fresh:
            name, key = self.fresh.popleft()
            self.taken.append(name)
            return name, key, ONE_TIME
        if self.backup and (self.rule == "backup" or self.rule == "mixed" and priority == URGENT):
            return *self.backup, BACKUP
        return None


class KeyStore:
    """The receiver's side: private keys, each deleted when its bundle has been opened."""

    def __init__(self):
        self.backup = MLKEM768PrivateKey.generate()
        self.backup_name = key_name(self.backup.public_key().public_bytes_raw())
        self.unused, self.opened, self.batches = {}, 0, 0

    def new_batch(self, count):
        """Make `count` one-time keys. Returns the payload of the bundle that carries their public halves."""
        publics = []
        for _ in range(count):
            key = MLKEM768PrivateKey.generate()
            publics.append(key.public_key().public_bytes_raw())
            self.unused[key_name(publics[-1])] = key
        self.batches += 1
        return cbor.encode([self.batches, self.backup.public_key().public_bytes_raw(), publics])

    def find(self, name, key_class):
        key = self.unused.get(name) if key_class == ONE_TIME else self.backup if name == self.backup_name else None
        if key is None:
            raise SecurityError("one-time key used or unknown")
        return key

    def finished_with(self, name, key_class):
        if key_class == ONE_TIME:
            del self.unused[name]
        self.opened += 1


def read_batch(payload):
    """Returns (backup, keys) in the form that KeyPool.add takes."""
    try:
        number, backup, publics = cbor.decode(payload)
        if type(number) is not int or type(publics) is not list:
            raise ValueError
        load = lambda raw: (key_name(raw), MLKEM768PublicKey.from_public_bytes(raw))
        return load(backup), [load(p) for p in publics]
    except (ValueError, TypeError):
        raise SecurityError("bad key batch") from None
