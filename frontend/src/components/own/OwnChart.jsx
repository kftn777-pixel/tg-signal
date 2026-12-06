import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, fmt } from "@/lib/api";

const G = "#00E676", R = "#FF3B30";

export default function OwnChart({ d }) {
  const [s, setS] = useState(null);
  useEffect(() => {
    setS(null);
    api.get(`/stats/detail?channel_id=${encodeURIComponent(`own:${d.id}`)}&days=30`)
      .then((r) => setS(r.data)).catch(() => setS({ error: true }));
  }, [d.id, d.trained_at]);
  if (!s) return <div className="text-xs text-zinc-500 font-mono">[ ЗАГРУЗКА... ]</div>;
  if (s.error) return <div className="text-xs text-zinc-500">Статистика пока недоступна.</div>;
  const eq = (s.history || []).map((h, i) => ({ ...h, n: i + 1 }));
  const m = s.summary || {};
  return (
    <div data-testid="own-chart" className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] font-mono">
        <span className="text-zinc-400">сделок: <b className="text-zinc-100">{m.trades ?? 0}</b></span>
        <span className="text-zinc-400">винрейт: <b className="text-zinc-100">{m.wr == null ? "—" : `${fmt(m.wr, 1)}%`}</b></span>
        <span className="text-zinc-400">результат: <b style={{ color: (m.profit ?? 0) >= 0 ? G : R }}>{fmt(m.profit ?? 0)}</b></span>
        <Link to="/stats" className="ml-auto text-zinc-400 hover:text-white underline decoration-dotted">вся статистика</Link>
      </div>
      {eq.length === 0 ? (
        <div data-testid="own-chart-empty" className="text-[11px] text-zinc-500 font-mono">[ СДЕЛОК ПОКА НЕТ — СИГНАЛ ЖДЁТ СВОЮ СИТУАЦИЮ ]</div>
      ) : (
        <div className="h-40">
          <ResponsiveContainer>
            <LineChart data={eq}>
              <XAxis dataKey="n" hide />
              <YAxis tick={{ fontSize: 10, fill: "#71717a" }} width={46} />
              <Tooltip contentStyle={{ background: "#09090b", border: "1px solid #27272a", fontSize: 11 }}
                labelFormatter={(l) => `Сделка #${l}`}
                formatter={(v, n, p) => [`${fmt(v)} · ${p.payload.asset} ${p.payload.dir === "call" ? "▲" : "▼"} ${p.payload.result}`, "Итого"]} />
              <ReferenceLine y={0} stroke="#3f3f46" />
              <Line type="stepAfter" dataKey="cum" stroke="#a1a1aa" strokeWidth={1.2} dot={false} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
      <p className="text-[10px] text-zinc-500">Кривая результата ставки по всем парам и таймфреймам этого сигнала за 30 дней. Сигналы рождаются внутри системы по котировкам Pocket Option — Telegram для этого не нужен.</p>
    </div>
  );
}
