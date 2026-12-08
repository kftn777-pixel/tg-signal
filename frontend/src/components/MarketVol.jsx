import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import MarketVolChart from "@/components/MarketVolChart";

const BASIS = {
  threshold: "по истории выигрышей и проигрышей бота: порог опасной зоны",
  loss_series: "по истории бота: средний уровень, на котором начинались серии проигрышей",
  day: "истории сделок мало — красная зона: верхние 20% уровней за день, от",
  day_pct: "истории сделок мало — сравнение с уровнем за день: перцентиль (красный от 80%)",
};

const color = (z) => (z?.danger ? "text-[#FF3B30]" : z?.danger === false ? "text-[#00E676]" : "text-zinc-400");

export function VolNum({ z, testId, label }) {
  if (!z || z.bbw == null) return <span data-testid={testId} className="font-mono text-zinc-500">{label} —</span>;
  const v = z.ind === "atr" ? z.atr : z.bbw;
  const tip = `${z.ind === "atr" ? "ATR" : "Ширина Боллинджера"} ${v.toFixed(4)}% · ${z.danger ? "опасно" : z.danger === false ? "норма" : "нет данных для оценки"}`
    + (z.basis ? ` · ${BASIS[z.basis]} ${z.basis === "day_pct" ? `${z.pctl}%` : `${Number(z.limit).toFixed(4)}%`}` : "");
  return (
    <span data-testid={testId} title={tip} className={`font-mono font-semibold ${color(z)}`}>
      {label && <span className="text-zinc-500 font-normal mr-1">{label}</span>}{v.toFixed(3)}
    </span>
  );
}

export default function MarketVol() {
  const [d, setD] = useState(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const load = async () => { try { setD((await api.get("/volatility/markets")).data); } catch { /* ignore */ } };
    load();
    const t = setInterval(load, 60000);
    return () => clearInterval(t);
  }, []);
  if (!d) return <div data-testid="market-vol-loading" className="text-[11px] text-zinc-500 font-mono">Волатильность рынков: загрузка…</div>;
  return (
    <>
      <button data-testid="market-vol" onClick={() => setOpen(true)} title="Открыть графики за сегодня"
        className="flex w-full min-w-0 max-w-full items-center gap-4 text-sm overflow-x-auto hover:bg-zinc-900 transition-colors px-1">
        <span className="label-x shrink-0">Волатильность</span>
        {d.markets.map((m) => <VolNum key={m.key} z={m} label={m.title} testId={`market-vol-${m.key}`} />)}
        <span className="text-[10px] text-zinc-500 shrink-0">графики ›</span>
      </button>
      <MarketVolChart open={open} onOpenChange={setOpen} />
    </>
  );
}
