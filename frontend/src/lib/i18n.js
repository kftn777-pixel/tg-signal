import EN from "@/lib/i18n_en.json";

const L = "А-Яа-яЁёA-Za-z";
const W = new RegExp(`[${L}]`);
const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const RX = new RegExp(
  Object.keys(EN).sort((a, b) => b.length - a.length)
    .map((k) => `${W.test(k[0]) ? `(?<![${L}])` : ""}${esc(k)}${W.test(k.at(-1)) ? `(?![${L}])` : ""}`).join("|"),
  "g",
);
const UNITS = { с: "s", ч: "h", д: "d", м: "m" };
const UNIT = new RegExp(`(\\d)([счдм])(?![${L}])`, "g");
const PRE = [[/[сС] 1-го раза/g, "first try"], [/[сС] (\d+)-го перекр(?:ытия|\.)/g, "after overlap #$1"], [/(\d+)-го/g, "#$1"]];
const CYR = /[А-Яа-яЁё]/;
const ATTRS = ["placeholder", "title", "aria-label"];
const missing = (window.__i18nMissing = new Set());
const orig = new WeakMap();
const out = new WeakMap();
let lang = localStorage.getItem("lang") || "ru";
let observer = null;

export const getLang = () => lang;
export const locale = () => (lang === "en" ? "en-US" : "ru-RU");

export function tr(s) {
  if (lang !== "en" || !s || !CYR.test(s)) return s;
  const core = s.trim();
  if (EN[core] || UNITS[core]) return s.replace(core, EN[core] || UNITS[core]);
  const r = PRE.reduce((a, [rx, v]) => a.replace(rx, v), s).replace(UNIT, (_, n, u) => n + UNITS[u]).replace(RX, (m) => EN[m]);
  if (CYR.test(r)) missing.add(core);
  return r;
}

const skip = (el) => el && el.closest?.("[data-no-i18n], script, style, textarea");

function doText(n) {
  if (n.nodeValue === out.get(n) || skip(n.parentElement)) return;
  if (!CYR.test(n.nodeValue)) return;
  orig.set(n, n.nodeValue);
  const t = tr(n.nodeValue);
  out.set(n, t);
  if (t !== n.nodeValue) n.nodeValue = t;
}

const outAttr = new WeakMap();

function doAttrs(el) {
  if (el.closest?.("[data-no-i18n]")) return;
  const o = orig.get(el) || {};
  const done = outAttr.get(el) || {};
  for (const a of ATTRS) {
    const v = el.getAttribute?.(a);
    if (!v || v === done[a] || !CYR.test(v)) continue;
    o[a] = v;
    const t = tr(v);
    done[a] = t;
    if (t !== v) el.setAttribute(a, t);
  }
  orig.set(el, o);
  outAttr.set(el, done);
}

function walk(root) {
  if (root.nodeType === 3) return doText(root);
  if (root.nodeType !== 1) return;
  doAttrs(root);
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  for (let n = w.nextNode(); n; n = w.nextNode()) (n.nodeType === 3 ? doText(n) : doAttrs(n));
}

function restore(root) {
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  for (let n = w.nextNode(); n; n = w.nextNode()) {
    const o = orig.get(n);
    if (!o) continue;
    if (n.nodeType === 3) { if (n.nodeValue === out.get(n)) n.nodeValue = o; }
    else Object.entries(o).forEach(([a, v]) => n.setAttribute(a, v));
  }
}

export function setLang(l) {
  lang = l === "en" ? "en" : "ru";
  localStorage.setItem("lang", lang);
  document.documentElement.lang = lang;
  observer?.disconnect();
  observer = null;
  if (lang !== "en") return restore(document.body);
  walk(document.body);
  observer = new MutationObserver((muts) => {
    for (const m of muts) {
      if (m.type === "characterData") doText(m.target);
      else if (m.type === "attributes") doAttrs(m.target);
      else m.addedNodes.forEach(walk);
    }
  });
  observer.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
}
