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
