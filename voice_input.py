"""浏览器端预览和语音识别。仅授权监督时接收限长的中间片段。"""

from pathlib import Path

import streamlit as st

from interviewer import MAX_ANSWER
from training import SIGNALS

_media = st.components.v2.component(
    "interview_media",
    js=Path(__file__).with_name("voice_input.mjs").read_text(encoding="utf-8"),
    html="""
    <div id="question"></div>
    <div id="reading">
    <div class="controls">
      <button id="play" type="button">朗读问题</button>
      <button id="skip" type="button">直接看全文</button>
      <small id="playStatus" role="status"></small>
    </div>
    <hr></div>
    <select id="target" aria-label="语音填写位置" hidden></select>
    <div class="controls">
      <button id="mic" type="button">开始语音输入</button>
      <button id="camera" type="button">开启摄像头</button>
    </div>
    <small id="cameraStatus" role="status"></small>
    <video hidden muted autoplay playsinline aria-label="本人预览"></video>
    <small id="status" role="status"></small>
    <div id="hint" role="status"></div>
    <div id="editor" hidden>
      <textarea aria-label="语音回答草稿" rows="4" placeholder="识别结果会显示在这里，停止后可修改"></textarea>
      <div class="controls">
        <small id="count"></small>
        <button id="discard" type="button">清空</button>
        <button id="send" type="button">发送回答</button>
      </div>
    </div>
    """,
    css="""
    #question {font-size:1.12rem; line-height:1.8; margin-bottom:.65rem; overflow-wrap:anywhere;}
    #play, #skip {font-size:.84rem; padding:.32rem .65rem;}
    hr {border:0; border-top:1px solid #d7e2de; margin:1rem 0;}
    .controls {display:flex; align-items:center; flex-wrap:wrap; gap:0.6rem;}
    select {font:inherit; padding:.3rem; margin-bottom:.4rem;}
    button {font:inherit; font-size:.94rem; cursor:pointer; color:#106a59;
            background:white; border:1px solid #a3c9bd; border-radius:.65rem; padding:.55rem 1rem;}
    button:hover {background:#e4f2ec;}
    #mic, #send {background:#106a59; color:white;}
    #mic[aria-pressed=true] {background:#a43333;}
    #hint:not(:empty) {background:#e4f2ec; color:#164c41; padding:.8rem; border-radius:.7rem; margin:.6rem 0;}
    button:disabled {opacity:.5; cursor:default;}
    #count {margin-right:auto;}
    small:not(:empty) {display:block; margin:.45rem 0; line-height:1.5;}
    video {width:min(100%, 280px); border-radius:12px; transform:scaleX(-1);}
    textarea {font:inherit; width:100%; box-sizing:border-box; padding:.8rem;
              border-radius:.7rem; border:1px solid #a3c9bd; margin-bottom:.4rem;}
    """,
)


def request_devices():
    """仅首页首次挂载时请求权限，授权后立即释放设备。"""
    if not st.session_state.get("devices_requested"):
        st.session_state.devices_requested = True
        _media(key="device_probe", data={"probe": True})


def dictation(scope, targets=None):
    """默认追加到指定草稿。仅文字面试的显式发送返回答复。"""
    state = st.session_state
    revision = state.get("dictation_revision_" + scope, 0)
    turn = f"dictate_{scope}_{revision}"
    fields = list(targets or {})
    slot = st.empty()

    def render(turn):
        with slot.container():
            return _media(
                key=turn,
                data={
                    "turn": turn,
                    "dictate": True,
                    "targets": [targets[k][0] for k in fields],
                    "limits": [targets[k][1] for k in fields],
                    "limit": MAX_ANSWER,
                    "monitor": False,
                    "autoplay": False,
                },
                on_submit_change=lambda: None,
            ).get("submit")

    event = render(turn)
    if not isinstance(event, dict) or event.get("turn") != turn:
        return None
    text = event.get("text")
    if not isinstance(text, str) or not text.strip():
        return None
    state["dictation_revision_" + scope] = revision + 1
    if not fields:
        return text
    index = event.get("target", 0)
    if type(index) is not int or not 0 <= index < len(fields):
        return None
    field = fields[index]
    combined = (state.get(field, "") or "") + text
    if len(combined) > targets[field][1]:
        st.warning("合并后超过字数上限，已保留原文。请精简后再试。")
    else:
        state[field] = combined
    # 只替换当前听写组件，避免提前重跑使后面的输入框丢失状态。
    render(f"dictate_{scope}_{revision + 1}")


def voice_input(round_id: int, index: int, question: str, current) -> str | None:
    turn = f"{round_id}_{index}"
    autoplay = st.session_state.get("last_question_turn") != turn
    st.session_state.last_question_turn = turn
    supervisor = st.session_state.supervisor if current.monitor else None
    result = _media(
        key=f"voice_{turn}",
        data={
            "turn": turn,
            "limit": MAX_ANSWER,
            "question": question,
            "autoplay": autoplay,
            "coach": current.coach,
            "monitor": current.monitor,
            "reply": supervisor.reply if supervisor else None,
        },
        on_submit_change=lambda: None,
        on_observe_change=lambda: None,
    )
    event = result.get("submit")
    if isinstance(event, dict) and event.get("turn") == turn:
        text = event.get("text")
        if isinstance(text, str):
            signal = event.get("strategy")
            if supervisor and isinstance(signal, str) and signal in SIGNALS:
                current.signals[index + 1] = signal
            return text
    if supervisor and supervisor.accept(
        result.get("observe"), turn, question, current.remaining
    ):
        st.rerun()
    return None
