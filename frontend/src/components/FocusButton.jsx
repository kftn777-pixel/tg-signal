import { useEffect, useState } from "react";
import { Crosshair, X } from "lucide-react";
import { toast } from "sonner";
import { api, errMsg } from "@/lib/api";

let state = { focus: undefined };
const subs = new Set();
const emit = (f) => { state = { focus: f }; subs.forEach((s) => s(f)); };
let loading = null;
const load = () => (loading ||= api.get("/focus").then((r) => emit(r.data.focus)).catch(() => emit(null)).finally(() => { loading = null; }));

export function useFocus() {
  const [f, setF] = useState(state.focus);
  useEffect(() => {
    subs.add(setF);
    if (state.focus === undefined) load();
    const t = setInterval(load, 30000);
    return () => { subs.delete(setF); clearInterval(t); };
  }, []);
  const on = async (id, title) => {
    try { emit((await api.put("/focus", { id: String(id), title })).data.focus); toast.success(`Фокус на «${title}» — остальное на паузе`); } catch (e) { toast.error(errMsg(e)); }
  };
  const off = async () => {
    try { await api.delete("/focus"); emit(null); toast.success("Фокус снят — все каналы и фоновые задачи снова работают"); } catch (e) { toast.error(errMsg(e)); }
  };
  return { focus: f, on, off };
}

export function FocusButton({ id, title }) {
  const { focus, on, off } = useFocus();
  const mine = focus && focus.id === String(id);
  const other = focus && !mine;
  return (
    <button
      data-testid={`focus-btn-${id}`}
      onClick={() => (mine ? off() : on(id, title))}
      title={mine ? "Снять фокус — снова работают все каналы и фоновые задачи"
        : "Фокус на канал: работают только приём сигналов и торговля этого канала; остальные каналы, разборы, сверки, ИИ-анализ и отчёты на паузе — система разгружена"}
      className={`inline-flex items-center gap-1 px-1.5 py-0.5 text-[10px] border transition-colors ${mine ? "border-[#FF9500] bg-[#FF9500]/15 text-[#FF9500]"
        : other ? "border-zinc-800 text-zinc-600 hover:text-zinc-300" : "border-zinc-700 text-zinc-300 hover:bg-zinc-800"}`}
    >
      <Crosshair className="w-3 h-3" />{mine ? "в фокусе" : other ? "на паузе" : "фокус"}
    </button>
  );
}

export function FocusBanner() {
  const { focus, off } = useFocus();
  if (!focus) return null;
  return (
    <div data-testid="focus-banner" className="mb-3 flex items-center gap-2 border border-[#FF9500]/60 bg-[#FF9500]/10 px-3 py-1.5 text-xs text-[#FF9500]">
      <Crosshair className="w-3.5 h-3.5" />
      <span>Фокус на «{focus.title}» с {new Date(focus.since).toLocaleTimeString()}: работают только приём сигналов и торговля этого канала, всё остальное на паузе.</span>
      <button data-testid="focus-banner-off" onClick={off} className="ml-auto inline-flex items-center gap-1 border border-[#FF9500]/60 px-2 py-0.5 hover:bg-[#FF9500]/20 transition-colors"><X className="w-3 h-3" />Снять фокус</button>
    </div>
  );
}
