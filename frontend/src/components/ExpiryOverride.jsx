import { useEffect, useState } from "react";
import { Timer } from "lucide-react";
import { Switch } from "@/components/ui/switch";

const PRESETS = [5, 15, 30, 60, 120, 180, 300];
const fmt = (s) => (s >= 60 && s % 60 === 0 ? `${s / 60}м` : `${s}с`);

export function ExpiryOverride({ c, onSave }) {
  const [v, setV] = useState(c.exp_override_s || 60);
  useEffect(() => { setV(c.exp_override_s || 60); }, [c.exp_override_s]);
  const on = !!c.exp_override;
  const commit = (sec) => {
    const n = Math.max(5, Math.min(14400, Math.round(Number(sec) || 0)));
    setV(n);
    if (n !== c.exp_override_s) onSave({ exp_override_s: n, exp_override: on || undefined }, `Экспирация канала: ${fmt(n)}`);
  };
  return (
    <span title="Своя экспирация канала: если включено — бот всегда ставит с этим временем, оно важнее экспирации из сигнала, плана, сессии и общих настроек"
      className={`flex items-center gap-1 text-[10px] ${on ? "text-[#F5A623]" : "text-zinc-400"}`}>
      <Timer size={11} />
      <Switch data-testid={`tg-channel-exp-on-${c.id}`} checked={on} className="scale-75 data-[state=checked]:bg-[#F5A623]"
        onCheckedChange={(x) => onSave({ exp_override: x, exp_override_s: Number(v) || 60 }, x ? `Своя экспирация ${fmt(Number(v) || 60)} включена` : "Своя экспирация выключена")} />
      <input data-testid={`tg-channel-exp-sec-${c.id}`} type="number" min={5} max={14400} value={v} list="exp-presets"
        onChange={(e) => setV(e.target.value)} onBlur={(e) => commit(e.target.value)} onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
        className="w-14 h-5 bg-transparent border border-zinc-800 px-1 font-mono [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none text-[10px] text-zinc-200 focus:outline-none focus:border-zinc-500" />
      <span>с</span>
      <datalist id="exp-presets">{PRESETS.map((p) => <option key={p} value={p}>{fmt(p)}</option>)}</datalist>
    </span>
  );
}
