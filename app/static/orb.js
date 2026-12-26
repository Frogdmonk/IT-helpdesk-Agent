"use strict";

// A glass droplet drawn on the GPU. Sound moves its surface and the pigment inside shows the
// state: petrol when ready, coral when listening, ice when thinking, green when speaking.
const orb = (() => {
  const VERTEX = "attribute vec2 p; void main() { gl_Position = vec4(p, 0.0, 1.0); }";
  const FRAGMENT = `
precision highp float;
uniform vec2 size;
uniform float time, level;
uniform vec3 deep, bright, pale;
const float REACH = 1.0; // no part of the droplet is further out than this
const float HIT = 0.002;

float surface(vec3 p) {
  vec3 q = p * 2.2;
  float swell = sin(q.x + time * 1.5) * sin(q.y * 1.1 - time * 1.2) + sin(q.z * 1.2 + q.y + time);
  float ripple = sin(q.x * 2.3 - time * 3.1) * sin(q.y * 2.1 + time * 2.7) * sin(q.z * 2.0 + time);
  return length(p) - 0.8 - swell * (0.012 + level * 0.062) - ripple * level * 0.016;
}

vec3 normalAt(vec3 p) {
  vec2 e = vec2(1.0, -1.0) * 0.002;
  return normalize(e.xyy * surface(p + e.xyy) + e.yyx * surface(p + e.yyx) +
                   e.yxy * surface(p + e.yxy) + e.xxx * surface(p + e.xxx));
}

// A studio: one broad, soft light above, a strip light at the left, a low bounce from the table.
float studio(vec3 d) {
  float box = smoothstep(0.5, 0.86, d.y) * (1.0 - smoothstep(0.2, 0.72, abs(d.x + 0.16))) * 0.9;
  float strip = smoothstep(0.45, 0.98, -d.x) * (1.0 - smoothstep(0.2, 0.6, abs(d.y - 0.1))) * 0.3;
  return box + strip + smoothstep(0.75, 1.0, -d.y) * 0.25;
}

// Looks through the glass at drifting pigment, nearest layers first, so colours stay clear.
vec3 pigment(vec3 p, vec3 direction) {
  vec3 colour = vec3(0.0);
  float light = 1.0;
  for (int i = 0; i < 6; i++) {
    vec3 q = (p + direction * (0.1 + float(i) * 0.24)) * 1.25;
    q += 0.7 * sin(q.yzx * 1.6 + vec3(0.5, 0.37, 0.43) * time);
    q += 0.35 * sin(q.zxy * 2.6 - vec3(0.31, 0.45, 0.39) * time);
    float flow = 0.5 + 0.5 * sin(q.x * 1.7 + q.y * 1.4 + q.z * 1.2);
    float vein = pow(0.5 + 0.5 * sin(q.y * 2.7 - q.x * 1.6 + 1.0), 7.0);
    vec3 layer = mix(deep, bright, smoothstep(0.25, 0.8, flow));
    layer = mix(layer, pale, vein * 0.9);
    float cover = 0.2 + 0.5 * smoothstep(0.35, 0.85, flow) + 0.2 * vein;
    colour += layer * cover * light;
    light *= 1.0 - cover;
  }
  return colour + deep * light;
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
  float facing = clamp(n.z, 0.0, 1.0);
  float fresnel = pow(1.0 - facing, 3.0);
  vec3 colour = pigment(p, refract(ray, n, 0.72));
  // Glass is dark just inside its rim, and gathers light on the side away from the lamp.
  colour = mix(colour, deep * 0.8, (1.0 - smoothstep(0.2, 0.62, facing)) * 0.6);
  float gathered = pow(clamp(dot(n, normalize(vec3(0.42, -0.72, 0.5))), 0.0, 1.0), 5.0);
  colour += mix(bright, pale, 0.45) * gathered * 0.5;
  colour = mix(colour, mix(bright, pale, 0.5), pow(1.0 - facing, 5.0) * 0.85);
  colour += studio(reflect(ray, n)) * (0.5 + 0.5 * fresnel);
  colour += bright * level * 0.16;
  gl_FragColor = vec4(min(colour, 1.0) * edge, edge);
}`;

  const PIGMENTS = {
    idle: ["#06566e", "#3fc9cb", "#e4fffb"],
    listening: ["#d8401f", "#ff9a5f", "#fff1e0"],
    thinking: ["#3d6184", "#a3c5e0", "#f2f8fd"],
    speaking: ["#07706a", "#5fdcab", "#f3ffe6"],
    refused: ["#8a1a2b", "#ee6f72", "#ffe8e4"],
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
  const colourUniforms = [at("deep"), at("bright"), at("pale")];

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
