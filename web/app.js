"use strict";
const $ = s => document.querySelector(s);
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
let D, S, map, undef, sel = -1, mode = "direct", playing = false, rec = null;
const shards = new Map();

/* Data files are stored gzipped and unpacked here, so any static host works without special headers. */
async function get(path, type) {
  const r = await fetch(`data/${path}.gz`);
  if (!r.ok) throw new Error(`Could not load ${path} (${r.status}). Reload the page to try again.`);
  if (!window.DecompressionStream) throw new Error("This browser is too old to open the map. Update it, then reload.");
  return new Response(r.body.pipeThrough(new DecompressionStream("gzip")))[type]();
}

async function load() {
  const [words, core, links, stats, und] = await Promise.all([get("words.txt", "text"), get("core.bin", "arrayBuffer"), get("links.bin", "arrayBuffer"), get("stats.json", "json"), get("undefined.json", "json")]);
  S = stats; undef = und;
  const names = words.split("\n"), n = names.length;
  let o = 0;
  const take = (T, k = n) => { const a = new T(core, o, k); o += k * T.BYTES_PER_ELEMENT; return a; };
  D = { n, names, x: take(Float32Array), y: take(Float32Array), parent: take(Int32Array), uses: take(Uint32Array), rests: take(Uint32Array), opens: take(Uint32Array), stage: take(Uint16Array), cat: take(Uint8Array) };
  D.np = new Uint32Array(links, 0, n + 1); D.nd = new Uint32Array(links, 4 * (n + 1));
  D.up = new Uint32Array(n + 1); D.ud = new Uint32Array(D.nd.length);
  for (const d of D.nd) D.up[d + 1]++;
  for (let i = 0; i < n; i++) D.up[i + 1] += D.up[i];
  const fill = D.up.slice();
  for (let v = 0; v < n; v++) for (let k = D.np[v]; k < D.np[v + 1]; k++) D.ud[fill[D.nd[k]]++] = v;
  D.index = new Map(names.map((w, i) => [w, i]));
}
const needsOf = v => D.nd.subarray(D.np[v], D.np[v + 1]);
const usersOf = v => D.ud.subarray(D.up[v], D.up[v + 1]);

async function definition(v) {
  const k = Math.floor(v / S.shard);
  if (!shards.has(k)) shards.set(k, get(`defs/${k}.json`, "json"));
  try { return (await shards.get(k))[v % S.shard]; } catch (e) { shards.delete(k); throw e; }
}

/* Everything v rests on (dir = needs) or everything that rests on v (dir = users). */
function closure(v, next, stopAtStart) {
  const seen = new Set([v]), q = [v];
  for (const u of q) {
    if (stopAtStart && D.stage[u] === 0) continue;
    for (const d of next(u)) if (!seen.has(d) && (stopAtStart || D.stage[d] > 0)) { seen.add(d); q.push(d); }
  }
  seen.delete(v);
  return [...seen];
}

const dot = v => D.cat[v] === 3 ? "var(--mid)" : KIND_COLOR[D.cat[v]];
const chip = v => `<button type="button" class="chip" data-id="${v}"><i style="background:${dot(v)}"></i>${esc(D.names[v])}</button>`;

/* Link words in the definition text to the entries they were matched to. */
function linkDefinition(text, needs) {
  const left = needs.map(v => [v, D.names[v]]);
  return esc(text).replace(/[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'\-]*/g, t => {
    const w = t.normalize("NFKD").replace(/[̀-ͯ]/g, "").replace(/æ/g, "ae").toLowerCase();
    const hit = left.find(([, n]) => n === w) || left.find(([, n]) => {
      const k = Math.min(n.length, w.length) - (n.length > 4 ? 1 : 0);
      return k >= 3 && Math.abs(n.length - w.length) <= 4 && n.slice(0, k) === w.slice(0, k);
    });
    return hit ? `<a role="link" tabindex="0" data-id="${hit[0]}">${t}</a>` : t;
  });
}

function status(v) {
  const r = D.stage[v];
  return [
    ["No definition", "Definitions use this word, but this edition never explains it. It has to be known from the start."],
    ["Defined by itself", "Its definition uses the word itself, so it has to be known from the start."],
    ["Breaks a loop", "It sits in circular definitions. Giving this word lets the others around it unlock."],
    [`Unlocks in round ${r}`, r === 1 ? "Its definition uses starting words only." : `The last word it waits for is “${D.parent[v] >= 0 ? D.names[D.parent[v]] : ""}”.`],
  ][D.cat[v]];
}

async function select(v, move = true) {
  stop();
  sel = v;
  const panel = $("#panel");
  if (v < 0) {
    document.body.classList.remove("open"); panel.hidden = true; map.highlight(-1);
    history.replaceState(null, "", "#map"); return;
  }
  history.replaceState(null, "", "#map/" + encodeURIComponent(D.names[v]));
  setRound(S.rounds);
  const was = panel.hidden;
  panel.hidden = false; document.body.classList.add("open");
  const needs = [...needsOf(v)].sort((a, b) => D.stage[b] - D.stage[a]), users = [...usersOf(v)].sort((a, b) => D.uses[b] - D.uses[a]);
  const [title, why] = status(v), start = D.stage[v] === 0;
  const path = []; for (let u = v; u >= 0; u = D.parent[u]) path.unshift(u);
  panel.innerHTML = `
    <header><h2>${esc(D.names[v])}</h2><button type="button" class="close" aria-label="Close">×</button></header>
    <p class="status"><i class="swatch" style="background:${dot(v)}"></i>${title}</p>
    <p class="def" id="def"><em>Loading definition…</em></p>
    <p class="why">${esc(why)}</p>
    <div class="facts">
      ${start ? "" : `<div><b>${num(D.rests[v])}</b>words it rests on, all the way down</div>`}
      <div><b>${num(D.opens[v])}</b>${start ? "words stay locked without it" : "words rest on it"}</div>
      ${start ? `<div><b>${num(users.length)}</b>definitions use it</div>` : ""}
    </div>
    <div class="seg" role="group" aria-label="What to show on the map">
      <button type="button" data-mode="direct">Show direct links</button>
      ${start ? "" : `<button type="button" data-mode="down">Show everything it rests on</button>`}
      ${D.opens[v] ? `<button type="button" data-mode="up">Show everything resting on it</button>` : ""}
    </div>
    ${needs.length ? `<h3><u style="background:var(--needs)"></u>Definition needs ${num(needs.length)}</h3><div class="chips">${needs.map(chip).join("")}</div>` : ""}
    ${users.length ? `<h3><u style="background:var(--helps)"></u>Helps define ${num(users.length)}</h3><div class="chips" id="users"></div>` : ""}
    ${path.length > 2 ? `<h3>Longest wait, ${path.length - 1} steps</h3><div class="chips">${path.map(chip).join("")}</div>` : ""}`;
  panel.scrollTop = 0;
  const drawUsers = k => {
    const box = $("#users"); if (!box) return;
    box.innerHTML = users.slice(0, k).map(chip).join("") + (users.length > k ? `<button type="button" class="chip" id="moreusers">Show ${num(Math.min(200, users.length - k))} more</button>` : "");
    const m = $("#moreusers"); if (m) m.onclick = () => drawUsers(k + 200);
  };
  drawUsers(30);
  panel.querySelector(".close").onclick = () => select(-1);
  panel.querySelectorAll("[data-mode]").forEach(b => b.onclick = () => show(b.dataset.mode));
  show("direct", false);
  if (was) map.resize();
  if (move) map.goto(v, 9);
  try {
    const d = await definition(v);
    if (sel !== v) return;
    $("#def").innerHTML = d && d[0] ? (d[1] ? `<em><i>${esc(d[1])}</i>${d[2] ? " · " + esc(d[2].replace(/\.$/, "")) : ""}</em><br>` : "") + linkDefinition(d[0], needs) : "<em>This edition gives no definition.</em>";
  } catch (e) { if (sel === v) $("#def").innerHTML = `<em>${esc(e.message)}</em>`; }
}

function show(m, zoom = true) {
  mode = m;
  document.querySelectorAll(".seg button").forEach(b => b.setAttribute("aria-pressed", b.dataset.mode === m));
  const needs = [...needsOf(sel)], users = [...usersOf(sel)];
  if (m === "direct") {
    map.highlight(sel, [...needs, ...users], [...users.slice(0, 3000).map(u => [sel, u, .95, .81, .42, users.length > 300 ? .12 : .5]), ...needs.map(u => [sel, u, 1, 1, 1, .85])]);
  } else {
    const ids = m === "down" ? closure(sel, needsOf, true) : closure(sel, usersOf, false), in_ = new Set(ids).add(sel);
    const lines = [];
    for (const i of ids.length > 20000 ? [] : in_) { const p = D.parent[i]; if (p >= 0 && in_.has(p)) lines.push([i, p, 1, 1, 1, .22]); }
    map.highlight(sel, ids, lines);
  }
  if (zoom) map.fit();
}

/* Unlocking playback */
let t0 = 0, r0 = 0;
const cum = [];
function setRound(r) {
  map.now = r; $("#round").value = Math.floor(r);
  const k = Math.floor(r);
  $("#readout").innerHTML = k ? `<b>Round ${k}</b> · <b>${num(cum[k])}</b> of ${num(S.n)} unlocked` : `<b>${num(cum[0])} starting words</b> · the rest are locked`;
  $("#histo .done").setAttribute("width", 100 * r / S.rounds);
  map.draw();
}
const PLAY = "M7 4.5v15l12-7.5z", PAUSE = "M6 5h4v14H6zM14 5h4v14h-4z";
function play(from) {
  if (sel >= 0) select(-1);
  r0 = from ?? (map.now >= S.rounds ? 0 : map.now); t0 = performance.now(); playing = true;
  $("#playicon").setAttribute("d", PAUSE); $("#play").setAttribute("aria-label", "Pause the unlocking");
  requestAnimationFrame(tick);
}
function stop() {
  if (!playing) return;
  playing = false;
  $("#playicon").setAttribute("d", PLAY); $("#play").setAttribute("aria-label", "Play the unlocking");
  if (rec) rec.recorder.stop();
}
function tick(t) {
  if (!playing) return;
  const e = Math.max(0, (t - t0) / 1000 - (r0 === 0 ? 1.2 : 0));
  const r = Math.min(S.rounds, r0 + e * 9);
  setRound(r);
  if (r < S.rounds) return requestAnimationFrame(tick);
  if (rec) return setTimeout(stop, 1500);
  stop();
}

function record() {
  const type = ["video/mp4;codecs=avc1", "video/webm;codecs=vp9", "video/webm"].find(t => window.MediaRecorder && MediaRecorder.isTypeSupported(t));
  if (!type) return alert("This browser cannot record video. Try Chrome or Edge.");
  if (sel >= 0) select(-1);
  map.fit(false);
  const c = document.createElement("canvas"); c.width = 1080; c.height = 1200;
  const x = c.getContext("2d"), chunks = [], btn = $("#record");
  const recorder = new MediaRecorder(c.captureStream(60), { mimeType: type, videoBitsPerSecond: 7e6 });
  recorder.ondataavailable = e => chunks.push(e.data);
  recorder.onstop = () => {
    const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob(chunks, { type }));
    a.download = "dictionary-tree." + (type.includes("mp4") ? "mp4" : "webm"); a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    rec = null; map.onframe = () => {}; btn.textContent = "Save video";
  };
  map.onframe = () => {
    const m = map.world * map.view.s + 8, ox = -map.view.x * map.view.s + map.w / 2, oy = -map.view.y * map.view.s + map.h / 2, k = map.dpr;
    x.fillStyle = "#131a21"; x.fillRect(0, 0, 1080, 1200);
    for (const s of [map.c, map.lc]) x.drawImage(s, (ox - m) * k, (oy - m) * k, 2 * m * k, 2 * m * k, 20, 130, 1040, 1040);
    const r = Math.floor(map.now);
    x.fillStyle = "#eef1f3"; x.font = "700 40px Besley"; x.fillText(r ? `Round ${r}` : "The starting words", 40, 70);
    x.fillStyle = "#a9b5c0"; x.font = "500 28px 'Instrument Sans'"; x.fillText(`${num(cum[r])} of ${num(S.n)} words unlocked`, 40, 112);
  };
  rec = { recorder }; btn.textContent = "Recording…";
  recorder.start(); play(0);
}

function setupPlayer() {
  let t = 0; for (const c of S.perRound) cum.push(t += c);
  const n = S.rounds, top = Math.sqrt(Math.max(...S.perRound.slice(2))), h = $("#histo");
  let d = ""; for (let r = 1; r <= n; r++) { const y = 22 * Math.min(1, Math.sqrt(S.perRound[r]) / top); d += `M${100 * (r - .5) / n} 22V${22 - y}`; }
  h.setAttribute("viewBox", "0 0 100 22");
  h.innerHTML = `<defs><clipPath id="cp"><rect class="done" x="0" y="0" width="100" height="22"/></clipPath></defs>
    <path d="${d}" stroke="#46545f" stroke-width="1.6" vector-effect="non-scaling-stroke"/><path d="${d}" stroke="#338ced" stroke-width="1.6" vector-effect="non-scaling-stroke" clip-path="url(#cp)"/>`;
  $("#round").max = n;
  $("#round").oninput = e => { stop(); if (sel >= 0) select(-1); setRound(+e.target.value); };
  $("#play").onclick = () => playing ? stop() : play();
  $("#record").onclick = () => rec ? stop() : record();
}

function setupSearch() {
  const box = $("#search"), list = $("#suggest");
  let hits = [], at = 0;
  const close = () => { list.hidden = true; box.setAttribute("aria-expanded", "false"); };
  const draw = () => {
    list.innerHTML = hits.length ? hits.map((v, i) => `<li role="option" data-id="${v}" aria-selected="${i === at}">${esc(D.names[v])}<span>${D.stage[v] ? "round " + D.stage[v] : KIND_NAME[D.cat[v]].toLowerCase()}</span></li>`).join("") : `<li>No word matches “${esc(box.value.trim())}”</li>`;
    list.hidden = false; box.setAttribute("aria-expanded", "true");
  };
  box.oninput = () => {
    const q = box.value.trim().toLowerCase(); at = 0;
    if (!q) return close();
    const pre = []; let lo = 0, hi = D.n;
    while (lo < hi) { const m = lo + hi >> 1; D.names[m] < q ? lo = m + 1 : hi = m; }
    for (let i = lo; i < D.n && D.names[i].startsWith(q); i++) pre.push(i);
    pre.sort((a, b) => (D.names[b] === q) - (D.names[a] === q) || D.uses[b] - D.uses[a]);
    hits = pre.slice(0, 8); draw();
  };
  const go = v => { box.value = ""; close(); box.blur(); select(v); };
  box.onkeydown = e => {
    if (e.key === "Escape") return close();
    if (list.hidden || !hits.length) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); at = (at + (e.key === "ArrowDown" ? 1 : hits.length - 1)) % hits.length; draw(); }
    if (e.key === "Enter") go(hits[at]);
  };
  list.onpointerdown = e => { const li = e.target.closest("[data-id]"); if (li) { e.preventDefault(); go(+li.dataset.id); } };
  box.onblur = () => setTimeout(close, 100);
}

function route() {
  const [view, w] = location.hash.slice(1).split("/");
  const v = ["findings", "words"].includes(view) ? view : "map";
  document.body.dataset.view = v;
  document.querySelectorAll("[data-nav]").forEach(a => a.dataset.nav === v ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  if (v !== "map") return stop();
  if (map) { map.resize(); if (w) { const i = D.index.get(decodeURIComponent(w)); if (i !== undefined && i !== sel) select(i); } }
}

function setupTips() {
  const tip = $("#tip");
  const move = e => {
    const t = e.target.closest?.("[data-tip]");
    tip.hidden = !t; if (!t) return;
    tip.textContent = t.dataset.tip;
    tip.style.left = Math.max(8, Math.min(innerWidth - tip.offsetWidth - 8, e.clientX + 12)) + "px"; tip.style.top = Math.max(8, e.clientY - 40) + "px";
  };
  document.addEventListener("pointermove", move); document.addEventListener("pointerdown", move);
}

(async () => {
  try {
    await load();
  } catch (e) { $("#loading").textContent = e.message; return; }
  renderFindings($("#view-findings"), S);
  renderWords($("#view-words"), D, S, undef);
  setupTips();
  document.addEventListener("click", e => {
    const a = e.target.closest("[data-id]"); if (a && a.closest("#panel")) return select(+a.dataset.id);
    const b = e.target.closest("[data-word]"); if (b) location.hash = "#map/" + encodeURIComponent(b.dataset.word);
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Enter" && e.target.matches("a[data-id]")) select(+e.target.dataset.id);
    if (e.key === "Escape" && sel >= 0 && e.target !== $("#search")) select(-1);
  });
  addEventListener("hashchange", route);
  try { map = new WordMap($("#gl"), $("#labels"), D, S); }
  catch (e) { $("#loading").textContent = e.message; route(); return; }
  const counts = [S.noEntry, S.circular, S.breakers, S.n - S.start];
  document.querySelectorAll("#key button").forEach(b => {
    const k = +b.dataset.kind; b.querySelector("b").textContent = num(counts[k]);
    b.onclick = () => { map.shown[k] ^= 1; b.setAttribute("aria-pressed", !!map.shown[k]); map.draw(); };
  });
  $("#zin").onclick = () => map.zoomAt(1.6); $("#zout").onclick = () => map.zoomAt(1 / 1.6); $("#zfit").onclick = () => map.fit();
  map.onpick = v => { if (v >= 0) select(v, false); else if (sel >= 0) select(-1); };
  const hv = $("#hover");
  map.onhover = (v, e) => {
    hv.hidden = v < 0; if (v < 0) return;
    hv.innerHTML = `<b>${esc(D.names[v])}</b> · ${D.stage[v] ? "round " + D.stage[v] : KIND_NAME[D.cat[v]].toLowerCase()}`;
    hv.style.left = Math.min(innerWidth - hv.offsetWidth - 8, e.clientX + 14) + "px"; hv.style.top = e.clientY - 38 + "px";
  };
  setupPlayer(); setupSearch();
  setRound(S.rounds);
  await document.fonts.ready;
  $("#loading").hidden = true;
  const deep = location.hash.includes("/");
  route();
  if (!deep && document.body.dataset.view === "map" && !calm) play(0);
  window.ready = true;
})();
