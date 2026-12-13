"""面试练习的本地规则、引文校验和离线备用流程。"""

import re
from fact_checks import check_excerpt
from dataclasses import dataclass


QUESTION = "选一个你做过的项目。你亲手解决了哪个问题，怎么判断这个改动有效？"
MAX_ANSWER = 600


@dataclass(frozen=True)
class Dimension:
    name: str
    question: str
    present: str
    missing: str
    self_check: str


DIMENSIONS = {
    "action": Dimension(
        "个人行动",
        "你亲手改了哪一项？",
        "写出了个人操作。",
        "暂未识别到明确的个人操作。",
        "区分了自己和队友的工作",
    ),
    "evidence": Dimension(
        "验证证据",
        "可以用什么对照单独判断这项改动的效果？",
        "提到了对照方法。",
        "暂未识别到明确的对照证据。",
        "说明了如何对照，以及实际观察到了什么",
    ),
    "boundary": Dimension(
        "结论边界",
        "哪些结果还不能单独归因于你的改动？",
        "说明了归因或适用范围的限制。",
        "暂未识别到明确的结论边界。",
        "说明了其他影响因素或结论的局限",
    ),
}
QUESTIONS = {key: item.question for key, item in DIMENSIONS.items()}
QUESTIONS["repeatability"] = "怎样检查这个结果在另一批样本上是否稳定？"


@dataclass(frozen=True)
class FollowUp:
    quote: str
    question: str
    fallback: bool = False

    @property
    def text(self) -> str:
        return f"你说“{self.quote}”，{self.question}"


@dataclass(frozen=True)
class ComparisonRow:
    dimension: Dimension
    first_quote: str | None
    revised_quote: str | None


@dataclass(frozen=True)
class Comparison:
    rows: tuple[ComparisonRow, ...]
    suggestion: str
    fallback: bool = False


# 只寻找明确的文字线索。不从团队指标推断个人贡献，也不判断效果是否真实。
_UNCERTAIN = re.compile(
    r"如果|假如|假设|要是|假使|若|计划|打算|准备|下一步|下次|以后|未来|拟(?!合)|"
    r"将(?![^，,]{1,16}(?:改|调|设)(?:为|成|到|低了|高了|了))|"
    r"可能|也许|预计|建议|可以|应该|希望|想|考虑|需要|会|是否|本来|明天|下周"
)
_NEGATED = re.compile(r"没有|没|未|无法|不能|不曾|并非|不是|并不|不负责|不确定|难以")
_ACTION = re.compile(
    r"(?:这次|其中|后来|当时|最后|但|而)?我"
    r"(?:这次|亲手|亲自|自己|独立|主要|只|还|先|已经|实际|负责|单独|手动|重新|也)*"
    r"(?:(?:在|给|对|把|将|用|从|为).{1,24}?)?"
    r"(?:加入|添加|增加|加|修改|改成|调低|调高|调整|改|实现|编写|写|整理|清洗|标注|修复|"
    r"去掉|去除|过滤|清理|去重|合并|拆分|排查|修正|部署|处理|开发|设计|搭建|训练(?!集)|移除|删除|替换|引入|重构|固定|对比|比较|优化|做|测试|验证)"
    r".+"
)
_LIMIT = re.compile(
    r"无法|不能|不好|难以|很难|不确定|不代表|不等于|尚不清楚|不足以|"
    r"仅限|只适用|只在.{1,18}上|也可能是|未必"
)


def practice_prompt(answer: str) -> str:
    """只对单题练习中的明确卡顿或跑题给出较小的任务。"""
    text = re.sub(r"[\s，。！？,.!?]", "", answer)
    if re.fullmatch(
        r"(?:我)?(?:不理解|没听懂|不懂|看不懂)(?:题目|问题|这道题|什么意思)?", text
    ):
        return "换个说法，最近一次作业里你亲手改了什么？"
    if re.fullmatch(
        r"(?:我)?(?:太紧张了?|想不起来了?|忘了|不知道怎么说|不知道怎么表达)", text
    ):
        return "先回想最近交过的一份作业，你提交的文件里有什么内容？"
    if re.fullmatch(
        r"(?:我)?(?:没[有做过]*|从没做过)(?:相关|类似)?(?:项目经验|项目经历|项目|经历|经验)",
        text,
    ):
        return "可以从课程作业说起，你独立完成过哪一个步骤？"
    if re.fullmatch(
        r"(?:我)?(?:暂时|完全|也|还|真的)?(?:不知道|不会|不清楚|不了解|不会回答|不知道怎么回答|答不上来|跳过)(?:了|啊|呢)?",
        text,
    ):
        return "把问题拆小一点，最近一次课程实验中你具体负责哪件事？"
    if re.search(
        r"晚饭|火锅|散步|吃饭|辣椒|口感|天气|逛街|打游戏|看电影|旅游|睡觉|早饭|午饭",
        text,
    ) and not re.search(
        r"课程|项目|实验|系统|数据|程序|代码|研究|算法|模型|设计|开发|分析|python",
        text,
        re.I,
    ):
        return "请回到项目经历，从一次课程作业或实验说起，你当时负责什么？"
    return ""


def _candidates(answer: str):
    """条件可能跨分句，否定可能只修饰后一项操作。保留引文的上下文。"""
    if practice_prompt(answer):
        return
    for raw in re.split(r"[。！？!?；;\n\r]", answer):
        sentence = raw.strip()
        if not sentence:
            continue
        if _LIMIT.search(sentence) and re.search(
            r"归因|判断|区分|证明|说明|得出|排除|来自|导致|贡献|适用|数据集|验证集|泛化|效果|影响",
            sentence,
        ):
            yield "boundary", sentence

        for clause in re.split(r"[，,]", sentence):
            # “我加了裁剪，计划做对照”保留操作。“如果有时间，我加了裁剪”不采信。
            if _UNCERTAIN.search(clause):
                break
            if _NEGATED.search(clause) or re.search(
                r"组员|同事|同学|队友|团队|我们|一起|共同|别人|让|请|他说|她说", clause
            ):
                continue
            if _ACTION.match(clause.strip()):
                yield "action", clause.strip()

        if (
            re.search(r"对照|对比|比较|消融|A/B", sentence)
            and re.search(
                r"固定|保持|相同|同一|不变|有无|前后|之前.{1,12}之后|仅改变|只改|基线|两组",
                sentence,
            )
            and not _UNCERTAIN.search(sentence)
            and not _NEGATED.search(sentence)
        ):
            yield "evidence", sentence


def _clues(answer: str) -> dict[str, str | None]:
    found = dict.fromkeys(DIMENSIONS)
    for key, quote in _candidates(answer):
        found[key] = found[key] or quote
    return found


def _excerpt(answer: str) -> str:
    for clause in re.split(r"[，,。！？!?；;\n\r]", answer):
        if clause.strip():
            return clause.strip()[:60]
    return answer.strip()[:60]


def mock_follow_up(answer: str) -> dict:
    """可替换的本地响应，只选一个缺口。"""
    clues = _clues(answer)
    focus = next((key for key, quote in clues.items() if not quote), "repeatability")
    source = (
        clues["evidence"] if focus in ("boundary", "repeatability") else clues["action"]
    )
    return {"focus": focus, "quote": source or _excerpt(answer)}


def mock_comparison(first: str, revised: str) -> dict:
    """每版各自提取引文，未找到的项明确返回 None。"""
    return {"first": _clues(first), "revised": _clues(revised)}


def has_content(text: str) -> bool:
    return any(c.isalnum() and c not in "\u115f\u1160\u3164\uffa0" for c in text)


def require_answer(answer: str) -> None:
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("回答不能为空，请写下你的回答后再提交。")
    if len(answer) > MAX_ANSWER:
        raise ValueError(f"每版回答最多 {MAX_ANSWER} 字，请精简后提交。")
    compact = "".join(c for c in answer if c.isalnum())
    if not has_content(answer) or re.fullmatch(r"(.{1,8})\1{5,}", compact):
        raise ValueError("请填写有效回答，不能只输入符号、不可见字符或连续重复的内容。")


def require_fields(value, keys) -> None:
    if not isinstance(value, dict) or value.keys() != set(keys):
        raise ValueError("响应字段不完整或含未知字段。")


def require_quote(quote, answer: str) -> None:
    if not isinstance(quote, str) or not has_content(quote) or quote not in answer:
        raise ValueError("无法在对应回答中找到引文。")
    check_excerpt(quote, answer)


def fallback_follow_up(answer: str) -> FollowUp:
    return FollowUp(_excerpt(answer), "你在其中具体做了什么？", fallback=True)


def fallback_comparison() -> Comparison:
    return Comparison(
        (), "选一个重答中仍未说清的地方，补上一句有事实依据的说明。", fallback=True
    )


def generate_follow_up(answer: str) -> FollowUp:
    require_answer(answer)
    prompt = practice_prompt(answer)
    if prompt:
        return FollowUp(_excerpt(answer), prompt)
    try:
        result = mock_follow_up(answer)
        require_fields(result, ("focus", "quote"))
        require_quote(result["quote"], answer)
        question = QUESTIONS[result["focus"]]
    except Exception:
        # 响应边界不回显或记录异常，失败也不重试。
        return fallback_follow_up(answer)
    return FollowUp(result["quote"], question)


def _suggestion(revised: str, clues: dict) -> str:
    if not clues["action"]:
        return "选一项你实际参与的工作，区分你和队友各自做了什么。"
    if not clues["evidence"]:
        if "学习率" in revised and "裁剪" in revised:
            return "建议固定学习率和其他条件，在同一验证集上对比有无裁剪的结果。"
        return "可以只改变你负责的这一项，在同一批样本上对比改动前后的结果。"
    if not clues["boundary"]:
        return "补充一个可能影响结果的其他因素，说明哪些效果还不能单独归因。"
    return "选出最能支撑结论的一项观察，说明它为何能回答原题。"


def compare_answers(first: str, revised: str) -> Comparison:
    require_answer(first)
    require_answer(revised)
    try:
        result = mock_comparison(first, revised)
        require_fields(result, ("first", "revised"))
        for version, answer in (("first", first), ("revised", revised)):
            require_fields(result[version], DIMENSIONS)
            supported = set(_candidates(answer))
            for key, quote in result[version].items():
                if quote is not None:
                    require_quote(quote, answer)
                    # 逐字匹配也可能截掉“如果”或把团队结果标成个人行动。
                    if (key, quote) not in supported:
                        raise ValueError("引文的上下文不支持此项判断。")
    except Exception:
        return fallback_comparison()

    rows = tuple(
        ComparisonRow(dimension, result["first"][key], result["revised"][key])
        for key, dimension in DIMENSIONS.items()
    )
    prompt = practice_prompt(revised)
    if prompt:
        return Comparison((), prompt)
    return Comparison(rows, _suggestion(revised, result["revised"]))
