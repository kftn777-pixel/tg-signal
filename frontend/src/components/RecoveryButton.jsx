import { useEffect, useState } from "react";
import { RotateCcw, AlertTriangle, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { Checkbox } from "@/components/ui/checkbox";
import { api, call } from "@/lib/api";
import { btnGhost, btnDanger } from "@/components/kit";

export const RecoveryButton = ({ refresh }) => {
  const [open, setOpen] = useState(false);
  const [preview, setPreview] = useState(null);
  const [job, setJob] = useState(null);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const running = job?.state === "running";
  const show = async () => {
    setOpen(true); setConfirmed(false); setPreview(null); setJob(null);
    const data = await call(() => api.get("/bot/recovery"));
    if (data) { setPreview(data); setJob(data.job); }
  };
  useEffect(() => {
    if (!open || !running) return;
    let cancelled = false;
    const timer = setInterval(async () => {
      const data = await call(() => api.get(`/bot/recovery/${job.id}`));
      if (data && !cancelled) { setJob(data); if (data.state !== "running") refresh(); }
    }, 2000);
    return () => { cancelled = true; clearInterval(timer); };
  }, [open, running, job?.id, refresh]);
  const run = async () => {
    setBusy(true);
    try { const data = await call(() => api.post("/bot/recover", { confirmation: "ENABLE_ALL_CHANNELS" })); if (data) { setJob(data); setConfirmed(false); refresh(); } }
    finally { setBusy(false); }
  };
  return <>
    <Button data-testid="bot-force-enable-button" onClick={show} className={`${btnDanger} h-auto min-h-9 whitespace-normal`}><RotateCcw size={14} className="mr-2 shrink-0" />Включить все каналы и восстановить торговлю</Button>
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent data-testid="bot-recovery-dialog" className="bg-zinc-950 border-zinc-800 text-zinc-100 max-w-xl w-[calc(100%_-_2rem)] max-h-[85vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle data-testid="bot-recovery-title">Принудительное включение каналов</DialogTitle>
          <DialogDescription data-testid="bot-recovery-description" className="text-zinc-400">Сначала — сверка с брокером. Затем — включение торговли по всем каналам и спецпроектам.</DialogDescription>
        </DialogHeader>
        {!preview ? <p data-testid="bot-recovery-loading" className="text-sm text-zinc-400">Загрузка состояния…</p> : <>
          <p data-testid="bot-recovery-counts" className="text-sm">Каналы: {preview.channels} · Спецпроекты: {preview.projects}</p>
          <div data-testid="bot-recovery-accounts" className="border-y border-zinc-800 py-2 text-xs space-y-2">
            {preview.accounts.map((a, i) => <div key={i} data-testid={`bot-recovery-account-${i}`} className="flex flex-wrap gap-2 justify-between"><span className="break-words min-w-0">{a.name}</span><span className={a.account === "real" ? "text-red-400" : "text-green-400"}>{a.account.toUpperCase()} · {a.connected ? "подключён" : a.configured ? "будет проверен" : "нет подключения"}</span></div>)}
          </div>
          <ul data-testid="bot-recovery-effects" className="text-xs text-zinc-300 list-disc pl-4 space-y-1">
            <li>Сброс текущих дневных лимитов, пауз после проигрышей, шага мартингейла и фокуса.</li>
            <li>Старая история больше не вызывает немедленное автоотключение; новые убытки учитываются.</li>
            <li>Действующие сделки и вся история сохраняются. Неподтверждённые заявки не повторяются.</li>
            <li>Выбор DEMO/REAL не меняется. Расписания, фильтры риска, порог WR и суммы ставок сохраняются.</li>
          </ul>
          <div data-testid="bot-recovery-warning" className="flex gap-2 text-xs text-amber-300 border border-amber-500/30 p-3"><AlertTriangle size={18} className="shrink-0" /><span>На счетах REAL новые сигналы смогут открыть сделки за реальные деньги. Неисправное подключение или неизвестный результат нельзя сбросить без проверки.</span></div>
          {job && <div data-testid="bot-recovery-result" aria-live="polite" className="text-xs space-y-1 border-t border-zinc-800 pt-3">
            <p data-testid="bot-recovery-stage" className="flex gap-2 items-center">{running && <Loader2 size={14} className="animate-spin" />}{job.stage}</p>
            {job.counts && <p data-testid="bot-recovery-summary">Подтверждено закрытых: {job.counts.settled || 0} · действующих: {(job.counts.active || 0) + (job.counts.broker_open || 0)} · на сверке: {job.counts.pending || 0} · локальных сбросов: {job.counts.local_reset || 0}</p>}
            {job.warnings?.map((w, i) => <p data-testid={`bot-recovery-issue-${i}`} key={i} className="text-amber-300">{w}</p>)}
          </div>}
          {!running && <label className="flex gap-2 items-start text-xs"><Checkbox data-testid="bot-recovery-confirm-checkbox" checked={confirmed} onCheckedChange={v => setConfirmed(v === true)} /><span>Подтверждаю включение всех каналов на указанных счетах и сброс текущих блокировок</span></label>}
          <div className="flex flex-wrap gap-2 justify-end">
            <Button data-testid="bot-recovery-cancel" onClick={() => setOpen(false)} className={btnGhost}>Закрыть</Button>
            <Button data-testid="bot-recovery-submit" disabled={!confirmed || busy || running} onClick={run} className={btnDanger}>{busy || running ? "Проверка…" : "Сверить и включить"}</Button>
          </div>
        </>}
      </DialogContent>
    </Dialog>
  </>;
};