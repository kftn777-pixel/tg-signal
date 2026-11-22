import { ReferenceArea } from "recharts";

export const CH_COLORS = ["#22D3EE", "#F472B6", "#FACC15", "#4ADE80", "#FB923C", "#C084FC", "#94A3B8"];

const score = (c, overall) => (c && c.n >= 8 && overall != null ? Math.max(-1, Math.min(1, (c.wr - overall) / 20)) : null);
const color = (sc) => (sc == null ? "transparent" : sc > 0 ? "#00E676" : "#FF3B30");
const alpha = (sc) => (sc == null ? 0 : 0.04 + 0.26 * Math.abs(sc));

export function yDomain(eq, keys) {
  let lo = Infinity, hi = -Infinity;
  eq.forEach((p) => keys.forEach((k) => { const v = p[k]; if (typeof v === "number") { lo = Math.min(lo, v); hi = Math.max(hi, v); } }));
  if (!isFinite(lo)) return [0, 1];
  const pad = (hi - lo) * 0.05 || 1;
  return [Math.floor(lo - pad), Math.ceil(hi + pad)];
}

// Background: upper half = hour of day, lower half = weekday; green favourable, red unfavourable; stronger = more so.
export function shadeAreas(eq, ts, [y0, y1]) {
  if (ts?.overall == null || eq.length < 2) return [];
  const mid = (y0 + y1) / 2, out = [];
  [["h", ts.hours, mid, y1], ["wd", ts.days, y0, mid]].forEach(([key, src, a, b]) => {
    for (let i = 0; i < eq.length;) {
      const v = eq[i][key];
      let j = i;
      while (j + 1 < eq.length && eq[j + 1][key] === v) j += 1;
      const sc = v == null ? null : score(src?.[String(v)], ts.overall);
      if (sc != null) out.push(<ReferenceArea key={`${key}${i}`} x1={eq[i].n} x2={eq[j].n === eq[i].n ? eq[j].n + 0.9 : eq[j].n} y1={a} y2={b} fill={color(sc)} fillOpacity={alpha(sc)} stroke="none" ifOverflow="hidden" />);
      i = j + 1;
    }
  });
  return out;
}

function Cell({ label, c, overall, testId }) {
  const sc = score(c, overall);
  return (
    <div data-testid={testId} title={c ? `${label}: ${c.n} сд · WR ${c.wr}%` : `${label}: нет данных`}
      className="flex-1 min-w-0 text-center text-[9px] font-mono py-0.5 border border-zinc-900 text-zinc-200"
      style={{ background: sc == null ? "transparent" : `${color(sc)}${Math.round(alpha(sc) * 2.4 * 255).toString(16).padStart(2, "0")}` }}>
      {label}
    </div>
  );
}

export function TimeStrip({ ts, prefix = "time" }) {
  if (ts?.overall == null) return null;
  return (
    <div data-testid={`${prefix}-strip`} className="flex flex-col gap-1 mt-1 text-[10px] text-zinc-500">
      <div>Фон графика: верх — время суток, низ — день недели ({ts.tz}). Зелёный — по истории WR выше среднего ({ts.overall}%), красный — ниже; чем ярче, тем сильнее. Нужно ≥8 сделок на ячейку.</div>
      <div className="flex">{Array.from({ length: 24 }, (_, h) => <Cell key={h} label={h} c={ts.hours[String(h)]} overall={ts.overall} testId={`${prefix}-hour-${h}`} />)}</div>
      <div className="flex">{ts.day_names.map((d, i) => <Cell key={d} label={d} c={ts.days[String(i)]} overall={ts.overall} testId={`${prefix}-day-${i}`} />)}</div>
    </div>
  );
}

// Label at the end of each split segment of a channel line.
export const endLabel = (eq, key, name, fill) => {
  let last = -1;
  eq.forEach((p, i) => { if (p[key] != null) last = i; });
  return function EndLabel({ x, y, index }) {
    if (index !== last) return null;
    return <text x={x - 4} y={y - 4} textAnchor="end" fill={fill} fontSize={9} fontFamily="JetBrains Mono">{name.slice(0, 18)}</text>;
  };
};
