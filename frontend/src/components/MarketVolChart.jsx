import { useEffect, useState } from "react";
import { Area, AreaChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { api } from "@/lib/api";
import { locale } from "@/lib/i18n";

const hm = (t) => new Date(t).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });

function MarketChart({ m }) {
  const data = m.series.map((x) => ({ t: x.t * 1000, v: x.v }));
  const max = Math.max(m.limit || 0, ...data.map((d) => d.v)) * 1.1 || 1;
  return (
    <div data-testid={`market-chart-${m.key}`} className="border border-zinc-800 p-2">
      <div className="flex justify-between text-[11px] mb-1">
        <span className="font-semibold">{m.title}</span>
        <span className="text-zinc-500 font-mono">{m.ind === "atr" ? "ATR" : "BBW"} · красная зона ≥ {m.limit != null ? m.limit.toFixed(3) : "—"}</span>
      </div>
      <div className="h-28">
        {data.length ? (
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: -20 }}>
              <XAxis dataKey="t" type="number" domain={["dataMin", "dataMax"]} tickFormatter={hm} minTickGap={30} tick={{ fontSize: 9, fill: "#71717a" }} />
              <YAxis domain={[0, max]} tick={{ fontSize: 9, fill: "#71717a" }} tickFormatter={(v) => v.toFixed(2)} />
              {m.limit != null && <ReferenceArea y1={m.limit} y2={max} fill="#FF3B30" fillOpacity={0.12} />}
              {m.limit != null && <ReferenceLine y={m.limit} stroke="#FF3B30" strokeDasharray="3 3" />}
              <Tooltip contentStyle={{ background: "#09090b", border: "1px solid #27272a", fontSize: 11 }} labelFormatter={hm} formatter={(v) => [v.toFixed(4), m.ind === "atr" ? "ATR" : "BBW"]} />
              <Area type="monotone" dataKey="v" stroke="#00E676" fill="#00E676" fillOpacity={0.08} strokeWidth={1.5} dot={false} isAnimationActive={false} />
            </AreaChart>
          </ResponsiveContainer>
        ) : <div className="h-full grid place-items-center text-[11px] text-zinc-500">рынок сегодня закрыт — данных нет</div>}
      </div>
    </div>
  );
}

export default function MarketVolChart({ open, onOpenChange }) {
  const [d, setD] = useState(null);
  useEffect(() => { if (open) api.get("/volatility/markets/history").then((r) => setD(r.data)).catch(() => {}); }, [open]);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent data-testid="market-vol-dialog" className="max-w-3xl bg-zinc-950 border-zinc-800">
        <DialogHeader><DialogTitle>Волатильность рынков за сегодня</DialogTitle></DialogHeader>
        <p className="text-[11px] text-zinc-400">Красная зона: уровень, при котором у бота начинались серии проигрышей. Если истории сделок мало, красной считается верхняя 20% часть уровней за день. Свечи по 1 минуте, точка каждые 5 минут.</p>
        {d ? <div className="grid sm:grid-cols-2 gap-2">{d.markets.map((m) => <MarketChart key={m.key} m={m} />)}</div>
          : <div className="text-xs text-zinc-500">загрузка…</div>}
      </DialogContent>
    </Dialog>
  );
}
