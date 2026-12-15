"use strict";
/* Shell behaviours: collapsible sidebar, density, keyboard shortcuts + help. */
(() => {
  const app = $(".app"), root = document.documentElement;
  const setSide = c => { app.dataset.side = c ? "collapsed" : "open"; store.set("sideCollapsed", c); $("#sideBtn")?.setAttribute("aria-pressed", String(!c)); };
  const setDensity = d => {
    d = d === "roomy" ? "roomy" : "compact";
    root.dataset.density = d; store.set("density", d);
    $$("#modeSw [data-mode]").forEach(b => { const on = b.dataset.mode === d; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); });
  };
  setSide(store.get("sideCollapsed", false)); setDensity(store.get("density", "compact"));
  $("#modeSw").onclick = e => { const b = e.target.closest("[data-mode]"); if (b) setDensity(b.dataset.mode); };
  $$("#topnav button, #topnav a").forEach(b => { b.title ||= b.textContent.trim(); });     // icon-only tabs on narrow windows still say what they are
  $("#sideBtn").onclick = () => setSide(app.dataset.side !== "collapsed");

  const KEYS = [["Ctrl K", "Search everything"], ["/", "Filter documents"], ["[", "Collapse / expand sidebar"], ["D", "Switch Compact / Roomy"], ["G then O / L / E / P", "Go to Overview / Library / Entities / Pipeline"], ["?", "This help"], ["Esc", "Close dialogs and menus"]];
  function help() {
    if ($(".modal.helpm")) return;
    const m = document.createElement("div"); m.className = "modal helpm";
    m.innerHTML = `<div class="card help"><h3>Keyboard shortcuts</h3><p>Move around without the mouse.</p><div class="help-grid">${KEYS.map(([k, t]) => `<kbd>${k}</kbd><span>${t}</span>`).join("")}</div><div class="row"><button class="btn primary" data-c>Got it</button></div></div>`;
    document.body.appendChild(m);
    const close = () => { m.remove(); document.removeEventListener("keydown", esc, true); }, esc = e => { if (e.key === "Escape") close(); };
    m.onclick = e => { if (e.target === m || e.target.closest("[data-c]")) close(); }; document.addEventListener("keydown", esc, true);
  }
  $("#helpBtn").onclick = help;
  let chord = 0;
  document.addEventListener("keydown", e => {
    if (e.ctrlKey || e.metaKey || e.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable) return;
    if (chord && Date.now() < chord) { chord = 0; const p = { o: "home", l: "library", e: "entities", p: "pipeline" }[e.key.toLowerCase()]; if (p) { e.preventDefault(); go(p); } return; }
    if (e.key === "?") { e.preventDefault(); help(); }
    else if (e.key === "[") { e.preventDefault(); $("#sideBtn").click(); }
    else if (e.key.toLowerCase() === "d") { setDensity(root.dataset.density === "roomy" ? "compact" : "roomy"); toast(`${root.dataset.density === "roomy" ? "Roomy" : "Compact"} layout`); }
    else if (e.key.toLowerCase() === "g") chord = Date.now() + 900;
  });

  /* collapsible list columns: the table list of the Statements view and the company lists collapse to a slim rail */
  const PANELS = [[".fin-list", ".fin-main", "Tables"], [".ent-list", ".ent", "Companies"]];
  let busy = false;
  function wirePanels() {
    if (busy) return; busy = true;
    for (const [sel, host, label] of PANELS) for (const p of $$(sel)) {
      const h = p.closest(host); if (!h) continue;
      const collapsed = store.get("col:" + sel, false);
      if (h.classList.contains("cols-collapsed") !== collapsed) h.classList.toggle("cols-collapsed", collapsed);
      let b = p.querySelector(":scope > .col-toggle");
      if (!b) { b = document.createElement("button"); b.type = "button"; b.className = "ib col-toggle"; b.dataset.panel = sel; p.prepend(b); b.innerHTML = icon("chev"); }
      b.dataset.label = label; b.setAttribute("aria-expanded", String(!collapsed));
      b.title = collapsed ? `Show ${label.toLowerCase()} list` : `Hide ${label.toLowerCase()} list for more room`;
    }
    busy = false;
  }
  document.addEventListener("click", e => { const b = e.target.closest(".col-toggle"); if (!b) return; e.stopPropagation(); store.set("col:" + b.dataset.panel, !store.get("col:" + b.dataset.panel, false)); wirePanels(); }, true);
  let raf = 0;
  new MutationObserver(() => { cancelAnimationFrame(raf); raf = requestAnimationFrame(wirePanels); }).observe(document.body, { childList: true, subtree: true });
  wirePanels();
})();
