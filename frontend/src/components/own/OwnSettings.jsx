import { useState } from "react";
import { Brain, Trash2, History as HistoryIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { Checkbox } from "@/components/ui/checkbox";
import { api, call } from "@/lib/api";
import { tr } from "@/lib/i18n";
import { btnGhost, btnPrimary, btnDanger } from "@/components/kit";

const TFS = [60, 300, 900];

function Rules({ r }) {
  if (!r) return <div className="text-xs text-zinc-500">Правил пока нет — загрузите картинки и нажмите «Обучить».</div>;
  return (
    <div data-testid="own-rules" className="border border-zinc-800 p-2 flex flex-col gap-1 text-[11px]">
      <div className="flex flex-wrap gap-x-3 font-mono">
        <span className={r.direction === "call" ? "text-[#00E676]" : "text-[#FF3B30]"}>{r.direction === "call" ? "▲ ВВЕРХ" : "▼ ВНИЗ"}</span>
        <span className="text-zinc-300" data-testid="own-rules-expiry">экспирация: {r.expiry_mode === "stoch_halfwave" ? `по полуволне Stochastic ${(r.stoch || [14, 3, 3]).join(" ")} (считается на паре)` : `${r.expiry_candles} св.`}</span>
        <span className="text-zinc-300">ТФ скриншотов: {r.timeframe ? `M${r.timeframe / 60}` : "не виден → M1"}</span>
        {r.indicators?.length > 0 && <span className="text-sky-400">индикаторы: {r.indicators.join(", ")}</span>}
      </div>
      <div className="text-zinc-300">{r.summary}</div>
      <ul className="list-disc pl-4 text-zinc-400">{(r.rules_text || []).map((t) => <li key={t}>{t}</li>)}</ul>
    </div>
  );
}

function History({ d, reload }) {
  const h = d.history;
  const run = async () => { if (await call(() => api.post(`/own/signals/${d.id}/history`), "Проверка на истории запущена — займёт 5–15 минут")) setTimeout(reload, 1500); };
  return (
    <div data-testid="own-history" className="border border-zinc-800 p-2 flex flex-col gap-1 text-[11px]">
      <div className="flex items-center gap-2">
        <span className="flex-1 text-zinc-300">Проверка на истории (до 900 прошлых свечей, каждую ночь в 03:00 и после обучения)</span>
        <Button data-testid="own-history-btn" disabled={!d.rules || h?.running} onClick={run} className={`${btnGhost} h-7`}><HistoryIcon size={12} className="mr-1" />{h?.running ? "Идёт..." : "Проверить сейчас"}</Button>
      </div>
      <div data-testid="own-history-status" className="font-mono text-zinc-400">
        {h?.running ? `идёт с ${(h.started || "").slice(11, 16)} UTC — свечи Pocket Option грузятся по одной паре`
          : h?.at ? (h.error ? `ошибка: ${h.error}` : `${h.at.slice(5, 16).replace("T", " ")} UTC · ${h.pairs} пар·ТФ · ${h.n} входов · WR ${h.wr ?? "—"}% · ${Math.round((h.secs || 0) / 60)} мин`)
            : "ещё не проводилась"}
      </div>
    </div>
  );
}

export default function OwnSettings({ d, reload, onDeleted }) {
  const [desc, setDesc] = useState(d.description || "");
  const [busy, setBusy] = useState(false);
  const put = async (patch, ok) => { if (await call(() => api.put(`/own/signals/${d.id}`, patch), ok)) reload(); };
  const train = async () => { setBusy(true); if (desc !== d.description) await api.put(`/own/signals/${d.id}`, { description: desc }); await call(() => api.post(`/own/signals/${d.id}/train`), "ИИ изучил картинки и составил правила"); setBusy(false); reload(); };
  const del = async () => { if (window.confirm(tr("Удалить свой сигнал? История сделок останется в статистике.")) && await call(() => api.delete(`/own/signals/${d.id}`), "Сигнал удалён")) onDeleted(); };
  const tfs = d.timeframes || TFS;
  const toggleTf = (t) => put({ timeframes: tfs.includes(t) ? tfs.filter((x) => x !== t) : [...tfs, t].sort((a, b) => a - b) });
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <span className="label-x">Пояснение: что за ситуация и куда входить</span>
        <Textarea data-testid="own-desc" value={desc} onChange={(e) => setDesc(e.target.value)} onBlur={() => desc !== d.description && put({ description: desc }, "Пояснение сохранено")} rows={3}
          className="rounded-sm bg-zinc-950 border-zinc-800 text-xs" placeholder="Например: после 3 красных свечей RSI ниже 30 и свеча-молот у поддержки — вход вверх на 1 свечу" />
      </div>
      <Button data-testid="own-train-btn" disabled={busy || (!d.images.length && !desc.trim())} onClick={train} className={btnPrimary}><Brain size={12} className="mr-1" />{busy ? "ИИ изучает ситуацию..." : d.rules ? "Переобучить" : d.images.length ? "Обучить по картинкам" : "Обучить по описанию"}</Button>
      <Rules r={d.rules && { ...d.rules, rules_text: d.rules_text }} />
      <History d={d} reload={reload} />
      <label className="flex items-center gap-2 text-xs"><Switch data-testid="own-active" checked={!!d.active} disabled={!d.rules} onCheckedChange={(v) => put({ active: v }, v ? "Мониторинг 24/7 включён" : "Мониторинг выключен")} className="scale-75 data-[state=checked]:bg-[#00E676] data-[state=unchecked]:bg-zinc-700" />Искать ситуацию 24/7 (раз в минуту, 20 пар с лучшей выплатой)</label>
      <label className="flex items-center gap-2 text-xs"><Switch data-testid="own-real" checked={!!d.real} onCheckedChange={(v) => put({ real: v }, v ? "Лучшие пары будут торговать в Pocket Option" : "Только виртуально")} className="scale-75 data-[state=checked]:bg-[#00E676] data-[state=unchecked]:bg-zinc-700" />Ставить в Pocket Option по «лучшим» парам (новые и средние — только внутренний демо-счёт)</label>
      <div className="flex items-center gap-3 text-xs">
        <span className="text-zinc-400">Таймфреймы:</span>
        {TFS.map((t) => <label key={t} className="flex items-center gap-1"><Checkbox data-testid={`own-tf-${t}`} checked={tfs.includes(t)} onCheckedChange={() => toggleTf(t)} className="rounded-none h-3.5 w-3.5" />M{t / 60}</label>)}
      </div>
      <Button data-testid="own-delete" onClick={del} className={btnDanger}><Trash2 size={12} className="mr-1" />Удалить сигнал</Button>
      <p className="text-[10px] text-zinc-500">Каждое срабатывание приходит в Telegram («Избранное») с картинкой свечей, играет на внутреннем демо-счёте и попадает в статистику и графики терминала как отдельный канал «Свой: {d.name}».</p>
    </div>
  );
}
