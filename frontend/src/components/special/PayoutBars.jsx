import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

const col = (v, thr, dim) => (v == null ? "transparent" : v >= thr ? (dim ? "#00E67699" : "#00E676") : (dim ? "#FF3B3099" : "#FF3B30"));

export default function PayoutBars({ p, slot, setSlot }) {
  const bars = p?.bars || [];
  const thr = p?.thr ?? 80;
  return (
    <div data-testid="special-payout-bars" className="mt-2">
      <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono mb-1">
        <span className="text-zinc-300">Средняя выплата PO (по моим сделкам) за</span>
        {[5, 15].map((m) => (
          <button key={m} data-testid={`payout-slot-${m}`} onClick={() => setSlot(m)}
            className={`px-2 py-0.5 border ${slot === m ? "border-zinc-200 text-zinc-100 bg-zinc-800" : "border-zinc-800 text-zinc-500 hover:text-zinc-200"}`}>{m} мин</button>
        ))}
        <span className="text-zinc-500" data-testid="payout-legend">яркий — текущий актив трейдера {p?.asset ? `(${p.asset})` : ""}, бледный — среднее по всем активам · порог {thr}%: зелёный ≥, красный &lt;</span>
      </div>
      <div className="h-32 border border-zinc-800 p-2" data-testid="payout-bars-chart">
        {!bars.length ? <div className="h-full grid place-items-center text-xs text-zinc-500">[ НЕТ ДАННЫХ О ВЫПЛАТАХ ]</div> : (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={bars} barGap={1}>
              <CartesianGrid stroke="#27272a" strokeDasharray="2 4" vertical={false} />
              <XAxis dataKey="t" stroke="#71717a" fontSize={9} tickLine={false} minTickGap={30} />
              <YAxis stroke="#71717a" fontSize={10} tickLine={false} width={50} domain={[(m) => Math.max(0, Math.floor(Math.min(m, thr) - 5)), 100]} unit="%" />
              <ReferenceLine y={thr} stroke="#FACC15" strokeDasharray="4 3" />
              <Tooltip cursor={{ fill: "#27272a55" }} contentStyle={{ background: "#18181b", border: "1px solid #27272a", borderRadius: 2, fontSize: 11, fontFamily: "JetBrains Mono" }}
                formatter={(v, k, it) => [v == null ? "—" : `${v}% (${k === "cur" ? it.payload.n_cur : it.payload.n} сд.)`, k === "cur" ? `Актив ${p.asset}` : "Все активы"]} />
              <Bar dataKey="cur" isAnimationActive={false}>{bars.map((b) => <Cell key={`c${b.t}`} fill={col(b.cur, thr)} />)}</Bar>
              <Bar dataKey="all" isAnimationActive={false}>{bars.map((b) => <Cell key={`a${b.t}`} fill={col(b.all, thr, true)} />)}</Bar>
            </BarChart>
          </ResponsiveContainer>
        )}
      </div>
    </div>
  );
}
