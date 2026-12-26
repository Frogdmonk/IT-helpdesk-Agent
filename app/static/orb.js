"use strict";

// A glass droplet drawn on the GPU. Sound moves its surface and the pigment inside shows the
// state: petrol when ready, coral when listening, blue when thinking, aqua when speaking.
const orb = (() => {
  const VERTEX = "attribute vec2 p; void main() { gl_Position = vec4(p, 0.0, 1.0); }";
  const FRAGMENT = `
precision highp float;
uniform vec2 size;
uniform float time, level;
uniform vec3 deep, bright, pale, accent;
const float REACH = 1.0; // no part of the droplet is further out than this
const float HIT = 0.002;

// Always close to a true sphere: sound lights the droplet from inside rather than denting it.
float surface(vec3 p) {
  float swell = sin(p.x * 1.9 + time * 0.9) * sin(p.y * 1.7 - time * 0.7) + sin(p.z * 1.8 + time * 0.8);
  return length(p) - 0.8 - level * 0.035 - swell * (0.005 + level * 0.012);
}

vec3 normalAt(vec3 p) {
  vec2 e = vec2(1.0, -1.0) * 0.002;
  return normalize(e.xyy * surface(p + e.xyy) + e.yyx * surface(p + e.yyx) +
                   e.yxy * surface(p + e.yxy) + e.xxx * surface(p + e.xxx));
}

// One sheet of slowly folding colour. Folding smooth waves into each other keeps it silky.
vec3 silk(vec2 q, float shift) {
  float t = time * 0.5 + shift;
  q += 0.38 * sin(q.yx * 2.1 + vec2(t, 1.3 - t * 0.8));
  q += 0.24 * sin(q.yx * 3.3 + vec2(2.1 - t * 1.1, t * 0.9));
  float body = 0.5 + 0.5 * sin(q.x * 1.6 + q.y * 1.9 + t * 0.4);
  float tint = 0.5 + 0.5 * sin(q.x * 2.3 - q.y * 1.3 - t * 0.5 + 1.2);
  float fold = pow(0.5 + 0.5 * sin(q.y * 2.9 - q.x * 1.5 + t * 0.6), 4.0);
  vec3 colour = mix(deep, bright, smoothstep(0.05, 0.9, body));
  colour = mix(colour, accent, smoothstep(0.45, 1.0, tint) * 0.7);
  return colour + (pale - colour) * fold * (0.42 + 0.3 * level);
}

void main() {
  vec2 uv = (gl_FragCoord.xy * 2.0 - size) / min(size.x, size.y) * 1.1;
  float depth = REACH * REACH - dot(uv, uv);
  if (depth <= 0.0) { gl_FragColor = vec4(0.0); return; }

  // Walk towards the glass, remembering the closest point for rays that only just miss it.
  vec3 ray = vec3(0.0, 0.0, -1.0);
  vec3 p = vec3(uv, sqrt(depth));
  vec3 closest = p;
  float gap = 1.0;
  for (int i = 0; i < 32; i++) {
    float d = surface(p);
    if (d < gap) { gap = d; closest = p; }
    if (d < HIT || p.z < -0.6) break;
    p += ray * d * 0.8;
  }
  float edge = 1.0 - smoothstep(HIT, HIT + 3.4 / min(size.x, size.y), gap);
  if (edge <= 0.0) { gl_FragColor = vec4(0.0); return; }
  p = closest;
  if (gap < HIT) for (int i = 0; i < 3; i++) p += ray * surface(p) * 0.9;

  vec3 n = normalAt(p);
  float rim = 1.0 - clamp(n.z, 0.0, 1.0);
  // The ball acts as a lens: colour is magnified in the middle and squeezed at the edge.
  vec2 seen = n.xy * (0.62 + 0.5 * rim);
  vec3 colour = mix(silk(seen * 1.25 + 0.7, 9.0), silk(seen, 0.0), 0.62);
  // Light from the voice, gathered at the centre.
  colour += mix(bright, pale, 0.7) * exp(-dot(n.xy, n.xy) * 3.6) * level * 0.4;
  // Depth at the lower edge, then the thin bright line where glass catches the room.
  colour *= 1.0 - 0.5 * smoothstep(0.3, 0.95, rim) * (0.75 - 0.25 * n.y);
  colour += mix(bright, pale, 0.45) * pow(rim, 5.0) * 0.8;
  // A broad soft light resting on top, and its glow pooling underneath.
  float top = smoothstep(0.25, 1.0, dot(n, normalize(vec3(-0.25, 0.86, 0.42))));
  colour += (1.0 - colour) * top * top * 0.5;
  float pool = pow(max(dot(n, normalize(vec3(0.22, -0.82, 0.5))), 0.0), 6.0);
  colour += mix(bright, pale, 0.3) * pool * 0.38;
  // Roll off gently near white so highlights never burn out.
  colour = mix(colour, 0.82 + 0.18 * (1.0 - exp(-(colour - 0.82) * 5.5)), step(0.82, colour));
  gl_FragColor = vec4(min(colour, 1.0) * edge, edge);
}`;

  const PIGMENTS = {
    idle: ["#04506a", "#17a3b5", "#d9fff6", "#2f7fe0"],
    listening: ["#d3341c", "#ff7a3d", "#fff1da", "#ff3f7d"],
    thinking: ["#2b4fb0", "#5f9bf5", "#eef6ff", "#a06cf0"],
    speaking: ["#04758a", "#18cbb8", "#effff4", "#2f9bff"],
    refused: ["#8f1530", "#e8505f", "#ffe9e4", "#c13b93"],
  };
  const SPEED = { idle: 0.45, listening: 1, thinking: 1.9, speaking: 1 };
  const MAX_PIXELS = 560;

  const canvas = document.getElementById("orb");
  const still = window.matchMedia("(prefers-reduced-motion: reduce)");
  const toRgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const palettes = Object.fromEntries(
    Object.entries(PIGMENTS).map(([state, colours]) => [state, colours.map(toRgb)]),
  );
  let readLevel = () => 0;
  const api = {
    follow(source) { readLevel = source; },
    rest() { readLevel = () => 0; },
  };

  const gl = canvas.getContext("webgl", { alpha: true, antialias: false });
  const program = gl && buildProgram();
  if (!program) {
    canvas.classList.add("flat"); // no GPU: the stylesheet draws a simple droplet
    return api;
  }

  function buildProgram() {
    const built = gl.createProgram();
    for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      gl.attachShader(built, shader);
    }
    gl.linkProgram(built);
    if (gl.getProgramParameter(built, gl.LINK_STATUS)) return built;
    console.error("The droplet could not be drawn:", gl.getProgramInfoLog(built));
    return null;
  }

  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.bindAttribLocation(program, 0, "p");
  gl.vertexAttribPointer(gl.getAttribLocation(program, "p"), 2, gl.FLOAT, false, 0, 0);
  const at = (name) => gl.getUniformLocation(program, name);
  const uniforms = { size: at("size"), time: at("time"), level: at("level") };
  const colourUniforms = [at("deep"), at("bright"), at("pale"), at("accent")];

  let level = 0;
  let time = 8;
  let last = 0;
  let colours = palettes.idle;

  function resize() {
    const scale = Math.min(window.devicePixelRatio || 1, 2);
    const pixels = Math.min(MAX_PIXELS, Math.round(canvas.clientWidth * scale));
    if (canvas.width !== pixels) canvas.width = canvas.height = pixels;
  }

  function paint(now) {
    const { state, tone } = document.body.dataset;
    const seconds = Math.min(0.05, (now - last) / 1000);
    last = now;
    // Rise quickly with the voice and settle slowly, like something with weight.
    const target = Math.max(readLevel(), state === "thinking" ? 0.16 : 0);
    level += (target - level) * (target > level ? 0.35 : 0.08);
    if (!still.matches) time += seconds * SPEED[state] * (1 + level);
    const wanted = palettes[tone] ?? palettes[state];
    colours = colours.map((rgb, i) => rgb.map((c, j) => c + (wanted[i][j] - c) * 0.07));

    canvas.parentElement.style.setProperty("--level", level.toFixed(3)); // the glow follows too
    resize();
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.uniform2f(uniforms.size, canvas.width, canvas.height);
    gl.uniform1f(uniforms.time, time);
    gl.uniform1f(uniforms.level, still.matches ? level * 0.3 : level);
    colours.forEach((rgb, i) => gl.uniform3fv(colourUniforms[i], rgb));
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    requestAnimationFrame(paint);
  }
  requestAnimationFrame(paint);
  return api;
})();
