"""入门地图、逐题路由和学习任务。地图中的候选主题不代表已有经历。"""

from dataclasses import dataclass
from hashlib import sha256
import re
from training import UNKNOWN, blocked
from planning import sql_context
from diagnostics import CACHE, INDEX, GUIDES, disclosed, observations, findings

GAP_AREAS = {INDEX: "数据库查询", CACHE: "缓存排查"}
GENERAL = "通用面试探索"
NO_RESUME = "未提供经历，请从课程或日常任务切入，不假定参加过项目。"
TYPES = ("知识空白", "知识遗忘", "概念误解", "理解不深入", "表达困难", "问题理解偏差")
CAUSES = {
    "从未学过": TYPES[0],
    "学过但忘了": TYPES[1],
    "理解但说不清": TYPES[4],
    "没听懂问题": TYPES[5],
    "我把概念弄混了": TYPES[2],
    "会用但不懂原理": TYPES[3],
}
STUDY = {
    TYPES[0]: ("入门学习", 15, "先找出这个概念解决的问题，再用一个熟悉的例子解释它。"),
    TYPES[1]: (
        "关键词回忆",
        10,
        "先不看资料写下关键词，对照讲解补全，明天再脱稿复述。",
    ),
    TYPES[2]: (
        "辨析与反例",
        20,
        "把原判断和定义并排写下，找一个让原判断不成立的例子。",
    ),
    TYPES[3]: ("补前置原理", 15, "从最简单的一次操作开始，解释输入、变化原因和结果。"),
    TYPES[4]: ("举例表达", 5, "用一句结论、一个例子和一项依据，重新组织这次回答。"),
    TYPES[5]: ("复述题意", 5, "圈出问题里的动词，分别写出已知信息和需要回答的内容。"),
    UNKNOWN: (
        "先确认卡点",
        5,
        "复述原题，标出听不懂的词，区分不理解题意、想不起来和不会表达。",
    ),
}


@dataclass(frozen=True)
class Area:
    name: str
    points: str
    pattern: str
    intro: str
    lesson: str
    test: str


AREAS = [
    Area(
        "概率统计",
        "NLL 用途、单次预测概率、联合似然、对数变换、最大似然估计",
        r"NLL|似然|扫雷|概率模型|行为建模",
        "如果用负对数似然比较模型，你会如何解释这个指标的用途？",
        "固定观测数据，比较不同参数让这些数据出现的可能性。独立观测的似然相乘，有依赖时按条件概率相乘。取对数把乘法变加法，再取负号就能用最小化来找最大似然解。",
        "两个独立观测的预测概率分别为 0.6 和 0.5，怎样写出联合似然？",
    ),
    Area(
        "模型设计",
        "Softmax、参数拟合",
        r"softmax|参数拟合|行为建模|扫雷|神经网络",
        "如果有几个可选动作，怎样让模型给出选择各动作的概率？",
        "Softmax 把各选项分数取指数，再除以所有指数之和。结果非负且总和为一。拟合参数时要有可比较的目标。",
        "所有选项的分数都增加同一个常数，Softmax 概率会变吗？",
    ),
    Area(
        "实验设计",
        "单变量对照、消融实验",
        r"实验|对照|消融|科研|模型|扫雷|算法|NLL|机器学习",
        "如果同时改了两项设置，怎样判断哪一项真正起作用？",
        "固定其他条件，只改变待研究因素。消融实验可以拿掉一个模块，观察同一批样本上的变化。",
        "换了数据又改了方法，怎样补做一次公平比较？",
    ),
    Area(
        "模型评价",
        "泛化能力、过拟合、指标选择",
        r"机器学习|模型|算法|过拟合|泛化|分类|扫雷|NLL",
        "训练时表现很好，换一批数据却变差，你会先考虑什么？",
        "泛化看模型能否处理未见过的数据。先排除数据泄漏和样本分布差异，再检查是否过拟合。",
        "怎样用一批没参与训练的数据检查模型表现？",
    ),
    Area(
        "工程排错",
        "复现条件、定位原因、回归测试",
        r"后端|前端|工程师|调试|测试开发|软件",
        "如果一个页面偶尔打不开，你会先收集什么信息？",
        "先记录环境、输入和出现问题的步骤，再找正常情况作对照。每次只改变一项，修正后重新跑失败场景和常用场景。",
        "同一段程序只在一台电脑报错，你会先比较哪些条件？",
    ),
    Area(
        "测量与误差",
        "测量精度、系统误差、重复测量",
        r"机械|电气|电子|材料科学|化学|物理|测控|自动化|仪器|传感器",
        "如果同一物体连续测三次得到不同读数，你会先检查什么？",
        "先核对单位、零点和测量条件，再看多次读数的波动。取平均能减小部分随机波动，不能消除固定偏差。",
        "仪器每次测量都偏大相同的量，多测几次取平均能解决吗？",
    ),
    Area(
        "用户需求",
        "访谈、行为证据、需求验证",
        r"产品|运营|交互设计|用户研究",
        "别人说很喜欢一个新功能，你会怎么确认它真的有用？",
        "问对方上一次遇到问题时是怎么做的，再观察试用时能否独立完成任务。口头喜欢不能直接证明会长期使用。",
        "怎样判断一个新入口是否让新用户更容易完成任务？",
    ),
    Area(
        "编程基础",
        "数据结构、算法、边界条件",
        r"编程|程序|开发|算法|计算机|代码|Python|Java|软件|数据结构",
        "要快速判断一个名字是否重复出现，可以怎样做？",
        "把见过的名字放进集合，读到新名字先查集合。需要明确空值、大小写和同名是否算重复。",
        "如果还要统计每个名字出现的次数，如何调整方案？",
    ),
    Area(
        "数据库查询",
        "SQL 条件组合、SQL 参数绑定、数据库索引选择、事务",
        r"SQL|数据库|查询接口|索引|事务",
        "如果查询要同时按地点和日期筛选，你会怎样组合条件？",
        "WHERE 限定筛选条件，AND 要求同时成立。用参数绑定传值。判断索引是否值得维护，还要比较执行计划和实际耗时。",
        "按地点和日期查询时，怎样验证索引能否改善查询速度？",
    ),
    Area(
        "缓存排查",
        "缓存干扰排查、缓存键、命中验证",
        r"缓存|redis",
        "两次相同查询的结果可能来自哪里，你会怎样确认？",
        GUIDES[CACHE][2],
        GUIDES[CACHE][3],
    ),
    Area(
        "数据分析",
        "统计口径、SQL、去重",
        r"数据分析|SQL|转化率|统计",
        "统计一天的下单人数，同一人下两次单该怎么处理？",
        "先明确统计的是人还是订单。统计人数要在指定时间范围内按用户标识去重。",
        "怎样比较两天的购买转化率才公平？",
    ),
    Area(
        "科研思维",
        "研究动机、假设、证据",
        r"科研|保研|论文|实验室|课题",
        "从一门感兴趣的课出发，你最想弄清哪个问题？",
        "把兴趣改写成可检验的预测，提前写下哪种观察会让你改变判断。",
        "哪些结果会使你重新考虑原来的解释？",
    ),
    Area(
        "协作沟通",
        "团队分工、冲突处理",
        r"社团|学生会|志愿|活动|组织",
        "如果活动临近而分工还不明确，你会先做什么？",
        "先确认共同目标、截止时间和阻碍，再把任务分给明确的负责人，约定检查节点。",
        "两位成员意见相反时，你会用什么办法做决定？",
    ),
    Area(
        "项目理解",
        "动机、个人贡献、结果边界",
        r"项目|实习经历|负责|课程设计|扫雷|建模",
        "选一件你参与过的事，你亲手解决了什么问题？",
        "用背景、自己的动作、验证依据和局限串起经历。团队的总体结果要和个人操作分开。",
        "怎样说明一个决定是你做的，以及它是否有效？",
    ),
    Area(
        "学习经历",
        "课程作业、解决问题的方法",
        r"课程|作业|学习经历",
        "最近学会的一件小事是什么？",
        "回想一次具体困难，讲清最初的想法、改变的步骤和判断进步的依据。日常学习也可以作为素材。",
        "如果教同学完成这件事，你会先讲哪一步？",
    ),
    Area(
        "表达能力",
        "结构化表达、结论边界",
        r"表达|自我介绍|说不清|紧张",
        "能用一个具体例子说明你想让面试官记住的特点吗？",
        "先讲一句结论，再给一个能被核对的例子，最后说清它说明了什么、不能说明什么。",
        "怎样用三句话介绍一项你想继续学习的技能？",
    ),
    Area(
        "应变能力",
        "澄清条件、拆解陌生问题",
        r"应变|陌生|不会|临场",
        "遇到一道没见过的问题，你会先确认什么？",
        "先说已知与未知，再确认一个关键条件，提出可以验证的第一步。",
        "如果缺少一项重要信息，你会怎样继续分析？",
    ),
]
CATALOG = {a.name: a for a in AREAS}
NLL_QUESTIONS = [
    CATALOG["概率统计"].intro,
    "为什么给真实动作分配的概率越高，负对数似然就越小？",
    "假设两个模型给同一个实际动作的概率是 0.8 和 0.2，哪个预测得更好？",
    "假设多次观测相互独立，该怎样把对应的概率合成联合似然？",
]
NLL_POINTS = ["NLL 用途", "对数变换", "单次预测概率", "联合似然"]
NLL_LESSONS = [
    "比较同一批观测时，给实际结果分配的概率越大，负对数损失越小。比较不同规模样本时要注意是否取平均。",
    "正数的对数随原数增大而增大，取负号后方向反转。对数还把连乘变成求和，便于计算。",
    "只看一次真实动作时，比较两个模型给这个动作的概率。0.8 比 0.2 大，但这不足以评价整个模型。",
    "独立事件同时发生时概率相乘。两次概率各为 0.8 时，直接相加超过 1，而乘积是 0.64。有依赖时需使用条件概率。",
]


def make_map(role, background="", project="", jd="", scene="", worry=""):
    sources = [
        ("岗位要求", jd),
        ("个人经历", project),
        ("目标方向", role + " " + scene),
        ("专业背景", background),
        ("个人担心", worry),
    ]
    result = {}
    context = sql_context(role, jd)
    for a in AREAS:
        for source, text in sources:
            if (
                a.name == "数据库查询"
                and context != "backend"
                and not re.search("索引|事务|查询接口|数据库", text)
            ):
                continue
            if a.name == "项目理解" and source != "个人经历":
                continue
            if a.name == "项目理解" and re.search("没有项目|无项目|没做过", text):
                continue
            hit = re.search(a.pattern, text, re.I)
            if (
                hit
                and a.name == "数据分析"
                and context in ("backend", "engineering", "algorithm")
                and hit[0].lower() == "sql"
            ):
                continue
            if hit:
                result[a.name] = f"{source}提到「{hit[0]}」"
                break
    if "学习经历" not in result and "项目理解" not in result:
        result["学习经历"] = "常见可能性"
    result.setdefault("表达能力", "常见可能性")
    result.setdefault("应变能力", "常见可能性")
    if project.strip() and re.search("个人贡献|自己.{0,8}(?:写|负责|贡献)|分工", worry):
        result.setdefault("项目理解", "个人担心 · 分工与贡献")
    order = preferred_areas(worry)
    return dict(
        sorted(
            result.items(),
            key=lambda item: order.index(item[0]) if item[0] in order else len(order),
        )
    )


def preferred_areas(worry):
    preferences = {
        "项目理解": "个人贡献|自己.{0,8}(?:写|负责|贡献)|分工",
        "数据库查询": "索引|数据库|SQL",
        "缓存排查": "缓存",
        "表达能力": "自我介绍|表达",
        "工程排错": "排错|排障",
    }
    ranked = []
    for area, pattern in preferences.items():
        hit = re.search(pattern, worry, re.I)
        if hit:
            first = re.search(
                r"(?:优先|先练|先学|先看|先问)[^，。；]{0,18}(?:" + pattern + ")",
                worry,
                re.I,
            )
            ranked.append((not first, hit.start(), area))
    return [area for _, _, area in sorted(ranked)]


def stages(scene, areas):
    rows = [("自我介绍", "了解背景和动机", "一分钟开场")]
    if "项目理解" in areas:
        rows.append(("经历深挖", "核实决策和分工", "选一个自己的操作和一条证据"))
    else:
        rows.append(("学习经历", "了解解决问题的方法", "一份作业或一次自学经历"))
    if "科研思维" in areas:
        rows.append(("研究交流", "了解兴趣和论证能力", "想研究的问题、假设与验证办法"))
    if "协作沟通" in areas:
        rows.append(("协作情境", "了解如何与人配合", "一次分工或意见不合的经历"))
    topics = [
        name
        for name in areas
        if name
        not in (
            "项目理解",
            "表达能力",
            "应变能力",
            "学习经历",
            "协作沟通",
            "科研思维",
            "编程基础",
        )
    ]
    if topics or scene in ("实习", "保研", "科研"):
        rows.append(
            (
                "专业知识",
                "检查概念与原理",
                "、".join(topics) or "挑一个学过的课程概念，尝试举例",
            )
        )
    if "编程基础" in areas:
        rows.append(("编程考察", "观察解决问题的过程", "数据结构、算法和边界用例"))
    return rows + [
        ("开放性问题", "观察如何应对陌生任务", "练习先问清条件再拆解"),
        ("反问", "了解真实兴趣", "准备一个关于工作或学习内容的问题"),
    ]


def next_probe(c):
    """先覆盖两个方向，再回到有疑问的点。每个方向至多四题。"""
    trail = c.probes
    counts = {a: sum(p["area"] == a for p in trail) for a in c.areas}

    def needs_more(area):
        previous = [p for p in trail if p["area"] == area]
        return len(previous) < 4 and not (
            len(previous) >= 2 and all(p["stuck"] for p in previous[-2:])
        )

    pool = [a for a in counts if needs_more(a)]
    if not pool:
        return None
    last = trail[-1] if trail else None
    gaps = disclosed(c.history[-1:])
    prior_gaps = {p.get("gap") for p in trail}
    gap = next(
        (
            row["topic"]
            for row in gaps
            if row["topic"] not in prior_gaps and GAP_AREAS.get(row["topic"]) in pool
        ),
        None,
    )
    follow = GAP_AREAS.get(gap)
    fresh = [a for a in pool if not counts[a]]
    consecutive = bool(
        len(trail) >= 2
        and all(
            p["reason"] in (UNKNOWN, "知识空白", "知识遗忘") and p["stuck"]
            for p in trail[-2:]
        )
    )
    if follow:
        area = follow
    elif fresh and (
        not trail
        or len(trail) < 2
        and not last["stuck"]
        or consecutive
        or c.signals.get(len(c.history)) == "switch"
    ):
        area = fresh[0]
    elif (
        last
        and last["area"] in pool
        and not consecutive
        and (len(trail) > 2 or last["stuck"])
    ):
        area = last["area"]
    else:
        area = next(
            (
                a
                for a in pool
                if counts[a] and counts[a] < 4 and (not last or last["area"] != a)
            ),
            fresh[0] if fresh else pool[0],
        )
    depth = counts[area]
    a = CATALOG[area]
    topic = a.points.split("、")[0]
    prior = next((p for p in reversed(trail) if p["area"] == area), None)
    base = [
        a.intro,
        f"在{area}中，能用一个例子说明{topic}为什么重要吗？",
        f"先从最简单的情况看，你会怎样向同学解释{topic}？",
        f"关于{topic}，你能想到哪种情况需要换一种做法吗？",
    ]
    if prior:
        context = f"回到第{prior['turn']}题，"
        prompts = {
            "表达困难": "能用一件小事说明你的想法吗？",
            "问题理解偏差": f"换个角度，如果只关注{topic}，你会先弄清什么？",
            "知识遗忘": f"看到「{topic}」这个关键词，你想起了什么例子？",
            "概念误解": "在什么情况下，原来的判断可能不成立？",
            "理解不深入": "能从第一步开始解释其中的原因吗？",
            "知识空白": f"从日常生活出发，你在哪里遇到过类似{topic}的情况？",
        }
        if prior["reason"] in prompts:
            base[depth] = context + prompts[prior["reason"]]
        elif prior["stuck"]:
            base[depth] = context + "题目里哪一个词或条件需要先说清楚？"
        elif prior["shown"]:
            base[depth] = context + "如果条件发生变化，你的结论还成立吗？"
    if area == "概率统计":
        base = NLL_QUESTIONS
        asked = {p["depth"] for p in trail if p["area"] == area}
        order = [0, 1, 2, 3]
        if prior and (prior["stuck"] or 2 in asked):
            order = [0, 2, 3, 1]
        depth = next(d for d in order if d not in asked)
    q = base[depth]
    if gap:
        q = (
            "如果查询的数据量变大，你会先观察什么来判断查询是否变慢？"
            if gap == INDEX
            else "怎样确认同一次查询的结果来自缓存还是数据库？"
        )
    if q in {t["question"] for t in c.history}:
        q = f"关于{area}，" + q
    return dict(
        area=area,
        depth=depth,
        point=gap or (NLL_POINTS[depth] if area == "概率统计" else area),
        gap=gap,
        example=q,
    )


def on_topic(probe, question):
    """联网问题至少要包含目标领域或示例情境的线索。"""
    area = CATALOG[probe["area"]]
    if area.name == "概率统计":
        patterns = (
            r"NLL|负对数似然",
            r"对数|log",
            r"概率|预测得更好",
            r"联合似然|相互独立|独立观测",
        )
        return bool(re.search(patterns[probe["depth"]], question, re.I))
    if re.search(area.pattern, question, re.I) or area.name in question:
        return True
    anchors = area.points.split("、") + re.findall(r"[一-龥]{2,}", area.intro)
    return any(
        word[i : i + 2] in question
        and word[i : i + 2]
        not in {
            "如果",
            "怎么",
            "什么",
            "可以",
            "如何",
            "怎样",
            "一个",
            "你的",
            "哪些",
            "你会",
            "时候",
            "能用",
        }
        for word in anchors
        for i in range(len(word) - 1)
    )


def record(c, answer):
    if c.areas:
        for row in disclosed(c.history[-1:]):
            if row["topic"] in GAP_AREAS:
                c.areas.setdefault(GAP_AREAS[row["topic"]], "来自本场回答")
    probe = c.active_probe
    if not probe:
        return
    depth = probe["depth"]
    stuck = blocked(answer)
    reason = UNKNOWN
    shown = False
    if probe["area"] == "概率统计" and c.question == probe["example"] and not stuck:
        if (
            depth == 3
            and re.search("相加|加起来|求和", answer)
            and not re.search("对数|不|没|无须|避免|别|相乘|连乘|乘起来|错误", answer)
        ):
            reason = "概念误解"
        elif depth == 2 and re.fullmatch(
            r"(?:概率是)?0\.8\s*(?:的那个|那个|更好|的)?[。！ ]*", answer.strip()
        ):
            shown = True
        elif (
            depth == 0
            and "比较" in answer
            and ("越小越好" in answer or "越低越好" in answer)
            and not re.search("不(?!同)|没|？|越大|越高", answer)
        ):
            shown = True
        elif (
            depth == 3
            and re.search("相乘|连乘|乘起来", answer)
            and not re.search("不|没|？|相加|求和|加起来|错误", answer)
        ):
            shown = True
    c.probes.append(
        dict(**probe, turn=len(c.history), reason=reason, shown=shown, stuck=stuck)
    )
    c.active_probe = None


def status(p):
    if p["shown"]:
        return "已展示基本理解"
    if p["reason"] == UNKNOWN:
        return "待确认"
    return p["reason"] + (" · 本人确认" if p.get("confirmed") else " · 待确认")


def map_evidence(c):
    evidence = list(observations(c.history))
    rows = findings(c.report) if c.report else disclosed(c.history, c.corrections)
    for row in rows:
        if row.get("disclosed"):
            evidence.append(
                (row["turn"], row["topic"] or row["weakness"], "自述有困难")
            )
        elif row["weakness"] and row["weakness"] != UNKNOWN and not row.get("cause"):
            evidence.append(
                (row["turn"], row["topic"] or row["weakness"], "复盘建议练习")
            )
    return sorted(evidence)


def tasks(c):
    ranked = []
    if c.report:
        rows = [item["row"] for item in c.report["priorities"]]
    else:
        rows = disclosed(c.history, c.corrections)
    for row in rows:
        if row.get("cause"):
            continue
        ranked.append(
            dict(
                title=row["topic"] or row["weakness"],
                turn=row["turn"],
                reason="用户自述" if row.get("disclosed") else "复盘建议",
                action="专项练习",
                minutes=15,
                step=row["analysis"] or row["weakness"],
                evidence=row["quote"] if row.get("disclosed") else "",
                lesson=row["knowledge"] or row["template"] or row["analysis"],
                test=row["exercise"] or c.history[row["turn"] - 1]["question"],
            )
        )
    result = []
    if c.history and (blocked(c.history[0]["answer"]) or 1 in c.corrections):
        reason = CAUSES.get(c.reasons.get(1), UNKNOWN)
        action, minutes, step = STUDY[reason]
        result.append(
            dict(
                title="自我介绍",
                action=action,
                minutes=minutes,
                step=step,
                lesson="用三句话介绍正在学什么、自己做过的一件小事、还想了解什么。暂时没有方向也可以说出一个兴趣。",
                test="新同学想认识你，你会怎样用一分钟介绍自己？",
                turn=1,
                reason=reason,
            )
        )
    for p in c.probes:
        if (
            any(t["turn"] == p["turn"] for t in ranked)
            or p["shown"]
            or (p["reason"] == UNKNOWN and not p["stuck"] and not p.get("confirmed"))
        ):
            continue
        a = CATALOG[p["area"]]
        title = p["point"]
        action, minutes, step = STUDY[p["reason"]]
        lesson = a.lesson
        test = a.test
        if a.name == "概率统计":
            lesson = NLL_LESSONS[p["depth"]]
            test = [
                "在同一批测试数据上，平均 NLL 分别为 0.3 和 0.6，哪个更好？",
                "为什么最大化似然与最小化负对数似然等价？",
                "给真实结果分配 0.7 和 0.3 的模型，单看这次结果哪个更好？",
                a.test,
            ][p["depth"]]
        result.append(
            dict(
                title=title,
                action=action,
                minutes=minutes,
                step=step,
                lesson=lesson,
                test=test,
                turn=p["turn"],
                reason=p["reason"],
            )
        )
    result.sort(
        key=lambda t: (
            t["turn"] not in c.reasons or t["reason"] == UNKNOWN,
            t["reason"] == UNKNOWN,
        )
    )
    unique = {}
    if c.report:
        for item in c.report["priorities"]:
            r = item["row"]
            if r.get("cause") and not any(t["turn"] == r["turn"] for t in result):
                cause = CAUSES.get(r["cause"], UNKNOWN)
                action, minutes, step = STUDY[cause]
                result.append(
                    dict(
                        title=f"第 {r['turn']} 题",
                        turn=r["turn"],
                        reason=cause,
                        action=action,
                        minutes=minutes,
                        step=step,
                        lesson=r["template"],
                        test=r["exercise"],
                    )
                )
    for task in ranked + result:
        unique.setdefault((task["title"], task["reason"]), task)
    result = list(unique.values())
    if c.report:
        order = [item["row"]["turn"] for item in c.report["priorities"]]
        result.sort(
            key=lambda t: order.index(t["turn"]) if t["turn"] in order else len(order)
        )
    if not result:
        area = CATALOG[next(iter(c.areas))]
        result.append(
            dict(
                title=area.name,
                action="自主预习" if not c.probes else "迁移练习",
                minutes=10,
                step="合上讲解，试着用自己的例子说一遍。",
                lesson=area.lesson,
                test=area.test,
                turn=None,
                reason=UNKNOWN,
            )
        )
    for task in result:
        identity = "\n".join((task["title"], task["reason"], task["test"]))
        task["id"] = (task["turn"], sha256(identity.encode()).hexdigest()[:16])
    return result
