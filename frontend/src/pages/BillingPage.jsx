import { useCallback, useEffect, useState } from "react";
import { CreditCard, Copy, ExternalLink, Gift } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { api, call, fmt, fmtDate } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import TopBar from "@/components/TopBar";
import { Panel, btnPrimary, btnGhost } from "@/components/kit";

export const METHOD_LABELS = { nowpayments: "NOWPayments", cryptopay: "CryptoBot (Telegram)", trc20: "USDT TRC20 перевод" };
export const STATUS_LABELS = { pending: "Ожидает оплаты", paid: "Оплачено", expired: "Истёк", failed: "Ошибка", refunded: "Возврат" };

function Trc20Box({ order }) {
  const copy = (v) => { navigator.clipboard.writeText(String(v)); toast.success("Скопировано"); };
  return (
    <div data-testid="trc20-box" className="border border-amber-500/40 bg-amber-500/5 p-3 flex flex-col gap-2 text-xs">
      <div className="text-zinc-300">Отправьте <b>ровно</b> эту сумму USDT в сети <b>TRON (TRC20)</b> в течение часа:</div>
      <div className="flex items-center gap-2">
        <span data-testid="trc20-amount" className="font-mono text-xl">{order.pay_amount} USDT</span>
        <button onClick={() => copy(order.pay_amount)} className="text-zinc-400 hover:text-white"><Copy size={14} /></button>
      </div>
      <div className="flex items-center gap-2">
        <span data-testid="trc20-wallet" className="font-mono break-all">{order.wallet}</span>
        <button onClick={() => copy(order.wallet)} className="text-zinc-400 hover:text-white"><Copy size={14} /></button>
      </div>
      <div className="text-zinc-400">Оплата подтвердится автоматически (обычно 1–3 минуты после перевода).</div>
    </div>
  );
}

function Referral() {
  const [r, setR] = useState(null);
  useEffect(() => { api.get("/referrals").then((x) => setR(x.data)).catch(() => {}); }, []);
  if (!r) return null;
  const link = `${window.location.origin}/login?ref=${r.ref_code}`;
  return (
    <Panel testId="referral-panel" title="Пригласи друга" icon={Gift}>
      <p className="text-xs text-zinc-300 mb-2">За каждого друга, который оплатит подписку, вы получаете <b>+{r.reward_days} дн.</b> подписки.</p>
      <div className="flex items-center gap-2 border border-zinc-800 p-2">
        <span data-testid="referral-link" className="font-mono text-xs break-all flex-1">{link}</span>
        <button data-testid="referral-copy" onClick={() => { navigator.clipboard.writeText(link); toast.success("Ссылка скопирована"); }} className="text-zinc-400 hover:text-white"><Copy size={14} /></button>
      </div>
      <div className="text-[11px] text-zinc-400 mt-2" data-testid="referral-stats">Приглашено: {r.friends.length} · оплатили: {r.friends.filter((x) => x.paid).length} · заработано дней: {r.days_earned}</div>
      <div className="mt-1 flex flex-col text-[11px] font-mono">
        {r.friends.map((x, i) => <span key={i} className={x.paid ? "text-[#00E676]" : "text-zinc-500"}>{x.email} · {x.paid ? "оплатил" : "без оплаты"}</span>)}
      </div>
    </Panel>
  );
}

export default function BillingPage() {
  const { check, user } = useAuth();
  const [info, setInfo] = useState(null);
  const [orders, setOrders] = useState([]);
  const [plan, setPlan] = useState("month");
  const [active, setActive] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const [p, o] = await Promise.all([api.get("/billing/plans"), api.get("/billing/orders")]);
    setInfo(p.data);
    setOrders(o.data);
  }, []);
  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    if (!active || active.status !== "pending") return;
    const t = setInterval(async () => {
      const { data } = await api.get(`/billing/orders/${active.order_id}`);
      setActive(data);
      if (data.status === "paid") { toast.success("Подписка активирована!"); check(); load(); }
    }, 10000);
    return () => clearInterval(t);
  }, [active, check, load]);

  const pay = async (method) => {
    setBusy(true);
    const o = await call(() => api.post("/billing/checkout", { plan, method }));
    setBusy(false);
    if (!o) return;
    setActive(o);
    if (o.pay_url) window.open(o.pay_url, "_blank", "noopener,noreferrer");
    load();
  };

  const methods = info ? Object.entries(info.methods).filter(([, v]) => v).map(([k]) => k) : [];
  return (
    <div className="w-full min-h-screen bg-zinc-950 p-4 lg:p-6 text-zinc-100">
      <TopBar />
      <div className="max-w-3xl flex flex-col gap-4">
        <Panel testId="billing-panel" title="Подписка" icon={CreditCard}>
          <div className="text-xs text-zinc-300 mb-3" data-testid="billing-access">
            {user?.is_admin ? "Администратор — полный доступ без ограничений." : user?.active_sub ? `Подписка активна до ${fmtDate(user.sub_until)}.` :
              user?.active_trial ? `Пробный период до ${fmtDate(user.trial_until)}.` :
              "Сейчас доступен только виртуальный демо-счёт. Подписка открывает автоматические ставки в Pocket Option."}
            {user?.active_sub && " Новая оплата продлит текущий срок."}
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 mb-4">
            {info && Object.entries(info.plans).map(([k, p]) => (
              <button key={k} data-testid={`plan-${k}`} onClick={() => setPlan(k)}
                className={`border p-3 text-left transition-colors ${plan === k ? "border-white bg-zinc-900" : "border-zinc-800 hover:bg-zinc-900"}`}>
                <div className="text-sm font-semibold">{p.title}</div>
                <div className="font-mono text-2xl">{fmt(p.price)} <span className="text-xs text-zinc-400">USDT</span></div>
                <div className="text-[11px] text-zinc-400">{p.days} дн.</div>
              </button>
            ))}
          </div>
          <div className="label-x mb-2">Способ оплаты</div>
          {info && methods.length === 0 && <p data-testid="no-methods" className="text-xs text-[#F5A623]">Оплата пока не настроена администратором.</p>}
          <div className="flex flex-wrap gap-2">
            {methods.map((m) => (
              <Button key={m} data-testid={`pay-${m}`} disabled={busy} onClick={() => pay(m)} className={m === methods[0] ? btnPrimary : btnGhost}>
                {METHOD_LABELS[m]}
              </Button>
            ))}
          </div>
          {active && (
            <div className="mt-4 flex flex-col gap-2" data-testid="active-order">
              <div className="text-xs">Заказ: <span className="font-mono">{STATUS_LABELS[active.status]}</span></div>
              {active.method === "trc20" && active.status === "pending" && <Trc20Box order={active} />}
              {active.pay_url && active.status === "pending" && (
                <a href={active.pay_url} target="_blank" rel="noreferrer" className="text-xs underline flex items-center gap-1"><ExternalLink size={12} /> Открыть страницу оплаты</a>
              )}
            </div>
          )}
        </Panel>
        <Referral />
        <Panel testId="orders-panel" title="Мои платежи">
          <div className="-m-3 divide-y divide-zinc-800">
            {orders.length === 0 && <div className="p-4 text-xs text-zinc-500 font-mono">[ НЕТ ПЛАТЕЖЕЙ ]</div>}
            {orders.map((o) => (
              <div key={o.order_id} className="flex items-center gap-3 px-3 py-2 text-xs font-mono">
                <span className="text-zinc-400">{fmtDate(o.created_at)}</span>
                <span>{o.plan_title}</span>
                <span>{o.pay_amount ? fmt(o.pay_amount, 3) : fmt(o.amount)} USDT</span>
                <span className="text-zinc-400">{METHOD_LABELS[o.method]}</span>
                <span className={`ml-auto ${o.status === "paid" ? "text-[#00E676]" : "text-zinc-400"}`}>{STATUS_LABELS[o.status] || o.status}</span>
              </div>
            ))}
          </div>
        </Panel>
      </div>
    </div>
  );
}
