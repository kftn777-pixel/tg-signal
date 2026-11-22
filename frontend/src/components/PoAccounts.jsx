import { useEffect, useState } from "react";
import { Wallet, Plus, Trash2, PlugZap } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { api, call } from "@/lib/api";
import { tr } from "@/lib/i18n";
import PoAccChart from "@/components/PoAccChart";
import { Panel, StatusDot, inputCls, btnGhost, btnPrimary } from "@/components/kit";

const OV = [["fixed_amount", "Фикс. $"], ["percent", "% баланса"], ["max_daily_loss", "Убыток/день $"], ["max_trades_per_day", "Сделок/день"]];
const num = (v) => (v === "" || v == null ? null : Number(v));

function AccForm({ a, channels, settings, onSaved }) {
  const [f, setF] = useState({ name: a?.name || "", account: a?.account || "demo", ssid: "", channels: a?.channels || [], ...Object.fromEntries(OV.map(([k]) => [k, a?.[k] ?? ""])) });
  const id = a?.id || "new";
  const toggle = (cid) => setF({ ...f, channels: f.channels.includes(cid) ? f.channels.filter((x) => x !== cid) : [...f.channels, cid] });
  const save = async () => {
    const body = { ...f, ssid: f.ssid || null, ...Object.fromEntries(OV.map(([k]) => [k, num(f[k])])) };
    const r = await call(() => (a ? api.put(`/po-accounts/${a.id}`, body) : api.post("/po-accounts", body)), a ? "Счёт сохранён" : "Счёт добавлен");
    if (r) { setF({ ...f, ssid: "" }); onSaved(); }
  };
  return (
    <div className="flex flex-col gap-2 text-xs">
      <div className="flex gap-1">
        <Input data-testid={`poacc-name-${id}`} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Название счёта" className={inputCls} />
        {["demo", "real"].map((k) => (
          <button key={k} data-testid={`poacc-type-${id}-${k}`} onClick={() => setF({ ...f, account: k })}
            className={`px-2 text-[10px] font-mono border transition-colors ${f.account === k ? (k === "real" ? "border-[#FF3B30] text-[#FF3B30]" : "border-zinc-200 text-zinc-100 bg-zinc-800") : "border-zinc-800 text-zinc-500"}`}>{k.toUpperCase()}</button>
        ))}
      </div>
      <Input data-testid={`poacc-ssid-${id}`} type="password" value={f.ssid} onChange={(e) => setF({ ...f, ssid: e.target.value })} placeholder={a?.has_ssid ? "SSID сохранён — можно не вводить" : "SSID счёта (42[\"auth\",...])"} className={inputCls} />
      <div className="label-x">Каналы этого счёта</div>
      <div data-testid={`poacc-channels-${id}`} className="max-h-32 overflow-y-auto scroll-thin border border-zinc-800 p-1 flex flex-col gap-0.5">
        {channels.length === 0 && <span className="text-zinc-500 p-1">Нет каналов</span>}
        {channels.map((c) => (
          <label key={c.id} className="flex items-center gap-1.5 px-1 hover:bg-zinc-900">
            <Checkbox data-testid={`poacc-ch-${id}-${c.id}`} checked={f.channels.includes(c.id)} onCheckedChange={() => toggle(c.id)} className="rounded-none h-3.5 w-3.5" />
            <span className="truncate">{c.title}</span>
          </label>
        ))}
      </div>
      <div className="text-[10px] text-zinc-500">Канал торгует только на одном отдельном счёте: если он уже выбран у другого счёта, то перейдёт сюда.</div>
      <div className="label-x">Ставки (пусто = общие настройки)</div>
      <div className="grid grid-cols-2 gap-1">
        {OV.map(([k, l]) => (
          <label key={k} className="flex flex-col gap-0.5 text-[10px] text-zinc-400">{l}
            <Input data-testid={`poacc-${k}-${id}`} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} placeholder={`общее: ${settings?.[k] ?? "—"}`} className={`${inputCls} h-7`} />
          </label>
        ))}
      </div>
      <Button data-testid={`poacc-save-${id}`} disabled={!f.name.trim()} onClick={save} className={btnPrimary}>{a ? "Сохранить" : "Добавить счёт"}</Button>
    </div>
  );
}

function AccCard({ a, channels, settings, reload }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const conn = async () => { setBusy(true); const r = await call(() => api.post(`/po-accounts/${a.id}/connect`)); setBusy(false); if (r) reload(); };
  const del = async () => { if (window.confirm(`${tr("Удалить счёт")} «${a.name}»? ${tr("Его каналы вернутся на основной счёт.")}`) && await call(() => api.delete(`/po-accounts/${a.id}`), "Счёт удалён")) reload(); };
  const names = channels.filter((c) => a.channels.includes(c.id)).map((c) => c.title);
  return (
    <div data-testid={`poacc-${a.id}`} className="border border-zinc-800 p-2 flex flex-col gap-1">
      <div className="flex items-center gap-2 text-xs">
        <StatusDot state={a.connected ? "on" : a.connecting ? "wait" : "off"} />
        <button data-testid={`poacc-open-${a.id}`} onClick={() => setOpen(!open)} className="flex-1 text-left font-semibold truncate hover:text-white">{a.name}</button>
        <span className={`text-[10px] font-mono ${a.account === "real" ? "text-[#FF3B30]" : "text-zinc-400"}`}>{a.account.toUpperCase()}</span>
        <button data-testid={`poacc-del-${a.id}`} onClick={del} className="text-zinc-500 hover:text-[#FF3B30]"><Trash2 size={12} /></button>
      </div>
      <div data-testid={`poacc-status-${a.id}`} className="text-[10px] font-mono text-zinc-400">
        {a.connected ? `подключён · баланс ${a.balance ?? "—"}` : a.has_ssid ? (a.error ? `ошибка: ${a.error}` : "не подключён — сервер подключит сам") : "нет SSID"} · каналов: {a.channels.length}
      </div>
      {names.length > 0 && <div className="text-[10px] text-zinc-500 truncate">{names.join(", ")}</div>}
      <PoAccChart a={a} />
      {!a.connected && a.has_ssid && <Button data-testid={`poacc-connect-${a.id}`} disabled={busy} onClick={conn} className={`${btnGhost} h-7`}><PlugZap size={12} className="mr-1" />{busy ? "Подключение..." : "Подключить сейчас"}</Button>}
      {open && <AccForm a={a} channels={channels} settings={settings} onSaved={() => { setOpen(false); reload(); }} />}
    </div>
  );
}

export default function PoAccounts({ status, settings }) {
  const [list, setList] = useState([]);
  const [adding, setAdding] = useState(false);
  const channels = status?.trade_channels || [];
  const load = async () => { try { setList((await api.get("/po-accounts")).data); } catch { /* ignore */ } };
  useEffect(() => { load(); const t = setInterval(load, 30000); return () => clearInterval(t); }, []);
  return (
    <Panel testId="poacc-panel" title="Отдельные счета Pocket Option" icon={Wallet}
      right={<Button data-testid="poacc-add-btn" onClick={() => setAdding(!adding)} className={`${btnGhost} h-7`}><Plus size={12} /></Button>}>
      <p className="text-[11px] text-zinc-400 mb-2">Счёт вводится один раз (SSID) и хранится на сервере — бот держит его подключённым 24/7, даже если браузер закрыт. Отмеченные каналы торгуют на этом счёте, остальные — на основном.</p>
      <div className="flex flex-col gap-2">
        {list.map((a) => <AccCard key={a.id} a={a} channels={channels} settings={settings} reload={load} />)}
        {list.length === 0 && !adding && <span className="text-xs text-zinc-500 font-mono">[ ОТДЕЛЬНЫХ СЧЕТОВ НЕТ ]</span>}
        {adding && <div className="border border-zinc-700 p-2"><AccForm channels={channels} settings={settings} onSaved={() => { setAdding(false); load(); }} /></div>}
      </div>
    </Panel>
  );
}
