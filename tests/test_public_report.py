"""公网报告中的虚构场景，所有模型请求使用替身。"""

import unittest
from time import monotonic
from unittest.mock import patch

import deepseek_api as api
from interview_session import Interview, build_report, generate_next, transcript
from review_support import metric_rows, supported_topic
from tests.test_deepseek import reply

FIRST = "我大三，在垃圾短信分类项目中负责划分数据和评估，队友训练模型。我们把垃圾短信当正类，100条真实垃圾短信里抓到80条，还误报了20条正常短信。我理解召回率就是预测为垃圾的短信里有多少是真的。"
SECOND = "我认为召回率的分母是预测为垃圾的数量，精确率的分母是实际垃圾数量。比如抓到80条，漏掉20条，误报40条，我算召回率约66.7%，精确率80%。F1怎么算我不知道。"
HISTORY = [
    dict(question=api.OPENING, answer=FIRST),
    dict(question="你怎么理解召回率和精确率在这份数据上的区别？", answer=SECOND),
]


def session():
    return Interview(
        "机器学习实习生", "虚构简历", list(HISTORY), deadline=monotonic() + 1800
    )


class PublicReportTests(unittest.TestCase):
    def test_brief_and_repeated_sessions(self):
        state = {}
        for _ in range(2):
            current = session()
            current.finish()
            with patch("demo_limits.reserve") as reserve:
                build_report(current, state, brief=True)
                reserve.assert_not_called()
            rows = current.report["turns"]
            for row in rows:
                self.assertIn(row["quote"], HISTORY[row["turn"] - 1]["answer"])
            for phrase in ("66.67%", "80.00%", "72.73%", "还需 TN", "区分了个人与队友"):
                self.assertIn(phrase, str(rows))
            self.assertIn(SECOND, transcript(current))
            self.assertNotIn("虚构简历", transcript(current))
        cards = state["review_cards"]
        self.assertEqual(len(cards), 2)
        self.assertTrue(all(c["question"] == HISTORY[-1]["question"] for c in cards))
        self.assertIn("90条", cards[0]["exercise"])
        self.assertIn("F1 Score", cards[1]["topic"])

    def test_no_inference_from_absence(self):
        turn = dict(question=api.OPENING, answer="我没有做过深度学习项目，也没有上线。")
        for topic in ("模型部署", "深度学习", "逻辑回归"):
            self.assertFalse(supported_topic(topic, turn))
        self.assertFalse(metric_rows([turn]))
        self.assertFalse(metric_rows([dict(answer="精确率和召回率是 F1 的两个输入。")]))

    @patch("demo_limits.reserve", return_value="")
    @patch.object(api, "_request", side_effect=[{}, {"question": ""}])
    def test_bounded_retry_and_backup(self, request, reserve):
        current = session()
        generate_next(current)
        generate_next(current)
        self.assertEqual((request.call_count, reserve.call_count), (2, 2))
        self.assertEqual(current.history, HISTORY)
        self.assertTrue(current.fallback)
        self.assertIn("80条", current.question)
        self.assertIn("40条", current.question)

    @patch("demo_limits.reserve", side_effect=["", "额度用完"])
    @patch.object(api, "_request", return_value={})
    def test_no_retry_beyond_quota(self, request, reserve):
        with self.assertRaises(api.QuotaError):
            generate_next(session())
        request.assert_called_once()

    @patch.object(api, "configured_key", return_value="dummy")
    @patch.object(api.requests, "post")
    def test_repair_or_retry_format(self, post, key):
        post.side_effect = [
            reply("截断"),
            reply('```json\n{"question":"刚才误报的40条属于哪一类？"}\n```'),
        ]
        current = session()
        generate_next(current)
        self.assertEqual(post.call_count, 2)
        self.assertEqual(current.question, "刚才误报的40条属于哪一类？")
        self.assertFalse(current.fallback)

    @patch.object(api, "_request")
    def test_isolate_invalid_fields_and_allow_practice_numbers(self, request):
        row = dict(
            turn=2,
            quote="F1怎么算我不知道",
            analysis="指标分母混淆。",
            weakness="需要辨别分母",
            exercise="假设 TP 为90，FP 为10，FN 为30，如何计算精确率？",
            template="先找出【预测正类】。",
            topic="F1",
            knowledge="F1 = 2TP/(2TP+FP+FN)",
        )
        request.return_value = dict(
            overall="你独立训练了模型。", turns=[dict(row, turn=1), row]
        )
        report = api.interview_report("实习生", HISTORY)
        self.assertIn("partial", report)
        self.assertEqual(report["turns"], [row])
        self.assertNotIn("独立训练", str(report))
        row["exercise"] = "你的项目准确率达到98%，如何复现？"
        report = api.interview_report("实习生", HISTORY)
        self.assertFalse(report["turns"][0]["exercise"])
        self.assertEqual(report["turns"][0]["knowledge"], row["knowledge"])
