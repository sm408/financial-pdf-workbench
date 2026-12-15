"use strict";
/* Entities page: every company in the library, with each statement merged across all its filings (newest filing wins, restatements flagged). */
const Entities = (() => {
  let E = { list: [], key: null, ov: null, tkey: null, master: null, q: "", loading: false, root: null };
  const STMT_ORDER = ["BS", "IS", "CI", "CF", "EQ"], STMT_NAME = { BS: "Balance sheet", IS: "Income statement", CI: "Comprehensive income", CF: "Cash flow", EQ: "Equity" };
  const fmt = v => { if (v == null) return ""; const a = Math.abs(v), s = Number.isInteger(v) ? a.toLocaleString("en-US") : a.toLocaleString("en-US", { maximumFractionDigits: 2 }); return v < 0 ? `(${s})` : s; };
  const init = k => k.replace(/[^A-Za-z0-9 ]/g, " ").trim().split(/\s+/).slice(0, 2).map(w => w[0]).join("").toUpperCase() || "?";
  const code = k => k.split(".")[1] || "";

  async function mount(el) {
    E.root = el;
    el.innerHTML = `<div class="ent"><aside class="ent-list"><div class="search"><span class="ic muted">${icon("search")}</span><input id="eq" placeholder="Filter companies"></div><div id="elist"></div></aside><section class="ent-main" id="emain"></section></div>`;
    el.oninput = ev => { if (ev.target.id === "eq") { E.q = ev.target.value; drawList(); } };
    el.onclick = onClick;
    try { E.list = await api("/api/entities"); } catch (e) { $("#emain").innerHTML = emptyMsg("alert", e.message); return; }
    drawList();
    if (!E.key && E.list.length) await pick((E.list.find(e => e.filings > 1) || E.list[0]).key); else if (E.key) draw(); else $("#emain").innerHTML = emptyMsg("layers", "No companies yet", "Add PDFs in the Library, or fetch reports from the Pipeline.");
  }
  const emptyMsg = (ic, t, s = "") => `<div class="center"><div class="empty">${icon(ic)}<div><b>${esc(t)}</b></div><div>${esc(s)}</div></div></div>`;
  function drawList() {
    const l = E.list.filter(e => !E.q || e.key.toLowerCase().includes(E.q.toLowerCase()));
    $("#elist").innerHTML = l.map(e => `<div class="eitem ${e.key === E.key ? "sel" : ""}" data-ek="${esc(e.key)}"><span class="av">${esc(init(e.key))}</span><span class="et"><b>${esc(e.key)}</b><span class="muted">${e.filings} filing${e.filings === 1 ? "" : "s"}${e.years ? " · FY " + esc(String(e.years).split(",").sort().join(", ")) : ""}</span></span></div>`).join("") || `<div class="empty-s" style="padding:12px">No match.</div>`;
  }
  async function pick(key) {
    E.key = key; E.master = null; E.tkey = null; drawList(); $("#emain").innerHTML = emptyMsg("loader", "Merging filings…");
    try { E.ov = await api(`/api/entities/${encodeURIComponent(key)}`); } catch (e) { $("#emain").innerHTML = emptyMsg("alert", e.message); return; }
    const first = E.ov.tables.find(t => STMT_ORDER.includes(code(t.table_key))) || E.ov.tables[0];
    if (first) await openTable(first.table_key); else draw();
  }
  async function openTable(tk) {
    E.tkey = tk; E.master = null; draw();
    try { E.master = await api(`/api/entities/${encodeURIComponent(E.key)}/tables/${encodeURIComponent(tk)}`); } catch (e) { toast(e.message, "err"); }
    draw();
  }
  function draw() {
    const ov = E.ov; if (!ov) return;
    const yrs = [...new Set(ov.filings.map(f => f.fiscal_year).filter(Boolean))].sort();
    const stm = ov.tables.filter(t => STMT_ORDER.includes(code(t.table_key))), other = ov.tables.filter(t => !STMT_ORDER.includes(code(t.table_key)));
    $("#emain").innerHTML = `<div class="ent-head"><span class="av">${esc(init(ov.key))}</span><div><h2>${esc(ov.key)}</h2><div class="muted">${ov.filings.length} filing${ov.filings.length === 1 ? "" : "s"}${yrs.length ? " · FY " + yrs[0] + (yrs.length > 1 ? "–" + yrs.at(-1) : "") : ""} · ${ov.tables.length} tables</div></div><span class="grow"></span>
        <button class="btn sm" data-ea="xlsx">${icon("download")}Excel (all statements)</button><button class="btn sm" data-ea="json" ${E.master ? "" : "disabled"}>${icon("download")}Table JSON</button><button class="btn sm" data-ea="facts" ${E.master ? "" : "disabled"}>${icon("download")}Facts</button></div>
      <div class="ent-stats"><div class="stat"><b>${ov.filings.length}</b><span>Filings</span></div><div class="stat"><b>${yrs.length ? yrs[0] + (yrs.length > 1 ? "–" + String(yrs.at(-1)).slice(-2) : "") : "–"}</b><span>Fiscal years</span></div><div class="stat"><b>${stm.length}</b><span>Statements</span></div><div class="stat"><b>${ov.tables.length}</b><span>Tables</span></div></div>
      <div class="ent-files">${ov.filings.map(f => `<button class="chip fchip" data-eo="${f.doc_id}" title="Open ${esc(f.file)} in the Library">${icon("file")}FY${f.fiscal_year ?? "?"} · ${esc(f.type || "")} · ${f.pages}p</button>`).join("")}</div>
      <div class="ent-tabs">${stm.map(t => `<button class="btn sm ${t.table_key === E.tkey ? "on" : ""}" data-et="${esc(t.table_key)}">${STMT_NAME[code(t.table_key)]}<em>${t.filings}</em></button>`).join("")}
        ${other.length ? `<select id="eother"><option value="">More tables (${other.length})…</option>${other.map(t => `<option value="${esc(t.table_key)}" ${t.table_key === E.tkey ? "selected" : ""}>${esc(t.title || t.table_key)} · ${t.filings}×</option>`).join("")}</select>` : ""}</div>
      <div class="ent-body" id="ebody">${E.master ? master(E.master) : emptyMsg("loader", "Loading table…")}</div>`;
    const sel = $("#eother"); if (sel) sel.onchange = () => sel.value && openTable(sel.value);
  }
  function master(m) {
    const hist = c => `Now ${fmt(c.v)} (FY${c.fy} filing)` + (c.prior || []).map(p => `\nwas ${fmt(p.v)} (FY${p.fy} filing)`).join("");
    return `<div class="ent-meta">${esc(m.title || m.table_key)} · ${esc((m.currency || "") + " " + (m.units || "reported units"))} · <span class="${m.stats.restated_cells ? "restw" : "muted"}">${m.stats.restated_cells} restated cell${m.stats.restated_cells === 1 ? "" : "s"}</span> · ${m.stats.legacy_rows} row${m.stats.legacy_rows === 1 ? "" : "s"} only in older filings</div>
      <div class="fin-scroll"><table class="fin-t"><thead><tr><th class="lab-h">Line item</th>${m.periods.map(p => `<th class="leaf" title="${p.filings.map(f => "FY" + f.fiscal_year + " filing").join(", ")}">${esc(p.key)}<div class="pf">${p.filings.map(f => "FY" + String(f.fiscal_year).slice(-2)).join(" · ")}</div></th>`).join("")}</tr></thead>
      <tbody>${m.rows.map(r => `<tr class="k-${r.kind} ${r.legacy ? "legacy" : ""}"><td class="lab" style="padding-left:${6 + (r.level - 1) * 16}px">${esc(r.label || "—")}${r.concept ? `<span class="cp">${esc(r.concept)}</span>` : ""}</td>
        ${m.periods.map(p => { const c = r.values[p.key]; return `<td class="num ${c?.restated ? "rest" : ""}" ${c ? `title="${esc(hist(c))}"` : ""}>${c ? fmt(c.v) : ""}${c?.restated ? "<i></i>" : ""}</td>`; }).join("")}</tr>`).join("")}</tbody></table></div>`;
  }
  const dl = (name, data) => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" })); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000); };
  async function onClick(e) {
    const g = a => e.target.closest(`[${a}]`)?.getAttribute(a), ek = g("data-ek"), et = g("data-et"), ea = g("data-ea"), eo = g("data-eo");
    if (ek) return pick(ek);
    if (et) return openTable(et);
    if (eo) return openDocAnywhere(eo);
    if (ea === "xlsx") location.href = `/api/entities/${encodeURIComponent(E.key)}/master.xlsx`;
    if (ea === "json" && E.master) dl(`${E.tkey}-master.json`, E.master);
    if (ea === "facts" && E.master) dl(`${E.tkey}-master-facts.json`, await api(`/api/entities/${encodeURIComponent(E.key)}/tables/${encodeURIComponent(E.tkey)}?format=facts`));
  }
  return { mount, reload: () => { E.list = []; E.key = null; }, focus: key => { E.key = key; } };
})();
