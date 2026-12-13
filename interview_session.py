"""限时简历面试。服务器用单调时钟判定截止时间，重绘不重新计时。"""

from dataclasses import dataclass, field
from math import ceil
from time import monotonic

import deepseek_api as api
import demo_limits
from interviewer import require_answer
from training import (
    apply_reasons,
    blocked,
    diagnose,
    strategy,
    ROUTES,
    UNKNOWN,
    DIMENSIONS,
    UNTESTED,
)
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
    minutes: int = DURATION // 60
    days: int = 7
    level: str = "标准"
    focus: str = ""
    reasons: dict = field(default_factory=dict)
    signals: dict = field(default_factory=dict)
    target: int | None = None
    target_question: str = ""
    awaiting_reason: bool = False
    checked: bool = False
    target_index: int | None = None

    def confirm(self, reason):
        if (
            self.expire()
            or self.finished
            or not self.awaiting_reason
            or reason not in ROUTES
        ):
            return False
        self.reasons[len(self.history)] = reason
        self.awaiting_reason = False
        return True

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
        if self.awaiting_reason:
            self.reasons[len(self.history)] = UNKNOWN
            self.awaiting_reason = False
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
        self.awaiting_reason = blocked(text)
        self.question = ""


def generate_next(interview: Interview, *, retry: bool = False) -> None:
    """仅在开场和重试时查询余额。开场固定，不消耗模型生成额度。"""
    interview.expire()
    if interview.finished or interview.question or interview.awaiting_reason:
        return
    if interview.deadline is None or retry:
        notice = demo_limits.check_capacity(1)
        if notice:
            raise api.QuotaError(notice)
        api.check_balance()
    if interview.deadline is None:
        interview.question = api.OPENING
        interview.deadline = monotonic() + interview.minutes * 60
        return
    if (
        interview.target_question
        and interview.target_index is None
        and len(interview.history) >= 1
    ):
        interview.target_index = len(interview.history)
        interview.question = interview.target_question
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
                training=strategy(interview),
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
    for dim in DIMENSIONS:
        items = report.get("evidence", {}).get(dim, [])
        good = report.get("strengths", {}).get(dim)
        notes = [f"第 {r['turn']} 题 · {r['quote']} · {r['weakness']}" for r in items]
        if good:
            notes.insert(
                0, f"第 {good['turn']} 题 · {good['quote']} · {good['analysis']}"
            )
        block(dim, "\n".join(notes) or UNTESTED)
    for i, item in enumerate(report.get("priorities", [])):
        block(
            f"P{i} · 第 {item['row']['turn']} 题",
            item["row"]["weakness"] + " · " + item["why"],
        )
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
        report = api.interview_report(
            interview.position, interview.history, reasons=interview.reasons
        )
        report["turns"].extend(metric_rows(interview.history))
    if interview.report:
        # 重试时不丢掉已核对的题目。
        covered = {(r["turn"], r["topic"]) for r in report["turns"]}
        report["turns"].extend(
            r
            for r in interview.report["turns"]
            if (r["turn"], r["topic"]) not in covered
        )
    apply_reasons(interview, report)
    cards = state.setdefault("review_cards", [])
    for row in report["turns"]:
        if not (
            row["exercise"]
            or row["topic"]
            or row["weakness"]
            and "partial" not in report
        ):
            continue
        question = interview.history[row["turn"] - 1]["question"]
        card = {
            "question": question,
            "position": interview.position,
            "cause": row.get("cause", ""),
            **{
                k: row[k]
                for k in ("weakness", "exercise", "template", "topic", "knowledge")
            },
        }
        index = next(
            (
                i
                for i, old in enumerate(cards)
                if all(old.get(k) == v for k, v in card.items())
            ),
            len(cards),
        )
        if index == len(cards):
            cards.append(card)
        row["card_index"] = index
    diagnose(interview, report)
    interview.report = report
