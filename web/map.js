"use strict";
/* WebGL map of every word. Positions come precomputed; this draws, pans, zooms, picks and animates. */

const KIND_COLOR = ["#00a888", "#9887ef", "#e76624", "#338ced"];

const RAMP = `
vec3 ramp(float t) {
  vec3 a = vec3(.80,.89,.99), b = vec3(.20,.55,.93), c = vec3(.106,.392,.745);
  return t < .5 ? mix(a, b, t * 2.) : mix(b, c, t * 2. - 1.);
}
`;
const POINT_VS = RAMP + `
attribute vec2 pos; attribute float stage, kind, weight, hi;
uniform vec2 center, half_; uniform float scale, dpr, now, last, dim; uniform vec4 shown;
varying vec4 col;
void main() {
  vec2 p = (pos - center) * scale / half_;
  gl_Position = vec4(p.x, -p.y, 0, 1);
  float vis = kind < .5 ? shown.x : kind < 1.5 ? shown.y : kind < 2.5 ? shown.z : shown.w;
  vec3 c = kind < .5 ? vec3(0.,.66,.533) : kind < 1.5 ? vec3(.596,.53,.937) : kind < 2.5 ? vec3(.906,.4,.141) : ramp(stage / last);
  float age = now - stage;
  float size = clamp(scale * .62, dpr > 1.4 ? 1.1 : 1.5, 15.) * (1. + weight * .9);
  float a = kind > 2.5 ? .42 + .55 * min(1., weight * 1.5) : .92;
  if (age < 0.) { c = vec3(.40,.47,.54); a = .20; size *= .8; }
  else if (now < last && stage > 0.) { float g = exp(-age * .45); c = mix(c, vec3(1.), g * .85); size *= 1. + g * .9; }
  if (dim > .5) {
    if (hi < .5) { a *= .10; }
    else { a = 1.; size = max(size * 1.25, 2.4); if (hi > 1.5) { c = vec3(1.); size = max(size * 1.5, 9.); } }
  }
  col = vec4(c, a * vis);
  gl_PointSize = size * dpr;
  if (vis < .5) gl_Position = vec4(9., 9., 0., 1.);
}`;
const POINT_FS = `precision mediump float; varying vec4 col;
void main() { float d = length(gl_PointCoord - .5) * 2.; float a = col.a * (1. - smoothstep(.75, 1., d)); gl_FragColor = vec4(col.rgb * a, a); }`;
const LINE_VS = RAMP + `
attribute vec2 pos; attribute float stage; attribute vec4 tint;
uniform vec2 center, half_; uniform float scale, now, last, alpha, tinted; varying vec4 col;
void main() {
  vec2 p = (pos - center) * scale / half_;
  gl_Position = vec4(p.x, -p.y, 0, 1);
  float a = stage > now ? 0. : alpha;
  col = tinted > .5 ? tint : vec4(ramp(stage / last), a);
}`;
const LINE_FS = `precision mediump float; varying vec4 col; void main() { gl_FragColor = vec4(col.rgb * col.a, col.a); }`;

class WordMap {
  constructor(glCanvas, labelCanvas, data, stats) {
    this.c = glCanvas; this.lc = labelCanvas; this.lx = labelCanvas.getContext("2d");
    this.d = data; this.stats = stats;
    this.last = stats.rounds; this.now = this.last;
    this.shown = [1, 1, 1, 1]; this.sel = -1; this.dim = false;
    this.world = stats.radii[stats.radii.length - 1];
    this.view = { x: 0, y: 0, s: 1 };
    this.onpick = this.onhover = this.onframe = () => {};
    this.buildGrid(); this.initGL(); this.initInput();
    new ResizeObserver(() => this.resize()).observe(glCanvas);
    this.resize(); this.fit(false);
  }

  initGL() {
    const gl = this.gl = this.c.getContext("webgl", { antialias: true, alpha: false, premultipliedAlpha: true });
    if (!gl) throw new Error("This browser cannot draw the map because WebGL is turned off. Findings and Starting words still work.");
    const prog = (vs, fs) => {
      const p = gl.createProgram();
      for (const [t, src] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
        const s = gl.createShader(t); gl.shaderSource(s, src); gl.compileShader(s);
        if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
        gl.attachShader(p, s);
      }
      gl.linkProgram(p);
      const o = { p, a: {}, u: {} };
      for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_ATTRIBUTES); i++) { const n = gl.getActiveAttrib(p, i).name; o.a[n] = gl.getAttribLocation(p, n); }
      for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) { const n = gl.getActiveUniform(p, i).name; o.u[n] = gl.getUniformLocation(p, n); }
      return o;
    };
    this.pp = prog(POINT_VS, POINT_FS); this.lp = prog(LINE_VS, LINE_FS);
    const buf = (arr, use = gl.STATIC_DRAW) => { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, arr, use); return b; };
    const { n, x, y, stage, cat, uses, parent } = this.d;
    const pts = new Float32Array(n * 5);
    for (let i = 0; i < n; i++) pts.set([x[i], y[i], stage[i], cat[i], Math.min(1.6, Math.log10(1 + uses[i]) / 3)], i * 5);
    this.ptBuf = buf(pts);
    this.hi = new Uint8Array(n); this.hiBuf = buf(this.hi, gl.DYNAMIC_DRAW);
    const seg = [];
    for (let i = 0; i < n; i++) if (stage[i] > 1 && Math.hypot(x[i] - x[parent[i]], y[i] - y[parent[i]]) < 60) { const p = parent[i]; seg.push(x[i], y[i], stage[i], x[p], y[p], stage[i]); }
    this.treeBuf = buf(new Float32Array(seg)); this.treeN = seg.length / 3;
    this.selBuf = gl.createBuffer(); this.selN = 0;
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  }

  buildGrid() {
    const { n, x, y, uses } = this.d;
    this.cell = 6; this.off = this.world + 8; this.gw = Math.ceil(2 * this.off / this.cell);
    this.grid = new Map();
    for (let i = 0; i < n; i++) {
      const k = this.key(x[i], y[i]);
      const g = this.grid.get(k); g ? g.push(i) : this.grid.set(k, [i]);
    }
    this.byUse = Array.from({ length: n }, (_, i) => i).sort((a, b) => uses[b] - uses[a]).slice(0, 2500);
  }
  key(x, y) { return Math.floor((y + this.off) / this.cell) * this.gw + Math.floor((x + this.off) / this.cell); }

  resize() {
    const r = this.c.getBoundingClientRect();
    if (!r.width) return;
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.w = r.width; this.h = r.height;
    for (const c of [this.c, this.lc]) { c.width = Math.round(r.width * this.dpr); c.height = Math.round(r.height * this.dpr); }
    this.draw();
  }
  clear() {
    const wide = this.w > 760, open = document.body.classList.contains("open");
    return wide ? { l: 0, r: open ? 380 : 0, t: 12, b: 100 } : { l: 0, r: 0, t: open ? 60 : 150, b: open ? this.h * .56 : 96 };
  }
  fit(animate = true) {
    const m = this.clear(), s = Math.min(this.w - m.l - m.r - 16, this.h - m.t - m.b - 8) / 2 / this.world;
    const v = { s, x: (m.r - m.l) / 2 / s, y: (m.b - m.t) / 2 / s };
    this.minS = s * .6;
    animate ? this.fly(v) : (this.view = v, this.draw());
  }
  goto(i, s) {
    s = Math.max(s || 0, this.view.s, 7);
    const m = this.clear();
    this.fly({ s, x: this.d.x[i] + (m.r - m.l) / 2 / s, y: this.d.y[i] + (m.b - m.t) / 2 / s });
  }
  fly(to) {
    cancelAnimationFrame(this.anim);
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) { this.view = to; return this.draw(); }
    const from = { ...this.view }, t0 = performance.now(), ms = 700;
    const step = t => {
      const k = Math.min(1, (t - t0) / ms), e = k < .5 ? 4 * k ** 3 : 1 - (2 - 2 * k) ** 3 / 2;
      const s = from.s * (to.s / from.s) ** e, q = Math.abs(to.s - from.s) < 1e-6 ? e : (1 / from.s - 1 / s) / (1 / from.s - 1 / to.s);
      this.view = { s, x: from.x + (to.x - from.x) * q, y: from.y + (to.y - from.y) * q };
      this.draw();
      if (k < 1) this.anim = requestAnimationFrame(step);
    };
    this.anim = requestAnimationFrame(step);
  }
  zoomAt(f, px = this.w / 2, py = this.h / 2) {
    const v = this.view, s = Math.max(this.minS, Math.min(90, v.s * f));
    const wx = v.x + (px - this.w / 2) / v.s, wy = v.y + (py - this.h / 2) / v.s;
    this.view = { s, x: wx - (px - this.w / 2) / s, y: wy - (py - this.h / 2) / s };
    this.draw();
  }

  /* ids: words to light up; lines: [from, to, r, g, b, a] */
  highlight(sel, ids, lines) {
    const gl = this.gl;
    this.sel = sel; this.hi.fill(0); this.lit = ids || [];
    for (const i of this.lit) this.hi[i] = 1;
    if (sel >= 0) this.hi[sel] = 2;
    this.dim = sel >= 0;
    gl.bindBuffer(gl.ARRAY_BUFFER, this.hiBuf); gl.bufferSubData(gl.ARRAY_BUFFER, 0, this.hi);
    const a = new Float32Array((lines || []).length * 12), { x, y } = this.d;
    (lines || []).forEach(([p, q, ...c], k) => a.set([x[p], y[p], ...c, x[q], y[q], ...c], k * 12));
    gl.bindBuffer(gl.ARRAY_BUFFER, this.selBuf); gl.bufferData(gl.ARRAY_BUFFER, a, gl.DYNAMIC_DRAW);
    this.selN = a.length / 6;
    this.draw();
  }

  draw() {
    if (this.queued || !this.w) return;
    this.queued = true;
    requestAnimationFrame(() => { this.queued = false; this.render(); });
  }
  render() {
    const gl = this.gl, v = this.view;
    gl.viewport(0, 0, this.c.width, this.c.height);
    gl.clearColor(.0745, .102, .1294, 1); gl.clear(gl.COLOR_BUFFER_BIT);
    const common = p => {
      gl.useProgram(p.p);
      gl.uniform2f(p.u.center, v.x, v.y); gl.uniform2f(p.u.half_, this.w / 2, this.h / 2);
      gl.uniform1f(p.u.last, this.last); gl.uniform1f(p.u.scale, v.s); gl.uniform1f(p.u.now, this.now);
    };
    const attr = (p, name, size, stride, off, type = gl.FLOAT) => {
      const l = p.a[name]; if (l === undefined || l < 0) return;
      gl.enableVertexAttribArray(l); gl.vertexAttribPointer(l, size, type, false, stride, off);
    };
    for (let i = 0; i < 6; i++) gl.disableVertexAttribArray(i);
    common(this.lp);
    if (this.shown[3]) {
      gl.uniform1f(this.lp.u.tinted, 0);
      gl.uniform1f(this.lp.u.alpha, (this.dim ? .18 : 1) * Math.min(.34, v.s * .05));
      gl.bindBuffer(gl.ARRAY_BUFFER, this.treeBuf);
      attr(this.lp, "pos", 2, 12, 0); attr(this.lp, "stage", 1, 12, 8);
      gl.vertexAttrib4f(this.lp.a.tint, 0, 0, 0, 0);
      gl.drawArrays(gl.LINES, 0, this.treeN);
    }
    if (this.selN) {
      gl.uniform1f(this.lp.u.tinted, 1);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.selBuf);
      gl.disableVertexAttribArray(this.lp.a.stage); gl.vertexAttrib1f(this.lp.a.stage, 0);
      attr(this.lp, "pos", 2, 24, 0); attr(this.lp, "tint", 4, 24, 8);
      gl.drawArrays(gl.LINES, 0, this.selN);
    }
    for (let i = 0; i < 6; i++) gl.disableVertexAttribArray(i);
    const p = this.pp; common(p);
    gl.uniform1f(p.u.dpr, this.dpr); gl.uniform1f(p.u.dim, this.dim ? 1 : 0);
    gl.uniform4fv(p.u.shown, this.shown);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.ptBuf);
    attr(p, "pos", 2, 20, 0); attr(p, "stage", 1, 20, 8); attr(p, "kind", 1, 20, 12); attr(p, "weight", 1, 20, 16);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.hiBuf); attr(p, "hi", 1, 0, 0, gl.UNSIGNED_BYTE);
    gl.drawArrays(gl.POINTS, 0, this.d.n);
    this.drawLabels();
    this.onframe();
  }

  visible(i) { return this.shown[this.d.cat[i]] && this.d.stage[i] <= this.now; }

  drawLabels() {
    const c = this.lx, { x, y, names, uses } = this.d, v = this.view;
    c.setTransform(this.dpr, 0, 0, this.dpr, 0, 0); c.clearRect(0, 0, this.w, this.h);
    const sx = i => (x[i] - v.x) * v.s + this.w / 2, sy = i => (y[i] - v.y) * v.s + this.h / 2;
    const ox = -v.x * v.s + this.w / 2, oy = -v.y * v.s + this.h / 2;

    c.font = "500 12px 'Instrument Sans', sans-serif"; c.textBaseline = "middle"; c.lineJoin = "round";
    const boxes = [];
    for (let r = 50; r < this.last; r += 50) {
      if (r > this.now) break;
      const rad = this.stats.radii[r] * v.s;
      c.strokeStyle = "rgba(238,241,243,.20)"; c.lineWidth = 1;
      c.beginPath(); c.arc(ox, oy, rad, 0, 7); c.stroke();
      const a = -Math.PI / 2;
      c.textAlign = "center"; c.strokeStyle = "#131a21"; c.lineWidth = 4; c.fillStyle = "#eef1f3";
      const t = "Round " + r, tx = ox + rad * Math.cos(a), ty = oy + rad * Math.sin(a);
      c.strokeText(t, tx, ty); c.fillText(t, tx, ty);
      boxes.push([tx - 32, ty - 8, tx + 32, ty + 8]);
    }

    const max = this.w < 760 ? 26 : 60;
    const place = (i, size, weight, force) => {
      const px = sx(i), py = sy(i);
      if (px < 0 || py < 0 || px > this.w || py > this.h) return;
      c.font = `${weight} ${size}px Besley, Georgia, serif`;
      const w = c.measureText(names[i]).width, b = [px + 6, py - size * .65, px + 10 + w, py + size * .65];
      if (!force && boxes.some(o => b[0] < o[2] + 4 && b[2] > o[0] - 4 && b[1] < o[3] + 2 && b[3] > o[1] - 2)) return;
      boxes.push(b);
      c.textAlign = "left"; c.lineWidth = 4; c.strokeStyle = "rgba(19,26,33,.9)"; c.fillStyle = "#eef1f3";
      c.strokeText(names[i], px + 8, py); c.fillText(names[i], px + 8, py);
    };
    if (this.sel >= 0) {
      c.beginPath(); c.arc(sx(this.sel), sy(this.sel), 6, 0, 7); c.fillStyle = "#fff"; c.strokeStyle = "#131a21"; c.lineWidth = 2; c.fill(); c.stroke();
      place(this.sel, 19, 800, true);
    }
    let pool;
    if (this.dim) pool = this.lit.length > 400 ? this.lit.slice().sort((a, b) => uses[b] - uses[a]).slice(0, 400) : this.lit.slice().sort((a, b) => uses[b] - uses[a]);
    else {
      const spanX = this.w / v.s, spanY = this.h / v.s;
      if (spanX * spanY / this.cell ** 2 < 2500) {
        pool = [];
        for (let gy = v.y - spanY / 2; gy <= v.y + spanY / 2 + this.cell; gy += this.cell)
          for (let gx = v.x - spanX / 2; gx <= v.x + spanX / 2 + this.cell; gx += this.cell) { const g = this.grid.get(this.key(gx, gy)); if (g) pool.push(...g); }
        pool.sort((a, b) => uses[b] - uses[a]);
      } else pool = this.byUse;
    }
    const cap = this.dim ? max : Math.min(max, 8 + v.s * 14);
    for (const i of pool) { if (boxes.length >= cap + 5) break; if (i !== this.sel && this.visible(i)) place(i, 14, 600); }
  }

  pick(px, py, reach) {
    const v = this.view, wx = v.x + (px - this.w / 2) / v.s, wy = v.y + (py - this.h / 2) / v.s, r = Math.min(reach / v.s, 12);
    let best = -1, bd = r * r;
    for (let gy = wy - r; gy < wy + r + this.cell; gy += this.cell) for (let gx = wx - r; gx < wx + r + this.cell; gx += this.cell)
      for (const i of this.grid.get(this.key(gx, gy)) || []) {
        if (!this.visible(i) || (this.dim && !this.hi[i])) continue;
        const d = (this.d.x[i] - wx) ** 2 + (this.d.y[i] - wy) ** 2;
        if (d < bd) { bd = d; best = i; }
      }
    return best;
  }

  initInput() {
    const c = this.c, pts = new Map();
    let moved = 0, pinch = 0;
    const at = e => { const r = c.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
    c.addEventListener("pointerdown", e => { c.setPointerCapture(e.pointerId); pts.set(e.pointerId, at(e)); moved = pts.size > 1 ? 99 : 0; pinch = 0; cancelAnimationFrame(this.anim); });
    c.addEventListener("pointermove", e => {
      const p = at(e);
      if (!pts.has(e.pointerId)) { const i = this.pick(...p, 12); c.classList.toggle("point", i >= 0); return this.onhover(i, e); }
      const o = pts.get(e.pointerId); pts.set(e.pointerId, p);
      if (pts.size === 2) {
        const [a, b] = [...pts.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]);
        if (pinch) this.zoomAt(d / pinch, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2);
        pinch = d;
      }
      const dx = (p[0] - o[0]) / pts.size, dy = (p[1] - o[1]) / pts.size;
      moved += Math.abs(dx) + Math.abs(dy);
      if (moved > 5) { c.classList.add("drag"); this.onhover(-1); this.view.x -= dx / this.view.s; this.view.y -= dy / this.view.s; this.draw(); }
    });
    const up = e => {
      if (!pts.delete(e.pointerId)) return;
      pinch = 0; c.classList.remove("drag");
      if (e.type === "pointerup" && moved <= 5) this.onpick(this.pick(...at(e), e.pointerType === "touch" ? 22 : 12));
    };
    c.addEventListener("pointerup", up); c.addEventListener("pointercancel", up);
    c.addEventListener("pointerleave", () => this.onhover(-1));
    c.addEventListener("wheel", e => { e.preventDefault(); cancelAnimationFrame(this.anim); this.zoomAt(Math.exp(-e.deltaY * (e.ctrlKey ? .01 : .0016)), ...at(e)); }, { passive: false });
    c.addEventListener("keydown", e => {
      const s = 60 / this.view.s, m = { ArrowLeft: [-s, 0], ArrowRight: [s, 0], ArrowUp: [0, -s], ArrowDown: [0, s] }[e.key];
      if (m) { this.view.x += m[0]; this.view.y += m[1]; this.draw(); e.preventDefault(); }
      else if (e.key === "+" || e.key === "=") this.zoomAt(1.4);
      else if (e.key === "-") this.zoomAt(1 / 1.4);
      else if (e.key === "0") this.fit();
    });
  }
}
