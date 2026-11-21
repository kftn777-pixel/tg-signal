import { useCallback, useEffect, useState } from "react";
import { Activity, CheckCircle2, ScrollText, Stethoscope, XCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import TopBar from "@/components/TopBar";
import { Panel, btnGhost, btnPrimary, inputCls } from "@/components/kit";
import { api, call } from "@/lib/api";
import { Navigate } from "react-router-dom";
import { useAuth } from "@/context/AuthContext";

const LV = { error: "text-[#FF3B30]", warn: "text-[#FF9500]", warning: "text-[#FF9500]", info: "text-zinc-300", WARNING: "text-[#FF9500]", ERROR: "text-[#FF3B30]", CRITICAL: "text-[#FF3B30]" };
const ts = (s) => new Date(s.endsWith("Z") || s.includes("+") ? s : `${s}Z`).toLocaleString();

function Diagnose() {
  const [d, setD] = useState(null);
  const [cl, setCl] = useState(null);
  const load = useCallback(async () => {
    try {
      setD((await api.get("/logs/diagnose")).data);
      setCl((await api.get("/logs/cluster")).data);
    } catch { /* shown by guard */ }
  }, []);
  useEffect(() => { load(); }, [load]);
  const fix = async (action) => { if (await call(() => api.post("/logs/fix", { action }), "Готово")) load(); };
  if (!d) return <div className="text-xs text-zinc-500">проверяю…</div>;
  return (
    <div data-testid="logs-diagnose" className="flex flex-col gap-3">
      {d.checks.map((c) => (
        <div key={c.key} data-testid={`diag-${c.key}`} className={`border p-3 flex gap-3 items-start ${c.ok ? "border-zinc-800" : "border-[#FF3B30]/50 bg-[#FF3B30]/5"}`}>
          {c.ok ? <CheckCircle2 size={16} className="text-[#00E676] mt-0.5" /> : <XCircle size={16} className="text-[#FF3B30] mt-0.5" />}
          <div className="flex-1 text-xs">
            <div className="font-semibold">{c.title}</div>
            <div className="text-zinc-400 font-mono">{c.detail}</div>
            {c.hint && <div className="text-zinc-300 mt-1">Рекомендация: {c.hint}</div>}
          </div>
          {c.fix && <Button data-testid={`diag-fix-${c.key}`} onClick={() => fix(c.fix)} className={btnPrimary}>Исправить</Button>}
        </div>
      ))}
      <div className="text-xs">
        <div className="label-x mb-1">Повторяющиеся ошибки за 24 ч</div>
        {d.errors.length === 0 && <div className="text-zinc-500 font-mono">[ ОШИБОК НЕТ ]</div>}
        {d.errors.map((e, i) => (
          <div key={i} data-testid={`diag-error-${i}`} className="border-t border-zinc-900 py-1.5">
            <span className="font-mono text-[#FF3B30] mr-2">×{e.count}</span><span className="text-zinc-500 mr-2">{e.source}</span>{e.message}
            {e.hint && <div className="text-zinc-400 text-[11px]">→ {e.hint}</div>}
          </div>
        ))}
      </div>
      {cl && (
        <div data-testid="diag-cluster" className="text-[11px] text-zinc-500 font-mono">
          <span>Этот сервер:</span> {cl.instance} · <span>{cl.leader ? "главный (держит Telegram и Pocket Option)" : "пересылает запросы главному"}</span> · <span>Главный сервер:</span> {cl.lease?.holder} · <span>аренда до</span> {cl.lease?.expires && ts(cl.lease.expires)}
        </div>
      )}
      <p className="text-[11px] text-zinc-500">Самовосстановление работает само: каждые 2 минуты бот проверяет Telegram и Pocket Option и переподключает то, что отвалилось, — каждое действие записывается в журнал.</p>
      <Button data-testid="diag-refresh" onClick={load} className={`${btnGhost} self-start`}>Проверить снова</Button>
    </div>
  );
}

function Events() {
  const [rows, setRows] = useState([]);
  const [f, setF] = useState({ source: "", level: "" });
  const load = useCallback(async () => {
    const q = new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString();
    try { setRows((await api.get(`/logs/events?${q}`)).data); } catch { /* ignore */ }
  }, [f]);
  useEffect(() => { load(); const t = setInterval(load, 10000); return () => clearInterval(t); }, [load]);
  const sel = (k, opts) => (
    <select data-testid={`events-filter-${k}`} value={f[k]} onChange={(e) => setF((x) => ({ ...x, [k]: e.target.value }))} className="h-8 bg-zinc-950 border border-zinc-800 text-xs px-2">
      {opts.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select>
  );
  return (
    <div data-testid="logs-events" className="flex flex-col gap-2">
      <div className="flex gap-2">
        {sel("source", [["", "все источники"], ["telegram", "Telegram"], ["pocket", "Pocket Option"], ["special", "Спецпроекты"], ["server", "Сервер"]])}
        {sel("level", [["", "все уровни"], ["error", "ошибки"], ["warn", "предупреждения"], ["info", "инфо"]])}
      </div>
      <div className="max-h-[60vh] overflow-y-auto scroll-thin text-[11px]">
        {rows.length === 0 && <div className="text-zinc-500 font-mono py-3">[ ЗАПИСЕЙ НЕТ ]</div>}
        {rows.map((r) => (
          <div key={r.id} data-testid={`event-${r.id}`} className="border-t border-zinc-900 py-1.5">
            <span className="font-mono text-zinc-500 mr-2">{ts(r.at)}</span>
            <span className={`font-mono uppercase mr-2 ${LV[r.level]}`}>{r.level}</span>
            <span className="text-zinc-500 mr-2">{r.source}{r.email ? ` · ${r.email}` : ""}</span>
            <span className={LV[r.level]}>{r.message}</span>
            {r.detail && <div data-no-i18n className="text-zinc-500 font-mono break-all">{r.detail}</div>}
            {r.hint && <div className="text-zinc-300">→ {r.hint}</div>}
          </div>
        ))}
      </div>
    </div>
  );
}

function System() {
  const [rows, setRows] = useState([]);
  const [q, setQ] = useState("");
  const load = useCallback(async () => {
    try { setRows((await api.get(`/logs/system${q ? `?q=${encodeURIComponent(q)}` : ""}`)).data); } catch { /* ignore */ }
  }, [q]);
  useEffect(() => { load(); }, [load]);
  return (
    <div data-testid="logs-system" className="flex flex-col gap-2">
      <div className="flex gap-2">
        <Input data-testid="system-search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="поиск в логе (например telegram)" className={inputCls} />
        <Button data-testid="system-refresh" onClick={load} className={btnGhost}>Обновить</Button>
      </div>
      <div data-no-i18n className="max-h-[60vh] overflow-y-auto scroll-thin text-[11px] font-mono">
        {rows.length === 0 && <div className="text-zinc-500 py-3">[ ПУСТО ]</div>}
        {rows.map((r, i) => (
          <div key={i} className="border-t border-zinc-900 py-1 whitespace-pre-wrap break-all">
            <span className="text-zinc-500 mr-2">{ts(r.at)}</span><span className={`mr-2 ${LV[r.level]}`}>{r.level}</span><span className="text-zinc-500 mr-2">{r.logger}</span>{r.message}
          </div>
        ))}
      </div>
    </div>
  );
}

export default function LogsPage() {
  const { user } = useAuth();
  if (user && !user.is_admin) return <Navigate to="/" replace />;
  return (
    <div className="w-full min-h-screen bg-zinc-950 p-4 lg:p-6 text-zinc-100">
      <TopBar />
      <Panel testId="logs-panel" title="Журнал и самодиагностика" icon={ScrollText}>
        <Tabs defaultValue="diag">
          <TabsList className="bg-zinc-900 mb-3">
            <TabsTrigger data-testid="logs-tab-diag" value="diag"><Stethoscope size={12} className="mr-1" />Диагностика</TabsTrigger>
            <TabsTrigger data-testid="logs-tab-events" value="events"><Activity size={12} className="mr-1" />События и ошибки</TabsTrigger>
            <TabsTrigger data-testid="logs-tab-system" value="system"><ScrollText size={12} className="mr-1" />Технический лог</TabsTrigger>
          </TabsList>
          <TabsContent value="diag"><Diagnose /></TabsContent>
          <TabsContent value="events"><Events /></TabsContent>
          <TabsContent value="system"><System /></TabsContent>
        </Tabs>
      </Panel>
    </div>
  );
}
