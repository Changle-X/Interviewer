import {test} from "node:test";
import assert from "node:assert/strict";
import mount from "../voice_input.mjs";

function setup({ deny = false, support = true, synth, autoplay = false } = {}) {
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
  const close = mount({parentElement, data:{turn:"2_1", limit:600,question:"你负责的项目是什么？",autoplay},
    setTriggerValue:(name, value)=>events.push([name,value])});
  return {elements, events, tracks, requests, close, speech:()=>speech};
}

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
