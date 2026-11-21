import { useEffect, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/lib/api";
import VolBars from "@/components/VolBars";
import { shadeAreas, TimeStrip, yDomain } from "@/components/chart/TimeShade";

const LINES = { copy: ["Копия", "#00E676"], reverse: ["Разворот (вирт.)", "#38BDF8"] };

export default function ProjectChart({ pid, tick }) {
  const [d, setD] = useState(null);
  useEffect(() => { api.get(`/special/projects/${pid}/chart`).then((r) => setD(r.data)).catch(() => {}); }, [pid, tick]);
  const eq = d?.equity || [];
  const dom = yDomain(eq, Object.keys(LINES));
  return (
    <div data-testid="special-chart">
      <div className="flex gap-4 text-[11px] font-mono mb-1">
        {Object.entries(LINES).map(([k, [l, c]]) => <span key={k} style={{ color: c }}>— {l}: {eq.length ? `${eq[eq.length - 1][k] >= 0 ? "+" : ""}${eq[eq.length - 1][k]}` : "—"}</span>)}
      </div>
      <div className="h-56 border border-zinc-800 p-2" data-testid="special-equity-chart">
        {eq.length <= 1 ? <div className="h-full grid place-items-center text-xs text-zinc-500">[ СДЕЛОК ПОКА НЕТ ]</div> : (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={eq} syncId="special">
              <CartesianGrid stroke="#27272a" strokeDasharray="2 4" />
              <XAxis dataKey="n" type="number" domain={["dataMin", "dataMax"]} stroke="#71717a" fontSize={10} tickLine={false} />
              <YAxis stroke="#71717a" fontSize={10} tickLine={false} domain={dom} width={50} allowDataOverflow />
              {shadeAreas(eq, d?.time_stats, dom)}
              <ReferenceLine y={0} stroke="#52525b" />
              <Tooltip contentStyle={{ background: "#18181b", border: "1px solid #27272a", borderRadius: 2, fontSize: 11, fontFamily: "JetBrains Mono" }}
                formatter={(v, name) => [`$${v}`, LINES[name]?.[0] || name]} labelFormatter={(l) => `Сделка #${l}`} />
              {Object.entries(LINES).map(([k, [, c]]) => <Line key={k} type="stepAfter" dataKey={k} stroke={c} dot={false} strokeWidth={1.5} isAnimationActive={false} />)}
            </LineChart>
          </ResponsiveContainer>
        )}
      </div>
      {eq.length > 1 && <TimeStrip ts={d?.time_stats} />}
      {eq.length > 1 && <VolBars data={eq} summary={d?.vol_link} />}
    </div>
  );
}
