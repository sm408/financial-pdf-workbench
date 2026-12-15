"use strict";
/* Data API page: try the three target response formats (company, text blocks, metrics) on any company in the library. */
const ApiData = (() => {
  const slug = s => String(s || "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
  let A = { ins: "", list: [], q: "", co: null, fmt: "metrics", view: "table", req: { granularity: "", metricIds: "", pageIndex: 1, pageSize: 100, pageNum: 0 }, res: null, ms: 0, size: 0, busy: false, err: null, root: null };
  const FMT = { company: ["Company", "building"], text: ["Text blocks", "file"], metrics: ["Metrics", "table"], inspect: ["Inspect JSON", "search"] };
  const init = k => k.replace(/[^A-Za-z0-9 ]/g, " ").trim().split(/\s+/).slice(0, 2).map(w => w[0]).join("").toUpperCase() || "?";

  const body = () => {
    const r = A.req, id = slug(A.co);
    if (A.fmt === "text") return { pageNum: +r.pageNum || 0, pageSize: +r.pageSize || 100, companyId: id };
    const b = { pageIndex: +r.pageIndex || 1, pageSize: +r.pageSize || 100, companyId: id };
    if (r.granularity) b.granularity = r.granularity;
    const ids = r.metricIds.split(",").map(s => s.trim()).filter(Boolean); if (ids.length) b.metricIds = ids;
    return b;
  };
  const url = () => A.fmt === "company" ? `/api/v1/companies/${slug(A.co)}` : A.fmt === "text" ? "/api/v1/text-blocks" : "/api/v1/metrics";

  async function mount(el) {
    A.root = el; el.onclick = onClick; el.onchange = onChange;
    el.oninput = e => { if (e.target.id === "adq") { A.q = e.target.value; drawList(); } else if (e.target.id === "instext") A.ins = e.target.value; else if (e.target.dataset.rq) { A.req[e.target.dataset.rq] = e.target.value; const c = $(".ad-code", el); if (c) c.textContent = JSON.stringify(body(), null, 2); } };
    el.innerHTML = `<div class="ent"><aside class="ent-list"><div class="search"><span class="ic muted">${icon("search")}</span><input id="adq" placeholder="Filter companies"></div><div id="adlist"></div></aside><section class="ent-main" id="admain"></section></div>`;
    try { A.list = await api("/api/entities"); } catch (e) { $("#admain").innerHTML = emptyMsg("alert", e.message); return; }
    drawList();
    if (!A.co && A.list.length) A.co = (A.list.find(e => e.filings > 1) || A.list[0]).key;
    A.co ? draw() : $("#admain").innerHTML = emptyMsg("layers", "No companies yet", "Parse a report first, then come back to see it in the API formats.");
  }
  const emptyMsg = (ic, t, s = "") => `<div class="center"><div class="empty">${icon(ic)}<div><b>${esc(t)}</b></div><div>${esc(s)}</div></div></div>`;
  function drawList() {
    const l = A.list.filter(e => !A.q || e.key.toLowerCase().includes(A.q.toLowerCase()));
    $("#adlist").innerHTML = l.map(e => `<div class="eitem ${e.key === A.co ? "sel" : ""}" data-co="${esc(e.key)}"><span class="av">${esc(init(e.key))}</span><span class="et"><b>${esc(e.key)}</b><span class="muted">id: ${esc(slug(e.key))}</span></span></div>`).join("") || `<div class="empty-s" style="padding:12px">No match.</div>`;
  }
  function draw() {
    $("#admain").innerHTML = `<div class="ent-head"><span class="av">${esc(init(A.co))}</span><div><h2>${esc(A.co)}</h2><div class="muted">Data API · companyId <code>${esc(slug(A.co))}</code></div></div><span class="grow"></span>
        <button class="btn sm" data-ex="all3" title="company.json, text-blocks.json and metrics.json of this company, complete, in one zip">${icon("download")}Export all 3 formats (.zip)</button>
        <button class="btn sm" data-ex="every" title="A folder per company with the three files, in one zip">${icon("download")}Export every company (.zip)</button></div>
      <div class="ent-tabs">${Object.entries(FMT).map(([k, [n, ic]]) => `<button class="btn ${k === A.fmt ? "on" : ""}" data-fmt="${k}">${icon(ic)}${n}</button>`).join("")}</div>
      <div class="ad-body"><div class="ad-req" id="adreq"></div><div class="ad-res" id="adres"></div></div>`;
    if (A.fmt === "inspect") return drawInspect();
    drawReq(); drawRes();
  }
  function drawReq() {
    const r = A.req, f = A.fmt, field = (k, l, w = 110, t = "text") => `<label class="ff"><span>${l}</span><input data-rq="${k}" type="${t}" value="${esc(r[k])}" style="width:${w}px"></label>`;
    const ctrls = f === "company" ? `<span class="muted">No parameters.</span>`
      : f === "text" ? `${field("pageNum", "pageNum", 90, "number")}${field("pageSize", "pageSize", 100, "number")}`
        : `<label class="ff"><span>granularity</span><select data-rq="granularity"><option value="">all periods</option><option value="year" ${r.granularity === "year" ? "selected" : ""}>year</option><option value="quarter" ${r.granularity === "quarter" ? "selected" : ""}>quarter</option></select></label>
         ${field("metricIds", "metricIds (comma separated, optional)", 280)}${field("pageIndex", "pageIndex", 90, "number")}${field("pageSize", "pageSize", 100, "number")}`;
    const method = f === "company" ? "GET" : "POST";
    $("#adreq").innerHTML = `<div class="ad-line"><span class="ad-m ${method}">${method}</span><code>${esc(url())}</code><span class="grow"></span><button class="btn primary" data-send ${A.busy ? "disabled" : ""}>${icon(A.busy ? "loader" : "arrow")}${A.busy ? "Sending…" : "Send"}</button></div>
      <div class="ad-ctrls">${ctrls}</div>${method === "POST" ? `<pre class="ad-code">${esc(JSON.stringify(body(), null, 2))}</pre>` : ""}`;
  }
  function drawRes() {
    const el = $("#adres"); if (!el) return;
    if (A.err) { el.innerHTML = `<div class="vmsg warn">${icon("alert")}<span>${esc(A.err)}</span></div>`; return; }
    if (!A.res) { el.innerHTML = `<div class="ad-hint">${icon("arrow")}<div><b>Press Send</b><div class="muted">The response appears here in the same shape the API returns.</div></div></div>`; return; }
    el.innerHTML = `<div class="ad-status"><span class="ad-ok">200 OK</span><span>${A.ms} ms</span><span>${(A.size / 1024).toFixed(2)} KB</span><span class="grow"></span>
      <div class="seg2"><button data-view="table" class="${A.view === "table" ? "on" : ""}">Table</button><button data-view="json" class="${A.view === "json" ? "on" : ""}">JSON</button></div>
      <button class="btn sm" data-act="copy" title="Copy the response shown">${icon("copy")}Copy JSON</button><button class="btn sm" data-act="dl" title="Download only what is shown here (this page of results)">${icon("download")}Download this page</button><button class="btn sm primary" data-ex="full" title="Download the complete response of this format, not paged">${icon("download")}Download full ${A.fmt === "text" ? "text blocks" : A.fmt}</button></div>
      <div class="ad-out">${A.view === "json" ? `<div class="jv-host" id="adjv"></div>` : table()}</div>`;
    if (A.view === "json") JsonView.mount($("#adjv"), A.res);
  }
  const hl = s => esc(s).replace(/(&quot;[^&\n]*?&quot;)(\s*:)?|\b(-?\d+\.?\d*(?:e[+-]?\d+)?)\b|\b(true|false|null)\b/g,
    (m, str, colon, num, kw) => str ? (colon ? `<i class="k">${str}</i>${colon}` : `<i class="s">${str}</i>`) : num ? `<i class="n">${num}</i>` : `<i class="${kw === "null" ? "z" : "b"}">${kw}</i>`);
  const fmt = v => v == null ? `<span class="muted">–</span>` : typeof v === "number" ? v.toLocaleString("en-US", { maximumFractionDigits: 2 }) : esc(v);
  function table() {
    const r = A.res;
    if (A.fmt === "company") { const c = r[0] || {}; return `<div class="ad-kv">${Object.entries(c).map(([k, v]) => `<div class="${v == null || v === "" ? "nul" : ""}"><span>${esc(k)}</span><b>${v == null ? "null" : esc(String(v))}</b></div>`).join("")}</div>`; }
    if (A.fmt === "text") return `<div class="ad-meta">${r.count} rows on this page · pageNum ${r.pageNum} · pageSize ${r.pageSize}</div><div class="fin-scroll"><table class="fin-t adt"><thead><tr><th>#</th><th>Page</th><th>Level</th><th>Section (h1 / h2)</th><th style="text-align:left">Text</th></tr></thead><tbody>${r.data.map(d => `<tr><td class="num">${d.text_order}</td><td class="num">${d.file_page_number ?? ""}</td><td>${esc(d.text_level)}</td><td class="muted">${esc(d.h1 || "")}${d.h2 ? " / " + esc(d.h2) : ""}</td><td style="white-space:normal;min-width:420px;font-weight:${d.text_level === "heading" ? 650 : 400}">${esc(d.text)}</td></tr>`).join("")}</tbody></table></div>`;
    const ps = [...new Set(r.items.flatMap(i => Object.keys(i.time_series)))].sort();
    return `<div class="ad-meta">${r.totalCount} metrics · page ${r.pageIndex + 1} of ${r.totalPages} · pageSize ${r.pageSize}</div><div class="fin-scroll"><table class="fin-t"><thead><tr><th>Metric</th><th style="text-align:left">Table / parent</th><th>Unit</th><th>Scale</th>${ps.map(p => `<th class="leaf">${p}</th>`).join("")}</tr></thead>
      <tbody>${r.items.map(i => `<tr><td class="lab" title="${esc(i.metric_id)}">${esc(i.metric_name)}<span class="cp">${esc(i.metric_id)}</span></td><td class="muted">${esc(i.table_id || "")}${i.dim_1_name ? " / " + esc(i.dim_1_name) : ""}</td><td>${esc(i.unit || "")}</td><td class="num muted">${i.base_factor ? "1e" + i.display_power_factor : ""}</td>${ps.map(p => `<td class="num">${fmt(i.time_series[p])}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  }
  async function send() {
    if (A.busy) return; A.busy = true; A.err = null; drawReq(); const t0 = performance.now();
    try {
      const r = await fetch(url(), A.fmt === "company" ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body()) });
      const txt = await r.text(); A.ms = Math.round(performance.now() - t0); A.size = new Blob([txt]).size;
      if (!r.ok) { let m = r.statusText; try { m = JSON.parse(txt).detail || m; } catch { } throw new Error(`${r.status}: ${m}`); }
      A.res = JSON.parse(txt);
    } catch (e) { A.res = null; A.err = e.message; }
    A.busy = false; drawReq(); drawRes();
  }
  function drawInspect() {
    $("#adreq").innerHTML = `<div class="ad-line"><b>Inspect any JSON</b><span class="muted">Paste it or open a file: it is checked, repaired where safe, and shown as a searchable tree.</span><span class="grow"></span>
        <button class="btn sm" data-ins="open">${icon("upload")}Open file…</button><input id="insfile" type="file" accept=".json,.txt,application/json,text/plain" hidden></div>
      <textarea id="instext" class="ad-ta" spellcheck="false" placeholder='{"paste": "JSON here"}'>${esc(A.ins)}</textarea>
      <div class="ad-line"><button class="btn primary" data-ins="parse">${icon("arrow")}Parse &amp; view</button><span class="muted">Tolerates comments, trailing commas and NaN. Errors show the line and column.</span></div>`;
    $("#insfile").onchange = async e => { const f = e.target.files[0]; if (!f) return; A.ins = await f.text(); $("#instext").value = A.ins; runInspect(); };
    $("#adres").innerHTML = `<div class="ad-hint">${icon("arrow")}<div><b>Nothing parsed yet</b><div class="muted">The tree appears here.</div></div></div>`;
    if (A.ins.trim()) runInspect();
  }
  function runInspect() {
    const el = $("#adres"), t0 = performance.now(), r = JsonView.parse(A.ins);
    if (!r.ok) { const e = r.error; el.innerHTML = `<div class="jv-err"><div class="vmsg warn">${icon("alert")}<span><b>Not valid JSON</b> — ${esc(e.message)}${e.line ? ` <span class="muted">(line ${e.line}, column ${e.col})</span>` : ""}</span></div>${e.context ? `<pre class="ad-code">${esc(e.context)}</pre>` : ""}</div>`; return; }
    const v = r.value, kind = Array.isArray(v) ? `array of ${v.length}` : v && typeof v === "object" ? `object with ${Object.keys(v).length} keys` : typeof v;
    el.innerHTML = `<div class="ad-status"><span class="ad-ok">Valid</span><span>${kind}</span><span>${(new Blob([A.ins]).size / 1024).toFixed(1)} KB</span><span>${Math.round(performance.now() - t0)} ms</span>${r.repaired.length ? `<span class="chip warn" title="The input was not strict JSON; these were fixed to read it">${icon("alert")}repaired: ${esc(r.repaired.join(", "))}</span>` : ""}<span class="grow"></span>
      <button class="btn sm" data-ins="fmt" title="Rewrite the box above as clean, indented JSON">Tidy the text</button></div><div class="ad-out"><div class="jv-host" id="adjv"></div></div>`;
    JsonView.mount($("#adjv"), v);
  }
  function onChange(e) { if (e.target.tagName === "SELECT" && e.target.dataset.rq) { A.req[e.target.dataset.rq] = e.target.value; drawReq(); } }
  async function onClick(e) {
    const g = a => e.target.closest(`[${a}]`)?.getAttribute(a);
    const co = g("data-co"), fm = g("data-fmt"), vw = g("data-view"), act = g("data-act");
    if (co) { A.co = co; A.res = null; A.err = null; drawList(); return draw(); }
    if (fm) { A.fmt = fm; A.res = null; A.err = null; return draw(); }
    if (vw) { A.view = vw; return drawRes(); }
    if (e.target.closest("[data-send]")) return send();
    const ex = g("data-ex");
    if (ex) {
      const id = slug(A.co), gr = A.req.granularity ? `granularity=${A.req.granularity}` : "";
      if (ex === "every") location.href = "/api/v1/export.zip" + (gr ? "?" + gr : "");
      else if (ex === "all3") location.href = `/api/v1/export/${id}.zip` + (gr ? "?" + gr : "");
      else { const q = [gr, A.fmt === "metrics" && A.req.metricIds.trim() ? "metricIds=" + encodeURIComponent(A.req.metricIds.trim()) : ""].filter(Boolean).join("&"); location.href = `/api/v1/export/${id}/${A.fmt === "text" ? "text-blocks" : A.fmt}.json` + (q ? "?" + q : ""); }
      return;
    }
    const ins = g("data-ins");
    if (ins === "open") return $("#insfile").click();
    if (ins === "parse") return runInspect();
    if (ins === "fmt") { const r = JsonView.parse(A.ins); if (r.ok) { A.ins = JSON.stringify(r.value, null, 2); $("#instext").value = A.ins; toast("Text tidied", "ok"); } return; }
    if (act === "copy") { try { await navigator.clipboard.writeText(JSON.stringify(A.res, null, 2)); toast("Copied", "ok"); } catch { toast("Copy failed", "err"); } }
    if (act === "dl") { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([JSON.stringify(A.res, null, 2)], { type: "application/json" })); a.download = `${slug(A.co)}-${A.fmt}.json`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000); }
  }
  return { mount };
})();
