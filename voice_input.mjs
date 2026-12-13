export default function mount({ parentElement, data, setTriggerValue }) {
  const find = selector => parentElement.querySelector(selector);
  const mic = find("#mic"), camera = find("#camera"), video = find("video");
  const status = find("#status"), preview = find("#cameraStatus");
  const editor = find("#editor"), draft = find("textarea"), count = find("#count");
  const send = find("#send"), discard = find("#discard");
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const devices = navigator.mediaDevices;
  let recognition = null, generation = 0, sent = false, timer;

  const output = find("#question"), play = find("#play"), skip = find("#skip");
  const playStatus = find("#playStatus");
  const synth = window.speechSynthesis;
  const canSpeak = !!(synth && window.SpeechSynthesisUtterance);
  const question = data.question || "";
  const chars = Array.from(question);
  let utterance = null, tick, watchdog, shown = 0;

  function reveal(n) {
    shown = Math.min(chars.length, Math.max(shown, n));
    output.textContent = chars.slice(0, shown).join("");
    skip.hidden = shown === chars.length && !utterance;
  }

  function stopReading() {
    clearTimeout(tick);
    clearTimeout(watchdog);
    const active = utterance;
    utterance = null;
    if (active) synth.cancel();
    reveal(chars.length);
    play.textContent = "重新朗读";
    playStatus.textContent = "";
  }

  // 部分语音引擎不提供词边界事件。用每秒约四个汉字的节奏补齐显示。
  function advance() {
    reveal(shown + 1);
    if (shown < chars.length) {
      const pause = /[，、；：。！？]/.test(chars[shown - 1]);
      tick = setTimeout(advance, pause ? 410 : 235);
    }
  }

  function readQuestion() {
    clearTimeout(tick);
    shown = 0;
    advance();
    if (!canSpeak) {
      playStatus.textContent = "此浏览器不支持朗读，已切换为文字。";
      return;
    }
    const speech = new window.SpeechSynthesisUtterance(question);
    utterance = speech;
    speech.lang = "zh-CN";
    speech.rate = 1;
    play.textContent = "停止朗读";
    const blocked = () => {
      if (utterance !== speech) return;
      clearTimeout(watchdog);
      utterance = null;
      synth.cancel();
      play.textContent = "朗读问题";
      playStatus.textContent = "未能播放，请点击朗读问题或查看文字。";
    };
    speech.onstart = () => {
      if (utterance !== speech) return;
      clearTimeout(watchdog);
      watchdog = setTimeout(stopReading, 8000 + chars.length * 550);
    };
    speech.onboundary = event => {
      if (utterance !== speech || !Number.isInteger(event.charIndex)) return;
      clearTimeout(tick);
      reveal(Array.from(question.slice(0, event.charIndex)).length + 1);
      if (shown < chars.length) tick = setTimeout(advance, 235);
    };
    speech.onend = () => {
      if (utterance !== speech) return;
      utterance = null;
      stopReading();
    };
    speech.onerror = blocked;
    watchdog = setTimeout(blocked, 4000);
    try { synth.speak(speech); } catch { blocked(); }
  }

  play.disabled = !canSpeak;
  play.onclick = () => utterance ? stopReading() : readQuestion();
  skip.onclick = stopReading;
  if (data.autoplay && question && !document.hidden) readQuestion();
  else reveal(chars.length);

  function update() {
    play.disabled = !canSpeak || sent || !!recognition || mic.disabled && !!Recognition && !!devices?.getUserMedia;
    const length = Array.from(draft.value).length;
    count.textContent = length + " / " + data.limit + (length > data.limit ? "，请精简" : "");
    const compact = draft.value.replace(/[\u115f\u1160\u3164\uffa0]/gu, "").replace(/[^\p{L}\p{N}]/gu, "");
    const invalid = !compact || /^(.{1,8})\1{5,}$/u.test(compact);
    if (invalid && length) count.textContent += "，请填写有效回答";
    draft.readOnly = !!recognition;
    send.disabled = sent || !!recognition || invalid || length > data.limit;
    discard.disabled = !!recognition || sent;
  }

  function stopCamera() {
    video.srcObject?.getTracks().forEach(track => track.stop());
    video.srcObject = null;
    video.hidden = true;
    camera.textContent = "开启摄像头";
    camera.setAttribute("aria-pressed", "false");
    preview.textContent = "";
  }

  camera.onclick = async () => {
    if (video.srcObject) return stopCamera();
    const ticket = generation;
    camera.disabled = true;
    preview.textContent = "请允许浏览器使用摄像头。";
    try {
      const stream = await devices.getUserMedia({ video: { facingMode: "user" }, audio: false });
      if (ticket !== generation) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      video.muted = true;
      video.srcObject = stream;
      video.hidden = false;
      camera.textContent = "关闭摄像头";
      camera.setAttribute("aria-pressed", "true");
      preview.textContent = "仅本人预览";
      stream.getVideoTracks()[0].onended = () => {
        if (video.srcObject === stream) stopCamera();
      };
    } catch {
      if (ticket === generation) preview.textContent = "摄像头不可用，请检查权限或设备。仍可独立使用语音。";
    } finally {
      if (ticket === generation) camera.disabled = false;
    }
  };

  function finish(message) {
    clearTimeout(timer);
    recognition = null;
    mic.disabled = false;
    mic.textContent = "开始语音输入";
    mic.setAttribute("aria-pressed", "false");
    status.textContent = message;
    update();
  }

  function cancel(message) {
    const active = recognition;
    finish(message);
    active?.abort();
  }

  mic.onclick = async () => {
    if (recognition) {
      mic.disabled = true;
      status.textContent = "正在整理识别结果…";
      timer = setTimeout(() => cancel("识别已停止，请核对草稿。"), 4000);
      try { recognition.stop(); } catch { cancel("已停止，请检查草稿。"); }
      return;
    }
    const ticket = generation;
    mic.disabled = true;
    stopReading();
    play.disabled = true;
    status.textContent = "请允许浏览器使用麦克风。";
    try {
      // 只用音轨申请权限，识别服务自行管理其麦克风。
      const probe = await devices.getUserMedia({ audio: true, video: false });
      probe.getTracks().forEach(track => track.stop());
      if (ticket !== generation) return;
      const speech = new Recognition();
      recognition = speech;
      speech.lang = "zh-CN";
      speech.continuous = true;
      speech.interimResults = true;
      const prefix = draft.value;
      speech.onresult = event => {
        if (recognition !== speech) return;
        draft.value = prefix + Array.from(event.results, result => result[0].transcript).join("");
        update();
      };
      speech.onerror = event => {
        if (recognition !== speech) return;
        const hints = {
          "not-allowed": "请在浏览器中允许麦克风权限。",
          "audio-capture": "请检查麦克风连接和权限。",
          "no-speech": "未检测到语音，请重试。",
          "network": "语音识别服务连接失败，请检查网络。"
        };
        cancel((hints[event.error] || "语音识别不可用。") + "也可以直接打字。");
      };
      speech.onend = () => {
        if (recognition === speech) finish("识别已停止。可以修改、继续口述或发送。");
      };
      editor.hidden = false;
      status.textContent = "正在听，请用普通话回答。说完后点击停止。";
      mic.textContent = "停止语音输入";
      mic.setAttribute("aria-pressed", "true");
      mic.disabled = false;
      update();
      speech.start();
    } catch {
      if (ticket === generation) finish("无法使用麦克风或语音识别服务，请检查权限或使用文字输入。");
    }
  };

  function release() {
    generation++;
    stopReading();
    stopCamera();
    cancel("");
    mic.disabled = !Recognition || !devices?.getUserMedia;
    camera.disabled = !devices?.getUserMedia;
  }
  draft.oninput = update;
  discard.onclick = () => {
    draft.value = "";
    editor.hidden = true;
    status.textContent = "";
    update();
  };
  send.onclick = () => {
    if (sent || send.disabled) return;
    sent = true;
    release();
    mic.disabled = camera.disabled = true;
    setTriggerValue("submit", { turn: data.turn, text: draft.value });
  };
  const visibility = () => { if (document.hidden) release(); };
  window.addEventListener("pagehide", release);
  document.addEventListener("visibilitychange", visibility);
  if (!devices?.getUserMedia) {
    mic.disabled = camera.disabled = true;
    status.textContent = "设备访问不可用，请使用 HTTPS 或本机地址。仍可打字回答。";
  } else if (!Recognition) {
    mic.disabled = true;
    status.textContent = "当前浏览器不支持语音识别，仍可打字回答。";
  }
  return () => {
    window.removeEventListener("pagehide", release);
    document.removeEventListener("visibilitychange", visibility);
    release();
  };
}
