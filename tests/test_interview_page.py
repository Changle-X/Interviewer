"""用虚构简历在 Streamlit 中走完整个面试，不需要真实凭据。"""

import json
import unittest
from unittest.mock import Mock, patch

import requests
from streamlit.testing.v1 import AppTest

from tests.test_app import APP
from tests.test_deepseek import reply
from tests.test_resume_input import word_file

RESUME = "虚构项目：为图书检索系统实现标签分类。"
POSITION = "算法实习生"
QUESTIONS = [
    "你在检索项目中具体负责什么？",
    "你为什么选用这种方法？",
    "你如何验证分类效果？",
]
ANSWERS = ["我负责整理标签。", "原始标签存在重复。", "我还没有做对照实验。"]


class InterviewTests(unittest.TestCase):
    def setUp(self):
        def stub(target, **kwargs):
            mock = patch(target, **kwargs)
            self.addCleanup(mock.stop)
            return mock.start()

        stub("deepseek_api.configured_key", return_value="dummy")
        # AppTest 没有浏览器组件注册表，模拟组件的确认发送事件。
        self.media = stub("voice_input._media", return_value={})
        self.balance = stub("requests.get")
        self.balance.return_value.status_code = 200
        self.balance.return_value.json.return_value = {"is_available": True}
        self.post = stub(
            "requests.post", side_effect=[reply({"question": q}) for q in QUESTIONS]
        )
        self.app = AppTest.from_file(APP).run()
        self.state = self.app.session_state
        self.assertFalse(self.app.exception)
        self.balance.assert_not_called()

    def click(self, label):
        button = next(b for b in self.app.button if b.label == label)
        button.click().run()
        self.assertFalse(self.app.exception)
        return button

    def start(self, position=POSITION, resume=RESUME):
        self.app.text_input[0].input(position)
        self.app.text_area[0].input(resume)
        return self.click("开始面试")

    def answer(self, text):
        chat = self.app.chat_input[0]
        chat.set_value(text).run()
        self.assertFalse(self.app.exception)
        return chat

    def test_three_turns_then_read_only(self):
        start = self.start()
        start.click().run()
        self.assertEqual(self.post.call_count, 1)
        self.assertEqual(len(self.app.chat_message), 1)
        self.answer("　 ")
        self.assertTrue(self.app.error)
        for i, text in enumerate(ANSWERS):
            self.assertEqual(
                self.media.call_args.kwargs["data"]["question"], QUESTIONS[i]
            )
            item = self.answer(text)
            item.set_value(text).run()
            self.app.run()
            self.assertEqual(len(self.state["interview"].history), i + 1)
        self.assertTrue(self.state["interview"].finished)
        self.assertFalse(self.state["interview"].resume)
        self.assertFalse(self.app.chat_input)
        self.assertEqual(len(self.app.chat_message), 6)
        self.balance.assert_called_once()
        self.assertNotIn("json", self.balance.call_args.kwargs)
        self.assertEqual(self.post.call_count, 3)
        for i, call in enumerate(self.post.call_args_list):
            payload = json.loads(call.kwargs["json"]["messages"][1]["content"])
            self.assertEqual(payload["position"], POSITION)
            self.assertEqual(payload["resume"], RESUME)
            self.assertEqual([t["answer"] for t in payload["history"]], ANSWERS[:i])
        self.click("返回首页")
        self.assertIsNone(self.state["interview"])
        self.assertEqual(self.app.text_area[0].value, "")
        self.assertEqual(self.state["requests_used"], 3)

    def test_autoplay_only_once_per_question(self):
        self.start()
        self.assertTrue(self.media.call_args.kwargs["data"]["autoplay"])
        self.assertEqual(self.app.expander[0].label, "改用文字回答")
        self.app.run()
        self.assertFalse(self.media.call_args.kwargs["data"]["autoplay"])
        self.answer(ANSWERS[0])
        self.assertTrue(self.media.call_args.kwargs["data"]["autoplay"])
        self.assertEqual(self.post.call_count, 2)

    def test_spoken_answers_share_turns_with_keyboard(self):
        self.start()
        self.media.return_value = {"submit": {"turn": "1_0", "text": ANSWERS[0]}}
        self.app.run()
        self.assertFalse(self.app.exception)
        self.app.run()  # 上一道题的迟到事件
        self.assertEqual(self.post.call_count, 2)
        self.assertEqual(self.state["interview"].history[0]["answer"], ANSWERS[0])
        self.media.return_value = {}
        self.answer(ANSWERS[1])
        self.media.return_value = {"submit": {"turn": "1_2", "text": ANSWERS[2]}}
        self.app.run()
        self.assertFalse(self.app.exception)
        self.assertTrue(self.state["interview"].finished)
        self.assertFalse(self.app.chat_input)
        self.assertEqual(self.post.call_count, 3)
        self.media.reset_mock()
        self.app.run()
        self.media.assert_not_called()

    def test_empty_form(self):
        self.start(" ")
        self.assertTrue(self.app.error)
        self.start(resume=" ")
        self.assertTrue(self.app.error)
        self.balance.assert_not_called()
        self.post.assert_not_called()

    def test_insufficient_balance(self):
        self.balance.return_value.json.return_value = {"is_available": False}
        self.start()
        self.assertTrue(self.app.get("dialog"))
        self.assertIsNone(self.state["interview"])
        self.assertIn("余额不足", self.app.error[0].value)
        self.app.run()
        self.assertEqual(self.app.text_area[0].value, RESUME)
        self.balance.assert_called_once()
        self.post.assert_not_called()

    def test_no_local_capacity(self):
        self.state["requests_used"] = 4
        self.start()
        self.assertTrue(self.app.get("dialog"))
        self.balance.assert_not_called()
        self.post.assert_not_called()

    def test_no_shared_capacity(self):
        with patch("demo_limits.check_capacity", return_value="共享额度不足"):
            self.start()
        self.assertTrue(self.app.get("dialog"))
        self.balance.assert_not_called()
        self.post.assert_not_called()

    def test_malformed_balance_blocks_model(self):
        self.balance.return_value.json.return_value = {"is_available": "false"}
        self.start()
        self.assertTrue(self.app.error)
        self.post.assert_not_called()

    def test_retry_never_resubmits_answer(self):
        self.post.side_effect = [
            reply({"question": QUESTIONS[0]}),
            requests.Timeout("private"),
            reply({"question": QUESTIONS[1]}),
        ]
        self.start()
        self.answer(ANSWERS[0])
        self.app.run()
        self.assertEqual(self.post.call_count, 2)
        self.assertNotIn("private", self.app.error[0].value)
        self.assertFalse(self.app.chat_input)
        self.click("重试提问")
        self.assertEqual(self.post.call_count, 3)
        self.assertEqual(len(self.state["interview"].history), 1)
        self.assertEqual(len(self.app.chat_input), 1)
        self.click("退出面试")
        self.assertIsNone(self.state["interview"])

    def test_midway_balance_failure(self):
        self.post.side_effect = [
            reply({"question": QUESTIONS[0]}),
            Mock(status_code=402),
        ]
        self.start()
        self.answer(ANSWERS[0])
        self.assertTrue(self.app.get("dialog"))
        self.assertEqual(len(self.app.chat_message), 2)
        self.assertFalse(self.app.chat_input)

    def test_word_input(self):
        data = word_file(f"<w:p><w:r><w:t>{RESUME}</w:t></w:r></w:p>")
        upload = Mock(size=len(data))
        upload.getvalue.return_value = data
        # AppTest 不支持选择本机文件，模拟上传控件交给回调的对象。
        from interview_page import start
        from types import SimpleNamespace

        class Draft(dict):
            __getattr__ = dict.__getitem__
            __setattr__ = dict.__setitem__

        state = Draft(
            round_id=1,
            attempt=0,
            practice=False,
            interview=None,
            position_1=POSITION,
            resume_1="",
            word_1=upload,
        )
        with patch("interview_page.st", SimpleNamespace(session_state=state)):
            start(1, 0)
        self.assertEqual(state.interview.resume, RESUME)
        self.assertTrue(state.pending)
