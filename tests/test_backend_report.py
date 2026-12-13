"""虚构后端实习场景。覆盖公网报告中的重试、证据和优先级问题。"""

import unittest
from unittest.mock import patch

import deepseek_api as api
from diagnostics import CACHE, INDEX, disclosed, findings, observations
from exploration import make_map, map_evidence, tasks
from interview_session import Interview, build_report, generate_next, report_markdown
from preparation import plan

ROLE = "后端开发实习生（Python、SQL）"
PROJECT = "校园物品查询练习，我负责查询接口，队友负责前端。"
WORRY = "最怕说不清自己写的查询接口，也不懂数据库索引。希望先练怎么介绍自己的贡献。"
HISTORY = [
    dict(
        question=api.OPENING,
        answer="我负责查询接口，队友负责登录。只在本地核对过，没测性能。",
    ),
    dict(
        question="怎样排查页面打不开？",
        answer="我会先收集请求时间、状态码和响应，再核对日志。没遇到过线上故障。",
    ),
    dict(
        question="两个条件怎样组合？",
        answer="WHERE location = ? AND lost_date = ?，参数单独绑定，两个条件同时匹配。只传地点就只加地点条件。我还没建索引，不知道怎么判断是否需要索引。",
    ),
    dict(question="怎么复现？", answer="固定一份数据，只改变日期格式再对比。"),
    dict(
        question="如何控制变量？",
        answer="我会用同一个数据库快照，把同一天写成两种格式。怎么排除缓存影响我还不知道。",
    ),
]


def sample():
    return Interview(
        ROLE,
        "",
        history=HISTORY,
        areas=make_map(ROLE, project=PROJECT, worry=WORRY),
        finished=True,
        focus=WORRY,
    )


def feedback(n, ref, topic):
    return dict(
        turn=n,
        quote_id=ref,
        analysis="已说明条件，但还需补充判断依据。",
        weakness=topic + "需要练习",
        exercise="如何设计对照？",
        template="先说明【条件】。",
        topic=topic,
        knowledge="对照查询计划和耗时。",
    )


class BackendTests(unittest.TestCase):
    def test_preferences_and_followup(self):
        cards = plan(ROLE, "大三，计算机专业。", PROJECT, True, 7, worry=WORRY)
        self.assertEqual([r[0][0] for r in cards[:2]], ["个人贡献与证据", INDEX])
        self.assertNotIn("指标口径", str(cards))
        self.assertIn("指标口径", str(plan("数据分析 SQL", "", "", True, 7)))
        c = sample()
        self.assertEqual(list(c.areas)[:2], ["项目理解", "数据库查询"])
        self.assertNotIn("数据分析", c.areas)
        c.history = []
        c.finished = False
        c.local = True
        generate_next(c)
        c.answer(HISTORY[0]["answer"])
        generate_next(c)
        self.assertEqual(c.active_probe["area"], "项目理解")
        c.answer(HISTORY[2]["answer"])
        generate_next(c)
        self.assertEqual(c.active_probe["point"], INDEX)
        c.answer(HISTORY[4]["answer"])
        generate_next(c)
        self.assertEqual(c.active_probe["point"], CACHE)

    def test_local_map_and_tasks(self):
        c = sample()
        self.assertEqual([t["title"] for t in tasks(c)], [INDEX, CACHE])
        state = {}
        build_report(c, state, brief=True)
        self.assertEqual([r["turn"] for r in c.report["turns"]], [1, 3, 5])
        self.assertEqual([t["turn"] for t in tasks(c)], [3, 5])
        points = {(n, name) for n, name, _ in map_evidence(c)}
        self.assertTrue(
            {
                (3, "SQL 条件组合"),
                (3, "SQL 参数绑定"),
                (3, INDEX),
                (4, "控制变量"),
                (5, CACHE),
            }
            <= points
        )
        self.assertIn("AND", c.report["strengths"]["专业知识"]["analysis"])
        self.assertIn("缓存键", tasks(c)[1]["lesson"])
        c.correct(5, "表达困难", state)
        self.assertNotIn(CACHE, str(map_evidence(c)))
        self.assertNotIn(CACHE, str(tasks(c)))
        self.assertTrue(
            all(
                x["topic"] != CACHE
                for x in state["review_cards"]
                if not x.get("superseded")
            )
        )

    def test_method_gap_is_local_to_the_answer(self):
        c = sample()
        c.history = [
            dict(
                question="如何估算响应时间？",
                answer="我可以记录请求次数，但我不确定怎么计算延迟的分位数。",
            )
        ]
        build_report(c, {}, brief=True)
        self.assertIn("分位数", tasks(c)[0]["evidence"])
        self.assertFalse(c.report["turns"][0]["topic"])

    def test_two_gaps_one_answer(self):
        c = sample()
        c.history = [
            dict(
                question="如何对照？",
                answer="不知道怎么判断索引是否有用。我也不清楚如何排除缓存。",
            )
        ]
        state = {}
        build_report(c, state, brief=True)
        self.assertEqual(len(c.report["turns"]), 1)
        self.assertEqual(len(state["review_cards"]), 2)
        self.assertEqual(len(tasks(c)), 2)
        self.assertNotEqual(tasks(c)[0]["id"], tasks(c)[1]["id"])
        self.assertEqual(report_markdown(c).count("## 第 1 题\n"), 1)

    @patch("demo_limits.reserve", return_value="")
    @patch.object(api, "_request")
    def test_retry_keeps_both_gaps_when_model_selects_second(self, request, reserve):
        c = sample()
        c.history = [
            dict(
                question="怎样检查查询？",
                answer="我不知道如何选择索引。也不知道怎么排除缓存影响。",
            )
        ]
        state = {}
        build_report(c, state, brief=True)
        request.return_value = dict(
            overall="核对缓存。", turns=[feedback(1, "Q1-S2", "缓存")]
        )
        build_report(c, state)
        self.assertEqual(len(c.report["turns"]), 1)
        self.assertEqual({x["topic"] for x in findings(c.report)}, {INDEX, CACHE})
        self.assertEqual({t["title"] for t in tasks(c)}, {INDEX, CACHE})
        self.assertEqual(
            {x["topic"] for x in state["review_cards"] if not x.get("superseded")},
            {INDEX, CACHE},
        )
        self.assertIn(INDEX, report_markdown(c))
        reserve.assert_called_once()

    def test_correction_preserves_previous_interview_card(self):
        state = {}
        first, second = sample(), sample()
        build_report(first, state, brief=True)
        build_report(second, state, brief=True)
        second.correct(5, "表达困难", state)
        visible = [x["topic"] for x in state["review_cards"] if not x.get("superseded")]
        self.assertEqual(visible.count(CACHE), 1)
        self.assertNotIn(CACHE, str(tasks(second)))
        self.assertIn(CACHE, str(tasks(first)))
        first.correct(5, "表达困难", state)
        self.assertFalse(
            any(
                x["topic"] == CACHE and not x.get("superseded")
                for x in state["review_cards"]
            )
        )

    def test_distinguish_personal_gap_from_teammate_and_question(self):
        for text, topic in [
            ("队友负责登录，但我不知道怎么判断是否需要索引。", INDEX),
            ("我以前只写查询，现在我还不清楚如何排除缓存。", CACHE),
            ("我不知道缓存会不会干扰这次对比。", CACHE),
            ("如果数据量变大，我不知道如何选择索引。", INDEX),
        ]:
            with self.subTest(text=text):
                gaps = disclosed([dict(answer=text)])
                self.assertEqual([g["topic"] for g in gaps], [topic])
                self.assertIn(gaps[0]["quote"], text)
        for text in (
            "队友编写查询，不知道索引如何选择。",
            "缓存会不会影响结果？",
            "假如我不知道如何排除缓存怎么办？",
        ):
            self.assertFalse(disclosed([dict(answer=text)]))

    def test_negative_or_team_evidence_is_not_a_strength(self):
        for text in (
            "我没有固定数据，也没做到只改一个条件。",
            "队友固定输入，只改变日期格式。",
            "我不清楚 WHERE a AND b 是否要求同时满足。",
        ):
            with self.subTest(text=text):
                self.assertFalse(list(observations([dict(answer=text)])))

    def test_no_false_disclosure(self):
        for text in (
            "缓存不会影响结果。",
            "我没建过索引。",
            "我以前不知道索引怎么选，现在知道了。",
            "队友不知道怎么排除缓存。",
            "我会先检查缓存，但没有实际验证。",
            "不知道。",
        ):
            self.assertFalse(disclosed([dict(answer=text)]), text)

    @patch("demo_limits.reserve", return_value="")
    @patch.object(api, "_request")
    def test_retry_numbered_quotes_and_order(self, request, reserve):
        c = sample()
        state = {}
        cache = dict(
            feedback(5, "Q5-S2", "缓存排查"),
            analysis="未考虑缓存对复现的干扰。",
            knowledge="在请求中加随机参数绕过缓存。",
        )
        invalid = feedback(3, "Q5-S2", "索引")
        index = feedback(3, "Q3-S3", "索引选择")
        request.side_effect = [
            dict(overall="检查索引。", turns=[invalid]),
            dict(overall="未考虑缓存。", turns=[cache, invalid]),
            dict(overall="优先核对索引。", turns=[index]),
        ]
        with self.assertRaises(api.FormatError):
            build_report(c, state)
        build_report(c, state, brief=True)
        build_report(c, state)
        self.assertIn("partial", c.report)
        self.assertNotIn("未考虑缓存", str(c.report))
        self.assertNotIn("随机参数", str(c.report))
        build_report(c, state)
        rows = c.report["turns"]
        self.assertEqual([r["turn"] for r in rows], [1, 3, 5])
        self.assertIn("联网复盘", rows[1]["source"])
        self.assertEqual(rows[1]["quote"], "我还没建索引，不知道怎么判断是否需要索引。")
        self.assertEqual(
            [x["row"]["turn"] for x in c.report["priorities"]],
            [t["turn"] for t in tasks(c)],
        )
        self.assertEqual(report_markdown(c).count("## 第 5 题\n"), 1)
        self.assertEqual(
            len([x for x in state["review_cards"] if not x.get("superseded")]), 2
        )
        self.assertEqual(reserve.call_count, 3)
        self.assertEqual(request.call_count, 3)

    @patch.object(api, "_request")
    def test_source_ids_preserve_sql_and_long_text(self, request):
        answer = (
            "如果有时间，我计划核对团队的结果，" + "同时检查原始记录，" * 7 + "未完成。"
        )
        history = [dict(question=api.OPENING, answer=answer)]
        row = feedback(1, "Q1-S1", "记录")
        request.return_value = dict(overall="建议补充。", turns=[row])
        result = api.interview_report(ROLE, history)
        self.assertEqual(result["turns"][0]["quote"], answer)
        material = request.call_args.args[1]["history"][0]
        self.assertEqual(material["sentences"]["Q1-S1"], answer)
        for bad in (dict(quote_id="Q1-S2"), dict(quote_id=[]), dict(quote="我完成了")):
            request.return_value = dict(overall="建议补充。", turns=[dict(row, **bad)])
            with self.assertRaises(api.FormatError):
                api.interview_report(ROLE, history)
