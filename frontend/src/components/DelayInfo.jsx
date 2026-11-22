import { Gauge, Zap } from "lucide-react";

const sign = (v) => `${v > 0 ? "+" : ""}${v}`;

export function DelaySummary({ d, testId = "delay-summary" }) {
  if (!d || !d.n) return <div data-testid={testId} className="text-[10px] text-zinc-500">Задержка от входа трейдера: пока нет сделок, открытых по экрану.</div>;
  return (
    <div data-testid={testId} className="flex flex-wrap gap-x-4 gap-y-0.5 text-[11px] font-mono">
      <span className="text-zinc-300"><Gauge size={11} className="inline mr-1" />задержка от трейдера: ср. {d.lag_avg} с · макс. {d.lag_max} с ({d.n} сд.)</span>
      {d.compared > 0 && <>
        <span className="text-[#FF3B30]">проиграно из-за задержки: {d.lost}</span>
        <span className="text-[#00E676]">выиграно благодаря: {d.saved}</span>
        <span className={d.impact >= 0 ? "text-[#00E676]" : "text-[#FF3B30]"}>влияние на P/L: {sign(d.impact)}$ (по {d.compared} сд.)</span>
      </>}
    </div>
  );
}

export function delayCell(r) {
  const d = r.delay;
  if (!d) return "—";
  const hyp = d.hyp_result ? ` · у трейдера ${d.hyp_result === "win" ? "W" : d.hyp_result === "loss" ? "L" : "D"}` : "";
  return `${d.lag_s}с${hyp}`;
}

export function SpeedTips({ sp }) {
  if (!sp) return null;
  const b = sp.breakdown || {};
  const part = (l, v) => v != null && <span>{l}: <b className="text-zinc-200">{v} мс</b></span>;
  return (
    <div data-testid="special-speed" className="flex flex-col gap-2 text-[11px]">
      <div className="flex flex-wrap gap-x-4 font-mono text-zinc-400" data-testid="special-speed-breakdown">
        {part("кадр → сервер", b.upload_ms)}{part("ИИ читает экран", b.ai_ms)}{part("фильтры", b.checks_ms)}{part("ставка в PO", b.order_ms)}
        {b.ai_ms == null && <span>разбивка появится после первой скопированной сделки</span>}
      </div>
      <ol className="flex flex-col gap-1">
        {sp.tips.map((t, i) => (
          <li key={t.title} data-testid={`special-speed-tip-${i}`} className="flex gap-1.5"><Zap size={11} className="mt-0.5 shrink-0 text-[#FACC15]" /><span><b className="text-zinc-100">{t.title}:</b> <span className="text-zinc-400">{t.text}</span></span></li>
        ))}
      </ol>
    </div>
  );
}
