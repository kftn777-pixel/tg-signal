import { BarChart3 } from "lucide-react";
import { fmt, STRATEGY_LABELS } from "@/lib/api";
import { Panel } from "@/components/kit";

const pnlCls = (v) => (v > 0 ? "text-[#00E676]" : v < 0 ? "text-[#FF3B30]" : "text-zinc-400");

function Cell({ d }) {
  return (
    <td className="px-3 py-2 text-right">
      <div className={pnlCls(d.profit)}>{d.profit > 0 ? "+" : ""}{fmt(d.profit)}</div>
      <div className="text-[10px] text-zinc-500">{d.wins}/{d.losses} · {fmt(d.winrate, 1)}%</div>
    </td>
  );
}

export default function ChannelStats({ rows }) {
  return (
    <Panel testId="channel-stats" title="Статистика по каналам" icon={BarChart3}>
      <p className="text-[11px] text-zinc-400 mb-2">Прибыль и процент выигрышей (W/L · WR) по каждому каналу. Отсортировано по прибыли фиксированной стратегии.</p>
      <div className="-mx-3 -mb-3 overflow-x-auto scroll-thin">
        <table className="w-full text-left font-mono tabular-nums text-xs">
          <thead>
            <tr className="border-b border-zinc-800">
              <th className="label-x px-3 py-2">Канал</th>
              <th className="label-x px-3 py-2 text-right">Сигналов</th>
              {Object.values(STRATEGY_LABELS).map((l) => <th key={l} className="label-x px-3 py-2 text-right">Вирт. {l}</th>)}
              <th className="label-x px-3 py-2 text-right">Pocket Option</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && <tr><td colSpan={6} className="p-6 text-center text-zinc-500">[ НЕТ ДАННЫХ ]</td></tr>}
            {rows.map((r) => (
              <tr key={String(r.channel_id)} data-testid={`channel-stat-${r.channel_id ?? "manual"}`} className="border-b border-zinc-800 hover:bg-zinc-900">
                <td className="px-3 py-2 font-sans text-zinc-200 max-w-[220px] truncate">{r.title}</td>
                <td className="px-3 py-2 text-right text-zinc-300">{r.signals}</td>
                {Object.keys(STRATEGY_LABELS).map((k) => <Cell key={k} d={r.virtual[k]} />)}
                <Cell d={r.pocket} />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}
