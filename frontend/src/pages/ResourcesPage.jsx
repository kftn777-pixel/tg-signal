import { useEffect, useState } from "react";
import { Gauge, Server, History, Snail } from "lucide-react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import TopBar from "@/components/TopBar";
import { Panel } from "@/components/kit";
import { api } from "@/lib/api";

const tip = { background: "#18181b", border: "1px solid #27272a", borderRadius: 2, fontSize: 11, fontFamily: "JetBrains Mono" };
const RANGES = [[1, "1 ч"], [6, "6 ч"], [24, "24 ч"], [168, "7 дн"]];
const gb = (b) => (b / 2 ** 30).toFixed(2);
const CHARTS = [
  { key: "cpu", title: "CPU, % лимита", lines: [["cpu", "#38bdf8", "среднее"], ["cpu_max", "#f97316", "пик"]] },
  { key: "mem", title: "Память, МБ", lines: [["mem_mb", "#a78bfa", "RAM"]] },
  { key: "lag", title: "Задержка сервера и сети, мс", lines: [["lag", "#f43f5e", "цикл сервера"], ["mongo", "#22c55e", "база"], ["po", "#eab308", "пинг PO"]] },
  { key: "net", title: "Сеть, кбит/с", lines: [["net_kbps", "#14b8a6", "трафик"]] },
];

function Card({ label, value, sub, testId, warn }) {
  return (
    <div data-testid={testId} className="border border-zinc-800 p-2">
      <div className="text-[10px] uppercase tracking-wider text-zinc-500">{label}</div>
      <div className={`font-mono text-lg ${warn ? "text-[#FF9500]" : "text-zinc-100"}`}>{value}</div>
      {sub && <div className="text-[10px] text-zinc-500">{sub}</div>}
    </div>
  );
}

function Now({ rows }) {
  if (!rows?.length) return <div className="text-xs text-zinc-500">Первые замеры появятся через 15 секунд.</div>;
  return rows.map((r) => (
    <div key={r.host} className="flex flex-col gap-1">
      {rows.length > 1 && <div className="text-[10px] font-mono text-zinc-500">{r.host}</div>}
      <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-8 gap-2">
        <Card testId="res-now-cpu" label="CPU" value={`${r.cpu_pct}%`} sub={`${r.cpu_cores} из ${r.cpu_limit} ядер`} warn={r.cpu_pct > 80} />
        <Card testId="res-now-mem" label="Память" value={`${gb(r.mem)} ГБ`} sub={`из ${gb(r.mem_limit)} ГБ`} warn={r.mem / r.mem_limit > 0.8} />
        <Card testId="res-now-lag" label="Цикл сервера" value={`${r.lag_ms} мс`} sub="задержка обработки" warn={r.lag_ms > 100} />
        <Card testId="res-now-mongo" label="База" value={`${r.mongo_ms ?? "—"} мс`} sub="ответ MongoDB" warn={r.mongo_ms > 20} />
        <Card testId="res-now-po" label="Пинг PO" value={`${r.po_ms ?? "нет"} мс`} sub="до api-eu.po.market" warn={!r.po_ms || r.po_ms > 150} />
        <Card testId="res-now-net" label="Сеть" value={`${Math.round(((r.rx_bps + r.tx_bps) * 8) / 1000)} кбит/с`} sub="вход + выход" />
        <Card testId="res-now-disk" label="Диск" value={`${gb(r.disk_used)} ГБ`} sub={`из ${gb(r.disk_total)} ГБ`} warn={r.disk_used / r.disk_total > 0.85} />
        <Card testId="res-now-tasks" label="Задачи" value={r.tasks} sub={`потоков ${r.threads}`} />
      </div>
    </div>
  ));
}

function Charts({ hours }) {
  const [d, setD] = useState(null);
  useEffect(() => {
    const f = () => api.get(`/resources/history?hours=${hours}`).then((r) => setD(r.data)).catch(() => {});
    f(); const t = setInterval(f, 30000);
    return () => clearInterval(t);
  }, [hours]);
  if (!d) return null;
  if (!d.points.length) return <div data-testid="res-history-empty" className="text-xs text-zinc-500">История пока пуста.</div>;
  const fmtT = (t) => new Date(t * 1000).toLocaleString([], hours > 24 ? { day: "2-digit", hour: "2-digit", minute: "2-digit" } : { hour: "2-digit", minute: "2-digit" });
  return (
    <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
      {CHARTS.map((c) => (
        <div key={c.key} data-testid={`res-chart-${c.key}`} className="border border-zinc-800 p-2">
          <div className="text-[11px] text-zinc-400 mb-1">{c.title}</div>
          <div className="h-40">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={d.points}>
                <CartesianGrid stroke="#27272a" strokeDasharray="2 4" />
                <XAxis dataKey="t" tickFormatter={fmtT} stroke="#71717a" fontSize={9} tickLine={false} minTickGap={40} />
                <YAxis stroke="#71717a" fontSize={9} tickLine={false} width={44} />
                <Tooltip contentStyle={tip} labelFormatter={fmtT} />
                {c.lines.map(([k, col, name]) => <Line key={k} dataKey={k} name={name} stroke={col} dot={false} strokeWidth={1.4} isAnimationActive={false} connectNulls />)}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      ))}
    </div>
  );
}

function Recommend() {
  const [r, setR] = useState(null);
  useEffect(() => { api.get("/resources/recommend").then((x) => setR(x.data)).catch(() => {}); }, []);
  if (!r) return null;
  if (!r.vcpu) return <ul data-testid="vps-notes" className="text-xs text-zinc-400">{r.notes.map((n) => <li key={n}>{n}</li>)}</ul>;
  const n = r.now;
  return (
    <div data-testid="vps-recommend" className="flex flex-col gap-3">
      <div className="grid grid-cols-2 md:grid-cols-5 gap-2">
        <Card testId="vps-cpu" label="Процессор" value={`${r.vcpu} vCPU`} sub="выделенные, ≥3.5 ГГц" />
        <Card testId="vps-ram" label="Память" value={`${r.ram_gb} ГБ`} sub="RAM" />
        <Card testId="vps-disk" label="Диск" value={`${r.disk_gb} ГБ`} sub="NVMe SSD" />
        <Card testId="vps-net" label="Канал" value={`${r.net_mbps} Мбит/с`} sub="без лимита трафика" />
        <Card testId="vps-loc" label="Где" value="Европа" sub={r.location} />
      </div>
      <div data-testid="vps-basis" className="text-[11px] font-mono text-zinc-500">
        По {r.samples} замерам: CPU p95 {n.cpu_cores_p95} / пик {n.cpu_cores_max} ядра из {n.cpu_limit}; память пик {n.mem_peak_gb} ГБ из {n.mem_limit_gb};
        задержка цикла p95 {n.lag_p95_ms} мс (пик {n.lag_max_ms}); база {n.db_gb} ГБ; пинг PO {n.po_ping_ms ?? "—"} мс; копий сервера {n.hosts}.
      </div>
      <ul data-testid="vps-notes" className="text-xs text-zinc-300 list-disc pl-4 flex flex-col gap-1">{r.notes.map((x) => <li key={x}>{x}</li>)}</ul>
    </div>
  );
}

function Stalls() {
  const [d, setD] = useState(null);
  useEffect(() => {
    const f = () => api.get("/resources/stalls").then((r) => setD(r.data)).catch(() => {});
    f(); const t = setInterval(f, 30000);
    return () => clearInterval(t);
  }, []);
  if (!d) return null;
  if (!d.items.length) return <div data-testid="res-stalls-empty" className="text-xs text-[#00E676]">С последнего запуска сервер ни разу не замирал дольше 1 секунды.</div>;
  return (
    <div data-testid="res-stalls" className="flex flex-col gap-1 max-h-72 overflow-y-auto scroll-thin">
      {d.items.map((x) => (
        <div key={x.at} className="text-[11px] font-mono border-b border-zinc-800 pb-1">
          <span className="text-zinc-500">{new Date(x.at).toLocaleTimeString()}</span> <span className="text-[#FF9500]">{x.ms ? `${(x.ms / 1000).toFixed(1)} с` : "> 1 с"}</span> — <span className="text-zinc-200">{x.where}</span>
          <div className="text-[10px] text-zinc-600 truncate" title={x.stack.join(" → ")}>{x.stack.slice(-3).join(" → ")}</div>
        </div>
      ))}
    </div>
  );
}

export default function ResourcesPage() {
  const [hours, setHours] = useState(24);
  const [now, setNow] = useState(null);
  useEffect(() => {
    const f = () => api.get("/resources/now").then((r) => setNow(r.data)).catch(() => {});
    f(); const t = setInterval(f, 15000);
    return () => clearInterval(t);
  }, []);
  return (
    <div className="w-full min-h-screen bg-zinc-950 p-4 lg:p-6 text-zinc-100">
      <TopBar />
      <div className="flex flex-col gap-4">
        <Panel testId="res-now" title="Загрузка сейчас · обновляется каждые 15 с" icon={Gauge}><Now rows={now} /></Panel>
        <Panel testId="res-history" title="История загрузки" icon={History}>
          <div className="flex gap-1 mb-2">
            {RANGES.map(([h, l]) => (
              <button key={h} data-testid={`res-range-${h}`} onClick={() => setHours(h)}
                className={`px-2 py-0.5 text-[11px] border transition-colors ${hours === h ? "border-white bg-zinc-800" : "border-zinc-800 text-zinc-400 hover:bg-zinc-900"}`}>{l}</button>
            ))}
          </div>
          <Charts hours={hours} />
        </Panel>
        <Panel testId="res-stalls-panel" title="Что тормозило сервер (замирания > 1 с)" icon={Snail}><Stalls /></Panel>
        <Panel testId="res-vps" title="Какой VPS нужен для работы без лагов и задержек" icon={Server}><Recommend /></Panel>
      </div>
    </div>
  );
}
