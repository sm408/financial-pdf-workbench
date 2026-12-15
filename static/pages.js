"use strict";
/* Page organiser: reorder / rotate / delete / duplicate / insert blank pages, sort presets, clean-up options,
   then Save (overwrite, previous version kept), Save as (new document) or Download. Edits happen client-side as a page list and are
   applied by the server in one "assemble" operation (pdftools). */
const Pages = (() => {
  const cfg = { filename: () => "document.pdf", afterSave: async () => {} };   // the host page supplies these
  let P = fresh(null);
  function fresh(id) { return { id, pages: [], sel: new Set(), last: null, undo: [], redo: [], fin: {}, n: 0, orig: "", root: null, versions: null, busy: false }; }
  const uid = () => "k" + (++P.n);
  const snap = () => JSON.stringify(P.pages);
  const dirty = () => P.pages.length && (snap() !== P.orig || Object.values(P.fin).some(Boolean));
  const history = () => { P.undo.push(snap()); if (P.undo.length > 60) P.undo.shift(); P.redo = []; };
  const order = () => P.pages.map(p => p.key);
  const picked = () => P.pages.filter(p => P.sel.has(p.key));

  async function mount(el, d) {
    P.root = el;
    if (P.id !== d.id) {
      P = fresh(d.id); P.root = el;
      el.innerHTML = `<div class="center"><div class="empty">${icon("loader")}<div>Loading pages…</div></div></div>`;
      try {
        const info = await api(`/api/docs/${d.id}/pages`);
        P.pages = info.map(i => ({ key: uid(), src: i.n, rot: 0, blank: false, w: i.w, h: i.h, number: i.number, isBlank: i.blank }));
        P.orig = snap();
      } catch (e) { el.innerHTML = `<div class="center"><div class="empty">${icon("alert")}<div>${esc(e.message)}</div></div></div>`; P.id = null; return; }
    }
    el.onclick = onClick; el.onchange = onChange; el.ondragstart = onDragStart; el.ondragover = onDragOver; el.ondrop = onDrop; el.ondragend = clearMarks;
    draw();
  }

  function draw() {
    const el = P.root; if (!el || !P.id) return;
    const n = P.pages.length, ns = P.sel.size, btn = (a, ic, t, extra = "") => `<button class="btn sm" data-a="${a}" title="${t}" ${extra}>${icon(ic)}<span class="lbl">${t}</span></button>`;
    el.innerHTML = `<div class="pgo">
      <div class="pgo-bar">
        <div class="grp">${btn("all", "check", "All")}${btn("none", "x", "None")}${btn("odd", "list", "Odd")}${btn("even", "list", "Even")}${btn("blank", "file", "Blank")}</div>
        <div class="grp">${btn("rotl", "retry", "Rotate left", ns ? "" : "disabled")}${btn("rotr", "retry", "Rotate right", ns ? "" : "disabled")}${btn("dup", "copy", "Duplicate", ns ? "" : "disabled")}${btn("ins", "plus", "Insert blank")}${btn("movel", "chev", "Move left", ns ? "" : "disabled")}${btn("mover", "chev", "Move right", ns ? "" : "disabled")}${btn("del", "trash", "Delete", ns ? "" : "disabled")}</div>
        <div class="grp">${btn("undo", "history", "Undo", P.undo.length ? "" : "disabled")}${btn("redo", "retry", "Redo", P.redo.length ? "" : "disabled")}${btn("rev", "list", "Reverse")}
          <select data-sel="sort" title="Sort pages"><option value="">Sort…</option><option value="number">By printed page number</option><option value="duplex">Fix duplex scan order</option><option value="size">By size</option><option value="orientation">Portrait first</option><option value="blank_last">Blank pages last</option></select></div>
        <div class="grp"><span class="muted">Clean up on save:</span>
          <select data-fin="size" title="Make every page the same size"><option value="">Keep sizes</option><option value="A4">Align to A4</option><option value="Letter">Align to Letter</option><option value="first">Match page 1</option></select>
          ${[["autoRotate", "Auto-rotate"], ["deskew", "Deskew scans"], ["crop", "Trim margins"], ["removeBlank", "Drop blanks"]].map(([k, t]) => `<label class="chk"><input type="checkbox" data-fin="${k}" ${P.fin[k] ? "checked" : ""}>${t}</label>`).join("")}</div>
      </div>
      <div class="pgo-grid" id="pgGrid">${P.pages.map((p, i) => card(p, i)).join("")}</div>
      <div class="pgo-foot"><span class="muted">${n} pages${ns ? ` · ${ns} selected` : ""}</span>
        ${dirty() ? `<span class="chip warn">${icon("alert")}Unsaved changes</span>` : `<span class="chip">No changes</span>`}<span class="grow"></span>
        <button class="btn sm" data-a="versions">${icon("history")}Versions</button><button class="btn sm" data-a="reset" ${dirty() ? "" : "disabled"}>Reset</button>
        <button class="btn sm" data-a="download" ${dirty() ? "" : "disabled"}>${icon("download")}Download</button>
        <button class="btn sm" data-a="saveas" ${dirty() ? "" : "disabled"}>${icon("copy")}Save as…</button>
        <button class="btn sm primary" data-a="save" ${dirty() ? "" : "disabled"} title="Replace this document with the edited one (the previous version is kept)">${icon("check")}Save</button></div>
      <div id="pgVers"></div></div>`;
    if (P.versions) drawVersions();
  }

  function card(p, i) {
    const rot = p.rot % 360, side = rot === 90 || rot === 270, sel = P.sel.has(p.key);
    const img = p.blank ? `<div class="blankpg">Blank</div>`
      : `<img loading="lazy" draggable="false" src="/api/docs/${P.id}/page/${p.src}.png?zoom=0.35" style="transform:rotate(${rot}deg)${side ? " scale(.72)" : ""}">`;
    return `<div class="pcard2 ${sel ? "sel" : ""}" draggable="true" data-k="${p.key}"><div class="thumb">${img}</div>
      <div class="meta2"><b>${i + 1}</b>${p.blank ? "" : `<span class="muted">${p.src !== i + 1 ? "was " : ""}p${p.src}</span>`}${p.rot ? `<span class="tag2">↻${rot}°</span>` : ""}${p.isBlank && !p.blank ? `<span class="tag2">blank?</span>` : ""}${p.number != null ? `<span class="muted">#${p.number}</span>` : ""}</div></div>`;
  }

  /* ---- editing ---- */
  function edit(fn) { history(); fn(); draw(); }
  function move(dir) {
    edit(() => {
      const ks = P.pages.map(p => P.sel.has(p.key));
      if (dir < 0) for (let i = 1; i < ks.length; i++) { if (ks[i] && !ks[i - 1]) { [P.pages[i - 1], P.pages[i]] = [P.pages[i], P.pages[i - 1]]; [ks[i - 1], ks[i]] = [ks[i], ks[i - 1]]; } }
      else for (let i = ks.length - 2; i >= 0; i--) { if (ks[i] && !ks[i + 1]) { [P.pages[i + 1], P.pages[i]] = [P.pages[i], P.pages[i + 1]]; [ks[i + 1], ks[i]] = [ks[i], ks[i + 1]]; } }
    });
  }
  function sortBy(how) {
    const pg = P.pages, idx = pg.map((p, i) => i); let ord;
    if (how === "number") {
      if (pg.every(p => p.number == null)) return toast("No printed page numbers were found on these pages", "err");
      let last = 0; const key = pg.map(p => (last = p.number != null ? p.number : last + 0.001)); ord = idx.sort((a, b) => key[a] - key[b] || a - b);
    } else if (how === "duplex") {
      const half = Math.ceil(pg.length / 2), f = idx.slice(0, half), b = idx.slice(half).reverse(); ord = []; f.forEach((x, i) => { ord.push(x); if (i < b.length) ord.push(b[i]); });
    } else if (how === "size") ord = idx.sort((a, b) => pg[a].w * pg[a].h - pg[b].w * pg[b].h || a - b);
    else if (how === "orientation") ord = idx.sort((a, b) => (pg[a].w > pg[a].h) - (pg[b].w > pg[b].h) || a - b);
    else ord = idx.sort((a, b) => (pg[a].isBlank || pg[a].blank) - (pg[b].isBlank || pg[b].blank) || a - b);
    edit(() => { P.pages = ord.map(i => pg[i]); });
  }
  function dropKeys(keys, targetKey, after) {
    edit(() => {
      const moving = P.pages.filter(p => keys.includes(p.key)), rest = P.pages.filter(p => !keys.includes(p.key));
      let at = rest.findIndex(p => p.key === targetKey); if (at < 0) at = rest.length; else if (after) at++;
      P.pages = [...rest.slice(0, at), ...moving, ...rest.slice(at)];
    });
  }

  /* ---- events ---- */
  async function onClick(e) {
    const a = e.target.closest("[data-a]")?.dataset.a, c = e.target.closest(".pcard2");
    if (c && !a) {
      const k = c.dataset.k;
      if (e.shiftKey && P.last) { const ks = order(), [i, j] = [ks.indexOf(P.last), ks.indexOf(k)].sort((x, y) => x - y); ks.slice(i, j + 1).forEach(x => P.sel.add(x)); }
      else if (e.ctrlKey || e.metaKey) P.sel.has(k) ? P.sel.delete(k) : P.sel.add(k);
      else { P.sel = new Set([k]); }
      P.last = k; return draw();
    }
    if (!a) return;
    const n = P.pages.length;
    if (a === "all") { P.sel = new Set(order()); return draw(); }
    if (a === "none") { P.sel = new Set(); return draw(); }
    if (a === "odd" || a === "even") { P.sel = new Set(P.pages.filter((_, i) => (i % 2 === 0) === (a === "odd")).map(p => p.key)); return draw(); }
    if (a === "blank") { P.sel = new Set(P.pages.filter(p => p.blank || p.isBlank).map(p => p.key)); if (!P.sel.size) toast("No blank pages detected"); return draw(); }
    if (a === "rotl" || a === "rotr") return edit(() => picked().forEach(p => p.rot = (p.rot + (a === "rotr" ? 90 : 270)) % 360));
    if (a === "del") { if (picked().length >= n) return toast("A document needs at least one page", "err"); return edit(() => { P.pages = P.pages.filter(p => !P.sel.has(p.key)); P.sel = new Set(); }); }
    if (a === "dup") return edit(() => { const out = []; for (const p of P.pages) { out.push(p); if (P.sel.has(p.key)) out.push({ ...p, key: uid() }); } P.pages = out; });
    if (a === "ins") return edit(() => {
      const at = P.pages.map(p => P.sel.has(p.key)).lastIndexOf(true), ref = P.pages[at >= 0 ? at : n - 1] || { w: 595, h: 842 };
      P.pages.splice(at >= 0 ? at + 1 : n, 0, { key: uid(), src: 0, rot: 0, blank: true, w: ref.w, h: ref.h, number: null, isBlank: true });
    });
    if (a === "movel") return move(-1); if (a === "mover") return move(1);
    if (a === "rev") return edit(() => P.pages.reverse());
    if (a === "undo" && P.undo.length) { P.redo.push(snap()); P.pages = JSON.parse(P.undo.pop()); P.sel = new Set(); return draw(); }
    if (a === "redo" && P.redo.length) { P.undo.push(snap()); P.pages = JSON.parse(P.redo.pop()); P.sel = new Set(); return draw(); }
    if (a === "reset") { P.pages = JSON.parse(P.orig); P.sel = new Set(); P.fin = {}; P.undo = []; P.redo = []; return draw(); }
    if (a === "versions") { if (P.versions) { P.versions = null; return draw(); } P.versions = await api(`/api/docs/${P.id}/versions`).catch(() => []); return draw(); }
    if (a === "restore") return restore(+e.target.closest("[data-v]").dataset.v);
    if (a === "save" || a === "saveas" || a === "download") return save(a);
  }
  function onChange(e) {
    const s = e.target.dataset.sel, f = e.target.dataset.fin;
    if (s === "sort" && e.target.value) { sortBy(e.target.value); }
    if (f) { P.fin[f] = e.target.type === "checkbox" ? e.target.checked : e.target.value; draw(); }
  }
  let dragKeys = [];
  function onDragStart(e) {
    const c = e.target.closest(".pcard2"); if (!c) return;
    if (!P.sel.has(c.dataset.k)) { P.sel = new Set([c.dataset.k]); }
    dragKeys = order().filter(k => P.sel.has(k)); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", "pages");
  }
  function clearMarks() { $$(".pcard2.before,.pcard2.after").forEach(x => x.classList.remove("before", "after")); }
  function onDragOver(e) {
    const c = e.target.closest(".pcard2"); if (!c || !dragKeys.length) return; e.preventDefault(); clearMarks();
    const r = c.getBoundingClientRect(); c.classList.add(e.clientX > r.left + r.width / 2 ? "after" : "before");
  }
  function onDrop(e) {
    const c = e.target.closest(".pcard2"); if (!c || !dragKeys.length) return; e.preventDefault();
    const r = c.getBoundingClientRect(), after = e.clientX > r.left + r.width / 2, k = c.dataset.k; clearMarks();
    if (dragKeys.includes(k)) { dragKeys = []; return; }
    const keys = dragKeys; dragKeys = []; dropKeys(keys, k, after);
  }

  /* ---- saving ---- */
  function ops() {
    const o = [{ op: "assemble", pages: P.pages.map(p => p.blank ? { blank: true, size: [p.w, p.h] } : { page: p.src, rotate: p.rot }) }], f = P.fin;
    if (f.autoRotate) o.push({ op: "auto_rotate" }); if (f.deskew) o.push({ op: "deskew" });
    if (f.crop) o.push({ op: "crop", auto: true }); if (f.removeBlank) o.push({ op: "remove_blank" }); if (f.size) o.push({ op: "normalize", size: f.size });
    return o;
  }
  async function save(mode) {
    if (P.busy) return;
    const stem = cfg.filename(P.id).replace(/\.pdf$/i, "");
    let name, apiMode = mode === "save" ? "save" : mode === "saveas" ? "save_as" : "download";
    if (mode === "save" && !await modal({ title: "Overwrite this document?", text: "The edited PDF replaces this one. The previous version is kept — restore it any time from Versions.", ok: "Overwrite", danger: true })) return;
    if (mode === "saveas") { name = await modal({ title: "Save as", text: "Name for the new document (it is added next to this one).", input: stem + " (edited)", ok: "Save" }); if (!name) return; }
    if (mode === "download") name = stem + " (edited).pdf";
    P.busy = true; toast(mode === "download" ? "Preparing PDF…" : "Saving…");
    try {
      const body = JSON.stringify({ ops: ops(), mode: apiMode, name });
      if (mode === "download") {
        const r = await fetch(`/api/docs/${P.id}/edit`, { method: "POST", headers: { "Content-Type": "application/json" }, body });
        if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
        const a = document.createElement("a"); a.href = URL.createObjectURL(await r.blob()); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 3000); toast("Downloaded", "ok");
      } else {
        const r = await api(`/api/docs/${P.id}/edit`, { method: "POST", headers: { "Content-Type": "application/json" }, body });
        toast(mode === "save" ? "Saved" : `Saved as ${r.filename}`, "ok");
        const was = P.id; P = fresh(null); await cfg.afterSave(mode, r, was);
        return was;
      }
    } catch (e) { toast(e.message, "err"); } finally { P.busy = false; }
  }
  function drawVersions() {
    const v = P.versions || [];
    $("#pgVers").innerHTML = `<div class="pgo-vers"><b>Saved versions</b> <span class="muted">(created each time you overwrite this document)</span>${v.length ? v.map(x => `<div class="ver" data-v="${x.id}"><span>${new Date(x.ts * 1000).toLocaleString()}</span><span class="muted">${esc(x.note || "")}</span><span class="muted">${Math.round(x.size / 1024)} KB</span><button class="btn sm" data-a="restore">Restore</button></div>`).join("") : `<div class="muted">None yet.</div>`}</div>`;
  }
  async function restore(id) {
    if (!await modal({ title: "Restore this version?", text: "The current file is saved as a version first, then this one is parsed again.", ok: "Restore" })) return;
    try { await post(`/api/docs/${P.id}/revert`, { version: id }); toast("Restored", "ok"); const was = P.id; P = fresh(null); await cfg.afterSave("restore", { id: was }, was); } catch (e) { toast(e.message, "err"); }
  }
  return { mount, configure: c => Object.assign(cfg, c), reset: () => { P = fresh(null); } };
})();
