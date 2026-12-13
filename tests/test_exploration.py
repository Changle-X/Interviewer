import unittest
from unittest.mock import patch

import deepseek_api as api
from exploration import (
    CAUSES,
    GENERAL,
    NO_RESUME,
    TYPES,
    make_map,
    tasks,
    status,
    stages,
)
from interview_session import Interview, generate_next, build_report
from training import UNKNOWN


def local(project=""):
    c = Interview(
        GENERAL,
        project or NO_RESUME,
        areas=make_map(GENERAL, project=project),
        local=True,
        guided=True,
    )
    generate_next(c)
    return c


class ExplorationTests(unittest.TestCase):
    def test_sources_and_scene(self):
        areas = make_map(
            "算法实习", "大二", "扫雷行为建模", "需要 Python", "实习", "表达"
        )
        self.assertIn("岗位要求", areas["编程基础"])
        self.assertIn("个人经历", areas["概率统计"])
        self.assertIn("个人担心", areas["表达能力"])
        self.assertIn("编程考察", [s[0] for s in stages("实习", areas)])
        self.assertNotIn("项目理解", make_map(GENERAL, jd="有项目经验优先"))
        self.assertNotIn("编程基础", make_map(GENERAL, scene="社团"))

    def test_nll_evidence_boundary_and_correction(self):
        c = local("扫雷行为建模，使用 NLL")
        self.assertEqual(c.question, api.OPENING)
        for answer in [
            "我学数学。",
            "我用它比较模型好坏，越小越好。",
            "还在探索模型设计。",
            "这个我不太清楚。",
            "0.8 的那个。",
            "应该是把它们加起来？",
        ]:
            c.answer(answer)
            if c.awaiting_reason:
                c.confirm(UNKNOWN)
            generate_next(c)
        nll = [p for p in c.probes if p["area"] == "概率统计"]
        self.assertEqual(
            [p["point"] for p in nll],
            ["NLL 用途", "对数变换", "单次预测概率", "联合似然"],
        )
        self.assertEqual([p["shown"] for p in nll], [True, False, True, False])
        self.assertEqual(status(nll[1]), "待确认")
        self.assertEqual(status(nll[-1]), "概念误解 · 待确认")
        self.assertNotEqual(c.active_probe["area"], "概率统计")
        self.assertIn("相乘", tasks(c)[0]["lesson"])
        c.correct(6, "问题理解偏差", {})
        self.assertEqual(tasks(c)[0]["action"], "复述题意")
        self.assertEqual(c.history[-1]["answer"], "应该是把它们加起来？")

    def test_different_models_is_not_a_negation(self):
        c = local("NLL")
        c.answer("我学数学。")
        generate_next(c)
        c.answer("我用它来比较不同模型的好坏，数值越小越好。")
        self.assertTrue(c.probes[0]["shown"])

    def test_negative_answer_does_not_establish_mastery(self):
        c = local("NLL")
        c.answer("我学数学。")
        generate_next(c)
        c.answer("我觉得比较模型不是越小越好。")
        self.assertEqual(status(c.probes[0]), "待确认")

    def test_joint_likelihood_negation_is_not_an_error(self):
        c = local("NLL")
        for answer in [
            "我学数学。",
            "比较模型越小越好。",
            "我先固定实验条件。",
            "我不清楚",
            "0.8",
            "概率相乘，不可以直接相加。",
        ]:
            c.answer(answer)
            if c.awaiting_reason:
                c.confirm(UNKNOWN)
            generate_next(c)
        self.assertEqual(c.probes[-1]["point"], "联合似然")
        self.assertNotEqual(c.probes[-1]["reason"], "概念误解")

    def test_all_unknown_bounded_and_no_requests(self):
        with patch("requests.get") as get, patch("requests.post") as post:
            c = local()
            for _ in range(20):
                if c.finished:
                    break
                c.answer("不知道")
                self.assertTrue(c.awaiting_reason)
                generate_next(c)
                self.assertFalse(c.question)
                c.confirm(UNKNOWN)
                generate_next(c)
            self.assertTrue(c.finished)
            self.assertTrue(all(status(p) == "待确认" for p in c.probes))
            self.assertLessEqual(len(c.probes), 2 * len(c.areas))
            self.assertEqual(len(set(t["question"] for t in c.history)), len(c.history))
            state = {}
            build_report(c, state)
            self.assertTrue(all(not card["topic"] for card in state["review_cards"]))
            self.assertTrue(
                all(t["lesson"] and t["test"] and t["minutes"] for t in tasks(c))
            )
            post.assert_not_called()
            get.assert_not_called()

    def test_six_distinct_learning_actions(self):
        c = local()
        c.answer("我希望了解面试流程")
        generate_next(c)
        c.answer("不知道")
        c.confirm(UNKNOWN)
        actions = set()
        for reason in TYPES:
            c.correct(2, reason, {})
            actions.add(tasks(c)[0]["action"])
            self.assertEqual(CAUSES[c.reasons[2]], reason)
        self.assertEqual(len(actions), 6)

    def test_observation_needs_latest_quote(self):
        history = [
            dict(question=api.OPENING, answer="我学习数学。"),
            dict(question="应该如何计算？", answer="我把这两个数加起来。"),
        ]
        for quote, valid in [
            ("我学习数学。", False),
            ("捏造的内容", False),
            ("我把这两个数加起来。", True),
        ]:
            result = {}
            with patch(
                "deepseek_api._request",
                return_value={
                    "question": "如果换成另一组数据，你会怎么计算？",
                    "observation": {"type": "概念误解", "quote": quote},
                },
            ):
                api.interview_question(
                    NO_RESUME,
                    GENERAL,
                    history,
                    training={"下一题": {}},
                    observation=result,
                )
            self.assertEqual(bool(result), valid)
