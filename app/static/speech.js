"use strict";

let audioContext = null;

function getAudioContext() {
  audioContext ??= new AudioContext();
  audioContext.resume();
  return audioContext;
}

// Returns a function giving the current loudness, from 0 to 1.
function loudness(node) {
  const analyser = getAudioContext().createAnalyser();
  analyser.fftSize = 512;
  node.connect(analyser);
  const samples = new Uint8Array(analyser.fftSize);
  return () => {
    analyser.getByteTimeDomainData(samples);
    const power = samples.reduce((sum, s) => sum + ((s - 128) / 128) ** 2, 0) / samples.length;
    return Math.min(1, Math.sqrt(power) * 4);
  };
}

// Live words while you talk. This is a preview from the browser. The server's own transcript
// replaces it, and only that one is checked and answered.
function startLiveWords(onWords) {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Recognition) return () => {};
  let active = true;
  let earlier = "";
  let current = "";

  const recognition = new Recognition();
  recognition.lang = "en-IN";
  recognition.continuous = true;
  recognition.interimResults = true;
  recognition.onresult = (event) => {
    if (!active) return;
    current = Array.from(event.results, (result) => result[0].transcript).join(" ");
    onWords(`${earlier} ${current}`.replace(/\s+/g, " ").trim());
  };
  recognition.onerror = (event) => { if (event.error !== "no-speech") active = false; };
  recognition.onend = () => { // browsers may stop at a pause, so carry on while held
    if (!active) return;
    earlier = `${earlier} ${current}`;
    current = "";
    recognition.start();
  };
  recognition.start();
  return () => { active = false; recognition.abort(); };
}

const speaker = (() => {
  const CHARACTERS_PER_SECOND = 14;
  const STALL_SECONDS = 1.5;
  let stopCurrent = null;
  let turns = 0; // tells a reply that it was stopped before its sound was ready

  // Calls onProgress with 0 to 1 while `position` advances, then onProgress(1) and onDone once.
  function track(position, onProgress, onDone, stopSound) {
    let finished = false;
    const finish = () => {
      if (finished) return;
      finished = true;
      clearInterval(timer);
      stopCurrent = null;
      stopSound();
      onProgress(1);
      onDone();
    };
    const timer = setInterval(() => {
      const now = position();
      if (now >= 1) finish(); else onProgress(now);
    }, 40);
    stopCurrent = finish;
    return finish;
  }

  async function decode(base64) {
    const context = getAudioContext();
    const bytes = Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));
    const buffer = await context.decodeAudioData(bytes.buffer);
    if (context.state !== "running") throw new Error("Audio is not available");
    return buffer;
  }

  function playAudio(buffer, onStart, onProgress, onDone) {
    const context = getAudioContext();
    const source = context.createBufferSource();
    source.buffer = buffer;
    source.connect(context.destination);
    onStart(loudness(source));
    const started = context.currentTime;
    const clock = performance.now();
    source.start();
    source.onended = track(
      () => {
        const waited = (performance.now() - clock) / 1000;
        if (waited > buffer.duration + STALL_SECONDS) return 1; // never leave the answer hidden
        return (context.currentTime - started) / buffer.duration;
      },
      onProgress, onDone, () => { try { source.stop(); } catch { /* already stopped */ } },
    );
  }

  function useBrowserVoice(text, onStart, onProgress, onDone) {
    const estimate = Math.max(1, text.length / CHARACTERS_PER_SECOND);
    const started = performance.now();
    let spoken = null; // how far the voice says it is, if this browser reports it
    const speech = new SpeechSynthesisUtterance(text);
    speech.lang = "en-IN";
    onStart(() => 0.25 + 0.2 * Math.sin(performance.now() / 110));
    const finish = track(() => {
      const elapsed = (performance.now() - started) / 1000 / estimate;
      if (elapsed > 3) return 1; // the voice never reported finishing
      return Math.min(0.99, spoken ?? elapsed);
    }, onProgress, onDone, () => window.speechSynthesis.cancel());
    speech.onboundary = (event) => { spoken = event.charIndex / text.length; };
    speech.onend = finish;
    speech.onerror = finish;
    window.speechSynthesis.speak(speech);
  }

  return {
    stop() {
      turns += 1;
      stopCurrent?.();
    },
    async speak(reply, onStart, onProgress, onDone) {
      const turn = turns;
      let buffer = null;
      if (reply.audio_base64) {
        try {
          buffer = await decode(reply.audio_base64);
        } catch { /* unplayable audio: use the browser's voice */ }
      }
      if (turn !== turns) { onProgress(1); return; } // stopped meanwhile: show it, say nothing
      if (buffer) playAudio(buffer, onStart, onProgress, onDone);
      else if (window.speechSynthesis) useBrowserVoice(reply.spoken, onStart, onProgress, onDone);
      else { onProgress(1); onDone(); }
    },
  };
})();
