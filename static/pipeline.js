"use strict";
/* Pipeline page: type a ticker -> find the company's public reports -> download what is missing -> parse -> they appear under Entities. */
const Pipeline = (() => {
  let P = { entity: "", cat: [], cov: null, jobs: [], settings: null, root: null, timer: null, kinds: new Set(["annual", "interim", "earnings-release", "proxy"]), sources: new Set(["sec"]), q: "", years: 5, site: "" };
  const KIND = { annual: "Annual reports", interim: "Quarterly / interim", "earnings-release": "Earnings releases", proxy: "Shareholder meetings (proxy / AGM)", presentation: "Presentations", sustainability: "Sustainability", other: "Other" };
  const STATE = { parsed: ["ok", "Parsed"], parsing: ["run", "Parsing"], queued: ["run", "Queued"], downloaded: ["run", "Downloaded"], downloading: ["run", "Downloading"], found: ["", "Found"], failed: ["bad", "Failed"], locked: ["bad", "Locked"] };
  const pill = s => { const [c, t] = STATE[s] || ["", s]; return `<span class="st-pill ${c}">${t}</span>`; };

  async function mount(el) {
    P.root = el; el.onclick = onClick; el.onchange = onChange; el.oninput = e => { if (e.target.id === "pq") P.q = e.target.value; if (e.target.id === "psite") P.site = e.target.value; };
    P.settings = await api("/api/settings").catch(() => ({ sec_ready: false, sec_user_agent: "" }));
    draw(); await refresh(); clearInterval(P.timer); P.timer = setInterval(() => document.querySelector('.app')?.dataset.page === "pipeline" && refresh(true), 2500);
  }
  async function refresh(quiet) {
    try {
      P.jobs = await api("/api/pipeline/jobs?limit=6");
      if (P.entity) { [P.cat, P.cov] = await Promise.all([api(`/api/pipeline/catalog?entity=${encodeURIComponent(P.entity)}`), api(`/api/pipeline/coverage?entity=${encodeURIComponent(P.entity)}`)]); }
      drawResults();
    } catch (e) { if (!quiet) toast(e.message, "err"); }
  }
  function draw() {
    const s = P.settings;
    P.root.innerHTML = `<div class="pl"><div class="pl-hero"><h1>Reports, fetched for you.</h1><p>Type a ticker. We find the public filings, download what is missing, parse them and merge them into the company's master tables.</p>
        <div class="steps"><span class="step on"><i>1</i>Find</span><span class="step ${P.cat.length ? "on" : ""}"><i>2</i>Download</span><span class="step ${P.cat.some(c => c.state === "parsed") ? "on" : ""}"><i>3</i>Parse</span><span class="step"><i>4</i>Entities</span></div></div>
      <div class="pl-card"><h3>${icon("search")}Find reports</h3>
        <div class="pl-row"><input id="pq" placeholder="Ticker or company — e.g. TSLA, Apple, Microsoft" value="${esc(P.q)}" style="flex:1;min-width:260px"><label class="muted">Years back <input id="pyears" type="number" min="1" max="15" value="${P.years}" style="width:64px"></label></div>
        <div class="pl-row"><span class="muted">What to fetch</span>${Object.entries(KIND).slice(0, 5).map(([k, n]) => `<label class="chk"><input type="checkbox" data-pk="${k}" ${P.kinds.has(k) ? "checked" : ""}>${n}</label>`).join("")}</div>
        <div class="pl-row"><span class="muted">Sources</span><label class="chk"><input type="checkbox" data-ps="sec" ${P.sources.has("sec") ? "checked" : ""}>SEC EDGAR (US filers)</label>
          <label class="chk"><input type="checkbox" data-ps="ir" ${P.sources.has("ir") ? "checked" : ""}>Investor-relations site</label><input id="psite" placeholder="https://investors.example.com" value="${esc(P.site)}" style="flex:1;min-width:240px" ${P.sources.has("ir") ? "" : "disabled"}></div>
        <div class="pl-row"><button class="btn primary" data-pa="sync">${icon("download")}Find &amp; download what's missing</button><button class="btn" data-pa="find">${icon("search")}Only list what exists</button>
          <span class="grow"></span><span class="chip ${s.sec_ready ? "okc" : "warn"}">${icon(s.sec_ready ? "check" : "alert")}SEC contact ${s.sec_ready ? "set" : "needed"}</span><button class="btn sm" data-pa="settings">Settings</button></div>
        <div class="muted" style="font-size:12px">Downloads go to the “Pipeline” workspace, are parsed automatically, and merge into the company's master tables (Entities page). Be polite: this fetches one report at a time.</div></div>
      <div id="pjobs"></div><div id="presults"></div></div>`;
    drawResults();
  }
  function drawResults() {
    if (!$("#pjobs")) return;
    const run = P.jobs.filter(j => j.status === "running"), last = P.jobs[0];
    $("#pjobs").innerHTML = P.jobs.length ? `<div class="pl-card slim">${P.jobs.slice(0, 3).map(j => `<div class="pl-job"><b>${esc(j.ticker)}</b> ${j.status === "running" ? icon("loader") : j.status === "done" ? icon("check") : icon("alert")}
        <span>${esc(j.step || j.status)}</span><span class="muted">found ${j.found} · downloaded ${j.downloaded}${j.failed ? ` · ${j.failed} failed` : ""}</span>${j.status === "needs-contact" ? `<button class="btn sm" data-pa="settings">Add contact</button>` : ""}
        ${j.status === "done" || j.status === "failed" ? `<button class="btn sm" data-pe="${esc(j.ticker)}">View</button>` : ""}</div>`).join("")}</div>` : "";
    const cov = P.cov, cat = P.cat;
    $("#presults").innerHTML = P.entity ? `<div class="pl-card"><div class="pl-row"><h3 style="margin:0">${esc(P.entity)}</h3><span class="muted">${cat.length} report${cat.length === 1 ? "" : "s"} in the catalog · ${cat.filter(c => c.state === "parsed").length} parsed</span><span class="grow"></span>
        <button class="btn sm" data-pa="entity">${icon("layers")}Open in Entities</button></div>
      ${cov && cov.years.length ? `<div class="cov"><table><thead><tr><th>FY</th>${cov.kinds.map(k => `<th>${esc((KIND[k] || k).split(" (")[0])}</th>`).join("")}</tr></thead><tbody>${cov.years.map(y => `<tr><th>${y}</th>${cov.kinds.map(k => { const c = cov.cells[`${y}|${k}`]; return `<td>${c ? `${pill(c.state)}${c.count > 1 ? `<em>×${c.count}</em>` : ""}` : `<span class="muted">–</span>`}</td>`; }).join("")}</tr>`).join("")}</tbody></table></div>` : ""}
      <table class="qt"><thead><tr><th>Type</th><th>FY</th><th>Report</th><th>Source</th><th>Status</th><th></th></tr></thead><tbody>${cat.map(c => `<tr><td>${esc(c.kind)}</td><td>${c.fiscal_year ?? "–"}</td><td><a href="${esc(c.url)}" target="_blank" rel="noopener" style="color:inherit">${esc(c.title || c.url)}</a>${c.error ? `<div class="muted" style="font-size:11.5px">${esc(c.error)}</div>` : ""}</td>
        <td class="muted">${esc(c.source)}</td><td>${pill(c.state)}</td><td style="text-align:right;white-space:nowrap">
        ${c.doc_id ? `<button class="ib" data-po="${c.doc_id}" title="Open in the Library">${icon("file")}</button>` : `<button class="ib" data-pd="${c.id}" title="Download &amp; parse">${icon("download")}</button>`}<button class="ib danger" data-pr="${c.id}" title="Remove from catalog">${icon("x")}</button></td></tr>`).join("")}</tbody></table>
      <div class="pl-row" style="margin-top:12px"><input id="purl" placeholder="Add a report by link (PDF URL)" style="flex:1"><button class="btn sm" data-pa="addurl">${icon("plus")}Add link</button></div></div>` : "";
  }
  async function onChange(e) {
    const pk = e.target.dataset.pk, ps = e.target.dataset.ps;
    if (pk) e.target.checked ? P.kinds.add(pk) : P.kinds.delete(pk);
    if (ps) { e.target.checked ? P.sources.add(ps) : P.sources.delete(ps); $("#psite").disabled = !P.sources.has("ir"); }
    if (e.target.id === "pyears") P.years = +e.target.value || 5;
  }
  async function settings() {
    const f = await formModal({ title: "SEC contact", text: "SEC requires automated clients to identify themselves. Enter your name and a real e-mail; it is stored only in this app's database and sent only to sec.gov.", fields: [{ name: "ua", label: "Name and e-mail", value: P.settings.sec_user_agent || "" }] });
    if (!f) return; try { P.settings = await api("/api/settings", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ sec_user_agent: f.ua }) }); toast("Saved", "ok"); draw(); } catch (e) { toast(e.message, "err"); }
  }
  async function onClick(e) {
    const g = a => e.target.closest(`[${a}]`)?.getAttribute(a), pa = g("data-pa"), pd = g("data-pd"), po = g("data-po"), pr = g("data-pr"), pe = g("data-pe");
    if (pe) { P.entity = pe; return refresh(); }
    if (po) return openDocAnywhere(po);
    if (pd) { await post(`/api/pipeline/catalog/${pd}/download`); toast("Downloading…"); return setTimeout(refresh, 800); }
    if (pr) { await api(`/api/pipeline/catalog/${pr}`, { method: "DELETE" }); return refresh(); }
    if (pa === "settings") return settings();
    if (pa === "entity") { Entities.focus(P.entity); return go("entities"); }
    if (pa === "addurl") { const u = $("#purl").value.trim(); if (!u) return; try { await post("/api/pipeline/add-url", { entity: P.entity, url: u }); $("#purl").value = ""; toast("Added", "ok"); refresh(); } catch (er) { toast(er.message, "err"); } return; }
    if (pa === "sync" || pa === "find") {
      const q = ($("#pq").value || "").trim(); if (!q) return toast("Type a ticker or company name", "err");
      if (P.sources.has("sec") && !P.settings.sec_ready) { toast("SEC needs your contact first", "err"); return settings(); }
      let ticker = q.toUpperCase();
      if (P.sources.has("sec")) { try { const r = await api(`/api/pipeline/resolve?q=${encodeURIComponent(q)}`); ticker = r.ticker; toast(`${r.name} (${r.ticker})`, "ok"); } catch (er) { if (!P.site) return toast(er.message, "err"); } }
      P.entity = ticker;
      try { await post("/api/pipeline/sync", { ticker, years: P.years, kinds: [...P.kinds], sources: [...P.sources], site: P.site || null, download: pa === "sync", max_items: 12 }); refresh(); } catch (er) { toast(er.message, "err"); }
    }
  }
  return { mount, stop: () => clearInterval(P.timer) };
})();
