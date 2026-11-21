const inline = (t) => t.split(/(\*\*[^*]+\*\*)/g).map((p, i) => (p.startsWith("**") ? <b key={i} className="text-zinc-100">{p.slice(2, -2)}</b> : p));

export function Md({ text }) {
  return (
    <div className="flex flex-col gap-1">
      {(text || "").split("\n").filter((l) => l.trim()).map((l, i) => {
        const h = l.match(/^#+\s*(.*)/);
        if (h) return <div key={i} className="font-semibold text-zinc-100 mt-1">{inline(h[1])}</div>;
        const li = l.match(/^\s*(?:[-*•]|\d+[.)])\s+(.*)/);
        return li ? <div key={i} className="pl-3 relative before:content-['·'] before:absolute before:left-0">{inline(li[1])}</div> : <div key={i}>{inline(l)}</div>;
      })}
    </div>
  );
}
