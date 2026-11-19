import { useCallback, useEffect, useState } from "react";
import { Shield, Users, Receipt } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { api, call, fmt, fmtDate } from "@/lib/api";
import TopBar from "@/components/TopBar";
import { METHOD_LABELS, STATUS_LABELS } from "@/pages/BillingPage";
import { SupportInbox, FeedbackList, RecommendedEditor } from "@/components/AdminExtras";
import { Panel, Field, inputCls, btnPrimary, btnGhost } from "@/components/kit";

function ConfigPanel({ cfg, reload }) {
  const [f, setF] = useState(null);
  useEffect(() => { if (cfg && !f) setF({ plans: cfg.plans, trial_days: cfg.trial_days, trc20_wallet: cfg.trc20_wallet, referral_days: cfg.referral_days ?? 7 }); }, [cfg, f]);
  if (!f) return null;
  const setPlan = (k, field, v) => setF({ ...f, plans: { ...f.plans, [k]: { ...f.plans[k], [field]: v } } });
  const save = async () => {
    const plans = Object.fromEntries(Object.entries(f.plans).map(([k, p]) => [k, { title: p.title, days: Number(p.days), price: Number(p.price) }]));
    await call(() => api.put("/admin/config", { plans, trial_days: Number(f.trial_days), trc20_wallet: f.trc20_wallet.trim(), referral_days: Number(f.referral_days) }), "Сохранено");
    reload();
  };
  const webhook = `${window.location.origin}${cfg.cryptopay_webhook_path}`;
  return (
    <Panel testId="admin-config" title="Тарифы и оплата" icon={Shield}>
      <div className="flex flex-col gap-3">
        {Object.entries(f.plans).map(([k, p]) => (
          <div key={k} className="grid grid-cols-3 gap-2">
            <Field label="Название"><Input data-testid={`admin-plan-${k}-title`} className={inputCls} value={p.title} onChange={(e) => setPlan(k, "title", e.target.value)} /></Field>
            <Field label="Дней"><Input data-testid={`admin-plan-${k}-days`} type="number" className={inputCls} value={p.days} onChange={(e) => setPlan(k, "days", e.target.value)} /></Field>
            <Field label="Цена USDT"><Input data-testid={`admin-plan-${k}-price`} type="number" step="any" className={inputCls} value={p.price} onChange={(e) => setPlan(k, "price", e.target.value)} /></Field>
          </div>
        ))}
        <div className="grid grid-cols-3 gap-2">
          <Field label="Пробный период, дней"><Input data-testid="admin-trial-days" type="number" className={inputCls} value={f.trial_days} onChange={(e) => setF({ ...f, trial_days: e.target.value })} /></Field>
          <div className="col-span-2">
            <Field label="Кошелёк USDT TRC20"><Input data-testid="admin-trc20-wallet" className={inputCls} value={f.trc20_wallet} onChange={(e) => setF({ ...f, trc20_wallet: e.target.value })} placeholder="T..." /></Field>
          </div>
        </div>
        <Field label="Бонус за приглашённого друга (дней)"><Input data-testid="admin-referral-days" type="number" className={inputCls} value={f.referral_days} onChange={(e) => setF({ ...f, referral_days: e.target.value })} /></Field>
        <Button data-testid="admin-save-config" onClick={save} className={btnPrimary}>Сохранить</Button>
        <div className="border border-zinc-800 p-2 text-[11px] flex flex-col gap-1" data-testid="admin-methods">
          {Object.entries(cfg.methods).map(([k, v]) => (
            <div key={k} className="flex justify-between"><span>{k}</span><span className={v ? "text-[#00E676]" : "text-zinc-500"}>{v ? "подключено" : "не настроено"}</span></div>
          ))}
          <div className="text-zinc-400 mt-1">Webhook для CryptoBot (Crypto Pay → My Apps → Webhooks):</div>
          <code className="break-all text-zinc-200">{webhook}</code>
        </div>
      </div>
    </Panel>
  );
}

function UsersPanel({ users, reload }) {
  const extend = async (u, days) => {
    await call(() => api.post(`/admin/users/${u.user_id}/extend`, { days }), days > 0 ? `+${days} дн.` : "Подписка уменьшена");
    reload();
  };
  return (
    <Panel testId="admin-users" title={`Пользователи (${users.length})`} icon={Users}>
      <div className="-m-3 overflow-x-auto scroll-thin">
        <table className="w-full text-left text-xs">
          <thead><tr className="border-b border-zinc-800">
            {["E-mail", "Регистрация", "Доступ", "Оплачено", ""].map((h) => <th key={h} className="label-x px-3 py-2">{h}</th>)}
          </tr></thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.user_id} data-testid={`admin-user-${u.user_id}`} className="border-b border-zinc-800">
                <td className="px-3 py-2">{u.email}{u.is_admin && <span className="ml-1 text-[10px] text-zinc-400">(админ)</span>}</td>
                <td className="px-3 py-2 font-mono text-zinc-400">{fmtDate(u.created_at)}</td>
                <td className="px-3 py-2 font-mono">
                  {u.active_sub ? <span className="text-[#00E676]">до {fmtDate(u.sub_until)}</span> :
                    u.active_trial ? <span className="text-[#F5A623]">пробный до {fmtDate(u.trial_until)}</span> : <span className="text-zinc-500">демо</span>}
                </td>
                <td className="px-3 py-2 font-mono">{fmt(u.paid_total)}</td>
                <td className="px-3 py-2 flex gap-1">
                  {[7, 30].map((d) => <Button key={d} data-testid={`admin-extend-${d}-${u.user_id}`} onClick={() => extend(u, d)} className={`${btnGhost} h-6 px-2`}>+{d}д</Button>)}
                  <Button data-testid={`admin-cut-${u.user_id}`} onClick={() => extend(u, -30)} className={`${btnGhost} h-6 px-2`}>−30д</Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

function OrdersPanel({ orders }) {
  return (
    <Panel testId="admin-orders" title="Платежи" icon={Receipt}>
      <div className="-m-3 divide-y divide-zinc-800 max-h-80 overflow-y-auto scroll-thin">
        {orders.length === 0 && <div className="p-4 text-xs text-zinc-500 font-mono">[ НЕТ ПЛАТЕЖЕЙ ]</div>}
        {orders.map((o) => (
          <div key={o.order_id} className="flex flex-wrap items-center gap-3 px-3 py-2 text-xs font-mono">
            <span className="text-zinc-400">{fmtDate(o.created_at)}</span>
            <span>{o.email}</span>
            <span>{o.plan_title}</span>
            <span>{o.pay_amount ? fmt(o.pay_amount, 3) : fmt(o.amount)} USDT</span>
            <span className="text-zinc-400">{METHOD_LABELS[o.method] || o.method}</span>
            <span className={`ml-auto ${o.status === "paid" ? "text-[#00E676]" : "text-zinc-400"}`}>{STATUS_LABELS[o.status] || o.status}</span>
          </div>
        ))}
      </div>
    </Panel>
  );
}

export default function AdminPage() {
  const [cfg, setCfg] = useState(null);
  const [users, setUsers] = useState([]);
  const [orders, setOrders] = useState([]);
  const load = useCallback(async () => {
    const [c, u, o] = await Promise.all([api.get("/admin/config"), api.get("/admin/users"), api.get("/admin/orders")]);
    setCfg(c.data); setUsers(u.data); setOrders(o.data);
  }, []);
  useEffect(() => { load(); }, [load]);
  return (
    <div className="w-full min-h-screen bg-zinc-950 p-4 lg:p-6 text-zinc-100">
      <TopBar />
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-5 flex flex-col gap-4">{cfg && <ConfigPanel cfg={cfg} reload={load} />}<RecommendedEditor /><FeedbackList /></div>
        <div className="lg:col-span-7 flex flex-col gap-4">
          <SupportInbox />
          <UsersPanel users={users} reload={load} />
          <OrdersPanel orders={orders} />
        </div>
      </div>
    </div>
  );
}
