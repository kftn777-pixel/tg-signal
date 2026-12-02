import { DelaySummary } from "@/components/DelayInfo";
import { useState } from "react";
import { ListOrdered } from "lucide-react";
import { fmt, fmtTime, STRATEGY_LABELS } from "@/lib/api";
import { Panel, DirBadge, ResultBadge, CandleMark } from "@/components/kit";

const TABS = [["", "Все"], ["pocket", "Pocket Option"], ["virtual", "Виртуальные"]];

function Row({ t }) {
  const pos = (t.profit || 0) >= 0;
  return (
    <tr data-testid={`trade-row-${t.id}`} className="border-b border-zinc-800 hover:bg-zinc-900 font-mono tabular-nums text-xs">
      <td className="px-3 py-2 text-zinc-400">{fmtTime(t.opened_at)}</td>
      <td className="px-3 py-2">
        {t.kind === "pocket" ? (
          <span className={t.account === "real" ? "text-[#FF3B30]" : "text-zinc-200"}>PO·{t.account === "real" ? "РЕАЛ" : "ДЕМО"}</span>
        ) : <span className="text-zinc-400">Вирт.</span>}
      </td>
      <td className="px-3 py-2 font-sans text-zinc-300">{STRATEGY_LABELS[t.strategy]}{t.mg_step ? ` ·${t.mg_step}` : ""}</td>
      <td className="px-3 py-2 font-semibold">{t.asset}</td>
      <td className="px-3 py-2"><DirBadge dir={t.direction} /></td>
      <td className="px-3 py-2 text-right">${fmt(t.amount)}</td>
      <td className="px-3 py-2 text-right text-zinc-400">{t.open_price ?? "—"}{t.close_price ? ` → ${t.close_price}` : ""}</td>
      <td className="px-3 py-2"><span className="inline-flex items-center gap-1"><ResultBadge result={t.result} status={t.status} /><CandleMark c={t.candle_check} testId={`trade-candle-${t.id}`} /></span></td>
      <td className={`px-3 py-2 text-right ${t.profit == null ? "text-zinc-500" : pos ? "text-[#00E676]" : "text-[#FF3B30]"}`}>
        {t.profit == null ? "—" : `${pos ? "+" : ""}${fmt(t.profit)}`}
      </td>
      <td className="px-3 py-2 text-[10px] text-zinc-500 max-w-[220px] truncate" title={t.error || [t.price_source && `цена: ${t.price_source}`, t.payout_source && `выплата ${t.payout}%: ${t.payout_source}`].filter(Boolean).join(" · ")}>{t.error || [t.price_source && `цена: ${t.price_source}`, t.payout_source && `выплата ${t.payout}%`].filter(Boolean).join(" · ")}</td>
    </tr>
  );
}

export default function TradesTable({ trades, stats }) {
  const [tab, setTab] = useState("");
  const rows = tab ? trades.filter((t) => t.kind === tab) : trades;
  const ps = stats?.pocket;
  return (
    <Panel
      testId="trades-table"
      title="Сделки"
      icon={ListOrdered}
      right={
        <div className="flex items-center gap-3">
          {ps && (
            <span data-testid="pocket-summary" className="font-mono text-[11px] text-zinc-400 tabular-nums">
              PO: {ps.trades} сд · WR {fmt(ps.winrate, 1)}% · <span className={ps.profit >= 0 ? "text-[#00E676]" : "text-[#FF3B30]"}>{ps.profit >= 0 ? "+" : ""}{fmt(ps.profit)}</span>
            </span>
          )}
          <div className="flex border border-zinc-800">
            {TABS.map(([k, l]) => (
              <button key={k || "all"} data-testid={`trades-tab-${k || "all"}`} onClick={() => setTab(k)}
                className={`px-2 h-6 text-[11px] ${tab === k ? "bg-white text-black" : "text-zinc-400 hover:bg-zinc-800"}`}>{l}</button>
            ))}
          </div>
        </div>
      }
    >
      {stats?.delay?.n > 0 && <div className="mb-2"><DelaySummary d={stats.delay} testId="pocket-delay-summary" /></div>}
      <div className="-m-3 overflow-x-auto scroll-thin">
        <table className="w-full text-left">
          <thead>
            <tr className="border-b border-zinc-800">
              {["Время", "Счёт", "Стратегия", "Актив", "Напр.", "Сумма", "Цена", "Итог", "Прибыль", ""].map((h, i) => (
                <th key={i} className={`label-x px-3 py-2 ${["Сумма", "Цена", "Прибыль"].includes(h) ? "text-right" : ""}`}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr><td colSpan={10} className="p-6 text-center text-xs font-mono text-zinc-500">[ НЕТ ДАННЫХ ]</td></tr>
            )}
            {rows.map((t) => <Row key={t.id} t={t} />)}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}
