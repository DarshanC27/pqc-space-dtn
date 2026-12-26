"""Stages 2 and 5 in containers: the overload generator's fences, and the last live run."""
import asyncio
import json
import sys
import unittest
from pathlib import Path

from spacenet import overload
from spacenet.overload import OutsideLab, check_no_way_out, check_target

HEAD = "Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\n"
LAB_ROUTE = "eth0 00054D0A 00000000 0001 0 0 0 80FFFFFF 0 0 0\n"  # 10.77.5.0/25


class Generator(unittest.TestCase):
    def test_addresses(self):
        """The overload generator refuses every address outside 10.77.5.0/24, and everything that is not a plain address"""
        bad = ["8.8.8.8", "1.1.1.1", "127.0.0.1", "0.0.0.0", "255.255.255.255", "10.77.4.255", "10.77.6.0", "10.77.6.1", "10.78.5.20", "11.77.5.20",
               "192.168.1.1", "172.17.0.1", "169.254.169.254", "224.0.0.1", "10.77.5.0", "10.77.5.255", "relay1", "localhost", "example.org",
               "10.77.5.20.example.org", "10.77.5.20:80", "10.77.5.20/24", " 10.77.5.20", "10.77.5.20\n", "10.77.5", "10.77.5.020", "0x0a4d0514",
               "172819732", "::1", "::ffff:10.77.5.20", "", None, 172819732, b"10.77.5.20", ["10.77.5.20"]]
        for address in bad:
            with self.assertRaises(OutsideLab, msg=repr(address)):
                check_target(address)
        for address in ("10.77.5.20", "10.77.5.1", "10.77.5.254"):
            self.assertEqual(check_target(address), address)

    def test_refusal_comes_first(self):
        """It refuses before it opens any connection, and it refuses more than 5,000 bundles"""
        opened = []

        async def no_connection(*args):
            opened.append(args)
            raise ConnectionError
        real, overload.asyncio.open_connection = overload.asyncio.open_connection, no_connection
        try:
            for wires, target in (([b"x"], "8.8.8.8"), ([b"x"], "example.org"), ([b"x"] * 5_001, "10.77.5.20")):
                with self.assertRaises(OutsideLab):
                    asyncio.run(overload.flood(wires, 10, target))
        finally:
            overload.asyncio.open_connection = real
        self.assertEqual(opened, [])

    def test_no_way_out(self):
        """It refuses to run on a machine that has a route to anywhere but the lab"""
        check_no_way_out(HEAD + LAB_ROUTE)
        for route in ("eth0 00000000 010011AC 0003 0 0 0 00000000 0 0 0\n",      # a default route
                      "eth0 000011AC 00000000 0001 0 0 0 0000FFFF 0 0 0\n",      # 172.17.0.0/16
                      "eth0 00004D0A 00000000 0001 0 0 0 0000FFFF 0 0 0\n"):     # 10.77.0.0/16: larger than the lab
            with self.assertRaises(OutsideLab):
                check_no_way_out(HEAD + LAB_ROUTE + route)


class Live(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if "--live" not in sys.argv or not Path(sys.argv[sys.argv.index("--live") + 1]).exists():
            raise unittest.SkipTest("no live run: start it with python run.py tests")
        cls.run_ = json.loads(Path(sys.argv[sys.argv.index("--live") + 1]).read_text(encoding="utf-8"))

    def test_checks(self):
        """In the live network every message arrived exactly once, no junk got past relay 1, and all accounts add up"""
        self.assertEqual([what for what, ok in self.run_["checks"].items() if not ok], [])
        self.assertEqual(len(self.run_["checks"]), 5)

    def test_junk(self):
        """In the live network relay 1 dropped every junk bundle, for four different reasons"""
        self.assertEqual(sum(self.run_["dropped"].values()), sum(self.run_["junk"].values()))
        self.assertEqual({k.split(": ")[0] for k in self.run_["dropped"]}, {"relay1"})
        self.assertGreaterEqual(set(self.run_["dropped"]), {"relay1: bad neighbour tag", "relay1: bad signature", "relay1: malformed", "relay1: over its allowance"})

    def test_keys(self):
        """In the live network an urgent message found no one-time key and went at once, marked as less protected"""
        self.assertGreaterEqual(self.run_["found no key"], 1)
        marked = [o["message"] for o in self.run_["opened"] if o["key"] == "less protected"]
        self.assertEqual(marked, ["Point the antenna at relay 2."])
