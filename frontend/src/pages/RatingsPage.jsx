import { useEffect, useState } from "react";
import { Trophy, Star } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { api, call, fmt } from "@/lib/api";
import TopBar from "@/components/TopBar";
import { Panel, btnGhost } from "@/components/kit";

const wrCls = (w) => (w >= 60 ? "text-[#00E676]" : w >= 50 ? "text-[#F5A623]" : "text-[#FF3B30]");

export default function RatingsPage() {
  const [data, setData] = useState({ rating: [], recommended: [] });
  useEffect(() => { api.get("/ratings").then((r) => setData(r.data)).catch(() => {}); }, []);
  const add = async (r) => {
    if (r.kind === "youtube") await call(() => api.post("/youtube/channels/add", { link: r.link }), "Добавлено в YouTube-эфиры");
    else await call(() => api.post("/telegram/channels/add", { link: r.link }), "Канал добавлен");
  };
  return (
    <div className="w-full min-h-screen bg-zinc-950 p-4 lg:p-6 text-zinc-100">
      <TopBar />
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-5">
          <Panel testId="recommended-panel" title="Рекомендованные каналы" icon={Star}>
            <p className="text-[11px] text-zinc-400 mb-2">Список ведёт администратор. Рекомендация ≠ гарантия — смотрите реальный рейтинг каналов.</p>
            <div className="-mx-3 -mb-3 divide-y divide-zinc-800">
              {data.recommended.length === 0 && <div className="p-4 text-xs text-zinc-500 font-mono">[ ПУСТО ]</div>}
              {data.recommended.map((r, i) => (
                <div key={i} data-testid={`recommended-${i}`} className="flex items-center gap-2 px-3 py-2 text-xs">
                  <span className={`text-[10px] font-mono px-1 border ${r.kind === "youtube" ? "border-red-500/40 text-red-400" : "border-sky-500/40 text-sky-400"}`}>{r.kind === "youtube" ? "YT" : "TG"}</span>
                  <div className="flex-1 min-w-0">
                    <a href={r.link} target="_blank" rel="noreferrer" className="font-semibold hover:underline">{r.title}</a>
                    <div className="text-[10px] text-zinc-400 truncate">{r.note}{r.stats ? ` · WR ${fmt(r.stats.winrate, 1)}% (${r.stats.trades})` : " · нет статистики"}</div>
                  </div>
                  <Button data-testid={`recommended-add-${i}`} onClick={() => add(r)} className={`${btnGhost} h-6 px-2`}>Добавить</Button>
                </div>
              ))}
            </div>
          </Panel>
        </div>
        <div className="lg:col-span-7">
          <Panel testId="rating-panel" title="Рейтинг каналов (все пользователи)" icon={Trophy}>
            <p className="text-[11px] text-zinc-400 mb-2">По виртуальным сделкам с фиксированной ставкой, без перекрытий. Каналы с 10+ сделками выше. «Моя точность» — как часто отчёты трейдера совпали с рынком, только по вашим данным.</p>
            <div className="-mx-3 -mb-3 overflow-x-auto scroll-thin">
              <table className="w-full text-left text-xs font-mono tabular-nums">
                <thead><tr className="border-b border-zinc-800">
                  {["#", "Канал", "Польз.", "Сделок", "W/L", "WR", "ROI", "Моя точность", ""].map((h) => <th key={h} className="label-x px-3 py-2">{h}</th>)}
                </tr></thead>
                <tbody>
                  {data.rating.length === 0 && <tr><td colSpan={9} className="p-6 text-center text-zinc-500">[ НЕТ ДАННЫХ ]</td></tr>}
                  {data.rating.map((r, i) => (
                    <tr key={String(r.channel_id)} data-testid={`rating-row-${i}`} className="border-b border-zinc-800 hover:bg-zinc-900">
                      <td className="px-3 py-2 text-zinc-500">{i + 1}</td>
                      <td className="px-3 py-2 font-sans max-w-[220px] truncate"><span className="text-[10px] text-zinc-500 mr-1">{r.kind === "youtube" ? "YT" : "TG"}</span>{r.title}</td>
                      <td className="px-3 py-2">{r.users}</td>
                      <td className="px-3 py-2">{r.trades}</td>
                      <td className="px-3 py-2">{r.wins}/{r.losses}</td>
                      <td className={`px-3 py-2 ${wrCls(r.winrate)}`}>{fmt(r.winrate, 1)}%</td>
                      <td className={`px-3 py-2 ${r.roi >= 0 ? "text-[#00E676]" : "text-[#FF3B30]"}`}>{r.roi > 0 ? "+" : ""}{fmt(r.roi, 1)}%</td>
                      <td data-testid={`rating-accuracy-${i}`} className="px-3 py-2 text-zinc-300" title="Насколько отчёты трейдера совпали с рынком (по вашим сделкам, 90 дн.)">
                        {r.my_accuracy?.match_rate != null ? `${fmt(r.my_accuracy.match_rate, 0)}% (${r.my_accuracy.reports})` : "—"}</td>
                      <td className="px-3 py-2">{r.link && <Button data-testid={`rating-add-${i}`} onClick={() => add(r).then(() => toast.message(r.title))} className={`${btnGhost} h-6 px-2`}>+</Button>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </div>
      </div>
    </div>
  );
}
