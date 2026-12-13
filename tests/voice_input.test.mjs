import {test} from "node:test";
import assert from "node:assert/strict";
import mount from "../voice_input.mjs";

function setup({ extra = {}, deny = false, support = true, synth, autoplay = false, monitor = false } = {}) {
  const elements = {}, events = [], tracks = [], requests = [];
  const parentElement = {querySelector(selector) {
    return elements[selector] ??= {value: "", setAttribute() {}};
  }};
  let speech;
  class Recognition {
    start() { speech = this; }
    stop() { this.onend(); }
    abort() { this.aborted = true; }
  }
  globalThis.window = {SpeechRecognition: support && Recognition, addEventListener(){}, removeEventListener(){}};
  window.speechSynthesis = synth;
  window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
  globalThis.document = {addEventListener(){}, removeEventListener(){}};
  Object.defineProperty(navigator, "mediaDevices", {configurable:true, value:{
    async getUserMedia(options) {
      requests.push(options);
      if (deny) throw new Error();
      const track = {stop(){ this.stopped = true; }};
      tracks.push(track);
      return {getTracks:()=>[track], getVideoTracks:()=>[track]};
    }
  }});
  const render = reply => mount({parentElement, data:{turn:"2_1", limit:600,question:"你负责的项目是什么？",autoplay,monitor,reply,...extra},
    setTriggerValue:(name, value)=>events.push([name,value])});
  const close = render();
  return {elements, events, tracks, requests, close, render, speech:()=>speech};
}

test("首页只申请一次音视频权限并释放设备，不录音或提交", async () => {
  const {events,requests,tracks,speech,render,close} = setup({extra:{probe:true}});
  render();
  await Promise.resolve();
  assert.deepEqual(requests,[{audio:true,video:false},{audio:false,video:true}]);
  assert.equal(tracks.length,2);
  assert.ok(tracks.every(t=>t.stopped));
  assert.equal(speech(),undefined);
  assert.equal(events.length,0);
  close();
});

test("练习语音只在确认后填入草稿，不上传中间结果", async () => {
  const {elements:e,events,speech,close}=setup({extra:{dictate:true,targets:["初答"],limits:[600]}});
  assert.ok(e["#camera"].hidden && e["#reading"].hidden);
  await e["#mic"].onclick();
  speech().onresult({results:[[{transcript:"我清洗了虚构数据"}]]});
  await e["#mic"].onclick();
  assert.equal(events.length,0);
  e["#send"].onclick();
  assert.deepEqual(events,[["submit",{turn:"2_1",target:0,text:"我清洗了虚构数据"}]]);
  close();
});

test("仅连续两次跑题打断，保留草稿且不自动提交", async t => {
  t.mock.timers.enable({apis:["Date","setInterval","setTimeout"]});
  const {elements:e,speech,events,render,close} = setup({monitor:true});
  e.textarea.value = "手动输入";
  await e["#mic"].onclick();
  const talk = text => speech().onresult({results:[[{transcript:text}]]});
  talk("虚构".repeat(21));
  t.mock.timers.tick(10000);
  assert.equal(events[0][0],"observe");
  assert.equal(events[0][1].text,"虚构".repeat(21));
  render({seq:1, turn:"2_1", status:"off_topic"});
  assert.ok(!speech().aborted);
  talk("虚构".repeat(150));
  t.mock.timers.tick(10000);
  assert.equal(events[1][1].text.length,240);
  render({seq:2,turn:"2_1",status:"off_topic"});
  assert.ok(speech().aborted);
  assert.equal(e.textarea.value,"手动输入" + "虚构".repeat(150));
  assert.match(e["#hint"].textContent,/回到/);
  assert.equal(events.length,2);
  close();
});

test("训练建议仅随提交传递，不在录音中打断", async t => {
  t.mock.timers.enable({apis:["Date","setInterval","setTimeout"]});
  const {elements:e,speech,events,render,close}=setup({monitor:true});
  await e["#mic"].onclick();
  speech().onresult({results:[[{transcript:"这是一段虚构的具体回答，用来验证当前题的提问策略。".repeat(2)}]]});
  t.mock.timers.tick(10000);
  render({seq:1,turn:"2_1",status:"probe"});
  assert.ok(!speech().aborted);
  await e["#mic"].onclick();
  e["#send"].onclick();
  assert.equal(events.at(-1)[1].strategy,"probe");
  close();
});

test("沉默本地判断，停止后忽略迟到的监督", async t => {
  t.mock.timers.enable({apis:["Date","setInterval","setTimeout"]});
  const {elements:e,speech,events,render,close} = setup({monitor:true});
  await e["#mic"].onclick();
  t.mock.timers.tick(12000);
  assert.equal(events.length,0);
  assert.ok(speech().aborted);
  await e["#mic"].onclick();
  t.mock.timers.tick(20000);
  close();
  const other = setup({monitor:true});
  await other.elements["#mic"].onclick();
  other.speech().onresult({results:[[{transcript:"示例".repeat(25)}]]});
  t.mock.timers.tick(10000);
  await other.elements["#mic"].onclick();
  other.render({turn:"2_1",seq:1,status:"repeat"});
  assert.ok(!other.speech().aborted);
  other.close();
});

test("独立授权，修改草稿后只发送一次文字", async () => {
  const {elements:e, requests, tracks, events, speech, close} = setup();
  assert.equal(requests.length,0);
  await e["#camera"].onclick();
  await e["#mic"].onclick();
  assert.equal(requests[0].audio,false);
  assert.equal(requests[1].video,false);
  assert.ok(tracks[1].stopped);
  assert.equal(speech().lang,"zh-CN");
  speech().onresult({results:[[{transcript:"虚构"}],[{transcript:"项目"}]]});
  assert.equal(e.textarea.value,"虚构项目");
  assert.ok(e["#send"].disabled);
  await e["#mic"].onclick();
  assert.equal(events.length,0);
  for (const value of ["\u200b", "！？", "啊".repeat(600)]) {
    e.textarea.value=value;
    e.textarea.oninput();
    assert.ok(e["#send"].disabled);
  }
  e.textarea.value="甲".repeat(601);
  e.textarea.oninput();
  assert.ok(e["#send"].disabled);
  e.textarea.value="修订后的虚构回答";
  e.textarea.oninput();
  e["#send"].onclick();
  e["#send"].onclick();
  assert.deepEqual(events,[["submit",{turn:"2_1",text:"修订后的虚构回答"}]]);
  assert.ok(tracks[0].stopped);
  close();
});

test("拒绝授权和不支持识别时不提交", async () => {
  const {elements:e,events,close} = setup({deny:true});
  await e["#camera"].onclick();
  await e["#mic"].onclick();
  assert.match(e["#status"].textContent,/权限/);
  assert.match(e["#cameraStatus"].textContent,/权限/);
  assert.equal(events.length,0);
  close();
  const other=setup({support:false});
  assert.ok(other.elements["#mic"].disabled);
  other.close();
});

test("退出面试中止识别并关闭摄像头，迟到的授权也会释放", async () => {
  const {elements:e,tracks,speech,close}=setup();
  await e["#camera"].onclick();
  await e["#mic"].onclick();
  close();
  assert.ok(speech().aborted && tracks.every(t=>t.stopped));
  const late=setup();
  const pending=late.elements["#camera"].onclick();
  late.close();
  await pending;
  assert.ok(late.tracks[0].stopped);
});


test("中文问题按朗读进度显示，开麦前停止播放", async () => {
  const synth = { speak(s) { this.active = s; s.onstart(); }, cancel() { this.active = null; } };
  const {elements:e,close,requests} = setup({synth,autoplay:true});
  const first = synth.active;
  assert.equal(first.lang,"zh-CN");
  assert.equal(first.rate,1);
  assert.equal(requests.length,0);
  assert.equal(e["#question"].textContent,"你");
  first.onboundary({charIndex:4});
  assert.equal(e["#question"].textContent,"你负责的项");
  first.onend();
  assert.equal(e["#question"].textContent,first.text);
  e["#play"].onclick();
  assert.notEqual(synth.active,first);
  await e["#mic"].onclick();
  assert.equal(synth.active,null);
  assert.ok(e["#play"].disabled);
  assert.equal(e["#question"].textContent,first.text);
  close();
});

test("自动播放受限、跳过和重新挂载时仍可阅读", () => {
  let calls = 0;
  const synth = { speak(s) { calls++; s.onerror(); }, cancel() {} };
  const first = setup({synth, autoplay:true});
  assert.match(first.elements["#playStatus"].textContent,/未能播放/);
  first.elements["#skip"].onclick();
  assert.equal(first.elements["#question"].textContent,"你负责的项目是什么？");
  first.close();
  const next = setup({synth});
  assert.equal(calls,1);
  assert.equal(next.elements["#question"].textContent,"你负责的项目是什么？");
  next.close();
});

test("无合成服务时也会逐字显示，退出时清理定时器", t => {
  t.mock.timers.enable({apis:["setTimeout"]});
  const {elements:e,close} = setup({autoplay:true});
  assert.ok(e["#play"].disabled);
  assert.equal(e["#question"].textContent,"你");
  t.mock.timers.tick(235);
  assert.equal(e["#question"].textContent,"你负");
  close();
  t.mock.timers.tick(2000);
  assert.equal(e["#question"].textContent,"你负责的项目是什么？");
});
