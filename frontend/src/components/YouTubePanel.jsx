import { useCallback, useEffect, useState } from "react";
import { Youtube, Plus, Trash2 } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { api, call } from "@/lib/api";
import { Panel, StatusDot, inputCls, btnGhost } from "@/components/kit";

function Row({ c, save, list, tgChannels }) {
  const upd = (patch) => save(list.map((x) => (x.id === c.id ? { ...x, ...patch } : x)));
  return (
    <div data-testid={`yt-channel-${c.id}`} className="px-2 py-1.5 text-xs flex flex-col gap-1">
      <div className="flex items-center gap-2">
        <StatusDot state={c.live ? "on" : c.error ? "wait" : "off"} />
        <a href={c.url} target="_blank" rel="noreferrer" className="truncate flex-1 hover:underline">{c.title}</a>
        <span className="text-[10px] font-mono text-zinc-400">{c.live ? "В ЭФИРЕ" : "нет эфира"}</span>
        <button data-testid={`yt-remove-${c.id}`} onClick={() => save(list.filter((x) => x.id !== c.id))} className="text-zinc-500 hover:text-[#FF3B30]"><Trash2 size={13} /></button>
      </div>
      <div className="flex items-center gap-3 text-[10px] text-zinc-400 pl-3.5">
        <label className="flex items-center gap-1">PO <Switch data-testid={`yt-real-${c.id}`} checked={c.real !== false} onCheckedChange={(v) => upd({ real: v })} className="scale-75 data-[state=checked]:bg-[#00E676]" /></label>
        <label className="flex items-center gap-1">весь чат <Switch data-testid={`yt-chatall-${c.id}`} checked={!!c.chat_all} onCheckedChange={(v) => upd({ chat_all: v })} className="scale-75" /></label>
        <label className="flex items-center gap-0.5">×<input data-testid={`yt-mult-${c.id}`} defaultValue={c.mult ?? 1}
          onBlur={(e) => { const n = Number(e.target.value.replace(",", ".")); if (n > 0 && n <= 20 && n !== c.mult) upd({ mult: n }); }}
          className="w-9 h-5 bg-zinc-950 border border-zinc-800 text-center font-mono text-zinc-100" /></label>
        <select data-testid={`yt-merge-${c.id}`} value={c.merge_with ?? ""} title="Объединить сессию с Telegram-каналом"
          onChange={(e) => upd({ merge_with: e.target.value ? Number(e.target.value) : null })}
          className="h-5 bg-zinc-950 border border-zinc-800 text-[10px] text-zinc-200 max-w-[110px]">
          <option value="">без связи с TG</option>
          {tgChannels.map((t) => <option key={t.id} value={t.id}>= {t.title}</option>)}
        </select>
        <span className="ml-auto">сообщ.: {c.messages || 0}</span>
      </div>
      {c.error && <div className="text-[10px] text-[#FF9500] pl-3.5">{c.error}</div>}
    </div>
  );
}

export default function YouTubePanel({ tgChannels = [] }) {
  const [list, setList] = useState([]);
  const [link, setLink] = useState("");
  const load = useCallback(async () => {
    try { setList((await api.get("/youtube/channels")).data); } catch { /* ignore */ }
  }, []);
  useEffect(() => { load(); const t = setInterval(load, 15000); return () => clearInterval(t); }, [load]);
  const strip = (c) => ({ id: c.id, title: c.title, url: c.url, real: c.real !== false, mult: c.mult ?? 1, chat_all: !!c.chat_all, preset: c.preset || null, preset_enabled: !!c.preset_enabled, merge_with: c.merge_with ?? null });
  const save = async (next) => { await call(() => api.put("/youtube/channels", { channels: next.map(strip) })); load(); };
  const add = async () => {
    const r = await call(() => api.post("/youtube/channels/add", { link }), "YouTube-канал добавлен");
    if (r) setLink("");
    load();
  };
  return (
    <Panel testId="youtube-panel" title="YouTube-эфиры" icon={Youtube}>
      <div className="flex flex-col gap-2">
        <div data-testid="yt-list" className="flex flex-col border border-zinc-800 divide-y divide-zinc-800">
          {list.length === 0 && <span className="text-xs text-zinc-500 font-mono p-2">[ НЕТ КАНАЛОВ ]</span>}
          {list.map((c) => <Row key={c.id} c={c} save={save} list={list} tgChannels={tgChannels} />)}
        </div>
        <div className="flex gap-1">
          <Input data-testid="yt-link-input" className={inputCls} value={link} onChange={(e) => setLink(e.target.value)} placeholder="@канал, ссылка на канал или видео" />
          <Button data-testid="yt-add-btn" disabled={!link.trim()} onClick={add} className={btnGhost}><Plus size={13} /></Button>
        </div>
        <p className="text-[11px] text-zinc-400 leading-snug">Бот раз в минуту проверяет эфир и читает его чат. По умолчанию — только сообщения владельца и модераторов. Сигнал старше 20 сек пропускается.</p>
      </div>
    </Panel>
  );
}
