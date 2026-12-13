"""简历面试和单题练习共用会话额度。"""

import streamlit as st

import deepseek_api as api
import demo_limits
import interviewer
import interview_page
import preparation
from voice_input import dictation


STEPS = {"initial": "初答", "rewrite": "追问与重答", "complete": "对照复盘"}


def reset_round(practice=True):
    state = st.session_state
    for key in list(state):
        if key.startswith(
            (
                "draft_",
                "check_",
                "position_",
                "resume_",
                "word_",
                "reply_",
                "entry_",
                "learn_",
                "correct_",
            )
        ):
            del state[key]
    for key in (
        "guide_step",
        "guide_answers",
        "auto_fields",
        "guide_error",
        "prep_material",
        "prep_profile",
        "prep_plan",
        "prep_cards",
        "prep_jd_snapshot",
        "prep_active",
    ):
        state.pop(key, None)
    state.update(
        round_id=state.get("round_id", 0) + 1,
        practice=practice,
        section="",
        interview=None,
        saved_report=None,
        interview_error="",
        attempt=0,
        pending=False,
        leaving=False,
        stage="initial",
        first_answer="",
        revised_answer="",
        follow_up=None,
        comparison=None,
        online=False,
        service_error="",
        submitted=set(),
        error="",
    )


def submit(round_id, stage):
    state = st.session_state
    if round_id != state.round_id or stage != state.stage or stage in state.submitted:
        return
    answer = state[f"draft_{round_id}_{stage}"]
    try:
        interviewer.require_answer(answer)
    except ValueError as exc:
        state.error = str(exc)
        return

    state.error = ""
    state.service_error = ""
    if stage == "initial":
        state.online = state.get(f"draft_{round_id}_online", False)
    if interviewer.practice_prompt(answer):
        state.online = False
    state.submitted.add(stage)
    if stage == "initial":
        state.first_answer = answer
        state.follow_up = (
            online_result(stage)
            if state.online
            else interviewer.generate_follow_up(answer)
        )
        state.stage = "rewrite"
    else:
        state.revised_answer = answer
        state.comparison = (
            online_result(stage)
            if state.online
            else interviewer.compare_answers(state.first_answer, answer)
        )
        state.stage = "complete"


def online_result(stage):
    state = st.session_state
    used = state.get("requests_used", 0)
    try:
        if used >= api.SESSION_LIMIT:
            raise api.ServiceError("本次会话的联网次数已用完。")
        notice = demo_limits.reserve()
        if notice:
            raise api.ServiceError(notice)
        state.requests_used = used + 1
        if stage == "initial":
            return api.follow_up(state.first_answer)
        return api.review(
            state.first_answer, state.follow_up.question, state.revised_answer
        )
    except api.ServiceError as exc:
        state.service_error = str(exc)
    except Exception:
        # 数据格式、引文校验或意外异常均不得把原始响应写入页面。
        state.service_error = "模型回复未通过校验。"
    if stage == "initial":
        return interviewer.fallback_follow_up(state.first_answer)
    return interviewer.fallback_comparison()


def brand(mode):
    st.html(f"""
            <div class="brand">
              <svg viewBox="0 0 36 36" width="34" height="34" aria-hidden="true">
                <rect width="36" height="36" rx="11" fill="#106a59"/>
                <path d="M9 11h18v12H17l-5 4v-4H9z" fill="white"/>
                <path d="M13 15h10m-10 4h6" stroke="#106a59" stroke-width="1.8"/>
              </svg>Interviewer<span>{mode}</span>
            </div>""")


def navigate(key, practice):
    if st.session_state.get(key):
        reset_round(practice)


def open_library(section):
    if not st.session_state.interview:
        st.session_state.section = section


def set_leaving(value):
    st.session_state.leaving = value


def interview_home():
    interview_page.process_pending()
    current = st.session_state.interview
    section = st.session_state.section
    with st.container(horizontal=True, vertical_alignment="center"):
        brand("面试探索")
        if section:
            st.button("返回首页", on_click=open_library, args=("",))
        elif current and not current.finished:
            st.button(
                "结束面试",
                key="end_interview",
                on_click=interview_page.end_interview,
                args=(st.session_state.round_id,),
            )
        elif not current:
            for name in ("新手引导", "错题集", "知识库"):
                st.button(name, on_click=open_library, args=(name,))
            st.button(
                "单题练习",
                key="open_practice",
                on_click=navigate,
                args=("open_practice", True),
                help="无需简历，可离线使用",
            )
    if st.session_state.get("saved_report") and (not current or current.finished):
        if st.button("返回上场复盘"):
            st.session_state.interview = st.session_state.pop("saved_report")
            st.session_state.interview_error = ""
            st.session_state.round_id += 1
            st.session_state.leaving = False
            st.rerun()
    if section == "新手引导":
        preparation.guide()
    elif section:
        interview_page.library(section)
    elif current:
        interview_page.conversation()
        if current.finished:
            if current.history and not current.report:
                if st.session_state.leaving:
                    st.warning("确认放弃复盘？离开会清空本场对话，之后无法生成复盘。")
                    st.button("留下生成复盘", on_click=set_leaving, args=(False,))
                    st.button("确认放弃并返回首页", on_click=reset_round, args=(False,))
                else:
                    st.button(
                        "放弃复盘并返回首页",
                        type="tertiary",
                        on_click=set_leaving,
                        args=(True,),
                    )
            else:
                if current.report:
                    st.warning(
                        "返回首页会清空完整复盘和对话，请先下载。复习卡片会保留至本会话结束。"
                    )
                st.button(
                    "返回首页", on_click=reset_round, args=(False,), type="tertiary"
                )
    else:
        st.title("陪你迈出面试第一步。", anchor=False)
        st.write("不知道面试会问什么？从一次没有压力的练习开始，找到下一步的准备方向。")
        st.button(
            "开始我的第一次面试",
            type="primary",
            on_click=open_library,
            args=("新手引导",),
        )
        interview_page.setup_form()


def header(stage, available):
    mode = "DeepSeek" if st.session_state.online else "离线模拟"
    if stage == "initial" and available:
        mode = "可选 DeepSeek"
    with st.container(horizontal=True, vertical_alignment="center"):
        brand(mode)
        st.button("返回首页", on_click=reset_round, args=(False,), type="tertiary")
        st.button(
            "重新练习", on_click=reset_round, type="tertiary", icon=":material/refresh:"
        )

    current = list(STEPS).index(stage)
    items = []
    for index, name in enumerate(STEPS.values()):
        status = "active" if index == current else "past" if index < current else ""
        number = "✓" if index < current else str(index + 1)
        items.append(f'<li class="{status}"><b>{number}</b>{name}</li>')
    st.html('<ol class="steps">' + "".join(items) + "</ol>")
    st.title(interviewer.QUESTION, anchor=False)
    with st.expander("练习说明与隐私"):
        st.write(
            "先用自己的话回答，再结合一次追问完整重答。复盘时重点看个人行动、验证依据和结论边界。"
        )
        st.write(
            "只使用虚构或脱敏经历。语音识别可能使用浏览器在线服务。刷新或离开本轮会丢失进度。"
        )
        st.write(
            "默认离线。勾选联网后，初答和重答会分别提交给 DeepSeek，可能产生费用。"
        )


def answer_form(stage, available):
    initial = stage == "initial"
    label = "初答" if initial else "重答"
    round_id = st.session_state.round_id
    with st.container(border=True, key="answer"):
        st.subheader(f"你的{label}", anchor=False)
        if not initial:
            st.write("结合追问，重新完整回答原题。")
        field = f"draft_{round_id}_{stage}"
        dictation(field, {field: (label, interviewer.MAX_ANSWER)})
        st.text_area(
            f"你的{label}",
            key=f"draft_{round_id}_{stage}",
            height=180,
            max_chars=interviewer.MAX_ANSWER,
            label_visibility="collapsed",
            placeholder="从项目里遇到的一个具体问题讲起……"
            if initial
            else "在这里写下完整的第二版回答……",
        )
        if st.session_state.error:
            st.error(st.session_state.error)
        if initial and available:
            remaining = api.SESSION_LIMIT - st.session_state.get("requests_used", 0)
            if remaining >= 2:
                st.checkbox(
                    "本轮使用 DeepSeek 生成追问和复盘",
                    key=f"draft_{round_id}_online",
                    help="不勾选时，仅在本地处理。",
                )
                st.caption(f"联网会发送两版回答，可能计费 · 剩余 {remaining} 次")
            else:
                st.caption("本会话剩余请求不足一轮，仍可离线练习。")
        with st.container(horizontal=True, vertical_alignment="center"):
            if st.session_state.online:
                st.caption("提交后将把两版回答和追问发送给 DeepSeek。")
            st.button(
                f"提交{label}",
                key=f"submit_{round_id}_{stage}",
                type="primary",
                on_click=submit,
                args=(round_id, stage),
            )


def show_follow_up():
    follow_up = st.session_state.follow_up
    with st.container(border=True, key="followup"):
        st.caption("你的初答")
        # 回答与引文均作为纯文本展示，避免把用户内容解析成链接、图片或 HTML。
        st.text(st.session_state.first_answer)
        st.divider()
        if follow_up.fallback:
            reason = st.session_state.service_error or "模拟响应不可用。"
            st.warning(f"备用追问 · {reason}已保留初答。")
        else:
            st.markdown("**面试官追问**")
        st.text(follow_up.text)


def self_check():
    st.caption("对照上面的回答，勾选每一版已经说清的内容。")
    for key, dimension in interviewer.DIMENSIONS.items():
        with st.container(border=True):
            st.markdown(f"**{dimension.name}**　{dimension.self_check}")
            with st.container(horizontal=True):
                st.checkbox("初答", key=f"check_first_{key}")
                st.checkbox("重答", key=f"check_revised_{key}")


def show_comparison():
    state = st.session_state
    result = state.comparison
    with st.container(key="originals"):
        for column, label, answer in zip(
            st.columns(2, border=True),
            ("初答", "重答"),
            (state.first_answer, state.revised_answer),
        ):
            column.markdown(f"**{label}**")
            column.text(answer)

    if isinstance(result, api.Review):
        st.subheader("DeepSeek 复盘", anchor=False)
        st.caption("请核对引文和判断，尤其是个人贡献、验证证据和结论边界。")
        for col, label, quote in zip(
            st.columns(2), ("初答引文", "重答引文"), (result.before, result.after)
        ):
            col.caption(label)
            col.text(f"“{quote}”")
        st.text(result.change)
        st.markdown("**下一步建议**")
        st.text(result.suggestion)
        with st.expander("按三个维度自行核对"):
            self_check()
        return
    if not result.rows and not result.fallback:
        st.info(result.suggestion)
        st.caption("点击「重新练习」，先回答上面的小问题，再补充判断依据。")
        return
    if result.fallback:
        reason = state.service_error or "模拟反馈不可用。"
        st.warning(f"本地自评表 · {reason}两版原文已保留。")
        self_check()
    else:
        st.subheader("逐项对照", anchor=False)
        st.caption("根据原文中的关键词提示，可能有遗漏。请结合实际经历核对。")
        for row in result.rows:
            with st.container(border=True):
                st.markdown(f"**{row.dimension.name}**")
                for column, label, quote in zip(
                    st.columns(2),
                    ("初答", "重答"),
                    (row.first_quote, row.revised_quote),
                ):
                    column.caption(label)
                    column.write(
                        row.dimension.present if quote else row.dimension.missing
                    )
                    if quote:
                        column.text(f"“{quote}”")

    st.success(f"**下一步建议**　{result.suggestion}")


def main():
    st.set_page_config(page_title="Interviewer · 模拟面试", layout="centered")
    st.html("""
        <style>
        .stMainBlockContainer { max-width: 52rem; padding: 3.5rem 1.25rem 4rem; }
        .brand { display: flex; align-items: center; gap: 10px; font: 700 21px sans-serif; }
        .brand span { font: 500 12px sans-serif; background: #e1f1eb; color: #126452;
                      padding: 5px 9px; border-radius: 20px; white-space: nowrap; }
        .steps { margin: 1.2rem 0 .2rem; padding: 0; display: flex; list-style: none; }
        .steps li { display: flex; align-items: center; color: #647673; gap: .45rem;
                    font-size: .87rem; white-space: nowrap; margin: 0; }
        .steps li:not(:last-child) { flex: 1; }
        .steps li:not(:last-child)::after { content: ""; flex: 1; height: 1px;
                                            background: #ccdcd6; margin: 0 .85rem 0 .4rem; }
        .steps b { background: #e5ece9; border-radius: 50%; width: 1.65rem;
                   line-height: 1.65rem; text-align: center; }
        .steps .active, .steps .past { color: #106a59; font-weight: 600; }
        .steps .active b { background: #106a59; color: white; }
        .steps .past b { background: #d5ede4; }
        .stMain h1 { font-size: clamp(1.35rem, 4vw, 1.85rem); line-height: 1.55;
                     letter-spacing: .01em; text-wrap: balance; padding: 1rem 0; }
        .stMain h3 { font-size: 1.15rem; padding: 0; }
        .st-key-answer, .st-key-setup, .st-key-originals [data-testid="stColumn"] { background: white; }

        .st-key-followup { background: #eaf4f0; }
        .st-key-conversation [data-testid="stChatMessage"] { padding: 1rem; border-radius: 14px;
                                                         background: white; }
        .st-key-conversation [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
            background: #e4f2ec; }
        .st-key-conversation [data-testid="stChatInput"] { border: 1px solid #b6cfc5;
                                                           border-radius: 1.25rem; }
        .st-key-followup hr { margin: .15rem 0; }
        .stMain [data-testid="stText"] { font-family: inherit; line-height: 1.7;
                                         overflow-wrap: anywhere; }
        @media (max-width: 480px) {
            .steps li { font-size: .76rem; gap: 4px; }
            .steps li:not(:last-child)::after { margin: 0 5px; }
            .brand { gap: 6px; font-size: 17px; }

        }
        </style>""")
    if "stage" not in st.session_state:
        reset_round(practice=False)
    if not st.session_state.practice:
        interview_home()
        return
    stage = st.session_state.stage
    available = (
        stage == "initial" and demo_limits.online_open() and bool(api.configured_key())
    )
    header(stage, available)
    if stage == "rewrite":
        show_follow_up()
    if stage == "complete":
        show_comparison()
    else:
        answer_form(stage, available)


if __name__ == "__main__":
    main()
