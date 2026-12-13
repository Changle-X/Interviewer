"""仅用虚构回答测试本地响应、逐版引文校验和降级路径。"""

import unittest
from unittest.mock import patch

import interviewer as interview


FIRST = "我们优化了模型，准确率提升很多。"
REVISED = "我在训练集加入了随机裁剪。组员同时改了学习率，所以我无法单独判断裁剪的效果。"


class PracticeTests(unittest.TestCase):
    def test_example(self):
        follow_up = interview.generate_follow_up(FIRST)
        self.assertFalse(follow_up.fallback)
        self.assertEqual(follow_up.text, "你说“我们优化了模型”，你亲手改了哪一项？")
        result = interview.compare_answers(FIRST, REVISED)
        self.assertFalse(result.fallback)
        self.assertEqual(
            [row.dimension.name for row in result.rows],
            ["个人行动", "验证证据", "结论边界"],
        )
        self.assertTrue(all(row.first_quote is None for row in result.rows))
        action, evidence, boundary = result.rows
        self.assertEqual(action.revised_quote, "我在训练集加入了随机裁剪")
        self.assertIsNone(evidence.revised_quote)
        self.assertIn("无法单独判断", boundary.revised_quote)
        self.assertIn("建议固定学习率", result.suggestion)
        self.assertNotIn("%", result.suggestion)

    def test_one_question_targets_the_next_gap(self):
        for answer, expected in (
            ("  我整理了标签。\n  ", "什么对照"),
            ("我固定学习率后，对比了有无裁剪的两组。", "不能单独归因"),
            ("我固定学习率，对比了有无裁剪的两组。仍无法单独归因。", "是否稳定"),
            ("我们改了参数，指标有变化。", "亲手"),
        ):
            with self.subTest(answer=answer):
                follow_up = interview.generate_follow_up(answer)
                self.assertIn(follow_up.quote, answer)
                self.assertIn(expected, follow_up.text)
                self.assertEqual(follow_up.text.count("？"), 1)

    def test_identical_answers_remain_separate_versions(self):
        answer = "我固定学习率后，对比了有无裁剪的两组，验证集准确率均为 80%。"
        result = interview.compare_answers(answer, answer)
        self.assertFalse(result.fallback)
        self.assertIn("对比了", result.rows[1].revised_quote)
        for row in result.rows:
            self.assertEqual(row.first_quote, row.revised_quote)
            if row.first_quote:
                self.assertIn(row.first_quote, answer)

    def test_no_personal_credit_for_other_people_or_unrealized_plans(self):
        for answer in (
            "我们加入了裁剪，团队准确率提升了 3%。",
            "如果我加了裁剪，准确率可能提升。下周我计划做对照实验。",
            "我将固定学习率，对比有无裁剪的两组。",
            "假如时间充足，我固定学习率后做了两组对照。",
            "我不负责模型改动。组员改了学习率。",
            "我不确定他改了什么。",
            "我对训练集不熟悉。",
            "我看见小李改了学习率。",
            "我让小王改了学习率。",
            "小李帮我改了学习率。",
        ):
            with self.subTest(answer=answer):
                result = interview.compare_answers(FIRST, answer)
                self.assertFalse(result.fallback)
                self.assertIsNone(result.rows[0].revised_quote)
                self.assertIsNone(result.rows[1].revised_quote)

    def test_personal_action_with_negated_validation(self):
        answer = "我加了裁剪，但我没有做对照实验，无法单独归因。"
        action, evidence, boundary = interview.compare_answers(FIRST, answer).rows
        self.assertEqual(action.revised_quote, "我加了裁剪")
        self.assertIsNone(evidence.revised_quote)
        self.assertIn("无法单独归因", boundary.revised_quote)

    def test_finished_action_before_a_planned_experiment(self):
        for action in ("我实现了数据增强来防止过拟合", "我将学习率调低了"):
            answer = action + "，下周计划固定其他条件做对照。"
            result = interview.compare_answers(FIRST, answer)
            self.assertEqual(result.rows[0].revised_quote, action)
            self.assertIsNone(result.rows[1].revised_quote)

    @patch.object(interview, "mock_comparison")
    @patch.object(interview, "mock_follow_up")
    def test_invalid_input_never_reaches_mock(self, follow_up, comparison):
        for answer in ("", " \t\r\n　", None):
            with self.assertRaises(ValueError):
                interview.generate_follow_up(answer)
            with self.assertRaises(ValueError):
                interview.compare_answers(answer, REVISED)
            with self.assertRaises(ValueError):
                interview.compare_answers(FIRST, answer)
        follow_up.assert_not_called()
        comparison.assert_not_called()


class FallbackTests(unittest.TestCase):
    def test_follow_up_failure(self):
        for invalid in (
            TimeoutError("虚构超时信息"),
            None,
            "",
            [],
            {},
            {"focus": "unknown", "quote": "模型"},
            {"focus": "action", "quote": " "},
            {"focus": "action", "quote": "我们优化过模型"},
            {"focus": "action", "quote": "模型", "other": "额外断言"},
        ):
            with (
                self.subTest(response=invalid),
                patch.object(
                    interview, "mock_follow_up", side_effect=[invalid]
                ) as mock,
                self.assertNoLogs(),
            ):
                follow_up = interview.generate_follow_up(FIRST)
                mock.assert_called_once_with(FIRST)
                self.assertTrue(follow_up.fallback)
                self.assertIn(follow_up.quote, FIRST)
                self.assertEqual(follow_up.text.count("？"), 1)
                self.assertNotIn("虚构超时信息", follow_up.text)

    def test_comparison_failure(self):
        for invalid in (
            TimeoutError("虚构超时信息"),
            None,
            "",
            [],
            {},
            {"first": {}, "revised": None},
            {"first": {"action": FIRST}, "revised": {}},
        ):
            with (
                self.subTest(response=invalid),
                patch.object(
                    interview, "mock_comparison", side_effect=[invalid]
                ) as mock,
                self.assertNoLogs(),
            ):
                result = interview.compare_answers(FIRST, REVISED)
                mock.assert_called_once_with(FIRST, REVISED)
                self.assertTrue(result.fallback)
                self.assertFalse(result.rows)
                self.assertNotIn("虚构超时信息", result.suggestion)

    def test_wrong_version_fabrication_or_unsupported_context(self):
        for version, quote in (
            ("first", "我在训练集加入了随机裁剪"),
            ("revised", "我们优化了模型"),
            ("revised", "我在训练集添加了随机裁剪"),
            ("revised", "　"),
            ("revised", 42),
            ("first", "我们优化了模型"),
        ):
            with self.subTest(version=version, quote=quote):
                invalid = interview.mock_comparison(FIRST, REVISED)
                invalid[version]["action"] = quote
                with patch.object(interview, "mock_comparison", return_value=invalid):
                    self.assertTrue(interview.compare_answers(FIRST, REVISED).fallback)

    def test_cannot_extract_achievement_from_a_hypothesis(self):
        answer = "假如有时间，我加入了随机裁剪。"
        invalid = interview.mock_comparison(FIRST, answer)
        invalid["revised"]["action"] = "我加入了随机裁剪"
        with patch.object(interview, "mock_comparison", return_value=invalid):
            self.assertTrue(interview.compare_answers(FIRST, answer).fallback)
