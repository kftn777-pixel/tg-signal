import { useState } from "react";
import { Brain } from "lucide-react";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { api } from "@/lib/api";

export function PhrasesDialog({ c }) {
  const [d, setD] = useState(null);
  const load = () => api.get("/youtube/prep", { params: { channel_id: c.id } }).then((r) => setD(r.data)).catch(() => setD({ phrases: [] }));
  return (
    <Dialog onOpenChange={(o) => o && load()}>
      <DialogTrigger asChild>
        <button data-testid={`yt-phrases-${c.id}`} title="Фразы трейдера перед сделкой, выученные по видео" className="flex items-center gap-0.5 hover:text-zinc-100"><Brain size={11} /> фразы</button>
      </DialogTrigger>
      <DialogContent className="bg-zinc-950 border-zinc-800 text-zinc-100 max-w-lg">
        <DialogHeader><DialogTitle className="text-sm">Фразы перед сделкой · {c.title}</DialogTitle></DialogHeader>
        <p className="text-[11px] text-zinc-400">Когда на экране появляется новая сделка трейдера, бот запоминает фразы, сказанные за 90 с до неё. Фраза с ≥3 совпадениями и точностью ≥25% становится активной: услышав её, бот заранее готовит пару и ждёт сделку на экране.</p>
        {d?.prep && <div data-testid="yt-prep-now" className="text-[11px] text-sky-400 border border-sky-900 px-2 py-1">Сейчас готовлюсь: {d.prep.asset || "пара из сессии"} {d.prep.direction === "call" ? "↑" : d.prep.direction === "put" ? "↓" : ""} · {d.prep.origin === "phrase" ? `по фразе «${d.prep.phrase}»` : d.prep.origin} · {d.prep.age_s} с</div>}
        <div className="max-h-80 overflow-y-auto text-[11px] font-mono" data-testid="yt-phrases-list">
          {!d ? "загрузка…" : d.phrases.length === 0 ? <div className="text-zinc-500">Пока не выучено — нужны сделки трейдера на экране при включённых «голос» и «видео».</div> : (
            <table className="w-full"><thead><tr className="text-zinc-500 text-left"><th>фраза</th><th>перед сделкой</th><th>всего</th><th>точность</th><th>↑/↓</th></tr></thead>
              <tbody>{d.phrases.map((p) => (
                <tr key={p.phrase} className={p.active ? "text-[#00E676]" : "text-zinc-300"}>
                  <td>{p.phrase}</td><td>{p.hits}</td><td>{p.seen || 0}</td><td>{p.precision}%</td><td>{p.dir_call || 0}/{p.dir_put || 0}</td>
                </tr>))}</tbody></table>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
