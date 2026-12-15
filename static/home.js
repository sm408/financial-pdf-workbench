"use strict";
/* Home: how the library is doing at a glance, and where to look next. */
const Home = (() => {
  const greet = () => { const h = new Date().getHours(); return h < 5 ? "Working late" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"; };
  const pct = v => v == null ? "–" : Math.round(v * 100) + "%";
  const NAME = { balance_sheet: "Balance sheets", income_statement: "Income statements", comprehensive_income: "Comprehensive income", cash_flow: "Cash flows", equity_statement: "Equity statements" };
  async function mount(el) {
    el.innerHTML = `<div class="home"><div class="center"><div class="empty">${icon("loader")}<div>Loading…</div></div></div></div>`;
    let d; try { d = await api("/api/dashboard"); } catch (e) { el.innerHTML = `<div class="home"><div class="vmsg warn">${icon("alert")}<span>${esc(e.message)}</span></div></div>`; return; }
    const D = d.documents, S_ = d.statements, cat = d.catalog || {};
    const kpi = (n, l, s = "", cls = "", ic = "table") => `<div class="kpi ${cls}"><div class="ki">${icon(ic)}</div><div class="kn">${n}</div><div class="kl">${l}</div>${s ? `<div class="ks">${s}</div>` : ""}</div>`;
    el.innerHTML = `<div class="home">
      <div class="hero"><div class="hero-l"><h1>${greet()}.</h1><p>${D.n ? `${D.n} report${D.n === 1 ? "" : "s"} across ${d.entities} compan${d.entities === 1 ? "y" : "ies"}. ${S_.failed ? `${S_.failed} check${S_.failed === 1 ? "" : "s"} could use a look.` : "Every statement check is passing."}` : "Add a PDF or fetch a company's reports to get started."}</p>
          <div class="acts row" style="justify-content:flex-start"><button class="btn primary" data-h="library">${icon("upload")}Open library</button><button class="btn" data-h="pipeline">${icon("download")}Fetch reports</button><button class="btn" data-h="palette">${icon("search")}Search everything <kbd>Ctrl K</kbd></button></div></div>
        <div class="ring ${S_.failed ? "warn" : ""}" style="--v:${Math.round((S_.score || 0) * 100)}"><b>${pct(S_.score)}</b><small>validated</small></div></div>
      <div class="kpis">
        ${kpi(D.n || 0, "Documents", `${D.done || 0} parsed${D.active ? ` · ${D.active} in progress` : ""}${D.errors ? ` · ${D.errors} failed` : ""}`, "", "file")}
        ${kpi(d.entities, "Companies", "merged across years in Entities", "", "building")}
        ${kpi(S_.n || 0, "Statements", "balance sheet, income, cash flow, equity", "", "layers")}
        ${kpi(pct(S_.score), "Validation score", `${S_.passed || 0} checks passed · ${S_.failed || 0} flagged`, S_.failed ? "warn" : "ok", "shield")}
        ${kpi(Object.values(cat).reduce((a, b) => a + b, 0), "Pipeline reports", Object.entries(cat).map(([k, v]) => `${v} ${k}`).join(" · ") || "none yet", "", "download")}
      </div>
      <div class="home-grid">
        <section class="hcard"><h4>Needs a look</h4>${d.weak_tables.length ? d.weak_tables.map(t => `<div class="hrow link" data-open="${esc(t.doc)}" data-table="${esc(t.table_id)}"><b>${esc(t.table_id)}</b><span class="muted">${esc(t.filename)}</span><span class="grow"></span><span class="chip warn">${t.failed} flagged</span></div>`).join("")
          : `<div class="vmsg ok">${icon("check")}<span>No statement has a failing check.</span></div>`}</section>
        <section class="hcard"><h4>Quality by statement</h4>${d.by_statement.map(s => `<div class="hrow"><span>${esc(NAME[s.statement] || s.statement)}</span><span class="grow"></span><span class="muted">${s.n}</span><div class="hbar"><i style="width:${Math.round((s.score || 0) * 100)}%"></i></div><b>${pct(s.score)}</b></div>`).join("") || `<div class="muted">Nothing parsed yet.</div>`}</section>
        <section class="hcard wide"><h4>Recent documents</h4>${d.recent.map(r => `<div class="hrow link" data-open="${esc(r.id)}"><span class="ic ${r.status}">${icon(r.status === "done" ? "check" : r.status === "error" ? "alert" : "clock")}</span><b>${esc(r.filename)}</b><span class="muted">${esc(r.entity || "")}${r.fiscal_year ? " · FY" + r.fiscal_year : ""}</span><span class="grow"></span><span class="muted">${r.pages || 0} pages · ${r.tables || 0} tables</span></div>`).join("") || `<div class="muted">No documents yet — add PDFs in the Library.</div>`}</section>
      </div></div>`;
    el.onclick = ev => {
      if (ev.target.closest('[data-h="palette"]')) return Palette.open();
      const h = ev.target.closest("[data-h]")?.dataset.h; if (h === "library" || h === "pipeline") return go(h);
      const row = ev.target.closest("[data-open]"); if (row) openRow(row.dataset.open, row.dataset.table, null);
    };
  }
  return { mount };
})();
