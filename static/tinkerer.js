"use strict";
/* PDF Tinkerer: its own page for working on PDFs (reorder / rotate / delete pages, merge, split, unlock, password-protect).
   Documents live in the same library as the workbench; files opened here are stored but not parsed. */
const T = { wss: [], ws: null, docs: [], cur: null, tab: "pages", checked: [], q: "", info: null };
const ICON = { stored: "file", done: "check", locked: "alert", queued: "clock", parsing: "loader", failed: "alert", cancelled: "stop" };
const docById = id => T.docs.find(d => d.id === id);
const sizeKB = n => n > 1e6 ? (n / 1e6).toFixed(1) + " MB" : Math.round(n / 1e3) + " KB";

async function loadWs(keep) {
  T.wss = await api("/api/workspaces");
  if (!keep || !T.wss.find(w => w.id === T.ws)) T.ws = (T.wss.find(w => w.name === "Tinkerer") || T.wss[0])?.id;
  $("#wsSel").innerHTML = T.wss.map(w => `<option value="${w.id}" ${w.id === T.ws ? "selected" : ""}>${esc(w.name)} (${w.docs})</option>`).join("");
}
async function loadDocs() {
  T.docs = await api(`/api/workspaces/${T.ws}/documents`);
  if (T.cur && !docById(T.cur)) T.cur = null;
  renderList(); $("#sStats").textContent = `${T.docs.length} PDFs in this workspace`;
}
function renderList() {
  const q = T.q.toLowerCase(), docs = T.docs.filter(d => !q || fpath(d).toLowerCase().includes(q));
  $("#list").innerHTML = docs.length ? docs.map(d => `<div class="doc ${d.status} ${T.cur === d.id ? "sel" : ""}" data-id="${d.id}">
      <input type="checkbox" data-chk="${d.id}" ${T.checked.includes(d.id) ? "checked" : ""} title="Select for merging" style="margin-top:3px">
      <span class="st">${icon(ICON[d.status] || "file")}</span>
      <div class="dn"><div class="nm" title="${esc(fpath(d))}">${esc(d.filename)}</div><div class="sub">${d.status === "locked" ? "Password protected" : d.status === "stored" ? "Not parsed · " + sizeKB(d.size) : d.pages ? d.pages + " pages · " + d.status : d.status}</div></div></div>`).join("")
    : `<div class="empty">${icon("upload")}<div>No PDFs here</div><div>Open some, or pick another workspace.</div></div>`;
}
$("#list").onclick = e => {
  const chk = e.target.closest("[data-chk]");
  if (chk) { const id = chk.dataset.chk; T.checked = chk.checked ? [...T.checked, id] : T.checked.filter(x => x !== id); return T.tab === "merge" && renderTab(); }
  const row = e.target.closest(".doc"); if (row) select(row.dataset.id);
};
$("#search").oninput = e => { T.q = e.target.value; renderList(); };
$("#wsSel").onchange = async e => { T.ws = +e.target.value; T.cur = null; T.checked = []; await loadDocs(); renderHead(); renderTab(); };

async function select(id, tab) {
  T.cur = id; T.info = null; renderList(); Pages.reset();
  const d = docById(id);
  try { T.info = await api(`/api/docs/${id}/pdfinfo`); } catch { T.info = { readable: false }; }
  T.tab = tab || (d?.status === "locked" || T.info.needs_password ? "security" : T.tab === "security" ? "pages" : T.tab);
  renderHead(); renderTab();
}
function renderHead() {
  const d = docById(T.cur), i = T.info || {};
  $("#head").innerHTML = d ? `<h2>${esc(d.filename)}</h2>
    <span class="chip">${icon("file")}${i.pages ?? d.pages ?? "?"} pages</span><span class="chip">${sizeKB(d.size)}</span>
    ${i.needs_password ? `<span class="chip warn">${icon("alert")}Password protected</span>` : i.restricted ? `<span class="chip warn">Restricted (copy/edit blocked)</span>` : i.encrypted ? `<span class="chip">Encrypted</span>` : ""}
    <span class="grow"></span>
    <a class="btn sm" href="/api/docs/${d.id}/pdf" target="_blank">${icon("file")}View PDF</a>
    <button class="btn sm" id="parseBtn" title="Send this PDF to the workbench's parser">${icon("table")}Parse in workbench</button>`
    : `<h2>Nothing open</h2>`;
  $$("#tabs button").forEach(b => b.classList.toggle("on", b.dataset.tab === T.tab));
}
$("#head").onclick = async e => {
  if (!e.target.closest("#parseBtn")) return;
  try { await post(`/api/docs/${T.cur}/retry`); toast("Queued for parsing — open the Workbench to follow it", "ok"); await loadDocs(); } catch (er) { toast(er.message, "err"); }
};
$("#tabs").onclick = e => { const b = e.target.closest("button"); if (b) { T.tab = b.dataset.tab; renderHead(); renderTab(); } };

/* ---------------- tabs ---------------- */
function renderTab() {
  const el = $("#pane"), d = docById(T.cur);
  if (T.tab === "merge") return renderMerge(el);
  if (!d) { el.innerHTML = `<div class="center"><div class="empty">${icon("pencil")}<div><b>Open or pick a PDF</b></div><div>Drop files anywhere, or choose one from the list.</div></div></div>`; return; }
  if (T.tab === "pages") {
    if (T.info?.needs_password || d.status === "locked") { el.innerHTML = `<div class="center"><div class="empty">${icon("alert")}<div><b>This PDF is password protected</b></div><div>Unlock it on the Security tab first.</div></div></div>`; return; }
    return Pages.mount(el, d);
  }
  if (T.tab === "split") return renderSplit(el, d);
  renderSecurity(el, d);
}
const card = html => `<div class="metawrap"><div style="max-width:720px">${html}</div></div>`;

function renderMerge(el) {
  const ids = T.checked.filter(docById), n = ids.length;
  el.innerHTML = card(`<div class="mcard"><h4>${icon("layers")}Merge PDFs</h4>
    ${n < 2 ? `<p class="muted">Tick two or more PDFs in the list on the left. They are joined in the order shown here.</p>` : ""}
    ${ids.map((id, i) => { const d = docById(id); return `<div class="ver" data-id="${id}"><b>${i + 1}</b><span>${esc(d.filename)}</span>
      <input data-range placeholder="pages (all)" style="width:110px" title="e.g. 1-3,7  or  odd  or  2-end">
      ${d.status === "locked" ? `<input data-pw type="password" placeholder="password" style="width:120px">` : ""}
      <button class="ib" data-up title="Move up">▲</button><button class="ib" data-down title="Move down">▼</button><button class="ib" data-rm title="Remove">${icon("x")}</button></div>`; }).join("")}
    <div style="display:flex;gap:8px;margin-top:12px;flex-wrap:wrap"><input id="mName" placeholder="Name of the merged PDF" value="merged" style="flex:1;min-width:200px">
      <button class="btn primary" data-do="save_as" ${n < 2 ? "disabled" : ""}>${icon("layers")}Merge into a new PDF</button>
      <button class="btn" data-do="download" ${n < 2 ? "disabled" : ""}>${icon("download")}Download</button></div></div>`);
}
$("#pane").addEventListener("click", async e => {
  if (T.tab !== "merge") return;
  const row = e.target.closest(".ver"), id = row?.dataset.id;
  if (id && (e.target.closest("[data-up],[data-down],[data-rm]"))) {
    const i = T.checked.indexOf(id);
    if (e.target.closest("[data-rm]")) T.checked.splice(i, 1);
    else { const j = i + (e.target.closest("[data-up]") ? -1 : 1); if (j >= 0 && j < T.checked.length) [T.checked[i], T.checked[j]] = [T.checked[j], T.checked[i]]; }
    renderList(); return renderTab();
  }
  const go = e.target.closest("[data-do]"); if (!go) return;
  const body = { doc_ids: T.checked.filter(docById), name: $("#mName").value.trim() || "merged", mode: go.dataset.do, passwords: {}, page_specs: {} };
  $$("#pane .ver").forEach(r => { const pw = $("[data-pw]", r)?.value, rg = $("[data-range]", r).value.trim(); if (pw) body.passwords[r.dataset.id] = pw; if (rg) body.page_specs[r.dataset.id] = rg; });
  try {
    if (go.dataset.do === "download") return downloadPost("/api/tools/merge", body, body.name + ".pdf");
    const r = await post("/api/tools/merge", body); toast(`Created ${r.filename}`, "ok"); T.checked = []; await loadWs(true); await loadDocs(); select(r.id, "pages");
  } catch (er) { toast(er.message, "err"); }
});

function renderSplit(el, d) {
  el.innerHTML = card(`<div class="mcard"><h4>${icon("list")}Split ${esc(d.filename)}</h4>
    <p class="muted">Cut into several PDFs. Either list page ranges (each comma-separated part becomes a file) or give a part size.</p>
    <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center"><input id="spRanges" placeholder="1-3, 4-6, 7-end" style="flex:1;min-width:220px">
      <span class="muted">or every</span><input id="spEvery" type="number" min="1" placeholder="N" style="width:70px"><span class="muted">pages</span>
      <button class="btn primary" id="spGo">${icon("list")}Split</button></div><div id="spOut" style="margin-top:12px"></div></div>`);
  $("#spGo").onclick = async () => {
    const ranges = $("#spRanges").value.trim(), every = +$("#spEvery").value || null;
    if (!ranges && !every) return toast("Give page ranges or a part size", "err");
    try { const r = await post("/api/tools/split", { doc_id: d.id, ranges: ranges || null, every }); toast(`Created ${r.created.length} PDFs`, "ok"); await loadWs(true); await loadDocs();
      $("#spOut").innerHTML = r.created.map(c => `<div class="ver"><span>${esc(c.filename)}</span><button class="btn sm" data-open="${c.id}">Open</button></div>`).join("");
      $$("#spOut [data-open]").forEach(b => b.onclick = () => select(b.dataset.open, "pages")); } catch (er) { toast(er.message, "err"); }
  };
}

function renderSecurity(el, d) {
  const i = T.info || {};
  if (i.needs_password || d.status === "locked") {
    el.innerHTML = card(`<div class="mcard"><h4>${icon("alert")}Unlock</h4><p class="muted">Enter the password this PDF asks for. The unlocked copy replaces this document (the locked original is kept as a version). Nothing is guessed or cracked.</p>
      <div style="display:flex;gap:8px"><input id="pw" type="password" placeholder="Password" style="flex:1"><button class="btn primary" id="unlock">${icon("check")}Unlock</button></div></div>`);
    const go = async () => { try { await post(`/api/docs/${d.id}/unlock`, { password: $("#pw").value }); toast("Unlocked", "ok"); await loadDocs(); select(d.id, "pages"); } catch (er) { toast(er.message, "err"); } };
    $("#unlock").onclick = go; $("#pw").onkeydown = e => e.key === "Enter" && go(); return;
  }
  el.innerHTML = card(`${i.restricted ? `<div class="mcard" style="margin-bottom:14px"><h4>${icon("alert")}Restrictions</h4><p class="muted">This PDF opens freely but blocks some actions (editing, copying …). You can save a copy without those restrictions.</p>
      <button class="btn primary" id="unres">Remove restrictions</button></div>` : ""}
    <div class="mcard"><h4>${icon("alert")}Protect with a password</h4><p class="muted">Makes an AES-256 encrypted copy that asks for this password to open.</p>
      <div style="display:flex;gap:8px;flex-wrap:wrap"><input id="pw" type="password" placeholder="New password" style="flex:1;min-width:200px">
      <button class="btn primary" id="protectSave">${icon("copy")}Save protected copy</button><button class="btn" id="protectDl">${icon("download")}Download</button></div></div>`);
  const body = (mode) => ({ ops: [{ op: "metadata", values: {} }], mode, protect: $("#pw").value, name: d.filename.replace(/\.pdf$/i, "") + " (protected).pdf" });
  const need = () => $("#pw").value ? true : (toast("Type a password first", "err"), false);
  $("#protectSave").onclick = async () => { if (!need()) return; try { const r = await post(`/api/docs/${d.id}/edit`, body("save_as")); toast(`Created ${r.filename}`, "ok"); await loadWs(true); await loadDocs(); select(r.id, "security"); } catch (er) { toast(er.message, "err"); } };
  $("#protectDl").onclick = () => need() && downloadPost(`/api/docs/${d.id}/edit`, body("download"), body("download").name);
  if ($("#unres")) $("#unres").onclick = async () => { try { await post(`/api/docs/${d.id}/unlock`, { password: "" }); toast("Restrictions removed", "ok"); await loadDocs(); select(d.id, "security"); } catch (er) { toast(er.message, "err"); } };
}

async function downloadPost(path, body, name) {
  try {
    const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
    const a = document.createElement("a"); a.href = URL.createObjectURL(await r.blob()); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 3000); toast("Downloaded", "ok");
  } catch (e) { toast(e.message, "err"); }
}

/* ---------------- opening files ---------------- */
async function openFiles(files) {
  const pdfs = [...files].filter(f => /\.pdf$/i.test(f.name));
  if (!pdfs.length) return toast("No PDF files found", "err");
  const fd = new FormData(); pdfs.forEach(f => fd.append("files", f));
  try {
    const r = await api("/api/tinker/upload", { method: "POST", body: fd });
    T.ws = r.ws; await loadWs(true); await loadDocs(); toast(`Opened ${r.created.length} PDF${r.created.length === 1 ? "" : "s"}`, "ok");
    if (r.created[0]) select(r.created[0].id);
  } catch (e) { toast(e.message, "err"); }
}
$("#openBtn").onclick = () => $("#fileIn").click();
$("#fileIn").onchange = e => { openFiles(e.target.files); e.target.value = ""; };
let dragN = 0;
addEventListener("dragenter", e => { if (e.dataTransfer?.types?.includes("Files")) { dragN++; $("#drop").classList.add("on"); } });
addEventListener("dragleave", () => { if (--dragN <= 0) { dragN = 0; $("#drop").classList.remove("on"); } });
addEventListener("dragover", e => e.preventDefault());
addEventListener("drop", e => { e.preventDefault(); dragN = 0; $("#drop").classList.remove("on"); if (e.dataTransfer.files.length) openFiles(e.dataTransfer.files); });

/* ---------------- theme & boot ---------------- */
function setTheme(t) { document.documentElement.dataset.theme = t; store.set("theme", t); $("#theme").innerHTML = icon(t === "dark" ? "sun" : "moon"); }
$("#theme").onclick = () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
Pages.configure({
  filename: id => docById(id)?.filename || "document.pdf",
  afterSave: async (mode, r, was) => { await loadWs(true); await loadDocs(); if (mode === "save_as") select(r.id, "pages"); else select(was, "pages"); },
});
(async function boot() {
  hydrate(); setTheme(store.get("theme", matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark"));
  const want = new URLSearchParams(location.search).get("doc");
  try {
    if (want) { const d = await api(`/api/docs/${want}`); T.ws = d.ws; }
    await loadWs(!!want); await loadDocs();
    if (want && docById(want)) await select(want); else { renderHead(); renderTab(); }
  } catch (e) { $("#sText").textContent = "Server unreachable"; toast(e.message, "err"); }
})();
