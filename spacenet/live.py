"""The live network: the same relay code in containers, with real sockets, real cryptography and the controller's clock.

  python -m spacenet.live provision FOLDER   make fresh test keys, one file for each container
  python -m spacenet.live NAME               run one container: ground, relay1, relay2, rover, controller or generator

Every container accepts bundles on port 4556 as a 4-byte length followed by the bundle. That is a plain stream and not
the TCP convergence layer of RFC 9174. Port 4557 takes the controller's orders. Both ports exist only on the two internal
lab networks.
"""
import asyncio
import json
import struct
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey, MLDSA65PublicKey

from . import onetime, overload, relay, work
from .contacts import Contact
from .relay import SECOND, Allowance, Arrival, Ground, Message, Node, Rover

PORT, ORDERS_PORT, SPEED = 4556, 4557, 60               # one real second is one minute in the network
FACTOR, JUNK_RATE, BURST = 10, 120, 240                 # processor of the space nodes, junk bundles a real second, how many of a kind
LINKS = [("ground", "relay1"), ("relay1", "relay2"), ("relay2", "rover")]
CONTROLLER = {"10.77.5.30", "10.77.5.158"}
ADDRESS = {("ground", "relay1"): "10.77.5.20", ("relay1", "ground"): "10.77.5.10", ("relay1", "relay2"): "10.77.5.150",
           ("relay2", "relay1"): "10.77.5.148", ("relay2", "rover"): "10.77.5.160", ("rover", "relay2"): "10.77.5.150"}
CONTROL = {"ground": "10.77.5.10", "relay1": "10.77.5.20", "relay2": "10.77.5.150", "rover": "10.77.5.160", "generator": "10.77.5.66"}
ROUTES = {"ground": {"rover": "relay1"}, "relay1": {"rover": "relay2", "ground": "ground"},
          "relay2": {"rover": "rover", "ground": "relay1"}, "rover": {"ground": "relay2"}}
MINUTE = 60 * SECOND
# The timetable, in network minutes. First one-time keys travel from the rover to the ground, then messages travel back.
TIMETABLE = [Contact(a, b, start * MINUTE, end * MINUTE, 125_000, delay) for a, b, start, end, delay in (
    ("relay2", "rover", 0, 3, 10_000), ("relay1", "relay2", 3, 6, 1_300_000), ("ground", "relay1", 6, 17, 5_000),
    ("relay2", "rover", 7, 9, 10_000), ("relay1", "relay2", 9, 11, 1_300_000),
    ("relay1", "relay2", 17, 20, 1_300_000), ("relay2", "rover", 20, 23, 10_000))]
MESSAGES_AT, THE_END = 7 * MINUTE, 26 * MINUTE
KEYS_AT = {0: 4, 7 * MINUTE: 2}  # when the rover sends keys, and how many: too few for the first five messages
MESSAGES = [(2, b"Drive 3 metres north and stop."), (1, b"Send yesterday's battery log."), (1, b"New camera settings: " + bytes(970)),
            (0, b"Map tile 17: " + bytes(9_987)), (2, b"Point the antenna at relay 2."), (1, b"Software note 41: " + bytes(980))]


# --- keys: made on the host before the network starts, one file for each container, deleted afterwards ----------------

def provision(folder):
    secrets = work.provision(["ground", "rover"], [*LINKS, ("station2", "relay1")])
    text = lambda b: b.hex() if type(b) is bytes else b
    for name, s in secrets.items():
        data = {"signing": s.signing and [s.signing[0].hex(), s.signing[1].private_bytes_raw().hex()],
                "signers": {who: {kid.hex(): key.public_bytes_raw().hex() for kid, key in keys.items()} for who, keys in s.signers.items()},
                "tags_in": {who: {kid.hex(): text(key) for kid, key in keys.items()} for who, keys in s.tags_in.items()},
                "tags_out": {hop: [text(kid), text(key)] for hop, (kid, key) in s.tags_out.items()}}
        # The generator plays the neighbour that has gone wrong: it gets station 2's tag key and nothing else.
        name = "generator" if name == "station2" else name
        Path(folder, f"{name}.json").write_text(json.dumps(data if name != "generator" else {"tags_out": data["tags_out"]}), encoding="utf-8")
    Path(folder, "controller.json").write_text("{}", encoding="utf-8")


def load(name):
    data, raw = json.loads(Path("/keys.json").read_text(encoding="utf-8")), bytes.fromhex
    s = work.Secrets(name)
    if data.get("signing"):
        s.signing = raw(data["signing"][0]), MLDSA65PrivateKey.from_seed_bytes(raw(data["signing"][1]))
    s.signers = {who: {raw(k): MLDSA65PublicKey.from_public_bytes(raw(v)) for k, v in keys.items()} for who, keys in data.get("signers", {}).items()}
    s.tags_in = {who: {raw(k): raw(v) for k, v in keys.items()} for who, keys in data.get("tags_in", {}).items()}
    s.tags_out = {hop: (raw(kid), raw(key)) for hop, (kid, key) in data.get("tags_out", {}).items()}
    return s


# --- the clock and the timetable come from the controller ------------------------------------------------------------

class Clock:
    """Network time, taken from the controller's last order. No container trusts its own clock for anything else."""

    def __init__(self):
        self.base, self.at, self.speed = 0, None, SPEED

    def set(self, now):
        self.base, self.at = now, asyncio.get_running_loop().time()

    def now(self):
        return self.base if self.at is None else self.base + int((asyncio.get_running_loop().time() - self.at) * self.speed * SECOND)


class LiveNode:
    def __init__(self, name):
        self.name, self.clock, self.open, self.new = name, Clock(), {}, asyncio.Event()
        secrets, order = load(name), relay.ORDERS["signature last, allowances" if name.startswith("relay") else "signature last"]
        keys, pool = onetime.KeyStore() if name == "rover" else None, onetime.KeyPool("mixed") if name == "ground" else None
        self.work = work.Real(secrets, keys, pool)
        kind = {"ground": Ground, "rover": Rover}.get(name, Node)
        self.node = kind(name, self.work, order, ROUTES[name], Allowance(1, 30) if name.startswith("relay") else None)
        self.fates, self.busy, self.done = {}, 0.0, asyncio.Event()
        self.node.watch = lambda _, fate, a: self.fates.__setitem__(fate, self.fates.get(fate, 0) + 1)
        if name == "ground":
            self.work.on_keys = self.node.keys_arrived

    async def bundles(self, reader, writer):
        """Port 4556: whatever a neighbour, or anybody else, sends."""
        try:
            while True:
                size, = struct.unpack(">I", await reader.readexactly(4))
                if size > 2_000_000:
                    break
                wire = await reader.readexactly(size)
                self.node.arrive(Arrival(size, wire=wire), self.clock.now())
                self.new.set()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        writer.close()

    async def process(self):
        """The one slow processor of this node: do the work for real, then wait as if it had taken FACTOR times as long."""
        loop = asyncio.get_running_loop()
        while True:
            began = loop.time()
            if self.node.start(self.clock.now()) is None:
                self.new.clear()
                await self.new.wait()
                continue
            spent = (loop.time() - began) * (FACTOR if self.name != "ground" else 1)
            self.busy += spent
            await asyncio.sleep(max(0, spent - (loop.time() - began)))
            self.node.finish(self.clock.now())

    async def forward(self, hop):
        """Send what is waiting for one neighbour, but only while the timetable says that the link is open."""
        writer = None
        while True:
            await asyncio.sleep(0.02)
            end = self.open.get(hop)
            if end is None or self.clock.now() >= end:
                continue
            a = self.node.next_for(hop, self.clock.now(), 10**9)
            if a is None:
                continue
            if writer is None:
                _, writer = await asyncio.open_connection(ADDRESS[self.name, hop], PORT)
            writer.write(struct.pack(">I", a.size) + a.wire)
            await writer.drain()

    def order(self, message):
        """Port 4557: the controller's orders. Returns the answer."""
        now = message["now"]
        self.clock.set(now)
        what = message["do"]
        if what == "open":
            self.node.tidy(now)
            self.open[message["hop"]] = message["end"]
        elif what == "close":
            self.open.pop(message["hop"], None)
        elif what == "keys":
            self.node.send_keys(message["count"], now)
        elif what == "messages":
            for priority, text in MESSAGES:
                self.node.submit(Message(now, priority, 120 * MINUTE, text), now)
        elif what == "report":
            self.node.ledger.check(self.node.still_here)
            answer = {"ledger": self.node.ledger.as_dict(self.node.still_here), "busy": round(self.busy, 2)}
            if self.name == "rover":
                answer["opened"] = [{"message": payload.split(bytes(1))[0].decode(), "bytes": len(payload), "key": key} for _, payload, key, _ in self.work.opened]
                answer["one-time keys left"] = len(self.work.keys.unused)
            if self.name == "ground":
                answer["found no key"], answer["one-time keys left"] = self.node.short_of_keys, len(self.work.pool.fresh)
            return answer
        elif what == "stop":
            self.done.set()
        return {}


class LiveGenerator:
    """Plays Rocky: overloads relay 1. First as an outsider, then as a neighbour that has gone wrong."""

    def __init__(self):
        self.clock, self.done, self.sent = Clock(), asyncio.Event(), {}
        kid, key = next(iter(load("generator").tags_out.values()))
        self.forger = overload.Forger(tag_key=(kid, key))

    def order(self, message):
        self.clock.set(message["now"])
        if message["do"] == "flood":
            self.task = asyncio.create_task(self.flood(message["now"] // 1000))
        elif message["do"] == "report":
            return {"sent": self.sent}
        elif message["do"] == "stop":
            self.done.set()
        return {}

    async def flood(self, created):
        for kind, count in (("forged", BURST), ("broken", 30), ("insider", BURST)):
            wires = [self.forger.wire(kind, created, len(self.sent) * 10_000 + n, 10**7) for n in range(count)]
            self.sent[kind] = await overload.flood(wires, JUNK_RATE)


async def serve(thing):
    """Take orders until the controller says stop."""
    async def orders(reader, writer):
        if writer.get_extra_info("peername")[0] in CONTROLLER:
            while line := await reader.readline():
                writer.write(json.dumps(thing.order(json.loads(line))).encode() + b"\n")
                await writer.drain()
        writer.close()
    servers = [await asyncio.start_server(orders, "0.0.0.0", ORDERS_PORT)]
    if isinstance(thing, LiveNode):
        servers.append(await asyncio.start_server(thing.bundles, "0.0.0.0", PORT))
        thing.tasks = [asyncio.create_task(thing.process()), *(asyncio.create_task(thing.forward(h)) for h in set(ROUTES[thing.name].values()))]
        for t in thing.tasks:
            t.add_done_callback(lambda t: t.cancelled() or t.exception() is None or (print(repr(t.exception()), file=sys.stderr), thing.done.set()))
    await thing.done.wait()
    await asyncio.sleep(0.2)


async def control():
    """The contact controller: opens and closes links by the timetable, keeps the time, and collects the accounts."""
    loop, lines = asyncio.get_running_loop(), {}
    for name, address in CONTROL.items():
        for _ in range(300):
            try:
                lines[name] = await asyncio.open_connection(address, ORDERS_PORT)
                break
            except OSError:
                await asyncio.sleep(0.1)
    began = loop.time()
    now = lambda: int((loop.time() - began) * SPEED * SECOND)

    async def tell(name, do, **more):
        reader, writer = lines[name]
        writer.write(json.dumps({"do": do, "now": now(), **more}).encode() + b"\n")
        await writer.drain()
        return json.loads(await reader.readline())

    plan = [(MESSAGES_AT, tell, ("ground", "messages"), {}), (MESSAGES_AT, tell, ("generator", "flood"), {})]
    plan += [(when, tell, ("rover", "keys"), {"count": count}) for when, count in KEYS_AT.items()]
    for c in TIMETABLE:
        for x, y in ((c.a, c.b), (c.b, c.a)):
            plan += [(c.start, tell, (x, "open"), {"hop": y, "end": c.end}), (c.end, tell, (x, "close"), {"hop": y})]
    for time, what, args, more in sorted(plan, key=lambda p: p[0]):
        await asyncio.sleep(max(0, (time - now()) / SPEED / SECOND))
        await what(*args, **more)
    await asyncio.sleep(max(0, (THE_END - now()) / SPEED / SECOND))
    reports = {name: await tell(name, "report") for name in CONTROL}
    for name in CONTROL:
        await tell(name, "stop")
    print(json.dumps(judge(reports)), flush=True)


def judge(reports):
    """Put the nodes' own counts together and check them against each other."""
    ledgers = {n: r["ledger"] for n, r in reports.items() if "ledger" in r}
    junk, rover = sum(reports["generator"]["sent"].values()), reports["rover"]
    dropped = {f"{n}: {k}": v for n, led in ledgers.items() for k, v in led["dropped"].items()}
    received, passed = sum(led["received"] for led in ledgers.values()), sum(led["passed on"] for led in ledgers.values())
    left = sum(led["still here"] for led in ledgers.values())
    checks = {
        "every message arrived exactly once": sorted(o["message"] for o in rover["opened"]) == sorted(p.split(bytes(1))[0].decode() for _, p in MESSAGES),
        "every node's accounts add up": all(led["received"] == led["passed on"] + led["delivered"] + sum(led["dropped"].values()) + led["still here"] for led in ledgers.values()),
        "the whole network's accounts add up": received - passed == len(MESSAGES) + len(KEYS_AT) + junk == sum(led["delivered"] for led in ledgers.values()) + sum(dropped.values()) + left,
        "no junk got past relay 1": ledgers["relay2"]["received"] == len(MESSAGES) + len(KEYS_AT) and not ledgers["relay2"]["dropped"],
        "no one-time key was used twice": rover["one-time keys left"] == sum(KEYS_AT.values()) - sum(o["key"] == "one-time key" for o in rover["opened"]),
    }
    story = [f"  {'ok ' if ok else 'BAD'} {what}" for what, ok in checks.items()]
    return {"ok": all(checks.values()), "checks": checks, "messages": len(MESSAGES), "junk": reports["generator"]["sent"], "dropped": dropped,
            "ledgers": ledgers, "opened": rover["opened"], "found no key": reports["ground"]["found no key"],
            "busy seconds": {n: r["busy"] for n, r in reports.items() if "busy" in r},
            "settings": {"network seconds in a real second": SPEED, "processor factor": FACTOR, "junk a real second": JUNK_RATE}, "story": story}


if __name__ == "__main__":
    role = sys.argv[1]
    if role == "provision":
        provision(sys.argv[2])
    elif role == "controller":
        asyncio.run(control())
    else:
        async def main():
            await serve(LiveGenerator() if role == "generator" else LiveNode(role))
        asyncio.run(main())
