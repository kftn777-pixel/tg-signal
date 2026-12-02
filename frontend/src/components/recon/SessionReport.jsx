import { useEffect, useState } from "react";
import { Send, FileText, ListChecks } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { api, call } from "@/lib/api";
import { Panel, btnGhost } from "@/components/kit";

const isSession = (c) => /goodtrade/i.test(c.title || "");

export function SessionReport({ rows }) {
  const chans = (rows || []).filter(isSession);
  const [cid, setCid] = useState(null);
  const [on, setOn] = useState(true);
  const [parts, setParts] = useState(null);
  const id = cid ?? chans[0]?.id;
  useEffect(() => { api.get("/settings").then((r) => setOn(r.data.session_report !== false)).catch(() => {}); }, []);
  const toggle = async (v) => { if (await call(() => api.put("/settings", { session_report: v }), v ? "Разбор сессий включён" : "Разбор сессий выключен")) setOn(v); };
  const preview = () => (parts ? setParts(null) : api.get(`/recon/session/${id}`).then((r) => setParts(r.data.parts)).catch(() => setParts([])));
  const send = () => call(() => api.post(`/recon/session/${id}/send`), "Разбор сессии отправлен в Telegram");
  if (!chans.length) return null;
  return (
    <Panel testId="session-report" title="Разбор сессии в Telegram" icon={ListChecks}>
      <label className="flex items-center justify-between gap-3 text-xs">
        <span>
          После каждой сессии присылать разбор каждой сделки и итог
          <span className="block text-[10px] text-zinc-500">Сессия считается законченной, когда трейдер написал «закончим / на сегодня всё» или 40 минут нет сообщений. По каждой сделке: свеча Pocket Option, отчёт трейдера, наш вход, задержка и результат.</span>
        </span>
        <Switch data-testid="session-report-switch" checked={on} onCheckedChange={toggle} />
      </label>
      <select data-testid="session-report-channel" value={id ?? ""} onChange={(e) => { setCid(Number(e.target.value)); setParts(null); }}
        className="mt-2 w-full bg-zinc-950 border border-zinc-800 text-xs p-1.5">
        {chans.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
      </select>
      <div className="mt-2 flex flex-wrap gap-2">
        <Button data-testid="session-report-preview-btn" onClick={preview} className={btnGhost}><FileText className="w-3.5 h-3.5 mr-1" />{parts ? "Скрыть" : "Последняя сессия"}</Button>
        <Button data-testid="session-report-send-btn" onClick={send} className={btnGhost}><Send className="w-3.5 h-3.5 mr-1" />Отправить сейчас</Button>
      </div>
      {parts && (
        <pre data-testid="session-report-text" className="mt-2 max-h-96 overflow-y-auto scroll-thin whitespace-pre-wrap text-[11px] font-mono text-zinc-300 border border-zinc-800 p-2">
          {parts.length ? parts.join("\n\n———\n\n") : "За последние 14 часов сессии со сделками не найдено."}
        </pre>
      )}
    </Panel>
  );
}
