import { useCallback, useEffect, useState } from "react";
import { Crosshair, Plus, Images, Activity, Settings2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import TopBar from "@/components/TopBar";
import OwnImages from "@/components/own/OwnImages";
import OwnSettings from "@/components/own/OwnSettings";
import OwnCombos from "@/components/own/OwnCombos";
import OwnChart from "@/components/own/OwnChart";
import OwnCorrection from "@/components/own/OwnCorrection";
import OwnHeader from "@/components/own/OwnHeader";
import { Panel, btnPrimary, inputCls } from "@/components/kit";
import { api, call } from "@/lib/api";

function NewSignal({ onDone }) {
  const [name, setName] = useState("");
  const add = async () => { const r = await call(() => api.post("/own/signals", { name, description: "" }), "Сигнал создан"); if (r) { setName(""); onDone(r.id); } };
  return (
    <div className="flex flex-col gap-2">
      <Input data-testid="own-new-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Название, напр. «Молот у поддержки»" className={inputCls} />
      <Button data-testid="own-new-btn" disabled={!name.trim()} onClick={add} className={btnPrimary}><Plus size={12} className="mr-1" />Создать свой сигнал</Button>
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
      {d && <OwnHeader d={d} reload={load} />}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-3 flex flex-col gap-4">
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
        <div className="lg:col-span-9 flex flex-col gap-4">
          {d ? (
            <>
              <Panel testId="own-images-panel" title={`Обучение · ${d.name}`} icon={Images}><OwnImages d={d} reload={load} /></Panel>
              <Panel testId="own-combos-panel" title="Пары и таймфреймы · внутренняя торговля и отбор" icon={Activity}><OwnCombos d={d} /></Panel>
              <Panel testId="own-chart-panel" title="График и результат" icon={Activity}><OwnChart d={d} /></Panel>
              {d.rules && <Panel testId="own-corr-panel" title="Самоанализ проигрышей и коррекция" icon={Activity}><OwnCorrection d={d} reload={load} /></Panel>}
              <Panel testId="own-fires-panel" title="Последние срабатывания" icon={Crosshair}><Fires d={d} /></Panel>
            </>
          ) : (
            <Panel testId="own-empty" title="Свои сигналы" icon={Crosshair}>
              <p className="text-xs text-zinc-400">Создайте свой сигнал: загрузите скриншоты одной типовой ситуации и опишите её. ИИ прочитает свечи и индикаторы, превратит их в правила и будет каждую минуту искать такую же ситуацию на всех валютных парах — сначала на таймфрейме скриншотов, потом на остальных. Сигналы играют на внутреннем демо-счёте, слабые пары отсеиваются, лучшие (по желанию) торгуют в Pocket Option.</p>
            </Panel>
          )}
        </div>
      </div>
    </div>
  );
}
