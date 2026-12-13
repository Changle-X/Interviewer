"""限时简历面试。服务器用单调时钟判定截止时间，重绘不重新计时。"""

from dataclasses import dataclass, field
from math import ceil
from time import monotonic

import deepseek_api as api
import demo_limits
from interviewer import require_answer

DURATION = 30 * 60
MAX_POSITION = 80


@dataclass
class Interview:
    position: str
    resume: str
    history: list[dict[str, str]] = field(default_factory=list)
    question: str = ""
    deadline: float | None = None
    finished: bool = False
    report: dict | None = None

    @property
    def remaining(self) -> int:
        if self.finished or self.deadline is None:
            return 0
        return max(0, ceil(self.deadline - monotonic()))

    def finish(self):
        self.finished = True
        self.question = ""
        self.resume = ""

    def expire(self):
        if not self.finished and self.deadline is not None and self.remaining == 0:
            self.finish()
            return True
        return False

    def answer(self, text: str) -> None:
        self.expire()
        if self.finished or not self.question:
            raise ValueError("当前没有待回答的问题。")
        require_answer(text)
        self.history.append({"question": self.question, "answer": text})
        self.question = ""


def generate_next(interview: Interview, *, retry: bool = False) -> None:
    """仅在开场和重试时查询余额。开场固定，不消耗模型生成额度。"""
    interview.expire()
    if interview.finished or interview.question:
        return
    if interview.deadline is None or retry:
        notice = demo_limits.check_capacity(1)
        if notice:
            raise api.QuotaError(notice)
        api.check_balance()
    if interview.deadline is None:
        interview.question = api.OPENING
        interview.deadline = monotonic() + DURATION
        return
    if interview.expire():
        return
    notice = demo_limits.reserve()
    if notice:
        raise api.QuotaError(notice)
    if interview.expire():
        return
    question = api.interview_question(
        interview.resume, interview.position, list(interview.history)
    )
    # 在途请求无法撤回。到期的回复不再显示或朗读。
    if not interview.expire():
        interview.question = question


def check_exercise(card: dict, answer: str) -> dict:
    require_answer(answer)
    if not api.configured_key():
        raise api.ServiceError("当前未配置联网服务，可先对照模板自查。")
    notice = demo_limits.reserve()
    if notice:
        raise api.QuotaError(notice)
    return api.assess_exercise(card, answer)


def report_markdown(interview: Interview) -> str:
    """动态内容统一缩进为代码块，避免下载后被解释为 HTML 或外链。"""
    report = interview.report
    lines = ["# 模拟面试复盘"]

    def block(label, value):
        if value:
            lines.extend(["", "### " + label, ""])
            lines.extend("    " + line for line in value.splitlines())

    block("岗位", interview.position)
    block("总体反馈", report["overall"])
    for row in report["turns"]:
        lines.extend(["", f"## 第 {row['turn']} 题"])
        block("面试原题", interview.history[row["turn"] - 1]["question"])
        for key, label in (
            ("quote", "回答摘录"),
            ("analysis", "分析"),
            ("weakness", "薄弱点"),
            ("exercise", "专项练习"),
            ("template", "回答模板"),
            ("topic", "知识点"),
            ("knowledge", "知识说明"),
        ):
            block(label, row[key])
    return "\n".join(lines) + "\n"


def build_report(interview: Interview, state) -> None:
    if not interview.finished or not interview.history or interview.report is not None:
        return
    notice = demo_limits.reserve()
    if notice:
        raise api.QuotaError(notice)
    report = api.interview_report(interview.position, interview.history)
    cards = state.setdefault("review_cards", [])
    for row in report["turns"]:
        if row["weakness"]:
            cards.append(
                {
                    "question": interview.history[row["turn"] - 1]["question"],
                    **{
                        key: row[key]
                        for key in (
                            "weakness",
                            "exercise",
                            "template",
                            "topic",
                            "knowledge",
                        )
                    },
                }
            )
    interview.report = report
