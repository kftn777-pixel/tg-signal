import { useState } from "react";
import { Crosshair, Play, Square, Zap } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { api, call } from "@/lib/api";
import { btnGhost, btnPrimary } from "@/components/kit";

const tfLabel = (s) => `M${Number(s) / 60}`;

export default function OwnHeader({ d, reload }) {
  const [busy, setBusy] = useState(false);
  const [firing, setFiring] = useState(false);
  const tfs = d.timeframes || [];
  const toggle = async () => {
    setBusy(true);
    const r = await call(
      () => api.put(`/own/signals/${d.id}`, { real: !d.real }),
      !d.real ? `«${d.name}»: реальные ставки Pocket Option включены` : `«${d.name}»: только внутренний демо-счёт`
    );
    setBusy(false);
    if (r) reload();
  };
  const fireNow = async () => {
    setFiring(true);
    const r = await call(() => api.post(`/own/signals/${d.id}/fire`));
    setFiring(false);
    if (!r) return;
    if (r.fired) {
      toast.success(`Найдено ${r.fired}: ${r.signals.map((x) => `${x.asset} M${x.tf / 60}`).join(", ")}`, {
        description: "Сигнал уже в терминале и играет как обычный канал",
      });
      reload();
    } else {
      toast.info(`Ситуации нет — проверено ${r.checked} пар-таймфреймов`, { description: "Мониторинг 24/7 продолжает искать" });
    }
  };
  return (
    <div data-testid="own-header" className="border border-zinc-800 bg-zinc-950 px-3 py-2 mb-4 flex flex-wrap items-center gap-x-3 gap-y-2">
      <Crosshair size={14} className="text-zinc-500" />
      <span data-testid="own-header-name" className="text-sm font-semibold text-zinc-100">{d.name}</span>
      <span className="flex items-center gap-1 text-[10px] font-mono text-zinc-400">
        ТФ:
        {tfs.length
          ? tfs.map((t) => <span key={t} className="border border-zinc-700 px-1 text-zinc-200">{tfLabel(t)}</span>)
          : <span className="text-zinc-500">—</span>}
      </span>
      <span data-testid="own-header-state" className="text-[10px] font-mono text-zinc-500">
        {d.active ? "мониторинг 24/7" : "мониторинг выкл"} · {d.rules ? "правила обучены" : "правил нет"}
      </span>
      <Button
        data-testid="own-header-fire"
        disabled={busy || firing || !d.rules}
        onClick={fireNow}
        className={`ml-auto h-7 ${btnGhost}`}
        title="Найти ситуацию прямо сейчас по котировкам Pocket Option — без Telegram"
      >
        {firing ? <><Zap size={11} className="mr-1" />Ищем...</> : <><Zap size={11} className="mr-1" />Дать сигнал сейчас</>}
      </Button>
      <Button
        data-testid="own-header-trade"
        disabled={busy || !d.rules}
        onClick={toggle}
        className={`h-7 ${d.real ? btnGhost : btnPrimary}`}
        title="Реальные ставки Pocket Option по «лучшим» парам этого сигнала"
      >
        {d.real ? <><Square size={11} className="mr-1" />Торговля в PO включена</> : <><Play size={11} className="mr-1" />Торговать в PO</>}
      </Button>
    </div>
  );
}
