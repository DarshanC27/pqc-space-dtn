"""Stage 7: the texts and the pages say what the saved results say."""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))


@unittest.skipUnless((ROOT / "project.json").exists() and (ROOT / "results" / "overload.json").exists(), "the full experiments have not run yet")
class Pages(unittest.TestCase):
    def test_every_number_comes_from_a_saved_run(self):
        """README, REPORT, project.json, both pages and the picture are exactly what the saved results give"""
        import report
        t = json.loads((ROOT / "project.json").read_text(encoding="utf-8"))["tests"]
        made = report.texts(report.Results(ROOT / "results"), (t["passed"], t["failed"], t["skipped"]), t["date"])
        self.assertEqual([name for name, text in made.items() if (ROOT / name).read_text(encoding="utf-8") != text], [])

    def test_claims_in_words(self):
        """What the report says in words is true for every saved run, not only on average"""
        rows = [r for r in json.loads((ROOT / "results" / "overload.json").read_text(encoding="utf-8"))["rows"] if r["profile"] == "compiled"]
        pick = lambda **want: [r for r in rows if all(r[k] == v for k, v in want.items())]
        self.assertEqual({r["share"] for r in rows if r["times"] <= 1}, {1})                       # little junk: every order delivers everything
        self.assertEqual({r["share"] for r in pick(factor=10, kind="outsider") if r["order"] != "checks off"}, {1})  # a fast processor: the order does not matter
        for r in pick(kind="outsider", factor=50, times=100) + pick(kind="outsider", factor=10, times=100):
            if r["order"] == "checks off":
                self.assertEqual(set(r["dropped"]["real"]), {"relay1: store full"})
        for a, b in zip(pick(kind="outsider", order="signature last"), pick(kind="outsider", order="signature last, allowances")):
            self.assertLess(abs(a["share"] - b["share"]), 0.03)                                     # an allowance does nothing against junk without a tag
        for times in (10, 100):
            for factor in (10, 50, 200):
                claimed, none = (max(r["share"] for r in pick(kind="insider", times=times, factor=factor, order=o, by_neighbour=b))
                                 for o, b in (("signature last, allowances", False), ("signature last", True)))
                self.assertLess(claimed, none)                                                      # believing the claimed sender is worse than no allowance

    def test_links(self):
        """Every file that README and REPORT link to exists"""
        for name in ("README.md", "REPORT.md"):
            links = re.findall(r"\]\(([^)#]+)\)", (ROOT / name).read_text(encoding="utf-8"))
            self.assertGreater(len(links), 2)
            self.assertEqual([x for x in links if not x.startswith("https://") and not (ROOT / x).exists()], [], name)

    def test_pages_stand_alone(self):
        """The pages load nothing from outside"""
        for name in ("results.html", "story.html", "docs/architecture.svg"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertEqual(re.findall(r"(?:src|xlink:href)\s*=\s*[\"']?http[^\"' >]*|@import[^;]*|url\(\s*[\"']?http[^)]*|<link[^>]*>|fetch\(", text), [], name)

    def test_story_steps(self):
        """The story shows the eleven steps of the data flow, each with its own arrow"""
        text = (ROOT / "story.html").read_text(encoding="utf-8")
        self.assertEqual([int(n) for n in re.findall(r'class="edge" data-n="(\d+)"', text)], list(range(1, 12)))
