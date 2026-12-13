import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import demo_limits as limits


class PublicDeadlineTests(unittest.TestCase):
    def test_beijing_midnight(self):
        cutoff = datetime.fromisoformat("2026-12-27T16:00:00+00:00").timestamp()
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(limits, "DATABASE", Path(folder) / "test.sqlite"),
            patch.object(limits, "PUBLIC", True),
            patch("demo_limits.time.time") as clock,
        ):
            clock.return_value = cutoff - 1
            self.assertTrue(limits.online_open())
            self.assertEqual(limits.reserve(), "")
            clock.return_value = cutoff
            self.assertFalse(limits.online_open())
            self.assertIn("已结束", limits.check_capacity(1))
            self.assertIn("已结束", limits.reserve())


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

    def test_preflight_is_free_and_each_question_reserves_one(self):
        with patch.object(limits, "TOTAL", 3):
            for needed in (3, 2, 1):
                self.assertEqual(limits.check_capacity(needed), "")
                self.assertEqual(limits.reserve(needed), "")
                self.assertIn("共享联网额度", limits.check_capacity(needed))
                self.assertIn("共享联网额度", limits.reserve(needed))
            self.assertIn("已用完", limits.reserve())

    def test_preflight_cannot_bypass_concurrent_limit(self):
        with patch.object(limits, "TOTAL", 3):
            self.assertEqual(limits.check_capacity(3), "")
            self.assertEqual(limits.check_capacity(3), "")
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(limits.reserve, [3, 3]))
            self.assertEqual(results.count(""), 1)
            self.assertIn("额度不足", limits.check_capacity(3))
            self.assertEqual(limits.check_capacity(2), "")

    def test_invalid_needed_cannot_bypass_cap(self):
        with patch.object(limits, "TOTAL", 0):
            with self.assertRaises(ValueError):
                limits.reserve(0)
            with self.assertRaises(ValueError):
                limits.check_capacity(-1)

    def test_rate_limit_and_cutoff(self):
        with patch.object(limits, "PER_MINUTE", 1):
            self.assertEqual(limits.check_capacity(3), "")
            self.assertFalse(limits.reserve())
            self.assertIn("稍后", limits.check_capacity(2))
            self.assertIn("稍后", limits.reserve())
        with patch.object(limits, "DEADLINE", 0):
            self.assertIn("已结束", limits.check_capacity(3))
            self.assertIn("已结束", limits.reserve())

    def test_local_mode_and_database_failure(self):
        with patch.object(limits, "PUBLIC", False):
            self.assertFalse(limits.check_capacity(3))
            self.assertFalse(limits.reserve())
            self.assertFalse(self.db.exists())
        self.db.parent.touch()
        self.assertIn("无法核对", limits.check_capacity(3))
        self.assertIn("无法核对", limits.reserve())
