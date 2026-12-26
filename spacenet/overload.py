"""The overload generator: made-up traffic for relay 1, inside the lab network and nowhere else.

The lab network and the target are fixed here, not in a setting. `check_target` runs before any connection is opened, and
the generator also refuses to start on a machine that has a route to anywhere else.
"""
import asyncio
import ipaddress
import os
import socket
import struct

from . import bpsec, bundle, work
from .bundle import BIB, HOP_COUNT, PREVIOUS_NODE, Block, Bundle, Primary, eid
from .cbor import encode
from .relay import BAD_SIGNATURE, BAD_TAG, MALFORMED

LAB = ipaddress.IPv4Network("10.77.5.0/24")
RELAY_1 = "10.77.5.20"
PORT = 4556
MOST = 5_000            # bundles in one run
PRIORITY_CLAIMED = 2    # junk always claims to be urgent


class OutsideLab(RuntimeError):
    pass


def check_target(address):
    """Return the address if it is a plain IPv4 address inside the lab network. Refuse everything else, names included."""
    try:
        ip = ipaddress.IPv4Address(address if type(address) is str else "")
    except ValueError:
        raise OutsideLab(f"{address!r} is not a plain IPv4 address") from None
    if ip not in LAB or ip in (LAB.network_address, LAB.broadcast_address):
        raise OutsideLab(f"{ip} is not inside the lab network {LAB}")
    return str(ip)


def check_no_way_out(table=None):
    """Refuse to run if this machine has a route to anything but the lab network."""
    if table is None:
        with open("/proc/net/route", encoding="ascii") as f:
            table = f.read()
    for line in table.splitlines()[1:]:
        if line.strip():
            fields = line.split()
            place, mask = (socket.inet_ntoa(struct.pack("<I", int(fields[i], 16))) for i in (1, 7))
            if not ipaddress.IPv4Network(f"{place}/{mask}").subnet_of(LAB):
                raise OutsideLab(f"this machine has a route to {place}/{mask}, outside {LAB}")


async def flood(wires, per_second, target=RELAY_1):
    """Send each bundle in `wires` to the relay, at a steady rate. Returns how many were sent."""
    target = check_target(target)
    check_no_way_out()
    if len(wires) > MOST:
        raise OutsideLab(f"more than {MOST} bundles in one run")
    _, writer = await asyncio.open_connection(target, PORT)
    check_target(writer.get_extra_info("peername")[0])
    loop, sent = asyncio.get_running_loop(), 0
    began = loop.time()
    for wire in wires:
        writer.write(struct.pack(">I", len(wire)) + wire)
        await writer.drain()
        sent += 1
        await asyncio.sleep(max(0, began + sent / per_second - loop.time()))
    writer.close()
    return sent


class Forger:
    """Makes the junk. It knows the format and public facts, and holds no key of the network.

    The exception is `insider`: a neighbour that has gone wrong and still has its own valid tag key.
    """
    KINDS = {"forged": (None, BAD_TAG, BAD_SIGNATURE), "insider": (None, None, BAD_SIGNATURE), "broken": (MALFORMED, None, None)}

    def __init__(self, payload=1_000, tag_key=None, neighbour="station2"):
        own = work.provision(["ground", "rover"], [("ground", "relay1")])["ground"]  # its own keys, that nobody trusts
        from cryptography.hazmat.primitives.asymmetric.mlkem import MLKEM768PrivateKey
        lock = os.urandom(16), MLKEM768PrivateKey.generate().public_key(), bpsec.ONE_TIME
        self.model = work.build("ground", "dtn://rover/data", os.urandom(payload), PRIORITY_CLAIMED, 0, work.FIRST_NUMBER, 0, own.signing, lock)
        self.tag_key, self.neighbour = tag_key, neighbour

    def wire(self, kind, created_ms, number, lifetime_ms=10**9):
        """One junk bundle. All its bytes are its own work: nothing here can pass a signature check."""
        name = self.neighbour if kind == "insider" else "ground"
        me, p = work.node_id(name), Primary("dtn://rover/data", "dtn://ground/", work.START + created_ms, work.FIRST_NUMBER + number, lifetime_ms)
        b = Bundle(p, self.model.blocks).replacing(Block(HOP_COUNT, 5, encode([work.HOP_LIMIT, 1])))
        b = b.adding(Block(PREVIOUS_NODE, 6, encode(eid(me))))
        kid, key = self.tag_key if kind == "insider" else (b"d-00", os.urandom(48))
        wire = bpsec.tag(b, me, key, kid).encode()
        return wire[:len(wire) // 2] if kind == "broken" else wire
