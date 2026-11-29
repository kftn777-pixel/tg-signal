import { BarChart3 } from "lucide-react";
import { Panel } from "@/components/kit";

const wr = (v) => (v == null ? "—" : `${v}%`);
const wrCls = (v) => (v == null ? "text-zinc-500" : v >= 60 ? "text-[#00E676]" : v >= 50 ? "text-[#F5A623]" : "text-[#FF3B30]");

function Kpi({ label, value, cls = "", testId, hint }) {
  return (
    <div className="border border-zinc-800 p-2" title={hint}>
      <div className="label-x">{label}</div>
      <div data-testid={testId} className={`text-lg font-mono tabular-nums ${cls}`}>{value}</div>
    </div>
  );
}

function Bars({ items, k, label }) {
  if (!items?.length) return null;
  return (
    <div>
      <div className="label-x mb-1">{label}</div>
      <div className="flex flex-wrap gap-1">
        {items.map((x) => (
          <div key={x[k]} className="border border-zinc-800 px-1.5 py-0.5 font-mono text-[10px]">
            <span className="text-zinc-400">{k === "h" ? `${String(x.h).padStart(2, "0")}:00` : x.pair}</span> <span className={wrCls(x.wr)}>{wr(x.wr)}</span> <span className="text-zinc-600">({x.n})</span>
          </div>
        ))}
      </div>
    </div>
  );
}

export function ReconSummary({ s }) {
  if (!s) return <Panel testId="recon-summary" title="Статистика канала" icon={BarChart3}><div className="text-xs text-zinc-500 font-mono">[ ЗАГРУЗИТЕ ИСТОРИЮ КАНАЛА ]</div></Panel>;
  return (
    <Panel testId="recon-summary" title="Статистика канала" icon={BarChart3}
      right={<span className="text-[10px] font-mono text-zinc-500">свечи PO {String(s.candles_src || "").toUpperCase()} · {s.days} дн.</span>}>
      {s.candles_src && s.candles_src !== "real" && <p data-testid="recon-src-warning" className="text-[11px] text-[#FF9500] mb-2">Свечи взяты не с REAL-счёта ({s.candles_src}) — обновите SSID REAL на панели Pocket Option для сверки по реальным свечам.</p>}
      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-2">
        <Kpi label="Сделок трейдера" value={s.trades} testId="recon-kpi-trades" />
        <Kpi label="WR трейдера по свечам" value={wr(s.trader_wr)} cls={wrCls(s.trader_wr)} testId="recon-kpi-trader-wr" hint="каждая сделка проверена по открытию и закрытию свечи Pocket Option" />
        <Kpi label="С 1-го раза" value={wr(s.first_wr)} cls={wrCls(s.first_wr)} testId="recon-kpi-first-wr" />
        <Kpi label="Серий с перекрытием" value={`${wr(s.series_wr)} · ${s.series}`} cls={wrCls(s.series_wr)} testId="recon-kpi-series-wr" />
        <Kpi label="Отчёты = свечи" value={wr(s.report_agree)} cls={wrCls(s.report_agree)} testId="recon-kpi-report-agree" hint="насколько «С первого раза / Минус» трейдера совпадает со свечами" />
        <Kpi label="Опоздание сообщений" value={s.msg_late_avg != null ? `${s.msg_late_avg} с` : "—"} testId="recon-kpi-msg-late" />
        <Kpi label="Мы вошли" value={`${wr(s.coverage)} · ${s.our_n}`} testId="recon-kpi-coverage" />
        <Kpi label="Наш WR" value={wr(s.our_wr)} cls={wrCls(s.our_wr)} testId="recon-kpi-our-wr" />
        <Kpi label="Наш P/L" value={`${s.our_pl >= 0 ? "+" : ""}${s.our_pl}`} cls={s.our_pl >= 0 ? "text-[#00E676]" : "text-[#FF3B30]"} testId="recon-kpi-our-pl" />
        <Kpi label="Точно / поздно / против" value={`${s.exact} / ${s.late} / ${s.against}`} testId="recon-kpi-match" />
        <Kpi label="Пропущено" value={s.missed} cls="text-[#FF9500]" testId="recon-kpi-missed" />
        <Kpi label="Сдвиг входа" value={s.offset_avg != null ? `${s.offset_avg} с` : "—"} testId="recon-kpi-offset" />
      </div>
      {s.no_pair > 0 && <p className="text-[11px] text-[#FF9500] mt-2">Без пары: {s.no_pair} сд. — трейдер не объявил пару.</p>}
      <div className="mt-3 flex flex-col gap-2">
        <Bars items={s.hours} k="h" label="WR трейдера по часам" />
        <Bars items={s.pairs} k="pair" label="WR трейдера по парам" />
      </div>
    </Panel>
  );
}
