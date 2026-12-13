"""三轮面试的问答状态与额度检查，不依赖页面重绘。"""

from dataclasses import dataclass, field

import deepseek_api as api
import demo_limits
from interviewer import require_answer

ROUNDS = 3
MAX_POSITION = 80


@dataclass
class Interview:
    position: str
    resume: str
    history: list[dict[str, str]] = field(default_factory=list)
    question: str = ""

    @property
    def finished(self) -> bool:
        return len(self.history) >= ROUNDS

    def answer(self, text: str) -> None:
        if self.finished or not self.question:
            raise ValueError("当前没有待回答的问题。")
        require_answer(text)
        self.history.append({"question": self.question, "answer": text})
        self.question = ""
        if self.finished:
            self.resume = ""


def ask_next(interview: Interview, state, *, retry: bool = False) -> None:
    """检查额度后才发送简历。余额查询不计入生成次数，每次生成前独立占用一次。"""
    if interview.question or interview.finished:
        return
    needed = ROUNDS - len(interview.history)
    used = state.get("requests_used", 0)
    if api.SESSION_LIMIT - used < needed:
        raise api.QuotaError(f"当前会话的剩余次数不足，还需要 {needed} 次提问。")
    if not interview.history or retry:
        notice = demo_limits.check_capacity(needed)
        if notice:
            raise api.QuotaError(notice)
        api.check_balance()

    notice = demo_limits.reserve(needed)
    if notice:
        raise api.QuotaError(notice)
    state["requests_used"] = used + 1
    interview.question = api.interview_question(
        interview.resume, interview.position, list(interview.history)
    )
