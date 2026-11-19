import { useState } from "react";
import { Clock } from "lucide-react";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { api, call } from "@/lib/api";
import { btnPrimary } from "@/components/kit";

const MODES = [["always", "Всегда"], ["auto", "Авто: когда в канале идёт торговля"], ["custom", "Только выбранные часы"]];

function HourGrid({ act, mode, hours, toggle }) {
  const max = Math.max(1, ...act.hist);
  return (
    <div className="grid grid-cols-12 gap-1" data-testid="schedule-hours-grid">
      {act.hist.map((n, h) => {
        const on = mode === "custom" ? hours.includes(h) : mode === "auto" ? act.active_hours.includes(h) : true;
        return (
          <button key={h} data-testid={`schedule-hour-${h}`} disabled={mode !== "custom"} onClick={() => toggle(h)}
            className={`relative h-10 border text-[10px] font-mono flex flex-col justify-end items-center overflow-hidden transition-colors ${on ? (mode === "custom" ? "border-[#00E676] bg-[#00E676]/25 text-white font-semibold" : "border-[#00E676]/60 text-white") : "border-zinc-800 text-zinc-500"} ${mode === "custom" ? "hover:border-zinc-400" : ""}`}>
            <span className="absolute bottom-0 left-0 right-0 bg-[#00E676]/20" style={{ height: `${(n / max) * 100}%` }} />
            <span className="relative">{h}</span>
          </button>
        );
      })}
    </div>
  );
}

export function ScheduleButton({ c, onSave }) {
  const [act, setAct] = useState(null);
  const [mode, setMode] = useState(c.schedule || "always");
  const [hours, setHours] = useState(c.hours || []);
  const open = async () => {
    const r = await call(() => api.get(`/channels/activity?channel_id=${encodeURIComponent(c.id)}`));
    if (r) { setAct(r); setMode(r.schedule); setHours(r.hours); }
  };
  const toggle = (h) => setHours((p) => (p.includes(h) ? p.filter((x) => x !== h) : [...p, h].sort((a, b) => a - b)));
  const label = { always: "24ч", auto: "авто", custom: "часы" }[c.schedule || "always"];
  return (
    <>
      <button data-testid={`schedule-btn-${c.id}`} onClick={open} title="Когда бот делает реальные ставки по каналу"
        className={`text-[10px] border px-1 h-6 flex items-center gap-0.5 ${c.schedule && c.schedule !== "always" ? "border-[#00E676]/50 text-[#00E676]" : "border-zinc-800 text-zinc-400 hover:text-white"}`}>
        <Clock size={10} /> {label}
      </button>
      <Dialog open={!!act} onOpenChange={(o) => !o && setAct(null)}>
        <DialogContent className="rounded-sm bg-zinc-950 border-zinc-800 max-w-lg" data-testid="schedule-dialog">
          <DialogHeader><DialogTitle>Расписание · {c.title}</DialogTitle></DialogHeader>
          {act && (
            <div className="flex flex-col gap-3 text-xs">
              <div className="flex flex-col gap-1">
                {MODES.map(([k, l]) => (
                  <label key={k} className="flex items-center gap-2 cursor-pointer">
                    <input type="radio" data-testid={`schedule-mode-${k}`} checked={mode === k} onChange={() => setMode(k)} /> {l}
                  </label>
                ))}
              </div>
              <HourGrid act={act} mode={mode} hours={hours} toggle={toggle} />
              <p className="text-[11px] text-zinc-400 leading-snug">
                Столбики — активность канала за 14 дней по часам ({act.tz}), {act.signals} сигналов за {act.days} дн.
                {mode === "auto" && " В авто-режиме бот ставит в активные часы и всё время, пока у трейдера идёт сессия."}
                {" "}Вне расписания сделки считаются только виртуально.
              </p>
              {mode !== act.schedule || String(hours) !== String(act.hours) ? (
                <div data-testid="schedule-now" className="text-zinc-300">Изменения вступят в силу после сохранения</div>
              ) : (
                <div data-testid="schedule-now" className={act.trading_now ? "text-[#00E676]" : "text-[#FF9500]"}>
                  Сейчас: {act.trading_now ? "торгует" : `пауза — ${act.reason}`}{act.session_live ? " · идёт сессия" : ""}
                </div>
              )}
              <Button data-testid="schedule-save" className={btnPrimary}
                onClick={() => { onSave({ schedule: mode, hours }); setAct(null); }}>Сохранить</Button>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}
