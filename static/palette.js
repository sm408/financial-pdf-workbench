"use strict";
/* Command palette (Ctrl/Cmd+K): jump to pages, run actions, and search every statement line of every document. */
const Palette = (() => {
  let el, input, list, items = [], idx = 0, t = 0, seq = 0;
  const ACTIONS = () => [
    ["Go to Overview", "table", () => go("home")], ["Go to Library", "file", () => go("library")], ["Go to Entities", "layers", () => go("entities")], ["Go to Pipeline", "download", () => go("pipeline")],
    ["Open PDF Tinkerer", "pencil", () => window.open("/tinkerer", "_blank")], ["Add PDFs", "upload", () => { go("library"); $("#addFiles").click(); }],
    ["Toggle light / dark theme", "moon", () => $("#theme").click()],
  ];
  const fmt = v => { const a = Math.abs(v), s = Number.isInteger(v) ? a.toLocaleString("en-US") : a.toLocaleString("en-US", { maximumFractionDigits: 2 }); return v < 0 ? `(${s})` : s; };
  function build() {
    el = document.createElement("div"); el.className = "pal"; el.hidden = true;
    el.innerHTML = `<div class="pal-card" role="dialog" aria-label="Search"><div class="pal-in">${icon("search")}<input placeholder="Search lines, tables, documents — or type a command" autocomplete="off" spellcheck="false"><kbd>Esc</kbd></div><div class="pal-list"></div></div>`;
    document.body.appendChild(el); input = $("input", el); list = $(".pal-list", el);
    el.onmousedown = e => { if (e.target === el) close(); };
    input.oninput = () => { clearTimeout(t); t = setTimeout(query, 130); };
    input.onkeydown = e => {
      if (e.key === "Escape") return close();
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); idx = (idx + (e.key === "ArrowDown" ? 1 : -1) + items.length) % Math.max(1, items.length); mark(); }
      if (e.key === "Enter" && items[idx]) { const it = items[idx]; close(); it.run(); }
    };
    list.onclick = e => { const r = e.target.closest("[data-i]"); if (r) { const it = items[+r.dataset.i]; close(); it.run(); } };
  }
  const mark = () => { $$(".pal-item", list).forEach((n, i) => n.classList.toggle("on", i === idx)); $(".pal-item.on", list)?.scrollIntoView({ block: "nearest" }); };
  function draw(groups) {
    items = []; let html = "";
    for (const [title, rows] of groups) {
      if (!rows.length) continue; html += `<div class="pal-g">${esc(title)}</div>`;
      for (const r of rows) { html += `<div class="pal-item" data-i="${items.length}">${icon(r.icon)}<div class="pt"><div>${r.html}</div>${r.sub ? `<div class="muted">${r.sub}</div>` : ""}</div>${r.right ? `<div class="pr">${r.right}</div>` : ""}</div>`; items.push(r); }
    }
    list.innerHTML = html || `<div class="empty-s" style="padding:18px">Nothing found.</div>`; idx = 0; mark();
  }
  async function query() {
    const q = input.value.trim(), my = ++seq, low = q.toLowerCase();
    const acts = ACTIONS().filter(a => !low || a[0].toLowerCase().includes(low)).map(a => ({ icon: a[1], html: esc(a[0]), run: a[2] }));
    draw([["Actions", acts]]);
    if (!q) return;
    let r; try { r = await api(`/api/search?q=${encodeURIComponent(q)}&limit=25`); } catch { return; }
    if (my !== seq) return;
    const lines = r.rows.map(x => { const first = Object.entries(x.values)[0]; return { icon: "table", html: `${esc(x.label)}${x.label_alt ? ` <span class="muted">/ ${esc(x.label_alt)}</span>` : ""}`,
      sub: `${esc(x.table_id)} · p${x.page || "?"} · ${esc(x.entity || x.filename)}${x.fiscal_year ? " FY" + x.fiscal_year : ""}`, right: first ? `<span class="num">${fmt(first[1])}</span> <span class="muted">${esc(first[0])}</span>` : "", run: () => openRow(x.doc, x.table_id, x.row_id) }; });
    const tabs = r.tables.map(x => ({ icon: "layers", html: esc(x.table_id), sub: `${esc(x.title || "")} · ${esc(x.filename)}`, run: () => openRow(x.doc, x.table_id, null) }));
    const docs = r.documents.map(x => ({ icon: "file", html: esc(x.filename), sub: `${esc(x.entity || "")}${x.fiscal_year ? " · FY" + x.fiscal_year : ""} · ${esc(x.status)}`, run: () => openRow(x.id, null, null) }));
    draw([["Lines", lines], ["Tables", tabs], ["Documents", docs], ["Actions", acts]]);
  }
  function open() { if (!el) build(); el.hidden = false; input.value = ""; input.focus(); query(); }
  function close() { if (el) el.hidden = true; }
  document.addEventListener("keydown", e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); el && !el.hidden ? close() : open(); }
  });
  return { open, close };
})();
