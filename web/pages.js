"use strict";
/* Findings and Starting words pages. */

const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const num = n => Number(n).toLocaleString("en-GB");
const pct = (a, b, d = 1) => (100 * a / b).toFixed(d) + "%";
const KIND_NAME = ["No definition", "Defined by itself", "Breaks a loop", "Unlocked"];
const word = w => `<button type="button" data-word="${esc(w)}">${esc(w)}</button>`;

function bars(rows, { color, lab = 130, fmt = num, max, link = true }) {
  const top = max || Math.max(...rows.map(r => r[1]));
  return `<div class="bars" style="--lab:${lab}px">` + rows.map(([name, v, c, tip]) => {
    const tag = link ? "button" : "div";
    return `<${tag} class="row" ${link ? `type="button" data-word="${esc(name)}"` : ""} ${tip ? `data-tip="${esc(tip)}"` : ""}><span>${esc(name)}</span>
      <span class="b"><i style="width:calc((100% - 70px) * ${(v / top).toFixed(4)});background:${typeof color === "function" ? color(c) : color}"></i><em>${fmt(v)}</em></span></${tag}>`;
  }).join("") + "</div>";
}

const SHORT = { "Most used, updated each step": "Most used, rechecked", "Uses × definition length, updated each step": "Best connected, rechecked" };

function roundsChart(s, W) {
  const H = 220, L = 46, B = 26, T = 8, data = s.perRound.slice(1), max = 2000, n = data.length;
  const bw = (W - L) / n, y = v => T + (H - T - B) * (1 - Math.min(v, max) / max);
  let out = `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Words unlocked in each round">`;
  for (const g of [0, 1000, 2000]) out += `<line class="grid" x1="${L}" x2="${W}" y1="${y(g)}" y2="${y(g)}"/><text x="${L - 8}" y="${y(g) + 4}" text-anchor="end">${num(g)}</text>`;
  data.forEach((v, i) => {
    const x = L + i * bw, h = H - B - y(v);
    out += `<rect x="${x.toFixed(2)}" y="${y(v).toFixed(1)}" width="${Math.max(bw * .6, bw - .9).toFixed(2)}" height="${Math.max(h, .8).toFixed(1)}" fill="#338ced"/>`;
  });
  for (let r = 50; r <= n; r += 50) out += `<text x="${L + (r - .5) * bw}" y="${H - 6}" text-anchor="middle">${W < 500 ? "" : "Round "}${r}</text>`;
  if (data[0] > max) out += `<text x="${L + bw + 8}" y="${T + 12}">${num(data[0])} in round 1 (bar cut short)</text>`;
  data.forEach((v, i) => out += `<rect x="${(L + i * bw).toFixed(2)}" y="0" width="${bw.toFixed(2)}" height="${H - B}" fill="transparent" data-tip="Round ${i + 1}: ${num(v)} words unlocked"/>`);
  return out + "</svg>";
}

function renderFindings(el, s) {
  const kinds = [["breakers", 2, "Breaks a loop", "Chosen because words like “part” and “piece” define each other, so one has to be given."],
    ["noEntry", 0, "No definition", "Used in definitions, but this edition has no entry for them. Mostly places, people and Latin names."],
    ["circular", 1, "Defined by itself", "Every usable meaning uses the word itself, so it can never unlock on its own."]];
  const gap = s.start - s.lower;
  const best = Math.min(...Object.values(s.baselines));
  const compare = [["Optimised search", s.start], ...Object.entries(s.baselines).sort((a, b) => a[1] - b[1]).map(([k, v]) => [SHORT[k] || k, v])];
  el.innerHTML = `
  <div class="lead">
    <div class="num">${num(s.start)}</div>
    <p>words are enough to unlock all ${num(s.n)} words in Webster’s 1913 dictionary. That is ${pct(s.start, s.n)} of it. The other ${num(s.n - s.start)} can each be understood from words you already have.</p>
  </div>
  <div class="stack">${kinds.map(([k, c]) => `<span style="flex:${s[k]};background:${KIND_COLOR[c]}" data-tip="${KIND_NAME[c]}: ${num(s[k])}"></span>`).join("")}</div>
  <div class="legend">${kinds.map(([k, c, t, d]) => `<div><i class="swatch" style="background:${KIND_COLOR[c]}"></i><b>${num(s[k])}</b><p>${t}. ${d}</p></div>`).join("")}</div>

  <div class="block two">
    <div>
      <h2>How close to perfect is it?</h2>
      <p class="sub">${gap ? `No method can do it with fewer than ${num(s.lower)} words. That is proven, so this answer is at most ${num(gap)} words (${pct(gap, s.start)}) above the true minimum.` : `This is proven to be the true minimum.`}</p>
      ${bars(compare.map(([k, v], i) => [k, v, i]), { color: i => i ? "#5b6975" : "#338ced", lab: 190, link: false })}
      <p class="sub" style="margin-top:14px">Simple strategies, such as taking the most used words first, need at least ${num(best - s.start)} more.</p>
    </div>
    <div>
      <h2>Take one word away</h2>
      <p class="sub">Without a starting word, everything built on it stays locked. These everyday words hold up the most, out of ${num(s.n)}. Grammar words such as “of” and “the” are left out.</p>
      ${bars(s.opens.slice(0, 12), { color: "#e76624", lab: 110, max: s.n })}
    </div>
  </div>

  <div class="block">
    <h2>The dictionary opens in ${s.rounds} rounds</h2>
    <p class="sub">Each round unlocks every word whose definition is now fully known. Progress comes in waves: one hard word can hold back thousands, then let them through together.</p>
    <div id="rounds"></div>
  </div>

  <div class="block">
    <h2>The longest wait: ${s.chain.length - 1} steps from “${esc(s.chain[0])}” to “${esc(s.chain[s.chain.length - 1])}”</h2>
    <p class="sub">Each word here was the last one needed before the next could unlock. Select any word to see it on the map.</p>
    <div class="chain" tabindex="0">${s.chain.map((w, i) => `<button type="button" data-word="${esc(w)}" ${i === s.chain.length - 1 ? 'class="end"' : ""}>${esc(w)}</button>`).join("<s>→</s>")}</div>
  </div>

  <div class="block two">
    <div>
      <h2>Hardest to unlock</h2>
      <p class="sub">Last to open, with the number of other words each one rests on.</p>
      ${table(["Word", "Round", "Rests on"], s.deepest)}
    </div>
    <div>
      <h2>Harder than they look</h2>
      <p class="sub">The last common words to open: each appears in at least 100 definitions.</p>
      ${table(["Word", "Round", "Used in"], s.deepestCommon)}
    </div>
  </div>

  <div class="block two">
    <div>
      <h2>The dictionary’s favourite words</h2>
      <p class="sub">Number of definitions each word appears in.</p>
      <div class="tabs" id="usedtabs"><button type="button" aria-pressed="true">Without grammar words</button><button type="button" aria-pressed="false">All words</button></div>
      <div id="used"></div>
    </div>
    <div>
      <h2>Most demanding</h2>
      <p class="sub">Words that rest on the largest number of others, counting everything all the way down.</p>
      ${bars(s.heaviest, { color: "#338ced", lab: 130 })}
    </div>
  </div>

  <div class="block">
    <h2>${num(s.pairCount)} pairs define each other</h2>
    <p class="sub">Look up one and it sends you to the other. Larger loops tie ${num(s.knot)} words into a single knot where every word leads back to every other.</p>
    <div class="pairs">${s.pairs.map(([a, b]) => `<div>${word(a)}<s>⇄</s>${word(b)}</div>`).join("")}</div>
  </div>

  <div class="block two">
    <div class="names">
      <h2>Words the dictionary forgot</h2>
      <p class="sub">Most used words with no definition of their own. <a href="#words">See all ${num(s.noEntry)}</a>.</p>
      ${bars(s.missingUsed.slice(0, 14).map(r => [r[0], r[1]]), { color: "#00a888", lab: 120 })}
    </div>
    <div>
      <h2>Most words are never used</h2>
      <p class="sub">${num(s.neverUsed)} words (${pct(s.neverUsed, s.n, 0)}) appear in no definition at all. They are the leaves of the tree: learn them or skip them, and nothing else changes.</p>
      <h2 style="margin-top:40px">Longest main definitions</h2>
      <p class="sub">Counted in different words needed.</p>
      ${bars(s.longestDef.slice(0, 5), { color: "#338ced", lab: 200 })}
    </div>
  </div>

  <div class="block">
    <h2>How this was worked out</h2>
    <div class="notes">
      <p><b>The source.</b> Webster’s Unabridged Dictionary (1913), from Project Gutenberg. The Oxford English Dictionary is not free to download or reuse.</p>
      <p><b>One meaning per word.</b> Each word uses its first meaning that is not marked obsolete. If that meaning uses the word itself, the next one that doesn’t is used. Where a spelling has several entries, the fullest one counts. Quotations and examples are left out.</p>
      <p><b>Word forms.</b> “Running” counts as “run” unless it has its own entry. Obvious scanning errors were corrected, and every correction is logged.</p>
      <p><b>The puzzle.</b> Choosing the fewest words that break every loop is called the minimum feedback vertex set problem. It is one of the classic hard problems in computing.</p>
      <p><b>The solution.</b> Exact simplification settled all but ${num(s.kernel)} words. Simulated annealing then made billions of trial changes to those, and integer programming proved how few could ever be enough.</p>
      <p><b>What could differ.</b> Many other answers are as small or nearly as small, often by swapping near-synonyms. Rounds and waiting chains depend on which answer is used. The total barely does.</p>
      <p><b>Gaps in the scan.</b> A few common words, such as “rabbit” and “pace”, are missing from the digital text, so they count as having no definition.</p>
    </div>
  </div>`;

  const box = el.querySelector("#rounds");
  new ResizeObserver(() => { const w = Math.round(box.clientWidth); if (w && w !== box.w) { box.w = w; box.innerHTML = roundsChart(s, w); } }).observe(box);

  const used = el.querySelector("#used"), tabs = [...el.querySelectorAll("#usedtabs button")];
  const show = k => {
    tabs.forEach((b, i) => b.setAttribute("aria-pressed", i === k));
    used.innerHTML = bars((k ? s.mostUsed : s.mostUsedContent).slice(0, 14), { color: c => KIND_COLOR[c], lab: 100 }) +
      `<p class="sub" style="margin-top:12px"><i class="swatch" style="background:${KIND_COLOR[2]}"></i> starting word &nbsp; ${k ? `<i class="swatch" style="background:${KIND_COLOR[1]}"></i> defined by itself &nbsp; ` : ""}<i class="swatch" style="background:${KIND_COLOR[3]}"></i> unlocked later</p>`;
  };
  tabs.forEach((b, i) => b.onclick = () => show(i));
  show(0);
}

const table = (head, rows) => `<table><thead><tr>${head.map((h, i) => `<th class="${i ? "r" : ""}">${h}</th>`).join("")}</tr></thead>
  <tbody>${rows.map(r => `<tr>${r.map((c, i) => i ? `<td class="r">${num(c)}</td>` : `<td>${word(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;

const UNDEF_NAME = { "proper name": "Person or place", "scientific name": "Scientific name", "fragment": "Foreign word or scan fragment", "ordinary word": "Missing from this edition", "empty entry": "Entry left blank" };

function renderWords(el, d, s, undef) {
  const type = new Map(undef.map(u => [u[0], u[1]]));
  const all = [];
  for (let i = 0; i < d.n; i++) if (d.stage[i] === 0) all.push(i);
  let kind = -1, letter = "", q = "", sort = 0, shown = 150;
  el.innerHTML = `
    <h2>The ${num(s.start)} starting words</h2>
    <p class="sub">Know these and you can work out every other word in the dictionary.</p>
    <div class="filters">
      <div class="tabs" id="wk">${[["All", -1], ["Breaks a loop", 2], ["Defined by itself", 1], ["No definition", 0]].map(([t, k]) => `<button type="button" data-k="${k}" aria-pressed="${k === -1}">${t}</button>`).join("")}</div>
      <div class="tabs" id="ws"><button type="button" aria-pressed="true">Most used</button><button type="button" aria-pressed="false">A to Z</button></div>
      <label class="sr" for="wq">Filter words</label><input id="wq" type="search" placeholder="Filter" autocapitalize="off" spellcheck="false">
      <a href="data/starting_words.csv" download>Download as CSV</a>
    </div>
    <div class="letters" role="group" aria-label="First letter">${[..."abcdefghijklmnopqrstuvwxyz"].map(c => `<button type="button" aria-pressed="false">${c}</button>`).join("")}</div>
    <div id="wt"></div>`;
  const $ = x => el.querySelector(x);
  const draw = () => {
    let rows = all.filter(i => (kind < 0 || d.cat[i] === kind) && (!letter || d.names[i][0] === letter) && (!q || d.names[i].includes(q)));
    rows.sort((a, b) => sort ? a - b : d.uses[b] - d.uses[a] || a - b);
    $("#wt").innerHTML = rows.length ? `<table><thead><tr><th>Word</th><th>Why it is needed</th><th class="r hide-s">Used in</th><th class="r">Words resting on it</th></tr></thead><tbody>${rows.slice(0, shown).map(i =>
      `<tr><td>${word(d.names[i])}</td><td><span class="kind"><i class="swatch" style="background:${KIND_COLOR[d.cat[i]]}"></i>${d.cat[i] ? KIND_NAME[d.cat[i]] : UNDEF_NAME[type.get(d.names[i])]}</span></td><td class="r hide-s">${num(d.uses[i])}</td><td class="r">${num(d.opens[i])}</td></tr>`).join("")}</tbody></table>
      <div class="more"><span>Showing ${num(Math.min(shown, rows.length))} of ${num(rows.length)}</span>${rows.length > shown ? '<button type="button" class="quiet">Show more</button>' : ""}</div>`
      : `<p class="sub">No starting words match. Clear the filter or choose another letter.</p>`;
    const m = $(".more button"); if (m) m.onclick = () => { shown += 300; draw(); };
  };
  const press = (list, on) => list.forEach(b => b.setAttribute("aria-pressed", b === on));
  const wk = [...el.querySelectorAll("#wk button")], ws = [...el.querySelectorAll("#ws button")], wl = [...el.querySelectorAll(".letters button")];
  wk.forEach(b => b.onclick = () => { kind = +b.dataset.k; shown = 150; press(wk, b); draw(); });
  ws.forEach((b, i) => b.onclick = () => { sort = i; press(ws, b); draw(); });
  wl.forEach(b => b.onclick = () => { const on = letter !== b.textContent; letter = on ? b.textContent : ""; shown = 150; press(wl, on ? b : null); draw(); });
  $("#wq").oninput = e => { q = e.target.value.trim().toLowerCase(); shown = 150; draw(); };
  draw();
}
