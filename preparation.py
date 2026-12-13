"""可离线使用的面试准备卡。匹配方向，不推断经历或能力。"""

import re
import streamlit as st
from interviewer import has_content
from coaching import EXAMPLES
from voice_input import dictation
from planning import extract, recommend
from resume_input import parse_resume, MAX_UPLOAD_BYTES
from interviewer import MAX_ANSWER
from interview_session import Interview
from supervision import Supervisor

# 关键词、主题、讲解、练习、核对要点
TOPICS = [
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


def plan(role, background, project, first, days, jd=""):
    found = []
    for pattern, *card in TOPICS:
        for source, value in (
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
    project_card = (
        (PROJECT, "练习讲清项目分工")
        if project.strip()
        else (COURSE, "用课程经历替代实习案例")
    )
    found.sort(key=lambda pair: not pair[1].startswith("岗位要求"))
    core = found[:2] or [(ROLE, "先从岗位要求中选出准备重点")]
    cards = [opening, *core, project_card] if first else [*core, project_card, opening]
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
    monitor = active_voice and state.get("plan_monitor", True)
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
    )
    state.pending = "question"


def guide():
    state = st.session_state
    st.title("我的面试准备方案", anchor=False)
    st.caption("填写岗位或导入脱敏简历。生成方案不调用模型。编辑信息后请重新生成。")
    previous = state.get("prep_profile", ("", "", "", True, 3))
    with st.container(border=True):
        targets = {
            "prep_role": ("目标岗位", 80),
            "prep_background": ("年级与专业", 80),
            "prep_project": ("项目、科研或实习", MAX_ANSWER),
            "prep_jd": ("岗位要求", 1200),
            "prep_resume": ("简历", 8000),
        }
        for key, value in zip(targets, previous[:3]):
            state.setdefault(key, value)
        state.setdefault("prep_jd", state.get("prep_jd_snapshot", ""))
        with st.expander("语音填写准备信息"):
            dictation("prep", targets)
        role = st.text_input("目标岗位", key="prep_role", max_chars=80)
        background = st.text_input(
            "年级与专业（选填）", key="prep_background", max_chars=80
        )
        project = st.text_area(
            "项目、科研或实习经历（选填）", key="prep_project", max_chars=600
        )
        jd = st.text_area("岗位要求 JD（选填）", key="prep_jd", max_chars=1200)
        with st.expander("从简历提取信息"):
            raw = st.text_area("粘贴脱敏简历", key="prep_resume", max_chars=8000)
            doc = st.file_uploader("或上传 Word 简历", type=["docx"], key="prep_file")
            st.caption("自动识别目标岗位、年级、专业和项目线索，手填信息优先。")
        experience = st.radio(
            "面试经验",
            ["还没面试过", "参加过一两次", "参加过多次"],
            horizontal=True,
            index=state.get("prep_experience", 0),
        )
        first = experience == "还没面试过"
        days = st.number_input("还有几天面试（今天面试填 1）", 1, 365, previous[4])
        submit = st.button("生成准备指南", type="primary")
    if submit:
        try:
            if doc and doc.size > MAX_UPLOAD_BYTES:
                raise ValueError("Word 文档不能超过 2 MiB。")
            resume = (
                parse_resume(raw, doc.getvalue() if doc else None)
                if raw.strip() or doc
                else ""
            )
        except ValueError as exc:
            st.error(str(exc))
            return
        auto_role, auto_bg, auto_project = extract(resume)
        role, background, project = (
            role.strip() or auto_role,
            background.strip() or auto_bg,
            project.strip() or auto_project,
        )
        if not has_content(role):
            st.error("请填写目标岗位。")
            return
        state.prep_experience = ["还没面试过", "参加过一两次", "参加过多次"].index(
            experience
        )
        state.prep_profile = (role.strip(), background, project, first, days)
        state.prep_jd_snapshot = jd.strip()
        state.prep_material = (
            resume
            or "；".join(filter(None, [background, project]))
            or "未提供个人经历，请从课程和岗位基础切入，不假定项目经验。"
        )
        state.prep_cards = plan(role, background, project, first, days, jd)
        state.prep_plan = recommend(
            state.prep_profile,
            jd,
            [c[0][0] for c in state.prep_cards],
            state.prep_experience,
        )
        state.prep_version = state.get("prep_version", 0) + 1
        state.pop("prep_active", None)
    if "prep_profile" not in state:
        return
    role, background, project, first, days = state.prep_profile
    rec = state.prep_plan
    st.subheader("推荐方案", anchor=False)
    st.text(f"{role} · {background or '年级专业未填'} · {days} 天")
    for title, key in (
        ("可能的面试流程", "flow"),
        ("考察范围", "scope"),
        ("材料清单", "materials"),
        ("准备优先级", "schedule"),
    ):
        st.markdown(f"**{title}**")
        st.text(rec[key])
    st.markdown("**推荐训练**")
    st.text(f"{rec['style']} · {rec['level']} · {rec['minutes']} 分钟")
    st.text(rec["focus"])
    with st.expander("核对本场材料与训练方式"):
        st.text(state.prep_material)
        st.radio(
            "输入方式", ["语音面试", "文字面试"], key="plan_input", horizontal=True
        )
        st.checkbox("语音双模型监督", value=True, key="plan_monitor")
    st.caption(
        "开始后按生成时的方案训练。追问会把上方材料交给 DeepSeek。默认语音监督会发送未提交转写片段，可能计费。"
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
            saved = any(c["topic"] == topic for c in cards)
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
