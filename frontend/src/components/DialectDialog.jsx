import { useState } from "react";
import { BookOpen, Trash2 } from "lucide-react";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { api, call } from "@/lib/api";
import { inputCls, btnGhost } from "@/components/kit";

const MEANINGS = ["вверх", "вниз", "вход", "вход вверх", "вход вниз", "перекрытие", "пара", "стоп", "OTC", "EUR/USD", "1 мин", "30 сек"];

function Tester({ cid }) {
  const [text, setText] = useState("");
  const [res, setRes] = useState(null);
  const run = async () => setRes(await call(() => api.post("/youtube/voice/parse", { channel_id: cid, text })));
  const d = res?.detection;
  return (
    <div className="flex flex-col gap-1 border-t border-zinc-800 pt-2">
      <div className="label-x">Проверить фразу трейдера</div>
      <div className="flex gap-1">
        <Input data-testid="dialect-test-input" className={inputCls} value={text} onChange={(e) => setText(e.target.value)} placeholder="открываю покупку по евро доллар" />
        <Button data-testid="dialect-test-btn" disabled={!text.trim()} onClick={run} className={btnGhost}>Разобрать</Button>
      </div>
      {res && (
        <div data-testid="dialect-test-result" className="text-[11px] font-mono text-zinc-300">
          <div>Понял: {res.tokens.join(" · ") || "—"}</div>
          <div className={d ? "text-[#00E676]" : "text-zinc-500"}>
            {d ? (d.kind === "pair" ? `Пара сессии: ${d.asset}` : `Сделка: ${d.asset || "пара сессии"} ${d.direction === "call" ? "▲ вверх" : "▼ вниз"}${d.overlap ? " · перекрытие" : ""}${d.expiry ? ` · ${d.expiry}с` : ""}`) : "Команды на сделку нет"}
          </div>
        </div>
      )}
    </div>
  );
}

export function DialectDialog({ c, onToggleLearn }) {
  const [data, setData] = useState(null);
  const [f, setF] = useState({ phrase: "", meaning: "вверх" });
  const load = async () => { const r = await call(() => api.get(`/youtube/dialect?channel_id=${encodeURIComponent(c.id)}`)); if (r) setData(r); };
  const add = async () => { if (await call(() => api.post("/youtube/dialect", { channel_id: c.id, ...f }), "Правило добавлено")) { setF({ ...f, phrase: "" }); load(); } };
  const del = async (id) => { await call(() => api.delete(`/youtube/dialect/${id}`)); load(); };
  return (
    <>
      <button data-testid={`yt-dialect-${c.id}`} onClick={load} title="Словарь трейдера" className="text-zinc-400 hover:text-white flex items-center gap-0.5"><BookOpen size={11} /> словарь</button>
      <Dialog open={!!data} onOpenChange={(o) => !o && setData(null)}>
        <DialogContent className="rounded-sm bg-zinc-950 border-zinc-800 max-w-lg" data-testid="dialect-dialog">
          <DialogHeader><DialogTitle>Словарь трейдера · {c.title}</DialogTitle></DialogHeader>
          {data && (
            <div className="flex flex-col gap-2 text-xs">
              <label className="flex items-center gap-2 text-zinc-300">
                <Switch data-testid="dialect-learn-switch" checked={c.learn !== false} onCheckedChange={onToggleLearn} className="scale-75" />
                Учиться на речи трейдера (ИИ запоминает его словечки)
              </label>
              <p className="text-[11px] text-zinc-400">Встроено {data.builtin} типовых фраз («евро доллар», «открываю покупку», «перекрываемся»...). Ниже — выученные и ваши правила.</p>
              <div data-testid="dialect-rules" className="max-h-56 overflow-y-auto scroll-thin border border-zinc-800 divide-y divide-zinc-800">
                {data.rules.length === 0 && <div className="p-2 text-zinc-500 font-mono">[ ПОКА ПУСТО ]</div>}
                {data.rules.map((r) => (
                  <div key={r.id} data-testid={`dialect-rule-${r.id}`} className="flex items-center gap-2 px-2 py-1">
                    <span className="flex-1 truncate">«{r.phrase}» → <b>{r.meaning}</b></span>
                    <span className={`text-[9px] uppercase px-1 border ${r.source === "ai" ? "border-sky-500/40 text-sky-400" : "border-zinc-700 text-zinc-400"}`}>{r.source === "ai" ? "ИИ" : "вручную"}</span>
                    <button data-testid={`dialect-del-${r.id}`} onClick={() => del(r.id)} className="text-zinc-500 hover:text-[#FF3B30]"><Trash2 size={12} /></button>
                  </div>
                ))}
              </div>
              <div className="flex gap-1">
                <Input data-testid="dialect-phrase-input" className={inputCls} value={f.phrase} onChange={(e) => setF({ ...f, phrase: e.target.value })} placeholder="фраза трейдера" />
                <Input data-testid="dialect-meaning-input" list="dialect-meanings" className={`${inputCls} w-32`} value={f.meaning} onChange={(e) => setF({ ...f, meaning: e.target.value })} />
                <datalist id="dialect-meanings">{MEANINGS.map((m) => <option key={m} value={m} />)}</datalist>
                <Button data-testid="dialect-add-btn" disabled={f.phrase.trim().length < 2} onClick={add} className={btnGhost}>+</Button>
              </div>
              <Tester cid={c.id} />
            </div>
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}
