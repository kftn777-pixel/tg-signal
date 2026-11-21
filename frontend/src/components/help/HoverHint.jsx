import { useEffect, useRef, useState } from "react";
import { Sparkles } from "lucide-react";
import { hintFor } from "@/lib/hints";
import { askAI } from "@/components/help/HelpWidget";

const DELAY = 1500;

function targetOf(el) {
  for (let n = el; n && n !== document.body; n = n.parentElement) {
    const id = n.getAttribute?.("data-testid");
    if (id && hintFor(id)) return { id, el: n };
  }
  return null;
}

export default function HoverHint() {
  const [tip, setTip] = useState(null);
  const cur = useRef(null), timer = useRef(null), inTip = useRef(false), hideT = useRef(null);
  useEffect(() => {
    const over = (e) => {
      if (inTip.current) return;
      const t = targetOf(e.target);
      if (t?.el === cur.current) { clearTimeout(hideT.current); return; }
      cur.current = t?.el || null;
      clearTimeout(timer.current);
      clearTimeout(hideT.current);
      hideT.current = setTimeout(() => { if (!inTip.current) setTip(null); }, 400);
      if (!t) return;
      timer.current = setTimeout(() => {
        const r = t.el.getBoundingClientRect();
        const label = (t.el.innerText || t.el.getAttribute("title") || t.el.getAttribute("placeholder") || "").trim().split("\n")[0].slice(0, 60);
        clearTimeout(hideT.current);
        setTip({ id: t.id, text: hintFor(t.id), label, x: Math.min(r.left, window.innerWidth - 330), y: r.bottom + 2 > window.innerHeight - 120 ? r.top - 106 : r.bottom + 2 });
      }, DELAY);
    };
    const hide = () => { clearTimeout(timer.current); cur.current = null; setTip(null); };
    document.addEventListener("mouseover", over);
    window.addEventListener("scroll", hide, true);
    return () => { document.removeEventListener("mouseover", over); window.removeEventListener("scroll", hide, true); clearTimeout(timer.current); };
  }, []);
  if (!tip) return null;
  return (
    <div data-testid="hover-hint" onMouseEnter={() => { inTip.current = true; clearTimeout(hideT.current); }} onMouseLeave={() => { inTip.current = false; setTip(null); cur.current = null; }}
      style={{ left: Math.max(8, tip.x), top: Math.max(8, tip.y), backgroundColor: "#18181b" }}
      className="fixed z-[60] w-80 bg-zinc-900 border border-zinc-600 p-2 text-[11px] text-zinc-200 shadow-xl animate-in fade-in">
      <div>{tip.text}</div>
      <button data-testid="hover-hint-ask" onClick={() => { askAI(`Подробнее: что делает «${tip.label || tip.id}» и как мне её лучше настроить по моей истории?`); setTip(null); inTip.current = false; }}
        className="mt-1.5 inline-flex items-center gap-1 text-sky-400 hover:text-sky-300"><Sparkles size={11} /> подробнее у ИИ</button>
    </div>
  );
}
