import { useCallback, useEffect, useState } from "react";
import { Camera, Brain } from "lucide-react";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Slider } from "@/components/ui/slider";
import { api, call } from "@/lib/api";
import { btnGhost } from "@/components/kit";

function Img({ cid, id }) {
  const [src, setSrc] = useState(null);
  useEffect(() => {
    let url;
    api.get(`/snap/${cid}/image/${id}`, { responseType: "blob" }).then((r) => { url = URL.createObjectURL(r.data); setSrc(url); }).catch(() => {});
    return () => url && URL.revokeObjectURL(url);
  }, [cid, id]);
  return src ? <img src={src} alt="снимок графика" className="w-full border border-zinc-800" /> : <div className="aspect-[7/5] bg-zinc-900 animate-pulse" />;
}

function Body({ c, d, reload }) {
  const [thr, setThr] = useState(d.threshold);
  const put = (body, msg) => call(() => api.put(`/snap/${c.id}`, body), msg).then(reload);
  const learn = () => call(() => api.post(`/snap/${c.id}/learn`), "ИИ изучает проигрышные сделки по снимкам…").then(reload);
  const busy = d.job && !d.job.done;
  return (
    <div className="flex flex-col gap-3 text-xs">
      <label className="flex items-center justify-between gap-3">
        <span>Не открывать реальную сделку, если ИИ по снимку видит вероятность проигрыша выше порога
          <span className="block text-[10px] text-zinc-500">Перед ставкой бот делает снимок графика Pocket Option (свечи + Bollinger + Stochastic + RSI одной картинкой) и сравнивает с уроками проигрышей канала. Внутренний демо-счёт торгует всегда — так видно, правильно ли фильтр отсеивает. Проверка занимает 3–6 с.</span>
        </span>
        <Switch data-testid={`snap-guard-${c.id}`} checked={d.on} onCheckedChange={(v) => put({ on: v }, v ? "Фильтр по снимкам включён" : "Фильтр по снимкам выключен")} />
      </label>
      <div className="flex items-center gap-3">
        <span className="whitespace-nowrap">Порог: <b data-testid={`snap-threshold-${c.id}`}>{thr}%</b></span>
        <Slider data-testid={`snap-threshold-slider-${c.id}`} min={30} max={95} step={5} value={[thr]} onValueChange={([v]) => setThr(v)} onValueCommit={([v]) => put({ threshold: v }, `Порог ${v}%`)} />
      </div>
      <div className="flex items-center gap-2">
        <Button data-testid={`snap-learn-${c.id}`} disabled={busy} onClick={learn} className={btnGhost}><Brain size={13} className="mr-1" />Изучить проигрышные сделки</Button>
        {d.job && <span data-testid={`snap-job-${c.id}`} className={`font-mono text-[10px] ${d.job.error ? "text-[#FF3B30]" : "text-zinc-400"}`}>{d.job.stage}{d.job.snaps ? ` · снимков ${d.job.snaps}` : ""}{d.job.error ? ` — ${d.job.error}` : ""}</span>}
      </div>
      {d.lessons?.length > 0 && (
        <div data-testid={`snap-lessons-${c.id}`} className="border border-zinc-800 p-2">
          <div className="label-x mb-1">Уроки проигрышей ({d.n_loss} минусов / {d.n_win} плюсов)</div>
          {d.summary && <p className="text-[11px] text-zinc-400 mb-1">{d.summary}</p>}
          <ul className="list-disc pl-4 text-[11px] text-zinc-300">{d.lessons.map((x) => <li key={x}>{x}</li>)}</ul>
        </div>)}
      {d.gates?.length > 0 && (
        <div className="flex flex-col gap-0.5 font-mono text-[10px]" data-testid={`snap-gates-${c.id}`}>
          <div className="label-x">Последние проверки перед ставкой</div>
          {d.gates.map((g) => <div key={g.id} className={g.snap.p_loss > d.threshold ? "text-[#FF9500]" : "text-[#00E676]"}>{g.received_at.slice(11, 19)} · проигрыш {g.snap.p_loss}% · {g.snap.p_loss > d.threshold ? "не вошли" : "вошли"} · <span className="text-zinc-500">{g.snap.why}</span></div>)}
        </div>)}
      {d.snaps?.length > 0 && (
        <div className="grid grid-cols-2 gap-2 max-h-80 overflow-y-auto scroll-thin">
          {d.snaps.map((s) => (
            <div key={s.id} data-testid={`snap-img-${s.id}`}>
              <Img cid={c.id} id={s.id} />
              <div className={`text-[10px] font-mono ${s.result === "loss" ? "text-[#FF3B30]" : "text-[#00E676]"}`}>{s.result === "loss" ? "минус" : "плюс"} · {s.asset} · {s.opened_at.slice(5, 16).replace("T", " ")}</div>
            </div>))}
        </div>)}
    </div>
  );
}

export function SnapButton({ c }) {
  const [open, setOpen] = useState(false);
  const [d, setD] = useState(null);
  const load = useCallback(() => api.get(`/snap/${c.id}`).then((r) => setD(r.data)).catch(() => {}), [c.id]);
  useEffect(() => { if (open) load(); }, [open, load]);
  useEffect(() => {
    if (!open || !d?.job || d.job.done) return undefined;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [open, d, load]);
  return (
    <>
      <button data-testid={`snap-open-${c.id}`} title="Снимки графика: изучить проигрыши и фильтровать сделки" onClick={() => setOpen(true)}
        className={`p-0.5 ${c.snap_guard ? "text-sky-400" : "text-zinc-500 hover:text-zinc-200"}`}><Camera size={13} /></button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-2xl bg-zinc-950 border-zinc-800 text-zinc-100">
          <DialogHeader><DialogTitle className="text-sm">Снимки графика · {c.title}</DialogTitle></DialogHeader>
          {d ? <Body c={c} d={d} reload={load} /> : <div className="text-xs text-zinc-500">Загрузка…</div>}
        </DialogContent>
      </Dialog>
    </>
  );
}
