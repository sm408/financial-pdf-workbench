"use strict";
/* Review view: every scored region of a document, filterable / searchable / sortable by parse confidence,
   so the weakest spots can be checked and fixed first. Click a row to jump to it in the Page view. */
const Review = (() => {
  const R = store.get("review", { q: "", kind: "", band: "", sort: "conf", desc: false });
  const KINDS = [["", "All types"], ["table", "Tables"], ["heading", "Headings"], ["text", "Text"], ["header_footer", "Headers/footers"]];
  const BANDS = [["", "Any confidence"], ["low", "Low (< 60%)"], ["mid", "Medium (60–80%)"], ["high", "High (≥ 80%)"]];
  const SORTS = [["conf", "Lowest confidence first"], ["page", "Page order"], ["kind", "Type"]];
  let root, doc;
  const sel = (id, opts, v) => `<select id="${id}">${opts.map(([k, n]) => `<option value="${k}" ${k === v ? "selected" : ""}>${n}</option>`).join("")}</select>`;

  async function mount(el, d) {
    root = el; doc = d;
    root.innerHTML = `<div class="rv-bar"><div class="search" style="min-width:220px"><span class="ic muted">${icon("search")}</span><input id="rq" placeholder="Search text, labels, reasons" value="${esc(R.q)}"></div>
      ${sel("rkind", KINDS, R.kind)}${sel("rband", BANDS, R.band)}${sel("rsort", SORTS, R.sort)}
      <label class="muted"><input type="checkbox" id="rdesc" ${R.desc ? "checked" : ""}> Reverse</label><span class="grow"></span><span class="muted" id="rcount"></span></div>
      <div class="rv-pages" id="rpages"></div><div class="rv-list" id="rlist"><div class="muted" style="padding:16px">Loading…</div></div>`;
    const upd = (k, v) => { R[k] = v; store.set("review", R); load(); };
    let t; $("#rq").oninput = e => { clearTimeout(t); t = setTimeout(() => upd("q", e.target.value.trim()), 250); };
    $("#rkind").onchange = e => upd("kind", e.target.value); $("#rband").onchange = e => upd("band", e.target.value);
    $("#rsort").onchange = e => upd("sort", e.target.value); $("#rdesc").onchange = e => upd("desc", e.target.checked);
    $("#rlist").onclick = e => { const r = e.target.closest("[data-rv]"); if (r) jump(r.dataset.page, r.dataset.rv); };
    $("#rpages").onclick = e => { const b = e.target.closest("[data-pg]"); if (b) jump(b.dataset.pg, null); };
    load();
  }
  async function load() {
    const qs = new URLSearchParams({ q: R.q, kind: R.kind, band: R.band, sort: R.sort, desc: R.desc, limit: 1000 });
    let d; try { d = await api(`/api/docs/${doc.id}/review?${qs}`); } catch (e) { $("#rlist").innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
    const weak = d.pages.filter(p => p.band === "low");
    $("#rcount").textContent = `${d.total} region${d.total === 1 ? "" : "s"}${d.confidence != null ? ` · overall ${Math.round(d.confidence * 100)}%` : ""}`;
    $("#rpages").innerHTML = weak.length ? `<span class="muted">Pages to review:</span> ${weak.map(p => `<button class="chip cf-btn ${p.band}" data-pg="${p.page}">p${p.page} · ${Math.round(p.conf * 100)}%</button>`).join("")}` : `<span class="muted">No page is below 60% confidence.</span>`;
    $("#rlist").innerHTML = d.items.length ? `<table class="rv"><thead><tr><th style="width:70px">Conf.</th><th style="width:60px">Page</th><th style="width:110px">Type</th><th>Content</th><th style="width:34%">Why</th></tr></thead><tbody>${d.items.map(i =>
      `<tr data-rv="${i.page}-${i.id}" data-page="${i.page}"><td>${cfChip(i.conf)}</td><td>${i.page}</td><td><span class="tag ${i.kind}">${i.kind.replace("_", "/")}</span></td><td class="pv">${esc(i.preview)}</td><td class="muted">${esc(i.why.join("; "))}</td></tr>`).join("")}</tbody></table>`
      : `<div class="empty">${icon("check")}<div><b>Nothing matches</b></div><div>Change the filters above.</div></div>`;
  }
  function jump(page, key) {
    S.view = "parsed"; renderDoc();
    setTimeout(() => { $("#pg" + page)?.scrollIntoView({ block: "start" }); const b = key && $("#b" + key); if (b) { b.scrollIntoView({ block: "center" }); b.classList.add("flash"); setTimeout(() => b.classList.remove("flash"), 2200); } }, 60);
  }
  return { mount };
})();
