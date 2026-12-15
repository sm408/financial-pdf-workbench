"use strict";
/* Finance view: structured JSON (hierarchy levels 1-4, column dimensions, standard table ids, validation) as a readable table,
   with in-place editing. Edits are stored server-side as corrections, replayed on every load (they survive "Parse again") and re-validated live. */
const Finance = (() => {
  const VIEW_DEF = { units: "asis", neg: true, band: false, tags: true, wrap: false };
  let F = fresh(null);
  const MARKS = { BS: "Final balance sheet", IS: "Final income statement", CI: "Final comprehensive income", CF: "Final cash flow statement", EQ: "Final equity statement", note: "Supporting note", ignore: "Ignored" };
  const MARK_HELP = { BS: "Use this as THE balance sheet", IS: "Use this as THE income statement", CI: "Use this as THE comprehensive income statement", CF: "Use this as THE cash flow statement", EQ: "Use this as THE statement of changes in equity",
                      note: "Never a main statement; can support statement lines", ignore: "Skip it everywhere: not a statement, not a breakdown source" };
  function fresh(id) { return { id, find: "", view: { ...VIEW_DEF, ...store.get("finView", {}) }, back: [], fold: {}, crop: store.get("finCrop", false), cropI: 0, cropZ: 100, cropW: store.get("finCropW", 0), doc: null, sel: null, stmt: "all", q: "", sort: store.get("finSort", "doc"), mode: "table", collapsed: new Set(), supOpen: new Set(), supNew: new Set(), pick: new Set(), edit: false, concepts: null, root: null }; }
  const STMT = { all: "All", balance_sheet: "Balance sheet", income_statement: "Income stmt", cash_flow: "Cash flow", equity_statement: "Equity", comprehensive_income: "Comp. income", table: "Notes & other" };
  const STATEMENTS = ["balance_sheet", "income_statement", "comprehensive_income", "cash_flow", "equity_statement", "table"];
  const fmt = (v, c) => {
    if (v == null) return "";
    if (c?.measure === "pct") return `${v < 0 ? "(" + Math.abs(v).toFixed(1) + ")" : v.toFixed(1)}%`;
    const a = Math.abs(v), s = Number.isInteger(v) ? a.toLocaleString("en-US") : a.toLocaleString("en-US", { maximumFractionDigits: 2 });
    return v < 0 ? `(${s})` : s;
  };
  const UNITS = { asis: ["As printed", 0], thousands: ["Thousands", 1e3], millions: ["Millions", 1e6], billions: ["Billions", 1e9] };
  const vf = (t, v, c) => {                                    // the figures in the unit chosen under View (display only: the data is untouched)
    const u = UNITS[F.view.units]?.[1];
    if (v == null || !u || (c?.measure && c.measure !== "value")) return fmt(v, c);
    const x = v * (t.multiplier || 1) / u, a = Math.abs(x), s = a.toLocaleString("en-US", { maximumFractionDigits: a >= 100 ? 0 : a >= 1 ? 1 : 2 });
    return x < 0 ? `(${s})` : s;
  };
  const hl = txt => { const q = F.find.trim(); if (!q) return esc(txt); const i = txt.toLowerCase().indexOf(q.toLowerCase()); return i < 0 ? esc(txt) : esc(txt.slice(0, i)) + "<mark>" + esc(txt.slice(i, i + q.length)) + "</mark>" + esc(txt.slice(i + q.length)); };
  function findSet(t) {                                        // lines that match the search, plus the section headings above them
    const q = F.find.trim().toLowerCase(); if (!q) return null; const keep = new Set();
    t.rows.forEach((r, i) => {
      if (!`${r.label || ""} ${r.label_alt || ""} ${r.concept || ""} ${Object.values(r.values).map(v => fmt(v)).join(" ")}`.toLowerCase().includes(q)) return;
      keep.add(i); let lvl = r.level;
      for (let k = i - 1; k >= 0 && lvl > 1; k--) { const p = t.rows[k]; if (p.kind === "section" && p.level < lvl) { keep.add(k); lvl = p.level; } }
    });
    return keep;
  }
  function tsv(t) {                                            // the table as tab-separated text, ready to paste into Excel
    const u = UNITS[F.view.units]?.[1], num = (v, c) => v == null ? "" : (u && (!c.measure || c.measure === "value") ? +(v * (t.multiplier || 1) / u).toFixed(4) : v);
    return [["Line item", ...t.columns.map(c => c.header.join(" ") || c.key)].join("\t"), ...t.rows.map(r => ["  ".repeat(Math.max(0, r.level - 1)) + (r.label || ""), ...t.columns.map(c => num(r.values[c.key], c))].join("\t"))].join("\n");
  }
  const parseNum = s => { s = String(s).trim(); if (!s || s === "-" || s === "—") return null; const neg = /^\(.*\)$|^-/.test(s); const n = parseFloat(s.replace(/[^\d.]/g, "")); return isNaN(n) ? NaN : neg ? -n : n; };
  const badge = t => { const s = t.quality?.score; return s == null ? `<span class="qb none" title="No checks apply">–</span>` : `<span class="qb ${s >= 0.999 ? "ok" : s >= 0.8 ? "mid" : "bad"}" title="${t.quality.checks_passed} passed, ${t.quality.checks_failed} failed">${Math.round(s * 100)}%</span>`; };
  const cur = () => F.doc.tables.find(x => x.table_id === F.sel);
  const pg = t => (t.pages?.length > 1 ? `pp ${t.pages[0]}–${t.pages[t.pages.length - 1]}` : `p${t.page}`);

  async function mount(el, d) {
    if (F.id !== d.id) {
      F = fresh(d.id); F.root = el; V.xbrl = V.second = V.xerr = null;
      el.innerHTML = `<div class="center"><div class="empty">${icon("loader")}<div>Structuring tables…</div></div></div>`;
      const mine = F;
      F.loading = (async () => {
        try { mine.doc = await api(`/api/docs/${d.id}/finance.json`); mine.sel = (mine.doc.tables.find(t => t.statement !== "table") || mine.doc.tables[0])?.table_id; }
        catch (e) { if (F === mine) { mine.root.innerHTML = `<div class="center"><div class="empty">${icon("alert")}<div>${esc(e.message)}</div></div></div>`; F.id = null; } }
      })();
    }
    const cur_ = F; await F.loading;
    if (F !== cur_ || !F.doc || !el.isConnected) return;                       // superseded by another document, or failed
    F.root = el; el.onclick = onClick; el.ondblclick = onDbl; el.onchange = onChange; el.oninput = e => {
      if (e.target.id === "fq") { F.q = e.target.value; drawList(); }
      if (e.target.id === "tfind") { const v = e.target.value; clearTimeout(F.ft); F.ft = setTimeout(() => { F.find = v; drawBody(); const i = $("#tfind"); if (i) { i.focus(); i.setSelectionRange(v.length, v.length); } }, 140); }
    };
    draw();
  }

  const SORTS = { doc: ["Document order", null], conf: ["Lowest parse confidence", (a, b) => (a.parse_confidence ?? 2) - (b.parse_confidence ?? 2)], quality: ["Lowest check score", (a, b) => (a.quality?.score ?? 2) - (b.quality?.score ?? 2)] };
  const sorted = l => { const f = SORTS[F.sort]?.[1]; return f ? [...l].sort(f) : l; };
  const tables = () => sorted(F.doc.tables.filter(t => (F.stmt === "all" || t.statement === F.stmt) && (!F.q || (t.table_id + " " + t.title + " " + t.rows.slice(0, 6).map(r => r.label).join(" ")).toLowerCase().includes(F.q.toLowerCase()))));
  function draw() {
    const D = F.doc.document, S_ = F.doc.summary, ck = S_.checks || { pass: 0, fail: 0 };
    F.root.innerHTML = `<div class="fin">
      
      <div class="fin-main"><aside class="fin-list"><div class="fin-bar"><button class="chip entchip" data-fa="entity" title="Which company this filing belongs to (click to change). Filings of one company are merged across years in Entities.">${icon("layers")}${esc(D.entity.key)}${D.entity.name ? " · " + esc(D.entity.name) : ""} ✎</button>        <span class="chip ${ck.fail ? "warn" : "okc"}">${icon(ck.fail ? "alert" : "check")}${ck.pass} checks passed${ck.fail ? ` · ${ck.fail} flagged` : ""}</span> ${D.corrections ? `<span class="chip edc">${icon("pencil")}${D.corrections} edit${D.corrections === 1 ? "" : "s"}</span>` : ""}<span class="grow"></span> </div><div class="fin-filters">${Object.entries(STMT).map(([k, n]) => `<button class="btn sm ${F.stmt === k ? "on" : ""}" data-fs="${k}">${n}</button>`).join("")}</div>
        <div class="search" style="margin:8px 0"><span class="ic muted">${icon("search")}</span><input id="fq" placeholder="Filter tables" value="${esc(F.q)}"></div>
        <select id="fsort" class="fsort" title="Sort the table list — put the least certain tables first to fix them">${Object.entries(SORTS).map(([k, [n]]) => `<option value="${k}" ${F.sort === k ? "selected" : ""}>Sort: ${n}</option>`).join("")}</select><div id="fpick" class="fpick" hidden></div><div id="flist"></div></aside>
        <section class="fin-body" id="fbody"></section></div></div>`;
    drawList(); drawBody();
  }
  function drawPick() {
    const el = $("#fpick"); if (!el) return;
    const n = F.pick.size; el.hidden = n < 1;
    el.innerHTML = n < 1 ? "" : `<span>${n} selected</span><span class="grow"></span>${n > 1 ? `<button class="btn sm primary" data-fa="merge-picked">${icon("layers")}Merge ${n} tables</button>` : `<span class="muted">tick one more to merge</span>`}<button class="btn sm" data-fa="clear-pick">Clear</button>`;
  }
  function drawList() {
    const l = tables();
    drawPick();
    $("#flist").innerHTML = l.length ? l.map(t => `<div class="fitem ${t.table_id === F.sel ? "sel" : ""}" data-ft="${esc(t.table_id)}"><input type="checkbox" class="fsel" data-fsel="${esc(t.table_id)}" ${F.pick.has(t.table_id) ? "checked" : ""} title="Select to merge tables"><div class="fid">${esc(t.table_id.split(".").slice(1).join(".") || t.table_id)} ${t.edited ? `<span class="edd" title="Edited">●</span>` : ""}${t.mark ? `<span class="mk" title="${esc(MARKS[t.mark] || "")} (your choice)">★</span>` : ""}${badge(t)}${cfChip(t.parse_confidence)}</div>
      <div class="sub">${esc(t.title || (t.rows.find(r => r.label)?.label ?? ""))} · ${pg(t)} · ${t.rows.length} rows</div></div>`).join("") : `<div class="empty-s" style="padding:12px">No tables match.</div>`;
  }
  function drawBody() {
    const t = cur(), el = $("#fbody"), keep = el.scrollTop;
    if (!t) { el.innerHTML = `<div class="center"><div class="empty">${icon("table")}<div>Pick a table</div></div></div>`; return; }
    const fails = {}; t.checks.filter(c => c.status === "fail").forEach(c => (fails[c.row_id + "|" + c.period] ??= []).push(c));
    const bk = F.back[F.back.length - 1];
    const head = `<div class="fin-head">${bk ? `<button type="button" class="btn sm back" data-fa="back" title="Return to ${esc(bk.name)}${bk.line ? " · " + esc(bk.line) : ""}">← Back to ${esc(bk.line || bk.name)}</button>` : ""}<div><h3>${esc(t.table_id)}${t.edited ? ` <span class="edd" title="This table has edits">●</span>` : ""}</h3><div class="muted">${esc(t.title || "")} · ${pg(t)} · ${t.units ? esc((t.currency || "") + " " + t.units) : esc(t.currency || "reported units")}</div></div><span class="grow"></span>
      <button class="btn sm" data-fa="layout" title="Draw the column and row lines yourself on the page image, then re-parse it">${icon("crop")}Fix layout</button>
      <button class="btn sm" data-fa="reparse" title="Parse only some pages again">${icon("retry")}Re-parse pages</button>
      ${F.mode === "table" ? `<label class="tfind" title="Find a line by name, concept or figure"><span class="ic muted">${icon("search")}</span><input id="tfind" type="search" placeholder="Find in table…" value="${esc(F.find)}" autocomplete="off" aria-label="Find a line in this table"></label>` : ""}
      ${F.mode === "table" ? `<div class="menu view-menu"><button type="button" class="btn sm" data-menu="view" title="How the table is shown">View ▾</button><div class="menu-list" hidden>
        <div class="vm-h">Show figures in</div>${Object.entries(UNITS).map(([k, [n]]) => `<button type="button" data-vu="${k}" class="${F.view.units === k ? "cur" : ""}"><b>${n}</b></button>`).join("")}
        <div class="vm-h">Display</div>
        <button type="button" data-vo="neg" class="${F.view.neg ? "cur" : ""}"><b>Negatives in red</b></button><button type="button" data-vo="band" class="${F.view.band ? "cur" : ""}"><b>Banded rows</b></button>
        <button type="button" data-vo="tags" class="${F.view.tags ? "cur" : ""}"><b>Concept tags</b></button><button type="button" data-vo="wrap" class="${F.view.wrap ? "cur" : ""}"><b>Wrap long labels</b></button>
        <div class="vm-h">Sections and copy</div>
        <button type="button" data-va="collapse"><b>Collapse all sections</b></button><button type="button" data-va="expand"><b>Expand all sections</b></button>
        <button type="button" data-va="tsv"><b>Copy as Excel (tab-separated)</b><span>The figures in the unit chosen above</span></button></div></div>` : ""}
      <div class="menu mark-menu"><button type="button" class="btn sm ${t.mark ? "marked" : ""}" data-menu="mark" title="Tell the parser what this table is. Your choice is kept when the PDF is parsed again.">${t.mark ? "★ " + esc(MARKS[t.mark]) : "Mark table"} ▾</button>
        <div class="menu-list" hidden>${Object.entries(MARKS).map(([k, n]) => `<button type="button" data-mark="${k}" class="${t.mark === k ? "cur" : ""}"><b>${k === "note" || k === "ignore" ? "" : "★ "}${k === "note" ? "Supporting note" : k === "ignore" ? "Ignore this table" : n}</b><span>${MARK_HELP[k]}</span></button>`).join("")}
          ${t.mark ? `<button type="button" data-mark="clear"><b>Clear my mark</b><span>Go back to the automatic choice</span></button>` : ""}</div></div>
      <button class="btn sm ${F.edit ? "primary" : ""}" data-fa="edit" title="Fix the parsed numbers, labels and structure here">${icon("pencil")}${F.edit ? "Finish editing" : "Edit values"}</button>
      ${F.edit ? `<button class="btn sm" data-fa="table-meta">Table settings</button><button class="btn sm" data-fa="undo" ${F.doc.document.corrections ? "" : "disabled"}>${icon("history")}Undo</button>` : ""}
      <div class="seg2"><button data-fm="table" class="${F.mode === "table" ? "on" : ""}">Table</button><button data-fm="json" class="${F.mode === "json" ? "on" : ""}">JSON</button><button data-fm="checks" class="${F.mode === "checks" ? "on" : ""}">Checks${t.quality.checks_failed ? ` (${t.quality.checks_failed})` : ""}</button><button data-fm="verify" class="${F.mode === "verify" ? "on" : ""}">Cross-check</button></div>
      ${F.mode === "table" && t.anchor ? `<button type="button" class="btn sm ${F.crop ? "on" : ""}" data-fa="crop" title="Show this table as it is printed in the PDF, next to the parsed figures">${icon("image")}${F.crop ? "Hide PDF crop" : "Show PDF crop"}</button>` : ""}
      ${F.mode === "table" && F.fold[t.table_id]?.size ? `<button type="button" class="btn sm" data-fa="colunfold" title="Bring back the collapsed period columns">Show all columns</button>` : ""}
      ${F.mode === "table" && supAll(t).length ? `<button class="btn sm" data-fa="sup-all" title="Open or close every supporting breakdown of this table">${icon("layers")}${supAll(t).every(k => F.supOpen.has(k)) ? "Collapse breakdowns" : "Expand breakdowns"}</button>` : ""}
      ${F.mode === "json" ? `<button class="btn sm" data-fa="copy" title="Copy this table as JSON">${icon("copy")}Copy JSON</button><button class="btn sm" data-fa="one" title="Download this table as a JSON file">${icon("download")}Download JSON</button>` : ""}</div>
      ${F.edit && F.mode === "table" ? `<div class="edit-hint">Double-click a number or a label to edit it · hover a row for indent / type / concept / add / delete · double-click a column header to rename it. Every change is saved as a correction and re-checked straight away.</div>` : ""}`;
    if (F.mode === "verify") { el.innerHTML = head + mergeNote(t) + verifyHtml(); if (V.second?.state === "running") pollSecond(); return; }
    if (F.mode === "json") { el.innerHTML = head + mergeNote(t) + `<div class="jv-host" id="jvhost"></div>`; JsonView.mount($("#jvhost"), slim(t)); return; }
    if (F.mode === "checks") {
      el.innerHTML = head + mergeNote(t) + `<div class="fin-checks">${t.checks.length ? t.checks.map(c => `<div class="chk-row ${c.status}"><span>${icon(c.status === "pass" ? "check" : "alert")}</span><b>${esc(c.rule.replace(/_/g, " "))}</b>
        <span>${esc(c.label || "")}</span><span class="muted">${esc(c.period || "")}</span><span class="num">${c.expected ?? ""}${c.status === "fail" ? ` → ${c.actual}` : ""}</span><span class="muted">${esc(c.detail || "")}</span></div>`).join("") : `<div class="empty-s" style="padding:14px">No checks apply to this table.</div>`}</div>`; return; }
    const vis = findSet(t), cols = t.columns, hidden = vis ? [] : rowHidden(t), depth = Math.max(1, ...cols.map(c => c.header.length)), ed = F.edit;
    el.innerHTML = head + mergeNote(t) + `<div class="fin-scroll"><table class="fin-t ${ed ? "editing" : ""} ${F.view.neg ? "neg-red" : ""} ${F.view.band ? "band" : ""} ${F.view.tags ? "" : "no-tags"} ${F.view.wrap ? "wrap" : ""}"><thead>${Array.from({ length: depth }, (_, li) => `<tr>${li === 0 ? `<th rowspan="${depth}" class="lab-h">Line item</th>` : ""}${cols.map(c => {
      const n = c.header.length, i = li - (depth - n); return `<th class="${i === n - 1 || (n === 0 && li === depth - 1) ? "leaf" : ""}" ${i === n - 1 ? `data-col="${esc(c.key)}"` : ""}>${i >= 0 ? esc(c.header[i]) : ""}${c.edited && i === n - 1 ? `<span class="edd">●</span>` : ""}${ed && i === n - 1 ? `<span class="ct"><button data-ca="del" title="Delete this column">×</button><button data-ca="merge" title="Merge with the next column (a column the layout split in two)">⇥</button></span>` : ""}</th>`; }).join("")}</tr>`).join("")}</thead>
      <tbody>${t.rows.map((r, i) => hidden[i] || (vis && !vis.has(i)) ? "" : `<tr class="k-${r.kind} l${r.level} ${r.edited ? "edr" : ""}" data-r="${esc(r.row_key)}"><td class="lab" style="padding-left:${6 + (r.level - 1) * 16}px">${r.kind === "section" ? `<span class="tg" data-fc="${esc(r.row_id)}">${F.collapsed.has(r.row_id) ? "▸" : "▾"}</span>` : ""}<span class="lt" data-edit="label">${hl(r.label || "—")}</span>${r.concept ? `<span class="cp" data-edit="concept" title="Concept">${esc(r.concept)}</span>` : ""}${supPills(t, r)}
          ${ed ? `<span class="rt"><button data-ra="out" title="Outdent">⇤</button><button data-ra="in" title="Indent">⇥</button><button data-ra="mrow" title="Merge with the row below (one label split over two lines)">⤓</button><button data-ra="split" title="Cut the table before this row">✂</button><button data-ra="kind" title="Row type: ${r.kind}">${r.kind[0].toUpperCase()}</button><button data-ra="concept" title="Set concept">∑</button><button data-ra="add" title="Add a row below">＋</button><button data-ra="del" title="Delete row">✕</button></span>` : ""}</td>
        ${cols.map((c, j) => {
          const v = r.values[c.key], f = fails[r.row_id + "|" + c.key], e = (r.edits || []).includes(c.key), nx = cols[j + 1], pv = nx && c.measure === "value" && nx.measure === "value" ? r.values[nx.key] : null;
          const tip = f ? f.map(x => x.rule + ": expected " + x.expected + ", got " + x.actual).join("\n") : (v != null && pv != null && pv !== 0 ? `${v >= pv ? "▲" : "▼"} ${Math.abs((v - pv) / Math.abs(pv) * 100).toFixed(1)}% vs ${nx.header.join(" ") || nx.key} (${v >= pv ? "+" : "−"}${fmt(Math.abs(v - pv))})` : "");
          return `<td class="num ${f ? "bad" : ""} ${e ? "ed" : ""} ${v < 0 ? "neg" : ""}" data-col="${esc(c.key)}" ${tip ? `title="${esc(tip)}"` : ""}>${vf(t, v, c)}${f ? "<i></i>" : ""}</td>`; }).join("")}</tr>${supRows(t, r, cols)}`).join("")}</tbody></table></div>`; F.supNew.clear();
    applyFold(t, cols);
    el.scrollTop = keep;
    el.classList.remove("with-crop");
    if (F.crop) {
      if (!F.cropsMap) loadCrops();
      else { const crops = F.cropsMap[akey(t.anchor)] || []; if (crops.length) wrapCrop(t, crops, el, keep); else toast("This table has no known place on a page", ""); }
    }
  }
  const akey = a => a ? `${a.page}|${a.ord}|${a.sig}` : "";
  async function loadCrops() {                                 // geometry is not part of finance.json: fetch it once, keyed by the tables' anchors
    if (F.cropsLoading) return; F.cropsLoading = true;
    try { F.cropsMap = Object.fromEntries((await api(`/api/docs/${F.id}/table-crops`)).map(x => [akey(x.anchor), x.crops])); } catch { F.cropsMap = {}; }
    F.cropsLoading = false; drawBody();
  }
  /* ---- PDF crop pane: the table's region of the page, drawn from the page image, beside the parsed table ---- */
  function wrapCrop(t, crops, el, keep) {
    const left = document.createElement("div"); left.className = "fin-left";
    while (el.firstChild) left.appendChild(el.firstChild);
    el.appendChild(left); el.classList.add("with-crop"); el.scrollTop = 0; left.scrollTop = keep;
    const i = Math.min(F.cropI, crops.length - 1), c = crops[i], m = 8;
    const x0 = Math.max(0, c.bbox[0] - m), y0 = Math.max(0, c.bbox[1] - m), x1 = Math.min(c.w, c.bbox[2] + m), y1 = Math.min(c.h, c.bbox[3] + m), bw = x1 - x0, bh = y1 - y0;
    const pane = document.createElement("aside"); pane.className = "crop-pane"; pane.setAttribute("aria-label", "PDF crop of this table");
    pane.innerHTML = `<div class="crop-split" title="Drag to resize"></div>
      <div class="crop-bar"><b>In the PDF</b>${crops.length > 1 ? crops.map((k, j) => `<button type="button" class="chip crop-pg ${j === i ? "on" : ""}" data-fa="cropi" data-i="${j}">page ${k.page}</button>`).join("") : `<span class="chip">page ${c.page}</span>`}<span class="grow"></span>
        <button type="button" class="ib" data-fa="cropz" data-d="-25" title="Zoom out" aria-label="Zoom out">−</button><span class="crop-z">${F.cropZ}%</span><button type="button" class="ib" data-fa="cropz" data-d="25" title="Zoom in" aria-label="Zoom in">+</button>
        <button type="button" class="ib" data-fa="crop" title="Close the PDF crop" aria-label="Close the PDF crop">${icon("x")}</button></div>
      <div class="crop-view"><div class="crop-frame" style="width:${F.cropZ}%;aspect-ratio:${bw.toFixed(1)}/${bh.toFixed(1)}"><img alt="Table as printed on page ${c.page}" loading="lazy" src="/api/docs/${F.id}/page/${c.page}.png?zoom=2.4" style="width:${(c.w / bw * 100).toFixed(3)}%;left:${(-x0 / bw * 100).toFixed(3)}%;top:${(-y0 / bh * 100).toFixed(3)}%"></div></div>`;
    el.appendChild(pane); el.style.setProperty("--cropw", (F.cropW || Math.round(el.clientWidth * 0.42)) + "px");
    const sp = $(".crop-split", pane);
    sp.onpointerdown = e => {
      e.preventDefault(); sp.setPointerCapture(e.pointerId); const x = e.clientX, w = pane.getBoundingClientRect().width;
      sp.onpointermove = ev => { F.cropW = Math.round(Math.min(Math.max(w + (x - ev.clientX), 280), el.clientWidth * 0.75)); el.style.setProperty("--cropw", F.cropW + "px"); };
      sp.onpointerup = () => { sp.onpointermove = sp.onpointerup = null; store.set("finCropW", F.cropW); };
    };
  }
  /* ---- collapsible period columns: folded by position so header rows, lines and breakdown sub-rows stay aligned ---- */
  function applyFold(t, cols) {
    const tbl = $(".fin-t"); if (!tbl) return;
    const idx = new Map(cols.map((c, j) => [c.key, j])), hide = new Set([...(F.fold[t.table_id] || [])].map(k => idx.get(k)).filter(j => j != null));
    $$("thead th.leaf[data-col]", tbl).forEach(th => th.insertAdjacentHTML("beforeend", `<button type="button" class="colfold" title="Collapse this column to make room">‹</button>`));
    $$("thead tr", tbl).forEach((tr, li) => [...tr.children].forEach((c, k) => c.classList.toggle("col-min", hide.has(k - (li === 0 ? 1 : 0)))));
    $$("tbody tr", tbl).forEach(tr => { if ([...tr.children].some(c => c.colSpan > 1)) return; [...tr.children].forEach((c, k) => c.classList.toggle("col-min", k >= 1 && hide.has(k - 1))); });
  }
  function foldCol(th) {
    const t = cur(); if (!t) return; const tr = th.parentElement, li = [...tr.parentElement.children].indexOf(tr), j = [...tr.children].indexOf(th) - (li === 0 ? 1 : 0), key = t.columns[j]?.key; if (key == null) return;
    const s = F.fold[t.table_id] ||= new Set(); s.has(key) ? s.delete(key) : s.add(key); drawBody();
  }
  /* ---- supporting breakdowns: note tables folded under a statement line (docs/BREAKDOWNS.md) ---- */
  const supKey = (t, r, l) => `${t.table_id}|${r.row_key}|${l.id}`;
  const supMatched = r => (r.supporting || []).filter(l => l.status === "matched");
  const supAll = t => t.rows.flatMap(r => supMatched(r).map(l => supKey(t, r, l)));
  const supNote = l => { const n = l.source?.note; return n?.ref ? `Note ${n.ref}` : (l.source?.table_key || "table"); };
  const colVal = (o, c) => o?.[c.key] ?? o?.[c.period];
  function supPills(t, r) {
    return (r.supporting || []).map(l => {
      if (l.status === "matched") { const k = supKey(t, r, l), on = F.supOpen.has(k), n = (l.components || []).length;
        return `<button type="button" class="sup-pill ${on ? "on" : ""}" data-sup="${esc(k)}" aria-expanded="${on}" title="${on ? "Hide" : "Show"} the ${n} components from ${esc(supNote(l))}${l.source?.page ? " (page " + l.source.page + ")" : ""}"><span class="sc">${icon("chev")}</span>${n} · ${l.basis === "parent" ? "Parent company · " : ""}${esc(supNote(l))}</button>`; }
      if (l.status === "ambiguous") { const a = l.alternatives || [];
        return `<span class="sup-amb" title="${esc("Several note tables could support this line:\n" + a.map(x => `${x.table_key || x.table_id} · page ${x.page}${x.confidence != null ? " · " + Math.round(x.confidence * 100) + "%" : ""}`).join("\n"))}">? ${a.length} candidates</span>`; }
      return "";
    }).join("");
  }
  function supRows(t, r, cols) {
    return supMatched(r).map(l => {
      const k = supKey(t, r, l); if (!F.supOpen.has(k)) return "";
      const fresh = F.supNew.has(k) ? " sup-new" : "", n = l.source?.note, rec = l.reconciliation || {}, span = cols.length + 1, pad = 6 + (r.level - 1) * 16 + 22;
      const off = Math.max(0, ...Object.values(rec.by_period || {}).map(x => Math.abs(x.difference || 0)));
      const title = n?.title || n?.heading, alts = l.alternatives || [], conf = l.confidence;
      const head = `<tr class="sup sup-head${fresh}"><td colspan="${span}"><div class="sup-h"><span class="sup-t">${l.basis === "parent" ? "Parent company · " : ""}Breakdown from <b>${esc(supNote(l))}</b>${title ? " — " + esc(title) : ""} · page ${esc(l.source?.page ?? "?")}</span>
        ${conf != null ? `<span class="sup-chip" title="Match confidence${l.method?.length ? " (" + esc(l.method.join(", ")) + ")" : ""}">${Math.round(conf * 100)}%</span>` : ""}
        <span class="sup-chip ${rec.reconciles === false ? "warn" : "ok"}" title="Sum of the components vs the statement line">${rec.reconciles === false ? "Off by " + fmt(off) : "Reconciles"}</span>${l.scale?.assumed ? `<span class="sup-chip" title="The note table carried no scale; the statement's was used">scale assumed</span>` : ""}
        <button type="button" class="btn sm" data-goto="${esc(l.source.table_id)}|${esc(l.source.total_row_id || "")}" title="Jump to the source table in this document">Open source table ↗</button>
        ${alts.length ? `<select class="sup-alt" data-sw="${esc(r.row_key)}" aria-label="Use another table"><option value="">Use another table…</option>${alts.map(x => `<option value="${esc(x.table_key)}">${esc(x.table_key)} · p${x.page}${x.confidence != null ? " · " + Math.round(x.confidence * 100) + "%" : ""}</option>`).join("")}</select>` : ""}
        <button type="button" class="btn sm" data-su="${esc(r.row_key)}" title="Remove this link; it stays removed after re-parsing">Unlink</button></div></td></tr>`;
      const comps = (l.components || []).map(c => { const tr = c.trace || {}, role = c.role || "component";
        return `<tr class="sup sup-row l${r.level} r-${role}${fresh}" data-goto="${esc(tr.table_id || l.source.table_id)}|${esc(tr.row_id || c.row_id)}" title="${esc(`Source: ${tr.table_id || l.source.table_id} · page ${tr.page ?? l.source.page} · row ${tr.row_id || c.row_id}`)}"><td class="lab" style="padding-left:${pad + (c.level || 0) * 12}px"><span class="sl">${esc(c.label || "—")}${role === "memo" ? ` <span class="sup-hint">(not summed)</span>` : ""}</span></td>
          ${cols.map(col => { const v = colVal(c.values, col); return `<td class="num ${v < 0 ? "neg" : ""}">${v == null ? "–" : vf(t, v, col)}</td>`; }).join("")}</tr>`; }).join("");
      const diff = rec.reconciles === false ? `<tr class="sup sup-diff${fresh}"><td class="lab" style="padding-left:${pad}px"><span class="sl">Difference vs statement</span></td>${cols.map(col => { const d = colVal(rec.by_period, col)?.difference; return `<td class="num ${d ? "bad" : ""}">${d == null ? "" : fmt(d, col)}${d ? "<i></i>" : ""}</td>`; }).join("")}</tr>` : "";
      return head + comps + diff;
    }).join("");
  }
  function onChange(e) {
    if (e.target.id === "fsort") { F.sort = e.target.value; store.set("finSort", F.sort); drawList(); return; }
    const sw = e.target.closest?.("[data-sw]"); if (!sw || !sw.value) return;
    apply([{ op: "set_supporting", table: cur().table_id, row_key: sw.dataset.sw, source: sw.value }]);
  }
  const WHY = { marker: "the page says “(continued)”", columns: "same columns as the statement above, which is still open — joined automatically, please check", manual: "joined by you" };
  function mergeNote(t) {
    if (!t.merges?.length) return "";
    return `<div class="merge-note">${icon("layers")}<div>This table spans ${t.pages.length} pages. ${t.merges.map(m => `<span class="mchip ${m.reason}">page ${m.page}: ${WHY[m.reason] || m.reason} <button data-fa="unmerge" data-page="${m.page}" title="Make page ${m.page} (and everything after it) a separate table">Separate</button></span>`).join(" ")}</div></div>`;
  }
  /* ---- verify: XBRL cross-check (US filers) and a second opinion from Docling on the pages that fail ---- */
  const V = { xbrl: null, xerr: null, xbusy: false, second: null };
  function verifyHtml() {
    const x = V.xbrl, sc = V.second;
    const xb = V.xbusy ? `<div class="muted">${icon("loader")} Fetching the company's XBRL facts from the SEC…</div>` : V.xerr ? `<div class="vmsg warn">${icon("alert")}<span>${esc(V.xerr)}</span></div>`
      : x ? `<div class="vsum"><b>${x.summary.match}</b> of ${x.summary.compared} figures match the XBRL filing${x.summary.differ ? ` · <b class="bad">${x.summary.differ} differ</b>` : ""}${x.summary.entity ? ` <span class="muted">(${esc(x.summary.entity)})</span>` : ""}</div>
        ${x.results.filter(r => r.status === "fail").length ? `<table class="vt"><tr><th>Table</th><th>Line</th><th>Period</th><th>Parsed</th><th>XBRL</th><th>Diff</th><th></th></tr>${x.results.filter(r => r.status === "fail").slice(0, 60).map(r =>
          `<tr><td>${esc(r.table_id)}</td><td>${esc(r.label)}</td><td>${esc(r.period)}</td><td class="num">${fmt(r.ours)}</td><td class="num">${fmt(r.xbrl)}</td><td class="num bad">${fmt(r.diff)}</td><td><a href="#" data-goto="${esc(r.table_id)}|${esc(r.row_id)}">show</a></td></tr>`).join("")}</table>`
          : `<div class="vmsg ok">${icon("check")}<span>Every compared figure equals what the company tagged in XBRL.</span></div>`}` : `<div class="muted">Compares each statement line with the value the company tagged in its XBRL filing for the same period. US filers only; needs your contact in Pipeline → Settings.</div>`;
    const so = !sc || sc.state === "none" ? `<div class="muted">${esc(sc?.message || "Runs Docling (a different table engine) on the pages whose tables fail validation and compares every figure with ours. Takes about a minute.")}</div>`
      : sc.state === "running" ? `<div class="muted">${icon("loader")} Docling is reading page${sc.pages.length === 1 ? "" : "s"} ${sc.pages.join(", ")}…</div>`
      : sc.state === "error" ? `<div class="vmsg warn">${icon("alert")}<span>${esc(sc.error)}</span></div>`
      : `<table class="vt"><tr><th>Page</th><th>Our tables</th><th>Docling tables</th><th>Figures (ours / theirs)</th><th>Agreement</th><th>Only we read</th><th>Only Docling read</th></tr>${sc.results.map(r =>
          `<tr><td>${r.page}</td><td>${esc(r.our_tables.join(", "))}</td><td>${r.their_tables}</td><td class="num">${r.ours} / ${r.theirs}</td><td class="num ${r.agreement >= 0.95 ? "" : "bad"}">${r.agreement == null ? "–" : Math.round(r.agreement * 100) + "%"}</td><td class="muted">${esc(r.only_ours.slice(0, 5).join(", "))}</td><td class="muted">${esc(r.only_theirs.slice(0, 5).join(", "))}</td></tr>`).join("")}</table>`;
    return `<div class="verify"><section><h4>XBRL cross-check <button class="btn sm" data-fa="xbrl">${V.xbrl ? "Run again" : "Run"}</button></h4>${xb}</section>
      <section><h4>Second opinion <button class="btn sm" data-fa="second">${sc?.state === "done" ? "Run again" : "Run on weak pages"}</button></h4>${so}</section></div>`;
  }
  async function runXbrl() {
    V.xbusy = true; V.xerr = null; drawBody();
    try { V.xbrl = await api(`/api/docs/${F.id}/xbrl-check`); } catch (e) { V.xerr = e.message; }
    V.xbusy = false; if (F.mode === "verify") drawBody();
  }
  async function runSecond() {
    try { V.second = await post(`/api/docs/${F.id}/second-opinion`, {}); } catch (e) { V.second = { state: "error", error: e.message }; }
    drawBody();
  }
  function pollSecond() {
    clearTimeout(V.t); V.t = setTimeout(async () => {
      if (F.mode !== "verify") return;
      try { V.second = await api(`/api/docs/${F.id}/second-opinion`); } catch { return; }
      drawBody();
    }, 4000);
  }
  function jump(tableId, rowId, el) {                       // like focus(), but remembers where you came from so the Back button can return
    const from = cur();
    if (from && from.table_id !== tableId) {
      let tr = el && el.closest("tr"); while (tr && !tr.dataset.r) tr = tr.previousElementSibling;       // a breakdown sub-row belongs to the line above it
      F.back.push({ sel: F.sel, mode: F.mode, stmt: F.stmt, rowKey: tr ? tr.dataset.r : null, scroll: $("#fbody") ? $("#fbody").scrollTop : 0, name: from.table_id,
                    line: tr ? ($(".lt", tr) || $(".lab", tr) || tr).textContent.trim().slice(0, 36) : "" });
      if (F.back.length > 20) F.back.shift();
    }
    focus(tableId, rowId);
  }
  function goBack() {
    const h = F.back.pop(); if (!h || !F.doc) return;
    F.sel = h.sel; F.mode = h.mode; F.stmt = h.stmt; draw();
    const tr = h.rowKey && $(`tr[data-r="${CSS.escape(h.rowKey)}"]`);
    if (tr) { tr.scrollIntoView({ block: "center" }); tr.classList.add("flash"); setTimeout(() => tr.classList.remove("flash"), 2200); } else if ($("#fbody")) $("#fbody").scrollTop = h.scroll;
  }
  function focus(tableId, rowId) {
    if (!F.doc) return; const t = F.doc.tables.find(x => x.table_id === tableId); if (!t) return;
    F.sel = tableId; F.mode = "table"; F.stmt = "all"; draw();
    const row = t.rows.find(r => r.row_id === rowId);
    const tr = row && $(`tr[data-r="${CSS.escape(row.row_key)}"]`); if (tr) { tr.scrollIntoView({ block: "center" }); tr.classList.add("flash"); setTimeout(() => tr.classList.remove("flash"), 2200); }
  }
  function rowHidden(t) {   // rows below a collapsed section are hidden
    const hide = []; let lvl = null;
    t.rows.forEach((r, i) => {
      if (lvl !== null && r.level > lvl) { hide[i] = true; return; }
      lvl = null; hide[i] = false;
      if (r.kind === "section" && F.collapsed.has(r.row_id)) lvl = r.level;
    });
    return hide;
  }
  const slim = t => ({ table_id: t.table_id, statement: t.statement, title: t.title, page: t.page, units: t.units, multiplier: t.multiplier, currency: t.currency, periods: t.periods,
    columns: t.columns.map(c => ({ key: c.key, header: c.header, period: c.period, period_type: c.period_type, measure: c.measure })), rows: t.rows.map(({ row_id, ...r }) => r), quality: t.quality });
  const dl = (name, data) => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" })); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000); };

  /* ---- editing ---- */
  async function apply(ops) {
    try {
      const r = await api(`/api/docs/${F.id}/corrections`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ops }) });
      if (r.reload) { F.cropsMap = null; const keep = F.sel, ka = cur()?.anchor; F.doc.tables = r.tables; F.doc.summary = r.summary; F.doc.document.corrections = r.corrections; F.pick.clear();
        const same = ka && F.doc.tables.find(t => t.anchor && t.anchor.page === ka.page && t.anchor.ord === ka.ord && t.anchor.sig === ka.sig);
        F.sel = same ? same.table_id : F.doc.tables.some(t => t.table_id === keep) ? keep : F.doc.tables[0]?.table_id; draw(); return; }
      const old = new Set(ops.map(o => o.table)); let at = F.doc.tables.findIndex(t => old.has(t.table_id));
      F.doc.tables = F.doc.tables.filter(t => !old.has(t.table_id) || r.tables.some(n => n.table_id === t.table_id));
      for (const n of r.tables) { const i = F.doc.tables.findIndex(t => t.table_id === n.table_id); if (i >= 0) F.doc.tables[i] = n; else F.doc.tables.splice(Math.max(0, at), 0, n); }
      F.doc.summary = r.summary; F.doc.document.corrections = r.corrections; if (r.tables[0]) F.sel = r.tables[0].table_id; drawList(); drawBody(); refreshBar();
    } catch (e) { toast(e.message, "err"); }
  }
  function refreshBar() { const p = $(".fin-bar"); if (!p) return; const keep = F.root.scrollTop; draw(); F.root.scrollTop = keep; }
  async function inlineEdit(td, initial, commit) {
    const inp = document.createElement("input"); inp.className = "cell-in"; inp.value = initial; td.dataset.old = td.innerHTML; td.innerHTML = ""; td.appendChild(inp); inp.focus(); inp.select();
    let done = false; const end = ok => { if (done) return; done = true; if (ok) commit(inp.value); else td.innerHTML = td.dataset.old; };
    inp.onkeydown = e => { if (e.key === "Enter") end(true); if (e.key === "Escape") end(false); }; inp.onblur = () => end(true);
  }
  async function onDbl(e) {
    const t = cur(); if (!t || !F.edit || F.mode !== "table") return;
    const tr = e.target.closest("tr[data-r]"), th = e.target.closest("th[data-col]");
    if (th) { const c = t.columns.find(x => x.key === th.dataset.col); const h = await modal({ title: "Rename column", text: "Use a period like “Year Ended December 31, 2024” so the period is recognised.", input: c.label || c.header.join(" "), ok: "Rename" }); if (h) apply([{ op: "set_column", table: t.table_id, col: c.key, header: h }]); return; }
    if (!tr) return; const row = t.rows.find(r => r.row_key === tr.dataset.r), td = e.target.closest("td.num");
    if (td) { const c = t.columns.find(x => x.key === td.dataset.col); const v0 = row.values[c.key]; inlineEdit(td, v0 == null ? "" : String(v0), s => { const v = parseNum(s); if (Number.isNaN(v)) { toast("Not a number", "err"); return drawBody(); } if (v !== (v0 ?? null)) apply([{ op: "set_value", table: t.table_id, row: row.row_key, col: c.key, value: v }]); else drawBody(); }); }
    else if (e.target.closest(".lt")) { const span = e.target.closest(".lt"); inlineEdit(span, row.label, s => s.trim() && s !== row.label ? apply([{ op: "set_label", table: t.table_id, row: row.row_key, label: s.trim() }]) : drawBody()); }
  }
  async function rowAction(act, row) {
    const t = cur(), base = { table: t.table_id, row: row.row_key };
    if (act === "in" || act === "out") { const lv = Math.max(1, Math.min(4, row.level + (act === "in" ? 1 : -1))); if (lv !== row.level) apply([{ op: "set_row", ...base, level: lv }]); }
    else if (act === "kind") apply([{ op: "set_row", ...base, kind: { line: "section", section: "total", total: "line" }[row.kind] }]);
    else if (act === "del") apply([{ op: "delete_row", ...base }]);
    else if (act === "mrow") { const nx = t.rows[t.rows.indexOf(row) + 1]; if (!nx) return toast("There is no row below", "err"); apply([{ op: "merge_rows", table: t.table_id, rows: [row.row_key, nx.row_key] }]); }
    else if (act === "split") apply([{ op: "split_table", ...base }]);
    else if (act === "add") { const f = await formModal({ title: "Add a row below", fields: [{ name: "label", label: "Line item", value: "" }, { name: "level", label: "Level (1–4)", value: String(row.level) }] }); if (f?.label) apply([{ op: "add_row", table: t.table_id, after: row.row_key, label: f.label, level: +f.level || row.level, kind: "line" }]); }
    else if (act === "concept") { await loadConcepts(); const f = await formModal({ title: "Standard concept", text: "Maps this line to a standard name so it lines up across years. Leave empty to clear.", datalist: F.concepts, fields: [{ name: "concept", label: "Concept", value: row.concept || "", list: "fin-concepts" }] }); if (f) apply([{ op: "set_row", ...base, concept: f.concept || null }]); }
  }
  async function loadConcepts() { if (!F.concepts) F.concepts = await api("/api/concepts").catch(() => []); }
  async function tableMeta() {
    const t = cur(); const f = await formModal({ title: "Table settings", fields: [
      { name: "title", label: "Title", value: t.title || "" }, { name: "table_id", label: "Table id (standard: ENTITY.BS / .IS / .CF / .EQ / .CI / .TBL.slug)", value: t.table_id },
      { name: "statement", label: "Statement type", value: t.statement, options: STATEMENTS }, { name: "units", label: "Units", value: t.units || "", options: ["", "units", "thousands", "millions", "billions"] },
      { name: "currency", label: "Currency", value: t.currency || "" }] });
    if (!f) return; const op = { op: "set_table", table: t.table_id }; for (const k of ["title", "statement", "units", "currency"]) if (f[k] !== (t[k] || "")) op[k] = f[k];
    if (f.table_id && f.table_id !== t.table_id) op.table_id = f.table_id; if (f.units && f.units !== t.units) op.multiplier = { units: 1, thousands: 1e3, millions: 1e6, billions: 1e9 }[f.units]; if (Object.keys(op).length > 2) apply([op]);
  }

  async function reload() { F.cropsMap = null; const keep = F.sel; F.doc = await api(`/api/docs/${F.id}/finance.json`); F.pick.clear(); F.sel = F.doc.tables.some(t => t.table_id === keep) ? keep : F.doc.tables[0]?.table_id; draw(); }
  const pageSpec = txt => { const out = new Set(); for (const p of String(txt).split(/[,;\s]+/).filter(Boolean)) { const m = p.match(/^(\d+)(?:-(\d+))?$/); if (!m) return null; for (let i = +m[1]; i <= +(m[2] || m[1]); i++) out.add(i); } return [...out]; };
  async function onClick(e) {
    const cb = e.target.closest(".fsel"); if (cb) { e.stopPropagation(); cb.checked ? F.pick.add(cb.dataset.fsel) : F.pick.delete(cb.dataset.fsel); return drawPick(); }
    const ca = e.target.closest("[data-ca]");
    if (ca) { const t = cur(), key = ca.closest("th[data-col]").dataset.col; const i = t.columns.findIndex(c => c.key === key);
      if (ca.dataset.ca === "del") return apply([{ op: "delete_column", table: t.table_id, col: key }]);
      if (!t.columns[i + 1]) return toast("There is no column to the right", "err"); return apply([{ op: "merge_columns", table: t.table_id, cols: [key, t.columns[i + 1].key] }]); }
    const sp = e.target.closest("[data-sup]"); if (sp) { const k = sp.dataset.sup; if (F.supOpen.has(k)) F.supOpen.delete(k); else { F.supOpen.add(k); F.supNew = new Set([k]); } return drawBody(); }
    const su = e.target.closest("[data-su]"); if (su) return apply([{ op: "clear_supporting", table: cur().table_id, row_key: su.dataset.su }]);
    const g = a => e.target.closest(`[${a}]`)?.getAttribute(a);
    const fs = g("data-fs"), ft = g("data-ft"), fm = g("data-fm"), fa = g("data-fa"), fc = g("data-fc"), ra = g("data-ra");
    if (ra) { const t = cur(), row = t.rows.find(r => r.row_key === e.target.closest("tr[data-r]").dataset.r); return rowAction(ra, row); }
    if (e.target.closest('[data-edit="concept"]') && F.edit) { const t = cur(); return rowAction("concept", t.rows.find(r => r.row_key === e.target.closest("tr[data-r]").dataset.r)); }
    if (fs) { F.stmt = fs; return draw(); }
    if (ft) { F.sel = ft; F.back = []; drawList(); return drawBody(); }
    if (fm) { F.mode = fm; return drawBody(); }
    if (fc) { F.collapsed.has(fc) ? F.collapsed.delete(fc) : F.collapsed.add(fc); return drawBody(); }
    const t = cur(), base = (F.doc.document.file || "document").replace(/\.pdf$/i, "");
    if (fa === "sup-all") { const ks = supAll(t), all = ks.every(k => F.supOpen.has(k)); F.supNew = new Set(all ? [] : ks.filter(k => !F.supOpen.has(k))); ks.forEach(k => all ? F.supOpen.delete(k) : F.supOpen.add(k)); return drawBody(); }
    if (fa === "clear-pick") { F.pick.clear(); return drawList(); }
    if (fa === "merge-picked") {
      const ts = [...F.pick].map(id => F.doc.tables.find(x => x.table_id === id)).filter(Boolean).sort((a, b) => a.page - b.page);
      const ok = await modal({ title: `Merge ${ts.length} tables?`, text: `${ts.map(x => x.table_id + " (p" + x.page + ")").join("  →  ")}. Rows are appended in page order under the first table; columns are matched by period, otherwise by position. You can separate them again.`, ok: "Merge" });
      if (ok) apply([{ op: "merge_tables", table: ts[0].table_id, tables: ts.slice(1).map(x => x.table_id) }]); return;
    }
    if (fa === "unmerge") { const pg = +e.target.closest("[data-page]").dataset.page; return apply([{ op: "unmerge_table", table: t.table_id, page: pg }]); }
    if (fa === "layout") return Layout.open(F.id, (t.pages || [t.page])[0], t.pages || [t.page], reload);
    if (fa === "reparse") {
      const txt = await modal({ title: "Parse pages again", text: "Pages of this document to read again, e.g. 16-18, 22. Lines you drew with Layout are applied; everything else keeps its parse.", input: (t.pages || [t.page]).join(", "), ok: "Re-parse" });
      if (!txt) return; const pages = pageSpec(txt); if (!pages?.length) return toast("Use page numbers like 16-18, 22", "err");
      try { await post(`/api/docs/${F.id}/reparse-pages`, { pages }); await reload(); toast(`Re-parsed page${pages.length > 1 ? "s" : ""} ${pages.join(", ")}`, "ok"); } catch (err) { toast(err.message, "err"); }
      return;
    }
    if (fa === "xbrl") return runXbrl();
    if (fa === "second") return runSecond();
    const vu = g("data-vu"), vo = g("data-vo"), va = g("data-va");
    if (vu || vo || va) {
      if (vu) F.view.units = vu;
      if (vo) F.view[vo] = !F.view[vo];
      store.set("finView", F.view);
      if (va === "collapse" && t) t.rows.forEach(r => r.kind === "section" && F.collapsed.add(r.row_id));
      if (va === "expand") F.collapsed.clear();
      if (va === "tsv" && t) { try { await navigator.clipboard.writeText(tsv(t)); toast("Copied: paste it into Excel", "ok"); } catch { toast("Clipboard blocked", "err"); } return; }
      return drawBody();
    }
    const mk = g("data-mark");
    if (mk && t) {
      const as = mk === "clear" ? null : mk;
      await apply([{ op: "mark_table", table: t.table_id, anchor: t.anchor, as, label: t.title || t.table_id }]);
      toast(as ? (MARKS[as] + ": " + (as === "note" || as === "ignore" ? "kept out of the main statements" : "other look-alike tables became notes, breakdowns rebuilt")) : "Mark cleared: automatic choice restored", "ok");
      return;
    }
    if (fa === "crop") {                                       // the table list tucks into its rail while the crop is open, and comes back when it closes
      F.crop = !F.crop; store.set("finCrop", F.crop);
      if (F.crop) { F.listWas = store.get("col:.fin-list", false); store.set("col:.fin-list", true); } else if (F.listWas !== undefined) { store.set("col:.fin-list", F.listWas); F.listWas = undefined; }
      return drawBody();
    }
    if (fa === "cropi") { F.cropI = +e.target.closest("[data-i]").dataset.i; return drawBody(); }
    if (fa === "cropz") { F.cropZ = Math.min(300, Math.max(50, F.cropZ + +e.target.closest("[data-d]").dataset.d)); return drawBody(); }
    if (fa === "back") return goBack();
    if (fa === "colunfold") { if (F.fold[F.sel]) F.fold[F.sel].clear(); return drawBody(); }
    const fold = e.target.closest(".colfold, th.col-min"); if (fold) { e.preventDefault(); return foldCol(fold.closest("th")); }
    const gt = e.target.closest("[data-goto]"); if (gt) { e.preventDefault(); const [a, b] = gt.dataset.goto.split("|"); return jump(a, b, gt); }
    if (fa === "edit") { F.edit = !F.edit; return drawBody(); }
    if (fa === "entity") { const k = await modal({ title: "Company for this filing", text: "Use one key per company (e.g. a ticker like TSLA). Filings with the same key are merged across years in Entities.", input: F.doc.document.entity.key, ok: "Save" }); if (k) { try { await api(`/api/docs/${F.id}/entity`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: k }) }); F.doc.document.entity.key = k.toUpperCase(); draw(); toast("Saved", "ok"); } catch (er) { toast(er.message, "err"); } } return; }
    if (fa === "table-meta") return tableMeta();
    if (fa === "undo") { try { F.doc = await api(`/api/docs/${F.id}/corrections?last=1`, { method: "DELETE" }); if (!F.doc.tables.find(x => x.table_id === F.sel)) F.sel = F.doc.tables[0]?.table_id; draw(); toast("Undone", "ok"); } catch (er) { toast(er.message, "err"); } return; }
    if (fa === "copy" && t) { try { await navigator.clipboard.writeText(JSON.stringify(slim(t), null, 2)); toast("Copied", "ok"); } catch { toast("Clipboard blocked", "err"); } }
    if (fa === "one" && t) dl(`${t.table_id}.json`, slim(t));
    if (fa === "xlsx") location.href = `/api/docs/${F.id}/finance.xlsx`;
    if (fa === "all-json") dl(`${base}-finance.json`, { ...F.doc, tables: F.doc.tables.map(slim) });
    if (fa === "all-facts") dl(`${base}-facts.json`, await api(`/api/docs/${F.id}/finance.json?format=facts`));
  }
  return { mount, focus, reload, reset: () => { F = fresh(null); V.xbrl = V.second = V.xerr = null; } };
})();
