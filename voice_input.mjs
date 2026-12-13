export default function mount({ parentElement, data, setTriggerValue }) {
  const find = selector => parentElement.querySelector(selector);
  const mic = find("#mic"), camera = find("#camera"), video = find("video");
  const status = find("#status"), preview = find("#cameraStatus");
  const editor = find("#editor"), draft = find("textarea"), count = find("#count");
  const send = find("#send"), discard = find("#discard");
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const devices = navigator.mediaDevices;
  if (data.probe) {
    for (const selector of ["#reading", "#mic", "#camera"]) find(selector).hidden = true;
    // 独立请求，任一设备缺失不影响另一项。即使页面已离开也释放迟到的音视频流。
    if (!parentElement.probed && devices?.getUserMedia) {
      parentElement.probed = true;
      const probe = async options => {
        try {
          const stream = await devices.getUserMedia(options);
          stream.getTracks().forEach(track => track.stop());
        } catch { /* 拒绝授权不影响文字输入，使用设备时仍可重试。 */ }
      };
      void Promise.all([probe({audio:true,video:false}), probe({audio:false,video:true})]);
    }
    return () => {};
  }
  let recognition = null, generation = 0, sent = false, timer;
  // Streamlit 在同一题重绘时复用现有麦克风、未提交草稿和计时器。
  const previous = parentElement.interviewController;
  if (previous && previous.turn === data.turn && previous.draft === draft) {
    previous.update(data, setTriggerValue);
    return previous.cleanup;
  }
  previous?.destroy();
  const hint = find("#hint");
  const target = find("#target");
  if (data.dictate) {
    find("#reading").hidden = camera.hidden = true;
    mic.textContent = "语音输入";
    send.textContent = data.targets.length ? "填入草稿" : "发送回答";
    if (data.targets.length > 1) {
      target.hidden = false;
      target.replaceChildren(...data.targets.map(label => new Option(label)));
      target.onchange = update;
    }
  }
  let interval, began, lastWord, checked, pending, consumed = 0, spoken = "";
  let seq = 0, breaks = 0, cooldown = 0, disabled = false, strikes = 0;
  let durationWarned = false, disposal, strategy;
  const prompts = {
    silence: ["还需要时间思考吗？准备好后请继续。", "可以先说一个具体场景。你当时遇到了什么问题？"],
    long: ["请简要总结你的回答。", "试着用一句话总结结论和依据。"],
    off_topic: ["我先打断一下，请回到刚才的问题。", "先停一下。试着用一句话直接回答原问题，再补充例子。"],
    repeat: ["这部分已经说过了，请补充新的信息。", "换个角度，举一个具体例子来支撑你的观点。"],
    stuck: ["可以说说你的思路，或者说明暂时不会。", "先说你确定的部分。还需要哪些信息才能继续？"]
  };

  function interrupt(kind) {
    if (!recognition || mic.disabled || sent || breaks >= 2 || Date.now() < cooldown) return;
    strategy = kind;
    breaks++;
    cooldown = Date.now() + 20000;
    const message = prompts[kind][data.coach ? 1 : 0];
    cancel("已暂停，草稿已保留。点击开始语音输入继续，或编辑后发送。");
    hint.textContent = message;
    if (canSpeak) {
      stopReading();
      const line = new window.SpeechSynthesisUtterance(message);
      line.lang = "zh-CN";
      utterance = line;
      line.onend = line.onerror = () => { if (utterance === line) stopReading(); };
      try { synth.speak(line); } catch { stopReading(); }
    }
  }

  function receive(reply) {
    if (!pending || !reply || reply.turn !== data.turn || reply.seq !== pending.seq) return;
    const age = Date.now() - pending.at;
    pending = null;
    if (!recognition || mic.disabled || age >= 10000 || sent) return;
    if (["probe","simplify","switch"].includes(reply.status)) strategy = reply.status;
    if (reply.status === "limit") {
      disabled = true;
      hint.textContent = "本场实时分析已暂停，仍可继续作答。";
    }
    strikes = reply.status === "off_topic" ? strikes + 1 : 0;
    if (strikes >= 2 || reply.status === "repeat" || reply.status === "stuck") interrupt(reply.status);
  }

  function observe() {
    const now = Date.now();
    if (!recognition || sent || mic.disabled || breaks >= 2 || now < cooldown) return;
    if (now - lastWord >= 12000) return interrupt("silence");
    if (!durationWarned && now - began >= 120000) {
      durationWarned = true;
      return interrupt("long");
    }
    if (pending && now - pending.at >= 10000) { pending = null; strikes = 0; }
    if (disabled || pending || now - checked < 10000) return;
    // 用户手动编辑过的旧草稿不能混进本次语音片段。
    const chars = Array.from(spoken.trim());
    if (chars.length - consumed < 40) return;
    checked = now;
    consumed = chars.length;
    pending = {seq: ++seq, at: now};
    setTriggerValue("observe", {turn: data.turn, seq, text: chars.slice(-240).join("")});
  }

  function destroy() {
    clearTimeout(disposal);
    window.removeEventListener("pagehide", release);
    document.removeEventListener("visibilitychange", visibility);
    release();
    if (parentElement.interviewController === controller) delete parentElement.interviewController;
  }
  const controller = {
    turn: data.turn, draft, destroy,
    update(next, trigger) {
      clearTimeout(disposal);
      setTriggerValue = trigger;
      receive(next.reply);
    },
    cleanup() {
      if (data.monitor && (parentElement.host || parentElement).isConnected) {
        disposal = setTimeout(destroy, 0);
      } else destroy();
    }
  };
  parentElement.interviewController = controller;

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
    const limit = data.limits?.[target.selectedIndex > 0 ? target.selectedIndex : 0] ?? data.limit;
    count.textContent = length + " / " + limit + (length > limit ? "，请精简" : "");
    const compact = draft.value.replace(/[\u115f\u1160\u3164\uffa0]/gu, "").replace(/[^\p{L}\p{N}]/gu, "");
    const invalid = !compact || /^(.{1,8})\1{5,}$/u.test(compact);
    if (invalid && length) count.textContent += "，请填写有效回答";
    draft.readOnly = !!recognition;
    send.disabled = sent || !!recognition || invalid || length > limit;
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
    clearInterval(interval);
    pending = null;
    strikes = 0;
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
      if (data.monitor) {
        began = lastWord = checked = Date.now();
        consumed = 0;
        spoken = "";
        interval = setInterval(observe, 1000);
        hint.textContent = disabled ? "仅本地提醒" : "实时监督已开启 · 不会自动提交回答";
      }
      speech.onresult = event => {
        if (recognition !== speech) return;
        spoken = Array.from(event.results, result => result[0].transcript).join("");
        const next = prefix + spoken;
        if (draft.value !== next) lastWord = Date.now();
        draft.value = next;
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
    hint.textContent = "";
    strategy = undefined;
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
    const event = {turn:data.turn, text:draft.value};
    if (data.monitor && strategy) event.strategy = strategy;
    if (data.dictate) event.target = target.selectedIndex > 0 ? target.selectedIndex : 0;
    setTriggerValue("submit", event);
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
  return controller.cleanup;
}
