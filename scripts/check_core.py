import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
required = {"test_installer", "test_checks", "test_learning", "test_core_entry"}


class Coverage(unittest.TextTestResult):
    def addSuccess(self, test):
        required.discard(test.__class__.__module__)
        super().addSuccess(test)


suite = unittest.defaultTestLoader.discover("tests")
result = unittest.TextTestRunner(verbosity=2, resultclass=Coverage).run(suite)
if required:
    print("BLOCK missing, empty or unsuccessful suite(s):", ", ".join(sorted(required)), file=sys.stderr)
sys.exit(0 if result.wasSuccessful() and not required else 1)
