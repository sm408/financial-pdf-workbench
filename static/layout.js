"use strict";
/* Layout editor: draw the column and row lines of a table on the page image yourself, then re-parse that page with them.
   Blue vertical lines = column boundaries, green horizontal lines = row boundaries (only used once you touch them), dashed box = the table's area. */
const Layout = (() => {
  let L = null, root = null, img = null, svg = null, done = null, docId = null;
  const NS = "http://www.w3.org/2000/svg";

  async function open(id, page, pages, onDone) {
    docId = id; done = onDone;
    root = document.createElement("div"); root.className = "lay";
    root.innerHTML = `<div class="lay-bar"><b>Layout · page <span id="lpg">${page}</span></b>
      <select id="ltab" title="Table on this page"></select>
      <span class="grow"></span>
      <button class="btn sm" data-t="move" id="tmove">Move lines</button><button class="btn sm" data-t="col">+ Column line</button><button class="btn sm" data-t="row">+ Row line</button><button class="btn sm" data-t="region">Draw table area</button>
      <button class="btn sm" id="lguess" title="Detect the lines again from the white gaps">Detect lines</button>
      <button class="btn sm danger" id="ldel" title="Turn this table into ordinary text">Remove table</button>
      <button class="btn sm" id="lreset" title="Forget my drawing for this page and detect it automatically">Reset page</button>
      <button class="btn sm primary" id="lok">Apply &amp; re-parse page</button><button class="btn sm" id="lcancel">Close</button></div>
      <div class="lay-hint">Drag a line to move it · pick “+ Column line” / “+ Row line” and click the page to add one · double-click a line to delete it · “Draw table area” drags a new box (also for tables the parser missed). Row lines are only used if you change them; otherwise rows follow the printed lines.</div>
      <div class="lay-body"><div class="lay-wrap" id="lwrap"><div class="empty">${icon("loader")}</div></div></div>`;
    document.body.appendChild(root);
    root.onclick = ev => {
      const b = ev.target.closest("button"); if (!b) return;
      if (b.dataset.t) { tool = b.dataset.t; markTool(); }
      if (b.id === "lcancel") close();
      if (b.id === "lguess") guess();
      if (b.id === "ldel") remove();
      if (b.id === "lreset") reset();
      if (b.id === "lok") apply();
    };
    root.onkeydown = ev => { if (ev.key === "Escape") close(); };
    await load(page);
  }
  let tool = "move", cur = 0, rowsTouched = false;
  const markTool = () => $$("[data-t]", root).forEach(b => b.classList.toggle("on", b.dataset.t === tool));
  const close = () => { root?.remove(); root = null; };

  async function load(page) {
    try { L = await api(`/api/docs/${docId}/layout/${page}`); } catch (e) { toast(e.message, "err"); return close(); }
    cur = 0; rowsTouched = false; tool = "move";
    $("#ltab", root).innerHTML = L.tables.map((t, i) => `<option value="${i}">${i + 1}. ${esc(t.title || t.first || "table")}${t.manual ? " ✎" : ""}</option>`).join("") || `<option value="-1">no table detected — draw an area</option>`;
    $("#ltab", root).onchange = e => { cur = +e.target.value; rowsTouched = L.tables[cur]?.manual && L.tables[cur].rows.length > 0; draw(); };
    rowsTouched = !!(L.tables[0]?.manual && L.tables[0].rows.length);
    const w = $("#lwrap", root); w.innerHTML = `<img alt="page ${page}" src="/api/docs/${docId}/page/${page}.png?zoom=2.2"><svg></svg>`;
    img = $("img", w); svg = $("svg", w);
    img.onload = () => draw(); if (img.complete) draw();
    new ResizeObserver(() => draw()).observe(img);          // a scrollbar or window resize changes the image size: redraw at the new scale
    svg.onpointerdown = down; svg.ondblclick = dbl; markTool();
  }
  const k = () => img.clientWidth / L.width;
  const el = (name, attrs) => { const e = document.createElementNS(NS, name); for (const [a, v] of Object.entries(attrs)) e.setAttribute(a, v); return e; };
  function draw() {
    if (!svg || !L) return; svg.innerHTML = ""; const s = k();
    // the overlay must be exactly the image's box: size it from the image (not from the wrapper, which a grid may stretch) and never letterbox
    svg.style.width = img.clientWidth + "px"; svg.style.height = img.clientHeight + "px";
    svg.setAttribute("viewBox", `0 0 ${img.clientWidth} ${img.clientHeight}`); svg.setAttribute("preserveAspectRatio", "none");
    for (const d of L.deleted || []) svg.appendChild(el("rect", { class: "bx", x: d[0] * s, y: d[1] * s, width: (d[2] - d[0]) * s, height: (d[3] - d[1]) * s, style: "fill:rgba(240,101,101,.15);stroke:#f06565" }));
    L.tables.forEach((t, i) => {
      const [x0, y0, x1, y1] = t.bbox, on = i === cur; if (!on) { svg.appendChild(el("rect", { class: "bx", x: x0 * s, y: y0 * s, width: (x1 - x0) * s, height: (y1 - y0) * s, opacity: .35 })); return; }
      svg.appendChild(el("rect", { class: "bx", x: x0 * s, y: y0 * s, width: (x1 - x0) * s, height: (y1 - y0) * s }));
      t.cols.forEach((x, j) => line("vc", "v", i, j, x * s, y0 * s, x * s, y1 * s));
      t.rows.forEach((y, j) => line("hr", "h", i, j, x0 * s, y * s, x1 * s, y * s, rowsTouched ? 1 : .35));
    });
  }
  function line(cls, dir, ti, j, x1, y1, x2, y2, op = 1) {
    const g = el("g", { "data-d": dir, "data-j": j, opacity: op });
    g.appendChild(el("line", { class: `ln ${cls} ${dir === "h" ? "lnr" : ""}`, x1, y1, x2, y2 })); g.appendChild(el("line", { class: `hit ${dir === "h" ? "lnr" : ""}`, x1, y1, x2, y2, style: `cursor:${dir === "v" ? "ew-resize" : "ns-resize"}` }));
    svg.appendChild(g);
  }
  const pt = e => { const r = svg.getBoundingClientRect(); return [(e.clientX - r.left) / k(), (e.clientY - r.top) / k()]; };
  function down(e) {
    const t = L.tables[cur], [x, y] = pt(e), g = e.target.closest("g[data-d]");
    if (tool === "col" && t) { t.cols.push(Math.round(x * 10) / 10); t.cols.sort((a, b) => a - b); return draw(); }
    if (tool === "row" && t) { rowsTouched = true; t.rows.push(Math.round(y * 10) / 10); t.rows.sort((a, b) => a - b); return draw(); }
    if (tool === "region") {
      const box = el("rect", { class: "bx", x: x * k(), y: y * k(), width: 0, height: 0 }); svg.appendChild(box); const x0 = x, y0 = y;
      const mv = ev => { const [a, b] = pt(ev); box.setAttribute("x", Math.min(a, x0) * k()); box.setAttribute("y", Math.min(b, y0) * k()); box.setAttribute("width", Math.abs(a - x0) * k()); box.setAttribute("height", Math.abs(b - y0) * k()); };
      const up = ev => { svg.removeEventListener("pointermove", mv); svg.removeEventListener("pointerup", up); const [a, b] = pt(ev);
        if (Math.abs(a - x0) < 30 || Math.abs(b - y0) < 20) return draw();
        const bb = [Math.min(a, x0), Math.min(b, y0), Math.max(a, x0), Math.max(b, y0)].map(v => Math.round(v * 10) / 10);
        if (t) { t.bbox = bb; t.cols = t.cols.filter(c => c > bb[0] && c < bb[2]); t.rows = t.rows.filter(r => r > bb[1] && r < bb[3]); }
        else { L.tables.push({ index: 0, bbox: bb, cols: [], rows: [], manual: true, title: "new table" }); cur = 0; $("#ltab", root).innerHTML = `<option value="0">1. new table</option>`; }
        guess(true); };
      svg.addEventListener("pointermove", mv); svg.addEventListener("pointerup", up); return;
    }
    if (g && t) {
      const j = +g.dataset.j, v = g.dataset.d === "v", arr = v ? t.cols : t.rows; if (!v) rowsTouched = true;
      const mv = ev => { const [a, b] = pt(ev); arr[j] = Math.round((v ? a : b) * 10) / 10; draw(); };
      const up = () => { svg.removeEventListener("pointermove", mv); svg.removeEventListener("pointerup", up); arr.sort((p, q) => p - q); draw(); };
      svg.addEventListener("pointermove", mv); svg.addEventListener("pointerup", up);
    }
  }
  function dbl(e) {
    const g = e.target.closest("g[data-d]"), t = L.tables[cur]; if (!g || !t) return;
    const v = g.dataset.d === "v"; (v ? t.cols : t.rows).splice(+g.dataset.j, 1); if (!v) rowsTouched = true; draw();
  }
  async function guess(keepBox) {
    const t = L.tables[cur]; if (!t) return;
    try { const r = await post(`/api/docs/${docId}/layout/${L.page}/guess`, { bbox: t.bbox }); t.cols = r.cols; t.rows = r.rows; rowsTouched = false; } catch (e) { toast(e.message, "err"); }
    draw();
  }
  function remove() {
    const t = L.tables[cur]; if (!t) return;
    save([{ bbox: t.bbox, delete: true }], "Table removed — its words are plain text now");
  }
  async function reset() {
    try { await api(`/api/docs/${docId}/layout/${L.page}`, { method: "DELETE" }); toast("Page detected automatically again", "ok"); await done?.(); await load(L.page); } catch (e) { toast(e.message, "err"); }
  }
  function apply() {
    const t = L.tables[cur]; if (!t) return toast("Draw a table area first", "err");
    save([{ bbox: t.bbox, cols: t.cols, rows: rowsTouched ? t.rows : null }], "Page re-parsed with your lines");
  }
  async function save(tables, msg) {
    try { await api(`/api/docs/${docId}/layout/${L.page}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ tables }) }); toast(msg, "ok"); await done?.(); close(); }
    catch (e) { toast(e.message, "err"); }
  }
  return { open };
})();
