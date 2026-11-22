import { RotateCcw } from "lucide-react";
import { api, call } from "@/lib/api";
import { tr } from "@/lib/i18n";

export function DailyReset({ status, refresh }) {
  const block = status?.daily_block;
  const reset = async () => {
    if (!window.confirm(tr("Сбросить блокировку дневных лимитов и включить автоторговлю? Лимиты начнут считаться заново с этого момента, паузы каналов останутся."))) return;
    if (await call(() => api.post("/bot/reset-limits"), "Блокировка снята — автобот торгует")) refresh();
  };
  return (
    <div data-testid="daily-reset-box" className={`flex items-center gap-2 border p-2 text-[11px] ${block ? "border-[#FF3B30]/50 bg-red-500/5" : "border-zinc-800"}`}>
      <div className="flex-1 min-w-0">
        <div data-testid="daily-block-status" className={block ? "text-[#FF3B30] font-semibold" : "text-zinc-400"}>{block ? `Автоторговля заблокирована: ${block}` : "Дневные лимиты не достигнуты"}</div>
        <div className="text-zinc-500">{block ? "Сама снимется в полночь — или запустите торговлю сейчас." : status?.limits_reset_at ? `Лимиты считаются с ${new Date(status.limits_reset_at).toLocaleTimeString().slice(0, 5)}` : "Лимиты считаются с полуночи"}</div>
      </div>
      <button data-testid="daily-reset-btn" onClick={reset}
        className={`flex items-center gap-1 px-2 py-1 border transition-colors shrink-0 ${block ? "border-[#FF3B30] text-[#FF3B30] hover:bg-red-500/10" : "border-zinc-700 text-zinc-400 hover:text-zinc-100"}`}>
        <RotateCcw size={12} /> Сбросить и начать торговлю
      </button>
    </div>
  );
}
