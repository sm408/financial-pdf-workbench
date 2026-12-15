"use strict";
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

/* ---------- icons (24x24 line icons) ---------- */
const P = {
  upload: "M12 16V4m0 0L7 9m5-5 5 5M4 20h16", folder: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
  file: "M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5", check: "M5 12.5l4.5 4.5L19 7.5",
  alert: "M12 8v5m0 3.5v.01M10.3 4.3L2.8 17.5A2 2 0 0 0 4.5 20.5h15a2 2 0 0 0 1.7-3L13.7 4.3a2 2 0 0 0-3.4 0z",
  clock: "M12 7v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z", loader: "M12 3a9 9 0 1 0 9 9",
  trash: "M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3", retry: "M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7",
  x: "M6 6l12 12M18 6L6 18", search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM21 21l-4.3-4.3",
  sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4",
  moon: "M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z", plus: "M12 5v14M5 12h14", download: "M12 4v12m0 0l-5-5m5 5l5-5M4 20h16",
  copy: "M9 9h10v11H9zM5 15V4h10", chev: "M9 6l6 6-6 6", layers: "M12 3l9 5-9 5-9-5 9-5zM3 13l9 5 9-5",
  list: "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01", history: "M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5M12 7v5l3 2",
  terminal: "M4 6l6 6-6 6M12 18h8", table: "M3 5h18v14H3zM3 10h18M9 5v14", image: "M3 5h18v14H3zM8 10a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zM21 16l-5-5-8 8",
  pencil: "M4 20h4L19 9l-4-4L4 16z", stop: "M7 7h10v10H7z", panel: "M3 5h18v14H3zM9 5v14", sliders: "M4 7h10M18 7h2M4 17h2M10 17h10M14 4v6M6 14v6",
  keyboard: "M3 6h18v12H3zM7 10h.01M11 10h.01M15 10h.01M7 14h10", arrow: "M5 12h14m-6-6 6 6-6 6", sparkle: "M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8zM19 17l.7 1.8L21.5 19.5l-1.8.7L19 22l-.7-1.8-1.8-.7 1.8-.7z", shield: "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z", building: "M5 21V4h9v17M14 9h5v12M9 8h1M9 12h1M9 16h1M3 21h18", crop: "M6 2v14h14M2 6h14v14",
};
const icon = n => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="${P[n] || ""}"/></svg>`;
function hydrate(root = document) { $$("[data-i]", root).forEach(e => { if (!e.dataset.done) { e.insertAdjacentHTML("afterbegin", icon(e.dataset.i)); e.dataset.done = 1; } }); }

const store = { get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } }, set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { } } };
async function api(path, opts = {}) {
  const r = await fetch(path, opts);
  if (!r.ok) { let m = r.statusText; try { m = (await r.json()).detail || m; } catch { } throw new Error(m); }
  return r.headers.get("content-type")?.includes("json") ? r.json() : r;
}
const post = (p, body) => api(p, { method: "POST", headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined });

function toast(msg, kind = "") {
  const t = document.createElement("div"); t.className = "toast " + kind; t.textContent = msg; $("#toasts").appendChild(t);
  setTimeout(() => t.remove(), kind === "err" ? 6000 : 3200);
}
function modal({ title, text = "", input = null, ok = "OK", danger = false }) {
  return new Promise(res => {
    const m = $("#modal"), i = $("#mInput");
    $("#mTitle").textContent = title; $("#mText").textContent = text; i.hidden = input === null; i.value = input ?? "";
    $("#mOk").textContent = ok; $("#mOk").className = "btn " + (danger ? "danger" : "primary"); m.hidden = false; (input === null ? $("#mOk") : i).focus();
    const done = v => { m.hidden = true; $("#mOk").onclick = $("#mCancel").onclick = i.onkeydown = null; res(v); };
    $("#mOk").onclick = () => done(input === null ? true : i.value.trim()); $("#mCancel").onclick = () => done(null);
    i.onkeydown = e => { if (e.key === "Enter") $("#mOk").click(); if (e.key === "Escape") done(null); };
  });
}
const ago = t => { const s = Math.max(0, Date.now() / 1000 - t); return s < 60 ? "just now" : s < 3600 ? Math.floor(s / 60) + " min ago" : s < 86400 ? Math.floor(s / 3600) + " h ago" : new Date(t * 1000).toLocaleDateString(); };
/* Parse confidence (0-1): <60% low (review first), <80% mid. Mirrors parsing/pdf_parser/confidence.py. */
const cfBand = c => c == null ? "none" : c < 0.6 ? "low" : c < 0.8 ? "mid" : "high";
const cfChip = (c, why) => c == null ? "" : `<span class="cf ${cfBand(c)}" title="Parse confidence ${Math.round(c * 100)}%${why && why.length ? " — " + esc(why.join("; ")) : ""}">${Math.round(c * 100)}%</span>`;
const clock = t => new Date(t * 1000).toLocaleTimeString([], { hour12: false });
const dur = s => s < 60 ? Math.round(s) + "s" : Math.floor(s / 60) + "m " + String(Math.round(s % 60)).padStart(2, "0") + "s";
const fpath = d => (d.folder ? d.folder + "/" : "") + d.filename;

function formModal({ title, text = "", fields, ok = "Save", datalist = null }) {
  return new Promise(res => {
    const m = document.createElement("div"); m.className = "modal";
    const val = o => (o && typeof o === "object") ? o.value : o, lab = o => (o && typeof o === "object") ? o.label : (o === "" ? "—" : o);
    m.innerHTML = `<div class="card"><h3>${esc(title)}</h3>${text ? `<p>${esc(text)}</p>` : ""}${fields.map(f => `<label class="ff"><span>${esc(f.label)}</span>${f.options
      ? `<select name="${f.name}">${f.options.map(o => `<option value="${esc(val(o))}" ${val(o) === f.value ? "selected" : ""}>${esc(lab(o))}</option>`).join("")}</select>`
      : `<input name="${f.name}" value="${esc(f.value ?? "")}" ${f.list ? `list="${f.list}"` : ""}>`}</label>`).join("")}
      ${datalist ? `<datalist id="fin-concepts">${datalist.map(c => `<option value="${esc(c)}">`).join("")}</datalist>` : ""}
      <div class="row"><button class="btn" data-c>Cancel</button><button class="btn primary" data-o>${esc(ok)}</button></div></div>`;
    document.body.appendChild(m);
    const done = v => { m.remove(); res(v); };
    m.querySelector("[data-c]").onclick = () => done(null);
    m.querySelector("[data-o]").onclick = () => done(Object.fromEntries([...m.querySelectorAll("[name]")].map(i => [i.name, i.value])));
    m.onkeydown = e => { if (e.key === "Enter" && e.target.tagName !== "SELECT") m.querySelector("[data-o]").click(); if (e.key === "Escape") done(null); };
    (m.querySelector("input,select") || m).focus();
  });
}
