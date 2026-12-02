import { useCallback, useEffect, useState } from "react";
import { ClipboardCheck } from "lucide-react";
import { api } from "@/lib/api";
import TopBar from "@/components/TopBar";
import { Panel } from "@/components/kit";
import { ReconSummary } from "@/components/recon/ReconSummary";
import { ReconTable } from "@/components/recon/ReconTable";
import { ReconControls } from "@/components/recon/ReconControls";
import { ReconReport } from "@/components/recon/ReconReport";
import { SessionReport } from "@/components/recon/SessionReport";

const wr = (v) => (v == null ? "—" : `${v}%`);

function Channels({ rows, sel, setSel }) {
  return (
    <Panel testId="recon-channels" title="Каналы Telegram" icon={ClipboardCheck}>
      <div className="-mx-3 -mb-3 divide-y divide-zinc-800 max-h-[75vh] overflow-y-auto scroll-thin">
        {rows.length === 0 && <div className="p-4 text-xs text-zinc-500 font-mono">[ НЕТ КАНАЛОВ ]</div>}
        {rows.map((c) => (
          <button key={String(c.id)} data-testid={`recon-ch-${c.id}`} onClick={() => setSel(c.id)}
            className={`w-full text-left px-3 py-2 text-xs transition-colors ${sel === c.id ? "bg-zinc-800" : "hover:bg-zinc-900"}`}>
            <div className="truncate text-zinc-200">{c.title}</div>
            <div className="font-mono text-[10px] text-zinc-500">
              {c.summary ? `${c.summary.trades} сд. · трейдер ${wr(c.summary.trader_wr)} · мы ${wr(c.summary.our_wr)} · вошли ${wr(c.summary.coverage)}` : "история не загружена"}
              {c.candle_sync && <span className="text-violet-400"> · вход на закрытии свечи</span>}
            </div>
          </button>
        ))}
      </div>
    </Panel>
  );
}

export default function ReconPage() {
  const [rows, setRows] = useState([]);
  const [sel, setSel] = useState(null);
  const [d, setD] = useState(null);
  const loadList = useCallback(() => api.get("/recon/channels").then((r) => {
    setRows(r.data);
    setSel((s) => s ?? (r.data.find((c) => /goodtrade/i.test(c.title || "")) || r.data[0])?.id ?? null);
  }).catch(() => {}), []);
  const loadOne = useCallback(() => { if (sel != null) api.get(`/recon/${sel}`).then((r) => setD(r.data)).catch(() => {}); }, [sel]);
  useEffect(() => { loadList(); }, [loadList]);
  useEffect(() => { setD(null); loadOne(); }, [loadOne]);
  useEffect(() => {
    if (!d?.job || d.job.done) return undefined;
    const t = setInterval(() => { loadOne(); loadList(); }, 3000);
    return () => clearInterval(t);
  }, [d, loadOne, loadList]);
  const ch = rows.find((c) => c.id === sel);
  return (
    <div className="w-full min-h-screen bg-zinc-950 p-4 lg:p-6 text-zinc-100">
      <TopBar />
      <main data-testid="recon-page" className="grid gap-4 lg:grid-cols-[280px_1fr]">
        <div className="flex flex-col gap-4"><Channels rows={rows} sel={sel} setSel={setSel} /><ReconReport /><SessionReport rows={rows} /></div>
        <div className="flex flex-col gap-4 min-w-0">
          {ch && <ReconControls key={`${ch.id}-${d?.summary?.days || 7}`} ch={ch} initDays={d?.summary?.days} job={d?.job} onChange={() => { loadOne(); loadList(); }} />}
          <ReconSummary s={d?.summary} />
          <ReconTable rows={d?.trades || []} tz={d?.summary?.tz} />
        </div>
      </main>
    </div>
  );
}
