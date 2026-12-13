"""产品测试报告的虚构复现材料。"""

from copy import deepcopy
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import deepseek_api as api
import interviewer
from interview_session import Interview, build_report
from resume_input import parse_resume
from tests.test_app import APP, PageCase
from tests.test_interview_page import REPORT


class AvailabilityTests(unittest.TestCase):
    def test_missing_config_before_form(self):
        with (
            patch("voice_input._media", return_value={}),
            patch.object(api, "configured_key", return_value=""),
            patch("requests.get") as get,
        ):
            page = AppTest.from_file(APP).run()
            self.assertFalse(page.exception)
            self.assertIn("尚未配置", page.warning[0].value)
            self.assertFalse(page.text_input)
            self.assertTrue(any(b.label == "单题练习" for b in page.button))
            get.assert_not_called()

    def test_cloud_uses_top_level_setting(self):
        with (
            patch("demo_limits.PUBLIC", True),
            patch.dict("os.environ", {"DEEPSEEK_API_KEY": ""}),
            patch("streamlit.secrets", {"DEEPSEEK_API_KEY": " fake "}),
            patch.object(api, "SECRET_FILE") as file,
        ):
            self.assertEqual(api.configured_key(), "fake")
            file.read_text.assert_not_called()


class PracticeTests(PageCase):
    key = "dummy"

    @patch("requests.post")
    def test_redirect_then_simplify(self, post):
        self.app.checkbox[0].check()
        self.submit("提交初答", "今天晚饭吃火锅，明天去公园散步。")
        self.assertIn("回到项目经历", self.page_text())
        self.submit("提交重答", "不知道")
        self.assertIn("拆小", self.page_text())
        self.assertNotIn("逐项对照", self.page_text())
        post.assert_not_called()

    def test_signals(self):
        clues = interviewer.mock_comparison(
            "我用 Python 去掉了书名两端的空格。",
            "我负责清洗书名，对比了清洗前后的重复率。",
        )
        self.assertTrue(clues["first"]["action"])
        self.assertTrue(clues["revised"]["evidence"])
        self.assertIn(
            "回到项目",
            interviewer.generate_follow_up(
                "我亲手加了辣椒，对比了加辣前后的口感。"
            ).text,
        )

    def test_empty_and_repetitive(self):
        for invalid in ("\u200b", "\u3164", "\ufeff", "，！？……"):
            with self.assertRaises(ValueError):
                parse_resume(invalid)
            with self.assertRaises(ValueError):
                interviewer.require_answer(invalid)
        with self.assertRaises(ValueError):
            interviewer.require_answer("啊" * 600)
        valid = "".join(f"清洗第{i:03d}批书名。" for i in range(60))
        self.assertEqual(len(valid), 600)
        interviewer.require_answer(valid)
        with self.assertRaises(ValueError):
            interviewer.require_answer(valid + "。")


class AttributionTests(unittest.TestCase):
    @patch.object(api, "_request")
    def test_no_unsupported_premises(self, request):
        for answer, question in [
            ("我没有训练模型。", "训练模型时，你会如何选择参数？"),
            ("我只清洗书名，没有训练模型。", "你训练模型时如何选择参数？"),
            ("我们团队提升了准确率。", "你个人提升准确率时用了什么方法？"),
            ("我计划进行消融实验。", "你做完消融实验后有什么发现？"),
            ("如果条件允许，我做了对照实验。", "你做了对照实验后发现了什么？"),
        ]:
            request.return_value = {"question": question}
            history = [{"question": api.OPENING, "answer": answer}]
            with self.subTest(answer=answer), self.assertRaises(ValueError):
                api.interview_question("模型训练课程", "算法实习", history)
        request.return_value = {"question": "你清洗书名时如何判断是否重复？"}
        self.assertEqual(
            api.interview_question(
                "书架",
                "实习",
                [{"question": api.OPENING, "answer": "我只清洗书名，没有训练模型。"}],
            ),
            request.return_value["question"],
        )

    @patch.object(api, "_request")
    def test_reject_before_card_creation(self, request):
        for answer, field, claim in [
            (
                "我只清洗书名，没有训练模型。",
                "overall",
                "你独立训练了模型，准确率达到98%。",
            ),
            ("我没有训练模型。", "quote", "训练模型"),
            ("我没有训练模型。", "analysis", "你独立训练了模型。"),
            ("我们团队提升了准确率。", "analysis", "你个人提升了准确率。"),
            ("我计划进行消融实验。", "analysis", "你已经完成消融实验。"),
            ("我没有测量效果。", "weakness", "方案提升了20%。"),
            ("我只参与数据清洗。", "template", "你负责了完整系统开发。"),
            ("我只清洗书名。", "exercise", "你上线后如何维护模型？"),
        ]:
            row = deepcopy(REPORT["turns"][-1])
            row.update(turn=1, quote=answer)
            report = {"overall": "建议补充依据", "turns": [row]}
            (report if field == "overall" else row)[field] = claim
            request.return_value = report
            interview = Interview(
                "虚构岗位",
                "",
                [{"question": api.OPENING, "answer": answer}],
                finished=True,
            )
            state = {}
            with self.subTest(claim=claim):
                if field == "quote":
                    with self.assertRaises(api.FormatError):
                        build_report(interview, state)
                    self.assertNotIn("review_cards", state)
                    self.assertIsNone(interview.report)
                else:
                    build_report(interview, state)
                    self.assertIn("partial", interview.report)
                    self.assertNotIn(claim, str(interview.report))
                    self.assertNotIn(claim, str(state))
                    if field in ("weakness", "exercise"):
                        self.assertFalse(state["review_cards"])
