"use strict";
const $ = (s) => document.querySelector(s);
let info = null, char = null, state = null, lastJobs = {};

async function api(path, opts = {}) {
  const r = await fetch(path, opts);
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail || msg; } catch (e) {}
    alert(msg);
    throw new Error(msg);
  }
  return r.json();
}
const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" },
                                          body: JSON.stringify(body || {}) });
const file = (rel) => `/files/${char}/${rel}?t=${Date.now()}`;
const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else if (v !== undefined && v !== null) e.setAttribute(k, v);
  }
  for (const kid of kids) e.append(kid);
  return e;
};

async function loadInfo() {
  info = await api("/api/info");
  const s = $("#status");
  s.textContent = info.mock ? "MOCK (không GPU)" : (info.comfy_ready ? "ComfyUI sẵn sàng" : "ComfyUI đang khởi động…");
  s.className = "pill " + (info.mock || info.comfy_ready ? "ok" : "bad");
  const sel = $("#charSelect");
  sel.innerHTML = "";
  sel.append(el("option", { value: "" }, "— chọn nhân vật —"));
  for (const c of info.characters) sel.append(el("option", { value: c }, c));
  const wanted = location.hash.slice(1);
  if (info.characters.includes(wanted)) { sel.value = wanted; await select(wanted); }
}

async function select(c) {
  char = c || null;
  location.hash = char || "";
  $("#main").hidden = !char;
  if (char) await refresh();
}

async function refresh() {
  if (!char) return;
  const r = await api(`/api/chars/${char}`);
  state = r.state;
  renderViews();
  renderClips();
  renderSheets();
}

function renderViews() {
  const box = $("#views");
  box.innerHTML = "";
  for (const d of info.directions) {
    const v = state.views[d] || { candidates: [], approved: null, mirror: false };
    const card = el("div", { class: "view" });
    card.append(el("h4", {}, d, el("span", { class: v.approved !== null ? "qa ok" : "qa bad" },
      d === "S" ? "ảnh gốc" : (v.approved !== null ? `đã duyệt #${v.approved}${v.mirror ? " (lật)" : ""}` : "chưa duyệt"))));
    if (v.approved !== null) card.append(el("img", { class: "main checker", src: file(`views/${d}/approved.png`) }));
    else card.append(el("div", { class: "main checker", style: "aspect-ratio:1" }));
    if (d !== "S") {
      const cands = el("div", { class: "cands" });
      for (const c of v.candidates) {
        cands.append(el("img", {
          class: "checker" + (c.k === v.approved ? " on" : ""), src: file(`views/${d}/cand_${c.k}.png`),
          title: `ứng viên #${c.k} · điểm ${c.score}`,
          onclick: () => post(`/api/chars/${char}/views/${d}/approve`, { candidate: c.k, mirror: false }).then(refresh),
        }));
      }
      card.append(cands);
      card.append(el("div", { class: "btns" },
        el("button", { onclick: () => post(`/api/chars/${char}/turnaround`, { directions: [d] }).then(pollSoon) }, "Sinh thêm"),
        el("button", {
          disabled: v.approved === null ? "" : null,
          onclick: () => post(`/api/chars/${char}/views/${d}/approve`, { candidate: v.approved, mirror: !v.mirror }).then(refresh),
        }, "Lật gương")));
    }
    box.append(card);
  }
}

function allViewsApproved() {
  return info.directions.every((d) => state.views[d] && state.views[d].approved !== null && state.views[d].approved !== undefined);
}

const animations = [];
function animate(canvas, src, columns, cell) {
  const img = new Image();
  img.src = src;
  const ctx = canvas.getContext("2d");
  canvas.width = cell; canvas.height = cell;
  animations.push({ canvas, img, ctx, columns, cell });
}
let tick = 0;
setInterval(() => {
  tick++;
  for (const a of animations) {
    if (!a.img.complete || !a.canvas.isConnected) continue;
    const f = tick % a.columns;
    a.ctx.clearRect(0, 0, a.cell, a.cell);
    a.ctx.drawImage(a.img, f * a.cell, 0, a.cell, a.cell, 0, 0, a.cell, a.cell);
  }
}, 125);

function renderClips() {
  const ok = allViewsApproved();
  $("#runAll").disabled = !ok;
  $("#actionsHint").textContent = ok ? "Mỗi ô: animation 6 cột đã ép palette. Chọn take khác hoặc “Làm lại”. Viền đỏ = QA tự động trượt."
                                     : "Duyệt đủ 5 hướng ở bước 1 để mở bước này.";
  const t = $("#clips");
  t.innerHTML = "";
  animations.length = 0;
  const head = el("tr", {}, el("th", {}, "action"));
  for (const d of info.directions) head.append(el("th", {}, d));
  t.append(head);
  for (const [name, a] of Object.entries(info.actions)) {
    const row = el("tr", {}, el("th", {}, name, el("br"), el("small", {}, a.select), el("br"),
      el("button", { disabled: ok ? null : "", onclick: () => post(`/api/chars/${char}/actions`, { actions: [name] }).then(pollSoon) }, "Chạy")));
    for (const d of info.directions) {
      const slot = ((state.clips || {})[name] || {})[d];
      const td = el("td");
      if (slot && slot.takes.length) {
        const take = slot.approved !== null && slot.approved !== undefined ? slot.approved : slot.takes[slot.takes.length - 1].take;
        const meta = slot.takes.find((x) => x.take === take);
        const canvas = el("canvas", { class: "checker" });
        td.append(canvas);
        animate(canvas, file(`frames/${name}/${d}/take_${take}/preview.png`), info.columns, info.cell);
        const sel = el("select", { onchange: (e) => post(`/api/chars/${char}/clips/${name}/${d}/approve`, { take: +e.target.value }).then(refresh) });
        for (const x of slot.takes) sel.append(el("option", { value: x.take }, `take ${x.take} ${x.passed ? "✓" : "✗"}${x.take === slot.approved ? " (duyệt)" : ""}`));
        sel.value = take;
        td.append(sel);
        if (slot.stale) td.append(el("div", { class: "stale" }, "view đã đổi, nên làm lại"));
        td.append(el("div", { class: "qa " + (meta.passed ? "ok" : "bad") }, meta.passed ? "QA đạt" : meta.failures.slice(0, 3).join("; ")));
      } else td.append(el("div", { class: "qa" }, "—"));
      td.append(el("button", { disabled: ok ? null : "", onclick: () => post(`/api/chars/${char}/actions`, { actions: [name], directions: [d] }).then(pollSoon) }, "Làm lại"));
      row.append(td);
    }
    t.append(row);
  }
}

async function renderSheets() {
  const box = $("#sheets");
  box.innerHTML = "";
  $("#download").hidden = true;
  let meta;
  try {
    const r = await fetch(file("output/metadata.json"));
    if (!r.ok) return;
    meta = await r.json();
  } catch (e) { return; }
  $("#download").hidden = false;
  $("#download").href = `/api/chars/${char}/download`;
  box.append(el("p", { class: "hint" }, `Ô ${meta.cell.width}×${meta.cell.height}, origin (${meta.origin.x}, ${meta.origin.y}), hàng: ${meta.rows.map((r) => r.direction).join(", ")}. SW/W/NW = lật SE/E/NE.`));
  for (const [name, a] of Object.entries(meta.actions)) {
    box.append(el("h4", {}, `${a.file} · ${a.fps} fps${a.hitFrame !== null ? ` · hitFrame ${a.hitFrame}` : ""}`));
    box.append(el("img", { class: "checker", src: file(`output/${a.file}`) }));
  }
  box.append(el("img", { src: file("output/palette.png"), title: "palette" }));
}

async function pollJobs() {
  try {
    const r = await api("/api/jobs");
    const box = $("#jobs");
    box.innerHTML = "";
    let changed = false;
    for (const j of r.jobs.slice(0, 15)) {
      box.append(el("div", { class: j.status }, `${j.status} · ${j.kind} · ${j.char}${j.error ? " · " + j.error : ""}`));
      if (lastJobs[j.id] && lastJobs[j.id] !== j.status && j.char === char) changed = true;
      lastJobs[j.id] = j.status;
    }
    $("#log").textContent = r.log.slice(-60).join("\n");
    if (changed) await refresh();
  } catch (e) {}
}
function pollSoon() { setTimeout(pollJobs, 300); }
setInterval(pollJobs, 2000);
setInterval(async () => { if (char && Object.values(lastJobs).includes("running")) await refresh(); }, 6000);

$("#charSelect").addEventListener("change", (e) => select(e.target.value));
$("#runTurn").addEventListener("click", () => post(`/api/chars/${char}/turnaround`, {}).then(pollSoon));
$("#runAll").addEventListener("click", () => post(`/api/chars/${char}/actions`, {}).then(pollSoon));
$("#runPack").addEventListener("click", () => post(`/api/chars/${char}/pack`, {}).then(pollSoon));
$("#newChar").addEventListener("submit", async (e) => {
  e.preventDefault();
  const r = await api("/api/chars", { method: "POST", body: new FormData(e.target) });
  e.target.reset();
  await loadInfo();
  $("#charSelect").value = r.char;
  await select(r.char);
});
loadInfo();
pollJobs();
