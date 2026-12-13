"""可离线使用的面试准备卡。匹配方向，不推断经历或能力。"""

import re
import streamlit as st
import deepseek_api as api
import demo_limits
from exploration import CATALOG, GENERAL, NO_RESUME, make_map, stages, preferred_areas
from diagnostics import GUIDES, INDEX, CACHE
from coaching import EXAMPLES
from voice_input import dictation
from interviewer import has_content
from planning import extract, recommend, sql_context
from resume_input import parse_resume, MAX_UPLOAD_BYTES
from interview_session import Interview
from supervision import Supervisor

# 关键词、主题、讲解、练习、核对要点
TOPICS = [
    (
        "索引|数据库查询|查询接口",
        INDEX,
        GUIDES[INDEX][2],
        GUIDES[INDEX][3],
        "说出筛选条件、执行计划和对照方法，区分计划与实测结果。",
    ),
    (
        "缓存|redis",
        CACHE,
        GUIDES[CACHE][2],
        GUIDES[CACHE][3],
        "先定位缓存层，再核对命中证据。",
    ),
    (
        "nll|似然|概率模型",
        "负对数似然",
        "给真实观察到的行为分配的概率越低，负对数惩罚越大。比较时应使用相同的留出样本和归一化方式。",
        "为什么用 NLL 评价模型？只比较训练集够吗？",
        "说明观察事件、预测概率和留出集，并举一个高置信度预测出错的例子。",
    ),
    (
        "算法|机器学习|深度学习|分类|人工智能|机器视觉|\\bai\\b",
        "验证模型效果",
        "训练集用于拟合，验证集用于选方案，测试集留到最后评估。数据泄漏可能让效果虚高。",
        "如果模型分数提高了，你怎么排除数据泄漏或其他改动的影响？",
        "交代数据划分、固定的条件和单一变量对照。没有做过的实验请说成计划。",
    ),
    (
        "产品|运营|用户研究|增长",
        "验证用户需求",
        "从最近一次真实行为问起，了解用户如何解决问题、付出了什么成本，再验证对方是否愿意尝试新方案。",
        "怎样判断用户真的需要这个功能？",
        "区分口头意愿和实际使用，用一个可观察行为检验假设。",
    ),
    (
        "数据分析|sql|统计|商业分析",
        "指标口径",
        "先明确统计对象、时间窗口和去重规则，再比较分组结果。总体变化可能只来自人群比例变化。",
        "转化率下降了，你会先查什么？",
        "说清分子分母，检查埋点和数据完整性，再按渠道或人群拆解。",
    ),
    (
        "后端|开发|前端|工程师|python|java|软件",
        "工程排错与验证",
        "先稳定复现，再缩小问题范围。修复后用原始失败用例和相关回归用例验证。",
        "讲一次定位故障的过程。如何证明修复有效？",
        "描述触发条件、排除的假设、关键证据和回归测试。",
    ),
    (
        "科研|研究助理|实验室|论文|保研",
        "研究假设与对照",
        "把研究问题改成可被数据否定的预测，并找一个能解释同一现象的替代假设。",
        "哪一种结果会让你放弃原来的解释？",
        "给出预测、可测量的变量以及能区分两种解释的对照。",
    ),
    (
        "设计|交互|视觉|ux|ui",
        "设计决策",
        "从用户任务和限制条件出发，说明舍弃过哪些方案，用完成率或错误率验证设计。",
        "如果只能改一个交互细节，你会怎么选？",
        "说清障碍、方案取舍及可观察的验证指标。",
    ),
]
UNFAMILIAR = (
    "拆解陌生问题",
    "先说能确定的条件，再说不确定的地方，最后提出验证方法。",
    "遇到完全陌生的任务，你会先问什么？",
    "有没有说清为什么要问这个条件？",
)
INTRO = (
    "一分钟自我介绍",
    "用一句话说清目标岗位，选一段相关课程或实践经历，最后说明它与岗位的联系。",
    "请用一分钟介绍你自己，为什么想做这个岗位？",
    "有没有具体行动？听完能否说出你与岗位的一个匹配点？",
)
PROJECT = (
    "个人贡献与证据",
    "按背景、任务、行动、结果组织回答。优先说自己做的决定，再交代团队结果和无法确定的部分。",
    "选一个项目，哪一步由你独立完成？你怎么知道它有用？",
    "圈出个人行动、证据和局限。没有测量就说明情况，不补造数字。",
)
COURSE = (
    "从课程里找经历",
    "没有实习也可以讲一次作业、比赛或社团任务。找一个遇到困难后改变做法的具体时刻。",
    "最近哪次作业让你改变了原来的做法？",
    "说明遇到的困难、两种做法的差异和验证办法。",
)
ROLE = (
    "拆解岗位要求",
    "把岗位描述里的动词抄下来，每个动词配一件能证明你做过类似工作的事。缺少证据的项目列为学习目标。",
    "你最能胜任哪项工作？还需要补什么？",
    "给出岗位要求、已有证据和下一步练习。",
)


def plan(role, background, project, first, days, jd="", worry=""):
    found = []
    context = sql_context(role, jd)
    preferences = preferred_areas(worry)
    for pattern, *card in TOPICS:
        if card[0] == INDEX and context == "backend":
            pattern += "|SQL"
        if card[0] == "指标口径" and context in ("backend", "engineering", "algorithm"):
            pattern = "数据分析|商业分析|转化率"
        for source, value in (
            ("个人担心", worry),
            ("岗位要求", jd),
            ("目标岗位", role),
            ("项目", project),
            ("专业背景", background),
        ):
            match = re.search(pattern, value, re.I)
            if match:
                found.append((card, f"{source}中提到了「{match[0]}」"))
                break
    opening = (INTRO, "先准备开场，再进入追问")
    exploratory = role == GENERAL or role.endswith("面试探索")
    if exploratory:
        opening = (
            (
                INTRO[0],
                "说说正在学什么、尝试过的一件小事和想继续探索的方向。",
                "你希望新同学先了解你哪一面？",
                "有一个具体例子吗？能分清做过的事和将来的打算吗？",
            ),
            "从熟悉的事情说起",
        )
    project_card = (
        (PROJECT, "练习讲清项目分工")
        if project.strip()
        else (COURSE, "用课程经历替代实习案例")
    )
    topic_area = {
        INDEX: "数据库查询",
        CACHE: "缓存排查",
        INTRO[0]: "表达能力",
        PROJECT[0]: "项目理解",
        COURSE[0]: "项目理解",
        "工程排错与验证": "工程排错",
    }

    def order(pair):
        area = topic_area.get(pair[0][0])
        return preferences.index(area) if area in preferences else len(preferences)

    found.sort(key=lambda pair: (order(pair), not pair[1].startswith("岗位要求")))
    core = found[:2] or [(ROLE, "先从岗位要求中选出准备重点")]
    if exploratory and not found:
        core = [(UNFAMILIAR, "没有目标岗位也能练习")]
    cards = [opening, *core, project_card] if first else [*core, project_card, opening]
    cards.sort(key=order)
    return cards[: 2 if days == 1 else 3 if days <= 3 else 4]


def edit_plan():
    state = st.session_state
    state.section = ""
    state[f"position_{state.round_id}"] = state.prep_plan["role"]
    state[f"style_{state.round_id}"] = state.prep_plan["style"]
    state[f"resume_{state.round_id}"] = state.prep_material


def launch_plan(version):
    state = st.session_state
    if version != state.prep_version or state.interview or state.section != "新手引导":
        return
    plan = state.prep_plan
    state.round_id += 1
    state.attempt = 0
    state.section = ""
    state.interview_error = ""
    state.leaving = False
    active_voice = state.get("plan_input") != "文字面试"
    local = state.get("local_plan", False)
    monitor = active_voice and not local and state.get("plan_monitor", True)
    state.supervisor = Supervisor() if monitor else None
    state.interview = Interview(
        plan["role"],
        state.prep_material,
        coach=plan["style"] == "教练模式",
        text_mode=not active_voice,
        monitor=monitor,
        focus=plan["focus"],
        level=plan["level"],
        minutes=plan["minutes"],
        days=plan["days"],
        areas=plan["areas"],
        local=local,
        guided=True,
    )
    state.pending = "question"


QUESTIONS = [
    ("background", "你现在大几，学什么专业？", "例如，大二，计算机科学", 80),
    (
        "scene",
        "你准备参加什么类型的面试？",
        ["实习", "科研", "保研", "社团", "其他"],
        0,
    ),
    ("role", "有没有具体的目标岗位或方向？", "例如，算法实习生", 80),
    (
        "experience",
        "之前参加过面试吗？",
        ["还没面试过", "参加过一两次", "参加过多次"],
        0,
    ),
    ("project", "做过哪些项目、课程作业或实验？", "没有项目也可以讲一次自学经历", 600),
    ("days", "距离面试还有多久？", "填写剩余天数，今天填 1", 0),
    ("worry", "你目前最担心什么？", "例如，听不懂术语、说不清自己的贡献", 160),
]


def move(step, skip=False):
    state = st.session_state
    if state.get("guide_step", 0) != step or state.section != "新手引导":
        return
    profile = state.guide_answers
    field = QUESTIONS[step][0]
    value = state.get("entry_" + field) or ""
    if isinstance(value, str) and not has_content(value):
        value = ""
    profile[field] = "" if skip else value
    if field == "role":
        profile["jd"] = state.get("entry_jd", "").strip()
    step += 1
    while step < len(QUESTIONS) and QUESTIONS[step][0] in state.get("auto_fields", []):
        step += 1
    state.guide_step = step
    state.pop("prep_plan", None)


def import_material():
    state = st.session_state
    doc = state.get("entry_doc")
    try:
        if doc and doc.size > MAX_UPLOAD_BYTES:
            raise ValueError("Word 文档不能超过 2 MiB。")
        resume = parse_resume(
            state.get("entry_resume", ""), doc.getvalue() if doc else None
        )
    except ValueError as exc:
        state.guide_error = str(exc)
        return
    profile = state.guide_answers
    # 换简历时只清理上次自动提取且未经修改的值。
    if profile.get("resume"):
        previous = extract(profile["resume"])
        for field, old in zip(("role", "background", "project"), previous):
            if old and profile.get(field) == old:
                profile.pop(field)
                state.pop("entry_" + field, None)
    profile["resume"] = resume
    state.auto_fields = []
    for field, value in zip(("role", "background", "project"), extract(resume)):
        if has_content(value):
            profile[field] = value
            state.auto_fields.append(field)
            state.pop("entry_" + field, None)
    profile["jd"] = state.get("entry_import_jd", "")
    state.guide_step = int("background" in state.auto_fields)
    state.pop("prep_plan", None)


def set_step(step):
    state = st.session_state
    state.auto_fields = []
    if step == len(QUESTIONS):
        # 从第一步明确选择全部跳过，避免旧材料进入新方案及后续请求。
        state.guide_answers = {}
    state.guide_step = step
    state.pop("prep_plan", None)


def wizard(step, profile):
    state = st.session_state
    field, question, options, limit = QUESTIONS[step]
    st.title("先认识一下你", anchor=False)
    st.progress(step / 7, text=f"第 {step + 1} 步，共 7 步 · 每步都可以跳过")
    with st.container(border=True):
        st.subheader(question, anchor=False)
        key = "entry_" + field
        if isinstance(options, list):
            prior = profile.get(field)
            st.radio(
                question,
                options,
                index=options.index(prior) if prior in options else None,
                key=key,
                label_visibility="collapsed",
            )
        elif field == "days":
            st.number_input(
                "剩余天数（今天填 1）",
                1,
                365,
                value=profile.get(field) or None,
                key=key,
            )
        else:
            state.setdefault(key, profile.get(field, ""))
            targets = {key: (field_label(field), limit)}
            if field == "role":
                state.setdefault("entry_jd", profile.get("jd", ""))
                targets["entry_jd"] = ("岗位要求", 1200)
            dictation("intro_" + field, targets)
            st.text_area(
                question,
                max_chars=limit,
                key=key,
                placeholder=options,
                height=95,
                label_visibility="collapsed",
            )
            if field == "role":
                with st.expander("有岗位要求？可粘贴 JD"):
                    st.text_area("岗位要求", max_chars=1200, key="entry_jd")
        with st.container(horizontal=True):
            st.button(
                "下一步" if step < 6 else "生成准备指南",
                key=f"next_{step}",
                type="primary",
                on_click=move,
                args=(step,),
            )
            st.button(
                "我还不清楚", key=f"skip_{step}", on_click=move, args=(step, True)
            )
            if step:
                st.button(
                    "上一步", key=f"back_{step}", on_click=set_step, args=(step - 1,)
                )
    if step == 0:
        with st.expander("已有简历？导入后跳过已知问题"):
            dictation(
                "intro_resume",
                {"entry_resume": ("简历", 8000), "entry_import_jd": ("岗位要求", 1200)},
            )
            st.text_area("粘贴脱敏简历", key="entry_resume", max_chars=8000)
            st.file_uploader("或上传 Word 简历", type=["docx"], key="entry_doc")
            st.text_area("岗位要求（选填）", key="entry_import_jd", max_chars=1200)
            st.button("提取简历信息", on_click=import_material)
        if state.get("guide_error"):
            st.error(state.pop("guide_error"))
        st.button("暂时都不确定，直接看看面试流程", on_click=set_step, args=(7,))
    st.caption("不需要简历或项目。引导不调用模型，请只填写脱敏信息。")


def field_label(field):
    return {
        "role": "目标岗位",
        "worry": "最担心的问题",
        "project": "项目或作业",
        "background": "年级与专业",
    }[field]


def build_plan(profile):
    state = st.session_state
    scene = profile.get("scene") or ""
    role = profile.get("role", "").strip() or (scene + "面试探索" if scene else GENERAL)
    background = profile.get("background", "").strip()
    project = profile.get("project", "").strip()
    if project in ("没有", "无", "没有项目", "无项目", "没做过", "暂无"):
        project = ""
    jd = profile.get("jd", "")
    worry = profile.get("worry", "").strip()
    days = profile.get("days") or 7
    experience = profile.get("experience") or "还没面试过"
    first = experience == "还没面试过"
    state.prep_profile = (role, background, project, first, days)
    resume = profile.get("resume", "")
    extra = [x for x in (background, project) if x and x not in resume]
    state.prep_material = "；".join(filter(None, [resume, *extra])) or NO_RESUME
    state.prep_cards = plan(role, background, project, first, days, jd, worry)
    rec = recommend(
        state.prep_profile,
        jd,
        [c[0][0] for c in state.prep_cards],
        QUESTIONS[3][2].index(experience),
    )
    rec["areas"] = make_map(
        role, background, project + " " + profile.get("resume", ""), jd, scene, worry
    )
    if not profile.get("role", "").strip():
        rec["materials"] = "准备一句开场、一件小事和一个想问的问题。可以不带简历。"
        rec["scope"] = (
            "先了解" + "、".join(rec["areas"]) + "，再从一次学习经历中练习解释原因。"
        )
        rec["focus"] = "、".join(rec["areas"]) + (
            "。岗位要求摘录 " + jd[:140] if jd else ""
        )
    rec["display_focus"] = rec["focus"]
    if scene:
        rec["focus"] += "。面试类型为" + scene + "。"
    if worry:
        rec["focus"] += "\n用户希望关注的问题\n" + worry
    state.prep_plan = rec
    state.prep_version = state.get("prep_version", 0) + 1
    state.pop("prep_active", None)


def guide():
    state = st.session_state
    profile = state.setdefault("guide_answers", {})
    step = state.setdefault("guide_step", 0)
    if step < 7:
        wizard(step, profile)
        return
    if "prep_plan" not in state:
        build_plan(profile)
    role, background, project, first, days = state.prep_profile
    rec = state.prep_plan
    st.title("第一次面试会发生什么？", anchor=False)
    st.text(
        " · ".join(
            filter(
                None,
                [role, background, f"{days} 天" if profile.get("days") else "日期待定"],
            )
        )
    )
    st.caption("以下是常见可能性，具体环节以实际通知为准。")
    st.table(
        [
            dict(环节=s, 面试官想了解=p, 可以准备=m)
            for s, p, m in stages(profile.get("scene"), rec["areas"])
        ]
    )
    if profile.get("jd"):
        st.markdown("**你提供的岗位要求**")
        st.text(profile["jd"])
    st.markdown("**容易忽略的细节**")
    st.write("• 简历里的术语可能被追问。试着用自己的话解释为什么用它。")
    st.write(
        "• 讲清自己做了什么。团队结果和个人贡献要分开说。"
        if project
        else "• 没有项目也可以讲作业或自学经历，说清遇到的困难和尝试。"
    )
    if "实验设计" in rec["areas"]:
        st.write("• 结果变好时，还要想想怎样排除其他变化的影响。")
    st.write("• 答不上来时，可以先复述题意，再说自己能确定的部分。")
    st.subheader("个人考察地图", anchor=False)
    st.table(
        [
            dict(方向=name, 可能涉及=CATALOG[name].points, 依据=source, 状态="尚未考察")
            for name, source in rec["areas"].items()
        ]
    )
    with st.expander("修改入门回答"):
        for i, (key, title, _, _) in enumerate(QUESTIONS):
            st.text(f"{title}  {profile.get(key) or '还不清楚'}")
            st.button("修改第" + str(i + 1) + "步", on_click=set_step, args=(i,))
    st.subheader("推荐方案", anchor=False)
    st.button("返回修改", on_click=set_step, args=(0,))
    for title, key in (
        ("考察范围", "scope"),
        ("材料清单", "materials"),
        ("准备优先级", "schedule"),
    ):
        st.markdown(f"**{title}**")
        st.text(
            rec[key]
            if key != "schedule" or profile.get("days")
            else "日期未定。先练一分钟开场，再选地图中最陌生的一项。"
        )
    st.markdown("**推荐训练**")
    st.text(f"{rec['style']} · {rec['level']} · {rec['minutes']} 分钟")
    st.text(rec["display_focus"])
    if profile.get("worry"):
        st.caption("你希望关注的问题")
        st.text(profile["worry"])
    available = not demo_limits.check_capacity(1) and bool(api.configured_key())
    st.checkbox(
        "使用本地探索题，不调用模型",
        value=not available,
        disabled=not available,
        key="local_plan",
    )
    with st.expander("核对本场材料与训练方式"):
        st.text(state.prep_material)
        st.radio(
            "输入方式", ["语音面试", "文字面试"], key="plan_input", horizontal=True
        )
        st.checkbox("语音双模型监督", value=True, key="plan_monitor")
    st.caption(
        "本地探索使用固定题目和规则，语音识别可能使用浏览器在线服务。"
        if state.local_plan
        else "追问会把上方材料交给 DeepSeek。默认语音监督会发送未提交转写片段，可能计费。"
    )
    st.button(
        "按照推荐方案开始训练",
        type="primary",
        key=f"launch_{state.prep_version}",
        on_click=launch_plan,
        args=(state.prep_version,),
    )
    st.subheader("分步练习", anchor=False)
    cards = state.setdefault("review_cards", [])
    for i, ((topic, knowledge, question, check), reason) in enumerate(state.prep_cards):
        with st.container(border=True):
            st.caption(f"{i + 1:02}  ·  {'优先' if i < 2 else '进阶'}  ·  {reason}")
            st.subheader(topic, anchor=False)
            with st.expander("查看讲解"):
                scene, steps = EXAMPLES[topic]
                st.markdown("**先看一个例子**")
                st.write(scene)
                st.markdown("**试着这样想**")
                st.write(steps)
                st.markdown("**面试官想听什么**")
                st.write(knowledge)
            saved = any(not c.get("superseded") and c["topic"] == topic for c in cards)
            with st.container(horizontal=True):
                if st.button("立即练习", key=f"practice_prep_{i}"):
                    state.prep_active = topic
                if st.button(
                    "已加入知识库" if saved else "加入知识库",
                    disabled=saved,
                    key=f"save_prep_{i}",
                ):
                    cards.append(
                        dict(
                            topic=topic,
                            knowledge="\n\n".join((knowledge, scene, steps)),
                            question=question,
                            exercise="",
                            weakness="",
                            template="",
                        )
                    )
                    st.rerun()
            if state.get("prep_active") == topic:
                st.write(question)
                field = f"warmup_{state.prep_version}_{i}"
                dictation(field, {field: ("试着回答", 600)})
                draft = st.text_area(
                    "试着回答", max_chars=600, key=f"warmup_{state.prep_version}_{i}"
                )
                if has_content(draft):
                    st.info("自查要点 · " + check)
    st.button(
        "带着目标岗位去模拟面试",
        on_click=edit_plan,
        help="先到首页编辑材料，使用常规 30 分钟面试。",
    )
