"""用虚构简历在 Streamlit 中走完整个面试，不需要真实凭据。"""

from copy import deepcopy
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


REPORT = {
    "overall": "能说明职责，需补充验证依据。",
    "turns": [
        {
            "turn": i + 1,
            "quote": answer,
            "analysis": "还需要给出验证依据。",
            "weakness": "验证不充分" if i == 2 else "",
            "exercise": "如何比较两组结果？" if i == 2 else "",
            "template": "在【场景】用【方法】验证。",
            "topic": "",
            "knowledge": "",
        }
        for i, answer in enumerate(ANSWERS)
    ],
}


class InterviewTests(unittest.TestCase):
    def setUp(self):
        def stub(target, **kwargs):
            mock = patch(target, **kwargs)
            self.addCleanup(mock.stop)
            return mock.start()

        self.clock = stub("interview_session.monotonic", return_value=100.0)
        stub("deepseek_api.configured_key", return_value="dummy")
        # AppTest 没有浏览器组件注册表，模拟组件的确认发送事件。
        self.media = stub("voice_input._media", return_value={})
        self.balance = stub("requests.get")
        self.balance.return_value.status_code = 200
        self.balance.return_value.json.return_value = {"is_available": True}
        self.post = stub(
            "requests.post",
            side_effect=[reply({"question": q}) for q in QUESTIONS] + [reply(REPORT)],
        )
        # 首次渲染准备指南的表格时，部分环境加载依赖会超过默认的 3 秒。
        self.app = AppTest.from_file(APP, default_timeout=10).run()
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

    def test_fixed_opening_and_manual_finish(self):
        # 保存模式快照，模拟表单卸载后迟到的事件。
        self.app.radio[0].set_value("语音面试")
        self.app.radio[1].set_value("真实面试模式")
        self.app.checkbox[0].uncheck()
        start = self.start()
        start.click().run()
        self.post.assert_not_called()
        self.assertEqual(len(self.app.chat_message), 1)
        self.answer("　 ")
        self.assertTrue(self.app.error)
        for i, text in enumerate(ANSWERS):
            self.assertEqual(
                self.media.call_args.kwargs["data"]["question"],
                (["请先简单介绍一下自己。"] + QUESTIONS)[i],
            )
            item = self.answer(text)
            item.set_value(text).run()
            self.app.run()
            self.assertEqual(len(self.state["interview"].history), i + 1)
        self.assertFalse(self.state["interview"].finished)
        self.assertEqual(self.state["interview"].question, QUESTIONS[2])
        self.click("结束面试")
        self.assertTrue(self.state["interview"].finished)
        self.assertEqual(self.post.call_count, 3)
        self.click("生成本场面试复盘")
        self.app.run()
        self.assertFalse(self.state["interview"].resume)
        self.assertFalse(self.app.chat_input)
        self.assertEqual(len(self.app.chat_message), 6)
        self.balance.assert_called_once()
        self.assertNotIn("json", self.balance.call_args.kwargs)
        self.assertEqual(self.post.call_count, 4)
        report_call = json.loads(
            self.post.call_args.kwargs["json"]["messages"][1]["content"]
        )
        self.assertNotIn("resume", report_call)
        self.assertEqual(report_call["history"][-1]["answer"], ANSWERS[-1])
        self.assertFalse(self.app.metric)
        self.assertTrue(self.state["interview"].report)
        for i, call in enumerate(self.post.call_args_list[:3]):
            payload = json.loads(call.kwargs["json"]["messages"][1]["content"])
            self.assertEqual(payload["position"], POSITION)
            self.assertEqual(payload["resume"], RESUME)
            self.assertEqual(
                [t["answer"] for t in payload["history"]], ANSWERS[: i + 1]
            )
        self.click("返回首页")
        self.assertIsNone(self.state["interview"])
        self.assertEqual(self.app.text_area[0].value, "")
        self.click("错题集")
        self.assertIn(QUESTIONS[1], [t.value for t in self.app.text])
        self.assertEqual(len(self.state["review_cards"]), 1)
        self.click("返回首页")
        self.click("知识库")
        self.assertTrue(self.app.info)
        self.assertEqual(self.post.call_count, 4)

    def test_download_and_repeat_exercise(self):
        self.start()
        self.answer("\u200b")
        self.assertFalse(self.state["interview"].history)
        self.post.assert_not_called()
        for answer in ANSWERS:
            self.answer(answer)
        self.click("结束面试")
        self.click("放弃复盘并返回首页")
        self.click("留下生成复盘")
        self.click("生成本场面试复盘")
        self.assertTrue(self.app.get("download_button"))
        exported = self.app.code[0].value
        self.assertIn(ANSWERS[-1], exported)
        self.assertIn(REPORT["turns"][-1]["template"], exported)
        self.assertNotIn(RESUME, exported)
        self.click("返回首页")
        self.click("错题集")
        turn = self.media.call_args.kwargs["data"]["turn"]
        self.media.return_value = {"submit": {"turn": turn, "text": "先固定条件"}}
        self.app.run()
        self.assertEqual(self.app.text_area[0].value, "先固定条件")
        self.assertEqual(self.post.call_count, 4)
        self.app.text_area[0].input("……")
        with patch("demo_limits.reserve") as reserve:
            self.click("检查我的回答")
            reserve.assert_not_called()
        draft = "固定其他条件，对比两组重复率。"
        response = {
            "improved": True,
            "quote": draft,
            "feedback": "给出了对照条件和指标。",
        }
        self.post.side_effect = [
            reply({**response, "quote": "不存在"}),
            reply(response),
        ]
        self.app.text_area[0].input(draft)
        self.click("检查我的回答")
        self.assertTrue(self.app.error)
        self.assertNotIn("assessment", self.state["review_cards"][0])
        self.app.text_area[0].input(draft)
        old = self.click("检查我的回答")
        old.click().run()
        self.app.run()
        self.assertEqual(self.post.call_count, 6)
        self.assertTrue(self.app.success)
        self.click("返回首页")
        self.click("错题集")
        self.assertTrue(self.app.success)
        self.assertEqual(self.post.call_count, 6)

    def test_autoplay_only_once_per_question(self):
        self.start()
        self.assertTrue(self.media.call_args.kwargs["data"]["autoplay"])
        self.assertEqual(self.app.expander[0].label, "改用文字回答")
        self.app.run()
        self.assertFalse(self.media.call_args.kwargs["data"]["autoplay"])
        self.answer(ANSWERS[0])
        self.assertTrue(self.media.call_args.kwargs["data"]["autoplay"])
        self.assertEqual(self.post.call_count, 1)

    def test_blank_guided_interview_and_local_retest(self):
        with patch("deepseek_api.configured_key", return_value=""):
            self.click("开始我的第一次面试")
            for _ in range(7):
                self.click("我还不清楚")
            self.assertNotIn("项目理解", self.state["prep_plan"]["areas"])
            self.click("按照推荐方案开始训练")
            current = self.state["interview"]
            self.assertTrue(current.local)
            self.assertFalse(current.monitor)
            self.answer("不知道")
            self.click("暂不确定")
            self.answer("这个我不太清楚")
            self.click("从未学过")
            self.click("结束面试")
            self.assertTrue(current.report["brief"])
            self.app.selectbox[1].select("表达困难").run()
            self.assertEqual(current.probes[0]["reason"], "表达困难")
            self.assertEqual(current.reasons[2], "理解但说不清")
            self.assertNotIn("从未学过", self.app.code[0].value)
            self.app.number_input[0].set_value(17).run()
            self.assertIn("约 17 分钟", self.app.code[0].value)
            self.click("开始学习")
            self.click("重新考察")
            self.app.text_area[0].input("我先尝试一道简单的练习。")
            self.click("提交并自查")
            self.app.run()
            self.assertTrue(any("简单的练习" in x.value for x in self.app.text))
            self.assertEqual(len(current.history), 2)
            self.balance.assert_not_called()
            self.post.assert_not_called()

    def test_empty_guide_symbols_do_not_break_online_questions(self):
        self.click("新手引导")
        self.app.text_area[0].input("。。。")
        self.click("下一步")
        self.click("我还不清楚")
        self.app.text_area[0].input("\u200b")
        self.click("下一步")
        for _ in range(4):
            self.click("我还不清楚")
        self.click("按照推荐方案开始训练")
        self.answer("我第一次参加面试。")
        self.assertEqual(self.post.call_count, 1)
        self.assertFalse(self.state["interview"].fallback)

    def test_skip_all_after_import_does_not_reuse_material(self):
        self.click("新手引导")
        self.app.text_area[1].input("大三 专业：数学\n项目：虚构扫雷建模")
        self.app.text_area[2].input("需要 Python")
        self.click("提取简历信息")
        self.click("上一步")
        self.click("暂时都不确定，直接看看面试流程")
        self.assertNotIn("扫雷", self.state["prep_material"])
        self.assertNotIn("编程基础", self.state["prep_plan"]["areas"])
        self.assertEqual(self.state["guide_answers"], {})
        self.post.assert_not_called()

    def test_reimport_does_not_merge_previous_resume(self):
        self.click("新手引导")
        self.app.text_area[1].input(
            "大三 专业：数学\n求职意向：算法实习生\n项目：虚构扫雷建模"
        )
        self.click("提取简历信息")
        self.click("上一步")
        self.app.text_area[1].input("大二 专业：物理")
        self.click("提取简历信息")
        self.click("我还不清楚")
        self.assertEqual(self.app.text_area[0].value, "")
        self.assertNotIn("扫雷", self.state["guide_answers"].get("project", ""))
        self.post.assert_not_called()

    def test_direct_question_does_not_record_unasked_topic(self):
        self.start("算法实习生", "虚构项目中使用 NLL")
        self.answer("我做过一个检索项目。")
        self.answer("我负责整理标签。")
        current = self.state["interview"]
        self.assertEqual(current.history[1]["question"], QUESTIONS[0])
        self.assertFalse(any(p["area"] == "概率统计" for p in current.probes))

    def test_backend_guide_and_partial_report_recovery(self):
        from tests.test_backend_report import (
            ROLE,
            PROJECT,
            WORRY,
            HISTORY,
            feedback,
            INDEX,
            CACHE,
        )

        self.click("新手引导")
        self.app.text_area[0].input("大三，计算机专业。")
        self.click("下一步")
        self.app.radio[0].set_value("实习")
        self.click("下一步")
        self.app.text_area[0].input(ROLE)
        self.click("下一步")
        self.app.radio[0].set_value("还没面试过")
        self.click("下一步")
        self.app.text_area[0].input(PROJECT)
        self.click("下一步")
        self.click("我还不清楚")
        self.app.text_area[0].input(WORRY)
        self.click("生成准备指南")
        self.assertEqual(self.state["prep_cards"][0][0][0], "个人贡献与证据")
        self.app.radio(key="plan_input").set_value("文字面试")
        self.click("按照推荐方案开始训练")
        self.post.side_effect = [
            reply({"question": q})
            for q in (
                "你在查询项目中负责哪部分？",
                "查询接口是怎样组合地点和日期的？",
                "查询变慢时如何判断索引是否必要？",
                "如何比较复现条件？",
                "缓存会影响观察吗？",
            )
        ] + [
            reply({"overall": "测试", "turns": [feedback(5, "Q3-S1", "缓存")]}),
            reply(
                {
                    "overall": "按原话复习。",
                    "turns": [
                        feedback(5, "Q5-S2", "缓存"),
                        feedback(3, "Q3-S3", "索引"),
                        feedback(2, "Q1-S1", "排错"),
                    ],
                }
            ),
        ]
        for turn in HISTORY:
            self.answer(turn["answer"])
        self.click("结束面试")
        self.click("生成本场面试复盘")
        self.click("生成简版复盘（本地免费）")
        self.click("重试复盘")
        self.app.run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.post.call_count, 7)
        self.assertTrue(any(e.label == "重点题目复盘" for e in self.app.expander))
        self.assertTrue(any("SQL 参数绑定" in t.value for t in self.app.text))
        self.assertTrue(any("1 · " + INDEX in t.value for t in self.app.text))
        self.assertIn(CACHE, self.app.code[0].value)
        self.assertEqual(self.app.code[0].value.count("## 第 5 题\n"), 1)
        self.click("返回首页")
        self.click("知识库")
        for topic in (INDEX, CACHE):
            self.assertEqual(sum(t.value == topic for t in self.app.text), 1)
        self.post.assert_called()
        self.assertEqual(self.post.call_count, 7)

    def test_corrected_card_can_be_saved_again_from_guide(self):
        from tests.test_backend_report import INDEX, ROLE

        self.click("新手引导")
        self.click("暂时都不确定，直接看看面试流程")
        self.app.checkbox(key="local_plan").check().run()
        self.click("按照推荐方案开始训练")
        self.answer("我负责课程项目里的查询，不知道怎么判断是否需要索引。")
        self.click("结束面试")
        self.assertIn(INDEX, self.app.code[0].value)
        self.app.selectbox[0].select("表达困难").run()
        self.click("返回首页")
        self.click("新手引导")
        self.click("我还不清楚")
        self.click("我还不清楚")
        self.app.text_area[0].input(ROLE)
        self.click("下一步")
        for _ in range(4):
            self.click("我还不清楚")
        index = next(
            i
            for i, (card, _) in enumerate(self.state["prep_cards"])
            if card[0] == INDEX
        )
        save = self.app.button(key=f"save_prep_{index}")
        self.assertFalse(save.disabled)
        save.click().run()
        self.click("返回首页")
        self.click("知识库")
        self.assertEqual(sum(t.value == INDEX for t in self.app.text), 1)
        self.post.assert_not_called()
        self.balance.assert_not_called()

    def test_skip_all_and_revise(self):
        self.click("新手引导")
        self.click("暂时都不确定，直接看看面试流程")
        self.click("修改第2步")
        self.app.radio[0].set_value("社团")
        self.click("下一步")
        for _ in range(5):
            self.click("我还不清楚")
        self.assertIn("协作沟通", self.state["prep_plan"]["areas"])
        self.post.assert_not_called()

    def test_plan_launch_and_clarification(self):
        self.click("新手引导")
        self.app.text_area[1].input(
            "求职意向：算法实习生\n大三 专业：数学\n科研项目：图书分类"
        )
        self.app.text_area[2].input("熟悉分类指标")
        self.click("提取简历信息")
        self.click("我还不清楚")
        self.click("我还不清楚")
        self.app.number_input[0].set_value(1)
        self.click("下一步")
        self.click("生成准备指南")
        self.post.assert_not_called()
        self.click("按照推荐方案开始训练")
        current = self.state["interview"]
        self.assertEqual(current.position, "算法实习生")
        self.assertEqual(current.remaining, 600)
        self.assertTrue(current.coach)
        self.assertIn("分类指标", current.focus)
        self.answer(ANSWERS[0])
        self.answer("不知道")
        self.app.run()
        self.assertTrue(current.awaiting_reason)
        self.assertEqual(self.post.call_count, 1)
        self.click("理解但说不清")
        self.app.run()
        self.assertEqual(self.post.call_count, 2)
        data = json.loads(self.post.call_args.kwargs["json"]["messages"][1]["content"])
        self.assertIn("举一个", data["training"]["策略"])
        self.assertEqual(current.reasons, {2: "理解但说不清"})
        self.post.side_effect = [reply(REPORT)]
        self.click("结束面试")
        self.click("生成本场面试复盘")
        self.assertTrue(current.report["priorities"])
        self.assertFalse(self.state["review_cards"][0]["topic"])

    def test_report_to_retest(self):
        self.start()
        for answer in ANSWERS:
            self.answer(answer)
        self.click("结束面试")
        self.click("生成本场面试复盘")
        self.app.toggle[0].set_value(True).run()
        self.app.radio[0].set_value("重新回答原题").run()
        draft = "固定其他条件，对比两组重复率。"
        check = reply(
            {"improved": True, "quote": draft, "feedback": "补充了对照条件。"}
        )
        self.post.side_effect = [check, reply({"question": QUESTIONS[0]}), check]
        self.app.text_area[0].input(draft)
        self.click("检查我的回答")
        data = json.loads(self.post.call_args.kwargs["json"]["messages"][1]["content"])
        self.assertEqual(data["baseline"], ANSWERS[-1])
        self.assertEqual(data["exercise"], QUESTIONS[1])
        self.click("针对性模拟面试 · 10 分钟")
        self.answer(ANSWERS[0])
        self.assertEqual(
            self.state["interview"].question, REPORT["turns"][-1]["exercise"]
        )
        self.answer(draft)
        self.click("结束面试")
        self.click("检查本次专项回答")
        self.app.run()
        self.assertTrue(self.state["interview"].checked)
        self.assertEqual(self.post.call_count, 7)
        self.click("返回上场复盘")
        self.assertTrue(self.state["interview"].report)

    def test_preparation_and_library(self):
        self.click("新手引导")
        self.click("我还不清楚")
        self.click("我还不清楚")
        self.app.text_area[0].input("算法实习生")
        self.click("下一步")
        self.click("我还不清楚")
        self.app.text_area[0].input("NLL 模型")
        self.click("下一步")
        self.click("我还不清楚")
        self.click("生成准备指南")
        self.click("立即练习")
        turn = self.media.call_args.kwargs["data"]["turn"]
        self.media.return_value = {
            "submit": {"turn": turn, "text": "我参与了一个虚构的项目"}
        }
        self.app.run()
        self.assertEqual(self.app.text_area[-1].value, "我参与了一个虚构的项目")
        self.assertTrue(self.app.info)
        self.click("加入知识库")
        self.click("返回首页")
        self.click("知识库")
        self.assertTrue(any(t.value == "一分钟自我介绍" for t in self.app.text))
        self.click("返回首页")
        self.click("新手引导")
        self.click("带着目标岗位去模拟面试")
        self.assertEqual(self.app.text_input[0].value, "算法实习生")
        self.assertEqual(self.app.radio[1].value, "教练模式")
        self.post.assert_not_called()

    def test_home_probe_once_and_dictate_resume(self):
        self.app.text_input[0].input(POSITION).run()
        self.assertEqual(
            sum(
                c.kwargs["data"].get("probe", False) for c in self.media.call_args_list
            ),
            1,
        )
        turn = self.media.call_args.kwargs["data"]["turn"]
        self.media.return_value = {
            "submit": {"turn": turn, "target": 1, "text": RESUME}
        }
        self.app.run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.app.text_area[0].value, RESUME)
        self.assertEqual(self.app.text_input[0].value, POSITION)
        self.balance.assert_not_called()
        self.post.assert_not_called()

    def test_monitor_opt_out(self):
        self.app.checkbox[0].uncheck()
        self.start()
        self.assertFalse(self.media.call_args.kwargs["data"]["monitor"])
        self.assertIsNone(self.state["supervisor"])

    def test_dictate_text_interview(self):
        self.app.radio[0].set_value("文字面试")
        self.start()
        turn = self.media.call_args.kwargs["data"]["turn"]
        self.media.return_value = {"submit": {"turn": turn, "text": ANSWERS[0]}}
        self.app.run()
        self.app.run()
        self.assertEqual(len(self.state["interview"].history), 1)
        self.assertEqual(self.post.call_count, 1)

    def test_default_monitor_and_coach(self):
        self.assertTrue(self.app.checkbox[0].value)
        self.app.radio[1].set_value("教练模式")
        self.start()
        data = self.media.call_args.kwargs["data"]
        self.assertTrue(data["monitor"] and data["coach"])
        self.media.return_value = {
            "observe": {"turn": "0_0", "seq": 1, "text": "虚构" * 21}
        }
        self.app.run()
        self.post.assert_not_called()
        self.assertFalse(self.state["interview"].history)

    def test_spoken_answers_share_turns_with_keyboard(self):
        self.start()
        self.media.return_value = {"submit": {"turn": "1_0", "text": ANSWERS[0]}}
        self.app.run()
        self.assertFalse(self.app.exception)
        self.app.run()  # 上一道题的迟到事件
        self.assertEqual(self.post.call_count, 1)
        self.assertEqual(self.state["interview"].history[0]["answer"], ANSWERS[0])
        self.media.return_value = {}
        self.answer(ANSWERS[1])
        self.media.return_value = {"submit": {"turn": "1_2", "text": ANSWERS[2]}}
        self.app.run()
        self.assertFalse(self.app.exception)
        self.assertFalse(self.state["interview"].finished)
        self.assertEqual(self.state["interview"].question, QUESTIONS[2])
        self.click("结束面试")
        self.assertTrue(self.state["interview"].finished)
        self.assertEqual(self.post.call_count, 3)
        self.click("生成本场面试复盘")
        self.app.run()
        self.assertFalse(self.app.chat_input)
        self.assertEqual(self.post.call_count, 4)
        self.media.reset_mock()
        self.app.run()
        self.media.assert_not_called()

    def test_report_retry_and_knowledge_bank(self):
        report = deepcopy(REPORT)
        report["turns"][2].update(
            quote="我不知道召回率",
            topic="召回率",
            knowledge="实际正例中被正确找出的比例。",
            weakness="不了解召回率",
            exercise="检索系统遗漏正例时，召回率如何变化？",
        )
        self.post.side_effect = [
            *(reply({"question": q}) for q in QUESTIONS),
            requests.Timeout("internal"),
            reply(report),
        ]
        self.start()
        for text in ANSWERS[:2] + ["我不知道召回率"]:
            self.answer(text)
        self.app.run()
        self.click("结束面试")
        self.click("生成本场面试复盘")
        self.assertFalse(self.app.chat_input)
        self.assertEqual(self.post.call_count, 4)
        self.assertFalse(self.state["interview"].report)
        self.click("重试复盘")
        self.app.run()
        self.assertEqual(self.post.call_count, 5)
        self.assertEqual(len(self.state["review_cards"]), 1)
        self.assertNotIn("quote", self.state["review_cards"][0])
        self.click("返回首页")
        self.click("知识库")
        self.assertIn("召回率", [t.value for t in self.app.text])
        self.assertIn("实际正例中被正确找出的比例。", [t.value for t in self.app.text])
        self.assertEqual(self.post.call_count, 5)

    def test_only_valid_report_parts_saved(self):
        for bad in (
            {"turn": True},
            {"turn": 2},
            {"turn": 8},
            {"score": 11},
            {"quote": ANSWERS[0]},
            {"exercise": ""},
            {"knowledge": "缺少知识点名称"},
        ):
            report = deepcopy(REPORT)
            report["turns"][2].update(bad)
            self.post.side_effect = [reply(report)]
            import deepseek_api

            history = [{"question": q, "answer": a} for q, a in zip(QUESTIONS, ANSWERS)]
            with self.subTest(bad=bad):
                result = deepseek_api.interview_report(POSITION, history)
                self.assertIn("partial", result)
                self.assertEqual(result["turns"][:2], REPORT["turns"][:2])
                if "exercise" in bad or "knowledge" in bad:
                    self.assertFalse(result["turns"][2][next(iter(bad))])
                else:
                    self.assertEqual(len(result["turns"]), 2)

    def test_text_mode_and_free_recovery(self):
        self.app.radio[0].set_value("文字面试")
        self.start()
        data = self.media.call_args.kwargs["data"]
        self.assertTrue(data["dictate"])
        self.assertFalse(data["autoplay"] or data["monitor"])
        self.assertIn("请先简单介绍一下自己。", [t.value for t in self.app.text])
        self.post.side_effect = [
            reply({"question": QUESTIONS[0]}),
            reply({}),
            reply(REPORT),
        ]
        self.answer(
            "召回率的分母是预测为垃圾的数量，精确率的分母是实际垃圾数量。抓到80条，漏掉20条，误报40条。F1怎么算我不知道。"
        )
        self.click("结束面试")
        self.click("生成本场面试复盘")
        self.assertTrue(self.app.warning)
        self.assertTrue(self.app.get("download_button"))
        self.click("生成简版复盘（本地免费）")
        self.app.run()
        self.assertEqual(self.post.call_count, 2)
        self.assertIn("72.73%", self.app.code[0].value)
        self.assertEqual(len(self.state["review_cards"]), 2)
        self.click("重试复盘")
        self.assertTrue(self.state["interview"].report["brief"])
        self.assertEqual(self.post.call_count, 3)
        self.click("返回首页")
        self.click("知识库")
        self.assertIn("F1 Score", [t.value for t in self.app.text])

    def test_unlimited_turns_and_auto_end(self):
        self.post.side_effect = [
            reply({"question": f"你会怎样验证{topic}？"})
            for topic in "甲乙丙丁戊己庚辛"
        ]
        self.start()
        self.assertIn("30:00", self.app.subheader[0].value)
        for index in range(8):
            self.clock.return_value += 60
            self.answer("我计划做对照。")
        self.assertEqual(len(self.state["interview"].history), 8)
        self.clock.return_value = 1899.1
        self.app.run()
        self.assertIn("00:01", self.app.subheader[0].value)
        self.clock.return_value = 1900
        self.app.run()
        self.assertTrue(self.state["interview"].finished)
        self.assertFalse(self.app.chat_input)
        self.assertEqual(self.post.call_count, 8)
        self.assertFalse(self.app.metric)

    def test_late_submission_is_ignored(self):
        self.start()
        self.clock.return_value = 1900
        self.answer("迟到的虚构回答")
        self.assertTrue(self.state["interview"].finished)
        self.assertFalse(self.state["interview"].history)
        self.post.assert_not_called()

    def test_slow_response_is_discarded(self):
        def delayed(*args, **kwargs):
            self.clock.return_value = 2000
            return reply({"question": QUESTIONS[0]})

        self.post.side_effect = delayed
        self.start()
        self.answer(ANSWERS[0])
        self.assertTrue(self.state["interview"].finished)
        self.assertFalse(self.state["interview"].question)
        self.assertFalse(self.app.chat_input)
        self.assertEqual(len(self.state["interview"].history), 1)

    def test_empty_form(self):
        self.start(" ", " ")
        self.assertTrue(self.state["interview"].question)
        self.post.assert_not_called()

    def test_invalid_form(self):
        self.start("。。。")
        self.assertTrue(self.app.error)
        self.start(resume="。。。")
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
            requests.Timeout("private"),
            reply({"question": QUESTIONS[1]}),
        ]
        self.start()
        self.answer(ANSWERS[0])
        self.app.run()
        self.assertEqual(self.post.call_count, 1)
        self.assertNotIn("private", self.app.error[0].value)
        self.assertFalse(self.app.chat_input)
        self.click("重试提问")
        self.assertEqual(self.post.call_count, 2)
        self.assertEqual(len(self.state["interview"].history), 1)
        self.assertEqual(len(self.app.chat_input), 1)
        self.click("结束面试")
        self.click("放弃复盘并返回首页")
        self.assertTrue(self.state["interview"].history)
        self.click("确认放弃并返回首页")
        self.assertIsNone(self.state["interview"])

    def test_midway_balance_failure(self):
        self.post.side_effect = [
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
