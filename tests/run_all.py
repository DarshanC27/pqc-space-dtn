"""Runs every test and saves the result: python tests/run_all.py [--quick] [--live FILE]

The first line of results/tests.txt says how many passed, failed and were skipped. A quick run saves in results/work.
"""
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "experiments"), str(HERE.parent)]


class Report(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.lines, self.began = [], {}

    def startTest(self, test):
        super().startTest(test)
        self.began[test] = time.time()

    def _line(self, test, word, more=""):
        name = (test.shortDescription() or str(test)) + (f"  [{more}]" if more else "")
        self.lines.append(f"{word:7} {type(test).__module__}: {name} ({time.time() - self.began.get(test, time.time()):.1f} s)")
        print(self.lines[-1], flush=True)

    def addSuccess(self, test):
        super().addSuccess(test)
        self._line(test, "passed")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._line(test, "FAILED", str(err[1]).splitlines()[0][:300])

    def addError(self, test, err):
        super().addError(test, err)
        self._line(test, "FAILED", repr(err[1])[:300])

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._line(test, "skipped", reason)


def main():
    suite = unittest.defaultTestLoader.discover(str(HERE), "test_*.py")
    result = unittest.TextTestRunner(stream=open("/dev/null", "w"), resultclass=Report, verbosity=0).run(suite)
    failed, skipped = len(result.failures) + len(result.errors), len(result.skipped)
    first = f"{result.testsRun - failed - skipped} passed, {failed} failed, {skipped} skipped"
    details = "".join(f"\n--- {test}\n{text}" for test, text in result.failures + result.errors)
    folder = HERE.parent / "results" / ("work" if "--quick" in sys.argv else "")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "tests.txt").write_text("\n".join([first, "", *result.lines]) + "\n" + details, encoding="utf-8", newline="\n")
    print(details + "\n" + first)
    sys.exit(failed > 0 or result.testsRun == 0)


if __name__ == "__main__":
    main()
