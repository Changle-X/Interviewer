"""保守拒绝高风险归因。规则不能证明任意自然语言陈述属实。"""

import re

QUALIFIER = re.compile(
    r"没|未|不曾|不确定|不能|并非|不是|无法|不负责|不清楚|不知道|"
    r"如果|假设|假如|可能|计划|准备|打算|预计|将要|希望|下次|未来|"
    r"尚不|不参与|不涉及|不做|不懂|无权|我们|团队|一起|共同|同事|队友|组员|同学"
)
_ACTION = re.compile(
    r"训练(?!集)|调参|调优|上线|部署|消融|对照|实验|验证|测量|评估|测试|"
    r"提升|提高|降低|减少|增长|优化|实现|设计|搭建|开发|完成|清洗|标注|维护|发布|构建|重构|改进"
)
_ASSERTION = re.compile(
    r"(?:你|候选人|本人|个人|独自|独立|亲手|成功|已经|实际)(?:已|曾|经|还|个人|独立|亲自|成功|亲手|自己|负责|主导|完成了?)*"
    r"(?:训练|调参|上线|部署|做了|参与了|负责了|负责.{1,10}开发|主导|完成|提升|提高|降低|实现|优化|开发|构建|解决了|设计了|验证了|取得|达成)|"
    r"(?:准确率|性能|指标|效率|延迟).{0,8}(?:达到|提升了|提高了|下降了|降低了)|"
    r"(?:已|成功|独立|亲手)(?:完成|实现|上线|部署|训练|提升)|"
    r"(?:完成|训练|提升|提高|降低|上线|部署|实现|开发)了"
)


def check_excerpt(quote: str, source: str):
    for match in re.finditer(re.escape(quote), source):
        prefix = re.split(r"[。！？；\n]", source[: match.start()])[-1]
        if (
            not QUALIFIER.search(prefix)
            or re.match(r"(?:但|而)?我(?!们)", quote)
            and not re.search(r"如果|假如|假设", prefix)
        ):
            return
    raise ValueError("引文缺少原文限定。")


def check_numbers(text: str, source: str):
    pattern = r"(?<![a-zA-Z0-9])\d+(?:\.\d+)?[%％]?"
    if set(re.findall(pattern, text)) - set(re.findall(pattern, source)):
        raise ValueError("回复包含原文没有的数字。")


def check_output(text: str, source: str, *, question=False, educational=False):
    # 新例题可以有自己的数字，但不能把新数字写成候选人业绩。
    if not educational or re.search(
        r"你|本人|候选人|团队|我们|项目|业绩|提升了|达到|上线|实际取得|(?:准确率|性能|效率|效果)(?:为|是|达|有|提高|提升|下降)?\s*\d",
        text,
    ):
        check_numbers(text, source)
    # 复盘只描述表达和证据缺口。成果只在逐字引文中呈现。
    if not question and _ASSERTION.search(text):
        raise ValueError("复盘含未经核实的成果陈述。")
    sentences = re.split(r"[。！？；\n]", source)
    for part in re.split(r"[。！？；\n]", text):
        # 只让条件词限定后面的内容，避免“训练模型时，你会如何……”绕过检查。
        premise = re.split(
            r"如果|假如|假设|若|打算|计划|准备|你会如何|你会怎么|你会怎样|是否做过|有没有",
            part,
            maxsplit=1,
        )[0]
        for action in set(_ACTION.findall(premise)):
            # 区分“如何验证”与“你做完验证后”。
            if not re.search(
                rf"(?:你|当时|之前|曾经|个人|已经|独立|亲手|负责)(?:(?!如何|怎么|怎样|是否|可以|需要).){{0,14}}{action}.{{0,8}}(?:了|过|时|后|中|的|如何|怎么|为何|为什么)|"
                rf"{action}.{{0,6}}(?:之后|以后|后|时你|时是|过程中|过的|了|成功)|"
                rf"你{action}.{{0,10}}[？?]$|{action}.{{0,5}}时(?:[，,如何怎]|$)",
                premise,
            ):
                continue
            # 最近一次明确限定优先于简历里的泛泛提及，保留跨分句的条件。
            context = next((s for s in reversed(sentences) if action in s), "")
            clause = next(
                (c for c in reversed(re.split("[，,]", context)) if action in c), ""
            )
            if (
                not clause
                or QUALIFIER.search(clause)
                or re.search(r"如果|假设|假如", context)
            ):
                raise ValueError("材料不支持这个前提。")
