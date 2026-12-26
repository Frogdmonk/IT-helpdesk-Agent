"use strict";

const $ = (id) => document.getElementById(id);
const log = $("log");
const talk = $("talk");
const MIN_RECORDING_MS = 400;
const MAX_RECORDING_MS = 60000;
const BLOCKED = {
  injection: "Blocked by the safety check",
  off_topic: "Outside HR and IT",
  guard_error: "Safety check unavailable",
};

let sessionId = crypto.randomUUID();
let busy = false;
let player = null;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

// Shows **bold** and "- " lists. Everything is added as text, never as HTML.
function addFormatted(parent, text) {
  let list = null;
  for (const line of text.split("\n")) {
    if (!line.trim()) { list = null; continue; }
    const bullet = line.match(/^\s*(?:[-*]|\d+\.)\s+(.*)/);
    const target = element(bullet ? "li" : "p");
    (bullet ? bullet[1] : line).split(/\*\*(.+?)\*\*/).forEach((part, index) => {
      target.append(index % 2 ? element("strong", part) : part);
    });
    if (bullet) {
      if (!list) { list = element("ul"); parent.append(list); }
      list.append(target);
    } else {
      list = null;
      parent.append(target);
    }
  }
}

function show(node) {
  $("welcome").hidden = true;
  log.append(node);
  node.scrollIntoView({ block: "end" });
}

function showQuestion(text) {
  const node = element("article", "", "you");
  node.append(element("p", text));
  show(node);
}

function showAnswer(reply) {
  const blocked = BLOCKED[reply.outcome];
  const node = element("article", "", blocked ? "agent blocked" : "agent");
  if (blocked) node.append(element("p", blocked, "note"));
  addFormatted(node, reply.answer);
  if (reply.sources.length) {
    const sources = element("ul", "", "sources");
    for (const s of reply.sources) {
      sources.append(element("li", `[${s.number}] ${s.document}, ${s.section}`));
    }
    node.append(sources);
  }
  show(node);
}

function stopSpeaking() {
  if (player) player.pause();
  player = null;
  window.speechSynthesis?.cancel();
}

function speakInBrowser(text) {
  if (!window.speechSynthesis) return;
  const speech = new SpeechSynthesisUtterance(text);
  speech.lang = "en-IN";
  window.speechSynthesis.speak(speech);
}

function speak(reply) {
  if (!reply.audio_base64) { speakInBrowser(reply.spoken); return; }
  player = new Audio(`data:audio/wav;base64,${reply.audio_base64}`);
  player.play().catch(() => speakInBrowser(reply.spoken));
}

async function send(url, options) {
  const usedSession = sessionId;
  busy = true;
  document.querySelectorAll("footer button, #examples button").forEach((b) => { b.disabled = true; });
  $("status").textContent = "Working on it…";
  try {
    const response = await fetch(url, { method: "POST", ...options });
    if (!response.ok) throw new Error(`Request failed (${response.status})`);
    const reply = await response.json();
    $("status").textContent = "";
    return usedSession === sessionId ? reply : null; // the user switched person meanwhile
  } catch {
    $("status").textContent = "Couldn't get an answer. Check that the app is running and try again.";
    return null;
  } finally {
    busy = false;
    document.querySelectorAll("footer button, #examples button").forEach((b) => { b.disabled = false; });
  }
}

async function ask(message) {
  if (busy || !message.trim()) return;
  stopSpeaking();
  showQuestion(message);
  const reply = await send("/api/chat", {
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, actor_id: $("persona").value, session_id: sessionId }),
  });
  if (reply) showAnswer(reply);
}

async function askAloud(blob) {
  const form = new FormData();
  form.append("audio", blob, "question");
  form.append("actor_id", $("persona").value);
  form.append("session_id", sessionId);
  const reply = await send("/api/voice", { body: form });
  if (!reply) return;
  if (reply.transcript) showQuestion(reply.transcript);
  showAnswer(reply);
  speak(reply);
}

let recorder = null;
let held = false;

async function startRecording() {
  if (busy || held) return;
  held = true;
  stopSpeaking();
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch {
    held = false;
    $("status").textContent = "Microphone is blocked. Allow it in the browser, or type instead.";
    return;
  }
  if (!held) { stream.getTracks().forEach((t) => t.stop()); return; } // released while asking
  const type = ["audio/webm", "audio/mp4"].find((t) => MediaRecorder.isTypeSupported(t));
  const chunks = [];
  const started = Date.now();
  recorder = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
  const timer = setTimeout(stopRecording, MAX_RECORDING_MS);
  recorder.ondataavailable = (event) => chunks.push(event.data);
  recorder.onstop = () => {
    clearTimeout(timer);
    stream.getTracks().forEach((t) => t.stop());
    talk.classList.remove("recording");
    $("talk-label").textContent = "Hold to talk";
    if (Date.now() - started < MIN_RECORDING_MS) {
      $("status").textContent = "Hold the button while you speak.";
      return;
    }
    askAloud(new Blob(chunks, { type: recorder.mimeType }));
  };
  recorder.start();
  talk.classList.add("recording");
  $("talk-label").textContent = "Listening… release to send";
  $("status").textContent = "";
}

function stopRecording() {
  held = false;
  if (recorder?.state === "recording") recorder.stop();
}

talk.addEventListener("pointerdown", (event) => {
  talk.setPointerCapture(event.pointerId);
  startRecording();
});
talk.addEventListener("pointerup", stopRecording);
talk.addEventListener("pointercancel", stopRecording);
talk.addEventListener("keydown", (event) => {
  if ([" ", "Enter"].includes(event.key) && !event.repeat) { event.preventDefault(); startRecording(); }
});
talk.addEventListener("keyup", (event) => { if ([" ", "Enter"].includes(event.key)) stopRecording(); });
talk.addEventListener("blur", stopRecording);

$("form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (busy) return;
  const message = $("message").value;
  $("message").value = "";
  ask(message);
});
$("examples").addEventListener("click", (event) => {
  if (event.target.tagName === "BUTTON") ask(event.target.textContent);
});
$("persona").addEventListener("change", () => {
  stopSpeaking();
  sessionId = crypto.randomUUID();
  log.querySelectorAll("article").forEach((node) => node.remove());
  $("welcome").hidden = false;
});

fetch("/api/personas").then((r) => r.json()).then((people) => {
  for (const p of people) {
    const role = p.role === "hr" ? "HR admin" : p.role;
    const option = element("option", `${p.name} (${p.id}, ${role})`);
    option.value = p.id;
    $("persona").append(option);
  }
});
