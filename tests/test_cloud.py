import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import demo_limits


class CloudEntryTests(unittest.TestCase):
    def test_public_mode_and_cutoff(self):
        entry = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        with (
            patch("voice_input._media", return_value={}),
            patch.object(demo_limits, "PUBLIC", False),
            patch.object(demo_limits, "DEADLINE", float("inf")),
            patch("deepseek_api.configured_key", return_value="dummy"),
            patch("deepseek_api.requests.post") as post,
        ):
            page = AppTest.from_file(entry).run()
            self.assertFalse(page.exception)
            self.assertTrue(demo_limits.PUBLIC)
            next(b for b in page.button if b.label == "单题练习").click().run()
            self.assertEqual(len(page.checkbox), 1)
            with patch.object(demo_limits, "DEADLINE", 0):
                page.run()
                self.assertFalse(page.exception)
                self.assertFalse(page.checkbox)
                self.assertEqual(len(page.text_area), 1)
            post.assert_not_called()
