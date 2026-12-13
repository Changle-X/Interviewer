"""浏览器端预览和语音识别。只在用户确认发送后接收文字。"""

from pathlib import Path

import streamlit as st

from interviewer import MAX_ANSWER

_media = st.components.v2.component(
    "interview_media",
    js=Path(__file__).with_name("voice_input.mjs").read_text(encoding="utf-8"),
    html="""
    <div class="controls">
      <button id="mic" type="button">开始语音输入</button>
      <button id="camera" type="button">开启摄像头</button>
    </div>
    <small id="cameraStatus" role="status"></small>
    <video hidden muted autoplay playsinline aria-label="本人预览"></video>
    <small id="status" role="status"></small>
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
    .controls {display:flex; align-items:center; flex-wrap:wrap; gap:0.6rem;}
    button {font:inherit; font-size:.94rem; cursor:pointer; color:#106a59;
            background:white; border:1px solid #a3c9bd; border-radius:.65rem; padding:.55rem 1rem;}
    button:hover {background:#e4f2ec;}
    #mic, #send {background:#106a59; color:white;}
    #mic[aria-pressed=true] {background:#a43333;}
    button:disabled {opacity:.5; cursor:default;}
    #count {margin-right:auto;}
    small:not(:empty) {display:block; margin:.45rem 0; line-height:1.5;}
    video {width:min(100%, 280px); border-radius:12px; transform:scaleX(-1);}
    textarea {font:inherit; width:100%; box-sizing:border-box; padding:.8rem;
              border-radius:.7rem; border:1px solid #a3c9bd; margin-bottom:.4rem;}
    """,
)


def voice_input(round_id: int, index: int) -> str | None:
    turn = f"{round_id}_{index}"
    result = _media(
        key=f"voice_{turn}",
        data={"turn": turn, "limit": MAX_ANSWER},
        on_submit_change=lambda: None,
    )
    event = result.get("submit")
    if isinstance(event, dict) and event.get("turn") == turn:
        text = event.get("text")
        if isinstance(text, str):
            return text
    return None
