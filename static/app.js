"use strict";
/* ---------- state ---------- */
const S = { ws: null, wss: [], docs: [], queue: [], cur: null, res: null, tab: "doc", q: "", open: new Set(), zoom: 1, online: true,
  filters: new Set(["text", "heading", "table", "image"]), cache: {}, logAfter: 0, logs: [], logLevel: "", autoscroll: true, histKey: "", view: "finance", cancelling: new Set() };
const STATUS_ICON = { queued: "clock", parsing: "loader", done: "check", failed: "alert", cancelled: "stop", stored: "file", locked: "alert" };
const TYPE_NAME = { balance_sheet: "Balance sheet", income_statement: "Income statement", cash_flow: "Cash flow", equity_statement: "Equity statement", comprehensive_income: "Comprehensive income", table: "Table" };

/* ---------- per-page progress ---------- */
function prog(d) {   // which pages are finished / being worked on right now (workers report this live)
  const total = d.pages || 0, done = new Set(), act = new Set();
  if (d.progress) { for (const [a, b] of d.progress.done) for (let p = a; p <= b; p++) done.add(p); d.progress.active.forEach(p => act.add(p)); }
  else { for (let p = 1; p <= (d.done_pages || 0); p++) done.add(p); if (d.status === "parsing" && total && d.done_pages < total) act.add(d.done_pages + 1); }
  if (S.cancelling.has(d.id) || (d.status !== 'parsing')) act.clear();   // nothing is 'in progress' once a cancel is requested
  return { total, done, act };
}
function pageList(set) {
  const out = [];
  for (const p of [...set].sort((x, y) => x - y)) { const l = out.at(-1); if (l && p === l[1] + 1) l[1] = p; else out.push([p, p]); }
  return out.map(([a, b]) => a === b ? a : `${a}–${b}`).join(", ");
}
function activeText(d) {
  const { total, done, act } = prog(d);
  const lead = S.cancelling.has(d.id) ? "Cancelling…" : act.size ? `${act.size > 1 ? "Pages" : "Page"} ${pageList(act)} in progress` : "Starting…";
  return lead + ` · ${done.size}/${total || "…"} done`;
}
const progPct = d => { const { total, done } = prog(d); return total ? Math.round(done.size / total * 100) : 0; };
function segs(d) {
  const { total, done, act } = prog(d);
  if (!total) return `<div class="bar"><i style="width:4%"></i></div>`;
  if (total > 40) return `<div class="bar"><i style="width:${(done.size / total * 100).toFixed(1)}%"></i>${[...act].map(p => `<b style="left:${((p - 1) / total * 100).toFixed(1)}%"></b>`).join("")}</div>`;
  return `<div class="segs">${Array.from({ length: total }, (_, i) => `<span class="seg ${done.has(i + 1) ? "done" : act.has(i + 1) ? "cur" : ""}"></span>`).join("")}</div>`;
}
const pageGrid = d => { const { total, done, act } = prog(d); return Array.from({ length: total }, (_, i) => `<div class="cell ${done.has(i + 1) ? "done" : act.has(i + 1) ? "cur" : ""}">${i + 1}</div>`).join(""); };
async function cancelDoc(id) {
  if (S.cancelling.has(id)) return;
  S.cancelling.add(id);
  $$(`[data-pc="cancel"],[data-cancel="${id}"]`).forEach(b => { b.disabled = true; b.innerHTML = icon("loader") + "Cancelling…"; });
  renderTree();
  try { await post(`/api/docs/${id}/cancel`); toast("Cancelling…"); } catch (e) { S.cancelling.delete(id); toast(e.message, "err"); }
  refresh(true);
}
const cancelBtn = d => S.cancelling.has(d.id) ? `<button class="btn sm danger" disabled>${icon("loader")}Cancelling…</button>` : `<button class="btn sm danger" data-cancel="${d.id}">${icon("x")}Cancel</button>`;
addEventListener("click", e => { const c = e.target.closest("[data-cancel]"); if (c) { e.stopPropagation(); cancelDoc(c.dataset.cancel); } }, true);

/* ---------- workspaces ---------- */
async function loadWorkspaces() {
  S.wss = await api("/api/workspaces");
  if (!S.wss.find(w => w.id === S.ws)) S.ws = S.wss[0]?.id;
  $("#wsSel").innerHTML = S.wss.map(w => `<option value="${w.id}" ${w.id === S.ws ? "selected" : ""}>${esc(w.name)} (${w.docs})</option>`).join("");
}
$("#wsSel").onchange = e => { S.ws = +e.target.value; store.set("ws", S.ws); S.cur = null; S.res = null; S.logAfter = 0; S.logs = []; refresh(true); renderDoc(); };
$("#wsNew").onclick = async () => {
  const name = await modal({ title: "New workspace", text: "Group related PDFs together.", input: "", ok: "Create" }); if (!name) return;
  try { const w = await post("/api/workspaces", { name }); S.ws = w.id; store.set("ws", S.ws); await refresh(true); toast("Workspace created", "ok"); } catch (e) { toast(e.message, "err"); }
};
$("#wsRen").onclick = async () => {
  const cur = S.wss.find(w => w.id === S.ws); const name = await modal({ title: "Rename workspace", input: cur?.name, ok: "Rename" }); if (!name) return;
  try { await api("/api/workspaces/" + S.ws, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }) }); await refresh(true); } catch (e) { toast(e.message, "err"); }
};
$("#wsDel").onclick = async () => {
  const cur = S.wss.find(w => w.id === S.ws);
  if (!await modal({ title: "Delete workspace?", text: `"${cur?.name}" and all ${cur?.docs} documents in it will be permanently removed.`, ok: "Delete", danger: true })) return;
  try { await api("/api/workspaces/" + S.ws, { method: "DELETE" }); S.ws = null; S.cur = null; await refresh(true); renderDoc(); } catch (e) { toast(e.message, "err"); }
};
$("#wsExp").onclick = () => { location.href = `/api/workspaces/${S.ws}/export.zip`; };

/* ---------- upload ---------- */
async function upload(items) {
  const pdfs = items.filter(x => /\.pdf$/i.test(x.file.name)), skipped = items.length - pdfs.length;
  if (!pdfs.length) return toast(items.length ? "No PDF files found" : "Nothing to upload", "err");
  let queued = 0, bad = skipped;
  for (let i = 0; i < pdfs.length; i += 8) {
    const batch = pdfs.slice(i, i + 8), fd = new FormData();
    batch.forEach(x => { fd.append("files", x.file); fd.append("paths", x.path); });
    fd.append("ocr_lang", $("#ocrLang").value || "eng");
    toast(`Uploading ${Math.min(i + 8, pdfs.length)}/${pdfs.length}…`);
    try { const r = await api(`/api/workspaces/${S.ws}/upload`, { method: "POST", body: fd }); queued += r.queued.length; bad += r.skipped.length; }
    catch (e) { toast(e.message, "err"); return; }
  }
  toast(`${queued} queued${bad ? `, ${bad} skipped` : ""}`, "ok"); await refresh(true);
}
$("#addFiles").onclick = () => $("#fileIn").click(); $("#addFolder").onclick = () => $("#dirIn").click();
$("#fileIn").onchange = e => { upload([...e.target.files].map(f => ({ file: f, path: f.name }))); e.target.value = ""; };
$("#dirIn").onchange = e => { upload([...e.target.files].map(f => ({ file: f, path: f.webkitRelativePath || f.name }))); e.target.value = ""; };
async function fromDrop(dt) {
  const ents = [...dt.items].map(i => i.webkitGetAsEntry && i.webkitGetAsEntry()).filter(Boolean);
  if (!ents.length) return [...dt.files].map(f => ({ file: f, path: f.name }));
  const out = [];
  const walk = async (e, p) => {
    if (e.isFile) out.push({ file: await new Promise(r => e.file(r)), path: p + e.name });
    else { const rd = e.createReader(); let all = []; for (; ;) { const b = await new Promise(r => rd.readEntries(r)); if (!b.length) break; all = all.concat(b); } for (const c of all) await walk(c, p + e.name + "/"); }
  };
  for (const e of ents) await walk(e, ""); return out;
}
let dragN = 0;
const onScanPage = () => document.querySelector(".app")?.dataset.page === "scan";   // the Scan page handles its own drops
addEventListener("dragenter", e => { if (!onScanPage() && e.dataTransfer?.types?.includes("Files")) { dragN++; $("#drop").classList.add("on"); } });
addEventListener("dragleave", () => { if (--dragN <= 0) { dragN = 0; $("#drop").classList.remove("on"); } });
addEventListener("dragover", e => e.preventDefault());
addEventListener("drop", async e => { if (onScanPage()) { dragN = 0; $("#drop").classList.remove("on"); return; } e.preventDefault(); dragN = 0; $("#drop").classList.remove("on"); upload(await fromDrop(e.dataTransfer)); });

/* ---------- sidebar tree ---------- */
function buildTree(docs) {
  const root = { dirs: {}, docs: [] };
  for (const d of docs) { let n = root; for (const p of d.folder ? d.folder.split("/") : []) n = n.dirs[p] ??= { dirs: {}, docs: [] }; n.docs.push(d); }
  return root;
}
const countDocs = n => n.docs.length + Object.values(n.dirs).reduce((a, c) => a + countDocs(c), 0);
function docRow(d) {
  const keep = d.has_result && d.status !== "done" ? " · previous results kept" : "";
  const meta = d.status === "done" ? `${d.pages} pages · ${d.tables} tables` : d.status === "parsing" ? activeText(d)
    : d.status === "queued" ? "Queued" + keep : d.status === "failed" ? (d.error || "Failed") + keep : d.status === "cancelled" ? "Cancelled" + keep : d.status === "stored" ? "Not parsed" : "Password required";
  const acts = [d.status === "queued" || d.status === "parsing" ? (S.cancelling.has(d.id) ? `<button class="ib" disabled title="Cancelling…">${icon("loader")}</button>` : `<button class="ib" data-act="cancel" title="Cancel">${icon("x")}</button>`) : "",
  ["failed", "cancelled", "stored"].includes(d.status) ? `<button class="ib" data-act="retry" title="${d.status === "stored" ? "Parse" : "Retry"}">${icon("retry")}</button>` : "",
  `<button class="ib danger" data-act="del" title="Delete">${icon("trash")}</button>`].join("");
  return `<div class="doc ${d.status} ${S.cur === d.id ? "sel" : ""}" data-id="${d.id}"><span class="st">${icon(STATUS_ICON[d.status])}</span>
    <div class="dn"><div class="nm" title="${esc(fpath(d))}">${esc(d.filename)}</div><div class="sub">${esc(meta)}${d.status === "done" ? " " + cfChip(d.confidence) : ""}</div>${d.status === "parsing" ? segs(d) : ""}</div>
    <div class="act">${acts}</div></div>`;
}
function renderNode(n, path, force) {
  let h = "";
  for (const name of Object.keys(n.dirs).sort()) {
    const p = path ? path + "/" + name : name, open = force || S.open.has(p);
    h += `<div class="folder ${open ? "open" : ""}" data-folder="${esc(p)}"><span class="chev">${icon("chev")}</span>${icon("folder")}<span>${esc(name)}</span><span class="cnt">${countDocs(n.dirs[name])}</span></div>`;
    if (open) h += `<div class="kids">${renderNode(n.dirs[name], p, force)}</div>`;
  }
  return h + n.docs.sort((a, b) => a.filename.localeCompare(b.filename)).map(docRow).join("");
}
function renderTree() {
  const q = S.q.toLowerCase(), docs = q ? S.docs.filter(d => fpath(d).toLowerCase().includes(q)) : S.docs;
  $("#tree").innerHTML = docs.length ? renderNode(buildTree(docs), "", !!q)
    : `<div class="empty">${icon("upload")}<div>${S.docs.length ? "No matches" : "No documents yet"}</div><div>${S.docs.length ? "" : "Drop PDFs or a folder anywhere, or use Add PDFs."}</div></div>`;
}
$("#tree").onclick = async e => {
  const act = e.target.closest("[data-act]"), row = e.target.closest(".doc"), fol = e.target.closest(".folder");
  if (act && row) { e.stopPropagation(); const id = row.dataset.id, d = S.docs.find(x => x.id === id);
    try {
      if (act.dataset.act === "cancel") await cancelDoc(id);
      else if (act.dataset.act === "retry") await post(`/api/docs/${id}/retry`);
      else if (await modal({ title: "Delete document?", text: d.filename + " will be removed.", ok: "Delete", danger: true })) { await api(`/api/docs/${id}`, { method: "DELETE" }); if (S.cur === id) { S.cur = null; S.res = null; renderDoc(); } }
    } catch (er) { toast(er.message, "err"); } return refresh(true); }
  if (row) return openDoc(row.dataset.id);
  if (fol) { const p = fol.dataset.folder; S.open.has(p) ? S.open.delete(p) : S.open.add(p); store.set("open", [...S.open]); renderTree(); }
};
$("#search").oninput = e => { S.q = e.target.value; renderTree(); };
addEventListener("keydown", e => { if (e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) { e.preventDefault(); $("#search").focus(); } });

/* ---------- tabs ---------- */
function setTab(t) {
  S.tab = t; $$("#tabs button").forEach(b => b.classList.toggle("on", b.dataset.tab === t));
  $$(".pane").forEach(p => p.hidden = p.id !== "p-" + t);
  if (t === "queue") renderQueue(); if (t === "history") renderHistory(); if (t === "logs") renderLogs(false);
}
$("#tabs").onclick = e => { const b = e.target.closest("button"); if (b) setTab(b.dataset.tab); };
$("#qpill").onclick = () => setTab("queue");

/* ---------- document view ---------- */
async function openDoc(id) {
  S.cur = id; S.res = null; setTab("doc"); renderTree(); renderDoc();
  const d = S.docs.find(x => x.id === id);
  if (d?.status === "done" || d?.has_result) await loadResult(id);
}
async function loadResult(id) {
  try { S.cache[id] ??= await api(`/api/docs/${id}/result`); } catch (e) { toast(e.message, "err"); return; }
  if (S.cur === id) { S.res = S.cache[id]; renderDoc(); }
}
function renderDoc() {
  const el = $("#p-doc"), d = S.docs.find(x => x.id === S.cur);
  if (!d) { el.innerHTML = `<div class="center"><div class="empty">${icon("file")}<div><b>No document open</b></div><div>Pick a document from the sidebar, or drop PDFs to parse them.</div></div></div>`; return; }
  if (d.status !== "done" && !d.has_result) { el.innerHTML = progressCard(d); return; }   // nothing to show yet
  if (!S.res) { el.innerHTML = `<div class="center"><div class="empty">${icon("loader")}<div>Loading parsed result…</div></div></div>`; return; }
  renderWorkbench(el, d);
}
function progressCard(d) {
  const run = d.status === "parsing", pct = progPct(d), nd = prog(d).done.size;
  const el = (Date.now() / 1000 - (d.started || d.created)), eta = nd ? el / nd * (d.pages - nd) : null;
  const pos = d.status === "queued" ? S.queue.filter(q => q.status === "queued").findIndex(q => q.id === d.id) + 1 : 0;
  return `<div class="center"><div class="pcard" id="pcard" data-id="${d.id}">
    <h3>${esc(fpath(d))}</h3>
    ${run ? `<div class="big" id="pcPct">${pct}%</div><div class="muted" id="pcTxt">${esc(activeText(d))} · ${dur(el)}${eta !== null ? ` · ~${dur(eta)} left` : ""}</div>
      <div class="grid" id="pcGrid">${d.pages ? pageGrid(d) : ""}</div>
      <div class="row">${S.cancelling.has(d.id) ? `<button class="btn danger" disabled>${icon("loader")}Cancelling…</button>` : `<button class="btn danger" data-pc="cancel">${icon("x")}Cancel</button>`}</div>`
      : d.status === "queued" ? `<p class="muted">Waiting in the queue${pos ? ` — position ${pos}` : ""}.</p><div class="row"><button class="btn danger" data-pc="cancel">${icon("x")}Cancel</button></div>`
        : d.status === "stored" ? `<p class="muted">This PDF was added in the Tinkerer and hasn't been parsed.</p><div class="row"><a class="btn" href="/tinkerer?doc=${d.id}" target="_blank">${icon("pencil")}Open in Tinkerer</a><button class="btn primary" data-pc="retry">${icon("retry")}Parse it</button></div>`
        : d.status === "locked" ? `<p class="muted">This PDF is password protected. Unlock it in the Tinkerer, then parse it.</p><div class="row"><a class="btn primary" href="/tinkerer?doc=${d.id}" target="_blank">${icon("pencil")}Unlock in Tinkerer</a></div>`
        : `<p class="muted">${d.status === "failed" ? "Parsing failed: " + esc(d.error || "unknown error") : "Parsing was cancelled."}</p><div class="row"><button class="btn primary" data-pc="retry">${icon("retry")}Retry</button></div>`}
  </div></div>`;
}
$("#p-doc").onclick = async e => {
  const b = e.target.closest("[data-pc]"); if (!b || !S.cur) return;
  if (b.dataset.pc === "cancel") return cancelDoc(S.cur);
  try { await post(`/api/docs/${S.cur}/${b.dataset.pc}`); } catch (er) { toast(er.message, "err"); } refresh(true);
};
function updateProgress(d) {   // in-place update so the grid doesn't flicker while polling
  const pc = $("#pcard"); if (!pc || pc.dataset.id !== d.id) return false;
  if (d.status !== "parsing") return false;
  const nd = prog(d).done.size, el = Date.now() / 1000 - (d.started || d.created), eta = nd ? el / nd * (d.pages - nd) : null;
  $("#pcPct").textContent = progPct(d) + "%";
  $("#pcTxt").textContent = `${activeText(d)} · ${dur(el)}${eta !== null ? ` · ~${dur(eta)} left` : ""}`;
  $("#pcGrid").innerHTML = d.pages ? pageGrid(d) : ""; return true;
}

function banner(d) {   // shown above the old results while a re-parse runs, or after it was cancelled / failed
  if (d.status === "done") return "";
  const busy = d.status === "parsing" || d.status === "queued";
  const inner = busy
    ? `${icon("loader")}<div class="bn-main"><b>${d.status === "queued" ? "Waiting to re-parse…" : "Re-parsing…"}</b> Showing the previous results until the new ones are ready.
        <span class="muted" id="bnTxt">${d.status === "parsing" ? esc(activeText(d)) + ` · ${progPct(d)}%` : ""}</span><div id="bnBar">${d.status === "parsing" ? segs(d) : ""}</div></div>${cancelBtn(d)}`
    : d.status === "cancelled" ? `${icon("stop")}<div class="bn-main"><b>Re-parse cancelled.</b> Showing the previous results.</div><button class="btn sm" data-reparse="1">${icon("retry")}Parse again</button>`
      : `${icon("alert")}<div class="bn-main"><b>Re-parse failed:</b> ${esc(d.error || "unknown error")}. Showing the previous results.</div><button class="btn sm" data-reparse="1">${icon("retry")}Parse again</button>`;
  return `<div class="banner ${d.status}" id="banner" data-id="${d.id}">${inner}</div>`;
}
function updateBanner(d) {   // in place, so the old results don't flicker or lose their scroll position
  const bn = $("#banner"); if (!bn || bn.dataset.id !== d.id || d.status !== "parsing") return false;
  $("#bnTxt").textContent = activeText(d) + ` · ${progPct(d)}%`; $("#bnBar").innerHTML = segs(d); return true;
}

/* PDF meta */
const CUR_NAME = { USD: "US dollar", EUR: "Euro", GBP: "Pound sterling", INR: "Indian rupee", JPY: "Japanese yen", CNY: "Chinese yuan", CHF: "Swiss franc", CAD: "Canadian dollar",
  AUD: "Australian dollar", SGD: "Singapore dollar", HKD: "Hong Kong dollar", KRW: "South Korean won", BRL: "Brazilian real", SEK: "Swedish krona" };
const fmtInt = n => Number(n).toLocaleString("en-US");
const bytes = n => n == null ? "—" : n > 1e6 ? (n / 1e6).toFixed(1) + " MB" : Math.round(n / 1e3) + " KB";
function glance(m) {
  if (!m) return "";
  const bits = [m.entity?.name, m.periods?.fiscal_year ? "FY" + m.periods.fiscal_year : null, m.currencies?.reporting, m.scale?.detected?.length ? "in " + m.scale.primary : null, m.language?.name]
    .filter(Boolean);
  return bits.map(b => `<span class="chip">${esc(b)}</span>`).join("");
}
function renderMeta(m, R) {
  if (!m) return `<div class="empty"><div>No metadata for this document. Re-queue it to extract.</div></div>`;
  const conf = c => c ? `<span class="conf" title="Heuristic confidence">${Math.round(c * 100)}%</span>` : "";
  const kv = (k, v) => v == null || v === "" || v === false ? "" : `<div class="kv"><span>${esc(k)}</span><span>${esc(v)}</span></div>`;
  const chips = a => a?.length ? `<div class="chips">${a.map(x => `<span class="chip">${esc(x)}</span>`).join("")}</div>` : "";
  const none = t => `<div class="empty-s">${t}</div>`;
  const e = m.entity, id = m.identifiers || {}, p = m.periods, c = m.currencies, sc = m.scale, ct = m.contacts, co = m.country, lg = m.language, d = m.document;
  const idChips = Object.entries(id).map(([k, v]) => `${k.replace(/_/g, " ").toUpperCase()}: ${v}`);
  const tableUnits = {};
  for (const pg of R.pages) for (const b of pg.blocks) if (b.type === "table" && b.meta) { const k = (b.meta.units ? b.meta.units : "units") + (b.meta.currency ? " · " + b.meta.currency : ""); tableUnits[k] = (tableUnits[k] || 0) + 1; }
  return `<div class="mgrid">
  <div class="mcard"><h4>${icon("layers")}Entity</h4>${e?.name ? `<div class="big">${esc(e.name)}${conf(e.confidence)}</div><div class="sub">${esc(e.basis || "")}</div>` : none("No company name found")}
    ${chips(idChips)}${e?.candidates?.length > 1 ? `<div class="sub" style="margin-top:10px">Other candidates: ${e.candidates.slice(1, 4).map(x => esc(x.name)).join(" · ")}</div>` : ""}</div>
  <div class="mcard"><h4>${icon("clock")}Reporting period</h4>
    ${p.fiscal_year ? `<div class="big">FY${p.fiscal_year}${p.period_end ? ` <span class="muted" style="font-size:14px;font-weight:500">ended ${esc(p.period_end)}</span>` : ""}</div>` : none("No fiscal year found")}
    <div class="sub">${[p.type && p.type + " report", p.fiscal_year_end_month && "FY ends " + p.fiscal_year_end_month].filter(Boolean).map(esc).join(" · ")}</div>
    ${chips((p.years || []).map(String))}${p.span ? `<div class="sub" style="margin-top:8px">Covers ${esc(p.span)}</div>` : ""}</div>
  <div class="mcard"><h4>${icon("table")}Currency</h4>
    ${c.reporting ? `<div class="big">${esc(c.reporting)} <span class="muted" style="font-size:14px;font-weight:500">${esc(CUR_NAME[c.reporting] || "")}</span></div><div class="sub">Reporting currency · ${esc(c.reporting_basis || "")}</div>` : none("No currency found")}
    ${c.detected.map(x => `<div class="shr"><b>${esc(x.code)}</b><div class="bar"><i style="width:${Math.max(3, x.share * 100)}%"></i></div><span class="muted">${x.count}×</span></div>`).join("")}</div>
  <div class="mcard"><h4>${icon("list")}Base factor (scale)</h4>
    <div class="big">${sc.detected.length ? "In " + esc(sc.primary) : "Whole units"} <span class="muted" style="font-size:14px;font-weight:500">×${fmtInt(sc.multiplier)}</span></div>
    <div class="sub">${esc(sc.basis)}${sc.per_share_in_units ? " · per-share data in whole units" : ""}</div>
    ${sc.detected.map(x => `<div class="kv"><span>${esc(x.unit)} (×${fmtInt(x.multiplier)})</span><span>${x.count}×</span></div>`).join("")}
    ${Object.keys(tableUnits).length ? `<div class="sub" style="margin-top:8px">Per table: ${Object.entries(tableUnits).map(([k, v]) => `${esc(k)} (${v})`).join(", ")}</div>` : ""}</div>
  <div class="mcard"><h4>${icon("folder")}Country</h4>
    ${co.name ? `<div class="big">${esc(co.name)}${co.iso2 ? ` <span class="muted" style="font-size:14px;font-weight:500">${esc(co.iso2)}</span>` : ""}${conf(co.confidence)}</div>` : none("Country not determined")}
    ${co.jurisdiction_of_incorporation ? `<div class="sub">Incorporated in ${esc(co.jurisdiction_of_incorporation)}</div>` : ""}
    ${(co.evidence || []).map(x => `<div class="sub">• ${esc(x)}</div>`).join("")}</div>
  <div class="mcard"><h4>${icon("text")}Language</h4>
    ${lg.name ? `<div class="big">${esc(lg.name)}${conf(lg.confidence)}</div>` : none("No text to detect from")}
    ${(lg.distribution || []).map(x => `<div class="shr"><b>${esc(x.code)}</b><div class="bar"><i style="width:${Math.max(3, x.share * 100)}%"></i></div><span class="muted">${Math.round(x.share * 100)}%</span></div>`).join("")}
    ${chips([lg.multilingual && "multilingual", lg.rtl && "right-to-left", R.ocr_lang && d.scanned_pages ? "OCR: " + R.ocr_lang : null].filter(Boolean))}</div>
  <div class="mcard wide"><h4>${icon("file")}Contacts</h4><div class="mgrid" style="grid-template-columns:repeat(auto-fit,minmax(260px,1fr))">
    <div><div class="sub">Addresses</div>${ct.addresses.length ? ct.addresses.map(a => `<div class="addr">${esc(a.text)}<small>${esc(a.kind)}</small></div>`).join("") : none("none found")}</div>
    <div><div class="sub">Phone / fax</div>${ct.phones.length ? ct.phones.map(x => `<div class="addr">${esc(x.number)}<small>${esc(x.kind)}${x.country_hint ? " · " + esc(x.country_hint) : ""}</small></div>`).join("") : none("none found")}</div>
    <div><div class="sub">Email & web</div>${[...ct.emails, ...ct.websites].length ? [...ct.emails, ...ct.websites].map(x => `<div class="addr">${esc(x)}</div>`).join("") : none("none found")}</div></div></div>
  <div class="mcard wide"><h4>${icon("file")}Document</h4><div class="mgrid" style="grid-template-columns:repeat(auto-fit,minmax(260px,1fr))"><div>
    ${kv("Type", d.type)}${kv("Pages", d.pages)}${kv("File size", bytes(d.file_size))}${kv("Page size", d.page_size_pt && d.page_size_pt.join(" × ") + " pt")}${kv("Text / scanned pages", `${d.text_pages} / ${d.scanned_pages}`)}</div><div>
    ${kv("Title", d.title)}${kv("Author", d.author)}${kv("Created", d.created)}${kv("Modified", d.modified)}${kv("Creator", d.creator)}${kv("Producer", d.producer)}${kv("Encrypted", d.encrypted ? "yes" : "")}</div></div>
    <div class="acts"><button class="btn sm" data-mx="copy">${icon("copy")}Copy meta JSON</button><button class="btn sm" data-mx="dl">${icon("download")}Download meta JSON</button></div></div>
  </div>`;
}

/* workbench */
const blkKind = b => b.type === "text" ? b.label : b.type;
const isNum = s => /^[\s(（\-–−△▲$€£₹]*[\d.,]+[)%]?\s*[A-Za-z]{0,3}$|^[—–-]$/.test(s);
const csvCell = c => /[",\n]/.test(c) ? '"' + c.replace(/"/g, '""') + '"' : c;
const BLK = {};
function go(page) {
  const app = document.querySelector(".app"); app.dataset.page = page; store.set("page", page);
  $$("#topnav [data-page]").forEach(b => b.classList.toggle("on", b.dataset.page === page));
  $("#v-home").hidden = page !== "home"; $("#v-entities").hidden = page !== "entities"; $("#v-pipeline").hidden = page !== "pipeline"; $("#v-apidata").hidden = page !== "apidata"; $("#v-scan").hidden = page !== "scan";
  if (page === "home") Home.mount($("#v-home"));
  if (page === "entities") Entities.mount($("#v-entities")); if (page === "pipeline") Pipeline.mount($("#v-pipeline")); if (page === "apidata") ApiData.mount($("#v-apidata")); if (page === "scan") Scan.mount($("#v-scan"));
}
$("#topnav").onclick = e => { const b = e.target.closest("[data-page]"); if (b) go(b.dataset.page); };
async function openDocAnywhere(id) {   // from Entities / Pipeline: switch to the document's workspace and open it in the Library
  try { const d = await api(`/api/docs/${id}`); S.ws = d.ws; store.set("ws", d.ws); await refresh(true); go("library"); await openDoc(id); } catch (e) { toast(e.message, "err"); }
}
async function openRow(docId, tableId, rowId) {   // from Home / the palette: open a document in the Finance view, at a table and line
  S.view = "finance"; await openDocAnywhere(docId); if (S.view !== "finance") { S.view = "finance"; renderDoc(); }
  if (!tableId) return;
  for (let i = 0; i < 40; i++) { await new Promise(r => setTimeout(r, 150)); if ($("#fbody")) { Finance.focus(tableId, rowId); return; } }
}
$("#palBtn").onclick = () => Palette.open();
const EXPORTS = [["fxlsx", "Excel — finance tables", "hierarchy, periods, checks, facts"], ["xlsx", "Excel — parsed tables", "as printed, one sheet per table"], ["fjson", "finance.json", "one record per row, no coordinates"],
  ["ffacts", "facts.json", "tidy long format"], ["json", "Parsed JSON (full)", "regions, blocks, meta"], ["md", "Markdown", ""], ["csv", "Tables CSV", ""]];
function renderWorkbench(el, d) {
  const R = S.res, st = R.stats;
  el.innerHTML = `<div class="docwrap">
    <div class="dhead2"><div class="dh-top"><h2 title="${esc(fpath(d))}">${esc(fpath(d))}</h2><span class="chips"><span class="chip" title="${st.images} images · ${st.texts} text blocks">${icon("file")}${st.pages} pages</span><span class="chip">${icon("table")}${st.tables} tables</span>${glance(R.meta)}</span></div>
      <div class="dh-bar"><div class="seg2"><button data-v="finance" class="${S.view === "finance" ? "on" : ""}">Statements</button><button data-v="parsed" class="${S.view === "parsed" ? "on" : ""}">Page view</button><button data-v="review" class="${S.view === "review" ? "on" : ""}" title="Every region with its parse confidence: sort, search and jump to what needs fixing">Review${st.confidence != null ? ` ${cfChip(st.confidence)}` : ""}</button><button data-v="meta" class="${S.view === "meta" ? "on" : ""}">PDF info</button></div>
        <span class="grow"></span><a class="btn sm" href="/tinkerer?doc=${d.id}" target="_blank" title="Reorder, merge, split or unlock the pages of this PDF (opens the PDF Tinkerer)">${icon("pencil")}Edit PDF ↗</a>
        <button class="btn sm" data-reparse="1" title="Run the parser again on this PDF (e.g. after changing the OCR language)">${icon("retry")}Re-parse PDF</button>
        <div class="menu"><button class="btn sm primary" data-menu="export" title="Download this document as Excel, JSON and more">${icon("download")}Download ▾</button><div class="menu-list" hidden>${EXPORTS.map(([k, n, s]) => `<button data-x="${k}"><b>${n}</b><span>${s}</span></button>`).join("")}</div></div></div></div>
    ${banner(d)}${S.view === "finance" ? `<div class="finw" id="finw"></div>` : S.view === "review" ? `<div class="revw" id="revw"></div>` : S.view === "meta" ? `<div class="metawrap">${renderMeta(R.meta, R)}</div>` : `<div class="tools"><div class="filters" id="filters">${[["text", "Text"], ["heading", "Headings"], ["table", "Tables"], ["image", "Images"], ["header_footer", "Headers/footers"]]
      .map(([k, n]) => `<button class="btn ${S.filters.has(k) ? "on" : ""}" data-f="${k}"><span class="cdot" style="background:var(--${k})"></span>${n}</button>`).join("")}</div>
      <span class="grow"></span><button class="ib" data-z="-" title="Zoom out">${icon("x").replace('d="M6 6l12 12M18 6L6 18"', 'd="M5 12h14"')}</button><span class="muted" id="zv">${Math.round(S.zoom * 100)}%</span>
      <button class="ib" data-z="+" title="Zoom in">${icon("plus")}</button></div>
    <div class="split"><div class="col" id="left" style="--z:${S.zoom}"></div><div class="col" id="right"></div></div>`}</div>`;
  if (S.view === "finance") { Finance.mount($("#finw"), d); return; }
  if (S.view === "review") { Review.mount($("#revw"), d); return; }
  if (S.view === "meta") return;
  const L = $("#left", el), Rt = $("#right", el); Object.keys(BLK).forEach(k => delete BLK[k]);
  const frag = document.createDocumentFragment(), rfrag = document.createDocumentFragment();
  for (const p of R.pages) {
    const pg = document.createElement("div"); pg.className = "page"; pg.id = "pg" + p.page;
    pg.innerHTML = `<img loading="lazy" src="/api/docs/${d.id}/page/${p.page}.png" alt="Page ${p.page}">`; frag.appendChild(pg);
    const h = document.createElement("div"); h.className = "pg"; h.innerHTML = `Page ${p.page} ${cfChip(p.conf, p.ocr ? ["scanned page (OCR)"] : [])}${p.notes.length ? " · " + esc(p.notes.join("; ")) : ""}`; rfrag.appendChild(h);
    for (const b of p.blocks) {
      const k = blkKind(b), [x0, y0, x1, y1] = b.bbox, key = p.page + "-" + b.id; BLK[key] = { b, p };
      const bx = document.createElement("div"); bx.className = "box " + k; bx.dataset.k = k; bx.dataset.id = key;
      bx.style.cssText = `left:${x0 / p.width * 100}%;top:${y0 / p.height * 100}%;width:${(x1 - x0) / p.width * 100}%;height:${(y1 - y0) / p.height * 100}%`; pg.appendChild(bx);
      const c = document.createElement("div"); c.className = "blk " + k; c.dataset.k = k; c.id = "b" + key; c.dataset.id = key;
      let body; const m = b.meta;
      if (b.type === "table") {
        const tot = new Set((m?.data || []).map((r, i) => r.total ? i : -1));
        body = `<div class="tw"><table><thead><tr>${b.header.map(h => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${b.rows.slice(1).map((r, ri) =>
          `<tr class="${tot.has(ri) ? "tot" : ""}">${r.map((x, i) => `<td class="${i && isNum(x) ? "n" : "l"}">${esc(x)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
      } else if (b.type === "image") body = `<p class="muted">Image ${Math.round(x1 - x0)}×${Math.round(y1 - y0)} pt</p>`;
      else body = `<p>${esc(b.text)}</p>`;
      const chips = b.type === "table" ? ` <span class="chip">${b.rows.length} × ${b.header.length}</span>` + (m ? ` <span class="chip">${esc(TYPE_NAME[m.statement_type] || "Table")}</span>` +
        (m.units ? ` <span class="chip">${esc((m.currency || "") + " " + m.units).trim()}</span>` : "") : "") : "";
      c.innerHTML = `<div class="meta"><span class="tag ${k}">${k.replace("_", "/")}</span>#${b.id}${chips} ${cfChip(b.conf, b.conf_why)}</div>${body}`; rfrag.appendChild(c);
    }
  }
  L.appendChild(frag); Rt.appendChild(rfrag); applyFilter();
}
function applyFilter() { $$("#p-doc .box,#p-doc .blk").forEach(e => e.style.display = S.filters.has(e.dataset.k) ? "" : "none"); }
function focusBlk(id) {
  $$("#p-doc .sel").forEach(e => e.classList.remove("sel")); $$("#p-doc .acts,#p-doc .crop").forEach(e => e.remove());
  const b = document.getElementById("b" + id), x = $(`#p-doc .box[data-id="${id}"]`); if (!b || !x) return;
  b.classList.add("sel"); x.classList.add("sel"); b.scrollIntoView({ block: "nearest", behavior: "smooth" }); x.scrollIntoView({ block: "nearest", behavior: "smooth" });
  const { b: blk, p } = BLK[id], a = document.createElement("div"); a.className = "acts";
  const add = (t, ic, f) => { const k = document.createElement("button"); k.className = "btn sm"; k.innerHTML = icon(ic) + t; k.onclick = ev => { ev.stopPropagation(); f(); }; a.appendChild(k); };
  const tsv = r => r.map(x => x.join("\t")).join("\n"), csv = r => r.map(x => x.map(csvCell).join(",")).join("\n"), nm = S.res.filename.replace(/\.pdf$/i, "");
  if (blk.type === "table") {
    add("Copy for Excel", "copy", () => copy(tsv(blk.rows))); add("Copy CSV", "copy", () => copy(csv(blk.rows)));
    add("Download CSV", "download", () => dl(`${nm}-p${p.page}-table${blk.id}.csv`, csv(blk.rows), "text/csv"));
    if (blk.meta) add("Numeric CSV", "download", () => dl(`${nm}-p${p.page}-table${blk.id}-numeric.csv`, numericCsv(blk), "text/csv"));
  } else if (blk.type === "text") add("Copy text", "copy", () => copy(blk.text));
  add("Show crop", "crop", () => {
    if (b.querySelector(".crop")) return; const [x0, y0, x1, y1] = blk.bbox, im = new Image(), c = document.createElement("canvas");
    im.onload = () => { const k = im.naturalWidth / p.width; c.width = (x1 - x0) * k; c.height = (y1 - y0) * k; c.getContext("2d").drawImage(im, x0 * k, y0 * k, c.width, c.height, 0, 0, c.width, c.height); c.className = "crop"; b.appendChild(c); };
    im.src = `/api/docs/${S.cur}/page/${p.page}.png?zoom=2.5`;
  });
  b.appendChild(a);
}
function numericCsv(b) {
  const m = b.meta, head = ["Line item", ...m.columns.map(c => c.label)];
  return [head, ...m.data.map(r => [r.label, ...r.values.map(v => v === null ? "" : v)])].map(r => r.map(x => csvCell(String(x))).join(",")).join("\n");
}
async function copy(t) { try { await navigator.clipboard.writeText(t); toast("Copied", "ok"); } catch { toast("Clipboard blocked by the browser", "err"); } }
function dl(name, text, type) { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000); }
$("#p-doc").addEventListener("click", async e => {
  const f = e.target.closest("[data-f]"), z = e.target.closest("[data-z]"), x = e.target.closest("[data-x]"), t = e.target.closest(".box,.blk");
  if (f) { const k = f.dataset.f; S.filters.has(k) ? S.filters.delete(k) : S.filters.add(k); f.classList.toggle("on"); return applyFilter(); }
  if (z) { S.zoom = Math.min(2, Math.max(.5, S.zoom + (z.dataset.z === "+" ? .15 : -.15))); $("#left").style.setProperty("--z", S.zoom); $("#zv").textContent = Math.round(S.zoom * 100) + "%"; return; }
  if (x) return exportDoc(x.dataset.x);
  if (e.target.closest("[data-reparse]")) {
    try { await post(`/api/docs/${S.cur}/retry`); toast("Parsing again — the previous results stay available meanwhile"); await refresh(true); renderDoc(); } catch (er) { toast(er.message, "err"); }
    return;
  }
  const mn = e.target.closest("[data-menu]");
  if (mn) { const l = mn.nextElementSibling; const open = l.hidden; $$(".menu-list").forEach(x => x.hidden = true); l.hidden = !open; return; }
  $$(".menu-list").forEach(x => x.hidden = true);
  const v = e.target.closest("[data-v]"), mx = e.target.closest("[data-mx]");
  if (v) { S.view = v.dataset.v; return renderDoc(); }
  if (mx) return mx.dataset.mx === "copy" ? copy(JSON.stringify(S.res.meta, null, 2)) : dl(S.res.filename.replace(/\.pdf$/i, "") + "-meta.json", JSON.stringify(S.res.meta, null, 2), "application/json");
  if (t && t.dataset.id) focusBlk(t.dataset.id);
});
async function exportDoc(kind) {
  if (kind === "xlsx") { location.href = `/api/docs/${S.cur}/export.xlsx`; return; }
  if (kind === "fxlsx") { location.href = `/api/docs/${S.cur}/finance.xlsx`; return; }
  if (kind === "fjson" || kind === "ffacts") { const f = S.res.filename.replace(/\.pdf$/i, ""); try { dl(f + (kind === "fjson" ? "-finance.json" : "-facts.json"), JSON.stringify(await api(`/api/docs/${S.cur}/finance.json${kind === "ffacts" ? "?format=facts" : ""}`), null, 2), "application/json"); } catch (e) { toast(e.message, "err"); } return; }
  const R = S.res, nm = R.filename.replace(/\.pdf$/i, "");
  if (kind === "json") return dl(nm + ".json", JSON.stringify(R, null, 2), "application/json");
  if (kind === "csv") { let o = ""; for (const p of R.pages) for (const b of p.blocks) if (b.type === "table") o += `# page ${p.page} table ${b.id}\n` + b.rows.map(r => r.map(csvCell).join(",")).join("\n") + "\n\n"; return dl(nm + "-tables.csv", o || "no tables found", "text/csv"); }
  let o = "";
  for (const p of R.pages) { o += `\n<!-- page ${p.page} -->\n`; for (const b of p.blocks) {
    if (b.type === "text") { if (b.label !== "header_footer") o += (b.label === "heading" ? "## " : "") + b.text.replace(/\n/g, " ") + "\n\n"; }
    else if (b.type === "table") { const row = r => "| " + r.map(c => c.replace(/\|/g, "\\|")).join(" | ") + " |\n"; o += row(b.header) + "|" + b.header.map(() => " --- |").join("") + "\n" + b.rows.slice(1).map(row).join("") + "\n"; }
    else o += "![image]\n\n"; } }
  dl(nm + ".md", o, "text/markdown");
}

/* ---------- queue / history / logs ---------- */
function renderQueue() {
  const q = S.queue, run = q.filter(x => x.status === "parsing").length, wait = q.filter(x => x.status === "queued").length, bad = q.filter(x => x.status === "failed").length;
  $("#p-queue").innerHTML = `<div class="bar-tools"><b>${run} parsing</b><span class="muted">${wait} queued · ${bad} failed</span><span class="grow"></span>
    <button class="btn sm" id="qRetry" ${bad ? "" : "disabled"}>${icon("retry")}Retry failed</button></div>
    <div class="pad">${q.length ? `<table class="qt"><thead><tr><th>File</th><th>Workspace</th><th>Status</th><th style="width:34%">Page progress</th><th></th></tr></thead><tbody>${q.map(d => {
    const el = d.started ? Date.now() / 1000 - d.started : 0;
    return `<tr data-id="${d.id}"><td><a href="#" data-open="${d.id}" style="color:inherit">${esc(fpath(d))}</a></td><td class="muted">${esc(d.ws_name)}</td>
      <td><span class="badge ${d.status}">${d.status}</span></td>
      <td>${d.status === "parsing" ? `${segs(d)}<div class="muted">${esc(activeText(d))} · ${dur(el)}</div>` : d.status === "failed" ? `<span class="muted">${esc(d.error || "")}</span>` : ""}</td>
      <td style="text-align:right">${d.status === "failed" || d.status === "cancelled" ? `<button class="ib" data-q="retry" title="Retry">${icon("retry")}</button>` : `${S.cancelling.has(d.id) ? `<button class="ib" disabled title="Cancelling…">${icon("loader")}</button>` : `<button class="ib" data-q="cancel" title="Cancel">${icon("x")}</button>`}`}</td></tr>`;
  }).join("")}</tbody></table>` : `<div class="empty">${icon("check")}<div><b>Queue is empty</b></div><div>Everything has been parsed.</div></div>`}</div>`;
}
$("#p-queue").onclick = async e => {
  const o = e.target.closest("[data-open]"), b = e.target.closest("[data-q]");
  if (o) { e.preventDefault(); S.ws = S.queue.find(x => x.id === o.dataset.open)?.ws ?? S.ws; return openDoc(o.dataset.open); }
  if (b) { if (b.dataset.q === "cancel") return cancelDoc(b.closest("tr").dataset.id); try { await post(`/api/docs/${b.closest("tr").dataset.id}/${b.dataset.q}`); } catch (er) { toast(er.message, "err"); } return refresh(true); }
  if (e.target.closest("#qRetry")) { for (const d of S.queue.filter(x => x.status === "failed")) try { await post(`/api/docs/${d.id}/retry`); } catch { } toast("Re-queued failed documents", "ok"); refresh(true); }
};
async function renderHistory() {
  let rows = []; try { rows = await api(`/api/logs?kind=event&ws=${S.ws}&limit=300`); } catch { }
  const ids = new Set(S.docs.map(d => d.id)), key = rows.length + ":" + (rows.at(-1)?.id || 0); if (key === S.histKey && $("#p-history").innerHTML) return; S.histKey = key;
  const ic = r => r.level === "error" ? "alert" : r.level === "warn" ? "stop" : /Parsed/.test(r.msg) ? "check" : /Queued/.test(r.msg) ? "clock" : "file";
  $("#p-history").innerHTML = rows.length ? [...rows].reverse().map(r => `<div class="hist ${r.level} ${r.doc && ids.has(r.doc) ? "link" : ""}" data-doc="${r.doc || ""}"><span class="ic">${icon(ic(r))}</span><div>${esc(r.msg)}</div><time title="${new Date(r.ts * 1000).toLocaleString()}">${ago(r.ts)}</time></div>`).join("")
    : `<div class="empty">${icon("history")}<div><b>No activity yet</b></div></div>`;
}
$("#p-history").onclick = e => { const h = e.target.closest(".hist.link"); if (h) openDoc(h.dataset.doc); };
/* Logs: server-side filters (level, stage, document, text, days), live tail, size statistics and clean-up. */
const LOGF = { level: "", stage: "", scope: "all", q: "", days: 7, ...store.get("logF", {}) };
const STAGES = ["processing", "ocr", "text", "image", "table", "parsed"];
const fmtBytes = n => n < 1024 ? n + " B" : n < 1048576 ? (n / 1024).toFixed(1) + " KB" : (n / 1048576).toFixed(1) + " MB";
const clockD = t => { const d = new Date(t * 1000), today = new Date().toDateString() === d.toDateString(); return (today ? "" : d.toLocaleDateString([], { month: "short", day: "numeric" }) + " ") + clock(t); };
const logQuery = () => `ws=${S.ws}&days=${LOGF.days}${LOGF.level ? "&level=" + LOGF.level : ""}${LOGF.stage ? "&stage=" + LOGF.stage : ""}${LOGF.scope === "doc" && S.cur ? "&doc=" + S.cur : ""}${LOGF.q ? "&q=" + encodeURIComponent(LOGF.q) : ""}`;
const logRow = r => `<div class="${r.level}"><time>${clockD(r.ts)}</time>${r.stage ? `<span class="stg s-${r.stage}">${r.stage}</span>` : ""}${esc(r.msg)}</div>`;
let logKey = "", logTick = 0;
async function logStats() {
  let st; try { st = await api(`/api/logs/stats?${logQuery()}`); } catch { return; }
  const el = $("#logstat"); if (!el) return;
  const lv = Object.entries(st.by_level).map(([k, n]) => `<span class="chip lv-${k}">${k} ${n}</span>`).join("");
  el.innerHTML = `<b>${st.n.toLocaleString()}</b> entries shown · ${fmtBytes(st.bytes)} ${lv}<span class="grow"></span><span title="All log entries stored in the database">${st.all_count.toLocaleString()} stored · ${fmtBytes(st.all_bytes)}</span>`;
}
async function clearLogs(body, what) {
  if (!(await modal({ title: "Clear logs?", text: what + " This cannot be undone.", ok: "Clear", danger: true }))) return;
  try { const r = await post("/api/logs/clear", body); toast(`Cleared ${r.deleted.toLocaleString()} entries · ${r.remaining.toLocaleString()} left (${fmtBytes(r.remaining_bytes)})`, "ok"); }
  catch (e) { toast(e.message, "err"); }
  logKey = ""; renderLogs(true);
}
async function renderLogs(force) {
  const el = $("#p-logs"), key = JSON.stringify([S.ws, LOGF, LOGF.scope === "doc" ? S.cur : ""]);
  if (force || key !== logKey || !$("#logbox", el)) {
    logKey = key; S.logAfter = 0; S.logs = []; store.set("logF", LOGF);
    const sel = (id, opts, v) => `<select id="${id}">${opts.map(([k, n]) => `<option value="${k}" ${String(k) === String(v) ? "selected" : ""}>${n}</option>`).join("")}</select>`;
    el.innerHTML = `<div class="bar-tools wrap">
      ${sel("lvl", [["", "All levels"], ["info", "Info"], ["warn", "Warnings"], ["error", "Errors"], ["debug", "Debug"]], LOGF.level)}
      ${sel("lstage", [["", "All events"], ...STAGES.map(x => [x, x[0].toUpperCase() + x.slice(1)])], LOGF.stage)}
      ${sel("lscope", [["all", "All documents"], ["doc", "Current document"]], LOGF.scope)}
      ${sel("ldays", [[1, "Last 24 hours"], [3, "Last 3 days"], [7, "Last 7 days"], [30, "Last 30 days"], [0, "All time"]], LOGF.days)}
      <div class="search grow" style="max-width:280px"><span class="ic muted">${icon("search")}</span><input id="lq" placeholder="Search logs" value="${esc(LOGF.q)}"></div>
      <label class="muted"><input type="checkbox" id="auto" ${S.autoscroll ? "checked" : ""}> Auto-scroll</label><span class="grow"></span>
      <button class="btn sm" id="lcopy">${icon("copy")}Copy</button><button class="btn sm" id="lclr">${icon("trash")}Clear…</button></div>
      <div class="logstat muted" id="logstat"></div>
      <div class="logclear" id="logclear" hidden>
        <div><b>Clear old logs</b><span class="muted"> — the History tab is kept unless ticked.</span></div>
        <div class="lc-row"><label>Older than <input type="number" id="lcDays" min="0" value="30" style="width:64px"> days</label><button class="btn sm danger" id="lcDo1">Clear</button>
          <label>Keep only the newest <input type="number" id="lcMb" min="0" step="0.5" value="5" style="width:64px"> MB</label><button class="btn sm danger" id="lcDo2">Trim</button>
          <label class="muted"><input type="checkbox" id="lcHist"> also History</label></div></div>
      <div class="logs" id="logbox"></div>`;
    const set = (k, v) => { LOGF[k] = v; renderLogs(true); };
    $("#lvl").onchange = e => set("level", e.target.value); $("#lstage").onchange = e => set("stage", e.target.value);
    $("#lscope").onchange = e => set("scope", e.target.value); $("#ldays").onchange = e => set("days", +e.target.value);
    let t; $("#lq").oninput = e => { clearTimeout(t); t = setTimeout(() => { LOGF.q = e.target.value.trim(); renderLogs(true); $("#lq").focus(); }, 350); };
    $("#auto").onchange = e => S.autoscroll = e.target.checked;
    $("#lcopy").onclick = () => copy(S.logs.map(r => `[${clockD(r.ts)}] ${r.level.toUpperCase()} ${r.msg}`).join("\n"));
    $("#lclr").onclick = () => { const c = $("#logclear"); c.hidden = !c.hidden; };
    $("#lcDo1").onclick = () => { const n = +$("#lcDays").value; clearLogs({ older_than_days: n, include_history: $("#lcHist").checked }, n ? `Delete log entries older than ${n} day(s).` : "Delete ALL log entries."); };
    $("#lcDo2").onclick = () => { const n = +$("#lcMb").value; clearLogs({ keep_mb: n, include_history: $("#lcHist").checked }, `Keep only the newest ${n} MB of logs and delete the rest.`); };
    logStats();
  }
  let rows = []; try { rows = await api(`/api/logs?${logQuery()}&after=${S.logAfter}&limit=1000`); } catch { return; }
  if (!(++logTick % 5)) logStats();
  if (!rows.length) { if (!S.logs.length && !$("#logbox .empty")) $("#logbox").innerHTML = `<div class="empty">${icon("terminal")}<div><b>No log entries match</b></div><div>Try a wider time range or clear the filters.</div></div>`; return; }
  if (!S.logs.length) $("#logbox").innerHTML = "";
  S.logAfter = rows.at(-1).id; S.logs.push(...rows);
  $("#logbox").insertAdjacentHTML("beforeend", rows.map(logRow).join(""));
  if (S.autoscroll) el.scrollTop = el.scrollHeight;
}

/* ---------- polling ---------- */
let busy = false;
async function refresh(full) {
  if (busy && !full) return; busy = true;
  try {
    if (full || !S.wss.length) await loadWorkspaces();
    const [docs, queue] = await Promise.all([api(`/api/workspaces/${S.ws}/documents`), api("/api/queue")]);
    const prev = Object.fromEntries(S.docs.map(d => [d.id, d.status])); S.docs = docs; S.queue = queue; setOnline(true);
    const cur = S.docs.find(d => d.id === S.cur);
    for (const id of [...S.cancelling]) { const x = S.docs.find(d => d.id === id); if (!x || !["parsing", "queued"].includes(x.status)) S.cancelling.delete(id); }
    if (cur && prev[cur.id] && prev[cur.id] !== cur.status) {
      if (cur.status === "done") { delete S.cache[cur.id]; Finance.reset(); await loadResult(cur.id); }   // the new results replace the old ones only now
      else if (cur.has_result && !S.res) await loadResult(cur.id);
      else renderDoc();
    } else if (cur && cur.status !== "done") { if (!updateProgress(cur) && !updateBanner(cur)) renderDoc(); }
    if (cur && cur.has_result && !S.res && !S.cache[cur.id] && !S.loading) { S.loading = true; loadResult(cur.id).finally(() => S.loading = false); }
    for (const d of docs) if (prev[d.id] && prev[d.id] !== d.status && d.status === "done" && d.id !== S.cur) toast(`Parsed ${d.filename}`, "ok");
    renderTree(); renderStatus();
    if (S.tab === "queue") renderQueue(); else if (S.tab === "history") renderHistory(); else if (S.tab === "logs") renderLogs(false);
    const ws = await api("/api/workspaces"); S.wss = ws;
    $("#wsSel").innerHTML = ws.map(w => `<option value="${w.id}" ${w.id === S.ws ? "selected" : ""}>${esc(w.name)} (${w.docs})</option>`).join("");
  } catch (e) { setOnline(false); } finally { busy = false; }
}
function setOnline(ok) { S.online = ok; $("#sOnline").className = "dot " + (ok ? "ok" : "err"); $("#sText").textContent = ok ? "Server online" : "Server unreachable — retrying…"; }
function renderStatus() {
  const run = S.queue.filter(d => d.status === "parsing"), wait = S.queue.filter(d => d.status === "queued"), n = run.length + wait.length;
  $("#qpill").classList.toggle("busy", n > 0);
  $("#qtext").textContent = n ? (run[0] ? `Parsing ${prog(run[0]).done.size}/${run[0].pages || "…"}${prog(run[0]).act.size ? ` (${pageList(prog(run[0]).act)})` : ""}${wait.length ? ` · ${wait.length} queued` : ""}` : `${wait.length} queued`) : "Idle";
  const b = $("#qbadge"); b.hidden = !n; b.textContent = n;
  $("#sStats").textContent = `${S.docs.length} documents · ${S.docs.reduce((a, d) => a + (d.tables || 0), 0)} tables`;
}

async function loadOcrLangs() {
  let l = []; try { l = await api("/api/ocr-languages"); } catch { }
  const latin = ["eng", "deu", "fra", "spa", "ita", "por", "nld"].filter(c => l.some(x => x.code === c));
  const opts = [...(latin.length > 1 ? [{ code: latin.join("+"), name: "Auto — Latin languages (" + latin.length + ")" }] : []), ...l];
  $("#ocrLang").innerHTML = opts.map(o => `<option value="${esc(o.code)}">OCR: ${esc(o.name)}</option>`).join("") || `<option value="eng">OCR: English</option>`;
  $("#ocrLang").value = store.get("ocr", "eng"); if (!$("#ocrLang").value) $("#ocrLang").selectedIndex = 0;
  $("#ocrLang").onchange = e => store.set("ocr", e.target.value);
}
/* ---------- theme & boot ---------- */
function setTheme(t) { document.documentElement.dataset.theme = t; store.set("theme", t); $("#theme").innerHTML = icon(t === "dark" ? "sun" : "moon"); }
$("#theme").onclick = () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
(async function boot() {
  hydrate(); setTheme(store.get("theme", matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark"));
  S.open = new Set(store.get("open", [])); S.ws = store.get("ws", null);
  loadOcrLangs(); await refresh(true); renderDoc(); setInterval(refresh, 1200); go(store.get("page", "home"));
})();
