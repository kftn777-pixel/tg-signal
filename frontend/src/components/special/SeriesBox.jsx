import { useState } from "react";
import { RefreshCw } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Button } from "@/components/ui/button";
import { api, call } from "@/lib/api";
import { Field, inputCls, btnGhost } from "@/components/kit";

const v = (x, suf = "") => (x == null ? "—" : `${x}${suf}`);

function Fact({ sv }) {
  const st = sv.state || {}, f = sv.fact || {};
  const paused = st.paused_until && st.paused_until * 1000 > Date.now();
  return (
    <div data-testid="series-fact" className="grid grid-cols-2 gap-x-3 gap-y-0.5 text-[11px] font-mono text-zinc-400">
      <span>Сейчас: {paused ? <b className="text-[#FF9500]">пауза до {new Date(st.paused_until * 1000).toLocaleTimeString().slice(0, 5)}</b> : <b className="text-zinc-100">серия {st.n || 0}/10, {st.pnl >= 0 ? "+" : ""}{st.pnl || 0}$</b>}</span>
      <span>Серий сегодня: <b className="text-zinc-100">{st.today || 0}{sv.max_day ? ` / ${sv.max_day}` : ""}</b></span>
      <span>Серий в сутки (факт): <b className="text-zinc-100">{v(f.per_day)}</b></span>
      <span>Всего серий: <b className="text-zinc-100">{f.series || 0}</b></span>
      <span>Ср. пауза после минуса: <b className="text-zinc-100">{v(f.pause_neg_avg, " мин")}</b></span>
      <span>Ср. пауза после плюса: <b className="text-zinc-100">{v(f.pause_pos_avg, " мин")}</b></span>
    </div>
  );
}

function Rec({ r }) {
  if (!r) return <div className="text-[10px] text-zinc-500">Нужно ≥30 сделок проекта (реальных или виртуальных) — пока действуют значения ниже.</div>;
  return (
    <div data-testid="series-rec" className="text-[10px] text-zinc-400">
      По истории ({r.n} сд., {r.days} дн.): пауза после минуса <b className="text-zinc-100">{r.pause_loss} мин</b> (×до 4 при сильном минусе), после плюса <b className="text-zinc-100">{r.pause_win} мин</b>,
      серий в сутки <b className="text-zinc-100">{r.max_day || "без лимита"}</b> (в среднем {r.series_per_day}) → <b className={r.profit >= 0 ? "text-[#00E676]" : "text-[#FF3B30]"}>{r.profit >= 0 ? "+" : ""}{r.profit}$</b>, просадка {r.dd}$ · без серий {r.base_profit >= 0 ? "+" : ""}{r.base_profit}$
    </div>
  );
}

export function SeriesBox({ p, onChange }) {
  const sv = p.series_view || {};
  const [f, setF] = useState({ auto: sv.auto ?? true, max_day: sv.max_day ?? 0, pause_loss: sv.pause_loss ?? 30, pause_win: sv.pause_win ?? 0 });
  const [busy, setBusy] = useState(false);
  const save = async (next = f) => { if (await call(() => api.post(`/special/projects/${p.id}/series`, { auto: next.auto, max_day: parseInt(next.max_day, 10) || 0, pause_loss: Number(next.pause_loss), pause_win: Number(next.pause_win) }), "Настройки серий сохранены")) onChange(); };
  const tune = async () => { setBusy(true); if (await call(() => api.post(`/special/projects/${p.id}/series-tune`), "Пересчитано по истории")) onChange(); setBusy(false); };
  const num = (k, label) => (
    <Field label={label}><Input data-testid={`series-${k}`} type="number" min={0} disabled={f.auto} className={inputCls} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></Field>
  );
  return (
    <div data-testid="series-box" className="flex flex-col gap-2 border border-sky-900/60 p-2 mt-1">
      <Fact sv={sv} />
      <div className="flex items-center justify-between text-[11px]">
        <span className={f.auto ? "text-[#00E676]" : "text-zinc-400"}>{f.auto ? "Пауза и серии: авто по истории (каждый час)" : "Пауза и серии: ручные"}</span>
        <label className="flex items-center gap-1.5 text-zinc-400">ручные
          <Switch data-testid="series-manual" checked={!f.auto} onCheckedChange={(m) => { const n = { ...f, auto: !m }; setF(n); if (!m) save(n); }} className="scale-75 data-[state=checked]:bg-sky-500" />
        </label>
      </div>
      <div className="grid grid-cols-3 gap-2">
        {num("pause_loss", "Пауза после минуса, мин")}
        {num("pause_win", "Пауза после плюса, мин")}
        {num("max_day", "Серий в сутки (0 — без лимита)")}
      </div>
      <div className="flex items-start justify-between gap-2">
        <Rec r={sv.rec} />
        <div className="flex gap-1 shrink-0">
          {!f.auto && <Button data-testid="series-save" onClick={() => save()} className={`${btnGhost} h-7 text-[11px]`}>Сохранить</Button>}
          <button data-testid="series-tune" disabled={busy} onClick={tune} title="Пересчитать сейчас" className="border border-zinc-800 p-1 hover:bg-zinc-800"><RefreshCw size={11} className={busy ? "animate-spin" : ""} /></button>
        </div>
      </div>
    </div>
  );
}
