import { useCallback, useEffect, useRef, useState } from "react";
import { MessageCircle, Star, Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { api, call, fmtDate } from "@/lib/api";
import TopBar from "@/components/TopBar";
import { Panel, btnPrimary } from "@/components/kit";

export function ChatBox({ messages, onSend, mine, testPrefix }) {
  const [text, setText] = useState("");
  const end = useRef(null);
  useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); }, [messages.length]);
  const send = async () => {
    if (!text.trim()) return;
    if (await onSend(text)) setText("");
  };
  return (
    <div className="flex flex-col gap-2">
      <div data-testid={`${testPrefix}-messages`} className="h-80 overflow-y-auto scroll-thin border border-zinc-800 p-2 flex flex-col gap-2 bg-zinc-950">
        {messages.length === 0 && <div className="m-auto text-xs text-zinc-500 font-mono">[ НЕТ СООБЩЕНИЙ ]</div>}
        {messages.map((m) => (
          <div key={m.id} className={`max-w-[80%] px-2 py-1.5 text-xs whitespace-pre-wrap ${m.sender === mine ? "self-end bg-white text-black" : "self-start bg-zinc-800 text-zinc-100"}`}>
            <span data-no-i18n>{m.text}</span>
            <div className={`text-[9px] mt-0.5 ${m.sender === mine ? "text-zinc-500" : "text-zinc-400"}`}>{m.sender === "admin" ? "Поддержка · " : ""}{fmtDate(m.created_at)}</div>
          </div>
        ))}
        <div ref={end} />
      </div>
      <div className="flex gap-2">
        <Textarea data-testid={`${testPrefix}-input`} value={text} onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
          placeholder="Напишите сообщение..." className="rounded-sm bg-zinc-950 border-zinc-800 text-xs min-h-[44px]" />
        <Button data-testid={`${testPrefix}-send`} onClick={send} className={`${btnPrimary} h-auto`}><Send size={14} /></Button>
      </div>
    </div>
  );
}

function Feedback() {
  const [rating, setRating] = useState(5);
  const [text, setText] = useState("");
  const send = async () => {
    if (await call(() => api.post("/support/feedback", { rating, text }), "Спасибо за отзыв!")) setText("");
  };
  return (
    <Panel testId="feedback-panel" title="Отзыв" icon={Star}>
      <div className="flex flex-col gap-2">
        <div className="flex gap-1">
          {[1, 2, 3, 4, 5].map((n) => (
            <button key={n} data-testid={`feedback-star-${n}`} onClick={() => setRating(n)}>
              <Star size={22} className={n <= rating ? "fill-[#F5A623] text-[#F5A623]" : "text-zinc-600"} />
            </button>
          ))}
        </div>
        <Textarea data-testid="feedback-text" value={text} onChange={(e) => setText(e.target.value)} placeholder="Что нравится, что улучшить?" className="rounded-sm bg-zinc-950 border-zinc-800 text-xs min-h-[100px]" />
        <Button data-testid="feedback-send" onClick={send} className={btnPrimary}>Отправить отзыв</Button>
      </div>
    </Panel>
  );
}

export default function SupportPage() {
  const [messages, setMessages] = useState([]);
  const load = useCallback(async () => {
    try { setMessages((await api.get("/support/messages")).data); } catch { /* ignore */ }
  }, []);
  useEffect(() => { load(); const t = setInterval(load, 4000); return () => clearInterval(t); }, [load]);
  const send = async (text) => {
    const r = await call(() => api.post("/support/messages", { text }));
    load();
    return !!r;
  };
  return (
    <div className="w-full min-h-screen bg-zinc-950 p-4 lg:p-6 text-zinc-100">
      <TopBar />
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 max-w-5xl">
        <div className="lg:col-span-7">
          <Panel testId="support-chat" title="Онлайн-чат с поддержкой" icon={MessageCircle}>
            <ChatBox messages={messages} onSend={send} mine="user" testPrefix="support" />
          </Panel>
        </div>
        <div className="lg:col-span-5"><Feedback /></div>
      </div>
    </div>
  );
}
