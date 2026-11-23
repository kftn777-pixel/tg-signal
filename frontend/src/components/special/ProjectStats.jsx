import { delayCell } from "@/components/DelayInfo";
import { DirBadge, ResultBadge } from "@/components/kit";
import { fmt, fmtTime } from "@/lib/api";
import { VolNum } from "@/components/MarketVol";

const Kpi = ({ label, value, cls = "", testId }) => (
  <div className="border border-zinc-800 p-2">
    <div className="label-x">{label}</div>
    <div data-testid={testId} className={`font-mono text-lg ${cls}`}>{value}</div>
  </div>
);

export default function ProjectStats({ s }) {
  if (!s) return <div className="text-xs text-zinc-500">загрузка…</div>;
  return (
    <div data-testid="special-stats" className="flex flex-col gap-3">
      <div className="grid grid-cols-2 sm:grid-cols-6 gap-2">
        <Kpi label="Сделок" value={s.trades} testId="special-kpi-trades" />
        <Kpi label="Win rate" value={`${s.winrate}%`} testId="special-kpi-wr" />
        <Kpi label="Прибыль" value={`${s.profit >= 0 ? "+" : "-"}$${fmt(Math.abs(s.profit))}`} cls={s.profit >= 0 ? "text-[#00E676]" : "text-[#FF3B30]"} testId="special-kpi-profit" />
        <Kpi label="Задержка" value={s.latency_avg != null ? `${(s.latency_avg / 1000).toFixed(1)}s` : "—"} testId="special-kpi-latency" />
        <Kpi label="Разворот (вирт.)" value={`${s.mirror.winrate}% · ${s.mirror.profit >= 0 ? "+" : "-"}$${fmt(Math.abs(s.mirror.profit))}`} cls={s.mirror.profit >= 0 ? "text-sky-400" : "text-[#FF3B30]"} testId="special-kpi-mirror" />
        <Kpi label="Открыто / ошибки" value={`${s.open} / ${s.errors}`} testId="special-kpi-open" />
      </div>
      {s.vol && (s.vol.red + s.vol.green + (s.vol_skipped || 0) + (s.payout_skipped || 0) + (s.vol_main_skipped || 0) + (s.exp_vol_skipped || 0) + (s.ai_skipped || 0) > 0) && (
        <div data-testid="special-vol-summary" className="flex flex-wrap gap-x-4 text-[11px] font-mono">
          <span className="text-[#FF3B30]">σ красная: {s.vol.red} сд · проигрышей {s.vol.red_loss_rate ?? "—"}%</span>
          <span className="text-[#00E676]">σ зелёная: {s.vol.green} сд · проигрышей {s.vol.green_loss_rate ?? "—"}%</span>
          {s.vol_main_skipped > 0 && <span data-testid="special-vol-main-skipped" className="text-[#FF9500]">пропущено по σ панели: {s.vol_main_skipped}</span>}
          {s.ai_skipped > 0 && <span data-testid="special-ai-skipped" className="text-violet-400">пауз ИИ: {s.ai_skipped}</span>}
          {s.exp_vol_skipped > 0 && <span data-testid="special-exp-vol-skipped" className="text-[#FF9500]">пропущено по экспирации и σ: {s.exp_vol_skipped}</span>}
          {s.payout_skipped > 0 && <span data-testid="special-payout-skipped" className="text-[#FF9500]">пропущено по выплате: {s.payout_skipped}</span>}
          {s.vol_skipped > 0 && <span data-testid="special-vol-skipped" className="text-[#FF9500]">пропущено по σ: {s.vol_skipped}</span>}
          <span className="text-zinc-500">цвет — по проигрышам проекта на этом уровне волатильности (сначала по паре, при малой истории — по всему проекту)</span>
        </div>
      )}
      <div className="max-h-80 overflow-y-auto scroll-thin">
        <table className="w-full text-[11px]">
          <thead><tr className="text-left">{["Время", "Пара", "", "σ входа", "Ставка", "У трейдера", "Задержка", "От трейдера", "Итог", "P/L", "Разворот (вирт.)"].map((h, i) => <th key={i} className="label-x px-2 py-1">{h}</th>)}</tr></thead>
          <tbody>
            {s.recent.length === 0 && <tr><td colSpan={11} className="px-2 py-3 text-zinc-500 font-mono">[ СДЕЛОК ПОКА НЕТ ]</td></tr>}
            {s.recent.map((r) => (
              <tr key={r.id} data-testid={`special-trade-${r.id}`} className="border-t border-zinc-900" title={r.error || r.stake_basis || ""}>
                <td className="px-2 py-1 font-mono text-zinc-400">{fmtTime(r.opened_at)}</td>
                <td className="px-2 py-1 font-mono">{r.asset}{r.account === "real" && <span className="ml-1 text-[#FF3B30]">R</span>}</td>
                <td className="px-2 py-1"><DirBadge dir={r.direction} />{r.reversed && <span title="развёрнута против трейдера" className="ml-1 text-sky-400 text-sm font-bold">↺</span>}</td>
                <td className="px-2 py-1"><VolNum z={r.vol} testId={`special-vol-${r.id}`} /></td>
                <td className="px-2 py-1 font-mono">${fmt(r.amount)} · {r.expiry_seconds}с</td>
                <td className="px-2 py-1 font-mono text-zinc-400">{r.trader_amount ? `$${r.trader_amount}` : "—"}{r.trader_balance ? ` / $${fmt(r.trader_balance, 0)}` : ""}</td>
                <td className="px-2 py-1 font-mono">{r.latency_ms ? `${(r.latency_ms / 1000).toFixed(1)}s` : "—"}</td>
                <td data-testid={`special-delay-${r.id}`} className="px-2 py-1 font-mono text-zinc-400" title="задержка от момента входа трейдера и итог, если бы вошли в его момент">{delayCell(r)}</td>
                <td className="px-2 py-1">{r.skip_reason
                  ? <span data-testid={`special-skip-${r.id}`} className="text-[10px] font-mono text-[#FF9500] border border-[#FF9500]/40 px-1">{{ vol: "пропуск σ проекта", vol_main: "пропуск σ панели", payout: "пропуск: выплата", series: "пауза серий", zone: "красная зона", ai: "пауза ИИ", exp_vol: "пропуск: эксп.×σ" }[r.skip_reason] || "пропуск"}</span>
                  : <ResultBadge result={r.result} status={r.status} />}</td>
                <td className={`px-2 py-1 font-mono ${(r.profit || 0) >= 0 ? "text-[#00E676]" : "text-[#FF3B30]"}`}>{r.profit != null ? fmt(r.profit) : ""}</td>
                <td className="px-2 py-1 font-mono text-zinc-400">{r.mirror ? <span className="inline-flex items-center gap-1"><DirBadge dir={r.mirror.direction} /><ResultBadge result={r.mirror.result} status="closed" />{fmt(r.mirror.profit)}</span> : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
