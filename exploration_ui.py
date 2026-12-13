"""本场探索结果与本地再练。"""

import streamlit as st

from exploration import CATALOG, CAUSES, TYPES, status, tasks, map_evidence
from training import UNKNOWN
from interviewer import has_content
from voice_input import dictation


def correct(round_id, n, key):
    state = st.session_state
    if state.round_id == round_id and state.interview:
        state.interview.correct(n, state[key], state)


def show_map(current):
    if not current.areas:
        return
    rid = st.session_state.round_id
    with st.expander("个人考察地图 · 查看证据与纠正判断", expanded=current.finished):
        evidence = map_evidence(current)
        for n, point, note in evidence:
            st.text(f"第 {n} 题 · {point} · {note}")
        covered = {point for _, point, _ in evidence}
        for area in current.areas:
            seen = [p for p in current.probes if p["area"] == area]
            st.markdown(f"**{area}**")
            if not seen:
                remaining = [
                    p
                    for p in CATALOG[area].points.split("、")
                    if p not in covered
                    and not (p == "SQL" and any(x.startswith("SQL ") for x in covered))
                ]
                if remaining:
                    st.caption("尚未考察 · " + "、".join(remaining))
            else:
                for p in seen:
                    st.text(f"第 {p['turn']} 题 · {p['point']} · {status(p)}")
                if area == "概率统计":
                    left = [
                        name
                        for name in CATALOG[area].points.split("、")
                        if name not in {p["point"] for p in seen}
                    ]
                    if left:
                        st.caption("尚未考察 · " + "、".join(left))
        options = [UNKNOWN, *TYPES]
        for n, turn in enumerate(current.history, 1):
            if current.awaiting_reason and n == len(current.history):
                continue
            with st.expander(f"第 {n} 题 · 原题与回答"):
                st.text(turn["question"])
                st.text(turn["answer"])
                key = f"correct_{rid}_{n}"
                cause = CAUSES.get(current.reasons.get(n), UNKNOWN)
                st.selectbox(
                    "我的实际困难",
                    options,
                    index=options.index(cause) if n in current.reasons else None,
                    placeholder="可以补充或纠正原因",
                    key=key,
                    on_change=correct,
                    args=(rid, n, key),
                )


def show_tasks(current):
    st.subheader("接下来优先练什么", anchor=False)
    st.caption("先看已确认的困难，再核实还拿不准的地方。用时可调整，再练仅在本地自查。")
    state = st.session_state
    for i, t in enumerate(tasks(current), 1):
        n = t["turn"]
        key = f"learn_{state.round_id}_{n}_{t['id'][1]}"
        with st.container(border=True):
            st.text(f"{i} · {t['title']} · {t['action']}")
            if n:
                st.text(f"第 {n} 题 · " + current.history[n - 1]["question"])
            if t.get("evidence"):
                st.text("回答摘录 · " + t["evidence"])
            st.text(t["step"])
            current.study_minutes[t["id"]] = st.number_input(
                "预计分钟", 1, 120, t["minutes"], key=key + "_time"
            )
            with st.container(horizontal=True):
                if st.button("开始学习", key=key + "_read"):
                    state[key] = "read"
                if st.button("重新考察", key=key + "_try"):
                    state[key] = "try"
            if state.get(key) == "read":
                st.info(t["lesson"])
            elif state.get(key) == "try":
                st.text(t["test"])
                field = key + "_draft"
                dictation(field, {field: ("再练回答", 600)})
                draft = st.text_area("再练回答", max_chars=600, key=field)
                if st.button("提交并自查", key=key + "_check"):
                    if has_content(draft):
                        state[key + "_answer"] = draft
                    else:
                        st.warning("先写下或说出你的想法。")
                if state.get(key + "_answer"):
                    if n:
                        st.caption("面试时的回答")
                        st.text(current.history[n - 1]["answer"])
                    st.caption("上次再练回答")
                    st.text(state[key + "_answer"])
                    st.info("对照要点 · " + t["lesson"])
