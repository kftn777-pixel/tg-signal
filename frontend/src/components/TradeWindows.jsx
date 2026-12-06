import { Clock, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";

const MAX = 5;
const cls = "h-7 bg-zinc-950 border border-zinc-800 px-1 font-mono text-[11px] text-zinc-100 focus:outline-none focus:border-zinc-500";

export default function TradeWindows({ value, onChange }) {
  const wins = Array.isArray(value) ? value : [];
  const upd = (i, k, v) => onChange(wins.map((w, j) => (j === i ? { ...w, [k]: v } : w)));
  const add = () => onChange([...wins, { from: "10:00", to: "12:00" }]);
  const del = (i) => onChange(wins.filter((_, j) => j !== i));
  return (
    <div data-testid="trade-windows" className="col-span-2 flex flex-col gap-1.5 border border-zinc-800 p-2">
      <div className="flex items-center justify-between">
        <div className="label-x flex items-center gap-1"><Clock size={11} />Интервалы торговли (часы и минуты, до 5 в день)</div>
        <span className="font-mono text-[10px] text-zinc-500">{wins.length}/{MAX}</span>
      </div>
      {wins.length === 0 && <p className="text-[11px] text-zinc-500">Пусто — торговля круглосуточно.</p>}
      {wins.map((w, i) => (
        <div key={i} data-testid={`trade-window-${i}`} className="flex items-center gap-1.5">
          <input type="time" data-testid={`trade-window-from-${i}`} value={w.from || ""} onChange={(e) => upd(i, "from", e.target.value)} className={cls} />
          <span className="text-[11px] text-zinc-500">—</span>
          <input type="time" data-testid={`trade-window-to-${i}`} value={w.to || ""} onChange={(e) => upd(i, "to", e.target.value)} className={cls} />
          <button data-testid={`trade-window-del-${i}`} onClick={() => del(i)} title="Удалить интервал" className="flex h-7 w-7 items-center justify-center border border-zinc-800 text-zinc-400 hover:text-[#FF3B30]"><Trash2 size={11} /></button>
        </div>
      ))}
      {wins.length < MAX && (
        <Button data-testid="trade-window-add" onClick={add} className="h-7 rounded-sm border border-zinc-800 bg-transparent text-[11px] text-zinc-200 hover:bg-zinc-800"><Plus size={11} className="mr-1" />Добавить интервал</Button>
      )}
      <p className="text-[10px] text-zinc-500">Время — по часовому поясу сигналов. Вне интервалов бот делает только виртуальные сделки.</p>
    </div>
  );
}
