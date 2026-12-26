"""The timetable: which two nodes can talk, when, how fast, and how long the signal travels. All times in microseconds."""
from typing import NamedTuple


class Contact(NamedTuple):
    a: str
    b: str
    start: int
    end: int
    rate: int   # bytes a second, in each direction
    delay: int  # signal travel time

    def joins(self, x, y):
        return {x, y} == {self.a, self.b}


def earliest_arrival(contacts, path, now, size):
    """When could a bundle of `size` bytes reach the end of `path` if nothing else used the links?

    Worked out from the timetable alone. The tests use it to decide which bundles have "enough lifetime".
    """
    for x, y in zip(path, path[1:]):
        best = None
        for c in contacts:
            if c.joins(x, y):
                done = max(now, c.start) + size * 1_000_000 // c.rate + 1
                if done <= c.end and (best is None or done + c.delay < best):
                    best = done + c.delay
        if best is None:
            return None
        now = best
    return now
