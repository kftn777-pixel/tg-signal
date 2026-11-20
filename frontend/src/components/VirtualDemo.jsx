import { tr } from "@/lib/i18n";
import { FlaskConical, RotateCcw } from "lucide-react";
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from "recharts";
import { Button } from "@/components/ui/button";
import { api, call, fmt, STRATEGY_LABELS, STRATEGY_COLORS } from "@/lib/api";
import { Panel, btnGhost } from "@/components/kit";
import VolBars from "@/components/VolBars";

function StratCard({ k, d, start }) {
  const pnl = (d?.balance ?? start) - start;
  const pos = pnl >= 0;
  return (
    <div data-testid={`virtual-card-${k}`} className="border border-zinc-800 p-3 flex flex-col gap-2 relative">
      <span className="absolute left-0 top-0 h-full w-0.5" style={{ background: STRATEGY_COLORS[k] }} />
      <div className="flex items-center justify-between">
        <span className="text-sm font-semibold">{STRATEGY_LABELS[k]}</span>
        {k === "martingale" && <span className="text-[10px] font-mono text-zinc-400">шаг {d?.mg_step ?? 0}</span>}
      </div>
      <div className="font-mono tabular-nums text-2xl tracking-tight" data-testid={`virtual-balance-${k}`}>${fmt(d?.balance)}</div>
      <div className={`font-mono tabular-nums text-xs ${pos ? "text-[#00E676]" : "text-[#FF3B30]"}`} data-testid={`virtual-pnl-${k}`}>
        {pos ? "+" : ""}{fmt(pnl)} ({fmt((pnl / start) * 100, 1)}%)
      </div>
      <div className="grid grid-cols-4 gap-1 text-[10px] font-mono text-zinc-400 border-t border-zinc-800 pt-2">
        <span>СД <b className="text-zinc-100">{d?.trades ?? 0}</b></span>
        <span>W <b className="text-[#00E676]">{d?.wins ?? 0}</b></span>
        <span>L <b className="text-[#FF3B30]">{d?.losses ?? 0}</b></span>
        <span>WR <b className="text-zinc-100" data-testid={`virtual-winrate-${k}`}>{fmt(d?.winrate, 1)}%</b></span>
      </div>
    </div>
  );
}

export default function VirtualDemo({ stats, refresh }) {
  const start = stats?.start_balance ?? 50000;
  const reset = async () => {
    if (!window.confirm(tr("Сбросить виртуальные счета и историю?"))) return;
    await call(() => api.post("/virtual/reset"), "Виртуальные счета сброшены");
    refresh();
  };
  return (
    <Panel
      testId="virtual-demo"
      title="Внутренний демо-счёт · сравнение стратегий"
      icon={FlaskConical}
      right={<Button data-testid="virtual-reset-btn" onClick={reset} className={`${btnGhost} h-7`}><RotateCcw size={12} className="mr-1" /> Сброс</Button>}
    >
      <p className="text-[11px] text-zinc-400 mb-3">Каждый сигнал проигрывается сразу по всем трём стратегиям на виртуальных счетах (без реальных денег). Точные котировки (включая OTC) берутся из Pocket Option после подключения; без него — приблизительные рыночные цены.</p>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 mb-3">
        {Object.keys(STRATEGY_LABELS).map((k) => <StratCard key={k} k={k} d={stats?.strategies?.[k]} start={start} />)}
      </div>
      <div className="h-56 border border-zinc-800 p-2" data-testid="equity-chart">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={stats?.equity || []} syncId="equity">
            <CartesianGrid stroke="#27272a" strokeDasharray="2 4" />
            <XAxis dataKey="n" stroke="#71717a" fontSize={10} tickLine={false} />
            <YAxis stroke="#71717a" fontSize={10} tickLine={false} domain={["auto", "auto"]} width={50} />
            <Tooltip
              contentStyle={{ background: "#18181b", border: "1px solid #27272a", borderRadius: 2, fontSize: 11, fontFamily: "JetBrains Mono" }}
              formatter={(v, name) => [`$${fmt(v)}`, STRATEGY_LABELS[name]]}
              labelFormatter={(l) => `Сделка #${l}`}
            />
            {Object.keys(STRATEGY_LABELS).map((k) => (
              <Line key={k} type="stepAfter" dataKey={k} stroke={STRATEGY_COLORS[k]} dot={false} strokeWidth={1.5} isAnimationActive={false} />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <VolBars data={stats?.equity || []} summary={stats?.vol_link} />
    </Panel>
  );
}
