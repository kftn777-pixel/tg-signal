import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Crosshair } from "lucide-react";
import { Switch } from "@/components/ui/switch";
import { api, call } from "@/lib/api";

export function OwnChannelsList() {
  const [rows, setRows] = useState(null);
  const load = () => api.get("/own/signals").then((r) => setRows(r.data)).catch(() => setRows([]));
  useEffect(() => { load(); }, []);
  const setReal = async (d, v) => {
    if (await call(() => api.put(`/own/signals/${d.id}`, { real: v }), v ? `«${d.name}»: реальные ставки Pocket Option включены` : `«${d.name}»: только внутренний демо-счёт`)) load();
  };
  if (!rows?.length) return null;
  return (
    <div data-testid="own-channels-list" className="border-t border-zinc-800 pt-2 mt-1 flex flex-col gap-1">
      <div className="label-x flex items-center gap-1"><Crosshair size={11} /> Свои сигналы — торговля вместе с каналами</div>
      {rows.map((d) => (
        <div key={d.id} data-testid={`own-channel-row-${d.id}`} className="flex items-center justify-between gap-2 text-xs">
          <Link to="/own" className="truncate text-zinc-200 hover:text-white">Свой: {d.name}</Link>
          <span className="flex items-center gap-2 text-[10px] text-zinc-500">
            {d.active ? <span className="text-[#00E676]">мониторинг 24/7</span> : <span>выключен</span>}
            <label className="flex items-center gap-1">PO
              <Switch data-testid={`own-channel-real-${d.id}`} checked={!!d.real} onCheckedChange={(v) => setReal(d, v)} className="scale-75 data-[state=checked]:bg-[#00E676]" />
            </label>
          </span>
        </div>
      ))}
      <p className="text-[10px] text-zinc-500">Реальные ставки идут только по «лучшим» парам сигнала, на счёт Pocket Option, выбранный для этого сигнала (или основной).</p>
    </div>
  );
}
