import { useEffect, useState } from "react";
import { Unlock } from "lucide-react";
import { api, call } from "@/lib/api";

const plural = (n) => (n % 10 === 1 && n % 100 !== 11 ? "проигрыш" : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 10 || n % 100 >= 20) ? "проигрыша" : "проигрышей");

const left = (until) => {
  const s = Math.max(0, Math.floor((new Date(until) - Date.now()) / 1000));
  return [Math.floor(s / 3600), Math.floor((s % 3600) / 60), s % 60].map((x) => String(x).padStart(2, "0")).join(":");
};

function useTick(on) {
  const [, set] = useState(0);
  useEffect(() => {
    if (!on) return undefined;
    const t = setInterval(() => set((x) => x + 1), 1000);
    return () => clearInterval(t);
  }, [on]);
}

export function LossBlockButton({ block, refresh }) {
  useTick(!!block);
  const unlock = async () => {
    if (!block) return;
    if (await call(() => api.post("/bot/unlock", {}), "Торговля разблокирована — счёт проигрышей начат заново")) refresh();
  };
  return (
    <div className="flex flex-col items-center gap-0.5">
      <button data-testid="loss-unlock-btn" onClick={unlock} disabled={!block}
        title={block ? "Нажмите, чтобы разблокировать все каналы и начать торговлю заново" : "Блокировки по серии проигрышей нет"}
        className={`relative w-10 h-10 rounded-full flex items-center justify-center border-2 transition-colors ${block ? "bg-[#FF3B30] border-[#FF3B30] text-white hover:bg-red-500 animate-pulse shadow-[0_0_16px_#FF3B30]" : "bg-[#FF3B30]/15 border-[#FF3B30]/40 text-[#FF3B30]/60 cursor-default"}`}>
        {block && <span className="absolute inset-0 rounded-full border-2 border-[#FF3B30] animate-ping" />}
        <Unlock size={15} />
      </button>
      {block && <span data-testid="loss-block-timer" className="font-mono text-[10px] text-[#FF3B30]">{left(block.until)}</span>}
    </div>
  );
}

export function LossBlockInfo({ block, channels, refresh }) {
  if (!block) return null;
  const free = block.unlocked || [];
  const one = async (id) => { if (await call(() => api.post("/bot/unlock", { channel_id: id }), "Канал разблокирован")) refresh(); };
  return (
    <div data-testid="loss-block-info" className="border border-[#FF3B30]/50 bg-[#FF3B30]/5 p-2 flex flex-col gap-1 text-[11px]">
      <div className="text-[#FF3B30] font-semibold">Все каналы на паузе: {block.n} {plural(block.n)} подряд в «{block.title}» · блок {block.hours} ч, осталось {left(block.until)}</div>
      <div className="max-h-40 overflow-y-auto flex flex-col gap-1 pr-1">
      {(channels || []).map((c) => (
        <div key={c.id} className="flex items-center justify-between gap-2">
          <span className="truncate text-zinc-300">{c.title}</span>
          {free.includes(c.id)
            ? <span className="text-[#00E676] font-mono text-[10px]">торгует</span>
            : <button data-testid={`loss-unlock-${c.id}`} onClick={() => one(c.id)} className="border border-zinc-700 px-2 py-0.5 text-[10px] hover:bg-zinc-800">разблокировать</button>}
        </div>
      ))}
      </div>
    </div>
  );
}
