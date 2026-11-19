import { useCallback, useEffect, useState } from "react";
import { MessageCircle, Star, ListChecks } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { api, call, fmtDate } from "@/lib/api";
import { ChatBox } from "@/pages/SupportPage";
import { Panel, btnPrimary } from "@/components/kit";

export function SupportInbox() {
  const [threads, setThreads] = useState([]);
  const [sel, setSel] = useState(null);
  const [msgs, setMsgs] = useState([]);
  const load = useCallback(async () => {
    try {
      setThreads((await api.get("/admin/support/threads")).data);
      if (sel) setMsgs((await api.get(`/admin/support/${sel}`)).data);
    } catch { /* ignore */ }
  }, [sel]);
  useEffect(() => { load(); const t = setInterval(load, 4000); return () => clearInterval(t); }, [load]);
  const send = async (text) => {
    const r = await call(() => api.post(`/admin/support/${sel}`, { text }));
    load();
    return !!r;
  };
  return (
    <Panel testId="admin-support" title="Чат поддержки" icon={MessageCircle}>
      <div className="grid grid-cols-5 gap-2">
        <div className="col-span-2 border border-zinc-800 divide-y divide-zinc-800 max-h-96 overflow-y-auto scroll-thin">
          {threads.length === 0 && <div className="p-3 text-xs text-zinc-500 font-mono">[ НЕТ ДИАЛОГОВ ]</div>}
          {threads.map((t) => (
            <button key={t.user_id} data-testid={`admin-thread-${t.user_id}`} onClick={() => setSel(t.user_id)}
              className={`w-full text-left px-2 py-1.5 text-xs ${sel === t.user_id ? "bg-zinc-800" : "hover:bg-zinc-900"}`}>
              <div className="flex justify-between gap-1"><span className="truncate">{t.email}</span>{t.unread > 0 && <span className="text-[10px] bg-[#00E676] text-black px-1">{t.unread}</span>}</div>
              <div className="text-[10px] text-zinc-500 truncate">{t.last}</div>
            </button>
          ))}
        </div>
        <div className="col-span-3">
          {sel ? <ChatBox messages={msgs} onSend={send} mine="admin" testPrefix="admin-chat" /> : <div className="text-xs text-zinc-500 p-4">Выберите диалог</div>}
        </div>
      </div>
    </Panel>
  );
}

export function FeedbackList() {
  const [items, setItems] = useState([]);
  useEffect(() => { api.get("/admin/feedback").then((r) => setItems(r.data)).catch(() => {}); }, []);
  return (
    <Panel testId="admin-feedback" title="Отзывы" icon={Star}>
      <div className="-m-3 divide-y divide-zinc-800 max-h-72 overflow-y-auto scroll-thin">
        {items.length === 0 && <div className="p-3 text-xs text-zinc-500 font-mono">[ НЕТ ОТЗЫВОВ ]</div>}
        {items.map((f) => (
          <div key={f.id} className="px-3 py-2 text-xs">
            <div className="flex gap-2"><span className="text-[#F5A623]">{"★".repeat(f.rating)}</span><span className="text-zinc-400">{f.email}</span><span className="ml-auto text-zinc-500 font-mono">{fmtDate(f.created_at)}</span></div>
            {f.text && <div data-no-i18n className="mt-0.5 text-zinc-200 whitespace-pre-wrap">{f.text}</div>}
          </div>
        ))}
      </div>
    </Panel>
  );
}

export function RecommendedEditor() {
  const [text, setText] = useState("");
  useEffect(() => {
    api.get("/ratings").then((r) => setText(r.data.recommended.map((x) => [x.kind, x.title, x.link, x.note].join(" | ")).join("\n"))).catch(() => {});
  }, []);
  const save = async () => {
    const items = text.split("\n").map((l) => l.split("|").map((x) => x.trim())).filter((p) => p.length >= 3 && p[2])
      .map(([kind, title, link, note]) => ({ kind: kind === "telegram" ? "telegram" : "youtube", title, link, note: note || "" }));
    await call(() => api.put("/admin/recommended", { items }), "Список сохранён");
  };
  return (
    <Panel testId="admin-recommended" title="Рекомендованные каналы" icon={ListChecks}>
      <p className="text-[11px] text-zinc-400 mb-2">Одна строка — один канал: <code>youtube|telegram | Название | ссылка | заметка</code></p>
      <Textarea data-testid="admin-recommended-text" value={text} onChange={(e) => setText(e.target.value)} className="rounded-sm bg-zinc-950 border-zinc-800 text-[11px] font-mono min-h-[160px]" />
      <Button data-testid="admin-recommended-save" onClick={save} className={`${btnPrimary} mt-2 w-full`}>Сохранить</Button>
    </Panel>
  );
}
