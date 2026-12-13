"""从 Streamlit 页面走完虚构练习，不启动服务器。"""

import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import interviewer


APP = Path(__file__).resolve().parents[1] / "app.py"
FIRST = "我们优化了模型，准确率提升很多。"
REVISED = "我在训练集加入了随机裁剪。组员同时改了学习率，所以我无法单独判断裁剪的效果。"
FOLLOW_UP = "你说“我们优化了模型”，你亲手改了哪一项？"
QUESTION = "选一个你做过的项目。你亲手解决了哪个问题，怎么判断这个改动有效？"


class PageCase(unittest.TestCase):
    key = ""

    def setUp(self):
        key = patch("deepseek_api.configured_key", return_value=self.key)
        key.start()
        self.addCleanup(key.stop)
        component = patch("voice_input._media", return_value={})
        self.media = component.start()
        self.addCleanup(component.stop)
        self.app = AppTest.from_file(APP).run()
        self.assertFalse(self.app.exception)
        self.click("单题练习")
        self.state = self.app.session_state

    def click(self, label):
        buttons = [button for button in self.app.button if button.label == label]
        self.assertEqual(len(buttons), 1, label)
        buttons[0].click().run()
        self.assertFalse(self.app.exception)
        return buttons[0]

    def submit(self, label, answer):
        self.assertEqual(len(self.app.text_area), 1)
        self.app.text_area[0].input(answer)
        return self.click(label)

    def page_text(self):
        kinds = {
            "text",
            "markdown",
            "caption",
            "title",
            "header",
            "subheader",
            "warning",
            "info",
            "success",
            "error",
        }
        return "\n".join(node.value for node in self.app.main if node.type in kinds)


class PracticePageTests(PageCase):
    def test_dictate_both_answers(self):
        for label, answer in (("初答", FIRST), ("重答", REVISED)):
            turn = self.media.call_args.kwargs["data"]["turn"]
            self.media.return_value = {"submit": {"turn": turn, "text": answer}}
            self.app.run()
            self.assertFalse(self.app.exception)
            self.assertEqual(self.app.text_area[0].value, answer)
            self.app.run()
            self.assertEqual(self.app.text_area[0].value, answer)
            self.click("提交" + label)
        self.assertEqual(self.state["stage"], "complete")

    @patch.object(interviewer, "compare_answers", wraps=interviewer.compare_answers)
    @patch.object(
        interviewer, "generate_follow_up", wraps=interviewer.generate_follow_up
    )
    def test_round_reruns_and_reset(self, follow_up, compare):
        self.assertIn(QUESTION, self.page_text())
        self.assertFalse(self.app.checkbox)
        first_button = self.submit("提交初答", FIRST)
        # 重放上一页的点击，模拟快速连点后迟到的提交事件。
        first_button.click().run()
        self.assertFalse(self.app.exception)
        self.app.run()
        self.assertEqual(self.state["stage"], "rewrite")
        self.assertEqual(self.page_text().count(FOLLOW_UP), 1)
        self.assertIn(FIRST, self.page_text())
        self.assertIn("完整回答原题", self.page_text())
        compare.assert_not_called()

        rewrite_button = self.submit("提交重答", REVISED)
        rewrite_button.click().run()
        self.assertFalse(self.app.exception)
        self.app.run()
        self.assertEqual(self.state["stage"], "complete")
        follow_up.assert_called_once_with(FIRST)
        compare.assert_called_once_with(FIRST, REVISED)
        columns = [[item.value for item in column.text] for column in self.app.columns]
        self.assertTrue(
            any(
                FIRST in left and REVISED in right
                for left, right in zip(columns, columns[1:])
            )
        )
        for phrase in ("个人行动", "验证证据", "结论边界", "固定学习率"):
            self.assertIn(phrase, self.page_text())

        self.click("重新练习")
        # 新一轮即使又处于初答阶段，也不能接收上一轮的迟到事件。
        first_button.click().run()
        self.assertFalse(self.app.exception)
        follow_up.assert_called_once_with(FIRST)
        self.assertEqual(self.state["stage"], "initial")
        for key in (
            "first_answer",
            "revised_answer",
            "follow_up",
            "comparison",
            "submitted",
        ):
            self.assertFalse(self.state[key])
        self.assertEqual(self.app.text_area[0].value, "")
        self.submit("提交初答", FIRST)
        self.assertEqual(follow_up.call_count, 2)
        self.assertEqual(self.app.text_area[0].value, "")

    @patch.object(interviewer, "compare_answers")
    @patch.object(
        interviewer, "generate_follow_up", wraps=interviewer.generate_follow_up
    )
    def test_whitespace_rejected_without_trimming_valid_answer(
        self, follow_up, compare
    ):
        self.submit("提交初答", " \t\n　")
        self.assertEqual(self.state["stage"], "initial")
        self.assertTrue(self.app.error)
        follow_up.assert_not_called()

        original = f"  {FIRST}\n  "
        self.submit("提交初答", original)
        self.submit("提交重答", "　 \n")
        self.assertEqual(self.state["stage"], "rewrite")
        self.assertTrue(self.app.error)
        self.assertEqual(self.state["first_answer"], original)
        follow_up.assert_called_once_with(original)
        compare.assert_not_called()

    @patch.object(interviewer, "mock_comparison", return_value=None)
    @patch.object(
        interviewer, "mock_follow_up", side_effect=TimeoutError("模拟异常细节")
    )
    def test_fallbacks_keep_answers_and_hide_exception(self, follow_up, compare):
        self.submit("提交初答", FIRST)
        self.assertIn("备用追问", self.page_text())
        self.assertNotIn("模拟异常细节", self.page_text())
        self.submit("提交重答", REVISED)
        self.app.run()
        self.assertIn("本地自评表", self.page_text())
        self.assertEqual(self.state["first_answer"], FIRST)
        self.assertEqual(self.state["revised_answer"], REVISED)
        self.assertEqual(len(self.app.checkbox), 6)
        self.app.checkbox[0].check().run()
        self.assertTrue(self.app.checkbox[0].value)
        follow_up.assert_called_once()
        compare.assert_called_once()

        self.click("重新练习")
        self.submit("提交初答", FIRST)
        self.submit("提交重答", REVISED)
        self.assertEqual(len(self.app.checkbox), 6)
        self.assertFalse(any(box.value for box in self.app.checkbox))

    def test_wrong_quotes_fall_back_and_markup_stays_plain_text(self):
        answer = "我整理了 **虚构标签**。\n第二段保留换行。"
        invalid = interviewer.mock_comparison(answer, REVISED)
        invalid["revised"]["action"] = "我整理了 **虚构标签**"
        with (
            patch.object(
                interviewer,
                "mock_follow_up",
                return_value={"focus": "action", "quote": "虚构的错误引文"},
            ),
            patch.object(interviewer, "mock_comparison", return_value=invalid),
        ):
            self.submit("提交初答", answer)
            self.assertIn("备用追问", self.page_text())
            self.assertNotIn("虚构的错误引文", self.page_text())
            self.submit("提交重答", REVISED)
            self.assertIn("本地自评表", self.page_text())
            self.assertIn(answer, [node.value for node in self.app.text])
            self.assertIn(REVISED, [node.value for node in self.app.text])
            self.assertFalse(
                any("虚构标签" in node.value for node in self.app.markdown)
            )
