"""简历面试页面。仅在用户明确提交或重试时排入一次提问。"""

import streamlit as st

import deepseek_api as api
from interview_session import Interview, MAX_POSITION, ROUNDS, ask_next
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
    state.pending = True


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
    try:
        current.answer(state[f"reply_{round_id}_{index}"] if text is None else text)
    except ValueError as exc:
        state.interview_error = str(exc)
        return
    state.interview_error = ""
    state.pending = not current.finished


def retry(round_id, attempt):
    state = st.session_state
    current = state.interview
    if (
        round_id == state.round_id
        and attempt == state.attempt
        and current
        and not current.question
        and not current.finished
    ):
        state.attempt += 1
        state.pending = True


@st.dialog("面试额度不足")
def quota_dialog(message):
    st.write(message)
    st.caption("可以稍后再试，也可以返回首页使用单题练习。")
    if st.button("知道了", type="primary"):
        st.rerun()


def process_pending():
    state = st.session_state
    if not state.pop("pending", False):
        return
    current = state.interview
    is_retry = bool(state.interview_error)
    state.interview_error = ""
    try:
        with st.spinner(
            "正在核对额度并准备问题…"
            if not current.history
            else "面试官正在准备下一题…"
        ):
            ask_next(current, state, retry=is_retry)
        return
    except api.QuotaError as exc:
        state.interview_error = str(exc)
        quota_dialog(state.interview_error)
    except api.ServiceError as exc:
        state.interview_error = str(exc)
    except Exception:
        state.interview_error = "未能生成有效问题，请稍后再试。"
    if not current.history:
        # 首题未成功时仍显示原表单，后续提问失败则保留已提交的问答。
        state.interview = None


def setup_form():
    state = st.session_state
    number = state.round_id
    remaining = api.SESSION_LIMIT - state.get("requests_used", 0)
    st.title("准备一场模拟面试", anchor=False)
    st.write("AI 面试官会结合你的岗位和简历连续提问。回答完第三题，面试自动结束。")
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
            "请先去掉姓名、联系方式等隐私信息。开始后将自动朗读问题，浏览器可能使用在线语音服务。岗位、简历正文和前两轮问答将发送给 DeepSeek，可能产生费用。"
        )
        if state.interview_error:
            st.error(state.interview_error)
        with st.container(horizontal=True, vertical_alignment="center"):
            st.caption(f"全程 3 题 · 本会话剩余 {remaining} 次提问")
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
    if current.finished:
        st.title("面试已结束", anchor=False)
        st.success("已完成 3 轮问答。你可以在下方回看对话，返回首页后会清空本场记录。")
    else:
        st.subheader(f"第 {count + 1} 题 / 共 {ROUNDS} 题", anchor=False)
        st.progress((count + 1) / ROUNDS)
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
