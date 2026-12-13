import unittest
from concurrent.futures import Future
from unittest.mock import patch
from supervision import Supervisor, classify, LIMIT
from preparation import plan, INTRO, PROJECT, ROLE, COURSE, UNFAMILIAR, TOPICS
from coaching import EXAMPLES, TEACHING, hint
import deepseek_api as api


class SupervisorTests(unittest.TestCase):
    def setUp(self):
        def stub(name, value):
            p = patch("supervision." + name, return_value=value)
            self.addCleanup(p.stop)
            return p.start()

        self.clock = stub("monotonic", 100)
        self.reserve = stub("demo_limits.reserve", "")
        stub("api.configured_key", "dummy")
        self.future = Future()
        self.submit = stub("POOL.submit", self.future)
        self.s = Supervisor()
        self.event = {"turn": "1_0", "seq": 1, "text": "虚构" * 20}

    def accept(self, **kwargs):
        return self.s.accept(self.event | kwargs, "1_0", "为什么？", 60)

    def test_reject_invalid_and_duplicate(self):
        for e in [{"seq": True}, {"turn": "0_0"}, {"text": "短"}, {"text": "长" * 241}]:
            self.assertFalse(self.accept(**e))
        self.reserve.assert_not_called()
        self.accept()
        self.accept()
        self.submit.assert_called_once()
        self.reserve.assert_called_once_with(needed=4)
        self.future.set_result("repeat")
        self.assertTrue(self.s.poll("1_0"))
        self.assertEqual(self.s.reply["status"], "repeat")
        self.assertFalse(self.s.poll("1_0"))
        self.assertTrue(self.accept(seq=2))
        self.assertEqual(self.s.reply["status"], "skip")
        self.submit.assert_called_once()

    def test_stale_after_turn_and_timeout(self):
        self.accept()
        self.future.set_result("repeat")
        self.assertFalse(self.s.poll("1_1"))
        self.assertIsNone(self.s.reply)
        self.clock.return_value += 12
        self.accept()
        self.clock.return_value += 10
        self.assertFalse(self.s.poll("1_0"))
        self.assertIsNone(self.s.reply)

    def test_limit_and_failure(self):
        self.reserve.return_value = "额度不足"
        self.assertTrue(self.accept())
        self.assertEqual(self.s.reply["status"], "limit")
        self.s.used = LIMIT
        self.reserve.return_value = ""
        self.assertTrue(self.accept(seq=2))
        self.submit.assert_not_called()
        self.reserve.assert_called_once()
        with (
            patch("supervision.api._request", side_effect=TimeoutError),
            patch("supervision.demo_limits.online_open", return_value=True),
        ):
            self.assertEqual(classify("dummy", "问题", "回答", 108), "skip")

    def test_beginner_guidance(self):
        topics = {t[0] for t in (INTRO, PROJECT, ROLE, COURSE, UNFAMILIAR)} | {
            t[1] for t in TOPICS
        }
        self.assertEqual(topics, set(EXAMPLES))
        self.assertIn("后端实习生", hint("请先介绍自己", "后端实习生", True))
        self.assertIn("样本", hint("如何区分误报与漏报？", "算法"))
        for prompt in (api.REVIEW_PROMPT, api.REPORT_PROMPT, api.PRACTICE_PROMPT):
            self.assertIn(TEACHING, prompt)
        self.assertNotIn(TEACHING, api.INTERVIEW_PROMPT)

    def test_plan(self):
        rows = plan("算法实习生", "大二", "NLL", True, 1)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][0][0], "负对数似然")
        self.assertEqual(plan("产品实习生", "", "", False, 5)[0][0][0], "验证用户需求")
        self.assertIn(
            "从课程里找经历", [row[0][0] for row in plan("编辑", "", "", True, 4)]
        )
