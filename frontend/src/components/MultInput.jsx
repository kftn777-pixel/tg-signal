import { useEffect, useState } from "react";

export function MultInput({ c, onSave }) {
  const [v, setV] = useState(String(c.mult ?? 1));
  useEffect(() => setV(String(c.mult ?? 1)), [c.mult]);
  const commit = () => {
    const n = Number(String(v).replace(",", "."));
    if (n > 0 && n <= 20 && n !== (c.mult ?? 1)) onSave(n);
    else setV(String(c.mult ?? 1));
  };
  return (
    <label className="flex items-center gap-0.5 text-[10px] text-zinc-400" title="Множитель ставки для канала">
      ×<input data-testid={`tg-channel-mult-${c.id}`} value={v} onChange={(e) => setV(e.target.value)} onBlur={commit}
        onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
        className="w-9 h-6 bg-zinc-950 border border-zinc-800 text-center font-mono text-[11px] text-zinc-100 focus:outline-none focus:border-zinc-500" />
    </label>
  );
}
