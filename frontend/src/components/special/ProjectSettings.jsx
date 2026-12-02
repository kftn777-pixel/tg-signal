import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ExpVolSettings } from "@/components/special/ExpVolSettings";
import { Switch } from "@/components/ui/switch";
import { api, call } from "@/lib/api";
import { tr } from "@/lib/i18n";
import { ReverseModes } from "@/components/special/ReverseAnalysis";
import { PayoutBox, OwnAccount, ZoneToggle } from "@/components/special/ProjectExtras";
import { Field, StatusDot, btnDanger, btnPrimary, inputCls } from "@/components/kit";

function AccountSwitch({ p, onChange }) {
  const [busy, setBusy] = useState(false);
  const go = async (account) => {
    if (account === "real" && !window.confirm(tr("Переключить проект на РЕАЛЬНЫЙ счёт? Сделки пойдут реальными деньгами."))) return;
    setBusy(true);
    const r = await call(() => api.post(`/special/projects/${p.id}/account`, { account }), account === "real" ? "Проект на Real-счёте" : "Проект на Demo-счёте");
    setBusy(false);
    if (r) onChange();
  };
  const st = p.po;
  return (
    <div data-testid="special-account" className="flex flex-col gap-1">
      <div className="grid grid-cols-2 gap-1">
        {[["demo", "DEMO"], ["real", "REAL"]].map(([k, l]) => (
          <button key={k} data-testid={`special-account-${k}`} disabled={busy} onClick={() => go(k)}
            className={`h-9 text-xs font-mono font-semibold border transition-colors ${p.account === k ? (k === "real" ? "bg-[#FF3B30] text-white border-[#FF3B30]" : "bg-white text-black border-white") : "border-zinc-800 text-zinc-300 hover:bg-zinc-800"}`}>
            {l}
          </button>
        ))}
      </div>
      <div className="flex items-center gap-2 text-[11px] text-zinc-400">
        <StatusDot state={st.connected ? "on" : st.connecting || busy ? "wait" : "off"} />
        {st.connected ? `Подключён: ${st.account === "real" ? "Real" : "Demo"}` : busy ? "подключаю…" : "не подключён — подключится сам при первой сделке"}
        {st.error && <span className="text-[#FF9500] truncate">{st.error}</span>}
      </div>
      <p className="text-[10px] text-zinc-500">{p.has_ssid_demo || p.has_ssid_real ? "Для Demo/Real с сохранённым ниже своим SSID используется аккаунт проекта, иначе используются SSID" : "Используются SSID"} сохранённые один раз на панели Pocket Option (Demo и Real) — копировать ключи через F12 каждый раз не нужно, только когда Pocket Option завершит сессию.</p>
    </div>
  );
}

export default function ProjectSettings({ p, onChange }) {
  const [f, setF] = useState(p);
  const set = (k, v) => setF((x) => ({ ...x, [k]: v }));
  const save = async () => {
    const body = { reverse_mode: p.reverse_mode || "off", name: f.name, url: f.url, enabled: f.enabled, min_stake: Number(f.min_stake), max_stake: Number(f.max_stake), daily_stop: Number(f.daily_stop), vol_skip: f.vol_skip ?? true, vol_skip_main: f.vol_skip_main ?? true, min_payout: Number(f.min_payout ?? 80), payout_auto: f.payout_auto ?? true, zone_auto: !!f.zone_auto, zone_real: !!f.zone_real, exp_auto: f.exp_auto ?? true, exp_min_s: Number(f.exp_min_s || 0), exp_min_vol: f.exp_min_vol || "any", ahead: !!f.ahead };
    if (await call(() => api.put(`/special/projects/${p.id}`, body), "Проект сохранён")) onChange();
  };
  const del = async () => { if (window.confirm(tr("Удалить проект?")) && await call(() => api.delete(`/special/projects/${p.id}`), "Проект удалён")) onChange(true); };
  const num = (k, label) => <Field label={label}><Input data-testid={`special-${k}`} type="number" value={f[k]} onChange={(e) => set(k, e.target.value)} className={inputCls} /></Field>;
  return (
    <div data-testid="special-settings" className="flex flex-col gap-3 text-xs">
      <AccountSwitch p={p} onChange={onChange} />
      <ReverseModes p={p} onChange={onChange} />
      <label className="flex items-center justify-between">Копирование включено <Switch data-testid="special-enabled" checked={!!f.enabled} onCheckedChange={(v) => set("enabled", v)} /></label>
      <label className="flex items-center justify-between gap-2" title="Трейдер заранее говорит или пишет на экране время, направление и экспирацию («в 14:05 вверх на 1 минуту») — бот входит ровно в эту минуту, не дожидаясь, пока сделка появится на экране. Звук берётся из вкладки эфира при «Начать копирование».">
        <span>Сигнал заранее (экран + голос)<span className="block text-[10px] text-zinc-500">вход ровно в объявленную минуту, экспирация — как назвал трейдер</span></span>
        <Switch data-testid="special-ahead" checked={!!f.ahead} onCheckedChange={(v) => set("ahead", v)} className="data-[state=checked]:bg-violet-500" /></label>
      <label className="flex items-center justify-between" title="Перед входом бот меряет σ пары; если она в красной зоне по истории проекта — сделка не копируется">Пропуск по σ проекта (красная зона по сделкам проекта) <Switch data-testid="special-vol-skip" checked={f.vol_skip ?? true} onCheckedChange={(v) => set("vol_skip", v)} /></label>
      <ZoneToggle f={f} set={set} />
      <label className="flex items-center justify-between" title="Красная зона по истории основной панели: сначала эта пара, если мало сделок — её рынок (как фильтр на главной)">Пропуск по σ основной панели (история пары / рынка) <Switch data-testid="special-vol-skip-main" checked={f.vol_skip_main ?? true} onCheckedChange={(v) => set("vol_skip_main", v)} /></label>
      <ExpVolSettings pid={p.id} f={f} set={set} />
      <PayoutBox p={p} f={f} set={set} onChange={onChange} />
      <Field label="Название"><Input data-testid="special-name" value={f.name} onChange={(e) => set("name", e.target.value)} className={inputCls} /></Field>
      <Field label="Ссылка на эфир / канал"><Input data-testid="special-url" value={f.url} onChange={(e) => set("url", e.target.value)} className={inputCls} /></Field>
      <div className="grid grid-cols-3 gap-2">{num("min_stake", "Мин. ставка $")}{num("max_stake", "Макс. ставка $")}{num("daily_stop", "Стоп/день $ (0 — нет)")}</div>
      <p className="text-[10px] text-zinc-500">Ставка = сумма трейдера ÷ баланс трейдера на экране × ваш баланс (та же доля депозита), в пределах мин./макс. Общие фильтры бота (лимиты, расписание) здесь не действуют; красная зона σ — только если включены «Пропуск по σ проекта» и/или «Пропуск по σ основной панели».</p>
      <div className="flex gap-2">
        <Button data-testid="special-save" onClick={save} className={`${btnPrimary} flex-1`}>Сохранить</Button>
        <Button data-testid="special-delete" onClick={del} className={btnDanger}>Удалить</Button>
      </div>
      <OwnAccount p={p} onChange={onChange} />
      <p className="text-[10px] text-zinc-500">Баланс счёта проекта виден в Pocket Option; учёт проекта ведётся отдельно от остальных каналов.</p>
    </div>
  );
}
