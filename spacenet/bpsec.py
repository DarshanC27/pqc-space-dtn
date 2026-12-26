"""Security blocks (RFC 9172) with COSE messages inside, following draft-ietf-dtn-bpsec-cose-23.

Three uses, and where each comes from:

  sign / check_signature  ML-DSA-65 by the bundle's source.  The draft (COSE_Sign1, algorithm -49).
  tag / check_tag         HMAC-SHA-384 for one hop.          The draft (COSE_Mac0, algorithm 6).
  encrypt / decrypt       AES-256-GCM with an ML-KEM-768 key. EXPERIMENT. The draft has no such profile. The message
                          has the shape of draft-ietf-cose-pqc-kem-01, with private-use numbers and another KDF.

RFC 9172 (section 3.9) forbids a signature block on a target that is also encrypted, so a relay could never check
an encrypted payload that way. Here the signature's target is the primary block, and the draft's "AAD scope" makes it
cover the encrypted payload and the other blocks that don't change on the way.
"""
import hmac
import os

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA512
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import cbor
from .bundle import BCB, BIB, PREVIOUS_NODE, REPLICATE, Block, BundleError, address, eid
from .cbor import CborError, encode, head

COSE = 3                                                   # security context number, draft section 7.1
TARGET, ITSELF = -1, -2                                    # special keys of the AAD scope, Table 2
META, DATA = 1, 2                                          # flags of the AAD scope, Table 3
DEFAULT_SCOPE = {0: META, TARGET: META, ITSELF: META}      # draft section 2.2
SCOPE_PARAMETER = 5
MAC0, SIGN1, ENCRYPT = 17, 18, 96                          # result numbers, draft section 2.3
ALG, KID, IV, EK = 1, 4, 5, -4                             # COSE header labels (EK: draft-ietf-cose-hpke)
A256GCM, HMAC384, MLDSA65 = 3, 6, -49                      # COSE algorithms (RFC 9053, RFC 9964)
MLKEM768_EXPERIMENT, KEY_CLASS = -65600, -65601            # private-use numbers: this project's own
ONE_TIME, BACKUP = 1, 2                                    # values of KEY_CLASS


class SecurityError(BundleError):
    pass


class Asb:
    """An "abstract security block" (RFC 9172, section 3.6): what a BIB or a BCB contains."""
    __slots__ = ("targets", "source", "scope", "results")

    def __init__(self, targets, source, scope, results):
        self.targets, self.source, self.scope, self.results = targets, source, scope, results

    def encode(self):
        default = self.scope == DEFAULT_SCOPE
        return b"".join((encode(self.targets), encode(COSE), encode(0 if default else 1), encode(eid(self.source)),
                         b"" if default else encode([[SCOPE_PARAMETER, self.scope]]),
                         encode([[[kind, message]] for kind, message in self.results])))


def read_asb(data):
    try:
        items = cbor.decode_sequence(data)
    except CborError as e:
        raise SecurityError(f"security block: {e}") from None
    if len(items) not in (5, 6):
        raise SecurityError("security block: wrong number of fields")
    targets, context, flags, source = items[:4]
    results = items[-1]
    if type(targets) is not list or not targets or any(type(t) is not int or t < 0 for t in targets) or len(set(targets)) != len(targets):
        raise SecurityError("security block: bad targets")
    if context != COSE:
        raise SecurityError("security block: not the COSE context")
    if type(flags) is not int or flags < 0 or (flags & 1) != (len(items) == 6):
        raise SecurityError("security block: flags don't match its fields")
    scope = DEFAULT_SCOPE
    if len(items) == 6:
        # The draft also has "additional header" parameters (3 and 4). Nothing here uses them, so they are refused.
        parameters = items[4]
        if type(parameters) is not list or len(parameters) != 1 or type(parameters[0]) is not list or len(parameters[0]) != 2 \
                or parameters[0][0] != SCOPE_PARAMETER or type(parameters[0][1]) is not dict:
            raise SecurityError("security block: unknown parameter")
        scope = parameters[0][1]
    if type(results) is not list or len(results) != len(targets):
        raise SecurityError("security block: results don't match its targets")
    found = []
    for r in results:  # the draft allows exactly one result for each target
        if type(r) is not list or len(r) != 1 or type(r[0]) is not list or len(r[0]) != 2 or type(r[0][0]) is not int or type(r[0][1]) is not bytes:
            raise SecurityError("security block: needs one COSE message for each target")
        found.append((r[0][0], r[0][1]))
    return Asb(targets, address(source), scope, found)


def external_aad(bundle, block, target, source, scope):
    """The bytes that tie a security result to its bundle (draft section 2.5.1)."""
    parts = [encode(eid(source)), encode(scope)]
    for key in sorted(k for k in scope if k >= 0) + sorted((k for k in scope if k < 0), reverse=True):
        flags = scope[key]
        if type(flags) is not int or flags <= 0 or key < ITSELF or (key <= 0 and flags & DATA):
            raise SecurityError("security block: bad scope")
        number = target if key == TARGET else block.number if key == ITSELF else key
        if number == 0:
            parts.append(bundle.primary.raw)
            continue
        covered = block if key == ITSELF else bundle.numbered(number)
        if flags & META:
            parts.append(covered.meta)
        if flags & DATA:
            parts += head(2, len(covered.data)), covered.data
    parts.append(b"\x40")  # the "additional protected" parameter: always empty here
    return b"".join(parts)


def _structure(name, protected, aad, payload):
    """Sig_structure and MAC_structure (RFC 9052, sections 4.4 and 6.3): the bytes that are signed or tagged."""
    return b"".join((b"\x84", encode(name), encode(protected), head(2, len(aad)), aad, head(2, len(payload)), payload))


def _message(raw, parts):
    try:
        message = cbor.decode(raw)
        if type(message) is not list or len(message) != parts or type(message[0]) is not bytes or type(message[1]) is not dict:
            raise SecurityError("bad COSE message")
        header = cbor.decode(message[0])
    except CborError as e:
        raise SecurityError(f"COSE message: {e}") from None
    if type(header) is not dict or message[2] is not None or set(header) & set(message[1]):
        raise SecurityError("bad COSE message")
    return header, message


def _wide_scope(bundle, *skip):
    """Primary block, target and the security block itself, plus every other block in full."""
    others = {b.number: META | DATA for b in bundle.blocks if b.type not in skip}
    return {0: META, **others, TARGET: META, ITSELF: META}


def _find(bundle, target, kind):
    """The one BIB with this target, and its COSE message."""
    found = None
    for b in bundle.blocks:
        if b.type == BIB:
            try:
                targets = cbor.read(b.data)[0]  # the first field is enough to find the right block
            except CborError as e:
                raise SecurityError(f"security block: {e}") from None
            if type(targets) is not list or target in targets:
                if found or type(targets) is not list or len(targets) != 1:  # RFC 9172, section 3.2: one for each target
                    raise SecurityError("one target, two integrity blocks")
                found = b, read_asb(b.data)
    if found is None:
        raise SecurityError("no signature" if kind == SIGN1 else "no neighbour tag")
    if found[1].results[0][0] != kind:
        raise SecurityError("wrong kind of COSE message")
    return *found, found[1].results[0][1]


# --- the source's signature ---------------------------------------------------------------------------------------

NOT_SIGNED = (PREVIOUS_NODE, 10)  # these change at every hop, so the signature leaves them out


def sign(bundle, key, kid, number=3):
    """Add a BIB: ML-DSA-65 over the primary block, covering every block that doesn't change on the way."""
    source, scope = bundle.primary.source, _wide_scope(bundle, *NOT_SIGNED)
    block = Block(BIB, number, b"")
    protected = encode({ALG: MLDSA65})
    data = _structure("Signature1", protected, external_aad(bundle, block, 0, source, scope), bundle.primary.raw)
    block.data = Asb([0], source, scope, [(SIGN1, encode([protected, {KID: kid}, None, key.sign(data)]))]).encode()
    return bundle.adding(block)


def signed_data(bundle):
    """Everything needed to check the source's signature: (key name, signature, signed bytes)."""
    block, asb, raw = _find(bundle, 0, SIGN1)
    header, message = _message(raw, 4)
    if header != {ALG: MLDSA65} or list(message[1]) != [KID] or type(message[3]) is not bytes:
        raise SecurityError("not an ML-DSA-65 signature")
    if asb.source != bundle.primary.source:
        raise SecurityError("signed by somebody other than the source")
    missing = {k: v for k, v in _wide_scope(bundle.without(block.number), *NOT_SIGNED).items() if asb.scope.get(k) != v}
    if any(k == TARGET or k == ITSELF or k == 0 or bundle.numbered(k).type != BIB for k in missing):
        raise SecurityError("the signature leaves out a block")
    return message[1][KID], message[3], _structure(
        "Signature1", message[0], external_aad(bundle, block, 0, asb.source, asb.scope), bundle.primary.raw)


def check_signature(bundle, signers):
    """signers: {source: {key name: public key}}. Raises SecurityError unless the source really signed this."""
    kid, signature, data = signed_data(bundle)
    key = signers.get(bundle.primary.source, {}).get(kid)
    if key is None:
        raise SecurityError("unknown signing key")
    try:
        key.verify(signature, data)
    except InvalidSignature:
        raise SecurityError("bad signature") from None


# --- the neighbour's tag ------------------------------------------------------------------------------------------

def tag(bundle, neighbour, key, kid, number=7):
    """Add a BIB: HMAC-SHA-384 over the Previous Node block, covering the whole bundle. Lives for one hop."""
    target, scope = bundle.block(PREVIOUS_NODE).number, _wide_scope(bundle, PREVIOUS_NODE)
    block = Block(BIB, number, b"")
    protected = encode({ALG: HMAC384})
    data = _structure("MAC0", protected, external_aad(bundle, block, target, neighbour, scope), bundle.numbered(target).data)
    block.data = Asb([target], neighbour, scope, [(MAC0, encode([protected, {KID: kid}, None, hmac.digest(key, data, "sha384")]))]).encode()
    return bundle.adding(block)


def check_tag(bundle, neighbours):
    """neighbours: {node: {key name: shared key}}. Returns the neighbour that made the tag, or raises SecurityError."""
    previous = bundle.block(PREVIOUS_NODE)
    if previous is None:
        raise SecurityError("no neighbour tag")
    block, asb, raw = _find(bundle, previous.number, MAC0)
    header, message = _message(raw, 4)
    if header != {ALG: HMAC384} or list(message[1]) != [KID] or type(message[3]) is not bytes:
        raise SecurityError("not an HMAC-SHA-384 tag")
    if asb.source != bundle.previous_node:
        raise SecurityError("tag and previous node don't match")
    key = neighbours.get(asb.source, {}).get(message[1][KID])
    if key is None:
        raise SecurityError("not a neighbour")
    if asb.scope != _wide_scope(bundle.without(block.number), PREVIOUS_NODE):
        raise SecurityError("the tag leaves out a block")
    data = _structure("MAC0", message[0], external_aad(bundle, block, previous.number, asb.source, asb.scope), previous.data)
    if not hmac.compare_digest(hmac.digest(key, data, "sha384"), message[3]):
        raise SecurityError("bad neighbour tag")
    return asb.source


# --- encryption: this project's experiment -------------------------------------------------------------------------

def _content_key(shared, recipient_header, source):
    """HKDF-SHA-512 with the context of draft section 2.5.2 (RFC 9053, section 5.2: COSE_KDF_Context)."""
    other = encode("BPSec") + encode(eid(source)) + b"\x40"
    nobody = [None, None, None]
    context = encode([A256GCM, nobody, nobody, [256, recipient_header, other]])
    return HKDF(SHA512(), 32, None, context).derive(shared)


def _sealed(protected, aad):
    return b"\x83" + encode("Encrypt") + encode(protected) + head(2, len(aad)) + aad


def encrypt(bundle, public_key, kid, key_class, number=2):
    """Encrypt the payload in place with a fresh key from ML-KEM-768, and add the BCB that says how to open it."""
    source = bundle.primary.source
    block = Block(BCB, number, b"", REPLICATE)
    shared, ciphertext = public_key.encapsulate()
    recipient = encode({ALG: MLKEM768_EXPERIMENT, KID: kid, KEY_CLASS: key_class})
    protected, iv = encode({ALG: A256GCM}), os.urandom(12)
    aad = _sealed(protected, external_aad(bundle, block, 1, source, DEFAULT_SCOPE))
    hidden = AESGCM(_content_key(shared, recipient, source)).encrypt(iv, bundle.payload, aad)
    message = encode([protected, {IV: iv}, None, [[recipient, {EK: ciphertext}, b""]]])
    block.data = Asb([1], source, DEFAULT_SCOPE, [(ENCRYPT, message)]).encode()
    payload = bundle.blocks[-1]
    return bundle.replacing(Block(payload.type, 1, hidden, payload.flags, payload.crc_type)).adding(block)


def lock(bundle):
    """Read the BCB: (block, asb, iv, layer 0 header, recipient header as bytes, key name, key class, KEM ciphertext)."""
    block = bundle.block(BCB)
    if block is None:
        raise SecurityError("payload is not encrypted")
    asb = read_asb(block.data)
    if asb.targets != [1] or asb.results[0][0] != ENCRYPT or asb.source != bundle.primary.source or not block.flags & REPLICATE:
        raise SecurityError("bad encryption block")
    header, message = _message(asb.results[0][1], 4)
    if header != {ALG: A256GCM} or list(message[1]) != [IV] or type(message[1][IV]) is not bytes or len(message[1][IV]) != 12:
        raise SecurityError("not AES-256-GCM")
    people = message[3]
    if type(people) is not list or len(people) != 1 or type(people[0]) is not list or len(people[0]) != 3 or people[0][2] != b"":
        raise SecurityError("needs exactly one recipient")
    raw, open_part, _ = people[0]
    try:
        recipient = cbor.decode(raw) if type(raw) is bytes else None
    except CborError:
        recipient = None
    if type(recipient) is not dict or set(recipient) != {ALG, KID, KEY_CLASS} or recipient[ALG] != MLKEM768_EXPERIMENT \
            or recipient[KEY_CLASS] not in (ONE_TIME, BACKUP) or type(open_part) is not dict or list(open_part) != [EK] \
            or type(open_part[EK]) is not bytes or len(open_part[EK]) != 1088:
        raise SecurityError("not the experimental ML-KEM-768 recipient")
    return block, asb, message[1][IV], message[0], raw, recipient[KID], recipient[KEY_CLASS], open_part[EK]


def decrypt(bundle, private_key):
    """Return the payload in the clear, or raise SecurityError."""
    block, asb, iv, protected, recipient, _, _, ciphertext = lock(bundle)
    aad = _sealed(protected, external_aad(bundle, block, 1, asb.source, asb.scope))
    try:
        return AESGCM(_content_key(private_key.decapsulate(ciphertext), recipient, asb.source)).decrypt(iv, bundle.payload, aad)
    except InvalidTag:
        raise SecurityError("cannot decrypt") from None
