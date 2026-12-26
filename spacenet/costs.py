"""How long each step takes on the simulated processor.

experiments/measure.py measures every step once on a real computer and saves the times in results/costs.json. The
simulated space processor is that computer, 10, 50 or 200 times slower. The simulation only reads the saved file, so the
same seed gives the same result on any computer.
"""
import json
from bisect import bisect_left
from pathlib import Path

SAVED = Path(__file__).resolve().parent.parent / "results" / "costs.json"


class Costs:
    def __init__(self, table):
        """table: {step: [[bundle size in bytes, nanoseconds], ...]}, sizes in rising order."""
        self.table, self.known = table, {}

    @classmethod
    def saved(cls, profile="compiled"):
        return cls(json.loads(SAVED.read_text(encoding="utf-8"))["profiles"][profile])

    def step(self, name, size):
        """Nanoseconds for one step: a straight line between the two nearest measured sizes."""
        points = self.table[name]
        i = min(max(bisect_left(points, [size]), 1), len(points) - 1)
        (x0, y0), (x1, y1) = points[i - 1], points[i]
        return max(0, y0 + (y1 - y0) * (size - x0) // (x1 - x0))

    def total(self, steps, size):
        key = (*steps, size)
        if key not in self.known:
            self.known[key] = sum(self.step(s, size) for s in steps)
        return self.known[key]
