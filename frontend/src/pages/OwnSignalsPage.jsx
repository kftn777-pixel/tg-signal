import { useCallback, useEffect, useState } from "react";
import { Crosshair, Plus, Images, Activity, Settings2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import TopBar from "@/components/TopBar";
import OwnImages from "@/components/own/OwnImages";
import OwnSettings from "@/components/own/OwnSettings";
import OwnCombos from "@/components/own/OwnCombos";
import OwnCorrection from "@/components/own/OwnCorrection";
import { Panel, btnPrimary, inputCls } from "@/components/kit";
import { api, call } from "@/lib/api";

function NewSignal({ onDone }) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const add = async () => { setBusy(true); try { const r = await call(() => api.post("/own/signals", { name, description }), "Сигнал создан"); if (r) { setName(""); setDescription(""); onDone(r.id); } } finally { setBusy(false); } };
  return (
    <div className="flex flex-col gap-2">
      <Input data-testid="own-new-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Название, напр. «Молот у поддержки»" className={inputCls} />
      <Textarea data-testid="own-new-description" maxLength={20000} rows={5} value={description} onChange={e => setDescription(e.target.value)} placeholder="Подробное ТЗ стратегии — можно без картинок" className="rounded-sm bg-zinc-950 border-zinc-800 text-xs" />
      <Button data-testid="own-new-btn" disabled={busy || !name.trim()} onClick={add} className={`${btnPrimary} h-auto min-h-9 whitespace-normal`}><Plus size={12} className="mr-1" />{busy ? "Создание…" : "Создать свой сигнал"}</Button>
    </div>
  );
}

function Fires({ d }) {
  const f = [...(d.fires || [])].reverse();
  return (
    <div data-testid="own-fires" className="text-[11px] font-mono max-h-40 overflow-y-auto scroll-thin flex flex-col gap-0.5">
      {f.length === 0 && <span className="text-zinc-500">[ СРАБАТЫВАНИЙ ПОКА НЕТ ]</span>}
      {f.map((x) => <div key={x.at + x.combo} className="text-zinc-300"><span className="text-zinc-500">{x.at.slice(5, 16).replace("T", " ")}</span> {x.text}{x.exp ? ` (${x.exp} св.)` : ""} <span className={x.status === "winner" ? "text-[#00E676]" : "text-zinc-500"}>· {x.status === "winner" ? "в PO" : "вирт."}</span></div>)}
    </div>
  );
}

export default function OwnSignalsPage() {
  const [list, setList] = useState(null);
  const [sel, setSel] = useState(null);
  const load = useCallback(async (pick) => {
    const d = (await api.get("/own/signals")).data;
    setList(d);
    setSel((s) => (pick === true ? d[0]?.id : pick || s || d[0]?.id || null));
  }, []);
  useEffect(() => { load(); const t = setInterval(() => load(), 30000); return () => clearInterval(t); }, [load]);
  const d = list?.find((x) => x.id === sel);
  return (
    <div className="w-full min-h-screen bg-zinc-950 p-4 lg:p-6 text-zinc-100">
      <TopBar />
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-4 min-w-0 flex flex-col gap-4">
          <Panel testId="own-list" title="Свои сигналы" icon={Crosshair}>
            <div className="flex flex-col gap-1 mb-3">
              {list?.length === 0 && <span className="text-xs text-zinc-500">Пока нет своих сигналов.</span>}
              {list?.map((x) => (
                <button key={x.id} data-testid={`own-item-${x.id}`} onClick={() => setSel(x.id)}
                  className={`text-left px-2 py-1.5 text-xs border transition-colors ${x.id === sel ? "border-white bg-zinc-900" : "border-zinc-800 hover:bg-zinc-900"}`}>
                  <div className="font-semibold truncate">{x.name}</div>
                  <div className="font-mono text-[10px] text-zinc-500">{x.active ? "мониторинг 24/7" : "выкл"} · {x.images.length} карт. · {Object.values(x.combos || {}).filter((c) => c.status === "winner").length} лучших пар</div>
                </button>
              ))}
            </div>
            <NewSignal onDone={load} />
          </Panel>
          {d && <Panel testId="own-settings-panel" title="Настройки сигнала" icon={Settings2}><OwnSettings key={d.id + (d.rules ? d.trained_at : "")} d={d} reload={load} onDeleted={() => load(true)} /></Panel>}
        </div>
        <div className="lg:col-span-8 min-w-0 flex flex-col gap-4">
          {d ? (
            <>
              <Panel testId="own-images-panel" title={`Обучение · ${d.name}`} icon={Images}><OwnImages d={d} reload={load} /></Panel>
              <Panel testId="own-combos-panel" title="Пары и таймфреймы · внутренняя торговля и отбор" icon={Activity}><OwnCombos d={d} /></Panel>
              {d.rules && <Panel testId="own-corr-panel" title="Самоанализ проигрышей и коррекция" icon={Activity}><OwnCorrection d={d} reload={load} /></Panel>}
              <Panel testId="own-fires-panel" title="Последние срабатывания" icon={Crosshair}><Fires d={d} /></Panel>
            </>
          ) : (
            <Panel testId="own-empty" title="Свои сигналы" icon={Crosshair}>
              <p data-testid="own-empty-message" className="text-xs text-zinc-400">Нет выбранной стратегии. Доступны текстовое ТЗ и скриншоты.</p>
            </Panel>
          )}
        </div>
      </div>
    </div>
  );
}
