import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import TopBar from "@/components/TopBar";
import TelegramPanel from "@/components/TelegramPanel";
import PoAccounts from "@/components/PoAccounts";
import PocketPanel from "@/components/PocketPanel";
import BotPanel from "@/components/BotPanel";
import VirtualDemo from "@/components/VirtualDemo";
import SignalFeed from "@/components/SignalFeed";
import TradesTable from "@/components/TradesTable";
import ChannelStats from "@/components/ChannelStats";
import YouTubePanel from "@/components/YouTubePanel";
import OptimizerPanel from "@/components/OptimizerPanel";
import SessionJournal from "@/components/SessionJournal";
import TraderCompare from "@/components/TraderCompare";
import VolatilityPanel from "@/components/VolatilityPanel";

function useDashboard() {
  const [data, setData] = useState({ status: null, settings: null, signals: [], trades: [], stats: null, channels: [] });
  const refresh = useCallback(async () => {
    try {
      const keys = ["status", "settings", "signals", "trades", "stats", "channels"];
      const res = await Promise.allSettled(["/status", "/settings", "/signals", "/trades", "/stats", "/stats/channels"].map((u) => api.get(u)));
      setData((prev) => Object.fromEntries(keys.map((k, i) => [k, res[i].status === "fulfilled" ? res[i].value.data : prev?.[k]])));
    } catch (e) {
      console.error(e);
    }
  }, []);
  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 8000);
    return () => clearInterval(t);
  }, [refresh]);
  // поток событий: новый сигнал появляется сразу, опрос остаётся страховкой
  useEffect(() => {
    const base = process.env.REACT_APP_BACKEND_URL;
    if (!base) return;
    const es = new EventSource(`${base}/api/stream`, { withCredentials: true });
    es.onmessage = () => refresh();
    return () => es.close();
  }, [refresh]);
  return { ...data, refresh };
}

export default function Dashboard() {
  const { status, settings, signals, trades, stats, channels, refresh } = useDashboard();
  return (
    <div className="w-full min-h-screen bg-zinc-950 p-4 lg:p-6 text-zinc-100">
      <TopBar status={status} />
      <div className="grid grid-cols-1 md:grid-cols-12 gap-4">
        <aside className="md:col-span-4 lg:col-span-3 flex flex-col gap-4">
          <TelegramPanel status={status} settings={settings} refresh={refresh} />
          <YouTubePanel tgChannels={status?.telegram?.channels || []} settings={settings} refresh={refresh} />
          <PocketPanel status={status} settings={settings} refresh={refresh} />
          <PoAccounts status={status} settings={settings} />
          <BotPanel status={status} settings={settings} refresh={refresh} />
        </aside>
        <main className="md:col-span-8 lg:col-span-9 flex flex-col gap-4">
          <VirtualDemo stats={stats} refresh={refresh} />
          <ChannelStats rows={channels} />
          <SessionJournal />
          <TraderCompare />
          <VolatilityPanel settings={settings} refresh={refresh} />
          <OptimizerPanel />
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
