"""Bundle Protocol version 7 (RFC 9171): the parts this network needs, with strict parsing.

A bundle is a primary block (who, where to, when, how long it stays useful) followed by numbered blocks, the last
of which is the payload. Not supported, and refused: fragments and the "ipn" address scheme.
"""
import re

from . import cbor
from .cbor import CborError, encode, head, read, read_head

PAYLOAD, PREVIOUS_NODE, BUNDLE_AGE, HOP_COUNT, BIB, BCB = 1, 6, 7, 10, 11, 12  # block types, RFC 9171 and RFC 9172
PRIORITY = 192            # a block type from the range for private and experimental use: this project's own
MUST_NOT_FRAGMENT = 0x04  # bundle flag, section 4.2.3
REPLICATE = 0x01          # block flag, section 4.2.4: needed on a BCB that encrypts the payload
REPORT_FLAGS = 0x4000 | 0x10000 | 0x20000 | 0x40000
MAX_BLOCKS = 16           # this project's limit
ADDRESS = re.compile(r"//[A-Za-z0-9._~-]+/[!-~]*\Z")


class BundleError(ValueError):
    pass


def _table(poly):
    out = []
    for i in range(256):
        for _ in range(8):
            i = i >> 1 ^ (poly if i & 1 else 0)
        out.append(i)
    return out


CRC16, CRC32C = _table(0x8408), _table(0x82F63B78)


def crc(kind, data):
    """CRC type 1 is CRC-16/X-25 and type 2 is CRC-32C, both as bytes in network order."""
    table, value = (CRC16, 0xFFFF) if kind == 1 else (CRC32C, 0xFFFFFFFF)
    start = value
    for byte in data:
        value = value >> 8 ^ table[(value ^ byte) & 0xFF]
    return (value ^ start).to_bytes(2 if kind == 1 else 4)


def eid(address):
    """An endpoint ID as it is encoded: "dtn://ground/" becomes [1, "//ground/"]."""
    return [1, 0] if address == "dtn:none" else [1, address[4:]]


def address(item):
    if type(item) is not list or len(item) != 2 or item[0] != 1:
        raise BundleError("not an address of the dtn scheme")
    if item[1] == 0 and type(item[1]) is int:
        return "dtn:none"
    if type(item[1]) is not str or not ADDRESS.match(item[1]):
        raise BundleError("badly formed dtn address")
    return "dtn:" + item[1]


def _with_crc(kind, body):
    """Add the CRC to an encoded block. The CRC is computed with its own bytes set to zero."""
    if kind == 0:
        return body
    size = 2 if kind == 1 else 4
    body += head(2, size)
    return body + crc(kind, body + bytes(size))


class Primary:
    """The primary block. It never changes after it has been made."""
    __slots__ = ("dest", "source", "report_to", "created", "seq", "lifetime", "flags", "crc_type", "raw")

    def __init__(self, dest, source, created, seq, lifetime, report_to=None, flags=MUST_NOT_FRAGMENT, crc_type=0, raw=None):
        self.dest, self.source, self.report_to = dest, source, report_to or source
        self.created, self.seq, self.lifetime, self.flags, self.crc_type = created, seq, lifetime, flags, crc_type
        self.raw = raw or _with_crc(crc_type, head(4, 8 + (crc_type > 0)) + b"".join(map(encode, (
            7, flags, crc_type, eid(dest), eid(source), eid(self.report_to), [created, seq], lifetime))))

    @property
    def id(self):
        """What makes a bundle unique: its source, creation time and sequence number."""
        return self.source, self.created, self.seq


class Block:
    __slots__ = ("type", "number", "flags", "crc_type", "data")

    def __init__(self, type, number, data, flags=0, crc_type=0):
        self.type, self.number, self.data, self.flags, self.crc_type = type, number, data, flags, crc_type

    @property
    def meta(self):
        """Type, number and flags: the "block metadata" that a signature or tag can cover."""
        return head(0, self.type) + head(0, self.number) + head(0, self.flags)

    def encode(self):
        return _with_crc(self.crc_type, head(4, 5 + (self.crc_type > 0)) + self.meta + head(0, self.crc_type)
                         + head(2, len(self.data)) + self.data)


class Bundle:
    __slots__ = ("primary", "blocks")

    def __init__(self, primary, blocks):
        self.primary, self.blocks = primary, blocks  # the payload block is the last one

    def block(self, type):
        for b in self.blocks:
            if b.type == type:
                return b
        return None

    def numbered(self, number):
        for b in self.blocks:
            if b.number == number:
                return b
        raise BundleError(f"no block number {number}")

    @property
    def payload(self):
        return self.blocks[-1].data

    @property
    def priority(self):
        b = self.block(PRIORITY)
        return b.data[0] if b else 0

    @property
    def previous_node(self):
        b = self.block(PREVIOUS_NODE)
        return address(cbor.decode(b.data)) if b else None

    def without(self, *numbers):
        return Bundle(self.primary, [b for b in self.blocks if b.number not in numbers])

    def adding(self, *blocks):
        return Bundle(self.primary, [*blocks, *self.blocks])

    def replacing(self, block):
        return Bundle(self.primary, [block if b.number == block.number else b for b in self.blocks])

    def encode(self):
        return b"\x9f" + self.primary.raw + b"".join([b.encode() for b in self.blocks]) + b"\xff"


def _read_primary(wire, pos):
    start = pos
    major, count, pos = read_head(wire, pos)
    if major != 4 or not 8 <= count <= 11:
        raise BundleError("no primary block")
    fields = []
    for _ in range(count):
        item, pos = read(wire, pos)
        fields.append(item)
    version, flags, crc_type, dest, source, report_to, stamp, lifetime = fields[:8]
    if version != 7:
        raise BundleError("not Bundle Protocol version 7")
    if type(flags) is not int or flags < 0 or crc_type not in (0, 1, 2):
        raise BundleError("bad flags or CRC type")
    if flags & 1:
        raise BundleError("fragments are not supported")
    if count != 8 + (crc_type > 0):
        raise BundleError("wrong number of fields in the primary block")
    if (type(stamp) is not list or len(stamp) != 2 or any(type(n) is not int or n < 0 for n in stamp)
            or type(lifetime) is not int or lifetime < 0):
        raise BundleError("bad time or lifetime")
    raw = wire[start:pos]
    if crc_type:
        size = 2 if crc_type == 1 else 4
        if type(fields[8]) is not bytes or len(fields[8]) != size or crc(crc_type, raw[:-size] + bytes(size)) != fields[8]:
            raise BundleError("primary block: wrong CRC")
    source, report_to = address(source), address(report_to)
    if source == "dtn:none" and (not flags & MUST_NOT_FRAGMENT or flags & REPORT_FLAGS):
        raise BundleError("anonymous bundle with forbidden flags")
    if flags & 2 and flags & REPORT_FLAGS:
        raise BundleError("administrative record that asks for reports")
    return Primary(address(dest), source, stamp[0], stamp[1], lifetime, report_to, flags, crc_type, raw), pos


def _read_block(wire, pos):
    start = pos
    small = wire[pos + 1:pos + 5]
    if wire[pos] in b"\x85\x86" and len(small) == 4 and max(small) < 24:  # the usual case: four one-byte numbers
        count = wire[pos] - 0x80
        kind, number, flags, crc_type = small
        pos += 5
    else:
        major, count, pos = read_head(wire, pos)
        if major != 4 or count not in (5, 6):
            raise BundleError("not a block")
        fields = []
        for _ in range(4):
            major, n, pos = read_head(wire, pos)
            if major != 0:
                raise BundleError("block field is not a number")
            fields.append(n)
        kind, number, flags, crc_type = fields
    if crc_type > 2 or count != 5 + (crc_type > 0):
        raise BundleError("bad CRC type")
    major, size, pos = read_head(wire, pos)
    end = pos + size
    if major != 2 or end > len(wire):
        raise BundleError("block data is not a byte string that fits")
    data, pos = wire[pos:end], end
    if crc_type:
        given, pos = read(wire, pos)
        size = 2 if crc_type == 1 else 4
        if type(given) is not bytes or len(given) != size or crc(crc_type, wire[start:pos - size] + bytes(size)) != given:
            raise BundleError("block: wrong CRC")
    return Block(kind, number, data, flags, crc_type), pos


def _check_contents(kind, data):
    """The rules for the contents of the small extension blocks."""
    value = cbor.decode(data)
    if kind == PREVIOUS_NODE:
        address(value)
    elif kind == HOP_COUNT:
        if type(value) is not list or len(value) != 2 or any(type(n) is not int for n in value) or not (1 <= value[0] <= 255 and value[1] >= 0):
            raise BundleError("bad hop count block")
    elif kind == BUNDLE_AGE and (type(value) is not int or value < 0):
        raise BundleError("bad bundle age block")
    elif kind == PRIORITY and value not in (0, 1, 2):
        raise BundleError("bad priority block")


def decode(wire):
    """Turn bytes into a Bundle, or raise BundleError. Nothing doubtful is repaired."""
    try:
        if wire[:1] != b"\x9f":
            raise BundleError("does not start like a bundle")
        primary, pos = _read_primary(wire, 1)
        blocks, numbers, kinds, signed_primary = [], set(), set(), False
        while wire[pos:pos + 1] != b"\xff":
            if pos >= len(wire):
                raise BundleError("ends too early")
            if len(blocks) == MAX_BLOCKS:
                raise BundleError("too many blocks")
            if blocks and blocks[-1].type == PAYLOAD:
                raise BundleError("the payload is not the last block")
            block, pos = _read_block(wire, pos)
            kind, number = block.type, block.number
            if number == 0 or number in numbers or (kind == PAYLOAD) != (number == 1):
                raise BundleError("bad block number")
            if kind in (PREVIOUS_NODE, BUNDLE_AGE, HOP_COUNT, PRIORITY):
                if kind in kinds:
                    raise BundleError("block type that may appear only once is repeated")
                _check_contents(kind, block.data)
            elif kind == BIB and not primary.crc_type and block.data:
                targets = read(block.data)[0]
                signed_primary |= type(targets) is list and 0 in targets
            numbers.add(number)
            kinds.add(kind)
            blocks.append(block)
        if pos + 1 != len(wire):
            raise BundleError("extra bytes after the bundle")
        if PAYLOAD not in kinds:
            raise BundleError("no payload")
        if not primary.crc_type and not signed_primary:
            raise BundleError("primary block has neither a CRC nor a BIB")
        if primary.created == 0 and BUNDLE_AGE not in kinds:
            raise BundleError("no creation time and no age")
    except CborError as e:
        raise BundleError(str(e)) from None
    return Bundle(primary, blocks)
