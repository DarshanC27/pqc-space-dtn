"""Strict CBOR (RFC 8949): only the kinds of data that Bundle Protocol 7 needs.

Integers, byte strings, text strings, arrays, maps with integer keys, and null. Everything has to be in the
"core deterministic" form (section 4.2.1): shortest numbers, sorted map keys, no indefinite lengths. So a value
has exactly one encoding, and two nodes that agree on a value also agree on the bytes that were signed.
"""
import struct

MAX_DEPTH = 8


class CborError(ValueError):
    pass


def head(major, n):
    """The first bytes of an item: its major type and a number, in the shortest form."""
    if n < 24:
        return bytes((major << 5 | n,))
    if n < 1 << 8:
        return bytes((major << 5 | 24, n))
    if n < 1 << 16:
        return struct.pack(">BH", major << 5 | 25, n)
    if n < 1 << 32:
        return struct.pack(">BI", major << 5 | 26, n)
    if n < 1 << 64:
        return struct.pack(">BQ", major << 5 | 27, n)
    raise CborError("number too large")


def encode(value):
    kind = type(value)
    if kind is int:
        return head(0, value) if value >= 0 else head(1, -1 - value)
    if kind is bytes:
        return head(2, len(value)) + value
    if kind is str:
        text = value.encode()
        return head(3, len(text)) + text
    if kind is list or kind is tuple:
        return head(4, len(value)) + b"".join(map(encode, value))
    if kind is dict:
        return head(5, len(value)) + b"".join(k + v for k, v in sorted((encode(k), encode(v)) for k, v in value.items()))
    if value is None:
        return b"\xf6"
    raise CborError(f"cannot encode {kind.__name__}")


def read_head(data, pos):
    """Return (major type, number, next position), refusing long forms and indefinite lengths."""
    try:
        first = data[pos]
        major, info = first >> 5, first & 31
        if info < 24:
            return major, info, pos + 1
        if info == 24:
            n = data[pos + 1]
            if n < 24:
                raise CborError("number not in its shortest form")
            return major, n, pos + 2
    except IndexError:
        raise CborError("ends too early") from None
    if info > 27:
        raise CborError("indefinite length or reserved form")
    size = 1 << (info - 24)
    raw = data[pos + 1:pos + 1 + size]
    if len(raw) < size:
        raise CborError("ends too early")
    n = int.from_bytes(raw)
    if n < 1 << (size * 4):
        raise CborError("number not in its shortest form")
    return major, n, pos + 1 + size


def read(data, pos=0, depth=0):
    """Read one item. Return (value, next position)."""
    if data[pos:pos + 1] == b"\xf6":
        return None, pos + 1
    major, n, pos = read_head(data, pos)
    if major == 0:
        return n, pos
    if major == 1:
        return -1 - n, pos
    if major == 2 or major == 3:
        end = pos + n
        if end > len(data):
            raise CborError("ends too early")
        raw = data[pos:end]
        if major == 2:
            return raw, end
        try:
            return raw.decode("utf-8"), end
        except UnicodeDecodeError:
            raise CborError("text is not UTF-8") from None
    if depth >= MAX_DEPTH:
        raise CborError("nested too deeply")
    if major == 4:
        if n > len(data) - pos:
            raise CborError("ends too early")
        items = []
        for _ in range(n):
            item, pos = read(data, pos, depth + 1)
            items.append(item)
        return items, pos
    if major == 5:
        found, last = {}, b""
        for _ in range(n):
            start = pos
            key, pos = read(data, pos, depth + 1)
            if type(key) is not int:
                raise CborError("map key is not a number")
            raw = data[start:pos]
            if raw <= last:
                raise CborError("map keys repeated or not sorted")
            last = raw
            found[key], pos = read(data, pos, depth + 1)
        return found, pos
    raise CborError("tag, float or other type that bundles don't use")


def decode(data):
    """Read exactly one item with nothing after it."""
    value, end = read(data)
    if end != len(data):
        raise CborError("extra bytes at the end")
    return value


def decode_sequence(data):
    """Read items until the data ends (a CBOR sequence, RFC 8742)."""
    pos, items = 0, []
    while pos < len(data):
        item, pos = read(data, pos)
        items.append(item)
    return items
