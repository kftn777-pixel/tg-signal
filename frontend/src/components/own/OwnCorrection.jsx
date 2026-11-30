import { useCallback, useEffect, useState } from "react";
import { Search, Undo2 } from "lucide-react";
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer } from "recharts";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { api, call } from "@/lib/api";
import { btnGhost } from "@/components/kit";

const wrCls = (v) => (v == null ? "text-zinc-500" : v >= 55 ? "text-[#00E676]" : v >= 48 ? "text-[#F5A623]" : "text-[#FF3B30]");
const pl = (v) => <span className={v >= 0 ? "text-[#00E676]" : "text-[#FF3B30]"}>{v >= 0 ? "+" : ""}{v}</span>;

function Score({ s, label, testId }) {
  if (!s) return null;
  return (
    <div data-testid={testId} className="border border-zinc-800 p-2 font-mono text-[11px]">
      <div className="label-x">{label}</div>
      <div>сделок {s.n} · WR <span className={wrCls(s.wr)}>{s.wr ?? "—"}%</span> · прибыль {pl(s.profit)} ставок</div>
      <div className="text-zinc-500">обучение {s.train.n} сд. {pl(s.train.profit)} · проверка {s.test.n} сд. {pl(s.test.profit)}</div>
    </div>
  );
}

function Losses({ a }) {
  return (
    <div data-testid="own-losses" className="flex flex-col gap-2">
      <Score s={a.score} label={`Правила на истории (${a.series} пар×ТФ)`} testId="own-losses-score" />
      <div className="label-x">Что чаще всего ведёт к проигрышу</div>
      {a.bad.length === 0 ? <div className="text-[11px] text-zinc-500">Явных причин нет — проигрыши распределены равномерно (или мало сделок).</div> : (
        <table className="w-full text-[11px] font-mono">
          <tbody>{a.bad.map((r) => (
            <tr key={r.f + r.v} data-testid={`own-loss-factor-${r.f}-${r.v}`} className="border-t border-zinc-900">
              <td className="px-1 py-0.5 text-zinc-400">{r.f}</td><td className="px-1">{r.v}</td><td className="px-1">{r.n} сд., минусов {r.losses}</td><td className={`px-1 ${wrCls(r.wr)}`}>WR {r.wr}%</td>
            </tr>))}
          </tbody>
        </table>)}
      {a.good.length > 0 && <div className="text-[11px] text-zinc-400">Лучше всего: {a.good.map((r) => `${r.f} ${r.v} (WR ${r.wr}%, ${r.n})`).join(" · ")}</div>}
      {a.losers.length > 0 && (
        <details className="text-[11px]"><summary className="cursor-pointer text-zinc-400">Последние проигрыши ({a.losers.length})</summary>
          <div className="font-mono text-[10px] text-zinc-500 max-h-40 overflow-y-auto scroll-thin">
            {a.losers.map((l, i) => <div key={i}>{l.time ? new Date(l.time * 1000).toLocaleString("ru-RU", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "—"} {l.asset.replace("_otc", " OTC")} M{l.tf / 60} · эксп {l.exp} св. · %K {l.k} · провал {l.dip ?? "—"} · тело {l.body} · тренд {l.trend}%</div>)}
          </div>
        </details>)}
    </div>
  );
}

function Correction({ c, onToggle, onRollback }) {
  const pct = c.total ? Math.round((c.iter / c.total) * 100) : 0;
  return (
    <div data-testid="own-corr" className="flex flex-col gap-2 border-t border-zinc-800 pt-2">
      <label className="flex items-center justify-between gap-3 text-xs">
        <span>Коррекция правил
          <span className="block text-[10px] text-zinc-500">100 итераций: ИИ меняет пороги, экспирацию и часы торговли и ищет максимум прибыли на первых 70% истории. Новые правила применяются, только если они лучше и на последних 30% свечей, которых он не видел. После ночной проверки на истории коррекция повторяется сама.</span>
        </span>
        <Switch data-testid="own-corr-switch" checked={!!c.on} onCheckedChange={onToggle} />
      </label>
      {c.running && (
        <div data-testid="own-corr-progress" className="text-[11px] font-mono">
          Итерация {c.iter}/{c.total}
          <div className="h-1.5 bg-zinc-800 mt-1"><div className="h-full bg-violet-500 transition-[width]" style={{ width: `${pct}%` }} /></div>
        </div>)}
      {c.error && <div data-testid="own-corr-error" className="text-[11px] text-[#FF3B30]">{c.error}</div>}
      {c.log?.length > 0 && (
        <div className="h-28" data-testid="own-corr-chart">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={c.log}>
              <XAxis dataKey="i" tick={{ fontSize: 9, fill: "#71717a" }} />
              <YAxis tick={{ fontSize: 9, fill: "#71717a" }} width={30} />
              <Tooltip contentStyle={{ background: "#09090b", border: "1px solid #27272a", fontSize: 10 }} formatter={(v, n) => [v, n === "best" ? "лучшая оценка" : "попытка"]} labelFormatter={(i) => `итерация ${i}`} />
              <Line dataKey="fit" stroke="#52525b" dot={false} strokeWidth={1} isAnimationActive={false} />
              <Line dataKey="best" stroke="#a855f7" dot={false} strokeWidth={2} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>)}
      <div className="grid sm:grid-cols-2 gap-2">
        <Score s={c.before} label="До коррекции" testId="own-corr-before" />
        <Score s={c.after || c.best} label={c.running ? "Лучшее сейчас" : "После коррекции"} testId="own-corr-after" />
      </div>
      {c.reason && <div data-testid="own-corr-reason" className={`text-[11px] ${c.applied ? "text-[#00E676]" : "text-[#F5A623]"}`}>{c.reason}</div>}
      {c.changes?.length > 0 && <ul data-testid="own-corr-changes" className="text-[11px] list-disc pl-4 text-zinc-300">{c.changes.map((x) => <li key={x}>{x}</li>)}</ul>}
      {c.rules_text?.length > 0 && <div className="text-[10px] text-zinc-500">Сейчас в работе: {c.rules_text.join(" · ")}</div>}
      {c.can_rollback && <Button data-testid="own-corr-rollback" onClick={onRollback} className={btnGhost}><Undo2 className="w-3.5 h-3.5 mr-1" />Вернуть правила до коррекции</Button>}
    </div>
  );
}

export default function OwnCorrection({ d, reload }) {
  const [a, setA] = useState(null);
  const [c, setC] = useState(null);
  const [busy, setBusy] = useState(false);
  const loadC = useCallback(() => api.get(`/own/signals/${d.id}/correction`).then((r) => setC(r.data)).catch(() => {}), [d.id]);
  useEffect(() => { setA(null); loadC(); }, [loadC]);
  useEffect(() => {
    if (!c?.running) return undefined;
    const t = setInterval(loadC, 2000);
    return () => clearInterval(t);
  }, [c?.running, loadC]);
  useEffect(() => { if (c && !c.running && c.finished) reload?.(); }, [c?.finished]); // eslint-disable-line react-hooks/exhaustive-deps
  const analyze = async () => { setBusy(true); const r = await call(() => api.get(`/own/signals/${d.id}/losses`)); setBusy(false); if (r) setA(r); };
  const toggle = async (on) => { if (await call(() => api.post(`/own/signals/${d.id}/correction`, { on }), on ? "Коррекция запущена: 100 итераций" : "Коррекция выключена")) loadC(); };
  const rollback = async () => { if (await call(() => api.post(`/own/signals/${d.id}/correction/rollback`), "Правила возвращены")) { loadC(); reload?.(); } };
  return (
    <div className="flex flex-col gap-2">
      <Button data-testid="own-losses-btn" disabled={busy} onClick={analyze} className={btnGhost}><Search className="w-3.5 h-3.5 mr-1" />{busy ? "Разбираю…" : "Разобрать проигрышные сделки"}</Button>
      {a && <Losses a={a} />}
      {c && <Correction c={c} onToggle={toggle} onRollback={rollback} />}
    </div>
  );
}
