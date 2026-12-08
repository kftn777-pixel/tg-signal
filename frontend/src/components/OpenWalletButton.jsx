import { useEffect, useRef, useState } from "react";
import { Wallet, RefreshCw, Download, Plug, Loader2 } from "lucide-react";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Checkbox } from "@/components/ui/checkbox";
import { api, call } from "@/lib/api";
import { btnGhost, btnPrimary, inputCls } from "@/components/kit";

const helper = (action, payload = {}) => new Promise(resolve => {
  const nonce = crypto.randomUUID();
  const done = result => { clearTimeout(timer); window.removeEventListener("message", receive); resolve(result); };
  const receive = e => { if (e.source === window && e.origin === window.location.origin && e.data?.source === "signal-hub-helper" && e.data.nonce === nonce) done(e.data.result); };
  const timer = setTimeout(() => done({ error: "Помощник 2.2 не найден. Установите его или вставьте SSID вручную." }), 4000);
  window.addEventListener("message", receive);
  window.postMessage({ source: "signal-hub-app", action, nonce, ...payload }, window.location.origin);
});

export const OpenWalletButton = ({ onConnected, refresh }) => {
  const [open, setOpen] = useState(false);
  const [wallets, setWallets] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [request, setRequest] = useState(null);
  const [confirmed, setConfirmed] = useState(false);
  const input = useRef(null);
  const running = request?.state === "connecting";
  const lookup = async () => {
    setBusy(true); setError("");
    try { const result = await helper("wallet-list"); setWallets(result?.wallets || []); setError(result?.error || ""); }
    finally { setBusy(false); }
  };
  const show = () => { setOpen(true); setRequest(null); setConfirmed(false); setWallets([]); lookup(); };
  const newRequest = () => call(() => api.post("/pocket/open-wallet/requests"));
  const capture = async tab => {
    setBusy(true); setError(""); setConfirmed(false);
    try {
      const r = await newRequest(); if (!r) return;
      const result = await helper("wallet-capture", { request_id: r.request_id, tab_id: tab.tab_id });
      if (result?.error) { setError(result.error); return; }
      // The page bridge is not trusted as connection evidence: always read the authenticated backend state.
      const data = await call(() => api.get(`/pocket/open-wallet/${r.request_id}`)); if (data) setRequest(data);
    } finally { setBusy(false); }
  };
  const manual = async () => {
    const value = input.current?.value?.trim(); if (!value) return;
    setBusy(true); setError(""); setConfirmed(false);
    try {
      const r = await newRequest(); if (!r) return;
      const data = await call(() => api.post(`/pocket/open-wallet/${r.request_id}/manual`, { ssid: value }));
      if (data) setRequest(data);
    } finally { if (input.current) input.current.value = ""; setBusy(false); }
  };
  const connect = async () => {
    setBusy(true);
    try {
      const data = await call(() => api.post(`/pocket/open-wallet/${request.request_id}/connect`, { confirm_real: request.account === "real" && confirmed }));
      if (data) setRequest(data);
    } finally { setBusy(false); }
  };
  useEffect(() => {
    if (!open || !running) return;
    let cancelled = false;
    const timer = setInterval(async () => {
      const data = await call(() => api.get(`/pocket/open-wallet/${request.request_id}`));
      if (data && !cancelled) {
        setRequest(data);
        if (data.state === "connected") { onConnected(data.account); refresh(); }
      }
    }, 2000);
    return () => { cancelled = true; clearInterval(timer); };
  }, [open, running, request?.request_id, onConnected, refresh]);
  const extUrl = `${process.env.REACT_APP_BACKEND_URL}/api/youtube/ext/extension.zip?app=${encodeURIComponent(window.location.origin)}`;
  return <>
    <Button data-testid="po-open-wallet-button" onClick={show} className={`${btnGhost} h-auto min-h-9 whitespace-normal`}><Wallet size={14} className="mr-2 shrink-0" />Подключить SSID открытого кошелька</Button>
    <Dialog open={open} onOpenChange={v => { setOpen(v); if (!v && input.current) input.current.value = ""; }}>
      <DialogContent data-testid="po-open-wallet-dialog" className="bg-zinc-950 border-zinc-800 text-zinc-100 w-[calc(100%_-_2rem)] max-w-lg max-h-[85vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle data-testid="po-open-wallet-title">Открытый кошелёк Pocket Option</DialogTitle>
          <DialogDescription data-testid="po-open-wallet-description" className="text-zinc-400">Подключение основного счёта. Автоторговля после подключения будет выключена; история сделок сохранится.</DialogDescription>
        </DialogHeader>
        {!request || request.state === "error" ? <>
          <div className="flex items-center justify-between gap-2"><span className="text-xs">Открытые вкладки</span><Button data-testid="po-open-wallet-refresh" disabled={busy} onClick={lookup} className={btnGhost} title="Обновить список вкладок"><RefreshCw size={14} /></Button></div>
          {busy && <p data-testid="po-open-wallet-loading" className="text-xs text-zinc-400 flex gap-2"><Loader2 size={14} className="animate-spin" />Проверяем…</p>}
          {!busy && !wallets.length && <p data-testid="po-open-wallet-empty" className="text-xs text-zinc-400">Открытые кошельки не обнаружены.</p>}
          {wallets.map(w => <Button key={w.tab_id} data-testid={`po-open-wallet-tab-${w.tab_id}`} disabled={busy || !w.ready} onClick={() => capture(w)} className={`${btnGhost} h-auto py-2 text-left justify-start whitespace-normal break-words`}>
            <span>{w.title}<br /><span className="font-mono">{w.ready ? `${w.account.toUpperCase()} · UID ${w.broker_uid}` : "Ожидание SSID: обновите вкладку Pocket Option"}</span></span>
          </Button>)}
          {error && <p data-testid="po-open-wallet-error" role="alert" className="text-xs text-amber-300">{error}</p>}
          <details data-testid="po-open-wallet-helper-help" className="text-xs text-zinc-400">
            <summary data-testid="po-open-wallet-helper-toggle" className="cursor-pointer">Помощник браузера 2.2</summary>
            <p className="mt-2">Chrome/Edge: распакуйте архив, включите режим разработчика в расширениях и загрузите папку. После установки обновите эту страницу и вкладку Pocket Option. Новое скачивание заменяет прежнюю привязку помощника.</p>
            <a data-testid="po-open-wallet-download" href={extUrl} className="inline-flex items-center gap-1 mt-2 text-zinc-100 underline"><Download size={12} />Скачать помощник</a>
          </details>
          <div className="border-t border-zinc-800 pt-3 space-y-2">
            <label htmlFor="open-wallet-ssid" className="text-xs text-zinc-400">SSID открытого кошелька вручную</label>
            <Input id="open-wallet-ssid" data-testid="po-open-wallet-ssid" ref={input} type="password" autoComplete="off" maxLength={5000} placeholder={'42["auth",{"session":…,"isDemo":…,"uid":…}]'} className={inputCls} />
            <Button data-testid="po-open-wallet-read-ssid" disabled={busy} onClick={manual} className={btnGhost}>Определить счёт</Button>
          </div>
        </> : null}
        {request && <div data-testid="po-open-wallet-result" className="border-t border-zinc-800 pt-3 space-y-3 text-sm" aria-live="polite">
          <p data-testid="po-open-wallet-account" className={request.account === "real" ? "text-red-400" : "text-green-400"}>{request.account?.toUpperCase()} · UID {request.broker_uid}</p>
          {request.state === "ready" && <>
            {request.account === "real" && <label className="flex items-start gap-2 text-xs text-amber-300"><Checkbox data-testid="po-open-wallet-confirm-real" checked={confirmed} onCheckedChange={v => setConfirmed(v === true)} /><span>Это кошелёк с реальными деньгами. Подтверждаю подключение REAL.</span></label>}
            <Button data-testid="po-open-wallet-connect" disabled={busy || (request.account === "real" && !confirmed)} onClick={connect} className={btnPrimary}><Plug size={14} className="mr-2" />Подключить {request.account?.toUpperCase()}</Button>
          </>}
          {running && <p data-testid="po-open-wallet-connecting">Подключение к брокеру…</p>}
          {request.state === "connected" && <p data-testid="po-open-wallet-success" className="text-green-400">Кошелёк подключён. Автоторговля выключена.</p>}
          {request.error && <p data-testid="po-open-wallet-connect-error" role="alert" className="text-amber-300 text-xs">{request.error}</p>}
        </div>}
        <Button data-testid="po-open-wallet-close" onClick={() => setOpen(false)} className={btnGhost}>Закрыть</Button>
      </DialogContent>
    </Dialog>
  </>;
};