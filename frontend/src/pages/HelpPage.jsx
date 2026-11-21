import { useState } from "react";
import { BookOpen, Brain, MessageSquare, RefreshCw } from "lucide-react";
import TopBar from "@/components/TopBar";
import { Panel, btnGhost } from "@/components/kit";
import { Button } from "@/components/ui/button";
import AssistantChat from "@/components/help/AssistantChat";
import { Md } from "@/components/help/Md";
import { api } from "@/lib/api";

const TOPICS = [
  ["Как начать", "Подключите Telegram (QR), выберите каналы, вставьте SSID Pocket Option для Demo и Real, включите «Автоторговлю». Сначала проверьте всё «Тестовой ставкой 100» на Demo."],
  ["Сигналы", "Бот читает сообщения каналов и YouTube (чат, голос через «Слушать эфир», видео). Понимает пару, направление, экспирацию, время входа и «перекрытие» (догон)."],
  ["Демо-стратегии", "Каждый сигнал параллельно отыгрывается всеми стратегиями на виртуальных счетах — так видно, что выгоднее, без риска."],
  ["Блокировка после серии", "После N проигрышей подряд в любом канале торговля блокируется по всем каналам на заданное время. Красная кнопка мигает и показывает таймер; нажатие разблокирует всё, в списке — по каналам."],
  ["Волатильность", "BBW и ATR пишутся на каждой сделке; бот учится, где у вас начинаются серии проигрышей, и может пропускать такие входы."],
  ["Подбор настроек", "Оптимизатор ищет ставку, множитель, шаги, стоп-день, паузу и время блокировки по истории каждого канала; тумблер «вкл» применяет их."],
  ["Спецпроекты", "Копирование сделок трейдера прямо с экрана эфира 1:1 по доле депозита, с разворотом по задержке и пропуском по σ."],
];

function Insights() {
  const [d, setD] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = async (refresh) => { setBusy(true); try { setD((await api.get("/assistant/insights", { params: { refresh } })).data); } catch { setD({ text: "ИИ недоступен, попробуйте позже." }); } setBusy(false); };
  return (
    <div data-testid="help-insights" className="flex flex-col gap-2 text-xs text-zinc-300">
      <p className="text-zinc-500">ИИ заново изучает вашу историю сделок (стратегии, каналы, перекрытия, экспирации, волатильность, часы, оптимизатор) и говорит, что работает, а что нет. Отметки 👍/👎 в чате учитываются в следующих ответах.</p>
      <Button data-testid="help-insights-btn" disabled={busy} onClick={() => load(true)} className={btnGhost}><RefreshCw size={12} className={`mr-1 ${busy ? "animate-spin" : ""}`} />{busy ? "анализирую…" : d ? "Обновить разбор" : "Разобрать мою историю"}</Button>
      {d && <div data-testid="help-insights-text" className="border border-zinc-800 p-2"><Md text={d.text} /></div>}
    </div>
  );
}

export default function HelpPage() {
  return (
    <div className="w-full min-h-screen bg-zinc-950 p-4 lg:p-6 text-zinc-100">
      <TopBar />
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-4 flex flex-col gap-4">
          <Panel testId="help-guide" title="Как всё работает" icon={BookOpen}>
            <div className="flex flex-col gap-3 text-xs">
              {TOPICS.map(([t, d]) => <div key={t}><div className="font-semibold mb-0.5">{t}</div><div className="text-zinc-400">{d}</div></div>)}
              <div className="text-zinc-500 text-[11px]">Задержите курсор на любой кнопке или поле ~1.5 сек — появится подсказка.</div>
            </div>
          </Panel>
        </div>
        <div className="lg:col-span-8 flex flex-col gap-4">
          <Panel testId="help-insights-panel" title="Что работает, а что нет — по вашей истории" icon={Brain}><Insights /></Panel>
          <Panel testId="help-chat-panel" title="Спросить ИИ" icon={MessageSquare}><AssistantChat listen className="h-[460px]" /></Panel>
        </div>
      </div>
    </div>
  );
}
