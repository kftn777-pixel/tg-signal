import { useCallback, useEffect, useState } from "react";
import "@/App.css";
import { Activity, AlertTriangle } from "lucide-react";
import { Toaster } from "sonner";
import { api } from "@/lib/api";
import TelegramPanel from "@/components/TelegramPanel";
import PocketPanel from "@/components/PocketPanel";
import BotPanel from "@/components/BotPanel";
import VirtualDemo from "@/components/VirtualDemo";
import SignalFeed from "@/components/SignalFeed";
import TradesTable from "@/components/TradesTable";

function useDashboard() {
  const [data, setData] = useState({ status: null, settings: null, signals: [], trades: [], stats: null });
  const refresh = useCallback(async () => {
    try {
      const [status, settings, signals, trades, stats] = await Promise.all([
        api.get("/status"), api.get("/settings"), api.get("/signals"), api.get("/trades"), api.get("/stats"),
      ]);
      setData({ status: status.data, settings: settings.data, signals: signals.data, trades: trades.data, stats: stats.data });
    } catch (e) {
      console.error(e);
    }
  }, []);
  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 3000);
    return () => clearInterval(t);
  }, [refresh]);
  return { ...data, refresh };
}

function TopBar({ status }) {
  const real = status?.pocket?.connected && status?.pocket?.account === "real";
  return (
    <header className="flex items-center justify-between border-b border-zinc-800 pb-3 mb-4">
      <div className="flex items-center gap-3">
        <div className="w-7 h-7 bg-white text-black grid place-items-center"><Activity size={16} strokeWidth={2} /></div>
        <div>
          <h1 className="text-xl font-bold tracking-tighter leading-none">SIGNAL//TRADER</h1>
          <p className="text-[11px] text-zinc-400">Telegram-сигналы → Pocket Option</p>
        </div>
      </div>
      <div className="flex items-center gap-2">
        {real && (
          <span data-testid="real-mode-banner" className="flex items-center gap-1 text-[11px] font-semibold text-[#FF3B30] border border-red-500/40 px-2 py-1">
            <AlertTriangle size={12} /> РЕАЛЬНЫЙ СЧЁТ
          </span>
        )}
        <span data-testid="auto-trade-indicator" className={`text-[11px] font-mono px-2 py-1 border ${status?.auto_trade ? "text-[#00E676] border-green-500/40" : "text-zinc-400 border-zinc-800"}`}>
          AUTO {status?.auto_trade ? "ON" : "OFF"}
        </span>
      </div>
    </header>
  );
}

function App() {
  const { status, settings, signals, trades, stats, refresh } = useDashboard();
  return (
    <div className="App dark w-full min-h-screen bg-zinc-950 p-4 lg:p-6 text-zinc-100">
      <Toaster theme="dark" position="top-right" toastOptions={{ style: { borderRadius: 2, background: "#18181b", border: "1px solid #27272a" } }} />
      <TopBar status={status} />
      <div className="grid grid-cols-1 md:grid-cols-12 gap-4">
        <aside className="md:col-span-4 lg:col-span-3 flex flex-col gap-4">
          <TelegramPanel status={status} settings={settings} refresh={refresh} />
          <PocketPanel status={status} settings={settings} refresh={refresh} />
          <BotPanel status={status} settings={settings} refresh={refresh} />
        </aside>
        <main className="md:col-span-8 lg:col-span-9 flex flex-col gap-4">
          <VirtualDemo stats={stats} refresh={refresh} />
          <SignalFeed signals={signals} refresh={refresh} />
        </main>
        <div className="col-span-full">
          <TradesTable trades={trades} stats={stats} />
        </div>
      </div>
      <p className="text-[10px] text-zinc-500 mt-4">Pocket Option подключается через неофициальный протокол. Торговля бинарными опционами связана с высоким риском потери средств.</p>
    </div>
  );
}

export default App;
