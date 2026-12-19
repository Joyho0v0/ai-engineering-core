import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
required = {"test_installer", "test_checks", "test_learning", "test_core_entry"}


class Result(unittest.TextTestResult):
    passed = False

    def addSuccess(self, test):
        self.passed = True
        super().addSuccess(test)


class Discovery(unittest.TestLoader):
    def loadTestsFromModule(self, module, *args, **kwargs):
        suite = super().loadTestsFromModule(module, *args, **kwargs)
        if module.__name__ in required:
            result = unittest.TextTestRunner(verbosity=2, resultclass=Result).run(suite)
            if not result.wasSuccessful() or not result.passed:
                sys.exit(f"BLOCK {module.__name__}: failed or empty suite")
            required.remove(module.__name__)
            return self.suiteClass()
        return suite


remaining = Discovery().discover("tests")
if required:
    sys.exit("BLOCK missing: " + ", ".join(sorted(required)))
if remaining.countTestCases():
    sys.exit(0 if unittest.TextTestRunner(verbosity=2).run(remaining).wasSuccessful() else 1)
