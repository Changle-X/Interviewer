"""限时简历面试。服务器用单调时钟判定截止时间，重绘不重新计时。"""

from dataclasses import dataclass, field
from math import ceil
from time import monotonic

import deepseek_api as api
import demo_limits
from interviewer import require_answer
from diagnostics import combine, findings
from exploration import (
    CAUSES,
    on_topic,
    next_probe,
    record,
    tasks,
    status,
    map_evidence,
)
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
    local: bool = False
    guided: bool = False
    areas: dict = field(default_factory=dict)
    probes: list = field(default_factory=list)
    active_probe: dict | None = None
    corrections: dict = field(default_factory=dict)
    study_minutes: dict = field(default_factory=dict)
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
        if self.probes and self.probes[-1]["turn"] == len(self.history):
            self.probes[-1]["reason"] = CAUSES.get(reason, UNKNOWN)
            self.probes[-1]["confirmed"] = True
        self.awaiting_reason = False
        return True

    def correct(self, n, kind, state):
        route = next(
            (label for label, value in CAUSES.items() if value == kind), UNKNOWN
        )
        self.study_minutes = {
            key: minutes for key, minutes in self.study_minutes.items() if key[0] != n
        }
        self.reasons[n] = route
        self.corrections[n] = kind
        for p in self.probes:
            if p["turn"] == n:
                p.update(reason=kind, confirmed=True, shown=False)
        if self.report:
            finalize_report(self, state, self.report)

    @property
    def can_review(self) -> bool:
        return (
            self.finished
            and bool(self.history)
            and not (self.local and self.report)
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
            self.question = (
                self.active_probe["example"]
                if self.active_probe
                else backup_question(self.history)
            )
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
        record(self, text)
        self.awaiting_reason = blocked(text)
        self.question = ""


def generate_next(interview: Interview, *, retry: bool = False) -> None:
    """仅在开场和重试时查询余额。开场固定，不消耗模型生成额度。"""
    interview.expire()
    if interview.finished or interview.question or interview.awaiting_reason:
        return
    if not interview.local and (interview.deadline is None or retry):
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
    probe = next_probe(interview) if interview.areas else None
    interview.active_probe = probe
    if not probe and (interview.guided or interview.local):
        interview.finish()
        return
    if interview.local or (interview.guided and probe and probe["area"] == "概率统计"):
        interview.question = probe["example"]
        return
    direction = strategy(interview)
    if probe:
        direction["考察地图"] = interview.areas
        direction["下一题"] = probe
        direction["近期考察"] = [
            {k: p[k] for k in ("area", "point", "reason", "turn")}
            for p in interview.probes[-4:]
        ]
    for attempt in range(2):
        if interview.expire():
            return
        notice = demo_limits.reserve()
        if notice:
            raise api.QuotaError(notice)
        if interview.expire():
            return
        try:
            observation = {}
            question = api.interview_question(
                interview.resume,
                interview.position,
                list(interview.history),
                coach=interview.coach,
                training=direction,
                observation=observation,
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
                if probe and not on_topic(probe, question):
                    if interview.guided:
                        interview.question = probe["example"]
                    else:
                        # 直接面试允许自由追问，不能把实际未问的方向记为已考察。
                        interview.active_probe = None
                if observation and interview.probes:
                    prev = interview.probes[-1]
                    if (
                        prev["turn"] == len(interview.history)
                        and not prev.get("confirmed")
                        and not prev["shown"]
                        and prev["reason"] == UNKNOWN
                    ):
                        if observation["type"] == "已展示基本理解":
                            prev["shown"] = True
                        else:
                            prev["reason"] = observation["type"]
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
    if interview.areas:
        for p in interview.probes:
            block(
                f"第 {p['turn']} 题 · {p['point']}",
                interview.history[p["turn"] - 1]["answer"] + "\n" + status(p),
            )
        for n, point, note in map_evidence(interview):
            block(f"第 {n} 题 · 依据", point + " · " + note)
        for task in tasks(interview):
            block(
                f"学习任务 · 约 {interview.study_minutes.get(task['id'], task['minutes'])} 分钟",
                "\n".join(task[k] for k in ("title", "step", "lesson", "test")),
            )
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
        block("来源", row["source"])
        for extra in row.get("related", []):
            block(
                "相关练习",
                "\n".join((extra["topic"], extra["knowledge"], extra["exercise"])),
            )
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
    if brief or interview.local:
        report = brief_report(interview.history)
    else:
        notice = demo_limits.reserve()
        if notice:
            raise api.QuotaError(notice)
        report = api.interview_report(
            interview.position, interview.history, reasons=interview.reasons
        )
    for row in report["turns"]:
        row["source"] = "本地简版" if report.get("brief") else "联网复盘"
    previous = (interview.report or {}).get("turns", [])
    report["turns"] = combine(
        report["turns"], previous, interview.history, interview.corrections
    )
    # 同一题的指标混淆和 F1 可分别练习，逐题复盘仍只显示一个题号。
    grouped = {row["turn"]: row for row in report["turns"]}
    for metric in metric_rows(interview.history):
        metric["source"] = "本地规则"
        n = metric["turn"]
        old = grouped.get(n)
        if not old or old["source"] == "本地简版" and not old["weakness"]:
            grouped[n] = metric
        elif old["topic"] != metric["topic"]:
            old.setdefault("related", []).append(metric)
    report["turns"] = list(grouped.values())
    finalize_report(interview, state, report)


def finalize_report(interview, state, report):
    # 重试和纠正都只更新本场的引用。同场多题共用一张卡时只计一次。
    previous = {
        r["card_index"]
        for r in findings(interview.report or {"turns": []})
        if "card_index" in r
    }
    apply_reasons(interview, report)
    report["turns"].sort(key=lambda r: r["turn"])
    cards = state.setdefault("review_cards", [])
    for row in findings(report):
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
                if not old.get("superseded")
                and all(old.get(k) == v for k, v in card.items())
            ),
            len(cards),
        )
        if index == len(cards):
            cards.append(card)
        row["card_index"] = index
    referenced = {r["card_index"] for r in findings(report) if "card_index" in r}
    uses = state.setdefault("review_card_uses", {})
    for index in referenced - previous:
        uses[index] = uses.get(index, 0) + 1
    for index in previous - referenced:
        uses[index] = uses.get(index, 1) - 1
        if uses[index] == 0:
            cards[index]["superseded"] = True
    diagnose(interview, report)
    interview.report = report
