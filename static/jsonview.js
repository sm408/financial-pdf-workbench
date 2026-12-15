"use strict";
/* JSON viewer + tolerant parser.
   JsonView.parse(text)            -> { ok, value, repaired[], error:{message,line,col,context} }
   JsonView.mount(host, value, o)  -> collapsible tree: search, expand / collapse, copy path / value, large arrays shown in chunks.
   The tree is built lazily, so a multi-megabyte response opens instantly. */
const JsonView = (() => {
  const CHUNK = 100, PREVIEW = 3, TRUNC = 240;
  const typeOf = v => v === null ? "null" : Array.isArray(v) ? "array" : typeof v;
  const isC = v => v !== null && typeof v === "object";

  /* ---------------------------------------------------------------- parser */
  function lineCol(text, pos) { let line = 1, col = 1; for (let i = 0; i < pos && i < text.length; i++) { if (text[i] === "\n") { line++; col = 1; } else col++; } return { line, col }; }
  function explain(text, e) {
    const m = String(e.message || e); let pos = (/position (\d+)/.exec(m) || [])[1], lc = /line (\d+) column (\d+)/.exec(m);
    let line = null, col = null;
    if (lc) { line = +lc[1]; col = +lc[2]; } else if (pos != null) ({ line, col } = lineCol(text, +pos));
    const lines = text.split("\n"); const ctx = line ? lines[line - 1] : "";
    const shown = ctx.length > 140 ? ctx.slice(Math.max(0, col - 70), col + 70) : ctx, off = ctx.length > 140 ? Math.min(col - 1, 70) : (col || 1) - 1;
    return { message: m.replace(/\s*\(line \d+ column \d+\)/, "").replace(/ in JSON at position \d+/, ""), line, col, context: shown ? shown + "\n" + " ".repeat(Math.max(0, off)) + "^" : "" };
  }
  /* a string-aware clean-up: comments, trailing commas, NaN / Infinity / undefined */
  function clean(src) {
    let out = "", i = 0; const n = src.length, fx = new Set();
    while (i < n) {
      const c = src[i];
      if (c === '"') { let j = i + 1; while (j < n && src[j] !== '"') { if (src[j] === "\\") j++; j++; } out += src.slice(i, j + 1); i = j + 1; continue; }
      if (c === "/" && src[i + 1] === "/") { while (i < n && src[i] !== "\n") i++; fx.add("comments removed"); continue; }
      if (c === "/" && src[i + 1] === "*") { const j = src.indexOf("*/", i + 2); i = j < 0 ? n : j + 2; fx.add("comments removed"); continue; }
      if (c === ",") { let j = i + 1; while (j < n && /\s/.test(src[j])) j++; if (src[j] === "}" || src[j] === "]") { fx.add("trailing commas removed"); i++; continue; } }
      if (c === "N" || c === "I" || c === "u" || c === "-") {
        const m = /^(NaN|-?Infinity|undefined)(?![\w$])/.exec(src.slice(i, i + 11));
        if (m && !/[\w$]/.test(src[i - 1] || "")) { out += "null"; i += m[0].length; fx.add("NaN / Infinity / undefined read as null"); continue; }
      }
      out += c; i++;
    }
    return { text: out, fixes: [...fx] };
  }
  function parse(input) {
    const text = String(input ?? "").replace(/^﻿/, "");
    if (!text.trim()) return { ok: false, error: { message: "Nothing to parse: the input is empty.", line: 1, col: 1, context: "" } };
    try { return { ok: true, value: JSON.parse(text), repaired: [] }; } catch (e1) {
      const c = clean(text);
      if (c.fixes.length) { try { return { ok: true, value: JSON.parse(c.text), repaired: c.fixes }; } catch { /* report the original position below */ } }
      const er = explain(text, e1); if (c.fixes.length) er.message += ` (still invalid after ${c.fixes.join(", ")})`;
      return { ok: false, error: er };
    }
  }

  /* ---------------------------------------------------------------- viewer */
  const idRx = /^[A-Za-z_$][\w$]*$/;
  const fmtPath = path => path.reduce((s, k) => typeof k === "number" ? `${s}[${k}]` : idRx.test(k) ? (s ? `${s}.${k}` : k) : `${s}[${JSON.stringify(k)}]`, "") || "$";
  const short = (s, n = TRUNC) => s.length > n ? s.slice(0, n) + `… (+${s.length - n})` : s;
  function valHtml(v) {
    const t = typeOf(v);
    if (t === "string") return `<span class="jv-v string" data-act="val" title="${esc(short(v, 600))}">"${esc(short(v))}"</span>`;
    return `<span class="jv-v ${t}" data-act="val">${esc(String(v))}</span>`;
  }
  function previewOf(v) {
    if (Array.isArray(v)) return v.length ? `${v.length} item${v.length === 1 ? "" : "s"}` : "empty";
    const ks = Object.keys(v); if (!ks.length) return "empty";
    const bits = []; for (const k of ks) { if (bits.length >= PREVIEW) break; const x = v[k]; if (!isC(x)) bits.push(`${k}: ${typeof x === "string" ? JSON.stringify(short(x, 28)) : x}`); }
    return (bits.length ? bits.join(", ") + (ks.length > bits.length ? ", …" : "") + " · " : "") + `${ks.length} key${ks.length === 1 ? "" : "s"}`;
  }

  function mount(host, value, opts = {}) {
    host.innerHTML = `<div class="jv"><div class="jv-bar">
      <div class="jv-search"><input type="search" placeholder="Search keys and values…" aria-label="Search JSON"><span class="jv-count muted"></span><button type="button" class="ib" data-j="prev" title="Previous match" aria-label="Previous match">‹</button><button type="button" class="ib" data-j="next" title="Next match (Enter)" aria-label="Next match">›</button></div>
      <button type="button" class="btn sm" data-j="collapse">Collapse all</button><button type="button" class="btn sm" data-j="expand">Expand all</button>
      <span class="jv-hint muted">Click a key to copy its path · click a value to copy it</span></div><div class="jv-tree" role="tree"></div></div>`;
    const tree = $(".jv-tree", host), input = $("input", host), count = $(".jv-count", host);
    let matches = [], cur = -1, budget = 0, hitEl = null;

    function build(key, val, path, isIdx) {
      const node = document.createElement("div"); node.className = "jv-node"; node._path = path;
      const complex = isC(val), arr = Array.isArray(val);
      const head = document.createElement("div"); head.className = "jv-row";
      head.innerHTML = `${complex ? `<button type="button" class="jv-t" aria-expanded="false" aria-label="Expand"></button>` : `<span class="jv-t sp"></span>`}`
        + (key === null ? "" : `<span class="jv-k${isIdx ? " idx" : ""}" data-act="path" title="Copy path">${esc(String(key))}</span><span class="jv-c">:</span>`)
        + (complex ? `<span class="jv-b">${arr ? "[" : "{"}</span><span class="jv-sum">${esc(previewOf(val))}</span><span class="jv-b end hidden">${arr ? "]" : "}"}</span>` : valHtml(val));
      node.appendChild(head);
      if (!complex) return node;
      const kids = document.createElement("div"); kids.className = "jv-kids"; kids.hidden = true; node.appendChild(kids);
      const keys = arr ? null : Object.keys(val), total = arr ? val.length : keys.length, map = new Map();
      let shown = 0, more = null;
      const add = () => {
        const to = Math.min(total, shown + CHUNK);
        for (let i = shown; i < to; i++) { const k = arr ? i : keys[i], el = build(k, val[k], path.concat(k), arr); map.set(String(k), el); kids.insertBefore(el, more); }
        shown = to; if (more) { more.remove(); more = null; }
        if (shown < total) { more = document.createElement("button"); more.type = "button"; more.className = "btn sm jv-more"; more.textContent = `Show ${Math.min(CHUNK, total - shown)} more of ${total - shown} remaining`; more.onclick = e => { e.stopPropagation(); add(); }; kids.appendChild(more); }
      };
      const btn = $(".jv-t", head), end = $(".jv-b.end", head), sum = $(".jv-sum", head);
      node._open = (on = true) => {
        if (on && !shown && total) add();
        kids.hidden = !on || !total; btn.setAttribute("aria-expanded", String(on)); btn.setAttribute("aria-label", on ? "Collapse" : "Expand"); node.classList.toggle("open", on);
        sum.hidden = on && total > 0; end.classList.toggle("hidden", !(on && total > 0)); if (on) budget--;
      };
      node._child = k => { const s = String(k); while (!map.has(s) && shown < total) add(); return map.get(s); };
      btn.onclick = e => { e.stopPropagation(); node._open(kids.hidden); };
      head.ondblclick = e => { if (!e.target.closest("[data-act]")) node._open(kids.hidden); };
      return node;
    }

    const root = build(null, value, [], false); tree.appendChild(root);
    root._open(true);
    // a small document opens fully, a big one opens one level
    const expandAll = (node, depth) => { if (!node._open || budget < -3000) return; node._open(true); for (const kid of $$(":scope > .jv-kids > .jv-node", node)) expandAll(kid, depth + 1); };
    if (isC(value) && JSON.stringify(value).length < 4000) expandAll(root, 0);

    tree.onclick = async e => {
      const a = e.target.closest("[data-act]"); if (!a) return;
      const node = a.closest(".jv-node"); const path = node._path;
      let v = value; for (const k of path) v = v[k];
      const text = a.dataset.act === "path" ? fmtPath(path) : (typeof v === "string" ? v : JSON.stringify(v));
      try { await navigator.clipboard.writeText(text); toast(a.dataset.act === "path" ? `Copied path ${short(text, 60)}` : "Value copied", "ok"); } catch { toast("Clipboard blocked", "err"); }
    };
    host.querySelector(".jv-bar").onclick = e => {
      const b = e.target.closest("[data-j]"); if (!b) return;
      if (b.dataset.j === "collapse") { for (const n of $$(".jv-node.open", tree)) n._open(false); root._open(true); }
      if (b.dataset.j === "expand") { budget = 0; expandAll(root, 0); if (budget < -3000) toast("Expanded the first 3000 nodes: search to find the rest", ""); }
      if (b.dataset.j === "next") step(1); if (b.dataset.j === "prev") step(-1);
    };

    function find(q) {
      const out = []; q = q.toLowerCase();
      (function walk(v, path) {
        if (out.length >= 2000) return;
        if (isC(v)) { for (const k of Array.isArray(v) ? v.keys() : Object.keys(v)) { if (typeof k === "string" && k.toLowerCase().includes(q)) out.push(path.concat(k)); walk(v[k], path.concat(k)); } }
        else if (String(v).toLowerCase().includes(q)) out.push(path);
      })(value, []);
      return out;
    }
    function reveal(path) {
      let n = root; n._open(true);
      for (let i = 0; i < path.length; i++) { n = n._child(path[i]); if (!n) return null; if (i < path.length - 1 && n._open) n._open(true); }
      return n;
    }
    function step(d) {
      if (!matches.length) return; cur = (cur + d + matches.length) % matches.length;
      const n = reveal(matches[cur]); if (!n) return;
      hitEl?.classList.remove("jv-hit"); hitEl = $(".jv-row", n); hitEl.classList.add("jv-hit"); hitEl.scrollIntoView({ block: "center" });
      count.textContent = `${cur + 1} / ${matches.length}${matches.length >= 2000 ? "+" : ""}`;
    }
    let timer = 0;
    input.oninput = () => { clearTimeout(timer); timer = setTimeout(() => { const q = input.value.trim(); hitEl?.classList.remove("jv-hit"); matches = q ? find(q) : []; cur = -1; count.textContent = q ? (matches.length ? "" : "no matches") : ""; if (matches.length) step(1); }, 180); };
    input.onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); step(e.shiftKey ? -1 : 1); } };
    return { reveal, root };
  }
  return { parse, mount, fmtPath };
})();
