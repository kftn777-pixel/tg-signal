import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Send, LogOut, RefreshCw } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { api, call } from "@/lib/api";
import { Panel, Field, StatusDot, inputCls, btnPrimary, btnGhost, btnDanger } from "@/components/kit";

function LoginForm({ settings, tgState, refresh }) {
  const [f, setF] = useState({ api_id: "", api_hash: "", phone: "" });
  const loaded = useRef(false);
  useEffect(() => {
    if (settings && !loaded.current) {
      loaded.current = true;
      setF((p) => ({ ...p, api_id: settings.tg_api_id || "", phone: settings.tg_phone || "" }));
    }
  }, [settings]);
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  const sendCode = async () => {
    setBusy(true);
    await call(() => api.post("/telegram/send-code", f), "Код отправлен в Telegram");
    setBusy(false);
    refresh();
  };
  const verify = async () => {
    setBusy(true);
    const r = await call(() => api.post("/telegram/verify", { code, password }));
    setBusy(false);
    if (r?.need_password) toast.warning("Введите пароль двухэтапной проверки");
    else if (r?.ok) toast.success("Telegram подключен");
    refresh();
  };
  const cancel = async () => {
    await call(() => api.post("/telegram/cancel"));
    setCode("");
    setPassword("");
    refresh();
  };

  if (tgState.awaiting_code) {
    return (
      <div className="flex flex-col gap-2">
        <Field label="Код из Telegram">
          <Input data-testid="tg-code-input" className={inputCls} value={code} onChange={(e) => setCode(e.target.value)} placeholder="12345" />
        </Field>
        {tgState.need_password && (
          <Field label="Пароль 2FA">
            <Input data-testid="tg-password-input" type="password" className={inputCls} value={password} onChange={(e) => setPassword(e.target.value)} />
          </Field>
        )}
        <div className="grid grid-cols-2 gap-2">
          <Button data-testid="tg-cancel-btn" onClick={cancel} className={btnGhost}>Назад</Button>
          <Button data-testid="tg-verify-btn" disabled={busy} onClick={verify} className={btnPrimary}>Войти</Button>
        </div>
        {tgState.need_password && <p className="text-xs text-[#F5A623]">Включена двухэтапная проверка — введите облачный пароль.</p>}
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-2">
      <div className="grid grid-cols-2 gap-2">
        <Field label="API ID"><Input data-testid="tg-api-id-input" className={inputCls} value={f.api_id} onChange={set("api_id")} /></Field>
        <Field label="Телефон"><Input data-testid="tg-phone-input" className={inputCls} value={f.phone} onChange={set("phone")} placeholder="+7..." /></Field>
      </div>
      <Field label="API Hash">
        <Input data-testid="tg-api-hash-input" className={inputCls} value={f.api_hash} onChange={set("api_hash")} placeholder={settings?.has_tg_api_hash ? "сохранён — введите снова" : ""} />
      </Field>
      <Button data-testid="tg-send-code-btn" disabled={busy || !f.api_id || !f.api_hash || !f.phone} onClick={sendCode} className={btnPrimary}>
        <Send size={14} className="mr-1" /> Получить код
      </Button>
      <p className="text-[11px] text-zinc-400 leading-snug">
        API ID и Hash создаются на <a className="underline text-zinc-200" href="https://my.telegram.org/apps" target="_blank" rel="noreferrer">my.telegram.org/apps</a>. Используется ваш личный аккаунт.
      </p>
    </div>
  );
}

function ChannelPicker({ selected, refresh }) {
  const [dialogs, setDialogs] = useState(null);
  const [sel, setSel] = useState(() => new Map(selected.map((c) => [c.id, c.title])));

  const load = async () => {
    const r = await call(() => api.get("/telegram/dialogs"));
    if (r) setDialogs(r);
  };
  const toggle = (d) => {
    const m = new Map(sel);
    m.has(d.id) ? m.delete(d.id) : m.set(d.id, d.title);
    setSel(m);
  };
  const save = async () => {
    const channels = [...sel.entries()].map(([id, title]) => ({ id, title }));
    await call(() => api.put("/telegram/channels", { channels }), "Каналы сохранены");
    refresh();
  };

  return (
    <div className="flex flex-col gap-2">
      <div className="label-x">Слушаем каналы ({selected.length})</div>
      <div data-testid="tg-selected-channels" className="flex flex-wrap gap-1">
        {selected.length === 0 && <span className="text-xs text-zinc-500 font-mono">[ НЕ ВЫБРАНО ]</span>}
        {selected.map((c) => (
          <span key={c.id} className="text-[11px] border border-zinc-700 px-1.5 py-0.5 text-zinc-200">{c.title}</span>
        ))}
      </div>
      {dialogs === null ? (
        <Button data-testid="tg-load-dialogs-btn" onClick={load} className={btnGhost}><RefreshCw size={13} className="mr-1" /> Выбрать каналы</Button>
      ) : (
        <>
          <div data-testid="tg-dialogs-list" className="max-h-48 overflow-y-auto scroll-thin border border-zinc-800 divide-y divide-zinc-800">
            {dialogs.map((d) => (
              <label key={d.id} className="flex items-center gap-2 px-2 py-1.5 text-xs hover:bg-zinc-800/60 cursor-pointer">
                <Checkbox data-testid={`tg-dialog-${d.id}`} checked={sel.has(d.id)} onCheckedChange={() => toggle(d)} className="rounded-none" />
                <span className="truncate">{d.title}</span>
              </label>
            ))}
          </div>
          <Button data-testid="tg-save-channels-btn" onClick={save} className={btnPrimary}>Сохранить выбор</Button>
        </>
      )}
    </div>
  );
}

export default function TelegramPanel({ status, settings, refresh }) {
  const t = status?.telegram || {};
  const state = t.authorized ? "on" : t.awaiting_code ? "wait" : "off";
  const logout = async () => {
    await call(() => api.post("/telegram/logout"), "Вы вышли из Telegram");
    refresh();
  };
  return (
    <Panel
      testId="telegram-panel"
      title="Telegram"
      icon={Send}
      right={
        <div className="flex items-center gap-1.5 text-[11px] text-zinc-300">
          <StatusDot state={state} testId="tg-status-dot" />
          <span data-testid="tg-status-text">{t.authorized ? `Подключено · ${t.user || ""}` : t.awaiting_code ? "Ожидание кода" : "Отключено"}</span>
        </div>
      }
    >
      {t.authorized ? (
        <div className="flex flex-col gap-3">
          <ChannelPicker selected={t.channels || []} refresh={refresh} />
          <Button data-testid="tg-logout-btn" onClick={logout} className={btnDanger}><LogOut size={13} className="mr-1" /> Выйти</Button>
        </div>
      ) : (
        <LoginForm settings={settings} tgState={t} refresh={refresh} />
      )}
    </Panel>
  );
}
