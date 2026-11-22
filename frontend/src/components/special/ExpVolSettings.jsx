import { useEffect, useState } from "react";
import { Switch } from "@/components/ui/switch";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { inputCls } from "@/components/kit";

const LV = { low: "низкая σ", mid: "средняя σ", high: "высокая σ" };

function Table({ t }) {
  if (!t?.cuts) return <div data-testid="expvol-empty" className="text-[10px] text-zinc-500">Мало истории ({t?.trades ?? 0} сделок с σ) — таблица появится после ~10 сделок.</div>;
  return (
    <table data-testid="expvol-table" className="w-full text-[10px] font-mono border border-zinc-800">
      <thead><tr className="text-zinc-500"><th className="text-left px-1 font-normal">эксп.</th>{t.levels.map((l) => <th key={l} className="px-1 font-normal">{LV[l]}</th>)}</tr></thead>
      <tbody>
        {t.buckets.map((b) => (
          <tr key={b} className="border-t border-zinc-900">
            <td className="px-1 text-zinc-400">{b}</td>
            {t.levels.map((l) => {
              const c = t.cells[`${b}|${l}`];
              return <td key={l} data-testid={`expvol-cell-${b}-${l}`} className={`px-1 text-center ${!c ? "text-zinc-700" : c.danger ? "bg-red-500/15 text-[#FF3B30]" : c.n >= t.min_n ? "text-[#00E676]" : "text-zinc-400"}`}>{c ? `${c.wr}% (${c.n})` : "—"}</td>;
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function ExpVolSettings({ pid, f, set }) {
  const [t, setT] = useState(null);
  useEffect(() => { api.get(`/special/projects/${pid}/expvol`).then((r) => setT(r.data)).catch(() => {}); }, [pid]);
  return (
    <div data-testid="expvol-box" className="flex flex-col gap-1 border border-zinc-800 p-2">
      <label className="flex items-center justify-between" title="По истории проекта: короткие экспирации (до 3 мин) при той волатильности пары, где WR ниже 45% (от 8 сделок), пропускаются">
        ИИ: отсеивать короткую экспирацию по истории и σ <Switch data-testid="special-exp-auto" checked={f.exp_auto ?? true} onCheckedChange={(v) => set("exp_auto", v)} />
      </label>
      <Table t={t} />
      <div className="text-[10px] text-zinc-500">Красные клетки — сочетания, которые сейчас пропускаются (WR &lt; {t?.max_wr ?? 45}%, от {t?.min_n ?? 8} сделок). Уровни σ — трети истории проекта.</div>
      <div className="flex items-center gap-2 text-[11px]">
        <span className="text-zinc-400 shrink-0">Мин. экспирация вручную, с</span>
        <Input data-testid="special-exp-min" type="number" min={0} value={f.exp_min_s ?? 0} onChange={(e) => set("exp_min_s", e.target.value)} className={`${inputCls} h-7 w-20`} />
        <select data-testid="special-exp-min-vol" value={f.exp_min_vol || "any"} onChange={(e) => set("exp_min_vol", e.target.value)} className="h-7 bg-zinc-950 border border-zinc-800 text-[11px] px-1">
          <option value="any">всегда</option><option value="mid">при σ от средней</option><option value="high">только при высокой σ</option>
        </select>
      </div>
      <div className="text-[10px] text-zinc-500">0 = выключено. Пропущенные входы видны в статистике проекта.</div>
    </div>
  );
}
