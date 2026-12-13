"""限时简历面试。服务器用单调时钟判定截止时间，重绘不重新计时。"""

from dataclasses import dataclass, field
from math import ceil
from time import monotonic

import deepseek_api as api
import demo_limits
from interviewer import require_answer
from review_support import backup_question, brief_report, metric_rows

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
    text_mode: bool = False
    fallback: bool = False
    failures: list[str] = field(default_factory=list)
    coach: bool = False
    monitor: bool = False

    @property
    def can_review(self) -> bool:
        return (
            self.finished
            and bool(self.history)
            and (
                not self.report
                or bool(self.report.get("partial"))
                or bool(self.report.get("brief"))
            )
        )

    def use_backup(self):
        if (
            not self.expire()
            and not self.finished
            and self.history
            and not self.question
        ):
            self.question = backup_question(self.history)
            self.fallback = bool(self.question)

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
        self.fallback = False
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
    for attempt in range(2):
        if interview.expire():
            return
        notice = demo_limits.reserve()
        if notice:
            raise api.QuotaError(notice)
        if interview.expire():
            return
        try:
            question = api.interview_question(
                interview.resume,
                interview.position,
                list(interview.history),
                coach=interview.coach,
            )
        except (api.FormatError, api.QuestionFormatError):
            interview.failures.append("追问格式")
            if not attempt:
                continue
        except ValueError:
            interview.failures.append("追问内容")
        except api.ServiceError:
            interview.failures.append("追问服务")
            raise
        else:
            if not interview.expire():
                interview.question = question
            return
        interview.use_backup()
        if not interview.question and not interview.finished:
            raise api.ServiceError("未获得可靠的新问题，已保留作答，可稍后重试。")
        return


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


def transcript(interview):
    lines = [f"意向岗位 · {interview.position}"]
    for n, turn in enumerate(interview.history, 1):
        lines.extend(["", f"第 {n} 题", turn["question"], "回答", turn["answer"]])
    return "\n".join(lines)


def build_report(interview: Interview, state, *, brief=False) -> None:
    if not interview.can_review:
        return
    if brief:
        report = brief_report(interview.history)
    else:
        notice = demo_limits.reserve()
        if notice:
            raise api.QuotaError(notice)
        report = api.interview_report(interview.position, interview.history)
        report["turns"].extend(metric_rows(interview.history))
    if interview.report:
        # 重试时不丢掉已核对的题目。
        covered = {(r["turn"], r["topic"]) for r in report["turns"]}
        report["turns"].extend(
            r
            for r in interview.report["turns"]
            if (r["turn"], r["topic"]) not in covered
        )
    cards = state.setdefault("review_cards", [])
    for row in report["turns"]:
        if not (row["exercise"] or row["topic"]):
            continue
        question = interview.history[row["turn"] - 1]["question"]
        card = {
            "question": question,
            **{
                k: row[k]
                for k in ("weakness", "exercise", "template", "topic", "knowledge")
            },
        }
        if not any(all(old[k] == v for k, v in card.items()) for old in cards):
            cards.append(card)
    interview.report = report
