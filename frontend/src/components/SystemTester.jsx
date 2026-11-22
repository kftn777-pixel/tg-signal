import { useState } from "react";
import { Stethoscope, CheckCircle2, AlertTriangle, XCircle, Wrench } from "lucide-react";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { api, call } from "@/lib/api";
import { btnGhost, btnPrimary } from "@/components/kit";

const ICON = { ok: [CheckCircle2, "text-[#00E676]"], warn: [AlertTriangle, "text-[#F5A623]"], fail: [XCircle, "text-[#FF3B30]"] };

function Row({ c, rerun }) {
  const [I, col] = ICON[c.level];
  const [busy, setBusy] = useState(false);
  const fix = async () => { setBusy(true); const r = await call(() => api.post("/tester/fix", { action: c.fix })); setBusy(false); if (r) { rerun(); } };
  return (
    <div data-testid={`tester-check-${c.key}`} className="flex gap-2 px-2 py-1.5 border-t border-zinc-900 first:border-t-0">
      <I size={14} className={`${col} shrink-0 mt-0.5`} />
      <div className="flex-1 min-w-0 flex flex-col gap-0.5">
        <div className="text-xs"><b className="text-zinc-100">{c.title}</b> <span className="text-zinc-400">— {c.detail}</span></div>
        {c.hint && <div data-testid={`tester-hint-${c.key}`} className="text-[11px] text-zinc-300 border-l-2 border-zinc-700 pl-2">Что сделать: {c.hint}</div>}
      </div>
      {c.fix && <Button data-testid={`tester-fix-${c.key}`} disabled={busy} onClick={fix} className={`${btnGhost} h-7 shrink-0`}><Wrench size={11} className="mr-1" />{busy ? "..." : "Исправить"}</Button>}
    </div>
  );
}

export function SystemTester() {
  const [open, setOpen] = useState(false);
  const [demo, setDemo] = useState(false);
  const [res, setRes] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = async () => { setBusy(true); const r = await call(() => api.post("/tester/run", { demo_trade: demo })); setBusy(false); if (r) setRes(r); };
  const order = { fail: 0, warn: 1, ok: 2 };
  return (
    <>
      <button data-testid="tester-open-btn" onClick={() => setOpen(true)} title="Проверить работоспособность системы" className="flex items-center gap-1 text-[11px] px-2 py-1 border border-zinc-800 text-zinc-300 hover:bg-zinc-800 transition-colors">
        <Stethoscope size={12} /> Тест системы
      </button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent data-testid="tester-dialog" className="rounded-sm bg-zinc-950 border-zinc-800 max-w-2xl w-[95vw] max-h-[90vh] overflow-y-auto grid-cols-1 [&>*]:min-w-0">
          <DialogHeader><DialogTitle>Тест системы</DialogTitle></DialogHeader>
          <p className="text-[11px] text-zinc-400">Проверяет сервер, Telegram и каналы, Pocket Option (подключение, SSID, котировки), ИИ-распознавание, лимиты и паузы, отдельные счета, YouTube и свои сигналы. При неисправности — причина, что сделать и кнопка «Исправить», где это возможно.</p>
          <label className="flex items-center gap-2 text-xs">
            <Checkbox data-testid="tester-demo-trade" checked={demo} onCheckedChange={(v) => setDemo(!!v)} className="rounded-none h-3.5 w-3.5" />
            Сделать тестовую ставку $1 на DEMO-счёте (проверка всей цепочки до Pocket Option; на REAL не ставится)
          </label>
          <Button data-testid="tester-run-btn" disabled={busy} onClick={run} className={btnPrimary}>{busy ? "Проверяю... (до 40 с)" : res ? "Проверить ещё раз" : "Запустить проверку"}</Button>
          {res && (
            <div className="flex flex-col gap-2">
              <div data-testid="tester-verdict" className={`text-sm font-semibold ${res.ok ? (res.checks.some((c) => c.level === "warn") ? "text-[#F5A623]" : "text-[#00E676]") : "text-[#FF3B30]"}`}>
                {res.verdict} <span className="text-[10px] font-mono text-zinc-500 font-normal">· {res.checks.length} проверок · {res.secs} с</span>
              </div>
              <div data-testid="tester-results" className="border border-zinc-800">
                {[...res.checks].sort((a, b) => order[a.level] - order[b.level]).map((c) => <Row key={c.key} c={c} rerun={run} />)}
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}
