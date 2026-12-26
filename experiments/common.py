"""Shared by the experiments: saving results, and a set of real nodes and bundles."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
RESULTS = Path(__file__).resolve().parent.parent / "results"

from spacenet import onetime, work  # noqa: E402
from spacenet.relay import Arrival, Message  # noqa: E402

PATH = ("ground", "relay1", "relay2", "rover")
LINKS = [("ground", "relay1"), ("relay1", "relay2"), ("relay2", "rover")]


def out_folder():
    """results/, or results/work/ for a quick run, so that a quick run never replaces the real results."""
    folder = RESULTS / "work" if "--quick" in sys.argv else RESULTS
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def save(name, data):
    path = out_folder() / name
    path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"saved {path.relative_to(RESULTS.parent).as_posix()}")


class RealNodes:
    """Four nodes with real keys, for timing and for spot checks."""

    def __init__(self, extra_links=()):
        self.secrets = work.provision(["ground", "rover"], [*LINKS, *extra_links])
        self.keys = onetime.KeyStore()
        self.pool = onetime.KeyPool("backup")
        self.pool.add((self.keys.backup_name, self.keys.backup.public_key()), [])
        self.at = {n: work.Real(s) for n, s in self.secrets.items()}
        self.at["ground"].pool, self.at["rover"].keys, self.number = self.pool, self.keys, 0

    def message(self, payload, priority=1, created=0, lifetime=10**12, label="real"):
        """A protected bundle as relay 1 receives it."""
        self.number += 1
        m = Message(created, priority, lifetime, payload, self.number, label)
        return self.at["ground"].forward(self.at["ground"].make(m, "rover", self.pool.take(priority)), "relay1")

    def at_relay1(self, sent):
        return self.at["relay1"].read(self.at["relay1"].crossing(sent))


def sizes(payloads, batches=()):
    """The exact size on the wire of each kind of bundle, taken from real ones."""
    nodes, found = RealNodes(), {}
    for size in payloads:
        found["message", size] = nodes.message(bytes(size)).size
    for count in batches:
        rover = nodes.at["rover"]
        found["keys", count] = rover.forward(rover.make_batch(count, 1, 0, 10**12), "relay2").size + 2  # "rover" is a letter shorter
    return found
