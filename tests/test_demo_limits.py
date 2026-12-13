import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import demo_limits as limits


class DemoLimitTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "private" / "test.sqlite"
        for change in (
            patch.object(limits, "DATABASE", self.db),
            patch.object(limits, "PUBLIC", True),
            patch.object(limits, "DEADLINE", float("inf")),
        ):
            change.start()
            self.addCleanup(change.stop)

    def test_parallel_sessions_share_one_cap(self):
        with patch.object(limits, "TOTAL", 4):
            with ThreadPoolExecutor(max_workers=6) as pool:
                results = list(pool.map(lambda _: limits.reserve(), range(10)))
            self.assertEqual(results.count(""), 4)
            self.assertIn("共享联网额度", limits.reserve())

    def test_rate_limit_and_cutoff(self):
        with patch.object(limits, "PER_MINUTE", 1):
            self.assertFalse(limits.reserve())
            self.assertIn("稍后", limits.reserve())
        with patch.object(limits, "DEADLINE", 0):
            self.assertIn("已结束", limits.reserve())

    def test_local_mode_and_database_failure(self):
        with patch.object(limits, "PUBLIC", False):
            self.assertFalse(limits.reserve())
            self.assertFalse(self.db.exists())
        self.db.parent.touch()
        self.assertIn("无法核对", limits.reserve())
