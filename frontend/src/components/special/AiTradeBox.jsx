import { useEffect, useState } from "react";
import { api, fmt } from "@/lib/api";

const DEC = { copy: ["как у трейдера", "text-[#00E676]"], rev: ["разворот", "text-sky-400"], pause: ["пауза", "text-[#FF9500]"], learn: ["обучение (копия)", "text-zinc-400"] };
const pl = (v) => <span className={v >= 0 ? "text-[#00E676]" : "text-[#FF3B30]"}>{v >= 0 ? "+" : ""}{fmt(v)}</span>;

function Ping({ pg, p60 }) {
  const c = !pg ? "text-zinc-500" : pg.avg < 80 ? "text-[#00E676]" : pg.avg < 200 ? "text-[#FACC15]" : "text-[#FF3B30]";
  return (
    <div data-testid="ai-ping" className="font-mono text-[11px]">
      Пинг Pocket Option (каждую сек.): {pg ? <span className={c}>{pg.last} мс · ср. 5с {pg.avg} · разброс {pg.jitter}</span> : <span className="text-zinc-500">замер запускается…</span>}
      {p60 && <span className="text-zinc-500"> · за минуту ср. {p60.avg} мс{p60.lost ? `, потерь ${p60.lost}` : ""}</span>}
    </div>
  );
}

function Table({ rows, base }) {
  if (!rows?.length) return null;
  return (
    <table data-testid="ai-factors" className="w-full text-[11px]">
      <thead><tr className="text-left">{["Фактор", "Значение", "Сделок", "WR как у трейдера"].map((h) => <th key={h} className="label-x px-2 py-1">{h}</th>)}</tr></thead>
      <tbody>{rows.map((r) => (
        <tr key={`${r.f}${r.v}`} className="border-t border-zinc-900 font-mono">
          <td className="px-2 py-1">{r.f}</td><td className="px-2 py-1">{r.v}</td><td className="px-2 py-1">{r.n}</td>
          <td className={`px-2 py-1 ${r.wr > base ? "text-[#00E676]" : "text-[#FF3B30]"}`}>{r.wr}%</td>
        </tr>))}
      </tbody>
    </table>
  );
}

function Last({ rows }) {
  if (!rows?.length) return <div className="text-[10px] text-zinc-500">Решений ИИ ещё нет — появятся с новыми сделками трейдера.</div>;
  return (
    <div data-testid="ai-last" className="flex flex-col gap-0.5 font-mono text-[10px]">
      {rows.map((r) => { const [l, c] = DEC[r.ai.decision] || ["—", ""]; return (
        <div key={r.id} data-testid={`ai-dec-${r.id}`}>
          {r.opened_at?.slice(11, 19)} {r.asset} → <span className={c}>{l}</span> · трейдер {r.ai.p_copy ?? "—"}% / разворот {r.ai.p_rev ?? "—"}% (нужно {r.ai.be}%) · задержка≈{(r.ai.est_latency_ms / 1000).toFixed(1)}с
          {r.ai.why?.length > 0 && <span className="text-zinc-500"> · {r.ai.why.map((w) => `${w.f}: ${w.v}`).join(", ")}</span>}
        </div>); })}
    </div>
  );
}

export function AiTradeBox({ pid }) {
  const [d, setD] = useState(null);
  useEffect(() => {
    const load = () => api.get(`/special/projects/${pid}/ai`).then((r) => setD(r.data)).catch(() => {});
    load();
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [pid]);
  if (!d) return null;
  const s = d.stats;
  return (
    <div data-testid="ai-trade-box" className="border border-violet-500/40 bg-violet-500/5 p-2 flex flex-col gap-1.5">
      <div data-testid="ai-status" className="text-xs">
        {d.ready ? `ИИ обучен на ${d.n} сделках (средний WR как у трейдера ${d.base_wr}%) и дообучается после каждой новой` : `Обучение: ${d.n}/${d.min_n} сделок — пока ИИ копирует как у трейдера и запоминает исходы`}
      </div>
      <Ping pg={d.ping} p60={d.ping_60} />
      {s.n > 0 && (
        <div data-testid="ai-backtest" className="font-mono text-[11px]">
          Проверка по истории (каждая сделка — моделью, обученной только на прошлых): ИИ {pl(s.ai_pl)} против копии {pl(s.copy_pl)} · вошёл {s.taken} (WR {s.wr ?? "—"}%, разворотов {s.rev}) · пауз {s.pauses}
        </div>
      )}
      <Table rows={d.table} base={d.base_wr} />
      <Last rows={d.last} />
    </div>
  );
}
