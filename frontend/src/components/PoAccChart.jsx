import { useEffect, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, fmt } from "@/lib/api";
import { CH_COLORS } from "@/components/chart/TimeShade";

const tip = { background: "#18181b", border: "1px solid #27272a", borderRadius: 2, fontSize: 11, fontFamily: "JetBrains Mono" };

export default function PoAccChart({ a }) {
  const [d, setD] = useState(null);
  useEffect(() => { api.get(`/po-accounts/${a.id}/chart`).then((r) => setD(r.data)).catch(() => {}); }, [a.id, a.connected]);
  if (!d) return null;
  if (!d.trades) return <div data-testid={`poacc-chart-empty-${a.id}`} className="text-[10px] font-mono text-zinc-500">[ СДЕЛОК НА ЭТОМ СЧЁТЕ ЕЩЁ НЕ БЫЛО ]</div>;
  const name = Object.fromEntries(d.channels.map((c) => [c.key, c.title]));
  return (
    <div data-testid={`poacc-chart-${a.id}`} className="flex flex-col gap-1">
      <div className="flex flex-wrap gap-x-3 text-[10px] font-mono">
        <span className="text-zinc-100">— Баланс {fmt(d.balance)}</span>
        <span className={d.profit >= 0 ? "text-[#00E676]" : "text-[#FF3B30]"}>бот: {d.profit >= 0 ? "+" : ""}{fmt(d.profit)} за {d.trades} сд.</span>
        {d.channels.map((c, i) => <span key={c.key} style={{ color: CH_COLORS[i % CH_COLORS.length] }} data-testid={`poacc-chart-ch-${a.id}-${c.id}`}>┄ {c.title}: {c.profit >= 0 ? "+" : ""}{fmt(c.profit)}</span>)}
      </div>
      <div className="h-40">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={d.points}>
            <CartesianGrid stroke="#27272a" strokeDasharray="2 4" />
            <XAxis dataKey="n" stroke="#71717a" fontSize={9} tickLine={false} />
            <YAxis yAxisId="b" stroke="#71717a" fontSize={9} tickLine={false} width={52} domain={["auto", "auto"]} />
            <YAxis yAxisId="p" orientation="right" stroke="#52525b" fontSize={9} tickLine={false} width={44} domain={["auto", "auto"]} />
            <ReferenceLine yAxisId="p" y={0} stroke="#3f3f46" />
            <Tooltip contentStyle={tip} labelFormatter={(l) => `Сделка #${l}`} formatter={(v, k) => [fmt(v), k === "balance" ? "Баланс" : name[k] || k]} />
            <Line yAxisId="b" type="stepAfter" dataKey="balance" stroke="#FAFAFA" dot={false} strokeWidth={1.8} isAnimationActive={false} />
            {d.channels.map((c, i) => <Line key={c.key} yAxisId="p" type="stepAfter" dataKey={c.key} stroke={CH_COLORS[i % CH_COLORS.length]} strokeDasharray="4 3" dot={false} strokeWidth={1.2} connectNulls isAnimationActive={false} />)}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <div className="text-[9px] text-zinc-600">Белая линия — баланс счёта (левая шкала), пунктир — накопленная прибыль каждого канала (правая шкала). Пополнения и снятия в графике не учитываются.</div>
    </div>
  );
}
