"""仅使用已提交回答生成本地复习提示，不把推算值当成项目成果。"""

import re

from interviewer import mock_comparison
from fact_checks import QUALIFIER


def counts(answer):
    """只取同一段、唯一、明确的非负整数计数。"""
    if re.search(r"没有抓到|没抓到|不是抓到|未抓到|不是漏|不是误报|并未", answer):
        return None
    patterns = (r"抓到|识别出|命中|TP", r"漏掉|漏报|漏检|FN", r"误报|FP")
    values = []
    for label in patterns:
        hits = re.findall(
            rf"(?:{label})\s*(?:了|为|=|是|：|:)?\s*(\d{{1,9}})(?![\d.%％])",
            answer,
            re.I,
        )
        if len(hits) != 1:
            return None
        values.append(int(hits[0]))
    return tuple(values)


def backup_question(history):
    answer = history[-1]["answer"]
    used = {turn["question"] for turn in history}
    choices = []
    numbers = counts(answer)
    if numbers:
        tp, fn, fp = numbers
        choices.extend(
            [
                f"按刚才的例子，抓到{tp}条又误报{fp}条，预测为正类的一共有多少条？",
                f"刚才提到漏掉{fn}条，这些样本在混淆矩阵中属于哪一格？",
            ]
        )
    if re.search(r"召回率|精确率|混淆矩阵|分类|F1", answer, re.I):
        choices.extend(
            [
                "你刚才提到的评估指标，分母对应的是哪一组样本？",
                "假如误报变多，哪个指标会受到直接影响？",
            ]
        )
    if re.search("清洗|数据|标注", answer):
        choices.append("就刚才提到的数据而言，你会如何检查质量？")
    if re.search("不知道|不会|不理解", answer):
        choices.append("换个角度，这个问题里你比较熟悉的是哪部分？")
    choices.extend(
        [
            "回到刚才的例子，你个人负责的是哪一步？",
            "沿着刚才的思路，你会怎样验证自己的判断？",
            "如果条件改变，你会先检查哪个假设？",
            "对这个岗位，你最想进一步讨论哪项技术？",
        ]
    )
    return next((q for q in choices if q not in used), "")


def supported_topic(topic, turn):
    """概念需与本轮有关，缺少实践经历本身不能作为不懂原理的依据。"""
    answer = turn["answer"]
    clauses = re.split(r"[，。；！？]", answer)
    relevant = [
        c
        for c in clauses
        if not re.search(
            r"没(?:有)?(?:做过|参与|上线|部署|用过|学过|接触过)|未(?:参与|上线|部署)", c
        )
    ]
    if not any(relevant):
        return False
    context = (turn["question"] + " ".join(relevant)).casefold()
    aliases = {
        "precision": "精确率",
        "recall": "召回率",
        "精确率": "precision",
        "召回率": "recall",
    }
    tokens = re.findall(r"[a-z0-9+#]+|[一-鿿]{2,}", topic.casefold())
    for token in tokens:
        if token in context or aliases.get(token, token) in context:
            return True
        if re.search("[一-鿿]", token) and any(
            token[i : i + 2] in context for i in range(len(token) - 1)
        ):
            return True
    return False


def metric_rows(history):
    """按明确的分母颠倒或明确不会 F1 触发，不能仅凭出现术语推断知识缺口。"""
    found = {}
    for n, turn in enumerate(history, 1):
        text = turn["answer"]
        swapped = re.search(
            r"召回率的?分母(?:是|为)预测[^，。]{0,16}[，,。]\s*精确率的?分母(?:是|为)实际[^，。！？]{0,16}",
            text,
        )
        unknown = re.search(
            r"F1(?:怎么算|怎么计算|的计算方式|的公式)?我?(?:不知道|不会|不清楚)|(?:不知道|不会|不清楚)(?:怎么计算|怎么算)?F1",
            text,
            re.I,
        )
        if re.search(
            "并非|并不是|不是说|误以为|以前以为|之前以为|曾经以为|原以为|后来才知道|现在知道",
            text,
        ):
            continue
        if not (swapped or unknown):
            continue
        calculation = ""
        numbers = counts(text)
        if numbers:
            tp, fn, fp = numbers
            if tp + fp and tp + fn:
                calculation = (
                    f"按例题 TP={tp}、FP={fp}、FN={fn} 计算，精确率为 {tp / (tp + fp):.2%}，"
                    f"召回率为 {tp / (tp + fn):.2%}，F1 为 {2 * tp / (2 * tp + fp + fn):.2%}。计算准确率还需 TN。"
                )

        def add(match, topic, analysis, knowledge, exercise):
            found[topic] = dict(
                turn=n,
                quote=match.group(),
                analysis=analysis + calculation,
                weakness=analysis,
                exercise=exercise,
                template="先说【正类定义】，写出【分子和分母】，代入【样本数】，说明【业务含义】。",
                topic=topic,
                knowledge=knowledge,
            )

        if swapped and not re.search("说反|纠正|更正|应该是|刚才错", text):
            add(
                swapped,
                "精确率 Precision 与召回率 Recall",
                "精确率与召回率的分母说反了。",
                "精确率 TP/(TP+FP) 看预测正类中有多少是真的。召回率 TP/(TP+FN) 看实际正类中有多少被找出。",
                "假设识别出90条真实垃圾短信，误报10条，漏报30条，精确率和召回率分别是多少？",
            )
        if unknown:
            add(
                unknown,
                "F1 Score",
                "回答中明确表示还不清楚 F1 的计算方法。",
                "F1 是精确率和召回率的调和平均数，F1 = 2TP/(2TP+FP+FN)，分母为零时需说明约定。",
                "假设 TP 为90，FP 为10，FN 为30，如何计算 F1？",
            )
    return list(found.values())


def brief_report(history):
    rows = metric_rows(history)
    for n in dict.fromkeys([1, len(history)]):
        answer = history[n - 1]["answer"]
        clues = mock_comparison(answer, answer)["first"]
        division = next(
            (
                sentence
                for sentence in re.split(r"[。？！\n]", answer)
                if re.search(r"我(?!们).{0,45}负责", sentence)
                and re.search(r"队友|组员|同学", sentence)
                and not QUALIFIER.search(re.split(r"队友|组员|同学", sentence)[0])
            ),
            None,
        )
        if division:
            quote = division
            analysis = "这段回答区分了个人与队友的职责。复述时补充自己如何核对结果，保留分工边界。"
        elif clues["action"]:
            quote = clues["action"]
            analysis = (
                "这段话提到了个人操作。请核对哪些结果属于团队，哪些有单独的验证依据。"
            )
        elif re.search("不知道|不会|不清楚", answer):
            quote = answer
            analysis = "回答中出现不确定的表述。复习时先写出已知条件和卡住的步骤。"
        else:
            quote = answer
            analysis = "回看原题，检查是否说清了判断依据，以及哪些结论还不能确定。"
        rows.append(
            dict(
                turn=n,
                quote=quote,
                analysis=analysis,
                weakness="",
                exercise="",
                topic="",
                knowledge="",
                template="我的判断是【结论】，依据是【事实】，还需核实【限制】。",
            )
        )
    return dict(
        overall="本地简版复盘 · 根据回答中的文字线索整理，仅供自查。",
        turns=rows,
        brief=True,
    )
