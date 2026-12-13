"""简历面试页面。仅在用户明确提交或重试时排入一次提问。"""

import streamlit as st

import deepseek_api as api
from interview_session import Interview, MAX_POSITION, build_report, generate_next
from interviewer import MAX_ANSWER
from voice_input import voice_input
from resume_input import MAX_RESUME, MAX_UPLOAD_BYTES, parse_resume


def start(round_id, attempt):
    state = st.session_state
    if (
        round_id != state.round_id
        or attempt != state.attempt
        or state.interview
        or state.practice
    ):
        return
    state.attempt += 1
    position = state[f"position_{round_id}"].strip()
    uploaded = state.get(f"word_{round_id}")
    try:
        if not position or len(position) > MAX_POSITION:
            raise ValueError(f"请填写意向岗位，最多 {MAX_POSITION} 字。")
        if uploaded is not None and uploaded.size > MAX_UPLOAD_BYTES:
            raise ValueError("Word 文档不能超过 2 MiB。")
        resume = parse_resume(
            state[f"resume_{round_id}"],
            uploaded.getvalue() if uploaded is not None else None,
        )
    except ValueError as exc:
        state.interview_error = str(exc)
        return
    state.interview = Interview(position, resume)
    state.pending = "question"


def answer(round_id, index, text=None):
    state = st.session_state
    current = state.interview
    if (
        round_id != state.round_id
        or not current
        or not current.question
        or index != len(current.history)
    ):
        return
    if current.expire():
        state.interview_error = ""
        return
    try:
        current.answer(state[f"reply_{round_id}_{index}"] if text is None else text)
    except ValueError as exc:
        state.interview_error = str(exc)
        return
    state.interview_error = ""
    state.pending = "question"


def retry(round_id, attempt):
    state = st.session_state
    current = state.interview
    if (
        round_id == state.round_id
        and attempt == state.attempt
        and current
        and not current.question
        and current.report is None
    ):
        state.attempt += 1
        state.pending = "review" if current.finished else "question"


def end_interview(round_id):
    state = st.session_state
    if state.get("end_interview") and state.round_id == round_id and state.interview:
        state.interview.finish()
        state.pending = False
        state.interview_error = ""


@st.fragment(run_every=1.0)
def countdown(round_id):
    current = st.session_state.interview
    if not current or st.session_state.round_id != round_id or current.finished:
        return
    remaining = current.remaining
    if remaining == 0:
        st.rerun()
    minutes, seconds = divmod(remaining, 60)
    st.subheader(f"剩余时间 {minutes:02d}:{seconds:02d}", anchor=False)


@st.dialog("面试额度不足")
def quota_dialog(message):
    st.write(message)
    st.caption("可以稍后再试，也可以返回首页使用单题练习。")
    if st.button("知道了", type="primary"):
        st.rerun()


def process_pending():
    state = st.session_state
    pending = state.pop("pending", False)
    current = state.interview
    if not current:
        return
    if current.expire():
        state.interview_error = ""
        return
    if pending != ("review" if current.finished else "question"):
        return
    is_retry = bool(state.interview_error)
    state.interview_error = ""
    try:
        with st.spinner(
            "正在生成复盘…"
            if current.finished
            else "正在核对额度并准备问题…"
            if not current.history
            else "面试官正在准备下一题…"
        ):
            if current.finished:
                build_report(current, state)
            else:
                generate_next(current, retry=is_retry)
        return
    except api.QuotaError as exc:
        state.interview_error = str(exc)
        quota_dialog(state.interview_error)
    except api.ServiceError as exc:
        state.interview_error = str(exc)
    except Exception:
        state.interview_error = (
            "复盘未通过校验，请重试。"
            if current.finished
            else "未能生成有效问题，请稍后再试。"
        )
    if not current.history:
        # 首题未成功时仍显示原表单，后续提问失败则保留已提交的问答。
        state.interview = None


def setup_form():
    state = st.session_state
    number = state.round_id
    st.title("准备一场模拟面试", anchor=False)
    st.write(
        "先简单介绍自己，面试官会根据你的岗位、简历和回答继续追问。30 分钟内不限题数，你也可以提前结束。"
    )
    with st.form(f"setup_{number}", enter_to_submit=False):
        st.text_input(
            "意向岗位",
            placeholder="例如，机器学习算法实习生",
            max_chars=MAX_POSITION,
            key=f"position_{number}",
        )
        st.text_area(
            "简历内容",
            placeholder="粘贴项目经历、实习经历和技能，或在下方上传 Word 简历。",
            height=156,
            max_chars=MAX_RESUME,
            key=f"resume_{number}",
        )
        st.file_uploader(
            "或上传 Word 简历（.docx，最多 2 MiB）", type=["docx"], key=f"word_{number}"
        )
        st.caption(
            "请先去掉姓名、联系方式等隐私信息。开始后将自动朗读问题，浏览器可能使用在线语音服务。后续追问会将岗位、简历正文和相关问答发送给 DeepSeek，按实际调用计费。"
        )
        if state.interview_error:
            st.error(state.interview_error)
        with st.container(horizontal=True, vertical_alignment="center"):
            st.caption("30 分钟 · 默认语音回答")
            st.form_submit_button(
                "开始面试",
                type="primary",
                key=f"start_{number}_{state.attempt}",
                on_click=start,
                args=(number, state.attempt),
            )


def conversation():
    state = st.session_state
    current = state.interview
    count = len(current.history)
    current.expire()
    if current.finished:
        st.title("面试已结束", anchor=False)
        if current.report:
            show_report(current.report)
        elif current.history:
            if state.interview_error:
                st.warning(state.interview_error)
            st.caption(
                "将岗位和已完成的问答发送给 DeepSeek，生成学习建议并更新错题集和知识库。消耗一次模型请求。"
            )
            if len(current.history) > 32:
                st.caption("本场对话较长，将从全部问答中均匀抽取 32 轮复盘。")
            st.button(
                "重试复盘" if state.interview_error else "生成复盘",
                key=f"review_{state.round_id}_{state.attempt}",
                on_click=retry,
                args=(state.round_id, state.attempt),
            )
        else:
            st.info("本场尚未提交回答。")
        st.subheader("对话回看", anchor=False)
    else:
        countdown(state.round_id)
    st.text(f"意向岗位 · {current.position}")
    with st.container(key="conversation"):
        for turn in current.history:
            with st.chat_message("assistant"):
                st.text(turn["question"])
            with st.chat_message("user"):
                st.text(turn["answer"])
        if current.finished:
            return
        if state.interview_error:
            st.error(state.interview_error)
        if current.question:
            with st.chat_message("assistant"):
                spoken = voice_input(state.round_id, count, current.question)
            st.caption(
                "默认语音回答，点击麦克风按钮开始，停止后可编辑并发送。"
                "摄像头仅本人可见，浏览器可能使用在线语音服务。"
            )
            if spoken is not None:
                answer(state.round_id, count, spoken)
                st.rerun()
            with st.expander("改用文字回答"):
                st.chat_input(
                    "输入你的回答，按 Enter 发送",
                    max_chars=MAX_ANSWER,
                    key=f"reply_{state.round_id}_{count}",
                    on_submit=answer,
                    args=(state.round_id, count),
                )
        else:
            st.caption("回答已保留。重试只会请求下一题。")
            st.button(
                "重试提问",
                key=f"retry_{state.round_id}_{state.attempt}",
                on_click=retry,
                args=(state.round_id, state.attempt),
            )


def show_report(report):
    st.subheader("面试复盘", anchor=False)
    st.text(report["overall"])
    st.caption("可在首页的错题集和知识库中查看本会话收录的练习材料。")
    for row in report["turns"]:
        with st.container(border=True):
            st.caption(f"第 {row['turn']} 题回答摘录")
            st.text(row["quote"])
            st.text(row["analysis"])
            if row["weakness"]:
                st.markdown("**薄弱点**")
                st.text(row["weakness"])
                st.markdown("**专项练习**")
                st.text(row["exercise"])
            st.markdown("**回答模板**")
            st.text(row["template"])


def library(section):
    st.title(section, anchor=False)
    st.caption("仅展示本次浏览器会话内的复习材料。新会话不会保留这些内容。")
    cards = st.session_state.get("review_cards", [])
    knowledge = section == "知识库"
    items = [(i, c) for i, c in enumerate(cards) if not knowledge or c["topic"]]
    if not items:
        st.info(
            "暂无待复习的知识点。明确不会或答错的概念会收录在这里。"
            if knowledge
            else "暂无错题。面试后，复盘中有明确薄弱点的题目会收录在这里。"
        )
    for i, card in reversed(items):
        with st.container(border=True):
            if knowledge:
                st.text(card["topic"])
                st.text(card["knowledge"])
                st.caption("关联面试题")
                st.text(card["question"])
            else:
                st.caption("面试原题")
                st.text(card["question"])
                st.caption("薄弱点")
                st.text(card["weakness"])
                st.markdown("**再练一次**")
                st.text(card["exercise"])
                st.text_area(
                    "练习草稿",
                    key=f"exercise_{i}",
                    max_chars=MAX_ANSWER,
                    placeholder="先尝试独立回答，离开本页后草稿清空。",
                )
                with st.expander("查看回答模板"):
                    st.text(card["template"])
