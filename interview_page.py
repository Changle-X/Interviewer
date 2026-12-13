"""简历面试页面。仅在用户明确提交或重试时排入一次提问。"""

from contextlib import nullcontext
import streamlit as st

import deepseek_api as api
import demo_limits
from supervision import Supervisor, LIMIT
from interview_session import (
    Interview,
    MAX_POSITION,
    build_report,
    generate_next,
    report_markdown,
    check_exercise,
    transcript,
)
from interviewer import MAX_ANSWER, has_content
from voice_input import voice_input, request_devices, dictation
from coaching import hint
from exploration_ui import show_tasks, show_map
from exploration import GENERAL, NO_RESUME, make_map
from training import ROUTES, DIMENSIONS, UNTESTED, targeted_question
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
        if (position and not has_content(position)) or len(position) > MAX_POSITION:
            raise ValueError(f"请填写意向岗位，最多 {MAX_POSITION} 字。")
        if uploaded is not None and uploaded.size > MAX_UPLOAD_BYTES:
            raise ValueError("Word 文档不能超过 2 MiB。")
        raw = state[f"resume_{round_id}"]
        resume = (
            parse_resume(raw, uploaded.getvalue() if uploaded is not None else None)
            if raw.strip() or uploaded
            else NO_RESUME
        )
        position = position or GENERAL
    except ValueError as exc:
        state.interview_error = str(exc)
        return
    state.interview = Interview(
        position,
        resume,
        areas=make_map(position, project=resume if resume != NO_RESUME else ""),
        text_mode=state.get(f"mode_{round_id}") == "文字面试",
        coach=state.get(f"style_{round_id}") == "教练模式",
        monitor=bool(state.get(f"monitor_{round_id}"))
        and state.get(f"mode_{round_id}") == "语音面试",
    )
    state.supervisor = Supervisor() if state.interview.monitor else None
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
    state.pending = False if current.awaiting_reason else "question"


def choose_reason(round_id, n, reason):
    state = st.session_state
    current = state.interview
    if (
        state.round_id == round_id
        and current
        and len(current.history) == n
        and current.confirm(reason)
    ):
        state.pending = "question"


def retry(round_id, attempt, brief=False):
    state = st.session_state
    current = state.interview
    if (
        round_id == state.round_id
        and attempt == state.attempt
        and current
        and not current.question
        and (not current.finished or current.can_review)
    ):
        state.attempt += 1
        state.pending = (
            "brief" if brief else "review" if current.finished else "question"
        )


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
    if remaining == 0 or (
        current.monitor
        and st.session_state.supervisor.poll(f"{round_id}_{len(current.history)}")
    ):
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
    if pending not in (("review", "brief") if current.finished else ("question",)):
        return
    is_retry = bool(state.interview_error)
    state.interview_error = ""
    try:
        with st.spinner(
            "正在生成复盘…"
            if current.finished
            else "正在准备本地探索题…"
            if current.local
            else "正在核对额度并准备问题…"
            if not current.history
            else "面试官正在准备下一题…"
        ):
            if current.finished:
                build_report(current, state, brief=pending == "brief")
            else:
                generate_next(current, retry=is_retry)
                if current.deadline and not current.history:
                    state.pop("prep_material", None)
                    state.pop("prep_profile", None)
                    state.pop("guide_answers", None)
                    state.pop("guide_step", None)
                    state.pop("auto_fields", None)
        return
    except api.QuotaError as exc:
        state.interview_error = str(exc)
        quota_dialog(state.interview_error)
    except api.FormatError as exc:
        current.failures.append("复盘格式或内容")
        state.interview_error = str(exc)
    except api.ServiceError as exc:
        if current.finished:
            current.failures.append("复盘服务")
        state.interview_error = str(exc)
    except Exception:
        state.interview_error = (
            "无法可靠地整理本次反馈，未展示未经核对的内容。"
            if current.finished
            else "未能生成有效问题，请稍后再试。"
        )
    if not current.history:
        # 首题未成功时仍显示原表单，后续提问失败则保留已提交的问答。
        state.interview = None


def setup_form():
    state = st.session_state
    number = state.round_id

    st.caption(
        "引导训练按情况推荐时长，最长 30 分钟，可随时结束。请先脱敏，刷新会清空进度。"
    )
    request_devices()
    with st.expander("使用说明、隐私与费用"):
        st.write(
            "初次练习可从「新手引导」开始。开场先自我介绍，之后按岗位、简历和回答追问。可提前结束并下载对话和复盘。"
        )
        st.write(
            "举例来说，提到团队优化了检索，面试官会追问你具体改了什么。复盘会帮你区分个人操作、团队结果和仍缺少的依据。"
        )
        st.write(
            "首页申请摄像头和麦克风权限，随即释放设备。拒绝授权仍能打字。摄像头只做本地预览，语音识别可能使用浏览器在线服务。文字模式不自动朗读。"
        )
        st.write(
            "追问会向 DeepSeek 发送岗位、简历正文和相关问答。格式异常最多自动重试一次。每次模型调用均可能计费。"
        )
        st.write(
            f"双模型使用独立的主面与监督请求。仅在语音面试录入时，每隔至少 10 秒且新增至少 40 字，向 DeepSeek 发送当前问题和最近最多 240 字未提交转写。每场最多 {LIMIT} 次。关闭后不分析草稿。"
        )
    notice = demo_limits.check_capacity(1)
    if not notice and not api.configured_key():
        notice = "尚未配置 DeepSeek，简历面试暂不可用。"
    if notice:
        st.warning(notice + " 仍可开始第一次面试，使用本地探索题。")
        if state.interview_error:
            st.error(state.interview_error)
        st.button("重新检查可用状态")
        if not state.attempt:
            return
    with st.expander(
        "直接模拟面试 · 岗位和简历均可选", expanded=bool(state.interview_error)
    ):
        mode = st.radio(
            "面试方式", ["语音面试", "文字面试"], horizontal=True, key=f"mode_{number}"
        )
        st.radio(
            "训练风格",
            ["真实面试模式", "教练模式"],
            horizontal=True,
            key=f"style_{number}",
            help="真实模式直接提醒回到问题。教练模式提供答题思路和温和提示。",
        )
        st.checkbox(
            "双模型 · 主面 + 监督" if mode == "语音面试" else "文字面试仅启用主面",
            value=True,
            key=f"monitor_{number}",
            disabled=mode == "文字面试",
            help="仅语音面试生效。文字面试与其他练习不会启动监督。",
        )
        if mode == "语音面试" and state.get(f"monitor_{number}"):
            st.caption(
                "监督会将未提交的语音转写片段发送给 DeepSeek，可能打断并产生费用。"
            )
        with st.expander("语音填写岗位或简历"):
            dictation(
                f"setup_{number}",
                {
                    f"position_{number}": ("意向岗位", MAX_POSITION),
                    f"resume_{number}": ("简历内容", MAX_RESUME),
                },
            )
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
        if state.interview_error:
            st.error(state.interview_error)
        with st.container(horizontal=True, vertical_alignment="center"):
            st.button(
                "开始面试",
                type="primary",
                key=f"start_{number}_{state.attempt}",
                disabled=bool(notice),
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
        if current.target is not None:
            card = state.review_cards[current.target]
            index = current.target_index
            target = (
                current.history[index]
                if index is not None and index < len(current.history)
                else None
            )
            if target:
                st.text("本次复查 · " + card["weakness"])
                if st.button(
                    "检查本次专项回答",
                    disabled=current.checked,
                    help="向 DeepSeek 发送薄弱点、原题、本次作答及上场复盘中对应的原回答，消耗一次请求。",
                ):
                    try:
                        previous = state.get("saved_report")
                        source = (
                            next(
                                (
                                    turn["answer"]
                                    for turn in previous.history
                                    if turn["question"] == card["question"]
                                ),
                                None,
                            )
                            if previous
                            else None
                        )
                        evaluate(card, target["answer"], target["question"], source)
                        current.checked = True
                        st.rerun()
                    except (ValueError, api.ServiceError):
                        st.warning("未获得可核对的反馈，可以重试。")
                if current.checked:
                    result = card["assessment"]
                    st.text(
                        ("本次有改善 · " if result["improved"] else "仍需练习 · ")
                        + result["feedback"]
                    )
                    st.text(result["quote"])
        if current.history:
            st.download_button(
                "下载完整面试记录",
                transcript(current),
                file_name="interview.txt",
                mime="text/plain",
                on_click="ignore",
            )
        if current.history and current.areas:
            if current.local and not current.report:
                build_report(current, state, brief=True)
            show_map(current)
            show_tasks(current)
        if current.report:
            if current.report.get("partial"):
                st.warning(
                    "已保留可信部分。以下内容未能完整核对，已略过相关字段或题目："
                    + current.report["partial"]
                )
            markdown = report_markdown(current)
            st.download_button(
                "下载复盘 Markdown",
                markdown,
                file_name="interview-review.md",
                mime="text/markdown",
                on_click="ignore",
            )
            with st.expander("复制完整复盘"):
                st.caption("使用代码框右上角的复制按钮。")
                st.code(markdown, language=None)
            show_report(current.report)
        if current.can_review:
            if state.interview_error:
                st.warning(state.interview_error)
                st.info(
                    "本场回答已保留，无需重新作答。可下载记录，或在当前会话稍后重试。"
                )
            st.caption(
                "将岗位、已确认的困难和已完成的问答发送给 DeepSeek，生成学习建议并更新错题集和知识库。消耗一次模型请求。"
            )
            if len(current.history) > 32:
                st.caption("本场对话较长，将从全部问答中均匀抽取 32 轮复盘。")
            st.button(
                "重试复盘"
                if state.interview_error or current.report
                else "生成本场面试复盘",
                type="primary",
                key=f"review_{state.round_id}_{state.attempt}",
                on_click=retry,
                args=(state.round_id, state.attempt),
            )
            if state.interview_error and not (current.report or {}).get("brief"):
                st.button(
                    "生成简版复盘（本地免费）",
                    key=f"brief_{state.round_id}_{state.attempt}",
                    on_click=retry,
                    args=(state.round_id, state.attempt, True),
                )
        elif not current.history:
            st.info("本场尚未提交回答。")

    else:
        countdown(state.round_id)
        st.caption("请勿刷新，刷新会丢失本场进度。")
    st.text(f"意向岗位 · {current.position}")
    with (
        st.expander("查看完整对话")
        if current.finished
        else st.container(key="conversation")
    ):
        for turn in current.history:
            with st.chat_message("assistant"):
                st.text(turn["question"])
            with st.chat_message("user"):
                st.text(turn["answer"])
        if current.finished:
            return
        if state.interview_error:
            st.error(state.interview_error)
        if current.awaiting_reason:
            st.subheader("刚才卡在哪里？", anchor=False)
            st.caption("选择会用于追问和复盘。还没想清楚时可选「暂不确定」。")
            with st.container(horizontal=True):
                for reason in ROUTES:
                    st.button(
                        reason,
                        key=f"reason_{state.round_id}_{count}_{reason}",
                        on_click=choose_reason,
                        args=(state.round_id, count, reason),
                    )
            return
        if current.question:
            if current.coach:
                with st.expander("教练提示 · 卡住时再看"):
                    if count in current.reasons:
                        st.text(ROUTES[current.reasons[count]].practice)
                    else:
                        st.text(
                            hint(current.question, current.position, opening=not count)
                        )
            if current.fallback:
                st.caption(
                    "本题使用本地备用追问，已保留面试进度。下一次提交将再次尝试联网。"
                )
            with st.chat_message("assistant"):
                if current.text_mode:
                    st.text(current.question)
                    spoken = dictation(f"chat_{state.round_id}_{count}")
                else:
                    spoken = voice_input(
                        state.round_id, count, current.question, current
                    )
            if spoken is not None:
                answer(state.round_id, count, spoken)
                st.rerun()
            with nullcontext() if current.text_mode else st.expander("改用文字回答"):
                st.chat_input(
                    "输入你的回答，按 Enter 发送",
                    max_chars=MAX_ANSWER,
                    key=f"reply_{state.round_id}_{count}",
                    on_submit=answer,
                    args=(state.round_id, count),
                )
            show_map(current)
        else:
            st.caption("回答已保留。重试只会请求下一题。")
            if st.button("改用本地备用追问"):
                current.use_backup()
                if current.question:
                    state.interview_error = ""
                    st.rerun()
                st.info("暂无其他备用题，请稍后重试或结束面试。")
            st.button(
                "重试提问",
                key=f"retry_{state.round_id}_{state.attempt}",
                on_click=retry,
                args=(state.round_id, state.attempt),
            )


def launch_target(i, round_id):
    state = st.session_state
    if state.round_id != round_id or (state.interview and not state.interview.finished):
        return
    card = state.review_cards[i]
    previous = state.interview
    if previous:
        state.saved_report = previous
    state.round_id += 1
    state.section = ""
    state.attempt = 0
    state.leaving = False
    state.interview_error = ""
    text_mode = previous.text_mode if previous else state.get(f"target_text_{i}", False)
    monitor = (
        previous.monitor
        if previous
        else state.get(f"target_monitor_{i}", True) and not text_mode
    )
    state.supervisor = Supervisor() if monitor else None
    state.interview = Interview(
        card.get("position", "岗位专项练习"),
        "只根据本场自我介绍与练习目标追问，不预设项目经验。",
        target=i,
        target_question=targeted_question(card),
        focus=card["weakness"],
        level="基础",
        coach=True,
        days=previous.days if previous else 7,
        minutes=10,
        text_mode=text_mode,
        monitor=monitor,
    )
    state.pending = "question"


def target_button(i):
    state = st.session_state
    if not state.interview:
        st.checkbox("文字专项面试", key=f"target_text_{i}")
        st.checkbox(
            "语音双模型监督",
            key=f"target_monitor_{i}",
            value=True,
            help="语音模式会将未提交的转写片段发给 DeepSeek。",
        )
    st.button(
        "针对性模拟面试 · 10 分钟",
        key=f"target_{i}_{state.round_id}",
        on_click=launch_target,
        args=(i, state.round_id),
        help="按当前输入方式开场，再重新考察这个薄弱点。联网追问可能计费。",
    )


def show_report(report):
    st.subheader("值得保留的做法", anchor=False)
    if not report["strengths"]:
        st.caption("目前没有足够的原话支持具体优势判断。")
    for dim, r in report["strengths"].items():
        st.text(f"第 {r['turn']} 题 · {dim} · {r['analysis']}")
        st.text(r["quote"])
    st.subheader("最值得改进的问题", anchor=False)
    if not report["priorities"]:
        st.caption("目前没有证据充分的专项问题，建议继续考察下方未覆盖的能力。")
    for rank, issue in enumerate(report["priorities"]):
        r = issue["row"]
        i = r["card_index"]
        card = st.session_state.review_cards[i]
        with st.container(border=True):
            st.markdown(f"**P{rank} · 第 {r['turn']} 题**")
            st.text(r["weakness"])
            st.caption(issue["why"])
            st.text(r["quote"])
            if r["analysis"]:
                st.text(r["analysis"])
            st.markdown("**下一步怎么练**")
            st.text("原题 · " + card["question"])
            with st.expander("查看知识讲解与回答思路"):
                if card["knowledge"]:
                    st.text(card["knowledge"])
                st.text(card["template"] or hint(card["question"], card["position"]))
            if st.session_state.interview.local:
                continue
            if st.toggle(
                "重新回答原题或尝试变式题",
                key=f"open_training_{st.session_state.round_id}_{i}",
            ):
                exercise_form(
                    i,
                    card,
                    baseline=st.session_state.interview.history[r["turn"] - 1][
                        "answer"
                    ],
                )
            target_button(i)
    with st.expander("六维能力诊断 · 查看作答依据"):
        for dim in DIMENSIONS:
            st.markdown(f"**{dim}**")
            good = report["strengths"].get(dim)
            if good:
                st.text(f"第 {good['turn']} 题 · {good['analysis']}")
                st.text(good["quote"])
            for row in report["evidence"][dim]:
                st.text(f"第 {row['turn']} 题 · 待练习 · {row['weakness']}")
                st.text(row["quote"])
            if not good and not report["evidence"][dim]:
                st.caption(UNTESTED)
    with st.expander("重点题目复盘"):
        detailed_report(report)


def detailed_report(report):
    st.subheader("面试复盘", anchor=False)
    st.text(report["overall"])
    st.caption("可在首页的错题集和知识库中查看本会话收录的练习材料。")
    for row in report["turns"]:
        with st.container(border=True):
            st.caption(f"第 {row['turn']} 题回答摘录 · {row['source']}")
            st.text(row["quote"])
            if row["analysis"]:
                st.text(row["analysis"])
            if row["weakness"]:
                st.markdown("**薄弱点**")
                st.text(row["weakness"])
            if row["exercise"]:
                st.markdown("**专项练习**")
                st.text(row["exercise"])
            if row["template"]:
                st.markdown("**回答模板**")
                st.text(row["template"])
            if row["topic"]:
                st.text(row["topic"])
                st.text(row["knowledge"])
            for extra in row.get("related", []):
                st.text(extra["topic"] + " · " + extra["source"])
                st.text(extra["knowledge"])
                st.text(extra["exercise"])


def evaluate(card, draft, task, baseline=None):
    prior = card.get("assessment", {})
    material = dict(
        card, exercise=task, baseline=baseline, previous_feedback=prior.get("feedback")
    )
    result = check_exercise(material, draft)
    card["assessment"] = dict(result, task=task)


def request_assessment(i, attempt):
    card = st.session_state.review_cards[i]
    if card.get("attempt", 0) == attempt:
        card["attempt"] = attempt + 1
        card["pending"] = True


def exercise_form(i, card, baseline=None):
    # 卡片只保留当前会话内最近一次检查的结果。控件变化不会请求模型。
    attempt = card.get("attempt", 0)
    mode = st.radio(
        "练习方式",
        ["尝试变式题", "重新回答原题"] if card["exercise"] else ["重新回答原题"],
        horizontal=True,
        key=f"practice_mode_{i}",
    )
    task = card["exercise"] if mode == "尝试变式题" else card["question"]
    st.text(task)
    if card.get("cause"):
        st.caption(ROUTES[card["cause"]].training)
    with st.container():
        dictation(f"retry_{i}", {f"exercise_{i}": ("练习草稿", MAX_ANSWER)})
        draft = st.text_area(
            "练习草稿",
            key=f"exercise_{i}",
            max_chars=MAX_ANSWER,
            placeholder="先独立回答。离开本页会清空草稿。",
        )
        st.caption(
            "点击检查会发送原题、练习、薄弱点及新回答，复盘页同时发送本题原回答，由 DeepSeek 对比。消耗一次请求。"
        )
        st.button(
            "检查我的回答",
            key=f"assess_{i}_{attempt}",
            on_click=request_assessment,
            args=(i, attempt),
        )
    if card.pop("pending", False):
        try:
            with st.spinner("正在核对薄弱点…"):
                evaluate(card, draft, task, baseline)
        except (ValueError, api.ServiceError) as exc:
            st.error(
                str(exc)
                if isinstance(exc, api.ServiceError)
                else "请检查回答内容，或稍后重试。未更新检查结果。"
            )
        except Exception:
            st.error("本次检查失败，未更新检查结果。")
    result = card.get("assessment")
    if result:
        st.caption("上次检查结果 · 仅针对当次回答")
        if result["improved"]:
            st.success("本次回答有改善 · 建议换个场景再验证")
        else:
            st.info("仍需练习 · 补充依据后可再次检查")
        st.text("原薄弱点 · " + card["weakness"])
        if baseline:
            st.caption("上场原回答")
            st.text(baseline)
        st.text("本次练习 · " + result["task"])
        st.caption("本次回答摘录")
        st.text(result["quote"])
        st.text(result["feedback"])


def library(section):
    st.title(section, anchor=False)
    st.caption("仅展示本次浏览器会话内的复习材料。新会话不会保留这些内容。")
    cards = st.session_state.get("review_cards", [])
    knowledge = section == "知识库"
    items = [
        (i, c)
        for i, c in enumerate(cards)
        if not c.get("superseded") and c["topic" if knowledge else "exercise"]
    ]
    if knowledge:
        items = list({c["topic"].strip().casefold(): (i, c) for i, c in items}.values())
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
                exercise_form(i, card)
                target_button(i)
                if card["template"]:
                    with st.expander("查看回答模板"):
                        st.text(card["template"])
