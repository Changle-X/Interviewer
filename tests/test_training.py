"""V2 的离线策略与证据约束。"""

import unittest
from unittest.mock import patch
from training import DIMENSIONS, ROUTES, UNKNOWN, diagnose, strategy
from planning import extract, recommend
from interview_session import Interview, generate_next, build_report, report_markdown


class TrainingTests(unittest.TestCase):
    def test_resume_and_route(self):
        profile = extract(
            "意向岗位：后端开发\n大三 专业：计算机科学\n科研项目：图书检索"
        )
        self.assertEqual(profile, ("后端开发", "大三 计算机科学", "科研项目：图书检索"))
        rec = recommend((*profile, True, 1), "熟悉缓存", ["工程排错与验证"])
        self.assertEqual(
            (rec["minutes"], rec["style"], rec["level"]), (10, "教练模式", "基础")
        )
        self.assertIn("科研", rec["flow"])
        self.assertIn("缓存", rec["focus"])
        self.assertEqual(recommend((*profile, False, 8), "", [])["minutes"], 30)

    def test_cause_is_confirmed_and_evidence_not_assumed(self):
        for reason, route in ROUTES.items():
            with self.subTest(reason=reason):
                c = Interview(
                    "开发", "虚构", question="梯度消失是什么意思？", level="进阶"
                )
                c.answer("我不知道。")
                with patch("demo_limits.reserve") as reserve:
                    generate_next(c)
                    reserve.assert_not_called()
                self.assertTrue(c.confirm(reason))
                self.assertFalse(c.confirm(reason))
                self.assertEqual(strategy(c)["策略"], route.instruction)
                c.finish()
                state = {}
                build_report(c, state, brief=True)
                self.assertFalse(state["review_cards"][0]["topic"])
                self.assertEqual(state["review_cards"][0]["exercise"], route.practice)
                self.assertEqual(set(c.report["evidence"]), set(DIMENSIONS))
                self.assertIn("尚未充分考察", report_markdown(c))
                self.assertEqual(
                    bool(c.report["evidence"][route.dimension]), reason != UNKNOWN
                )

    def test_finish_before_confirmation_does_not_create_knowledge(self):
        c = Interview("算法", "虚构", question="什么是梯度消失？")
        c.answer("不知道")
        c.finish()
        self.assertFalse(c.confirm("从未学过"))
        self.assertEqual(c.reasons, {1: UNKNOWN})
        state = {}
        build_report(c, state, brief=True)
        self.assertFalse(state["review_cards"][0]["topic"])
        self.assertFalse(any(c.report["evidence"].values()))

    def test_denied_and_planned_actions_are_not_strengths(self):
        c = Interview(
            "算法",
            "虚构",
            history=[
                {
                    "question": "项目分工？",
                    "answer": "如果我负责数据，队友可以训练模型。",
                }
            ],
        )
        c.finish()
        build_report(c, {}, brief=True)
        self.assertFalse(c.report["strengths"])

    def test_priority_frequency_and_relevance(self):
        history = [
            {"question": "怎么验证？", "answer": f"虚构回答{i}"} for i in range(5)
        ]
        c = Interview("数据分析 SQL", "", history=history, days=1)
        report = {
            "turns": [
                dict(
                    turn=i + 1,
                    quote=history[i]["answer"],
                    analysis="待补充",
                    weakness=issue,
                    topic="",
                    card_index=i,
                )
                for i, issue in enumerate(
                    ["表达不清", "表达不清", "SQL 概念错误", "个人分工", "项目过程"]
                )
            ]
        }
        diagnose(c, report)
        top = report["priorities"]
        self.assertEqual(len(top), 3)
        self.assertEqual(top[0]["row"]["weakness"], "SQL 概念错误")
        self.assertEqual(top[1]["turns"], {1, 2})
        self.assertEqual(len(report["evidence"]["表达能力"]), 2)

    def test_difficulty_and_signal(self):
        c = Interview(
            "开发",
            "虚构",
            history=[
                dict(question="为什么？", answer="因为易于排查，所以选择原方案。"),
                dict(question="怎么验证？", answer="固定条件，对比前后结果。"),
            ],
        )
        self.assertEqual(strategy(c)["难度"], "进阶")
        c.signals[2] = "simplify"
        self.assertEqual(strategy(c)["难度"], "基础")
        c.finish()
        build_report(c, {}, brief=True)
        self.assertFalse(c.report["evidence"]["应变能力"])
        self.assertIn(
            c.report["strengths"]["逻辑思维"]["quote"], c.history[0]["answer"]
        )
