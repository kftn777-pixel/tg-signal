import { useState } from "react";
import { Download, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { api, call } from "@/lib/api";
import { Panel, btnGhost, btnPrimary } from "@/components/kit";

const DAYS = [3, 7, 14, 30];

export function ReconControls({ ch, job, onChange, initDays }) {
  const [days, setDays] = useState(initDays || 7);
  const run = async () => { if (await call(() => api.post(`/recon/${ch.id}/load`, { days }), "Загружаю историю канала…")) onChange(); };
  const rebuild = async () => { if (await call(() => api.post(`/recon/${ch.id}/rebuild`, { days }), "Сверка пересчитана")) onChange(); };
  const sync = async (on) => { if (await call(() => api.put(`/recon/${ch.id}/candle-sync`, { on }), on ? "Вход на закрытии свечи включён" : "Вход на закрытии свечи выключен")) onChange(); };
  const busy = job && !job.done;
  return (
    <Panel testId="recon-controls" title={ch.title} icon={Download}>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="label-x">История за</span>
        {DAYS.map((x) => (
          <button key={x} data-testid={`recon-days-${x}`} onClick={() => setDays(x)}
            className={`h-7 px-2 border font-mono ${days === x ? "border-zinc-200 bg-zinc-800 text-zinc-100" : "border-zinc-800 text-zinc-400 hover:text-zinc-200"}`}>{x} дн.</button>
        ))}
        <Button data-testid="recon-load-btn" disabled={busy} onClick={run} className={btnPrimary}><Download className="w-3.5 h-3.5 mr-1" />Загрузить историю из канала и сверить</Button>
        <Button data-testid="recon-rebuild-btn" disabled={busy} onClick={rebuild} className={btnGhost}><RefreshCw className="w-3.5 h-3.5 mr-1" />Пересчитать</Button>
      </div>
      {job && (
        <div data-testid="recon-job" className={`mt-2 text-[11px] font-mono ${job.error ? "text-[#FF3B30]" : job.done ? "text-[#00E676]" : "text-[#F5A623]"}`}>
          {job.stage}{job.messages ? ` · сообщений ${job.messages}` : ""}{job.parsed ? ` · распознано ${job.parsed}` : ""}{job.error ? ` — ${job.error}` : ""}{job.note ? ` · ${job.note}` : ""}
        </div>
      )}
      <label className="mt-2 flex items-center justify-between gap-3 text-xs border-t border-zinc-800 pt-2">
        <span>
          Чтение заранее: вход ровно ко времени трейдера и на закрытии свечи
          <span className="block text-[10px] text-zinc-500">ИИ (или разбор сессий) понимает сигнал по смыслу вместе с предыдущими сообщениями: объявленную на будущее сделку ставит ровно к её минуте, а план «если зайдёт — …, если не зайдёт — …» решает по цвету свечи трейдера на Pocket Option (для покупки зелёная = плюс, для продажи красная = плюс) и входит за 0,5 с до новой свечи. На «открыли» с опозданием больше 5 с бот не входит.</span>
        </span>
        <Switch data-testid="recon-candle-sync" checked={!!ch.candle_sync} onCheckedChange={sync} />
      </label>
    </Panel>
  );
}
