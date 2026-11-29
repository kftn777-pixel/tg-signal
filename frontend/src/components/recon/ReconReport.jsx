import { useEffect, useState } from "react";
import { Send, FileText } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { api, call } from "@/lib/api";
import { Panel, btnGhost } from "@/components/kit";

export function ReconReport() {
  const [d, setD] = useState(null);
  const [show, setShow] = useState(false);
  const load = () => api.get("/recon/day-report").then((r) => setD(r.data)).catch(() => {});
  useEffect(() => { load(); }, []);
  const toggle = async (on) => { if (await call(() => api.put("/settings", { recon_report: on }), on ? "Вечерний отчёт сверки включён" : "Вечерний отчёт сверки выключен")) load(); };
  const send = () => call(() => api.post("/recon/day-report/send"), "Отчёт сверки отправлен в Telegram");
  if (!d) return null;
  return (
    <Panel testId="recon-report" title="Отчёт сверки в Telegram" icon={Send}>
      <label className="flex items-center justify-between gap-3 text-xs">
        <span>
          Каждый вечер в {String(d.hour).padStart(2, "0")}:00 присылать итог сверки дня
          <span className="block text-[10px] text-zinc-500">По каждому каналу: WR трейдера по свечам Pocket Option, наши входы (точно / поздно / против) и пропущенные входы с причиной. Приходит в «Избранное» Telegram вместе с дневным отчётом.</span>
          {!d.daily_report && <span data-testid="recon-report-daily-off" className="block text-[10px] text-[#FF9500]">Дневной отчёт выключен в настройках — включите его, иначе вечером ничего не придёт.</span>}
        </span>
        <Switch data-testid="recon-report-switch" checked={d.enabled} onCheckedChange={toggle} />
      </label>
      <div className="mt-2 flex flex-wrap gap-2">
        <Button data-testid="recon-report-preview-btn" onClick={() => { setShow((v) => !v); load(); }} className={btnGhost}><FileText className="w-3.5 h-3.5 mr-1" />{show ? "Скрыть" : "Показать за сегодня"}</Button>
        <Button data-testid="recon-report-send-btn" onClick={send} className={btnGhost}><Send className="w-3.5 h-3.5 mr-1" />Отправить сейчас</Button>
      </div>
      {show && (
        <pre data-testid="recon-report-text" className="mt-2 max-h-80 overflow-y-auto scroll-thin whitespace-pre-wrap text-[11px] font-mono text-zinc-300 border border-zinc-800 p-2">
          {d.text || "Сегодня сделок трейдеров для сверки пока нет."}
        </pre>
      )}
    </Panel>
  );
}
