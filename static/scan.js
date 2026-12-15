"use strict";
/* Quick scan: drop (or paste) a PDF or image -> pick a page -> it is scanned automatically -> fix the table areas with the layout editor
   if needed -> download Markdown / Excel / CSV / JSON of that page.  Pages are cut into scratch documents in the hidden "Quick scan"
   workspace (see workbench/api/scan.py), so the normal parser, OCR and layout editor do the work. */
const Scan = (() => {
  let Q = { src: null, doc: null, res: null, page: 1, busy: false, root: null, lang: store.get("scanLang", "eng"), langs: [], tab: "tables", timer: null };
  const nm = () => (Q.src?.filename || "scan").replace(/\.pdf$/i, "") + (Q.src?.pages > 1 ? `-p${Q.page}` : "");

  async function mount(el) {
    Q.root = el;
    if (!Q.langs.length) Q.langs = await api("/api/ocr-languages").catch(() => [{ code: "eng", name: "English" }]);
    el.onclick = onClick; el.onchange = onChange; el.ondragover = e => { e.preventDefault(); el.classList.add("drag"); }; el.ondragleave = () => el.classList.remove("drag");
    el.ondrop = e => { e.preventDefault(); el.classList.remove("drag"); const f = e.dataTransfer.files[0]; if (f) upload(f); };
    if (!window.__scanPaste) { window.__scanPaste = true; addEventListener("paste", e => { if (document.querySelector(".app")?.dataset.page !== "scan") return; const f = [...(e.clipboardData?.files || [])][0]; if (f) { e.preventDefault(); upload(f); } }); }
    draw();
  }

  function draw() {
    const el = Q.root; if (!el) return;
    const langOpts = Q.langs.map(l => `<option value="${esc(l.code)}" ${l.code === Q.lang ? "selected" : ""}>${esc(l.name)}</option>`).join("");
    el.innerHTML = `<div class="scan">
      <div class="scan-top"><label class="sdrop" id="scanDrop">${icon("upload")}<div><b>Drop a PDF or an image here</b><span class="muted">or click to choose · or paste a screenshot (Ctrl+V)</span></div>
        <input type="file" id="scanFile" accept=".pdf,image/*" hidden></label>
        <div class="scan-opts"><span class="muted">OCR language</span><select id="scanLang">${langOpts}</select></div></div>
      ${Q.src ? `<div class="scan-file"><b>${esc(Q.src.filename)}</b><span class="muted">${Q.src.pages} page${Q.src.pages === 1 ? "" : "s"}${Q.src.image ? " · image (OCR)" : ""}</span><span class="grow"></span>
        <button class="btn sm danger" data-a="clear">${icon("trash")}Remove</button></div>` : ""}
      ${Q.src && Q.src.pages > 1 ? `<div class="scan-strip" id="scanStrip">${Array.from({ length: Q.src.pages }, (_, i) => `<button class="th ${i + 1 === Q.page ? "on" : ""}" data-pg="${i + 1}" title="Scan page ${i + 1}">
        <img loading="lazy" src="/api/docs/${Q.src.id}/page/${i + 1}.png?zoom=0.5" alt=""><span>${i + 1}</span></button>`).join("")}</div>` : ""}
      <div class="scan-body" id="scanBody">${body()}</div></div>`;
  }

  function body() {
    if (Q.busy) return `<div class="empty">${icon("loader")}<div><b>Scanning page ${Q.page}…</b></div><div class="muted">text, tables and (for images / scans) OCR</div></div>`;
    if (!Q.res) return `<div class="empty">${icon("file")}<div><b>${Q.src ? "Pick a page above" : "Nothing scanned yet"}</b></div><div class="muted">Drop a file to start. Single pages and images are scanned right away.</div></div>`;
    const R = Q.res, p = R.pages[0], tables = p.blocks.filter(b => b.type === "table"), texts = p.blocks.filter(b => b.type === "text" && b.label !== "header_footer");
    return `<div class="scan-res"><div class="scan-view"><div class="scan-img" id="scanImg"><img src="/api/docs/${Q.doc}/page/1.png?zoom=1.6&t=${Q.rev || 0}" alt="page">${p.blocks.map(b => {
      const [x0, y0, x1, y1] = b.bbox, k = blkKind(b); return `<div class="box ${k}" title="${k}${b.conf != null ? " · confidence " + Math.round(b.conf * 100) + "%" : ""}" style="left:${x0 / p.width * 100}%;top:${y0 / p.height * 100}%;width:${(x1 - x0) / p.width * 100}%;height:${(y1 - y0) / p.height * 100}%"></div>`; }).join("")}</div></div>
      <div class="scan-out"><div class="scan-bar"><div class="seg2"><button data-tab="tables" class="${Q.tab === "tables" ? "on" : ""}">Tables ${tables.length}</button><button data-tab="md" class="${Q.tab === "md" ? "on" : ""}">Markdown</button></div>
        <span class="grow"></span><button class="btn sm" data-a="areas" title="Draw the table areas and column / row lines yourself">${icon("crop")}Draw / fix areas</button>
        <button class="btn sm" data-a="rescan" title="Forget drawn areas and scan again">${icon("retry")}Rescan</button>
        <div class="menu"><button class="btn sm primary" data-menu="1">${icon("download")}Export ▾</button><div class="menu-list" hidden>
          <button data-x="md"><b>Markdown</b><span>text + tables of this page</span></button><button data-x="xlsx"><b>Excel</b><span>one sheet per table</span></button>
          <button data-x="csv"><b>CSV</b><span>tables</span></button><button data-x="json"><b>JSON</b><span>regions with confidence</span></button></div></div></div>
        <div class="scan-content">${Q.tab === "md" ? `<pre class="md">${esc(toMd(R))}</pre>` : tablesHtml(tables, texts)}</div></div></div>`;
  }

  const tablesHtml = (tables, texts) => (tables.length ? tables.map((b, i) => `<div class="stbl"><div class="muted">Table ${i + 1} · ${b.rows.length} × ${b.header.length}${b.conf != null ? " · " + cfChip(b.conf, b.conf_why) : ""}</div><div class="tw"><table><thead><tr>${b.header.map(h => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${b.rows.slice(1).map(r =>
    `<tr>${r.map((c, j) => `<td class="${j && isNum(c) ? "n" : "l"}">${esc(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div></div>`).join("")
    : `<div class="empty">${icon("table")}<div><b>No table found</b></div><div class="muted">Use “Draw / fix areas” to mark one, then the page is scanned again.</div></div>`)
    + (texts.length ? `<h4>Text</h4>${texts.map(b => `<p>${esc(b.text)}</p>`).join("")}` : "");

  function toMd(R) {
    let o = ""; const row = r => "| " + r.map(c => String(c).replace(/\|/g, "\\|")).join(" | ") + " |\n";
    for (const b of R.pages[0].blocks) {
      if (b.type === "text") { if (b.label !== "header_footer") o += (b.label === "heading" ? "## " : "") + b.text.replace(/\n/g, " ") + "\n\n"; }
      else if (b.type === "table") o += row(b.header) + "|" + b.header.map(() => " --- |").join("") + "\n" + b.rows.slice(1).map(row).join("") + "\n";
    }
    return o.trim() + "\n";
  }
  const csv = R => R.pages[0].blocks.filter(b => b.type === "table").map((b, i) => `# table ${i + 1}\n` + b.rows.map(r => r.map(csvCell).join(",")).join("\n")).join("\n\n") + "\n";

  async function upload(file) {
    if (!file) return;
    const fd = new FormData(); fd.append("file", file, file.name || "pasted.png"); fd.append("ocr_lang", Q.lang);
    Q.busy = true; Q.res = null; Q.doc = null; Q.src = null; draw();
    try {
      const r = await fetch("/api/scan/upload", { method: "POST", body: fd }); const j = await r.json();
      if (!r.ok) throw new Error(j.detail || r.statusText);
      Q.src = j; Q.page = 1; Q.busy = false; draw();
      if (j.pages === 1) await scan(1);
    } catch (e) { Q.busy = false; draw(); toast(e.message, "err"); }
  }

  async function scan(page) {
    Q.page = page; Q.busy = true; Q.res = null; draw();
    try {
      const c = await post(`/api/scan/${Q.src.id}/scan`, { page, ocr_lang: Q.lang }); Q.doc = c.id;
      await waitDone();
      await load();
    } catch (e) { toast(e.message, "err"); }
    Q.busy = false; draw();
  }
  async function waitDone() {
    for (let i = 0; i < 400; i++) {
      const d = await api(`/api/docs/${Q.doc}`);
      if (d.status === "done") return;
      if (d.status === "failed" || d.status === "cancelled") throw new Error(d.error || "scan failed");
      await new Promise(r => setTimeout(r, 400));
    }
    throw new Error("scan timed out");
  }
  async function load() { Q.res = await api(`/api/docs/${Q.doc}/result`); Q.rev = Date.now(); }

  async function onClick(e) {
    if (!e.target.closest("[data-menu]")) $$(".menu-list", Q.root).forEach(m => m.hidden = true);   // menus close after a choice or an outside click
    if (e.target.closest("#scanDrop") && !e.target.closest("input")) { $("#scanFile").click(); return; }
    const pg = e.target.closest("[data-pg]"); if (pg) return scan(+pg.dataset.pg);
    const tab = e.target.closest("[data-tab]"); if (tab) { Q.tab = tab.dataset.tab; return $("#scanBody").innerHTML = body(); }
    const m = e.target.closest("[data-menu]"); if (m) { const l = m.nextElementSibling; l.hidden = !l.hidden; return; }
    const x = e.target.closest("[data-x]"); if (x) return exportAs(x.dataset.x);
    const a = e.target.closest("[data-a]"); if (!a) return;
    if (a.dataset.a === "clear") { if (Q.src) api(`/api/scan/${Q.src.id}`, { method: "DELETE" }).catch(() => { }); if (Q.doc) api(`/api/scan/${Q.doc}`, { method: "DELETE" }).catch(() => { }); Q = { ...Q, src: null, doc: null, res: null }; draw(); }
    if (a.dataset.a === "rescan") { try { await api(`/api/docs/${Q.doc}/layout/1`, { method: "DELETE" }); await load(); $("#scanBody").innerHTML = body(); } catch { scan(Q.page); } }
    if (a.dataset.a === "areas") Layout.open(Q.doc, 1, [1], async () => { await load(); $("#scanBody").innerHTML = body(); });
  }
  function onChange(e) {
    if (e.target.id === "scanFile") { upload(e.target.files[0]); e.target.value = ""; }
    if (e.target.id === "scanLang") { Q.lang = e.target.value; store.set("scanLang", Q.lang); }
  }
  function exportAs(kind) {
    if (!Q.res) return;
    if (kind === "xlsx") location.href = `/api/docs/${Q.doc}/export.xlsx`;
    else if (kind === "md") dl(nm() + ".md", toMd(Q.res), "text/markdown");
    else if (kind === "csv") dl(nm() + "-tables.csv", csv(Q.res), "text/csv");
    else dl(nm() + ".json", JSON.stringify(Q.res.pages[0], null, 2), "application/json");
  }
  return { mount };
})();
