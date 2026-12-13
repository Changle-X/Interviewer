"""单场训练的策略、证据与练习排序。只使用本场已提交的回答作为复盘证据。"""

import re
from dataclasses import dataclass
from diagnostics import findings, observations

DIMENSIONS = ("专业知识", "项目理解", "逻辑思维", "表达能力", "自我认知", "应变能力")
LEVELS = ("基础", "标准", "进阶")
UNTESTED = "尚未充分考察"
UNKNOWN = "暂不确定"


@dataclass(frozen=True)
class Route:
    dimension: str
    instruction: str
    training: str
    practice: str


ROUTES = {
    "从未学过": Route(
        "专业知识",
        "降到前置概念，用熟悉的生活场景提问",
        "先补基础",
        "从原题中挑出一个关键概念，用日常例子解释它解决什么问题。",
    ),
    "学过但忘了": Route(
        "专业知识",
        "给一个相关关键词作为记忆线索，不说答案",
        "间隔回忆",
        "先写一个关键词，遮住资料复述原理，明天再脱稿试一次。",
    ),
    "理解但说不清": Route(
        "表达能力",
        "请对方先举一个具体例子",
        "举例表达",
        "给没学过这门课的同学举个例子，再用一句话总结原理。",
    ),
    "没听懂问题": Route(
        "应变能力",
        "换用白话改述原题，只问一个条件",
        "理解题意",
        "用自己的话复述原题，分开说明已知条件和需要求解的内容。",
    ),
    "我把概念弄混了": Route(
        "专业知识",
        "用一个反例检查概念边界",
        "辨析与反例",
        "列出容易混淆的两个概念，各举一个适用例子。",
    ),
    "会用但不懂原理": Route(
        "专业知识",
        "退回最简单的一步，检查前置知识",
        "补前置原理",
        "先解释输入和输出，再解释中间一步为什么成立。",
    ),
    UNKNOWN: Route(
        "应变能力",
        "先问有哪些已知条件，不推断知识不足",
        "拆解问题",
        "先说你确定的部分，再问一个能帮助你继续回答的澄清问题。",
    ),
}
SIGNALS = {
    "probe": "围绕缺少的证据继续追问",
    "simplify": "拆成一个基础步骤",
    "switch": "本主题已充分讨论，切换考察方向",
    "off_topic": "请对方回到原问题",
    "repeat": "换一个角度索要具体例子",
    "stuck": "先澄清卡在哪里",
    "silence": "给出更短的问题",
    "long": "请对方先概括结论",
}


def blocked(text):
    return bool(
        re.fullmatch(
            r"(?:这道题|这个问题|这题|这个)?(?:我)?(?:暂时|真的|完全|还|也)?(?:不知道(?:怎么回答|怎么说)?|不会(?:回答)?|不太清楚|不清楚|不太懂|没学过|从没学过|忘了|想不起来了?|没听懂(?:问题)?|没理解题意|说不清楚?|答不上来|学过但忘了|理解但说不清)(?:啊|了|呢)?",
            re.sub(r"[\s。，！？,.!?]", "", text),
        )
    )


def targeted_question(card):
    if card["question"] == "请先简单介绍一下自己。" and card.get("cause"):
        return "能举一个最能说明你适合这个岗位的课程经历吗？"
    if card.get("cause"):
        return card["question"]
    return card["exercise"] or card["question"]


def strategy(current):
    n = len(current.history)
    reason = current.reasons.get(n)
    signal = current.signals.get(n)
    last = current.history[-1]["answer"]
    level = current.level
    action = "围绕上轮的一个具体细节追问"
    if reason:
        action = ROUTES[reason].instruction
        if reason in ("从未学过", "没听懂问题", UNKNOWN):
            level = "基础"
    elif signal in SIGNALS:
        action = SIGNALS[signal]
        if signal in ("simplify", "stuck", "silence"):
            level = "基础"
    elif re.search("不确定|不知道|不理解|想不起来|没有接触", last):
        level = "基础"
        action = "换用熟悉的场景核对一个前置概念"
    elif n > 1 and all(
        re.search("因为|所以|对比|验证|举例|例如|因此", t["answer"])
        for t in current.history[-2:]
    ):
        level = LEVELS[min(2, LEVELS.index(level) + 1)]
        action = "提高一档，改变一个条件考察取舍与适用范围"
    elif n > 1 and len(last.strip()) < 12:
        action = "要求举一个具体例子核实理解程度"
    if n > 1 and current.reasons.get(n - 1) and not reason and signal not in SIGNALS:
        action = "用不同例子重新考察上次卡住的要点，不重复原题"
    observations = strengths(current.history)
    missing = [d for d in DIMENSIONS if d not in observations]
    return {
        "难度": level,
        "策略": action,
        "训练重点": current.focus,
        "待核实": missing,
        "此前遇到困难的题号": list(current.reasons)[-3:],
        "本轮自述": reason or "无",
        "监督建议": SIGNALS.get(signal, "无"),
    }


def strengths(history):
    # 仅描述回答方式，不从提到专业术语推断概念正确。
    rules = {
        "专业知识": (
            r"(?:定义是|指的是|是指|分母是|原理是)",
            "尝试用定义解释概念，方便核对理解。",
        ),
        "项目理解": (
            r"(?:项目|数据|系统|实验|代码|样本|标签).{0,40}(?:对比|排查|验证|复现|清理|处理)|我(?:负责|用).{1,24}(?:数据|标签|测试|代码|接口|样本|评估)",
            "说明了项目中具体的处理对象，便于追问操作细节。",
        ),
        "逻辑思维": (
            r"因为.{2,80}所以|由于.{2,80}因此|相比.{2,60}选择",
            "交代了选择的理由，让人能跟上推理过程。",
        ),
        "表达能力": (
            r"首先.{2,80}其次|先.{2,50}再.{2,50}最后|例如.{5,50}因此",
            "按步骤或例子组织回答，听者容易抓住顺序。",
        ),
        "自我认知": (
            r"我(?:只|主要)?负责.{1,60}(?:队友|同学|组员|团队)|(?:队友|同学|组员).{1,60}我负责|无法单独归因|不能确定.{0,25}贡献",
            "交代了分工或归因边界，避免把团队结果算作个人成果。",
        ),
        "应变能力": (
            r"(?:不确定|没遇到|没做过|暂时不会).{1,60}(?:先|查阅|确认|拆成)|能否先确认",
            "遇到不确定的条件时提出了下一步核实办法。",
        ),
    }
    found = {}
    for n, t in enumerate(history, 1):
        for dim, (pattern, tip) in rules.items():
            text = t["answer"]
            if re.search(pattern, text) and not re.search(
                "如果|假设|假如|打算|没负责|没有负责|我没有验证|不知道|说反了|计划|将来|未来|从未|我不负责",
                text,
            ):
                found[dim] = dict(turn=n, quote=text, analysis=tip)
    return found


def dimension(row):
    if row.get("dimension") in DIMENSIONS:
        return row["dimension"]
    for pattern, dim in [
        ("表达|条理|跑题|啰嗦", "表达能力"),
        ("个人|分工|归因|贡献", "自我认知"),
        ("应变|陌生|澄清", "应变能力"),
        ("逻辑|推理|取舍|理由", "逻辑思维"),
        ("项目|验证|对照|实现|证据", "项目理解"),
    ]:
        if re.search(pattern, row["weakness"]):
            return dim
    return "专业知识" if row["topic"] else None


def apply_reasons(current, report):
    # 单独一句“不知道”不能证明不懂。以用户确认的困难替换这一题的推断。
    for n, turn in enumerate(current.history, 1):
        if not blocked(turn["answer"]) and n not in getattr(current, "corrections", {}):
            continue
        cause = current.reasons.get(n, UNKNOWN)
        route = ROUTES[cause]
        related = [r for r in report["turns"] if r["turn"] == n]
        report["turns"] = [r for r in report["turns"] if r["turn"] != n]
        material = (
            next((r for r in related if r["topic"]), {})
            if cause in ("从未学过", "学过但忘了")
            else {}
        )
        report["turns"].append(
            dict(
                turn=n,
                quote=turn["answer"],
                source="用户自述" if cause != UNKNOWN else "待确认",
                analysis="本题困难由你确认。"
                if cause != UNKNOWN
                else "尚未确认卡住的原因，不推断知识缺口。",
                weakness=cause,
                exercise=route.practice,
                template=material.get("template")
                or {
                    "从未学过": "先了解【概念解决的问题】，再用【生活中的例子】解释它。",
                    "学过但忘了": "看到【关键词】我想到【原理】，在【条件】下可以用它来【用途】。",
                    "理解但说不清": "比如【场景】，遇到【问题】，可以【处理方法】，这是因为【原理】。",
                    "没听懂问题": "我理解已知条件是【条件】，需要回答的是【目标】，这样理解对吗？",
                    "我把概念弄混了": "【概念甲】适用于【条件】，换成【条件乙】时要考虑【概念乙】。",
                    "会用但不懂原理": "输入是【条件】，先进行【操作】，因为【依据】，得到【结果】。",
                    UNKNOWN: "已知【条件】，还需确认【问题】，确认后先做【第一步】。",
                }[cause],
                topic=material.get("topic", ""),
                knowledge=material.get("knowledge", ""),
                dimension=route.dimension,
                cause=cause,
            )
        )
        if not material:
            report["overall"] = "请结合下面的原话和你确认的原因选择练习。"


def diagnose(current, report):
    good = strengths(current.history)
    evidence = {d: [] for d in DIMENSIONS}
    issues = {}
    for row in findings(report):
        dim = dimension(row)
        if dim and row["weakness"] and row["weakness"] != UNKNOWN:
            evidence[dim].append(row)
            if dim == "专业知识":
                good.pop(dim, None)
        if not row["weakness"] or row["weakness"] == UNKNOWN or "card_index" not in row:
            continue
        label = row["topic"] or row["weakness"]
        item = issues.setdefault(label, dict(row=row, turns=set()))
        item["turns"].add(row["turn"])
    context = (current.position + " " + current.focus).casefold()

    def priority(item):
        row = item["row"]
        q = current.history[row["turn"] - 1]["question"]
        terms = re.findall(
            r"[a-z0-9+#]+|[一-鿿]+", (row["topic"] + row["weakness"] + q).casefold()
        )
        match = any(
            word in context
            or any(word[i : i + 2] in context for i in range(len(word) - 1))
            for word in terms
        )
        count = len(item["turns"])
        severe = bool(
            row["topic"]
            or row.get("cause") == "从未学过"
            or re.search("错误|混淆|颠倒|说反|无法解释", row["weakness"])
        )
        quick = dimension(row) in ("表达能力", "自我认知", "应变能力")
        urgent = current.days <= 3
        item["why"] = " · ".join(
            [
                ("岗位重点" if match else "通用训练"),
                ("基础缺口" if severe else "可加强"),
                f"涉及 {count} 题",
                (
                    "考前速练"
                    if urgent and quick
                    else "优先打基础"
                    if not urgent and severe
                    else "逐步练习"
                ),
            ]
        )
        return (
            20 * bool(row.get("disclosed"))
            + 4 * match
            + 3 * severe
            + min(3, count)
            + (2 if urgent and quick else int(not urgent and severe))
        )

    for n, point, note in observations(current.history):
        if point in ("SQL 条件组合", "控制变量") and n not in getattr(
            current, "corrections", {}
        ):
            dim = "专业知识" if point == "SQL 条件组合" else "逻辑思维"
            good[dim] = dict(
                turn=n, quote=current.history[n - 1]["answer"], analysis=note
            )
    report["strengths"] = good
    report["evidence"] = evidence
    report["priorities"] = sorted(issues.values(), key=priority, reverse=True)[:3]
