import { ListChecks } from "lucide-react";
import { Panel, DirBadge } from "@/components/kit";

const RES = { win: ["плюс", "text-[#00E676]"], loss: ["минус", "text-[#FF3B30]"], draw: ["ничья", "text-zinc-400"] };
const MATCH = { ok: ["точно", "text-[#00E676]"], late: ["поздно", "text-[#F5A623]"], against: ["против", "text-[#FF3B30]"], missed: ["пропуск", "text-[#FF9500]"], our_only: ["только мы (по плану)", "text-violet-400"] };
const tm = (ts, tz) => new Date(ts * 1000).toLocaleString("ru-RU", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", ...(tz ? { timeZone: tz } : {}) });
const Res = ({ r }) => { const [l, c] = RES[r] || ["—", "text-zinc-600"]; return <span className={c}>{l}</span>; };

export function ReconTable({ rows, tz }) {
  return (
    <Panel testId="recon-table" title="Сверка сделок: трейдер ↔ свечи Pocket Option ↔ наши входы" icon={ListChecks}>
      <div className="-mx-3 -mb-3 overflow-x-auto scroll-thin max-h-[70vh] overflow-y-auto">
        <table className="w-full text-left font-mono tabular-nums text-[11px]">
          <thead className="sticky top-0 bg-[#09090b]">
            <tr className="border-b border-zinc-800">
              {["Минута", "Пара", "Трейдер", "Свеча PO", "Отчёт", "Сообщение", "Наш вход", "Наш итог", "Сверка"].map((h) => <th key={h} className="label-x px-2 py-1.5">{h}</th>)}
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && <tr><td colSpan={9} className="p-6 text-center text-zinc-500">[ СДЕЛОК ПОКА НЕТ ]</td></tr>}
            {rows.map((t, i) => {
              const [ml, mc] = MATCH[t.match] || ["—", ""];
              const bad = t.reported && t.candle && t.reported !== t.candle && t.candle !== "draw";
              return (
                <tr key={`${t.ts}-${i}`} data-testid={`recon-row-${t.ts}`} className="border-b border-zinc-900 hover:bg-zinc-900/60" title={t.text}>
                  <td className="px-2 py-1">{tm(t.ts, tz)}</td>
                  <td className="px-2 py-1">{t.po_asset || <span className="text-[#FF9500]">нет пары</span>}{t.pair_src === "last" && <span className="text-[#FF9500]" title="пара не объявлена — взята прошлая"> *</span>}</td>
                  <td className="px-2 py-1">{t.trader === false ? <span className="text-zinc-600">—</span> : <span className="flex items-center gap-1"><DirBadge dir={t.direction} />{t.overlap && <span className="text-[#F5A623]">перекр.{t.stage > 1 ? ` ${t.stage}` : ""}</span>}</span>}</td>
                  <td className="px-2 py-1" title={t.open != null ? `${t.open} → ${t.close}` : "свеча не найдена"}><Res r={t.candle} /></td>
                  <td className={`px-2 py-1 ${bad ? "bg-[#FF3B30]/10" : ""}`} data-testid={`recon-report-${t.ts}`}>{t.reported ? <><Res r={t.reported} />{bad && <span className="text-[#FF3B30]"> ≠ свеча</span>}</> : <span className="text-zinc-600">—</span>}</td>
                  <td className="px-2 py-1 text-zinc-400">{t.trader === false ? "—" : `+${t.late_s} с`}</td>
                  <td className="px-2 py-1">{t.our ? <span className="flex items-center gap-1"><DirBadge dir={t.our.direction} /><span className={Math.abs(t.our.offset_s) <= 3 ? "text-[#00E676]" : "text-[#F5A623]"}>{t.our.offset_s >= 0 ? "+" : ""}{t.our.offset_s} с</span></span> : <span className="text-zinc-600 font-sans" title={t.why}>{(t.why || "").slice(0, 40)}</span>}</td>
                  <td className="px-2 py-1">{t.our ? <>{t.our.result ? <Res r={t.our.result} /> : <span className="text-zinc-500">{t.our.status}</span>}{t.our.profit != null && <span className="text-zinc-500"> {t.our.profit}</span>}</> : "—"}</td>
                  <td className={`px-2 py-1 ${mc}`} data-testid={`recon-match-${t.ts}`}>{ml}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}
