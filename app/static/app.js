"use strict";

const $ = (id) => document.getElementById(id);
const talk = $("talk");
const MIN_RECORDING_MS = 400;
const MAX_RECORDING_MS = 60000;
const REFUSED_TONE_MS = 4000;
const LABELS = {
  idle: "Hold to talk",
  listening: "Listening, release to send",
  thinking: "Thinking",
  speaking: "Hold to interrupt",
};

let sessionId = crypto.randomUUID();
let busy = false;

function setState(state) {
  document.body.dataset.state = state;
  $("talk-label").textContent = LABELS[state];
  $("persona").disabled = state === "listening"; // a recording belongs to one person
  if (state === "listening" || state === "thinking") delete document.body.dataset.tone;
  if (state === "idle" || state === "thinking") orb.rest();
}

// Moves between the opening screen and the conversation, carrying the droplet across.
function setOpening(isOpening) {
  if (document.body.classList.contains("empty") === isOpening) return;
  const droplet = $("orb");
  const from = droplet.getBoundingClientRect();
  document.body.classList.toggle("empty", isOpening);
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const to = droplet.getBoundingClientRect();
  const x = from.x + from.width / 2 - (to.x + to.width / 2);
  const y = from.y + from.height / 2 - (to.y + to.height / 2);
  droplet.animate(
    [{ transform: `translate(${x}px, ${y}px) scale(${from.width / to.width})` }, { transform: "none" }],
    { duration: 800, easing: "cubic-bezier(.22, 1, .3, 1)" },
  );
}

function startTurn(text) {
  setOpening(false);
  return transcript.startTurn(text);
}

function showAnswer(turn, reply, spoken) {
  if (["injection", "off_topic", "guard_error"].includes(reply.outcome)) {
    document.body.dataset.tone = "refused";
    setTimeout(() => { delete document.body.dataset.tone; }, REFUSED_TONE_MS);
  }
  return turn.answer(reply, { spoken, onConfirm: () => ask("Yes") });
}

function sayAnswer(turn, reply) {
  speaker.speak(
    reply,
    (level) => { setState("speaking"); orb.follow(level); },
    showAnswer(turn, reply, true),
    () => { if (document.body.dataset.state === "speaking") setState("idle"); },
  );
}

function setBusy(value) {
  busy = value;
  document.querySelectorAll("button").forEach((button) => { button.disabled = value; });
}

// Reads the reply line by line. Returns the final result.
async function readEvents(response, onEvent) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let waiting = "";
  let result = null;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    const lines = (waiting + value).split("\n");
    waiting = lines.pop();
    for (const event of lines.map((line) => JSON.parse(line))) {
      if (event.type === "result") result = event.result;
      else onEvent(event);
    }
  }
  if (!result) throw new Error("The reply ended early");
  return result;
}

async function send(url, options, turn) {
  const usedSession = sessionId;
  setBusy(true);
  setState("thinking");
  $("status").textContent = "";
  try {
    const headers = { ...options.headers, Accept: "application/x-ndjson" };
    const response = await fetch(url, { method: "POST", ...options, headers });
    if (!response.ok) throw new Error(`Request failed (${response.status})`);
    const reply = await readEvents(response, (event) => {
      if (event.type === "step") {
        turn.step(event);
        if (event.status === "running") $("talk-label").textContent = event.label;
      }
      if (event.type === "transcript") turn.setQuestion(event.text, false);
    });
    return usedSession === sessionId ? reply : null; // the user switched person meanwhile
  } catch {
    $("status").textContent = "Couldn't get an answer. Check that the app is running, then try again.";
    return null;
  } finally {
    turn.finishSteps();
    setBusy(false);
    setState("idle");
  }
}

async function ask(message) {
  if (busy || held || !message.trim()) return;
  speaker.stop();
  const turn = startTurn(message);
  const reply = await send("/api/chat", {
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, actor_id: $("persona").value, session_id: sessionId }),
  }, turn);
  if (reply) showAnswer(turn, reply, false);
}

async function askAloud(blob, turn) {
  const form = new FormData();
  form.append("audio", blob, "question");
  form.append("actor_id", $("persona").value);
  form.append("session_id", sessionId);
  const reply = await send("/api/voice", { body: form }, turn);
  if (!reply?.transcript) turn.dropPreview(); // the server heard nothing, or never answered
  if (!reply) return;
  sayAnswer(turn, reply);
}

let recorder = null;
let held = false;
let presses = 0;

async function startRecording() {
  if (busy || held) return;
  held = true;
  presses += 1;
  const press = presses;
  speaker.stop();
  $("status").textContent = "";
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch {
    if (press !== presses) return;
    held = false;
    $("status").textContent = "Microphone is blocked. Allow it in the browser, or type instead.";
    return;
  }
  if (!held || busy || press !== presses) { // released, or overtaken, while the microphone opened
    stream.getTracks().forEach((track) => track.stop());
    if (!held && !busy) $("status").textContent = "Microphone is ready. Hold while you speak.";
    return;
  }

  const turn = startTurn("");
  turn.setQuestion("…", true);
  const stopWords = startLiveWords((words) => turn.setQuestion(words, true));
  const type = ["audio/webm", "audio/mp4"].find((t) => MediaRecorder.isTypeSupported(t));
  const chunks = [];
  const started = Date.now();
  const current = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
  recorder = current;
  const timer = setTimeout(stopRecording, MAX_RECORDING_MS);
  current.ondataavailable = (event) => chunks.push(event.data);
  current.onstop = () => {
    clearTimeout(timer);
    stopWords();
    stream.getTracks().forEach((track) => track.stop());
    setState("idle");
    if (Date.now() - started < MIN_RECORDING_MS) {
      turn.remove();
      setOpening(transcript.isEmpty);
      $("status").textContent = "Hold while you speak, then release.";
      return;
    }
    askAloud(new Blob(chunks, { type: current.mimeType }), turn);
  };
  current.start();
  setState("listening");
  orb.follow(loudness(getAudioContext().createMediaStreamSource(stream)));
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
talk.addEventListener("contextmenu", (event) => event.preventDefault()); // long press on phones
talk.addEventListener("keydown", (event) => {
  if (event.key !== "Enter") return;
  event.preventDefault();
  if (!event.repeat) startRecording();
});
talk.addEventListener("keyup", (event) => { if (event.key === "Enter") stopRecording(); });
talk.addEventListener("blur", stopRecording);

// Hold Space anywhere to talk, unless it has another job: typing, or pressing a focused control.
let spaceHeld = false;

function spaceMeansTalk(target) {
  if (target === talk) return true;
  if (target === $("message")) return target.value === "";
  return !target.closest("input, select, button, summary");
}

document.addEventListener("keydown", (event) => {
  if (event.code !== "Space" || event.ctrlKey || event.altKey || event.metaKey) return;
  if (!spaceHeld && (event.repeat || !spaceMeansTalk(event.target))) return;
  event.preventDefault();
  if (spaceHeld) return;
  spaceHeld = true;
  startRecording();
});
document.addEventListener("keyup", (event) => {
  if (event.code !== "Space" || !spaceHeld) return;
  event.preventDefault();
  spaceHeld = false;
  stopRecording();
});
window.addEventListener("blur", () => { spaceHeld = false; stopRecording(); });
// After a mouse click, let go of the control so Space goes back to meaning "talk".
document.addEventListener("click", (event) => {
  if (event.detail > 0) event.target.closest("button, summary")?.blur();
});
$("persona").addEventListener("change", () => $("persona").blur());

$("form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (busy || held) return;
  const message = $("message").value;
  $("message").value = "";
  ask(message);
});
$("examples").addEventListener("click", (event) => {
  if (event.target.tagName === "BUTTON") ask(event.target.textContent);
});
$("persona").addEventListener("change", () => {
  speaker.stop();
  sessionId = crypto.randomUUID();
  transcript.clear();
  setOpening(true);
  greet();
  $("status").textContent = "";
});

function greet() {
  const name = $("persona").selectedOptions[0]?.dataset.firstName;
  $("greeting").textContent = name ? `Hi ${name}, what do you need?` : "What do you need?";
}

fetch("/api/personas").then((r) => r.json()).then((people) => {
  for (const p of people) {
    const role = p.role === "hr" ? "HR admin" : p.role;
    const option = new Option(`${p.name} (${p.id}, ${role})`, p.id);
    option.dataset.firstName = p.name.split(" ")[0];
    $("persona").append(option);
  }
  greet();
});
