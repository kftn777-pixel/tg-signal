import { useState } from "react";
import { RefreshCw } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Button } from "@/components/ui/button";
import { api, call } from "@/lib/api";
import { Field, inputCls, btnGhost } from "@/components/kit";

export function PayoutBox({ p, f, set, onChange }) {
  const [busy, setBusy] = useState(false);
  const auto = f.payout_auto ?? true;
  const rec = p.payout_rec;
  const tune = async () => { setBusy(true); if (await call(() => api.post(`/special/projects/${p.id}/payout-tune`), "Порог пересчитан по истории")) onChange(); setBusy(false); };
  return (
    <div data-testid="special-payout-box" className="flex flex-col gap-1.5 border border-zinc-800 p-2">
      <div className="flex items-center justify-between text-[11px]">
        <span className={auto ? "text-[#00E676]" : "text-zinc-400"}>{auto ? "Мин. выплата: авто по истории (каждый час)" : "Мин. выплата: ручная"}</span>
        <label className="flex items-center gap-1.5 text-zinc-400">ручная
          <Switch data-testid="special-payout-manual" checked={!auto} onCheckedChange={(v) => { set("payout_auto", !v); if (!v && rec) set("min_payout", rec.thr); }} className="scale-75 data-[state=checked]:bg-sky-500" />
        </label>
      </div>
      <Field label="Мин. выплата пары, % (0 — без фильтра)">
        <Input data-testid="special-min-payout" type="number" min={0} max={100} disabled={auto} className={inputCls} value={f.min_payout ?? 80} onChange={(e) => set("min_payout", e.target.value)} />
      </Field>
      <div className="flex items-start justify-between gap-2 text-[10px] text-zinc-500">
        <div data-testid="special-payout-rec">{rec
          ? <>Рекомендация: ≥ <b className="text-zinc-200">{rec.thr}%</b> · по истории ({rec.trades} из {rec.n} сд.) {rec.profit >= 0 ? "+" : ""}{rec.profit}$, просадка {rec.dd}$ · без фильтра {rec.base_profit >= 0 ? "+" : ""}{rec.base_profit}$</>
          : "Нужно ≥20 закрытых сделок проекта с известной выплатой — пока действует заданный порог."}</div>
        <button data-testid="special-payout-tune" disabled={busy} onClick={tune} title="Пересчитать сейчас" className="border border-zinc-800 p-1 hover:bg-zinc-800"><RefreshCw size={11} className={busy ? "animate-spin" : ""} /></button>
      </div>
    </div>
  );
}

function SsidRow({ p, acc, onChange }) {
  const [v, setV] = useState("");
  const has = p[`has_ssid_${acc}`];
  const save = async (ssid) => { if (await call(() => api.post(`/special/projects/${p.id}/ssid`, { account: acc, ssid }), ssid ? "SSID проекта сохранён" : "Проект снова использует SSID панели")) { setV(""); onChange(); } };
  return (
    <div className="flex items-center gap-1">
      <span className="w-12 font-mono text-[10px] text-zinc-400">{acc.toUpperCase()}</span>
      <Input data-testid={`special-ssid-${acc}`} value={v} onChange={(e) => setV(e.target.value)} placeholder={has ? "свой SSID сохранён — вставьте новый для замены" : "SSID другого аккаунта (необязательно)"} className={`${inputCls} flex-1`} />
      <Button data-testid={`special-ssid-${acc}-save`} disabled={!v.trim()} onClick={() => save(v.trim())} className={`${btnGhost} h-8`}>Сохр.</Button>
      {has && <Button data-testid={`special-ssid-${acc}-clear`} onClick={() => save("")} className={`${btnGhost} h-8`}>×</Button>}
    </div>
  );
}

export function OwnAccount({ p, onChange }) {
  const own = p.has_ssid_demo || p.has_ssid_real;
  return (
    <div data-testid="special-own-account" className="flex flex-col gap-1.5 border border-zinc-800 p-2">
      <div className="text-[11px]">{own ? <span className="text-sky-400">Проект торгует на своём аккаунте Pocket Option</span> : "Аккаунт Pocket Option: как на панели"}</div>
      <SsidRow p={p} acc="demo" onChange={onChange} />
      <SsidRow p={p} acc="real" onChange={onChange} />
      <p className="text-[10px] text-zinc-500">Можно вставить ключи (SSID) другого аккаунта Pocket Option — проект будет торговать на нём, не трогая основной. Пусто — используется SSID с панели Pocket Option. Ключи не показываются после сохранения.</p>
    </div>
  );
}
