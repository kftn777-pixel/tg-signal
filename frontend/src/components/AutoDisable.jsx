import { useState } from "react";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { RefreshCw } from "lucide-react";
import { api, call } from "@/lib/api";
import { Field, inputCls } from "@/components/kit";

function Forecast({ r }) {
  if (!r) return <span>История пока мала (нужно ≥30 сигналов) — подбор начнётся позже.</span>;
  const c = (x) => (x >= 0 ? "text-[#00E676]" : "text-[#FF3B30]");
  return (
    <span data-testid="auto-disable-forecast">
      По истории ({r.trades} сд. по $1): с автовыкл. <b className={c(r.profit)}>{r.profit > 0 ? "+" : ""}{r.profit}</b>, просадка {r.dd}, ровность {r.r2}
      {r.profit < 0 && r.base_profit < 0 && <span className="text-[#FF9500]"> (оба варианта в минусе — автовыкл. лишь сокращает убыток)</span>}
      {" · "}без него <b className={c(r.base_profit)}>{r.base_profit > 0 ? "+" : ""}{r.base_profit}</b>, просадка {r.base_dd}
    </span>
  );
}

export default function AutoDisable({ f, set, setF }) {
  const [busy, setBusy] = useState(false);
  const man = !!f.auto_disable_manual;
  const recalc = async () => {
    setBusy(true);
    const r = await call(() => api.post("/optimizer/autotune", { manual: man }), "Пересчитано по истории");
    if (r) setF((p) => ({ ...p, auto_disable_rec: r.rec, ...(man ? {} : { auto_disable_wr: r.auto_disable_wr, auto_disable_min: r.auto_disable_min }) }));
    setBusy(false);
  };
  const rec = f.auto_disable_rec;
  return (
    <div data-testid="auto-disable-box" className="col-span-2 grid grid-cols-2 gap-2 border border-zinc-800 p-2">
      <div className="col-span-2 flex items-center justify-between text-[11px]">
        <span className={man ? "text-zinc-400" : "text-[#00E676]"}>{man ? "Автовыкл. канала: ручные значения" : "Автовыкл. канала: авто по истории (обновляется каждый час)"}</span>
        <label className="flex items-center gap-1.5 text-zinc-400">ручные
          <Switch data-testid="auto-disable-manual" checked={man} onCheckedChange={(v) => setF((p) => ({ ...p, auto_disable_manual: v, ...(!v && p.auto_disable_rec ? { auto_disable_wr: p.auto_disable_rec.wr, auto_disable_min: p.auto_disable_rec.n } : {}) }))} className="scale-75 data-[state=checked]:bg-sky-500" />
        </label>
      </div>
      <div className="col-span-2 flex items-center justify-between border-t border-zinc-800 pt-1.5 text-[11px]">
        <span className={f.auto_recover === false ? "text-zinc-400" : "text-[#00E676]"}>Возврат канала к автоторговле при восстановлении WR</span>
        <label className="flex items-center gap-1.5 text-zinc-400">вкл
          <Switch data-testid="auto-recover" checked={f.auto_recover !== false} onCheckedChange={(v) => setF((p) => ({ ...p, auto_recover: v }))} className="scale-75 data-[state=checked]:bg-[#00E676]" />
        </label>
      </div>
      {[["auto_disable_wr", "Автовыкл. канала при WR < %"], ["auto_disable_min", "…по последним N сигналам"]].map(([k, l]) => (
        <Field key={k} label={l}>
          <Input data-testid={`setting-${k}`} type="number" step="any" disabled={!man} className={`${inputCls} ${man ? "" : "opacity-80"}`} value={f[k] ?? ""} onChange={(e) => set(k, e.target.value)} />
        </Field>
      ))}
      <div className="col-span-2 flex items-start justify-between gap-2 text-[10px] text-zinc-500">
        <div>
          {rec && <div className="text-zinc-300">Рекомендация: WR &lt; <b>{rec.wr}%</b> по последним <b>{rec.n}</b>{rec.wr === 0 ? " (автовыкл. не нужен)" : ""}</div>}
          <Forecast r={rec} />
          <div>Каналы с включёнными автонастройками получают свои значения.</div>
        </div>
        <button data-testid="auto-disable-recalc" disabled={busy} onClick={recalc} title="Пересчитать сейчас" className="border border-zinc-800 p-1 hover:bg-zinc-800"><RefreshCw size={11} className={busy ? "animate-spin" : ""} /></button>
      </div>
    </div>
  );
}
